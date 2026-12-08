import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class VerifyPrerequisites(unittest.TestCase):
    def test_missing_make_dispatches_to_python(self):
        # Spy instead of running a recursive copy of this suite.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "dirname").symlink_to(shutil.which("dirname"))
            spy = path / "python3"
            spy.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            spy.chmod(0o755)
            for args in ([], ["--host-only"]):
                p = subprocess.run(
                    ["/bin/sh", str(ROOT / "verify.sh"), *args],
                    env=dict(os.environ, PATH=tmp), capture_output=True, text=True,
                )
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn("tools/host_check.py", p.stdout)
                self.assertEqual("scripts/live_verify.py" in p.stdout, not args)
