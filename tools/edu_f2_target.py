"""Stock-console observations for the F2 factorial IRQ path (not DMA)."""
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path
import re
import subprocess
import sys
import time

from edu_f2_native import PIN, SOURCES, BINARIES, digest, verify_elf
from edu_offline_sdk import verify_stop
from edu_split import ROOT, CAPS, SplitHost
import learner_stock as stock
import edu_host_guard as guard
from bounded_runner import put

DIR = "/data/edu-f2"
DRIVER = DIR + "/edu_async"
CLIENT = DIR + "/edu_async_client"


def rows(output):
    return output.replace("\r", "").splitlines()


def require(output, *patterns):
    for pattern in patterns:
        if not any(re.fullmatch(pattern, line) for line in rows(output)):
            raise ValueError("missing native oracle: " + pattern)


def require_target_identity(output):
    # The pinned stock image's uname -m reports the machine, not the ELF ISA.
    require(output, "F2_DIR_RC=0", r"F2_TARGET QNX 8\.0\.0 x86pc")


def sense(request, name, text, seconds=30):
    marker = "F2_DONE_" + name
    return request(name, kind="send", text=text + "; echo " + marker,
                   marker=marker, timeout=seconds)["output"]


def attach(request, lesson=False):
    label = "trap-start" if lesson else "normal-start"
    opt = " --lesson-missing-reply" if lesson else ""
    result = sense(request, label,
                  f'cd {DIR}; if test ! -e /dev/edu; then echo F2_PATH_FREE; '
                  f'{DRIVER} --pci-line{opt} > driver.log 2>&1 & driver=$!; '
                  'echo "F2_DRIVER=$driver"; waitfor /dev/edu 5; '
                  'sleep 1; kill -0 "$driver"; echo F2_ALIVE=$?; '
                   'pidin -p "$driver" threads; cat driver.log; fi')
    require(result, "F2_PATH_FREE", r"F2_DRIVER=[1-9][0-9]*", "F2_ALIVE=0",
            "EDU IRQ metadata api=10 config=11 pin=1 mode=pci-line",
            "EDU ASYNC ready irq=11 capacity=8")
    pid = next(line.split("=")[1] for line in rows(result) if re.fullmatch(r"F2_DRIVER=[1-9][0-9]*", line))
    require(result, rf"\s*{pid}\s+1\s+.*edu_async.*",
            rf"\s*{pid}\s+2\s+.*edu_async.*")


def detach(request, name):
    require(sense(request, name, 'kill "$driver"; wait "$driver"; echo F2_DRIVER_WAIT=$?; '
                  'if test ! -e /dev/edu; then echo F2_PATH_RELEASED; fi'),
            r"F2_DRIVER_WAIT=(271|143|15)", "F2_PATH_RELEASED")


