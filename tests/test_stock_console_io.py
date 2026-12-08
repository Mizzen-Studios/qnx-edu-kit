"""Host serial rehearsal; retained ELF opt-in via EDU_F2_REHEARSAL_BUILD."""
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stock_console_io as io

FIXTURE = ROOT / "docs/acceptance/edu-f2-20261208/target-r2.json"
SIZES = {"edu_async": 174664, "edu_async_client": 66464}


class SerialPeer:
    def __init__(self):
        self.serial = bytearray()
        self.received = bytearray()
        self.acks = 0

    def exchange(self, command, marker, ack=True):
        start = len(self.serial)
        prefix, suffix = command.rsplit(" && echo ", 1)
        assert suffix == marker
        if not prefix.startswith(": > "):
            escaped = re.fullmatch(r"printf '%b' '((?:\\0[0-7]{3})+)' >> /data/test", prefix)[1]
            self.received.extend(int(v, 8) for v in re.findall(r"\\0([0-7]{3})", escaped))
        # Echo is not an ACK. A marker alone or a CR without LF is not an ACK either.
        pending = iter([command.encode() + b"\r\r\n", marker[:8].encode(),
                        marker[8:].encode(), b"\r"] + ([b"\n"] if ack else []))

        def pump(wait):
            chunk = next(pending, None)
            if chunk is None:
                time.sleep(wait)
            else:
                self.serial.extend(chunk)

        io.wait_line(marker, self.serial, start, pump, .02)
        self.acks += 1


def request(path, expected, size):
    return dict(source=path, sha256=expected, bytes=size, target="/data/test")


class StockConsoleIO(unittest.TestCase):
    def test_fragmented_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = bytes(range(256)) * 128 + b"tail"
            path = Path(tmp) / "synthetic"
            path.write_bytes(data)
            self.roundtrip(path, hashlib.sha256(data).hexdigest(), len(data))

    @unittest.skipUnless(os.getenv("EDU_F2_REHEARSAL_BUILD"), "retained ELF opt-in")
    def test_retained_elf_roundtrips(self):
        build = Path(os.environ["EDU_F2_REHEARSAL_BUILD"])
        pins = json.loads(FIXTURE.read_text())
        self.assertEqual(hashlib.sha256((build.parents[1] / "f2-build.json").read_bytes()).hexdigest(),
                         pins["build_receipt_sha256"])
        for name, size in SIZES.items():
            with self.subTest(name=name):
                count = self.roundtrip(build / name, pins["elf_sha256"][name], size)
                print(f"HOST MOCK {name}: {size} bytes {pins['elf_sha256'][name]} ({count} ACKs)")

    def roundtrip(self, path, digest, size):
        peer = SerialPeer()
        offsets = []
        count = io.transfer(request(path, digest, size), path.name, peer.exchange, offsets.append, lambda: None)
        self.assertEqual(count, size)
        self.assertEqual(hashlib.sha256(peer.received).hexdigest(), digest)
        self.assertEqual(peer.acks, 1 + (size + 127) // 128)
        self.assertEqual(offsets[-1], size)
        return peer.acks

    def test_lost_ack_stops_transfer_and_receipt_survives_final_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "bytes"
            data = bytes(8192)
            path.write_bytes(data)
            peer = SerialPeer()
            child = subprocess.Popen([sys.executable, "-c",
                "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); print('ready',flush=True); time.sleep(30)"],
                stdout=subprocess.PIPE)
            receipt = root / "owner-teardown.json"
            try:
                self.assertEqual(child.stdout.readline(), b"ready\n")
                with self.assertRaisesRegex(TimeoutError, "EDU_COPY_test_128"):
                    try:
                        io.transfer(request(path, hashlib.sha256(data).hexdigest(), len(data)), "test",
                                    lambda cmd, marker: peer.exchange(cmd, marker, not marker.endswith("_128")),
                                    lambda _: None, lambda: None)
                    finally:
                        io.reap_and_record(receipt, child, "COMMAND_FAILURE", .02, 2)
                self.assertEqual(len(peer.received), 256)
                self.assertEqual(peer.acks, 2)
                # Inject a final evidence failure; teardown has already committed.
                with self.assertRaises(FileNotFoundError):
                    (root / "missing-overlay").read_bytes()
                record = json.loads(receipt.read_text())
                self.assertTrue(record["stopped_reaped"])
                self.assertEqual((record["child_rc"], record["stop_signal"]), (-signal.SIGKILL, "KILL"))
                self.assertFalse((root / "owner-final.json").exists())
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
                child.stdout.close()

    def test_controller_sigkill_closes_lifetime_pipe(self):
        reader, writer = os.pipe()
        try:
            os.set_blocking(reader, False)
            controller = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                          pass_fds=(writer,))
            os.close(writer)
            writer = None
            try:
                self.assertTrue(io.controller_alive(reader))
            finally:
                controller.kill()
                controller.wait(timeout=2)
            self.assertFalse(io.controller_alive(reader))
        finally:
            if writer is not None:
                os.close(writer)
            os.close(reader)


    @unittest.skipUnless(os.getenv("EDU_F2_REHEARSAL_SCOPE"), "user scope opt-in")
    def test_scope_owner_records_after_controller_sigkill(self):
        # Use the same systemd scope hop and FD inheritance as the F2 launcher.
        owner = """
import os, pathlib, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
from stock_console_io import controller_alive, reap_and_record
fd, path = int(sys.argv[2]), pathlib.Path(sys.argv[3])
os.set_blocking(fd, False)
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)'])
try:
    print("OWNER_READY", flush=True)
    end = time.monotonic() + 5
    while controller_alive(fd) and time.monotonic() < end:
        time.sleep(.01)
finally:
    reap_and_record(path, child, "PIPE_EOF" if not controller_alive(fd) else "DEADLINE", .2, 1)
"""
        controller = """
import os, subprocess, sys, time
reader, writer = os.pipe()
subprocess.Popen(['systemd-run', '--user', '--scope', '--quiet', sys.executable,
                  '-c', sys.argv[1], sys.argv[2], str(reader), sys.argv[3]],
                 pass_fds=(reader,))
os.close(reader)
time.sleep(10)
"""
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "owner-teardown.json"
            with tempfile.TemporaryFile() as log:
                proc = subprocess.Popen([sys.executable, "-c", controller, owner,
                                         str(ROOT / "scripts"), str(receipt)], stdout=log,
                                        stderr=subprocess.STDOUT)
                try:
                    end = time.monotonic() + 5
                    while b"OWNER_READY" not in os.pread(log.fileno(), 4096, 0):
                        self.assertLess(time.monotonic(), end, os.pread(log.fileno(), 4096, 0))
                        time.sleep(.02)
                finally:
                    proc.kill()
                    proc.wait(timeout=2)
                end = time.monotonic() + 5
                while not receipt.exists():
                    self.assertLess(time.monotonic(), end, os.pread(log.fileno(), 4096, 0))
                    time.sleep(.02)
                observed = json.loads(receipt.read_text())
                self.assertEqual((observed["status"], observed["child_rc"]), ("PIPE_EOF", -signal.SIGTERM))
                self.assertTrue(observed["stopped_reaped"])
