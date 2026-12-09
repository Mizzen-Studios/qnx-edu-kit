"""EDU F2 bounded serial staging; binary windows are never logged."""
import hashlib
import time
import uuid

from serial_readback import match_lines, parse_readback, transfer
from stock_console_io import wait_line


def stage(req, serial, send, pump, event, budget):
    deadline = time.monotonic() + min(900, budget)
    with open(req["source"], "rb") as source:
        payload = source.read(256 * 1024 + 1)
    if len(payload) != req["bytes"] or hashlib.sha256(payload).hexdigest() != req["sha256"]:
        raise ValueError("source binding mismatch")

    def exchange(wire, marker, timeout):
        start = len(serial)
        end = time.monotonic() + min(timeout, deadline - time.monotonic())
        try:
            if time.monotonic() >= end:
                raise TimeoutError("serial exchange deadline")
            send(wire, end)
            wait_line(marker.decode("ascii"), serial, start, pump, end - time.monotonic())
            pump(max(0, min(.02, end - time.monotonic())))
            if time.monotonic() >= end:
                raise TimeoutError("serial exchange deadline")
            return bytes(serial[start:])
        finally:
            del serial[start:]

    def readback(target, timeout):
        nonce = uuid.uuid4().hex
        begin, end, rc, done = (f"EDU_{tag}_{nonce}".encode() for tag in ("BEGIN", "END", "RC", "DONE"))
        command = (b"printf '\\n%s\\n' " + begin + b"; od -An -v -tx1 " + target.encode()
                   + b"; s=$?; echo " + end + b"; echo " + rc + b"=$s; echo " + done + b"\n")
        raw = exchange(command, done, timeout)
        if [line for line in match_lines(raw) if line.startswith(rc + b"=")] != [rc + b"=0"]:
            raise ValueError("od failed or status framing invalid")
        return parse_readback(raw, begin, end)

    nonce = uuid.uuid4().hex.encode()
    marker = b"EDU_ECHO_OFF_" + nonce
    raw = exchange(b"stty -echo 2>/dev/null && printf '\\nEDU_ECHO_OFF_%s\\n' " + nonce + b"\n",
                   marker, 20)
    # Keep requesting quiet TTY output, but an echoed command is not a
    # transport failure once its independent standalone ACK arrives. The
    # wire splits ACK fields; od uses distinct framed output and status.
    # Neither prompt/echo nor an ACK can substitute for actual readback.
    if match_lines(raw).count(marker) != 1:
        raise ValueError("echo disable failed")
    return transfer(payload, req["target"], exchange, event, readback=readback,
                    budget=min(900, deadline - time.monotonic()))
