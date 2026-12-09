import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.edu_f3_observation import held_write


class GuestOwnerOnHost(unittest.TestCase):
    def test_fixed_protocol_and_child_cleanup(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            source = Path(__file__).resolve().parents[1] / "native" / "edu_f3_owner.c"
            subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", str(source), "-o", str(root / "owner")],
                           check=True, timeout=30)
            for name, contents in (("edu_async", "exec sleep 30"),
                                   ("edu_async_client", '[ "$2" = PROCESS_DEATH ] && exit 3; exit 0')):
                child = root / name
                child.write_text("#!/bin/sh\n" + contents + "\n")
                child.chmod(0o700)
            def run(commands):
                return subprocess.run(["./owner", "--owned-f3"], cwd=root, input=commands,
                                      capture_output=True, text=True, timeout=8)
            refused = run("start-replacement\n")
            self.assertEqual(refused.returncode, 2)
            self.assertEqual(refused.stderr.strip(), "EDU F3 OWNER abort")
            self.assertFalse((root / "new.log").exists())
            (root / "owner.log").rename(root / "refused.log")
            good = run("start-trap\nstart-observer\nstop-trap\ncollect-observer\n"
                       "start-replacement\nstart-reader\ncollect-reader\nstop-replacement\n")
            self.assertEqual(good.returncode, 0, (good.stdout, good.stderr))
            rows = good.stdout.splitlines()
            self.assertEqual(len(rows), 8)
            for start, stop in ((0, 2), (1, 3), (4, 7), (5, 6)):
                self.assertEqual(rows[start].split()[4], rows[stop].split()[4])
                self.assertTrue(rows[stop].endswith("errno=0"))
            self.assertIn("kind=exit code=3 errno=0", rows[3])
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            subprocess.run([os.environ.get("CC", "cc"), "-std=c11", str(source),
                            "-o", str(root / "owner")], check=True, timeout=30)
            for name, contents in (("edu_async", "exec sleep 30"), ("edu_async_client", "exit 3")):
                child = root / name
                child.write_text("#!/bin/sh\n" + contents + "\n")
                child.chmod(0o700)
            with subprocess.Popen(["./owner", "--owned-f3"], cwd=root, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
                try:
                    def start(command):
                        proc.stdin.write(command + "\n")
                        proc.stdin.flush()
                        return int(proc.stdout.readline().split()[4].split("=")[1])

                    driver = start("start-trap")
                    writer = start("start-observer")
                    proc.stdout.close()
                    proc.stderr.close()
                    proc.stdin.write("stop-trap\n")
                    proc.stdin.close()
                    self.assertEqual(proc.wait(timeout=8), 2)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            receipt = (root / "owner.log").read_text()
            self.assertIn(f"step=stop-trap pid={driver} kind=signal code=9 errno=0 send_errno=0", receipt)
            self.assertIn("EDU F3 OWNER abort", receipt)
            self.assertIn(f"step=abort-observer pid={writer} kind=exit code=3 errno=0", receipt)
            self.assertNotIn("unconfirmed", receipt)
            for pid in (driver, writer):
                self.assertFalse(Path(f"/proc/{pid}").exists(), f"child {pid} was not reaped")

    def test_held_evidence(self):
        trap = "EDU ASYNC trap missing MsgReply seq=1 result=3628800 ack=00000000"
        waiting = "EDU CLIENT waiting pid=101 input=10"
        threads = "101 1 edu_async_client 10r REPLY 100"
        self.assertEqual(held_write(trap, waiting, threads, observer_pid=101), threads)
        for rows in ((trap, waiting, threads.replace("REPLY", "RUNNING")),
                     (trap+"\n"+trap, waiting, threads),
                     (trap, waiting+"\ndone", threads),
                     (trap, waiting, "1101 1 edu_async_client REPLY 100"),
                     (trap, waiting, threads+"\n"+threads)):
            with self.assertRaises(ValueError):
                held_write(*rows, observer_pid=101)
