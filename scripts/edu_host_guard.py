"""EDU adapter for the separately installed CANopy shared host guard."""
import json
import os
from pathlib import Path
import re
import subprocess

GUARD = Path("/home/ubuntu/qnx-host/bin/qnx-host-guard")
STATE = GUARD.parent.parent / "lease-guard-v1"
ATTEMPT = "QNX_HOST_GUARD_ATTEMPT"


def require():
    subprocess.run([str(GUARD), "require"], check=True, timeout=5)
    token = os.environ.get(ATTEMPT, "")
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("missing valid guard attempt")
    return token


def run(receipt, seconds, argv, *, prefix=(str(GUARD),), state=STATE):
    """Run within enclosing caps. Optional arguments are only for inert tests."""
    rc = subprocess.run([*prefix, "run", "--seconds", str(seconds),
                         "--log", str(receipt / "guard-private.log"), "--", *argv]).returncode
    if rc:
        raise RuntimeError(f"shared guard returned {rc}; inspect original receipts, no retry")
    token = json.loads((receipt / "guard-attempt.json").read_text())["attempt"]
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("invalid attempt receipt")
    verdict = json.loads((state / (token + ".json")).read_text())
    claim = verdict["claim"]
    if (claim["attempt"], claim["state"], claim["version"], verdict["verdict"],
            verdict["status"]) != (token, "unresolved", 1, "reaped", 0):
        raise ValueError("shared guard did not prove successful reap")
    return verdict
