"""CLI preparation checks; no SDK, systemd scope, or guest started."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("edu_cli", ROOT / "tools/edu.py")
edu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(edu)


class EduCLI(unittest.TestCase):
    def test_local_image_recipe_and_stock_layout(self):
        def build(_env, cwd, command):
            self.assertEqual(command[:5], ["mkqnximage", "--type=qemu", "--arch=x86_64",
                                           "--ram=512M", "--cpu=1"])
            self.assertEqual((cwd / "local/snippets/qemu_options.edu").read_text(), "-device edu\n")
            (cwd / "output/build").mkdir(parents=True)
            for name in ("ifs.bin", "disk-qemu", "disk-qemu.vmdk", "build/qemu_options"):
                (cwd / "output" / name).write_text(name)
            (cwd / "local/options").write_text("local options")

        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            with patch.object(sys, "argv", ["edu.py", "--work", temp, "image"]), \
                 patch.dict(os.environ, {"EDU_SDP_ENV": "/mock/sdp-env"}, clear=True), \
                 patch.object(edu, "doctor"), patch.object(edu, "sdk", side_effect=build):
                self.assertEqual(edu.main(), 0)
            hashes = json.loads((work / "image.json").read_text())
            self.assertEqual(set(hashes), set(edu.stock.PINS))
            for name, sha in hashes.items():
                self.assertEqual(edu.lab.sha(work / "stock" / name), sha)

    def test_local_adapter_rejects_relative_driver(self):
        with patch.object(sys, "argv", ["edu.py", "--adapter", "relative", "doctor"]):
            with self.assertRaisesRegex(ValueError, "absolute"):
                edu.main()


class SplitHostCLI(unittest.TestCase):
    def test_read_only_plan_never_enters_slot(self):
        import edu_split
        with tempfile.TemporaryDirectory() as parent:
            work = Path(parent) / "fresh"
            with patch.object(edu_split, "SplitHost") as host, \
                 patch.object(sys, "argv", ["edu.py", "--adapter", "split-host", "--pinned",
                                             parent, "--work", str(work), "accept-f1"]):
                self.assertEqual(edu.main(), 0)
                self.assertFalse(host.return_value.batch.called)
                self.assertFalse(host.return_value.slot.called)
                self.assertFalse(work.exists())

    def test_batch_preserves_wrong_and_orders_all_native_gates(self):
        from contextlib import nullcontext
        import edu_split
        with tempfile.TemporaryDirectory() as parent:
            host = object.__new__(edu_split.SplitHost)
            host.work = Path(parent) / "fresh"
            receipt = host.work / "receipt"
            order = []
            def build(requests, fd):
                self.assertEqual(fd, 7)
                order.append(tuple((stage, p.name) for stage, p in requests))
                if requests[0][1].name == "correct.c":
                    self.assertEqual(requests[0][1].read_bytes(), (edu_split.FIXTURES / "correct.c").read_bytes())
                else:
                    self.assertFalse((host.work / "correct.c").exists())
            with patch.object(host, "slot", return_value=nullcontext(7)) as slot, \
                 patch.object(host, "build", side_effect=build), \
                 patch.object(host, "run", side_effect=lambda stage, fd: (
                     1 if len(order) == 1 else 0, receipt)), \
                 patch.object(host, "check", side_effect=[1, 0, 0]), \
                 patch.object(edu_split, "verify_wrong") as wrong, \
                 patch.object(edu_split.subprocess, "check_output", side_effect=["sha", b""]):
                host.batch()
                slot.assert_called_once()
                wrong.assert_called_once_with(1, receipt)
                self.assertEqual([call.args for call in host.run.call_args_list],
                                 [("step3", 7), ("step3", 7), ("step6", 7)])
                self.assertEqual(order, [(("step3", "wrong.c"),),
                                         (("step3", "correct.c"), ("step6", "finish.c"))])
                self.assertEqual(json.loads((host.work / "batch.json").read_text())["status"], "PASS")

    def test_wrong_gate_rejects_runtime_failure_and_wrong_values(self):
        import edu_split
        with tempfile.TemporaryDirectory() as parent:
            r = Path(parent) / "native"
            r.with_suffix(".log").write_text(edu_split.WRONG_ROW + "\nLEARNER_RC=0\n")
            for checks, error, allowed in [
                ({"device_readback": False, "exit_zero": True}, None, True),
                ({"device_readback": False, "exit_zero": False}, None, False),
                ({"device_readback": False, "exit_zero": True}, "timeout", False),
            ]:
                r.with_suffix(".json").write_text(json.dumps(
                    {"success": False, "checks": checks, "error": error}))
                if allowed:
                    edu_split.verify_wrong(1, r)
                else:
                    with self.assertRaises(ValueError):
                        edu_split.verify_wrong(1, r)
            r.with_suffix(".log").write_text("LEARNER_RC=0\n")
            with self.assertRaises(ValueError):
                edu_split.verify_wrong(1, r)

    def test_slot_refuses_unset_alternate_and_inherited_lock_before_acquire(self):
        import edu_split
        host = object.__new__(edu_split.SplitHost)
        for settings in ({}, {"EDU_LEASE_PATH": "/tmp/wrong.lock"},
                         {"EDU_LEASE_PATH": str(edu_split.lease.LOCK), "EDU_STOCK_LEASE_FD": ""},
                         {"EDU_LEASE_PATH": str(edu_split.lease.LOCK), "EDU_STOCK_LOCAL_LOCK": ""}):
            with self.subTest(settings=settings), \
                 patch.dict(os.environ, {"EDU_SPLIT_APPROVED": "1", **settings}, clear=True), \
                 patch.object(edu_split.lease, "acquire") as acquire:
                with self.assertRaises(ValueError), host.slot():
                    self.fail("unsafe slot entered")
                acquire.assert_not_called()


class SharedBootCLI(unittest.TestCase):
    def test_plan_reports_one_boot_without_dispatch(self):
        import edu_split
        with tempfile.TemporaryDirectory() as parent:
            work = Path(parent) / "fresh"
            with patch.object(edu_split, "SplitHost"), \
                 patch("edu_shared_boot.batch") as batch, \
                 patch.object(sys, "argv", ["edu.py", "--adapter", "split-host",
                                            "--pinned", parent, "--work", str(work),
                                            "accept-f1", "--shared-boot"]):
                self.assertEqual(edu.main(), 0)
                batch.assert_not_called()
                self.assertFalse(work.exists())

    def test_prebuild_single_pass_and_independent_slog_names(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        import edu_shared_boot as shared
        with tempfile.TemporaryDirectory() as parent:
            work = Path(parent) / "new"
            host = SimpleNamespace(work=work, pinned=Path(parent), slot=lambda: nullcontext(9))
            with patch("edu_shared_boot.subprocess.check_output", side_effect=["sha", b""]), \
                 patch.object(shared, "target", return_value={"kind": "result"}) as target, \
                 patch("edu_split.SplitHost.build") as build:
                host.build = build
                build.side_effect = lambda *args, **kwargs: (work / "offline-sdk.json").write_text("{}")
                shared.batch(host)
                build.assert_called_once()
                targets, fd = build.call_args.args
                self.assertEqual(fd, 9)
                self.assertEqual(build.call_args.kwargs, {"prebuild": True})
                for (phase, stage, name), (built_stage, path) in zip(shared.PHASES, targets):
                    self.assertEqual((built_stage, path.stem), (stage, phase))
                    self.assertIn(f'"{name}"'.encode(), path.read_bytes())
                target.assert_called_once()
                self.assertEqual(json.loads((work / "shared-batch.json").read_text())["status"], "PASS")

    def test_wrong_gate_requires_exact_readback_and_serial(self):
        import edu_shared_boot as shared
        correct = "LEARNER_MMIO id=010000ed write=12345678 read=edcba987"
        with patch.object(shared.lab, "oracle", return_value={"device_readback": False, "exit_zero": True}), \
             patch.object(shared.stock, "byte_check", return_value=True) as serial:
            self.assertTrue(shared.check_phase("wrong", "step3", shared.WRONG_ROW, {}, None)[1])
            self.assertFalse(shared.check_phase("wrong", "step3", correct, {}, None)[1])
            serial.return_value = False
            self.assertFalse(shared.check_phase("wrong", "step3", shared.WRONG_ROW, {}, None)[1])
