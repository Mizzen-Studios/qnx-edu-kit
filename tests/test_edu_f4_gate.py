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
        correct = dict(common, pid=101, started_ns=3, reaped_ns=9, observe_row_ns=4, pidin_start_ns=5,
                       pidin_end_ns=6, end_row_ns=7, pidin_exit_status=0,
                       pidin=b"101 800 800 800 800", log=b"""EDU F4 BEGIN mode=--correct-order bar=0x10000 irq=11 run_id=800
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
            (2, "pidin", b"101 800 0 800 800"), (2, "pidin_end_ns", 10),
            (2, "reaped_ns", 16_000_000_000), (2, "started_ns", 2),
            (2, "node_absent_after", False),
        ):
            with self.subTest(key=key):
                data = self.rows()
                data[target][key] = value
                with self.assertRaises(ValueError):
                    evaluate(*data)
