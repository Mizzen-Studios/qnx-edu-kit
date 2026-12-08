#!/usr/bin/env python3
"""Run host checks without make or a QNX SDK."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for args in (
        ("tools/step_sources.py", "--check"),
        ("scripts/check_no_sdk.py",),
        ("-m", "unittest", "discover", "-s", "tests", "-v"),
    ):
        result = subprocess.run([sys.executable, *args], cwd=ROOT, env=env)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
