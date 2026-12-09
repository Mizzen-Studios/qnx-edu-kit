"""Replay a prompt/echo and fragmented replies through the real staging path."""
import hashlib
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edu_fast_stage import stage


class EchoExchange(unittest.TestCase):
    def replay(self, mode):
        payload = bytes(range(256))
        serial = bytearray(b"existing console history\r\n")
        pending, wires, events = [], [], []
        now = 100.0
        guest = bytearray()

        def send(wire, deadline):
            wires.append(wire)
            # Interactive shell/prompt or TTY redraw despite stty success.
            # No frame may be manufactured by matching the echoed command.
            pending.extend((b"# " + wire[:96], wire[96:-1] + b"\r\r\n"))
            if wire.startswith(b"stty "):
                marker = b"EDU_ECHO_OFF_" + wire.split()[-1]
            elif b"; od -An" in wire:
                begin, end, rc, done = re.findall(rb'EDU_[A-Z]+_[0-9a-f]{32}', wire)
                data = bytes(guest)
                if mode == "corrupt":
                    data = data[:-1] + b"\x00"
                pending.append(begin + b"\r\n " + data.hex(" ").encode() +
                               b"\r\n" + end + b"\r\n" + rc + b"=0\r\n")
                marker = done
            else:
                nonce, seq, offset = re.search(
                    rb"'([a-f0-9]{32})' '(\d+)' '(\d+)'\n$", wire).groups()
                marker = b"RT_" + b"_".join((nonce, seq, offset))
                if seq == b"0":
                    self.assertEqual(len(wire), 896)
                    if mode == "echo-only":
                        return
                    if mode == "prompt-marker":
                        pending.append(b"# " + marker + b"\r\n")
                        return
                    if mode == "duplicate":
                        pending.append((marker + b"\r\n") * 2)
                        return
                    if mode == "late":
                        pending.append((deadline, marker + b"\r\n"))
                        return
                elif wire.startswith(b"printf "):
                    octals = re.findall(rb"\\([0-7]{3})", wire.split(b"'", 2)[1])
                    guest.extend(int(o, 8) for o in octals)
            pending.extend((marker[:10], marker[10:] + b"\r", b"\n"))

        def pump(wait):
            nonlocal now
            if pending:
                item = pending.pop(0)
                if isinstance(item, tuple):
                    now, item = item
                serial.extend(item)
            else:
                now += wait

        with tempfile.TemporaryDirectory() as work, patch("time.monotonic", lambda: now):
            source = Path(work) / "source"
            source.write_bytes(payload)
            req = dict(source=source, sha256=hashlib.sha256(payload).hexdigest(),
                       bytes=len(payload), target="/data/edu-f2/edu_async")
            if mode == "ok":
                result = stage(req, serial, send, pump, events.append, 60)
                self.assertEqual(result["sha256"], req["sha256"])
                self.assertEqual(result["acks"], 4)
                self.assertEqual(events[-1]["status"], "VERIFIED")
            else:
                error = ValueError if mode in ("corrupt", "duplicate") else TimeoutError
                with self.assertRaises(error):
                    stage(req, serial, send, pump, events.append, 60)
                self.assertEqual(events[-1]["status"], "FAILED")
                if mode != "corrupt":
                    self.assertEqual(len(wires), 2, "probe failure must stop before init")
                    self.assertFalse(guest)
                    self.assertEqual([row["event"] for row in events], ["send", "terminal"])
        self.assertEqual(serial, b"existing console history\r\n")

    def test_echo_and_real_ack_then_actual_readback(self):
        self.replay("ok")

    def test_echo_cannot_substitute_for_ack_or_exact_readback(self):
        for mode in ("echo-only", "prompt-marker", "late", "duplicate", "corrupt"):
            with self.subTest(mode=mode):
                self.replay(mode)
