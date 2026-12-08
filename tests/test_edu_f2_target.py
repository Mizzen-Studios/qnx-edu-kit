"""F2 harness oracle tests; no native process or lease."""
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import edu_f2_target as f2


class F2Target(unittest.TestCase):
    def test_stock_machine_identity_is_not_elf_isa(self):
        f2.require_target_identity("F2_DIR_RC=0\r\nF2_TARGET QNX 8.0.0 x86pc\r\n")
        for target in ("F2_TARGET QNX 8.0.0 x86_64", "F2_TARGET Linux 8.0.0 x86pc"):
            with self.assertRaises(ValueError):
                f2.require_target_identity("F2_DIR_RC=0\n" + target)

    def test_oracle_requires_exact_complete_rows(self):
        f2.require("ignored\r\nF2_FIRST_RC=0\r\n", "F2_FIRST_RC=0")
        for output in ("# echo F2_FIRST_RC=0", "F2_FIRST_RC=01", "F2_FIRST_RC=1"):
            with self.assertRaises(ValueError):
                f2.require(output, "F2_FIRST_RC=0")

    def test_guest_shell_commands_parse_and_fail_closed(self):
        seen = []
        ready = "\n".join([
            "F2_PATH_FREE", "F2_DRIVER=12", "F2_ALIVE=0",
            "EDU IRQ metadata api=10 config=11 pin=1 mode=pci-line",
            "EDU ASYNC ready irq=11 capacity=8", "12 1 edu_async", "12 2 edu_async",
        ])
        def request(name, **kwargs):
            subprocess.run(["sh", "-n"], input=kwargs["text"], text=True, check=True)
            seen.append(name)
            return {"output": ready if name == "normal-start" else "F2_FIRST_RC=1"}
        with self.assertRaisesRegex(ValueError, "F2_FIRST_RC=0"):
            f2.exercise(request)
        self.assertEqual(seen, ["normal-start", "normal"])
