"""Bounded offline SDK compile gate for the exact Wave 1 F2 source."""
import argparse
import hashlib
import os
from pathlib import Path
import shlex
import subprocess

import edu  # sets up the established scripts import path
from edu_split import ROOT, SplitHost
import learner_stock as stock

PIN = "a36046e5cc17e13f44996a9a63485837d0649078"
SOURCES = ("edu_async.c", "edu_async_queue.h", "edu_async_client.c")
BINARIES = ("edu_async", "edu_async_client")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stage(host, shared, sources):
    if tuple(sources) != SOURCES:
        raise ValueError("expected exact F2 source set")
    for name, data in sources.items():
        (shared / name).write_bytes(data)
    g = Path("/mnt/host") / shared.relative_to(host.share.resolve())
    return ["#!/bin/bash", "set -euo pipefail",
            shlex.join(["chown", "qnx:qnx", str(g.parent.parent), str(g.parent)]),
            shlex.join(["chown", "-R", "qnx:qnx", str(g)]),
            shlex.join(["runuser", "-u", "qnx", "--", "env", "HOME=/home/qnx",
                        "bash", "-c", '''set -eo pipefail
source "$1"
set -u
cd "$2"
qcc -Vgcc_ntox86_64 -std=gnu11 -O0 -g3 -Wall -Wextra -Werror -o edu_async edu_async.c -lpci
qcc -Vgcc_ntox86_64 -std=gnu11 -O0 -g3 -Wall -Wextra -Werror -o edu_async_client edu_async_client.c''',
                        "f2-build", host.guest_env, str(g)])]


def verify_elf(data):
    # ELF64 little-endian, x86-64, executable or PIE.
    if (len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01"
            or data[16:18] not in (b"\x02\x00", b"\x03\x00")
            or data[18:20] != b"\x3e\x00"):
        raise ValueError("expected x86-64 executable ELF")
    return digest(data)


def build(host, fd, receipt, sources):
    case, shared = host.build_case()
    lines = stage(host, shared, sources)
    result = host.run_build_job(case, lines, fd, offline_build=True)
    receipt["offline_sdk"] = dict(result, build_job_rc=0)
    for name, data in sources.items():
        if (shared / name).read_bytes() != data:
            raise ValueError("source snapshot changed: " + name)
    receipt["elf_sha256"] = {name: verify_elf((shared / name).read_bytes()) for name in BINARIES}
    return shared


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--pinned", type=Path, required=True)
    p.add_argument("--execute-build", action="store_true")
    a = p.parse_args()
    host = SplitHost(a.work.resolve(), a.pinned)
    host.validate_offline()
    sources = {name: subprocess.check_output(
        ["git", "show", PIN + ":native/" + name], cwd=ROOT) for name in SOURCES}
    if any((ROOT / "native" / name).read_bytes() != data for name, data in sources.items()):
        raise ValueError("working source differs from pinned commit")
    if not a.execute_build:
        print("F2 compile gate ready: no SDK or target launched")
        return
    receipt = {"source_commit": PIN, "status": "NOT_COMPLETE",
               "source_sha256": {name: digest(data) for name, data in sources.items()},
               "stock_sha256": stock.PINS, "target_boots": 0}
    with host.slot() as fd:
        host.work.mkdir(mode=0o700)
        out = host.work / "f2-build.json"
        stock.save(out, receipt)
        try:
            build(host, fd, receipt, sources)
            receipt["status"] = "BUILD_PASS"
        finally:
            receipt["sdk_launch_attempts"] = len(list(host.work.glob("sdk-*/control/BOOT_STARTED")))
            stock.save(out, receipt)


if __name__ == "__main__":
    main()
