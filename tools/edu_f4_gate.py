"""Offline review of dedicated F4 application and pidin captures; never runs QNX."""

from hashlib import sha256
import re


def require(value, message):
    if not value:
        raise ValueError(message)


def evaluate(pins, wrong, correct):
    """Review owner-collected observations against independent fixture pins.

    Each invocation supplies a dedicated application log, real wait status
    decoded by its parent, and separate path and PID observations. The
    caller must establish custody, stock identity and completeness upstream.
    """
    for key in ("elf_sha256", "stock_sha256", "inventory_sha256"):
        require(isinstance(pins[key], str) and re.fullmatch(r"[0-9a-f]{64}", pins[key]),
                "invalid pin: " + key)
    identity, bar, irq, eperm = (pins[k] for k in ("identity", "bar", "irq", "eperm"))
    require(all(type(v) is int for v in (identity, bar, irq, eperm)) and
            0 < identity < 65535 and 0 < irq < 256 and
            0 < bar <= 2**63 - 1 - 8192 and bar % 4096 == 0 and eperm > 0,
            "invalid fixture parameters")
    require(isinstance(pins["boot_id"], str) and pins["boot_id"] and
            isinstance(pins["owner_run"], str) and pins["owner_run"],
            "boot/owner not pinned")
    require(type(wrong["pid"]) is int and type(correct["pid"]) is int and
            min(wrong["pid"], correct["pid"]) > 1 and wrong["pid"] != correct["pid"],
            "invalid owned PIDs")
    require(type(wrong["reaped_ns"]) is int and type(correct["started_ns"]) is int and
            0 < wrong["reaped_ns"] < correct["started_ns"], "invocations overlap or reordered")

    for mode, row in (("wrong", wrong), ("correct", correct)):
        require(all(row.get(key) == pins[key] for key in (
            "elf_sha256", "stock_sha256", "inventory_sha256", "boot_id", "owner_run")),
            "fixture, ELF or custody changed")
        require(all(row.get(field) is True for field in
                    ("owned_child", "node_absent_before", "node_absent_after", "reaped")) and
                row.get("forced_stop") is False and type(row.get("exit_status")) is int and
                row["exit_status"] == 0, "cleanup/wait not established")
        start, finish = row["started_ns"], row["reaped_ns"]
        require(type(start) is int and type(finish) is int and
                0 < start < finish < start + 15_000_000_000, "watchdog evidence invalid")
        expect = [f"EDU F4 BEGIN mode=--{mode}-order bar={bar:#x} irq={irq} run_id={identity}",
                  "EDU F4 ability_seal errno=0"]
        if mode == "wrong":
            expect += [f"EDU F4 resmgr_attach errno={eperm}"]
        else:
            expect += ["EDU F4 resmgr_attach errno=0", "EDU F4 credential_drop errno=0",
                       "EDU F4 thread_io_level_1 errno=0", "EDU F4 bar0_page errno=0",
                       f"EDU F4 adjacent_page errno={eperm}",
                       f"EDU F4 OBSERVE pid={row['pid']} uid={identity} euid={identity} "
                       f"gid={identity} egid={identity}"]
        require(isinstance(row.get("log"), bytes), "missing raw application log")
        log = row["log"].replace(b"\r\n", b"\n")
        require(re.fullmatch(rb"[ -~\n]+", log), "invalid application log framing")
        require(log.decode("ascii").removesuffix("\n").split("\n") == [*expect, "EDU F4 END result=0"],
                "unexpected probe rows")
    sample = correct.get("credential_sample")
    require(isinstance(sample, dict), "missing independently collected credential sample")
    require(type(sample.get("pid")) is int and type(sample.get("observe_row_ns")) is int and
            all(sample.get(k) == correct[k] for k in ("pid", "observe_row_ns", "boot_id", "owner_run")),
            "credential sample belongs to another observation")
    observe = correct["observe_row_ns"]
    timeline = [correct["started_ns"], observe, sample.get("started_ns"),
                sample.get("finished_ns"), correct["end_row_ns"], correct["reaped_ns"]]
    require(all(type(t) is int for t in timeline) and
            all(a < b for a, b in zip(timeline, timeline[1:])) and
            sample["finished_ns"] < observe + 5_000_000_000 and
            type(sample.get("exit_status")) is int and sample["exit_status"] == 0,
            "pidin did not complete inside the five-second observation window")
    require(isinstance(sample.get("output"), bytes), "missing raw pidin capture")
    # Retain the full command capture. A header is optional; the exact
    # stock header is separately pinned rather than guessed on the host.
    raw = sample["output"].replace(b"\r\n", b"\n")
    require(re.fullmatch(rb"[ -~\t\n]+", raw), "invalid credential sample framing")
    output = [line.split() for line in raw.split(b"\n") if line.strip()]
    header = pins.get("pidin_header")
    if header is not None:
        require(isinstance(header, bytes) and len(header.splitlines()) == 1
                and bool(header.split()), "invalid pidin header pin")
        require(output and output[0] == header.split(), "pidin header mismatch")
        output = output[1:]
    require(output == [[str(correct["pid"]).encode()] + [str(identity).encode()] * 4],
            "independent credentials absent or inconsistent")
    return {"schema": "edu-f4-gate-review-v1", "native_acceptance": "NOT_EVALUATED",
            "wrong_log_sha256": sha256(wrong["log"]).hexdigest(),
            "correct_log_sha256": sha256(correct["log"]).hexdigest(),
            "pidin_capture_sha256": sha256(sample["output"]).hexdigest()}