def exercise(request):
    attach(request)
    require(sense(request, "normal",
                  f'{CLIENT} 10 3628800; echo F2_FIRST_RC=$?; '
                  f'{CLIENT} 8 40320; echo F2_SECOND_RC=$?; cat driver.log'),
            "F2_FIRST_RC=0", "F2_SECOND_RC=0",
            "EDU CLIENT result=3628800 input=10 write_bytes=3",
            "EDU CLIENT result=40320 input=8 write_bytes=2",
            "EDU ASYNC IRQ pulse seq=1 result=3628800 ack=00000000",
            "EDU ASYNC IRQ pulse seq=2 result=40320 ack=00000000")
    detach(request, "normal-stop")
    attach(request, lesson=True)
    # Separate background watcher observes the foreground serial client's
    # blocked thread and an independent dispatch read. The watcher never
    # supplies the success signal: only the serial ETX below may do that.
    command = (
        f'( sleep 1; cat driver.log; cat trap.log; '
        'set -- $(cat trap.log); case "$4" in pid=[1-9]*) t=${4#pid=};; *) exit 1;; esac; '
        'case "$t" in *[!0-9]*) exit 1;; esac; '
        'pidin -p "$t" threads; cat /dev/edu; echo F2_PRE_READ_RC=$?; '
        'echo F2_FOREGROUND_OBSERVED; sleep 12; '
        'if kill -0 "$t" 2>/dev/null; then echo F2_WATCHDOG; kill "$t"; fi ) & watcher=$!; '
        f'{CLIENT} 10 EINTR > trap.log 2>&1; echo F2_FOREGROUND_RC=$?; cat trap.log; echo F2_TRAP_DONE')
    observed = request("trap-observe", kind="send", text=command,
                       marker="F2_FOREGROUND_OBSERVED", timeout=8)["output"]
    require(observed, "EDU ASYNC trap missing MsgReply seq=1 result=3628800 ack=00000000",
            r"EDU CLIENT waiting pid=[1-9][0-9]* input=10", r"\s*[1-9][0-9]*\s+1\s+.*edu_async_client.*\bREPLY\b.*",
            r"F2_PRE_READ_RC=[1-9][0-9]*")
    # Stock serial sends a literal terminal interrupt, never kill -INT.
    output = request("trap-interrupt", kind="send", text="\x03",
                     marker="F2_TRAP_DONE", timeout=5)["output"]
    require(output, "F2_FOREGROUND_RC=0", "EDU CLIENT EINTR input=10")
    require(sense(request, "recover",
                  f'{CLIENT} 10 3628800; echo F2_RECOVERY_RC=$?; '
                  'wait "$watcher"; echo F2_WATCHER_RC=$?; cat driver.log'),
            "F2_RECOVERY_RC=0", "F2_WATCHER_RC=0", "EDU ASYNC unblock active=1 held=1",
            "EDU ASYNC IRQ pulse seq=2 result=3628800 ack=00000000")
    detach(request, "trap-stop")


def guarded_idle(host):
    host.idle()
    queue = host.share / "queue"
    if any(p.name.endswith((".running", ".tmp", ".sh")) for p in queue.iterdir()):
        raise ValueError("unresolved SDK queue material; reconcile or quarantine without retry")


def boot(host, shared, elf_hashes):
    guard.require()
    guarded_idle(host)
    control = host.work / "native-control"
    queue = control / "queue"
    queue.mkdir(parents=True)
    serial = control / "serial.private"
    deadline = time.monotonic() + 900
    command = [sys.executable, str(ROOT / "scripts/stock_console.py"), "--stock", str(host.pinned),
               "--overlay", str(control / "state.qcow2"), "--control", str(control), "--timeout", "900"]

    def wait_for(predicate):
        while not predicate():
            if proc.poll() is not None or time.monotonic() >= deadline:
                raise ValueError("native owner exited/expired; do not retry")
            time.sleep(.1)

    def request(name, **data):
        staged = queue / (name + ".tmp")
        stock.save(staged, data)
        staged.rename(queue / (name + ".json"))
        result = control / (name + ".result.json")
        wait_for(result.is_file)
        item = json.loads(result.read_text())
        if item["status"] != "DONE":
            raise ValueError("native owner command failed: " + name)
        return item

    with (control / "controller.private.log").open("w") as log:
        reader, writer = os.pipe()
        try:
            try:
                proc = subprocess.Popen(command + ["--controller-fd", str(reader)],
                                        pass_fds=(reader,), stdout=log, stderr=subprocess.STDOUT)
            finally:
                os.close(reader)
        except BaseException:
            os.close(writer)
            raise
        try:
            wait_for(lambda: serial.is_file() and b"Startup complete" in serial.read_bytes())
            require_target_identity(sense(request, "mkdir",
                          f'mkdir {DIR}; echo F2_DIR_RC=$?; stty -echo; '
                          'echo "F2_TARGET $(uname -s) $(uname -r) $(uname -m)"'))
            for name, digest in elf_hashes.items():
                target = DIR + "/" + name
                verified = request(name + "-transfer", kind="fast-transfer", source=str(shared / name),
                                   sha256=digest, bytes=(shared / name).stat().st_size, target=target)
                if verified.get("sha256") != digest or verified.get("verified_before_execution") is not True:
                    raise ValueError("serial ELF verification failed; do not execute " + name)
            require(sense(request, "chmod", f"chmod 700 {DRIVER} {CLIENT}; echo F2_CHMOD=$?"),
                    "F2_CHMOD=0")
            exercise(request)
            request("shutdown", kind="guest-shutdown")
        finally:
            os.close(writer)  # EOF also reaches a surviving owner if this process is killed.
            proc.wait(timeout=max(35, deadline - time.monotonic() + 40))
    owner = json.loads((control / "owner-final.json").read_text())
    teardown = json.loads((control / "owner-teardown.json").read_text())
    if (teardown.get("kind") != "stock-console-owner-teardown-v1"
            or teardown.get("status") != "GUEST_SHUTDOWN"
            or teardown.get("child_pid") != owner.get("pid")
            or teardown.get("child_rc") != 0 or teardown.get("stopped_reaped") is not True
            or teardown.get("stop_signal") is not None):
        raise ValueError("missing clean independent owner teardown evidence")
    pins = {k: v for k, v in stock.PINS.items() if k != "disk-qemu.vmdk"}
    if (proc.returncode != 0 or owner.get("qemu_rc") != 0 or not owner.get("stopped_reaped")
            or owner.get("status") != "GUEST_SHUTDOWN" or owner.get("nice") != 15
            or owner.get("caps") != CAPS or owner.get("stock_hashes") != pins
            or owner.get("stock_base_hashes_after") != pins
            or owner.get("base_drive_sha256") != stock.PINS["disk-qemu.vmdk"]
            or owner.get("raw_serial_sha256") != hashlib.sha256(serial.read_bytes()).hexdigest()):
        raise ValueError("native owner custody check failed")
    stock.stock_inputs(host.pinned)
    if any(queue.glob("*.json")) or any(queue.glob("*.tmp")):
        raise ValueError("unconsumed native queue; preserve for investigation")
    guarded_idle(host)
    return owner


