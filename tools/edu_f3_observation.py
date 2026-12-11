"""Turn dedicated F3 observer rows into a receipt fragment; never launches a target."""

import re

WAIT = re.compile(r"EDU CLIENT waiting pid=([1-9][0-9]{0,9}) input=10")
WRITE = re.compile(
    r"EDU F3 write pid=([1-9][0-9]{0,9}) rc=(-1|[0-3]) "
    r"errno=(0|[1-9][0-9]{0,9}) interrupted=([01])"
)


def capture_lines(text):
    if not isinstance(text, str):
        raise ValueError("missing text capture")
    text = text.replace("\r\n", "\n")
    if not re.fullmatch(r"[ -~\t\n]*", text):
        raise ValueError("invalid F3 capture framing")
    return text.removesuffix("\n").split("\n")


def write_observation(transcript, *, observer_pid, exit_status, source):
    """Parse a dedicated observer capture and independently collected exit status.

    The owner supplies the PID and source; transcript content doesn't establish
    either. This fragment does not validate chronology against the driver's
    death, quiescence, or recovery. Keep the original transcript separately.
    """
    if source not in ("SYNTHETIC_HOST", "QNX_SERIAL"):
        raise ValueError("explicit observation source required")
    if type(observer_pid) is not int or observer_pid <= 0 or type(exit_status) is not int:
        raise ValueError("invalid observer PID or exit status")
    rows = [line.strip() for line in capture_lines(transcript)]
    events = [line for line in rows if line.startswith(("EDU CLIENT ", "EDU F3 "))]
    if len(events) != 2:
        raise ValueError("expected one waiting row and one F3 write row")
    waiting, write = WAIT.fullmatch(events[0]), WRITE.fullmatch(events[1])
    if not waiting or not write:
        raise ValueError("missing or malformed F3 observer rows")
    waiting_pid = int(waiting[1])
    write_pid, rc, errno, interrupted = map(int, write.groups())
    if waiting_pid != observer_pid or write_pid != observer_pid:
        raise ValueError("F3 rows do not match the owned observer PID")
    if rc == -1 and errno > 0 and exit_status == 3:
        outcome = "INTERRUPTED_WRITE" if interrupted else "FAILED_WRITE"
    elif rc >= 0 and errno == 0 and interrupted == 0 and exit_status == 4:
        outcome = "UNEXPECTED_WRITE"
    else:
        raise ValueError("write return, errno and exit status disagree")
    return {
        "schema": "edu-f3-write-observation-v1",
        "source": source,
        "native_acceptance": "NOT_EVALUATED",
        "observer_pid": observer_pid,
        "input": 10,
        "syscall": "write",
        "return_value": rc,
        "errno": errno if rc == -1 else None,
        "interrupted": bool(interrupted),
        "exit_status": exit_status,
        "outcome": outcome,
        "raw_observer_rows": events,
    }


OWNER = re.compile(
    r"EDU F3 OWNER step=([a-z-]+) pid=([1-9][0-9]{0,9}) "
    r"kind=(spawn|signal|exit) code=(0|[1-9][0-9]{0,9}) errno=0"
)


def owner_wait(row, *, step, pid, kind, code):
    """Match a single custody row against the known child and expected wait."""
    match = OWNER.fullmatch(row) if isinstance(row, str) else None
    if not match or (match[1], int(match[2]), match[3], int(match[4])) != (step, pid, kind, code):
        raise ValueError("owner child status disagrees")
    return match[0]


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--observer-pid", required=True, type=int)
    parser.add_argument("--exit-status", required=True, type=int)
    parser.add_argument("--source", required=True, choices=("SYNTHETIC_HOST", "QNX_SERIAL"))
    args = parser.parse_args()
    try:
        observation = write_observation(args.transcript.read_bytes().decode("ascii"),
                                        observer_pid=args.observer_pid,
                                        exit_status=args.exit_status, source=args.source)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(observation, indent=2))


def held_write(driver_log, observer_log, pidin_threads, *, observer_pid):
    """Bind a dedicated pidin thread sample to the trap ACK and waiting observer.

    Caller captures pidin after those rows appear, before authorizing stop.
    The independent result EAGAIN check belongs to the surrounding gate.
    """
    if type(observer_pid) is not int or observer_pid <= 1:
        raise ValueError("invalid owned observer PID")
    trap = "EDU ASYNC trap missing MsgReply seq=1 result=3628800 ack=00000000"
    if capture_lines(driver_log).count(trap) != 1:
        raise ValueError("expected exactly one trap after factorial IRQ ACK")
    if capture_lines(observer_log) != [f"EDU CLIENT waiting pid={observer_pid} input=10"]:
        raise ValueError("observer did not remain at its write")
    # Same stock 'pidin -p PID threads' column pattern used by F2.
    matching = [line for line in capture_lines(pidin_threads)
                if re.match(rf"\s*{observer_pid}\s+[0-9]+\s+", line)]
    if len(matching) != 1 or not re.fullmatch(
        rf"\s*{observer_pid}\s+1\s+edu_async_client\s+\d+[rfo]?\s+REPLY(?:\s+\d+)?\s*", matching[0]
    ):
        raise ValueError("owned observer not independently observed in REPLY")
    return matching[0]


if __name__ == "__main__":
    main()
