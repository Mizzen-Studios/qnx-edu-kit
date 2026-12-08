"""Host-only-testable stock serial framing, cancellation and teardown evidence."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time


def wait_line(marker, serial, start, pump, timeout):
    """Match only a complete LF/CRLF line, not a partial marker or echoed command."""
    cursor = start
    end = time.monotonic() + timeout
    expected = marker.encode()
    while True:
        while (newline := serial.find(b"\n", cursor)) >= 0:
            if serial[cursor:newline].removesuffix(b"\r") == expected:
                return bytes(serial[start:]).decode(errors="replace")
            cursor = newline + 1
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("marker " + marker)
        pump(min(.05, remaining))


def transfer(req, ident, exchange, progress, stop_check):
    data = open_source(req["source"])
    if hashlib.sha256(data).hexdigest() != req["sha256"] or (
        "bytes" in req and len(data) != req["bytes"]
    ):
        raise ValueError("serial transfer source binding mismatch")
    target = req["target"]
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", target):
        raise ValueError("invalid serial target")
    marker = "EDU_COPY_INIT_" + ident
    exchange(f": > {target} && echo {marker}", marker)
    for at in range(0, len(data), 128):
        stop_check()
        chunk = data[at:at + 128]
        # Preserve the established shell line-size bound and octal encoding.
        escaped = "".join("\\0" + format(v, "03o") for v in chunk)
        marker = f"EDU_COPY_{ident}_{at}"
        exchange(f"printf '%b' '{escaped}' >> {target} && echo {marker}", marker)
        if at % 4096 == 0 or at + len(chunk) == len(data):
            progress(at + len(chunk))
    return len(data)


def controller_alive(fd):
    """An empty, nonblocking lifetime pipe becomes readable at controller death."""
    try:
        return bool(os.read(fd, 1))
    except BlockingIOError:
        return True


def open_source(path):
    with open(path, "rb") as stream:
        return stream.read()


def durable_json(path, data):
    """Publish a complete receipt and sync both contents and directory entry."""
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def reap_and_record(path, proc, status, term_timeout=20, kill_timeout=10):
    """Record actual wait/reap before any serial, overlay or stock hashing."""
    signal_sent = None
    if proc is not None and proc.poll() is None:
        signal_sent = "TERM"
        proc.terminate()
        try:
            proc.wait(timeout=term_timeout)
        except subprocess.TimeoutExpired:
            signal_sent = "KILL"
            proc.kill()
            try:
                proc.wait(timeout=kill_timeout)
            except subprocess.TimeoutExpired:
                pass
    rc = proc.poll() if proc is not None else None
    receipt = dict(kind="stock-console-owner-teardown-v1", status=status,
                   owner_pid=os.getpid(), child_pid=proc.pid if proc else None,
                   child_rc=rc, stopped_reaped=rc is not None,
                   stop_signal=signal_sent, completed_at=time.time())
    durable_json(path, receipt)
    return receipt
