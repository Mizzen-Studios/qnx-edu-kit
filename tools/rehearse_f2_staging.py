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
import termios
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
    parser.add_argument("--linux-chroot", type=Path,
                        help="optional prepared private BusyBox jail, with /data/edu-f2")
    parser.add_argument("--echo-enabled", action="store_true",
                        help="keep kernel TTY echo enabled despite successful stty request")
    args = parser.parse_args()
    if args.linux_chroot and args.echo_enabled:
        parser.error("--echo-enabled uses an unprivileged host PTY, not --linux-chroot")
    build = args.build.read_bytes()
    pins = json.loads(build)["elf_sha256"]
    from edu_f2_target import DIR, implementation_hashes
    os.umask(0o077)
    names = ("edu_async", "edu_async_client")
    if set(pins) != set(names):
        raise ValueError("expected the two F2 ELF pins")
    args.receipt.mkdir(mode=0o700)
    report = {"scope": "HOST_LINUX_TTY_NOT_QNX", "status": "FAILED", "files": {},
              "build_receipt_sha256": hashlib.sha256(build).hexdigest(),
              "echo_enabled": args.echo_enabled,
              "implementation_sha256": implementation_hashes()}
    deadline = time.monotonic() + 900
    targets = []
    master, slave = pty.openpty()
    if args.linux_chroot:
        root = args.linux_chroot.resolve(strict=True)
        if not root.is_dir() or root == Path("/") or not (root / DIR.lstrip("/")).is_dir():
            raise ValueError("invalid private rehearsal chroot")
        command = ["sudo", "-n", "chroot", f"--userspec={os.getuid()}:{os.getgid()}",
                   str(root), "/bin/sh"]
    else:
        root = Path("/")
        command = ["/bin/sh"]
    if args.echo_enabled:
        attrs = termios.tcgetattr(slave)
        attrs[3] |= termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, attrs)
        command += ["-c", "stty() { :; }; . /dev/stdin"]
    elif not args.linux_chroot:
        command += ["-c", ". /dev/stdin"]
    with subprocess.Popen(command, stdin=slave,
                          stdout=subprocess.PIPE if args.linux_chroot else slave,
                          stderr=subprocess.STDOUT if args.linux_chroot else slave) as shell:
        os.close(slave)
        os.set_blocking(master, False)
        serial = bytearray()

        def pump(wait):
            incoming, _, _ = select.select([master] if shell.stdout is None else [master, shell.stdout.fileno()], [], [], wait)
            for fd in incoming:
                data = os.read(fd, 65536)
                if not data:
                    raise RuntimeError("shell transport closed")
                serial.extend(data)

        echoes = 0
        guest_wire = host_wire = b""

        def send(wire, end):
            nonlocal echoes
            wire = wire.replace(guest_wire, host_wire)
            start = len(serial)
            expected = wire.rstrip(b"\n") + b"\r\n"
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
            if args.echo_enabled:
                while expected not in serial[start:]:
                    left = end - time.monotonic()
                    if left <= 0:
                        raise TimeoutError("expected complete PTY echo")
                    pump(min(.05, left))
                echoes += 1

        try:
            for name in names:
                source = args.elf_dir / name
                with source.open("rb") as stream:
                    if stream.read(4) != b"\x7fELF":
                        raise ValueError("not a retained ELF")
                wire_target = Path(DIR) / name
                host_target = (wire_target if args.linux_chroot else
                               Path("/tmp") / ("edu-" + uuid.uuid4().hex[:len(str(wire_target)) - 9]))
                guest_wire, host_wire = str(wire_target).encode(), str(host_target).encode()
                if len(guest_wire) != len(host_wire):
                    raise ValueError("non-production wire length")
                target = root / str(host_target).lstrip("/")
                if target.exists() or target.is_symlink():
                    raise ValueError("rehearsal destination already exists")
                targets.append(target)
                started = time.monotonic()
                with (args.receipt / (name + ".events.jsonl")).open("x") as log:
                    def event(item):
                        log.write(json.dumps(item) + "\n")
                        log.flush()
                        os.fsync(log.fileno())
                    item = stage({"source": source, "target": str(wire_target), "sha256": pins[name],
                                  "bytes": source.stat().st_size}, serial, send, pump, event,
                                 deadline - time.monotonic())
                if hashlib.sha256(target.read_bytes()).hexdigest() != pins[name]:
                    raise ValueError("independent staged file hash mismatch")
                report["files"][name] = dict(item, target=str(wire_target), seconds=round(time.monotonic() - started, 3))
            if args.echo_enabled and echoes != sum(v["acks"] + 2 for v in report["files"].values()):
                raise ValueError("echo count does not cover every command")
            report["echoed_commands"] = echoes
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
