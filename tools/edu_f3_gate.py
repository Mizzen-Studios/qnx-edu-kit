"""Offline F3 sequence gate; never signals a PID or grants target admission."""

from hashlib import sha256
import re

from tools.edu_f3_observation import held_write, owner_wait, write_observation

QUIET = re.compile(
    r"EDU F3 QUIESCENCE pid=([1-9][0-9]*) before=([0-9a-f]{8}),"
    r"([0-9a-f]{8}),([0-9a-f]{8}) after=([0-9a-f]{8}),"
    r"([0-9a-f]{8}),([0-9a-f]{8}) ok=1"
)
ORDER = (
    "first_ready", "observer_reply", "kill_owned_driver", "old_driver_gone",
    "observer_exit", "replacement_quiescent", "replacement_ready",
    "replacement_irq", "replacement_result", "cleanup",
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def validate_pins(pins):
    require(all(key in pins for key in (
        "source_commit", "stock_sha256", "driver_sha256", "observer_sha256",
        "owner_run", "boot_id",
    )), "missing independent pins")
    for key in ("source_commit", "stock_sha256", "driver_sha256", "observer_sha256"):
        require(isinstance(pins[key], str) and
                re.fullmatch("[0-9a-f]{" + ("40" if key == "source_commit" else "64") + "}",
                             pins[key]), "bad hash pin")
    require(all(isinstance(pins[key], str) and pins[key] for key in
                ("owner_run", "boot_id")), "missing identity pin")


def check_owner_pin(first, pins):
    pin = pins.get("owner_sha256")
    require(isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin)
            and first.get("owner_readback_sha256") == pin,
            "owner ELF readback not pinned")


def evaluate(events, observer_log, *, pins, errno_explanation, source):
    """Check a trusted owner's structured capture against independent run pins.

    The owner must collect actual wait/serial/pidin state; this function cannot
    authenticate those sources. The raw observer log is verified before decode.
    Return only a review fragment, never native acceptance or permission to run.
    """
    validate_pins(pins)
    require(tuple(row["event"] for row in events) == ORDER, "missing/reordered events")
    require(all(row.get("owner_run") == pins["owner_run"] and
                row.get("boot_id") == pins["boot_id"] for row in events),
            "owner/boot changed")
    times = [row["monotonic_ns"] for row in events]
    require(all(type(t) is int and t > 0 for t in times) and
            all(a < b for a, b in zip(times, times[1:])), "bad guest chronology")
    first, held, kill, gone, failed, quiet, ready, irq, result, end = events
    old, writer, new, reader = (row["pid"] for row in (first, held, ready, result))
    require(all(type(pid) is int and pid > 1 for pid in (old, writer, new, reader))
            and len({old, writer, new, reader}) == 4, "bad owned PID set")
    require(all(row.get("driver_readback_sha256") == pins["driver_sha256"]
                for row in (first, ready)) and
            all(row.get("observer_readback_sha256") == pins["observer_sha256"]
                for row in (held, result)) and
            first.get("stock_sha256") == end.get("stock_sha256") == pins["stock_sha256"]
            and first.get("source_commit") == pins["source_commit"],
            "runtime/build pins disagree")
    require(type(first.get("procnto_pid")) is int and first["procnto_pid"] > 0
            and first["procnto_pid"] == end.get("procnto_pid"), "procnto changed")
    require(held.get("state") == "REPLY" and held.get("driver_pid") == old
            and held.get("pre_result_errno") == held.get("qnx_eagain")
            and type(held.get("qnx_eagain")) is int and held["qnx_eagain"] > 0
            and held.get("trap_held_after_ack") is True, "observer not proven held")
    check_held_write(held)
    require(kill["pid"] == gone["pid"] == old and kill.get("signal") == "SIGKILL"
            and kill.get("exact_owned_child") is True and gone.get("wait_signal") == "SIGKILL"
            and gone.get("endpoint_absent") is True
            and gone.get("pid_absent") is True, "old driver not proven stopped")
    require(failed.get("signalled_by_owner") is False and failed["pid"] == writer
            and failed.get("raw_sha256") == digest(observer_log),
            "observer capture not bound")
    obs = write_observation(observer_log.decode(), observer_pid=writer,
                            exit_status=failed["exit_status"], source=source)
    require(obs["outcome"] == "FAILED_WRITE" and obs["errno"] in errno_explanation
            and obs["errno"] != held["qnx_eagain"],
            "not a reviewed process-death write errno")
    if source == "QNX_SERIAL":
        require(type(pins.get("qnx_sigkill")) is int and pins["qnx_sigkill"] > 0,
                "missing numeric QNX SIGKILL pin")
        check_owner_pin(first, pins)
        owner_wait(gone.get("owner_row", ""), step="stop-trap", pid=old,
                   kind="signal", code=pins["qnx_sigkill"])
        owner_wait(failed.get("owner_row"), step="collect-observer", pid=writer,
                   kind="exit", code=3)
    match = QUIET.fullmatch(quiet.get("raw_row", ""))
    require(match and int(match[1]) == new and quiet.get("owned_exclusive_pci") is True,
            "replacement quiescence not bound")
    status, dma, pending, status2, dma2, pending2 = (int(v, 16) for v in match.groups()[1:])
    require(not ((status | dma | status2 | dma2) & 1) and pending in (0, 1)
            and pending2 == 0, "device not quiescent")
    require(irq["pid"] == new and irq.get("sequence") == result.get("sequence") == 1
            and irq.get("ack") == 0 and irq.get("factorial") == 3628800
            and result.get("driver_pid") == new and result.get("input") == 10
            and result.get("write_rc") == 3 and result.get("factorial") == 3628800
            and result.get("exit_status") == 0, "fresh IRQ/result not proven")
    if source == "QNX_SERIAL":
        owner_wait(result.get("owner_row", ""), step="collect-reader",
                   pid=reader, kind="exit", code=0)
        owner_wait(end.get("replacement_owner_row", ""), step="stop-replacement",
                   pid=new, kind="signal", code=pins["qnx_sigkill"])
    require(all(end.get(key) is True for key in ("children_reaped", "endpoint_absent",
                                                "guest_clean_shutdown", "owner_reaped",
                                                "lease_released")), "cleanup incomplete")
    return {"schema": "edu-f3-gate-review-v1", "native_acceptance": "NOT_EVALUATED",
            "pins": dict(pins), "raw_observer_sha256": digest(observer_log),
            "errno_explanation": errno_explanation[obs["errno"]], "observation": obs}


