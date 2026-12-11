import copy
import unittest

from tools.edu_f3_gate import ORDER, _supervise, digest, replay, supervise

PINS = dict(source_commit="a"*40, stock_sha256="b"*64, driver_sha256="c"*64,
            observer_sha256="d"*64, owner_run="test", boot_id="test-boot")
RAW = b"EDU CLIENT waiting pid=21 input=10\nEDU F3 write pid=21 rc=-1 errno=77 interrupted=0\n"


class Owner:
    def __init__(self):
        self.raw = RAW
        self.calls = []
        self.rows = {name: dict(event=name, owner_run="test", boot_id="test-boot",
                                monotonic_ns=i+1) for i, name in enumerate(ORDER)}
        fields = (
            dict(pid=20, procnto_pid=1, source_commit=PINS["source_commit"],
                 stock_sha256=PINS["stock_sha256"], driver_readback_sha256=PINS["driver_sha256"]),
            dict(pid=21, state="REPLY", driver_pid=20, pre_result_errno=11,
                 qnx_eagain=11, trap_held_after_ack=True,
                 observer_readback_sha256=PINS["observer_sha256"],
                 driver_log="EDU ASYNC trap missing MsgReply seq=1 result=3628800 ack=00000000",
                 waiting_log="EDU CLIENT waiting pid=21 input=10",
                 pidin_threads="21 1 edu_async_client 10r REPLY 20"),
            dict(pid=20, signal="SIGKILL", exact_owned_child=True),
            dict(pid=20, wait_signal="SIGKILL", endpoint_absent=True, pid_absent=True),
            dict(pid=21, exit_status=3, signalled_by_owner=False, raw_sha256=digest(RAW)),
            dict(owned_exclusive_pci=True, raw_row="EDU F3 QUIESCENCE pid=22 "
                 "before=00000000,00000000,00000001 after=00000000,00000000,00000000 ok=1"),
            dict(pid=22, driver_readback_sha256=PINS["driver_sha256"]),
            dict(pid=22, sequence=1, ack=0, factorial=3628800),
            dict(pid=23, driver_pid=22, sequence=1, write_rc=3, input=10,
                 factorial=3628800, exit_status=0, observer_readback_sha256=PINS["observer_sha256"]),
            dict(children_reaped=True, endpoint_absent=True, guest_clean_shutdown=True,
                 owner_reaped=True, lease_released=True, procnto_pid=1,
                 stock_sha256=PINS["stock_sha256"]),
        )
        for name, values in zip(ORDER, fields):
            self.rows[name].update(values)

    def observe(self, name, *, deadline, **kwargs):
        self.calls.append(name)
        return copy.deepcopy(self.rows["kill_owned_driver" if name == "replay_driver_stop" else name])

    def observer_log(self):
        return self.raw

    def abort(self, *, deadline):
        self.calls.append("abort")


