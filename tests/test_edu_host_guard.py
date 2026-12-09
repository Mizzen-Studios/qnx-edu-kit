import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import edu_host_guard as guard


class EDUGuard(unittest.TestCase):
    def test_require_never_trusts_copied_token(self):
        with patch.dict(os.environ, {guard.ATTEMPT: "a" * 32}), patch.object(
            guard.subprocess, "run", side_effect=subprocess.CalledProcessError(75, ["require"])
        ) as call:
            with self.assertRaises(subprocess.CalledProcessError):
                guard.require()
            call.assert_called_once_with([str(guard.GUARD), "require"], check=True, timeout=5)

    def test_run_needs_matching_durable_reap_after_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            token = "a" * 32
            (root / "guard-attempt.json").write_text(json.dumps({"attempt": token}))
            verdict = root / (token + ".json")
            with patch.object(guard.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as call:
                with self.assertRaises(FileNotFoundError):
                    guard.run(root, 15, ["inert"], prefix=("fixture",), state=root)
                result = {"claim": {"attempt": token, "state": "unresolved", "version": 1},
                          "verdict": "reaped", "status": 125}
                verdict.write_text(json.dumps(result))
                with self.assertRaises(ValueError):
                    guard.run(root, 15, ["inert"], prefix=("fixture",), state=root)
                result["status"] = 0
                verdict.write_text(json.dumps(result))
                self.assertEqual(guard.run(root, 15, ["inert"], prefix=("fixture",), state=root), result)
                call.assert_called_with(["fixture", "run", "--seconds", "15", "--log",
                                         str(root / "guard-private.log"), "--", "inert"])
            for rc in (75, 76, 124, 125):
                with patch.object(guard.subprocess, "run", return_value=subprocess.CompletedProcess([], rc)):
                    with self.assertRaisesRegex(RuntimeError, str(rc)):
                        guard.run(root, 15, ["inert"], prefix=("fixture",), state=root)
