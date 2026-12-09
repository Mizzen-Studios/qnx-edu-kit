"""F1 consolidated lane: prebuilt ELFs, sequential observations in one boot."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from edu_split import FIXTURES, WRONG_ROW, correction
import learner_lab as lab
import learner_stock as stock

ROOT = Path(__file__).resolve().parents[1]
PHASES = (("wrong", "step3", "eduf1wrong"), ("correct", "step3", "eduf1correct"),
          ("finish", "step6", "eduf1finish"))
CAPS = {"cpu.max": "100000 100000", "memory.max": "2147483648", "memory.swap.max": "0"}


def label_slog(source, label):
    # Process exit need not remove retained slog2 sets; isolate by source-bound name.
    token = b'"edu_learner"'
    if source.count(token) != 1:
        raise ValueError("unexpected slog2 label count")
    return source.replace(token, b'"' + label.encode("ascii") + b'"')


def check_phase(phase, stage, output, manifest, control):
    rows = output.replace("\r", "").splitlines()
    checks = (lab.dev_edu_oracle(output, manifest) if stage == "step6"
              else lab.oracle(output, manifest))
    checks["serial_bytes_verified"] = stock.byte_check(control, manifest, phase + "-readback")
    if stage == "step6":
        checks["explicit_stock_irq"] = rows.count("EDU IRQ metadata api=10 config=11 pin=1 mode=pci-line") == 1
        checks["pathname_released"] = rows.count("F1_PATH_RELEASED") == 1
        checks["pathname_initially_free"] = rows.count("F1_PATH_FREE") == 1
        checks["daemon_reaped"] = sum(re.fullmatch(r"LEARNER_DAEMON_EXIT=[0-9]+", line) is not None
                                      for line in rows) == 1
    failures = {key for key, passed in checks.items() if not passed}
    if phase == "wrong":
        expected = failures == {"device_readback"} and rows.count(WRONG_ROW) == 1
    else:
        expected = not failures
    return checks, expected


def observe(request, phase, stage, label, source, bundle, control):
    manifest = stock.verify_inputs(source, bundle, stage)
    target = "/data/edu-f1/" + phase
    request(phase + "-transfer", kind="transfer", source=str(bundle / "learner_bin"),
            sha256=manifest["binary_sha256"], target=target)
    request(phase + "-readback", kind="send",
            text=f"echo STOCK_BYTES_BEGIN; od -An -v -tx1 {target}; echo STOCK_BYTES_END",
            marker="STOCK_BYTES_END", timeout=45)
    if not stock.byte_check(control, manifest, phase + "-readback"):
        raise ValueError("ELF readback mismatch; do not execute " + phase)

    begin = (f"chmod 700 {target}; echo LEARNER_BIND source={manifest['source_sha256']} "
             f"binary={manifest['binary_sha256']}; "
             'echo "EDU TARGET $(uname -s) $(uname -r) $(uname -m)"; ')
    if stage == "step6":
        action = (f'if test ! -e /dev/edu; then echo F1_PATH_FREE; {target} --pci-line '
                  '> /data/edu-f1/finish.log 2>&1 & learner_pid=$!; '
                  'result_rc=1; if waitfor /dev/edu 5; then printf "10\\n" > /dev/edu; w=$?; '
                  'value=$(cat /dev/edu); r=$?; echo "LEARNER_DEV_EDU write_rc=$w read_rc=$r result=$value"; '
                  'if test "$w:$r:$value" = 0:0:3628800; then result_rc=0; fi; fi; '
                  'kill "$learner_pid"; wait "$learner_pid"; echo LEARNER_DAEMON_EXIT=$?; '
                  'if test ! -e /dev/edu; then echo F1_PATH_RELEASED; fi; '
                  'cat /data/edu-f1/finish.log; else result_rc=2; fi; ')
    else:
        action = target + "; result_rc=$?; "
    marker = "F1_DONE_" + phase
    finish = (f"echo LEARNER_SLOG2_BEGIN; slog2info -b {label}; "
              "echo LEARNER_SLOG2_END rc=$?; echo LEARNER_RC=$result_rc; echo " + marker)
    result = request(phase + "-observe", kind="send",
                     text=begin + action + finish, marker=marker, timeout=45)
    output = result["output"]
    checks, expected = check_phase(phase, stage, output, manifest, control)
    checks["inputs_unchanged"] = stock.verify_inputs(source, bundle, stage) == manifest
    return output, dict(manifest, phase=phase, checks=checks, expected=expected and checks["inputs_unchanged"],
                        oracle_pass=all(checks.values()), started=result["started"], finished=result["ended"],
                        output_sha256=lab.sha(control / (phase + "-observe.result.json")))


def target(work, pinned, bundles, fd, revision):
    if Path("/home/ubuntu/qnx-host").exists():
        raise ValueError("retired native launch on the managed QNX host")
    assets = stock.stock_inputs(pinned)
    control = work / "shared-control"
    queue = control / "queue"
    queue.mkdir(parents=True)
    deadline = time.monotonic() + 900
    env = dict(os.environ, EDU_STOCK_LEASE_FD=str(fd))
    command = ["systemd-run", "--user", "--scope", "--quiet", "-p", "CPUQuota=100%",
               "-p", "MemoryMax=2G", "-p", "MemorySwapMax=0", "nice", "-n", "15",
               sys.executable, str(ROOT / "scripts/stock_console.py"), "--stock", str(pinned),
               "--overlay", str(control / "state.qcow2"), "--control", str(control), "--timeout", "900"]

    def wait_for(predicate):
        while not predicate():
            if proc.poll() is not None or time.monotonic() >= deadline:
                raise ValueError("shared console stopped/timed out; inspect original logs, no retry")
            time.sleep(.2)

    def request(name, **data):
        staged = queue / (name + ".tmp")
        stock.save(staged, data)
        staged.rename(queue / (name + ".json"))
        result = control / (name + ".result.json")
        wait_for(result.is_file)
        item = json.loads(result.read_text())
        if item["status"] != "DONE":
            raise ValueError("shared console request failed: " + name)
        return item

    results = {}
    with (control / "controller.private.log").open("w") as log:
        proc = subprocess.Popen(command, env=env, pass_fds=(fd,), stdout=log, stderr=subprocess.STDOUT)
        try:
            serial = control / "serial.private"
            wait_for(lambda: serial.is_file() and b"Startup complete" in serial.read_bytes())
            prepared = request("prepare", kind="send",
                               text="mkdir /data/edu-f1; echo F1_DIR_RC=$?; stty -echo; echo F1_READY",
                               marker="F1_READY", timeout=30)
            if "F1_DIR_RC=0" not in prepared["output"].replace("\r", "").splitlines():
                raise ValueError("target preparation failed")
            for (phase, stage, label), (built_stage, source, bundle) in zip(PHASES, bundles, strict=True):
                if stage != built_stage or source.stem != phase:
                    raise ValueError("unexpected build order")
                output, item = observe(request, phase, stage, label, source, bundle, control)
                results[phase] = item
                (work / (phase + ".private.log")).write_text(output)
                stock.save(work / (phase + ".observation.json"), item)
                if not item["expected"]:
                    raise ValueError(f"{phase}: unexpected oracle; do not release later artifacts")
        finally:
            (control / "STOP").write_text("end shared EDU boot\n")
            proc.wait(timeout=max(35, deadline - time.monotonic() + 40))
    final = control / "owner-final.json"
    owner = json.loads(final.read_text())
    hashes = {k: v["sha256"] for k, v in assets.items() if k != "disk-qemu.vmdk"}
    if (proc.returncode != 0 or owner["status"] != "REQUESTED_STOP" or not owner["stopped_reaped"]
            or owner["caps"] != CAPS or owner["nice"] < 15 or owner["stock_hashes"] != hashes
            or owner["stock_base_hashes_after"] != hashes
            or owner["base_drive_sha256"] != assets["disk-qemu.vmdk"]["sha256"]
            or stock.stock_inputs(pinned) != assets or owner["raw_serial_sha256"] != lab.sha(serial)):
        raise ValueError("shared boot final custody check failed")
    return {
        "kind": "edu-f1-shared-boot-v1", "tested_commit": revision,
        "fresh_boot_per_phase": False, "correction_built_after_failure": False,
        "owner_sha256": lab.sha(final), "serial_sha256": lab.sha(serial),
        "stock_hashes": {k: v["sha256"] for k, v in assets.items()},
        "observations": {phase: lab.sha(work / (phase + ".observation.json")) for phase in results},
    }


def batch(host):
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT):
        raise ValueError("batch requires committed tracked sources")
    with host.slot() as fd:
        work = host.work
        work.mkdir(mode=0o700)
        stock.save(work / "shared-batch.json", {"tested_commit": revision, "status": "NOT_COMPLETE"})
        wrong = (FIXTURES / "wrong.c").read_bytes()
        sources = (wrong, correction(wrong), (FIXTURES / "finish.c").read_bytes())
        requests = []
        for (phase, stage, label), data in zip(PHASES, sources, strict=True):
            path = work / (phase + ".c")
            path.write_bytes(label_slog(data, label))
            requests.append((stage, path))
        bundles = host.build(requests, fd, prebuild=True)
        sdk_sha = lab.sha(work / "offline-sdk.json")
        receipt = target(work, host.pinned, bundles, fd, revision)
        receipt["offline_sdk_sha256"] = sdk_sha
    stock.save(work / "shared-batch.json", dict(receipt, status="PASS"))
