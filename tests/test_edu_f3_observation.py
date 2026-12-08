"""Synthetic host-only observer checks; never access /dev/edu or launch QNX."""
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.edu_f3_observation import write_observation

ROOT = Path(__file__).resolve().parents[1]
WAIT = "EDU CLIENT waiting pid=42 input=10"
FAILED = "EDU F3 write pid=42 rc=-1 errno=999 interrupted=0"


class ReceiptTests(unittest.TestCase):
    def parse(self, rows, status=3):
        return write_observation("\r\n".join(rows), observer_pid=42, exit_status=status,
                                 source="SYNTHETIC_HOST")

    def test_opaque_target_errno_and_unverified_status(self):
        receipt = self.parse([WAIT, FAILED])
        self.assertEqual(receipt["errno"], 999)
        self.assertEqual(receipt["outcome"], "FAILED_WRITE")
        self.assertEqual(receipt["native_acceptance"], "NOT_EVALUATED")
        self.assertEqual(receipt["raw_observer_rows"], [WAIT, FAILED])

    def test_target_reports_interruption_without_host_errno_mapping(self):
        receipt = self.parse([WAIT, FAILED.replace("interrupted=0", "interrupted=1")])
        self.assertEqual(receipt["outcome"], "INTERRUPTED_WRITE")

    def test_missing_malformed_wrong_pid_duplicate_and_cancel_result(self):
        for rows in ([WAIT], [FAILED, WAIT], [WAIT, FAILED, FAILED],
                     [WAIT, FAILED.replace("pid=42", "pid=43")],
                     [WAIT, FAILED.replace("errno=999", "errno=0")],
                     [WAIT, "EDU CLIENT EINTR input=10"],
                     [WAIT, "EDU CLIENT result=3628800 input=10 write_bytes=3"]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.parse(rows)

    def test_shell_status_is_not_syscall_result(self):
        for status in (0, 1, 2, 4, 130):
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.parse([WAIT, FAILED], status)

    def test_cli_writes_json_fragment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic-host.txt"
            path.write_text(f"{WAIT}\n{FAILED}\n")
            proc = subprocess.run(
                [sys.executable, "tools/edu_f3_observation.py", str(path),
                 "--observer-pid", "42", "--exit-status", "3", "--source", "SYNTHETIC_HOST"],
                cwd=ROOT, capture_output=True, text=True, check=True, timeout=5)
        self.assertEqual(json.loads(proc.stdout), self.parse([WAIT, FAILED]))


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("cc"),
                     "SYNTHETIC_HOST requires Linux and cc with linker wraps")
class SyntheticHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.observer = Path(tmp.name) / "edu_async_client"
        subprocess.run(
            ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
             "native/edu_async_client.c", "tests/edu_f3_synthetic_host.c",
             "-Wl,--wrap=open", "-Wl,--wrap=read", "-o", str(cls.observer)],
            cwd=ROOT, check=True, timeout=10)

    def observe(self, reader_present):
        reader, writer = os.pipe()
        try:
            if not reader_present:
                os.close(reader)
                reader = None
            with subprocess.Popen(
                [str(self.observer), "10", "PROCESS_DEATH"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                pass_fds=(writer,), env=dict(os.environ, EDU_F3_TEST_PIPE=str(writer)),
            ) as proc:
                try:
                    stdout, stderr = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise
                self.assertEqual(stderr, "")
                return write_observation(stdout, observer_pid=proc.pid,
                                         exit_status=proc.returncode, source="SYNTHETIC_HOST")
        finally:
            if reader is not None:
                os.close(reader)
            os.close(writer)

    def test_real_linux_epipe_when_pipe_reader_gone(self):
        receipt = self.observe(reader_present=False)
        self.assertEqual((receipt["return_value"], receipt["errno"]), (-1, errno.EPIPE))
        self.assertEqual(receipt["outcome"], "FAILED_WRITE")

    def test_real_successful_write_is_unexpected_and_never_reads(self):
        receipt = self.observe(reader_present=True)
        self.assertEqual((receipt["return_value"], receipt["errno"]), (3, None))
        self.assertEqual(receipt["outcome"], "UNEXPECTED_WRITE")