def bound_build(host):
    build = json.loads((host.work / "f2-build.json").read_text())
    if (build["status"], build["source_commit"], build["sdk_launch_attempts"],
            build["target_boots"], build["stock_sha256"]) != ("BUILD_PASS", PIN, 1, 0, stock.PINS):
        raise ValueError("build receipt failed admission")
    cases = list(host.work.glob("sdk-*/control/BOOT_STARTED"))
    if len(cases) != 1:
        raise ValueError("expected exactly one consumed SDK attempt")
    case = cases[0].parent.parent
    shared = case / "build"
    if build["offline_sdk"] != dict(verify_stop(case, 0, CAPS), build_job_rc=0):
        raise ValueError("offline SDK evidence does not match build receipt")
    # Verify the retained SDK inputs against the historical build commit,
    # not the working tree (which may contain later, out-of-scope F3 edits).
    sources = {name: subprocess.check_output(
        ["git", "show", PIN + ":native/" + name], cwd=ROOT) for name in SOURCES}
    if (build["source_sha256"] != {n: digest(b) for n, b in sources.items()}
            or any((shared / n).read_bytes() != b for n, b in sources.items())):
        raise ValueError("source binding mismatch")
    if build["elf_sha256"] != {n: verify_elf((shared / n).read_bytes()) for n in BINARIES}:
        raise ValueError("build ELF binding mismatch")
    return build, shared


R2_BUILD = "99b13d71a7cb2751ec729c0ffba1833e7bb59abc8960c5c956be221142c46371"
R4_FILES = {"edu_async": (174664, 912), "edu_async_client": (66464, 349)}


def implementation_hashes():
    return {name: digest((ROOT / name).read_bytes()) for name in (
        "tools/edu_f2_target.py", "tools/rehearse_f2_staging.py",
        "scripts/stock_console.py", "scripts/edu_fast_stage.py",
        "scripts/stock_console_io.py", "scripts/serial_readback.py",
        "scripts/edu_host_guard.py", "tools/bounded_runner.py")}


