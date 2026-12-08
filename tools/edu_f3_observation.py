"""Turn dedicated F3 observer rows into a receipt fragment; never launches a target."""

import re

WAIT = re.compile(r"EDU CLIENT waiting pid=([1-9][0-9]{0,9}) input=10")
WRITE = re.compile(
    r"EDU F3 write pid=([1-9][0-9]{0,9}) rc=(-1|[0-3]) "
    r"errno=(0|[1-9][0-9]{0,9}) interrupted=([01])"
)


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
    rows = [line.strip() for line in transcript.splitlines()]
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
        observation = write_observation(args.transcript.read_text(),
                                        observer_pid=args.observer_pid,
                                        exit_status=args.exit_status, source=args.source)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(observation, indent=2))


if __name__ == "__main__":
    main()
