import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


class EduF4Order(unittest.TestCase):
    def test_order_and_fail_closed(self):
        source = Path(__file__).with_name("edu_f4_flow_test.c")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "f4-test"
            subprocess.run(
                [*shlex.split(os.environ.get("CC", "cc")), "-std=c11",
                 "-Wall", "-Wextra", "-Werror", "-pedantic", str(source),
                 "-o", str(exe)],
                check=True, timeout=30,
            )
            subprocess.run([str(exe)], check=True, timeout=5)
