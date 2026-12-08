"""Host-only tests: no lease, SDK or target launch."""
import hashlib
import pathlib
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import edu_f2_native as f2


def elf():
    return b"\x7fELF\x02\x01\x01" + bytes(9) + b"\x03\x00\x3e\x00" + bytes(44)


class F2Build(unittest.TestCase):
    def test_staged_job_is_shell_valid_and_only_builds_exact_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            share = pathlib.Path(tmp)
            shared = share / "private case" / "sdk" / "build"
            shared.mkdir(parents=True)
            sources = {name: name.encode() for name in f2.SOURCES}
            lines = f2.stage(SimpleNamespace(share=share, guest_env="/installed/sdk env"),
                             shared, sources)
            script = "\n".join(lines)
            subprocess.run(["bash", "-n"], input=script, text=True, check=True)
            self.assertEqual(script.count("qcc -Vgcc_ntox86_64"), 2)
            self.assertIn("edu_async.c -lpci", script)
            self.assertEqual({p.name: p.read_bytes() for p in shared.iterdir()}, sources)

    def test_sanity_checks_elf_type_class_and_machine(self):
        data = elf()
        self.assertEqual(f2.verify_elf(data), hashlib.sha256(data).hexdigest())
        for changed in [b"not-elf", data[:4] + b"\x01" + data[5:], data[:16] +
                        b"\x01" + data[17:], data[:18] + b"\x28" + data[19:]]:
            with self.assertRaises(ValueError):
                f2.verify_elf(changed)

    def test_failed_sdk_gate_does_not_release_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            share = pathlib.Path(tmp)
            case = share / "case"
            shared = case / "build"
            shared.mkdir(parents=True)
            host = SimpleNamespace(share=share, guest_env="/installed/sdk",
                                   build_case=Mock(return_value=(case, shared)),
                                   run_build_job=Mock(side_effect=ValueError("no clean shutdown")))
            receipt = {}
            with self.assertRaisesRegex(ValueError, "no clean shutdown"):
                f2.build(host, 9, receipt, dict.fromkeys(f2.SOURCES, b"source"))
            self.assertEqual(receipt, {})
            host.run_build_job.assert_called_once()
            self.assertEqual(host.run_build_job.call_args.kwargs, {"offline_build": True})
