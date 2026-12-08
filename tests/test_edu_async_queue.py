import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


class EduAsyncQueue(unittest.TestCase):
    def test_compiled_fifo_capacity_and_cancellation(self):
        source = Path(__file__).with_name("edu_async_queue_test.c")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "queue-test"
            subprocess.run(
                [*shlex.split(os.environ.get("CC", "cc")), "-std=c11",
                 "-Wall", "-Wextra", "-Werror", "-pedantic", str(source),
                 "-o", str(exe)],
                check=True, timeout=30,
            )
            subprocess.run([str(exe)], check=True, timeout=5)