class EduF3Gate(unittest.TestCase):
    def run_policy(self, owner, clock=lambda: 100):
        return _supervise(owner, pins=PINS, errno_explanation={77: "synthetic only"}, clock=clock,
                         source="SYNTHETIC_HOST")

    def test_complete_sequence_never_claims_native_acceptance(self):
        owner = Owner()
        self.assertEqual(self.run_policy(owner)["native_acceptance"], "NOT_EVALUATED")
        self.assertEqual(tuple(owner.calls), (*ORDER[:2], "replay_driver_stop", *ORDER[3:]))
        self.assertNotIn("kill_owned_driver", owner.calls)

    def test_gates_stop_before_next_action(self):
        for event, field, bad, next_event in (
            ("first_ready", "boot_id", "other", "observer_reply"),
            ("observer_reply", "state", "RUNNING", "replay_driver_stop"),
            ("observer_reply", "driver_log", "missing ACK", "replay_driver_stop"),
            ("observer_reply", "waiting_log", "EDU CLIENT waiting pid=20 input=10", "replay_driver_stop"),
            ("observer_reply", "pidin_threads", "21 1 edu_async_client 10r RUNNING REPLY", "replay_driver_stop"),
            ("observer_reply", "pre_result_errno", 0, "replay_driver_stop"),
            ("kill_owned_driver", "exact_owned_child", False, "observer_exit"),
            ("old_driver_gone", "wait_signal", None, "observer_exit"),
            ("old_driver_gone", "endpoint_absent", False, "observer_exit"),
            ("observer_exit", "raw_sha256", "bad", "replacement_quiescent"),
            ("replacement_quiescent", "owned_exclusive_pci", False, "replacement_ready"),
            ("replacement_ready", "pid", 20, "replacement_irq"),
            ("replacement_irq", "ack", 1, "replacement_result"),
            ("replacement_result", "pid", 21, "cleanup"),
        ):
            with self.subTest(event=event):
                owner = Owner()
                owner.rows[event][field] = bad
                with self.assertRaises(ValueError):
                    self.run_policy(owner)
                self.assertNotIn(next_event, owner.calls)
                self.assertNotIn("kill_owned_driver", owner.calls)
                self.assertEqual(owner.calls[-1], "abort")

    def test_interrupted_write_never_restarts(self):
        owner = Owner()
        owner.raw = RAW.replace(b"interrupted=0", b"interrupted=1")
        owner.rows["observer_exit"]["raw_sha256"] = digest(owner.raw)
        with self.assertRaises(ValueError):
            self.run_policy(owner)
        self.assertNotIn("replacement_quiescent", owner.calls)

    def test_late_first_ready_aborts(self):
        owner = Owner()
        ticks = iter([0, 0, 0, 16, 16])
        with self.assertRaises(ValueError):
            self.run_policy(owner, lambda: next(ticks))
        self.assertEqual(owner.calls, ["first_ready", "abort"])

    def test_native_source_needs_independent_rows_before_stop(self):
        owner = Owner()
        pins = dict(PINS, qnx_sigkill=9, owner_sha256="e"*64)
        owner.rows["first_ready"]["owner_readback_sha256"] = pins["owner_sha256"]
        owner.rows["observer_reply"].update(driver_log="", waiting_log="", pidin_threads="")
        with self.assertRaises(ValueError):
            supervise(owner, pins=pins, errno_explanation={77: "test only"},
                      clock=lambda: 100)
        self.assertEqual(owner.calls, ["first_ready", "observer_reply", "abort"])

    def test_inconsistent_raw_wait_refuses_replacement(self):
        owner = Owner()
        pins = dict(PINS, qnx_sigkill=9, owner_sha256="e"*64)
        owner.rows["first_ready"]["owner_readback_sha256"] = pins["owner_sha256"]
        owner.rows["old_driver_gone"]["owner_row"] = (
            "EDU F3 OWNER step=stop-trap pid=20 kind=exit code=9 errno=0")
        with self.assertRaises(ValueError):
            supervise(owner, pins=pins, errno_explanation={77: "test only"},
                      clock=lambda: 100)
        self.assertIn("kill_owned_driver", owner.calls)
        self.assertNotIn("replacement_quiescent", owner.calls)
        self.assertEqual(owner.calls[-1], "abort")

    def test_qnx_review_requires_owner_and_final_wait_rows(self):
        for event, key, expected in (
            ("first_ready", "owner_readback_sha256", "owner ELF"),
            ("replacement_result", "owner_row", "owner child status"),
            ("cleanup", "replacement_owner_row", "owner child status"),
        ):
            with self.subTest(event=event):
                owner = Owner()
                pins = dict(PINS, qnx_sigkill=9, owner_sha256="e"*64)
                owner.rows["first_ready"]["owner_readback_sha256"] = pins["owner_sha256"]
                owner.rows["old_driver_gone"]["owner_row"] = "EDU F3 OWNER step=stop-trap pid=20 kind=signal code=9 errno=0"
                owner.rows["observer_exit"]["owner_row"] = "EDU F3 OWNER step=collect-observer pid=21 kind=exit code=3 errno=0"
                owner.rows["replacement_result"]["owner_row"] = "EDU F3 OWNER step=collect-reader pid=23 kind=exit code=0 errno=0"
                owner.rows["cleanup"]["replacement_owner_row"] = "EDU F3 OWNER step=stop-replacement pid=22 kind=signal code=9 errno=0"
                self.assertEqual(supervise(owner, pins=pins, errno_explanation={77: "fixture"},
                                           clock=lambda: 100)["native_acceptance"], "NOT_EVALUATED")
                del owner.rows[event][key]
                with self.assertRaisesRegex(ValueError, expected):
                    supervise(owner, pins=pins, errno_explanation={77: "fixture"}, clock=lambda: 100)

    def test_missing_or_null_early_wait_refuses_before_replacement(self):
        for event in ("old_driver_gone", "observer_exit"):
            for null in (False, True):
                with self.subTest(event=event, null=null):
                    owner = Owner()
                    pins = dict(PINS, qnx_sigkill=9, owner_sha256="e"*64)
                    owner.rows["first_ready"]["owner_readback_sha256"] = pins["owner_sha256"]
                    if event == "observer_exit":
                        owner.rows["old_driver_gone"]["owner_row"] = "EDU F3 OWNER step=stop-trap pid=20 kind=signal code=9 errno=0"
                    if null:
                        owner.rows[event]["owner_row"] = None
                    with self.assertRaisesRegex(ValueError, "owner child status"):
                        supervise(owner, pins=pins, errno_explanation={77: "fixture"},
                                  clock=lambda: 100)
                    self.assertEqual(owner.calls[-1], "abort")
                    self.assertNotIn("replacement_quiescent", owner.calls)

    def test_corrupted_capture_framing_refuses_before_stop(self):
        owner = Owner()
        owner.rows["observer_reply"]["pidin_threads"] = (
            "header\v" + owner.rows["observer_reply"]["pidin_threads"])
        with self.assertRaisesRegex(ValueError, "invalid F3 capture framing"):
            self.run_policy(owner)
        self.assertEqual(owner.calls, ["first_ready", "observer_reply", "abort"])

    def test_synthetic_replay_does_not_require_owner(self):
        owner = Owner()
        receipt = replay(list(owner.rows.values()), RAW, pins=PINS,
                         errno_explanation={77: "test only"})
        self.assertEqual(receipt["observation"]["source"], "SYNTHETIC_HOST")
        self.assertEqual(owner.calls, [])
