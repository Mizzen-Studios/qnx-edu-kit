"""Pinned split-host adapter; the installed controller owns SDK guest lifecycle."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

import learner_lab as lab
import learner_stock as stock
from stock_build_owner import CAPS, no_qemu
import stock_lease as lease

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "docs/acceptance/coherent-stock-20261113"
WRONG_ROW = "LEARNER_MMIO id=010000ed write=12345679 read=edcba986"


class SplitHost:
    def __init__(self, work, pinned):
        raw = os.environ.get("EDU_CONTROLLER")
        if not raw or not Path(raw).is_absolute():
            raise ValueError("set EDU_CONTROLLER to the existing absolute capped controller path")
        self.controller = lab.external(raw)
        self.share = self.controller.parent / "shared"
        self.guest_env = os.environ.get("EDU_SDP_ENV", "/home/qnx/qnx800/qnxsdp-env.sh")
        if not Path(self.guest_env).is_absolute():
            raise ValueError("EDU_SDP_ENV must be an absolute SDK guest path")
        if not self.controller.is_file() or not (self.share / "queue").is_dir():
            raise ValueError("missing existing controller or queue")
        if work is None or work.parent != self.share.resolve() or work == self.share / "queue":
            raise ValueError("EDU_WORK must be a direct external child of the controller share")
        if not pinned:
            raise ValueError("split-host requires --pinned; it never generates stock")
        self.work = work
        self.pinned = lab.external(pinned)
        stock.stock_inputs(self.pinned)

    def idle(self):
        if not no_qemu() or not lease.queue_clear(self.controller.parent):
            raise ValueError("QEMU active or unresolved SDK queue; inspect without retry")

    @contextmanager
    def slot(self):
        if os.environ.get("EDU_SPLIT_APPROVED") != "1":
            raise ValueError("native work requires operator review and EDU_SPLIT_APPROVED=1")
        if os.environ.get("EDU_LEASE_PATH") != str(lease.LOCK):
            raise ValueError(f"split-host execution requires EDU_LEASE_PATH={lease.LOCK}")
        if os.environ.get("EDU_STOCK_LEASE_FD") is not None or os.environ.get("EDU_STOCK_LOCAL_LOCK") is not None:
            raise ValueError("split-host owns the canonical lock; remove inherited lease and lock overrides")
        if lease.LOCK.resolve(strict=True) != lease.LOCK or not lease.LOCK.is_file():
            raise ValueError("canonical lease must already exist as a regular, non-symlink file")
        fd = lease.acquire(lease.LOCK)
        try:
            self.idle()
            yield fd
            self.idle()
        finally:
            os.close(fd)

    def validate_offline(self):
        import edu_offline_sdk
        edu_offline_sdk.validate(self.controller.parent, self.work)

    def build_case(self):
        self.idle()
        available_kib = next(int(line.split()[1]) for line in
                             Path("/proc/meminfo").read_text().splitlines()
                             if line.startswith("MemAvailable:"))
        if available_kib * 1024 < 2147483648 + 67108864:
            raise ValueError("insufficient actual HOST memory headroom")
        case = Path(tempfile.mkdtemp(prefix="sdk-", dir=self.work))
        control = case / "control"
        control.mkdir()
        shared = case / "build"
        shared.mkdir()
        return case, shared

    def build(self, requests, fd, *, prebuild=False):
        case, shared = self.build_case()
        g = Path("/mnt/host") / shared.relative_to(self.share.resolve())
        for script in ("learner_lab.py", "learner_stock.py"):
            shutil.copyfile(ROOT / "scripts" / script, shared / script)
        # The 9p mapped-xattr mount needs guest search permission on the two
        # private parents; host mode 0700 is retained by the controller.
        lines = ["#!/bin/bash", "set -euo pipefail",
                 shlex.join(["chown", "qnx:qnx", str(g.parent.parent), str(g.parent)]),
                 shlex.join(["chown", "-R", "qnx:qnx", str(g)])]
        results = []
        for stage, source in requests:
            source = source.resolve(strict=True)
            key = source.stem if prebuild else stage
            snapshot = shared / (key + ".c")
            shutil.copyfile(source, snapshot)
            out = shared / key
            lines.append(shlex.join(["runuser", "-u", "qnx", "--", "env", "HOME=/home/qnx", "python3",
                                     str(g / "learner_stock.py"), "build", "--stage", stage,
                                     "--source", str(g / snapshot.name), "--out", str(g / key),
                                     "--sdp-env", self.guest_env]))
            results.append((stage, source, out))
        offline = self.run_build_job(case, lines, fd, offline_build=prebuild)
        for stage, source, out in results:
            manifest = stock.verify_inputs(source, out, stage)
            if manifest["build_driver_sha256"] != lab.sha(ROOT / "scripts/learner_stock.py"):
                raise ValueError("guest build driver binding mismatch")
            if not prebuild:
                stock.save(self.work / (stage + ".json"), {"source": str(source), "attempt": str(out)})
        if prebuild:
            stock.save(self.work / "offline-sdk.json",
                       dict(offline, build_job_rc=0, case=case.name))
        return results

    def run_build_job(self, case, lines, fd, *, offline_build):
        self.idle()
        control = case / "control"
        offline = None
        job = case / "job.sh"
        job.write_text("\n".join(lines) + "\n")
        env = dict(os.environ, EDU_STOCK_LEASE_FD=str(fd))
        controller = self.controller
        if offline_build:
            import edu_offline_sdk
            controller = edu_offline_sdk.stage(self.controller.parent, case)
            env["EDU_LAB_DIR"] = str(case)
        job_error = None
        with (case / "owner.private.log").open("w") as log:
            owner = subprocess.Popen([sys.executable, str(ROOT / "scripts/stock_sdk_owner.py"),
                                      "--controller", str(controller), "--control", str(control)],
                                     env=env, pass_fds=(fd,), stdout=log, stderr=subprocess.STDOUT)
            try:
                end = time.monotonic() + 620
                while not (control / "SDK_READY").is_file():
                    if owner.poll() is not None or time.monotonic() >= end:
                        raise ValueError("SDK did not become ready; inspect original owner logs")
                    time.sleep(1)
                if owner.poll() is not None:
                    raise ValueError("SDK owner exited before dispatch")
                with (case / "queue.private.log").open("w") as queued:
                    subprocess.run([sys.executable, str(controller), "exec", str(job), "600"],
                                   env=env if offline_build else None, check=True, timeout=620, stdout=queued, stderr=subprocess.STDOUT)
            except (ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                if not offline_build:
                    raise
                job_error = exc
            finally:
                (control / "STOP").write_text("end EDU SDK phase\n")
                owner_rc = owner.wait(timeout=240)
        if offline_build:
            offline = edu_offline_sdk.verify_stop(case, owner_rc, CAPS)
            if job_error is not None:
                stock.save(case / "offline-build-failure.json",
                           dict(offline, build_job_rc=getattr(job_error, "returncode", None),
                                error_type=type(job_error).__name__))
                raise job_error
        receipt = json.loads((control / "sdk-owner.json").read_text())
        if (receipt.get("status") != "REQUESTED_STOP" or receipt.get("stopped_reaped") is not True
                or receipt.get("caps") != CAPS or receipt.get("shutdown_resource_breach")
                or receipt.get("owner_child_rc") != 0):
            raise ValueError("SDK stop/reap or caps not verified")
        self.idle()
        return offline

    def current(self, stage):
        state = json.loads((self.work / (stage + ".json")).read_text())
        source, out = Path(state["source"]), Path(state["attempt"])
        return source, out, stock.verify_inputs(source, out, stage)

    def run(self, stage, fd):
        self.idle()
        source, out, _ = self.current(stage)
        receipts = Path(tempfile.mkdtemp(prefix=stage + "-", dir=self.work))
        receipt = receipts / "native"
        names = ("EDU_STOCK_LEASE_FD", "EDU_NATIVE_LEASE")
        saved = {key: os.environ.get(key) for key in names}
        try:
            os.environ.update(EDU_STOCK_LEASE_FD=str(fd), EDU_NATIVE_LEASE="granted")
            rc = stock.run(source, out, self.pinned, receipt, stage)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.idle()
        # Store the receipt pointer separately from SDK-owned outputs.
        stock.save(self.work / (stage + "-native.json"), {
            "attempt": str(out), "receipt": str(receipt.with_suffix(".json"))
        })
        return rc, receipt

    def check(self, stage):
        _, out, manifest = self.current(stage)
        state = json.loads((self.work / (stage + "-native.json")).read_text())
        if Path(state["attempt"]) != out:
            raise ValueError("no observation for the current build")
        item = json.loads(Path(state["receipt"]).read_text())
        if any(item[k] != manifest[k] for k in ("source_sha256", "binary_sha256")):
            raise ValueError("receipt does not bind the current source/binary")
        print(json.dumps(item["checks"], indent=2))
        return 0 if item["success"] else 1

    def batch(self):
        with self.slot() as fd:
            self.work.mkdir(mode=0o700)
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT):
                raise ValueError("batch requires committed tracked sources")
            stock.save(self.work / "batch.json", {"tested_commit": revision, "status": "NOT_COMPLETE"})
            wrong = self.work / "wrong.c"
            shutil.copyfile(FIXTURES / "wrong.c", wrong)
            self.build([("step3", wrong)], fd)
            rc, receipt = self.run("step3", fd)
            verify_wrong(rc, receipt)
            if self.check("step3") != 1:
                raise ValueError("wrong step3 check must fail")
            correct = self.work / "correct.c"
            correct.write_bytes(correction(wrong.read_bytes()))
            self.build([("step3", correct), ("step6", FIXTURES / "finish.c")], fd)
            results = {"wrong": str(receipt)}
            for stage in ("step3", "step6"):
                rc, receipt = self.run(stage, fd)
                if rc != 0 or self.check(stage) != 0:
                    raise ValueError(f"{stage} did not PASS; stop, no retry")
                results[stage] = str(receipt)
        stock.save(self.work / "batch.json", {"tested_commit": revision, "status": "PASS", "results": results})


def correction(source):
    token = b"UINT32_C(0x12345679)"
    if source.count(token) != 1:
        raise ValueError("unexpected wrong-source token count")
    return source.replace(token, b"UINT32_C(0x12345678)")


def verify_wrong(rc, receipt):
    result = json.loads(receipt.with_suffix(".json").read_text())
    output = receipt.with_suffix(".log").read_text().splitlines()
    if (rc != 1 or result["success"] or result["error"] is not None
            or {k for k, ok in result["checks"].items() if not ok} != {"device_readback"}
            or output.count(WRONG_ROW) != 1 or output.count("LEARNER_RC=0") != 1):
        raise ValueError("wrong step3 was not the expected sole readback failure; stop")


def dispatch(args, work):
    host = SplitHost(work, args.pinned)
    if args.action in ("doctor", "image"):
        print("READY: controller files and historical stock hashes verified; SDK and native NOT_RUN")
        return 0
    if args.action == "accept-f1":
        if work.exists():
            raise ValueError("batch requires a new private case")
        if args.shared_boot:
            host.validate_offline()
            if args.execute:
                from edu_shared_boot import batch
                batch(host)
            else:
                print("PLAN ONLY: one offline SDK prebuild with verified clean shutdown before one shared target boot; one canonical lease; wrong → corrected → step6; no retry")
            return 0
        if not args.execute:
            print("PLAN ONLY: one canonical lease; SDK wrong build → reap → wrong step3;"
                  " SDK correct + step6 builds → reap → correct step3 → step6; no retry")
            return 0
        host.batch()
        return 0
    if args.action == "check":
        return host.check(args.step)
    with host.slot() as fd:
        work.mkdir(mode=0o700, exist_ok=True)
        stat = work.stat()
        if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
            raise ValueError("split-host work must be private and owned by this operator")
        if args.action == "build":
            host.build([(args.step, args.source)], fd)
            return 0
        return host.run(args.step, fd)[0]