def verify_rehearsal(host, build, path):
    proof = json.loads(path.read_text())
    if (digest((host.work / "f2-build.json").read_bytes()) != R2_BUILD
            or proof.get("build_receipt_sha256") != R2_BUILD
            or proof.get("implementation_sha256") != implementation_hashes()
            or proof.get("scope") != "HOST_LINUX_TTY_NOT_QNX"
            or proof.get("status") != "VERIFIED"
            or proof.get("echo_enabled") is not True
            or proof.get("shell_reaped") is not True
            or proof.get("destinations_absent") is not True
            or proof.get("echoed_commands") != 1265
            or set(proof.get("files", {})) != set(R4_FILES)):
        raise ValueError("R4 rehearsal binding failed")
    for name, (size, acks) in R4_FILES.items():
        item = proof["files"][name]
        if (item["target"], item["bytes"], item["acks"], item["sha256"],
                item["chunk_bytes"], item["max_command_bytes"],
                item["verified_before_execution"]) != (
                f"{DIR}/{name}", size, acks, build["elf_sha256"][name], 192, 896, True):
            raise ValueError("R4 ELF rehearsal binding failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--pinned", type=Path, required=True)
    parser.add_argument("--execute-target", action="store_true")
    parser.add_argument("--staging-result", type=Path)
    parser.add_argument("--service-receipt", type=Path)
    parser.add_argument("--service-worker", action="store_true")
    parser.add_argument("--guard-worker", action="store_true")
    args = parser.parse_args()
    if args.service_worker and args.guard_worker:
        parser.error("internal worker modes are exclusive")

    def preflight():
        host = SplitHost(args.work.resolve(), args.pinned)
        host.idle()
        if (host.work / "native-control").exists():
            raise ValueError("target control already exists: no retry")
        build, shared = bound_build(host)
        if args.staging_result is not None:
            verify_rehearsal(host, build, args.staging_result)
        return host, build, shared

    if not args.execute_target:
        if args.service_worker or args.guard_worker:
            parser.error("internal worker mode requires execution")
        preflight()
        print("F2 target pins verified; no lease or boot")
        return
    if args.service_receipt is None or args.staging_result is None:
        parser.error("--execute-target requires --service-receipt and --staging-result")
    if os.environ.get("EDU_SPLIT_APPROVED") != "1":
        parser.error("separate operator approval and EDU_SPLIT_APPROVED=1 required")
    if any(k in os.environ for k in ("EDU_STOCK_LEASE_FD", "EDU_STOCK_LOCAL_LOCK", "EDU_LEASE_PATH")):
        parser.error("legacy lock settings are forbidden")
    receipt = args.service_receipt.resolve()
    argv = [sys.executable, str(Path(__file__).resolve()),
            "--work", str(args.work.resolve()), "--pinned", str(args.pinned.resolve()),
            "--execute-target", "--service-receipt", str(receipt),
            "--staging-result", str(args.staging_result.resolve())]
    if not args.service_worker and not args.guard_worker:
        preflight()
        if not os.access(guard.GUARD, os.X_OK):
            raise ValueError("shared guard not installed")
        from bounded_runner import launch
        print(launch(receipt, 1020, [*argv, "--service-worker"],
              env={k: os.environ[k] for k in ("EDU_CONTROLLER", "EDU_SDP_ENV",
                   "EDU_SPLIT_APPROVED") if k in os.environ}))
        return
    start = json.loads((receipt / "started.json").read_text())
    cgroup = next(line[3:] for line in Path("/proc/self/cgroup").read_text().splitlines()
                  if line.startswith("0::"))
    if start["cgroup"] != cgroup:
        raise ValueError("worker outside captured capped service")
    if args.service_worker:
        if start["pid"] != os.getpid():
            raise ValueError("guard adapter must be the service main process")
        verdict = guard.run(receipt, 1010, [*argv, "--guard-worker"])
        put(receipt / "guard-verified.json", verdict)
        return
    token = guard.require()
    put(receipt / "guard-attempt.json", {"attempt": token})
    host, build, shared = preflight()
    available = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    if available * 1024 < 2147483648 + 67108864:
        raise ValueError("insufficient actual host memory headroom")
    if any(shutil.which(cmd) is None for cmd in ("qemu-system-x86_64", "qemu-img")):
        raise ValueError("missing required capped target launcher")
    if sys.flags.optimize or os.getenv("PYTHONOPTIMIZE", "") not in ("", "0"):
        raise ValueError("stock owner requires assertions")
    boot(host, shared, build["elf_sha256"])


if __name__ == "__main__":
    main()
