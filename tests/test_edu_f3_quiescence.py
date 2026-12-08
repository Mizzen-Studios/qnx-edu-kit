import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


class EduF3Quiescence(unittest.TestCase):
    def test_order_and_fail_closed(self):
        source = Path(__file__).with_name("edu_f3_quiescence_test.c")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "f3-test"
            subprocess.run(
                [*shlex.split(os.environ.get("CC", "cc")), "-std=c11",
                 "-Wall", "-Wextra", "-Werror", "-pedantic", "-I", str(source.parent.parent / "native"), str(source),
                 "-o", str(exe)],
                check=True, timeout=30,
            )
            subprocess.run([str(exe)], check=True, timeout=5)
