#!/usr/bin/env python3
"""Build and observe two QNX EDU exercises with an existing SDP 8.0."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
import learner_stock as stock
import learner_lab as lab
import stock_lease

STEPS = ("step3", "step6")
SCOPE = ["systemd-run", "--user", "--scope", "--quiet", "-p", "CPUQuota=100%",
         "-p", "MemoryMax=2G", "-p", "MemorySwapMax=0", "nice", "-n", "15"]


def sdk(env, cwd, command):
    subprocess.run([*SCOPE, "bash", "-c", 'set -e; source "$1"; shift; exec "$@"',
                    "edu-sdp", str(env), *command], cwd=cwd, check=True, timeout=600)


def doctor(env):
    if not env or not Path(env).is_file():
        raise ValueError("set EDU_SDP_ENV to an existing qnxsdp-env.sh")
    for tool in ("bash", "qemu-system-x86_64", "qemu-img", "systemd-run", "pgrep"):
        if not shutil.which(tool):
            raise ValueError(f"missing {tool}")
    sdk(Path(env).resolve(), ROOT, ["bash", "-c", "command -v qcc && command -v mkqnximage"])
    print("READY: tools found; no native acceptance")


def check(attempt, manifest):
    receipts = sorted(attempt.glob("native-*.json"))
    if not receipts:
        raise ValueError("no native observation for the current build")
    receipt = receipts[-1]
    result = json.loads(receipt.read_text())
    if any(result.get(k) != manifest[k] for k in ("source_sha256", "binary_sha256")):
        raise ValueError("receipt does not bind the current source/binary")
    print(json.dumps(result["checks"], indent=2))
    return 0 if result["success"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", default=os.environ.get("EDU_WORK"))
    parser.add_argument("--adapter", default=os.environ.get("EDU_ADAPTER"),
                        help="split-host, or an absolute path to an operator-reviewed driver")
    parser.add_argument("--pinned", type=Path, help="strictly reuse the approved historical stock directory")
    cmds = parser.add_subparsers(dest="action", required=True)
    for name in ("doctor", "image", "build", "run", "check"):
        command = cmds.add_parser(name)
        if name in ("build", "run", "check"):
            command.add_argument("step", choices=STEPS)
        if name == "build":
            command.add_argument("--source", type=Path, required=True)
    batch = cmds.add_parser("accept-f1", help="operator-approved split-host acceptance batch")
    batch.add_argument("--execute", action="store_true", help="actually acquire the shared lease and launch guests")
    batch.add_argument("--shared-boot", action="store_true", help="prebuild three ELFs and run them in one shared target boot")
    args = parser.parse_args()
    env = os.environ.get("EDU_SDP_ENV")
    work = lab.external(args.work) if args.work else None
    if args.adapter == "split-host":
        import edu_split
        return edu_split.dispatch(args, work)
    if args.action == "accept-f1":
        raise ValueError("accept-f1 requires --adapter split-host")
    if args.adapter:
        driver = Path(args.adapter)
        if not driver.is_absolute() or not driver.is_file():
            raise ValueError("adapter must be an absolute, existing executable")
        if Path("/home/ubuntu/qnx-host").exists():
            raise ValueError("external adapters are not admitted on the managed host")
        return subprocess.call([str(driver), *sys.argv[1:]], cwd=ROOT)
    if args.action == "doctor":
        doctor(env)
        return 0
    if work is None:
        raise ValueError("set EDU_WORK to an external work directory")
    work.mkdir(parents=True, exist_ok=True)
    if args.action == "image":
        if args.pinned:
            stock.stock_inputs(args.pinned)
            print("PINNED: verified existing hashes, no image generated")
            return 0
        doctor(env)
        build = work / "image"
        build.mkdir()
        snippets = build / "local/snippets"
        snippets.mkdir(parents=True)
        (snippets / "qemu_options.edu").write_text("-device edu\n")
        sdk(Path(env).resolve(), build, ["mkqnximage", "--type=qemu", "--arch=x86_64",
                                        "--ram=512M", "--cpu=1", "--ssh-ident=none", "--build"])
        artifacts = work / "stock"
        artifacts.mkdir()
        originals = {name: build / "output" / name for name in stock.PINS}
        originals.update(options=build / "local/options", qemu_options=build / "output/build/qemu_options")
        for name, original in originals.items():
            if not original.is_file() or original.stat().st_size == 0:
                raise ValueError(f"missing/empty generated artifact: {name}")
            # Hard-link own generated files to the stock adapter's expected layout.
            os.link(original, artifacts / name)
        hashes = {name: lab.sha(artifacts / name) for name in stock.PINS}
        stock.save(work / "image.json", hashes)
        return 0
    state = work / (args.step + ".json")
    if args.action == "build":
        doctor(env)
        source = args.source.resolve(strict=True)
        attempt = work / (args.step + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        subprocess.run([*SCOPE, sys.executable, str(ROOT / "scripts/learner_stock.py"),
                        "build", "--stage", args.step, "--source", str(source), "--out", str(attempt),
                        "--sdp-env", str(Path(env).resolve())], check=True, timeout=120)
        stock.save(state, {"source": str(source), "attempt": str(attempt)})
        return 0
    info = json.loads(state.read_text())
    source, attempt = Path(info["source"]), Path(info["attempt"])
    manifest = stock.verify_inputs(source, attempt, args.step)
    if args.action == "check":
        return check(attempt, manifest)
    if Path("/home/ubuntu/qnx-host").exists():
        raise ValueError("retired native launch on the managed QNX host")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    lock = os.environ.get("EDU_LEASE_PATH") or (str(Path(runtime) / "qnx-native.lock") if runtime else None)
    if not lock:
        raise ValueError("set EDU_LEASE_PATH to your shared native lock path")
    lock = Path(lock).resolve()
    hashes = None if args.pinned else json.loads((work / "image.json").read_text())
    if hashes is not None and set(hashes) != set(stock.PINS):
        raise ValueError("incomplete image manifest")
    image = args.pinned or work / "stock"
    receipt = attempt / ("native-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    fd = stock_lease.acquire(lock)
    try:
        os.environ.update(EDU_STOCK_LEASE_FD=str(fd), EDU_STOCK_LOCAL_LOCK=str(lock), EDU_NATIVE_LEASE="granted")
        return stock.run(source, attempt, image, receipt, args.step, generated=hashes)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        sys.exit(2)