def check_held_write(held):
    keys = ("driver_log", "waiting_log", "pidin_threads")
    require(all(isinstance(held.get(key), str) for key in keys),
            "missing independent held-write evidence")
    held_write(*(held[key] for key in keys), observer_pid=held["pid"])


def supervise(owner, *, pins, errno_explanation, clock):
    """Use only with an admitted QNX serial bridge; always require raw QNX rows."""
    return _supervise(owner, pins=pins, errno_explanation=errno_explanation,
                      clock=clock, source="QNX_SERIAL")


def replay(events, observer_log, *, pins, errno_explanation):
    """Offline, side-effect-free synthetic replay (no owner or handles)."""
    return evaluate(events, observer_log, pins=pins, errno_explanation=errno_explanation,
                    source="SYNTHETIC_HOST")


def _supervise(owner, *, pins, errno_explanation, clock, source):
    """Run the fixed one-replacement policy against an already admitted owner.

    The serial controller must enforce every
    absolute deadline (including cancellation), bind handles to the same boot,
    reap children and refuse to signal anything but its retained child handle.
    No generic shell transport, process-name signal, retry or admission here.
    """
    overall = clock() + 120
    events = []

    def step(name, limit=15, *, action=None, **args):
        deadline = min(overall, clock() + limit)
        require(clock() < deadline, "F3 deadline expired")
        row = owner.observe(action or name, deadline=deadline, **args)
        require(clock() < deadline and row.get("event") == name and
                row.get("boot_id") == pins["boot_id"] and
                row.get("owner_run") == pins["owner_run"], "bad or late owner response")
        if events:
            require(type(row.get("monotonic_ns")) is int and
                    row["monotonic_ns"] > events[-1]["monotonic_ns"],
                    "bad guest chronology")
        events.append(row)
        return row

    complete = False
    try:
        validate_pins(pins)
        require(source in ("QNX_SERIAL", "SYNTHETIC_HOST"), "invalid observation source")
        if source == "QNX_SERIAL":
            require(type(pins.get("qnx_sigkill")) is int and pins["qnx_sigkill"] > 0,
                    "missing numeric QNX SIGKILL pin")
        first = step("first_ready")
        require(type(first.get("pid")) is int and first["pid"] > 1 and
                type(first.get("monotonic_ns")) is int and first["monotonic_ns"] > 0 and
                type(first.get("procnto_pid")) is int and first["procnto_pid"] > 0 and
                first.get("source_commit") == pins["source_commit"] and
                first.get("stock_sha256") == pins["stock_sha256"] and
                first.get("driver_readback_sha256") == pins["driver_sha256"],
                "initial driver not pinned")
        if source == "QNX_SERIAL":
            check_owner_pin(first, pins)
        old = first["pid"]
        held = step("observer_reply", driver_pid=old)
        require(type(held.get("pid")) is int and held["pid"] > 1 and held["pid"] != old and
                held.get("observer_readback_sha256") == pins["observer_sha256"] and
                held.get("state") == "REPLY" and held.get("driver_pid") == old and
                held.get("trap_held_after_ack") is True and
                type(held.get("qnx_eagain")) is int and held["qnx_eagain"] > 0 and
                held.get("pre_result_errno") == held["qnx_eagain"],
                "unsafe to request owned driver stop")
        check_held_write(held)
        if source == "QNX_SERIAL":
            killed = step("kill_owned_driver", driver_pid=old)
        else:
            # The host adapter only supplies a prerecorded row, never a stop command.
            killed = step("kill_owned_driver", action="replay_driver_stop", driver_pid=old)
        gone = step("old_driver_gone", driver_pid=old)
        require(killed.get("pid") == gone.get("pid") == old and
                killed.get("exact_owned_child") is True and killed.get("signal") == "SIGKILL"
                and gone.get("wait_signal") == "SIGKILL" and
                gone.get("pid_absent") is True and gone.get("endpoint_absent") is True,
                "old driver or endpoint not proven gone")
        if source == "QNX_SERIAL":
            owner_wait(gone.get("owner_row"), step="stop-trap", pid=old,
                       kind="signal", code=pins["qnx_sigkill"])
        failed = step("observer_exit", observer_pid=held["pid"])
        raw = owner.observer_log()
        observation = write_observation(raw.decode(), observer_pid=held["pid"],
                                        exit_status=failed["exit_status"], source=source)
        require(failed.get("raw_sha256") == digest(raw) and failed.get("pid") == held["pid"]
                and failed.get("signalled_by_owner") is False and
                observation["outcome"] == "FAILED_WRITE" and
                observation["errno"] in errno_explanation and
                observation["errno"] != held["qnx_eagain"], "no qualifying failed write")
        if source == "QNX_SERIAL":
            owner_wait(failed.get("owner_row"), step="collect-observer", pid=held["pid"],
                       kind="exit", code=3)
        quiet = step("replacement_quiescent")
        match = QUIET.fullmatch(quiet.get("raw_row", ""))
        require(match and int(match[1]) not in (1, old, held["pid"]) and
                quiet.get("owned_exclusive_pci") is True, "replacement quiescence missing")
        status, dma, pending, status2, dma2, pending2 = (int(v, 16) for v in match.groups()[1:])
        require(not ((status | dma | status2 | dma2) & 1) and pending in (0, 1)
                and pending2 == 0, "device not quiescent")
        replacement_pid = int(match[1])
        ready = step("replacement_ready", driver_pid=replacement_pid)
        require(ready.get("pid") == replacement_pid and
                ready.get("driver_readback_sha256") == pins["driver_sha256"],
                "replacement identity changed")
        # Adapter must launch the fresh observer here, then collect IRQ
        # before the corresponding result readback; it must not launch twice.
        irq = step("replacement_irq", driver_pid=replacement_pid)
        require(irq.get("pid") == replacement_pid and irq.get("sequence") == 1
                and irq.get("ack") == 0 and irq.get("factorial") == 3628800,
                "fresh replacement IRQ not proven")
        result = step("replacement_result", driver_pid=replacement_pid)
        require(type(result.get("pid")) is int and result["pid"] > 1
                and result["pid"] not in (old, held["pid"], replacement_pid)
                and result.get("observer_readback_sha256") == pins["observer_sha256"]
                and result.get("driver_pid") == replacement_pid and result.get("sequence") == 1
                and result.get("input") == 10 and result.get("write_rc") == 3
                and result.get("factorial") == 3628800 and result.get("exit_status") == 0,
                "fresh replacement result not proven")
        if source == "QNX_SERIAL":
            owner_wait(result.get("owner_row", ""), step="collect-reader",
                       pid=result["pid"], kind="exit", code=0)
        step("cleanup", limit=30)
        receipt = evaluate(events, raw, pins=pins, errno_explanation=errno_explanation,
                           source=source)
        complete = True
        return receipt
    finally:
        if not complete:
            owner.abort(deadline=clock() + 30)
