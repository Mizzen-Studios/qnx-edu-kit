"""Private, offline controller derivative for the shared-boot F1 builder only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket

ROOT = Path(__file__).resolve().parents[1]
CONTROLLER = ROOT / "tools/owner_lab/guestctl.py"
SHUTDOWN_SECONDS = 120  # stock_sdk_owner also enforces a hard 150s stop limit


def controller_source():
    source = CONTROLLER.read_text()
    replacements = (
        ("'-nic','user,model=virtio-net-pci'", "'-nic','none','-snapshot'"),
        ("qmp=p/'qmp.sock'", "from edu_offline_sdk import powerdown\nqmp=p/'qmp.sock'"),
    )
    # Drop the entire fallback/forced-stop route from the private derivative.
    for old, new in replacements:
        if source.count(old) != 1:
            raise ValueError("review the offline derivative after controller changes")
        source = source.replace(old, new)
    start = source.index("elif mode=='stop':")
    end = source.index("elif mode=='exec':", start)
    source = source[:start] + "elif mode=='stop': powerdown(p)\n" + source[end:]
    compile(source, str(CONTROLLER), "exec")
    return source


def validate(guest, work):
    controller_source()
    for name in ("guest.qcow2", "seed.iso"):
        asset = guest / name
        if not asset.is_file() or not os.access(asset, os.R_OK) or not asset.stat().st_size:
            raise ValueError("missing existing SDK guest asset: " + name)
    # Keep the private QMP endpoint within Linux's sockaddr_un limit.
    if len(os.fsencode(work / "sdk-XXXXXXXX" / "qmp.sock")) >= 108:
        raise ValueError("use a shorter fresh EDU_WORK path for the private SDK QMP socket")


def stage(guest, case):
    controller = case / "guestctl.py"
    controller.write_text(controller_source())
    shutil.copyfile(__file__, case / "edu_offline_sdk.py")
    for name in ("guest.qcow2", "seed.iso", "shared"):
        (case / name).symlink_to(guest / name, target_is_directory=name == "shared")
    return controller


def shutdown_event(row):
    return (isinstance(row, dict) and row.get("event") == "SHUTDOWN"
            and row.get("data") == {"guest": True, "reason": "guest-shutdown"}
            and row["data"]["guest"] is True)


def powerdown(case):
    """Record an acknowledged ACPI request and its guest-originated QMP event."""
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(SHUTDOWN_SECONDS)
        sock.connect(str(case / "qmp.sock"))
        with sock.makefile("rwb", buffering=0) as stream:
            greeting = json.loads(stream.readline())
            if "QMP" not in greeting:
                raise ValueError("missing QMP greeting")

            def send(command):
                stream.write((json.dumps({"execute": command, "id": command}) + "\n").encode())

            def receive():
                line = stream.readline()
                if not line:
                    raise ValueError("QMP closed without clean guest shutdown evidence")
                return json.loads(line)

            send("qmp_capabilities")
            if receive() != {"return": {}, "id": "qmp_capabilities"}:
                raise ValueError("QMP capabilities rejected")
            send("system_powerdown")
            ack = event = None
            while ack is None or event is None:
                row = receive()
                if row.get("id") == "system_powerdown":
                    if row.get("return") != {} or "error" in row:
                        raise ValueError("QMP powerdown rejected")
                    ack = row
                elif row.get("event") == "SHUTDOWN":
                    if not shutdown_event(row):
                        raise ValueError("QMP shutdown was not guest-originated")
                    event = row
    (case / "guest-shutdown.json").write_text(json.dumps(event) + "\n")


def verify_stop(case, owner_rc, caps):
    paths = ("control/sdk-owner.json", "exit.json", "guest-shutdown.json", "launch.json")
    evidence = {path: (case / path).read_bytes() for path in paths}
    receipt, exited, event, launch = map(json.loads, evidence.values())
    exit_rc = exited.get("rc")
    argv = launch["args"]
    if (type(owner_rc) is not int or owner_rc != 0
            or any(type(receipt.get(k)) is not int or receipt[k] != 0
                   for k in ("stop_rc", "owner_child_rc"))
            or type(exit_rc) is not int or exit_rc != 0
            or receipt.get("status") != "REQUESTED_STOP"
            or receipt.get("stopped_reaped") is not True
            or receipt.get("caps") != caps or receipt.get("nice") != 15
            or any(k in receipt for k in ("error", "shutdown_resource_breach", "stop_error", "reap_error"))
            or not shutdown_event(event)
            or argv.count("-nic") != 1 or argv[argv.index("-nic") + 1:][:1] != ["none"]
            or "-netdev" in argv or "-net" in argv
            or receipt.get("cmdline") != " ".join(argv) + " "):
        raise ValueError("offline SDK clean shutdown, network mode or ownership not verified")
    return {"kind": "edu-f1-offline-sdk-v1", "nic": "none",
            "owner_rc": owner_rc, "controller_rc": receipt["owner_child_rc"],
            "qemu_rc": exit_rc, "stop_rc": receipt["stop_rc"],
            "sha256": {path: hashlib.sha256(data).hexdigest()
                       for path, data in evidence.items()}}
