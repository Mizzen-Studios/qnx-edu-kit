"""Stage the two pinned, retained F2 ELFs over a Linux TTY; never execute them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edu_fast_stage import stage
from stock_console_io import durable_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("elf_dir", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    pins = json.loads(args.build.read_text())["elf_sha256"]
    names = ("edu_async", "edu_async_client")
    if set(pins) != set(names):
        raise ValueError("expected the two F2 ELF pins")
    args.receipt.mkdir(mode=0o700)
    report = {"scope": "HOST_LINUX_TTY_NOT_QNX", "status": "FAILED", "files": {}}
    deadline = time.monotonic() + 900
    targets = []
    master, slave = pty.openpty()
    with subprocess.Popen(["/bin/sh"], stdin=slave, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as shell:
        os.close(slave)
        os.set_blocking(master, False)
        serial = bytearray()

        def pump(wait):
            incoming, _, _ = select.select([shell.stdout, master], [], [], wait)
            for fd in incoming:
                data = os.read(fd if isinstance(fd, int) else fd.fileno(), 65536)
                if not data:
                    raise RuntimeError("shell transport closed")
                serial.extend(data)

        def send(wire, end):
            while wire:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("shell wire deadline")
                if select.select([], [master], [], min(.05, remaining))[1]:
                    try:
                        wire = wire[os.write(master, wire[:96]):]
                    except BlockingIOError:
                        continue
                    time.sleep(.01)
                pump(0)

        try:
            for name in names:
                source = args.elf_dir / name
                with source.open("rb") as stream:
                    if stream.read(4) != b"\x7fELF":
                        raise ValueError("not a retained ELF")
                target = Path("/tmp") / ("edu-" + uuid.uuid4().hex[:20])
                targets.append(target)
                started = time.monotonic()
                with (args.receipt / (name + ".events.jsonl")).open("x") as log:
                    def event(item):
                        log.write(json.dumps(item) + "\n")
                        log.flush()
                        os.fsync(log.fileno())
                    item = stage({"source": source, "target": str(target), "sha256": pins[name],
                                  "bytes": source.stat().st_size}, serial, send, pump, event,
                                 deadline - time.monotonic())
                if hashlib.sha256(target.read_bytes()).hexdigest() != pins[name]:
                    raise ValueError("independent staged file hash mismatch")
                report["files"][name] = dict(item, seconds=round(time.monotonic() - started, 3))
            report["status"] = "VERIFIED"
        finally:
            shell.terminate()
            try:
                shell.wait(3)
            except subprocess.TimeoutExpired:
                shell.kill()
                shell.wait(3)
            os.close(master)
            for target in targets:
                target.unlink(missing_ok=True)
            report.update(shell_reaped=shell.returncode is not None,
                          destinations_absent=all(not p.exists() for p in targets))
            durable_json(args.receipt / "result.json", report)


if __name__ == "__main__":
    main()
