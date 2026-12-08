"""Host fixtures only: no controller start, lease, or QEMU."""
from contextlib import nullcontext
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import edu  # establishes scripts/ imports, as in the CLI
import edu_offline_sdk as offline
import edu_shared_boot as shared
from edu_split import CAPS, SplitHost

EVENT = {"event": "SHUTDOWN", "data": {"guest": True, "reason": "guest-shutdown"}}
CAP = {"return": {}, "id": "qmp_capabilities"}
ACK = {"return": {}, "id": "system_powerdown"}


class OfflineSDK(unittest.TestCase):
    def test_private_controller_preserves_original_and_queue(self):
        original = offline.CONTROLLER.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            guest = Path(tmp) / "guest"
            case = Path(tmp) / "case"
            guest.mkdir()
            case.mkdir()
            for name in ("guest.qcow2", "seed.iso"):
                (guest / name).write_text("asset")
            (guest / "shared").mkdir()
            private = offline.stage(guest, case)
            source = private.read_text()
            self.assertIn("'-nic','none','-snapshot'", source)
            self.assertNotIn("virtio-net", source)
            self.assertNotIn("request('quit')", source)
            self.assertIn("elif mode=='stop': powerdown(p)", source)
            self.assertEqual((case / "shared").resolve(), guest / "shared")
            self.assertEqual((case / "guest.qcow2").resolve(), guest / "guest.qcow2")
        self.assertEqual(offline.CONTROLLER.read_bytes(), original)

    def test_qmp_requires_ack_and_guest_originated_shutdown(self):
        host_quit = {"event": "SHUTDOWN", "data": {"guest": False, "reason": "host-qmp-quit"}}
        for rows, accepted in [([CAP, ACK, EVENT], True), ([CAP, EVENT, ACK], True),
                               ([CAP, ACK], False), ([CAP, ACK, host_quit], False),
                               ([CAP, EVENT], False), ([CAP, {"id": "system_powerdown",
                                                               "error": {}}, EVENT], False)]:
            with self.subTest(rows=rows), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(offline.socket, "socket") as socket:
                case = Path(tmp)
                sock = socket.return_value.__enter__.return_value
                stream = sock.makefile.return_value.__enter__.return_value
                stream.readline.side_effect = io.BytesIO(b"".join(
                    (json.dumps(item) + "\n").encode() for item in [{"QMP": {}}, *rows])).readline
                if accepted:
                    offline.powerdown(case)
                    self.assertEqual(json.loads((case / "guest-shutdown.json").read_text()), EVENT)
                else:
                    with self.assertRaises(ValueError):
                        offline.powerdown(case)
                    self.assertFalse((case / "guest-shutdown.json").exists())
                sock.settimeout.assert_called_once_with(120)

    def test_zero_exit_and_custody_evidence_are_all_required(self):
        with tempfile.TemporaryDirectory() as temp:
            case = Path(temp)
            (case / "control").mkdir()
            argv = ["qemu-system-x86_64", "-nic", "none"]
            receipt = dict(status="REQUESTED_STOP", owner_child_rc=0, stop_rc=0,
                           stopped_reaped=True, caps=CAPS, nice=15, cmdline=" ".join(argv) + " ")
            for updates, exit_rc, owner_rc, event, args, allowed in [
                ({}, 0, 0, EVENT, argv, True),
                ({"stop_rc": None}, 0, 0, EVENT, argv, False),
                ({"stop_rc": 124}, 0, 0, EVENT, argv, False),
                ({"stop_error": "timeout"}, 0, 0, EVENT, argv, False),
                ({"reap_error": "timeout"}, 0, 0, EVENT, argv, False),
                ({"owner_child_rc": 143}, 0, 0, EVENT, argv, False),
                ({"shutdown_resource_breach": True}, 0, 0, EVENT, argv, False),
                ({"stopped_reaped": False}, 0, 0, EVENT, argv, False),
                ({}, 1, 0, EVENT, argv, False),
                ({}, 0, 1, EVENT, argv, False),
                ({}, 0, 0, {}, argv, False),
                ({}, 0, 0, EVENT, [*argv, "-netdev", "user"], False),
            ]:
                with self.subTest(updates=updates, exit_rc=exit_rc, owner_rc=owner_rc,
                                  event=event, args=args):
                    for path, value in [("control/sdk-owner.json", receipt | updates),
                                        ("exit.json", {"rc": exit_rc}),
                                        ("guest-shutdown.json", event),
                                        ("launch.json", {"args": args})]:
                        (case / path).write_text(json.dumps(value))
                    if allowed:
                        self.assertEqual(len(offline.verify_stop(case, owner_rc, CAPS)["sha256"]), 4)
                    else:
                        with self.assertRaises(ValueError):
                            offline.verify_stop(case, owner_rc, CAPS)


    def test_failed_build_or_shutdown_never_reaches_target(self):
        from subprocess import CalledProcessError, TimeoutExpired

        for failure in ("readiness", "queue", "owner-timeout", "shutdown"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                host = object.__new__(SplitHost)
                host.share = Path(tmp)
                host.controller = Path(tmp) / "guestctl.py"
                host.work = Path(tmp) / "fresh"
                host.pinned = Path(tmp)
                host.guest_env = "/mock/sdp"
                owner = MagicMock()
                owner.poll.return_value = None
                owner.wait.return_value = 0
                if failure == "owner-timeout":
                    owner.wait.side_effect = TimeoutExpired("owner", 240)

                def launch(argv, **kwargs):
                    control = Path(argv[-1])
                    self.assertEqual(kwargs["env"]["EDU_LAB_DIR"], str(control.parent))
                    if failure != "readiness":
                        (control / "SDK_READY").touch()
                    return owner

                with patch.object(shared.subprocess, "check_output", side_effect=["sha", b""]), \
                     patch.object(host, "slot", return_value=nullcontext(9)), \
                     patch.object(host, "idle"), \
                     patch("edu_split.subprocess.Popen", side_effect=launch), \
                     patch("edu_split.subprocess.run") as queue, \
                     patch("edu_split.time.monotonic", side_effect=[0, 621]), \
                     patch.object(offline, "verify_stop", side_effect=ValueError("shutdown failed") if failure == "shutdown" else None,
                                  return_value={}) as stop, \
                     patch.object(shared, "target") as target:
                    if failure == "queue":
                        queue.side_effect = CalledProcessError(124, "queue")
                    with self.assertRaises((ValueError, CalledProcessError, TimeoutExpired)):
                        shared.batch(host)
                    target.assert_not_called()
                    owner.wait.assert_called_once_with(timeout=240)
                    if failure == "readiness":
                        queue.assert_not_called()
                    else:
                        self.assertEqual(queue.call_args.kwargs["timeout"], 620)
                    self.assertEqual(stop.call_count, int(failure in ("readiness", "queue", "shutdown")))
                    self.assertEqual(json.loads((host.work / "shared-batch.json").read_text())["status"],
                                     "NOT_COMPLETE")
                    self.assertTrue(next(host.work.glob("sdk-*/control/STOP")).is_file())
