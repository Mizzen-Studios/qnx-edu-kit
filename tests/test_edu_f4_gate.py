import unittest

from tools.edu_f4_gate import evaluate


class F4Gate(unittest.TestCase):
    def rows(self):
        pins = dict(elf_sha256="a"*64, stock_sha256="b"*64, inventory_sha256="c"*64,
                    owner_run="fixture", boot_id="test", identity=800, bar=0x10000, irq=11, eperm=1)
        common = dict({k: v for k, v in pins.items() if k not in ("identity", "bar", "irq", "eperm")},
                      node_absent_before=True, node_absent_after=True, owned_child=True,
                      reaped=True, forced_stop=False, exit_status=0)
        wrong = dict(common, pid=100, started_ns=1, reaped_ns=2, log=b"""EDU F4 BEGIN mode=--wrong-order bar=0x10000 irq=11 run_id=800
EDU F4 ability_seal errno=0
EDU F4 resmgr_attach errno=1
EDU F4 END result=0
""")
        sample = dict(pid=101, observe_row_ns=4, boot_id=pins["boot_id"], owner_run=pins["owner_run"],
                      started_ns=5, finished_ns=6, exit_status=0, output=b"101 800 800 800 800")
        correct = dict(common, pid=101, started_ns=3, reaped_ns=9, observe_row_ns=4,
                       end_row_ns=7, credential_sample=sample, log=b"""EDU F4 BEGIN mode=--correct-order bar=0x10000 irq=11 run_id=800
EDU F4 ability_seal errno=0
EDU F4 resmgr_attach errno=0
EDU F4 credential_drop errno=0
EDU F4 thread_io_level_1 errno=0
EDU F4 bar0_page errno=0
EDU F4 adjacent_page errno=1
EDU F4 OBSERVE pid=101 uid=800 euid=800 gid=800 egid=800
EDU F4 END result=0
""")
        return pins, wrong, correct

    def test_review_only(self):
        self.assertEqual(evaluate(*self.rows())["native_acceptance"], "NOT_EVALUATED")

    def test_refusals(self):
        for target, key, value in (
            (1, "forced_stop", True), (1, "log", b"EDU F4 END result=0\n"),
            (2, "log", b""), (2, "elf_sha256", "d"*64), (2, "pid", 100),
            (2, "credential_sample", None),
            (2, "reaped_ns", 16_000_000_000), (2, "started_ns", 2),
            (2, "node_absent_after", False),
        ):
            with self.subTest(key=key):
                data = self.rows()
                data[target][key] = value
                with self.assertRaises(ValueError):
                    evaluate(*data)

    def test_credential_sample_must_match_this_window(self):
        for field, value in (
            ("pid", 100), ("boot_id", "other"), ("owner_run", "other"),
            ("observe_row_ns", 3), ("started_ns", 4), ("finished_ns", 7),
            ("finished_ns", 5), ("finished_ns", 6.0), ("exit_status", False),
            ("exit_status", 1), ("output", b"101 800 0 800 800"),
            ("output", b"101 800 800 800 800\n101 800 800 800 800"),
        ):
            with self.subTest(field=field, value=value):
                pins, wrong, correct = self.rows()
                correct["credential_sample"][field] = value
                with self.assertRaises(ValueError):
                    evaluate(pins, wrong, correct)

    def test_late_end_cannot_extend_five_second_credential_window(self):
        pins, wrong, correct = self.rows()
        correct.update(end_row_ns=6_000_000_000, reaped_ns=7_000_000_000)
        # Even though END has not been read, OBSERVE + five seconds has elapsed.
        correct["credential_sample"]["finished_ns"] = correct["observe_row_ns"] + 5_000_000_000
        with self.assertRaisesRegex(ValueError, "five-second"):
            evaluate(pins, wrong, correct)

    def test_credential_header_must_match_independent_pin(self):
        pins, wrong, correct = self.rows()
        pins["pidin_header"] = b"PID UID EUID GID EGID"
        fields = correct["credential_sample"]
        fields["output"] = pins["pidin_header"] + b"\n" + fields["output"]
        self.assertEqual(evaluate(pins, wrong, correct)["native_acceptance"], "NOT_EVALUATED")
        fields["output"] = fields["output"].replace(b"UID EUID", b"EUID UID")
        with self.assertRaisesRegex(ValueError, "pidin header mismatch"):
            evaluate(pins, wrong, correct)

    def test_malformed_credential_header_pins_fail_closed(self):
        for header in (False, "PID UID EUID GID EGID", b" ", b"PID UID\nEUID GID EGID"):
            with self.subTest(header=header):
                pins, wrong, correct = self.rows()
                pins["pidin_header"] = header
                with self.assertRaisesRegex(ValueError, "invalid pidin header pin"):
                    evaluate(pins, wrong, correct)

    def test_application_log_requires_raw_bytes(self):
        for invalid in (None, "not raw bytes", bytearray(b"not immutable")):
            with self.subTest(invalid=invalid):
                pins, wrong, correct = self.rows()
                wrong["log"] = invalid
                with self.assertRaisesRegex(ValueError, "missing raw application log"):
                    evaluate(pins, wrong, correct)

    def test_application_log_line_framing(self):
        pins, wrong, correct = self.rows()
        wrong["log"] = wrong["log"].replace(b"\n", b"\r\n")
        evaluate(pins, wrong, correct)
        for separator in (b"\v", b"\f", b"\r", b"\x1c", b"\xff"):
            pins, wrong, correct = self.rows()
            wrong["log"] = wrong["log"].replace(b"\n", separator)
            with self.assertRaisesRegex(ValueError, "invalid application log framing"):
                evaluate(pins, wrong, correct)

    def test_credential_sample_framing(self):
        pins, wrong, correct = self.rows()
        pins["pidin_header"] = b"PID UID EUID GID EGID"
        sample = correct["credential_sample"]
        sample["output"] = pins["pidin_header"] + b"\r\n" + sample["output"]
        evaluate(pins, wrong, correct)
        sample["output"] = sample["output"].replace(b"\r\n", b"\r")
        with self.assertRaisesRegex(ValueError, "invalid credential sample framing"):
            evaluate(pins, wrong, correct)
