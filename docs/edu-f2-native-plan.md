# EDU F2 — native acceptance plan (see dated receipts)

[Steps 7](../steps/step7/README.md) and [8](../steps/step8/README.md) are an
opt-in extension. The synchronous F1 binary, scripts and
[F1 receipts](acceptance/edu-f1-20261208/offline-shared-r1.json) are unchanged.
Host checks cover the exact portable queue implementation, not QNX ABIs,
interrupt/pulse delivery, cancellation ordering or actual PCI behavior.

## Gate and build

Use a separately approved lease and the existing licensed offline SDK, with
no activation, installs or SDK/binary redistribution. Record the clean source
SHA, approved stock artifact identity, and full hashes for source, ELF and
test image. Use a separate output directory outside Git, building QNX x86-64
with the existing SDP environment (see the [2026-12-08 build receipt](acceptance/edu-f2-20261208/build-r1.json) for the first execution):

```sh
qcc -Vgcc_ntox86_64 -std=gnu11 -O0 -g3 -Wall -Wextra -Werror -o edu_async "$src/native/edu_async.c" -lpci
qcc -Vgcc_ntox86_64 -std=gnu11 -O0 -g3 -Wall -Wextra -Werror -o edu_async_client "$src/native/edu_async_client.c"
```

Inject these two separately named binaries only through the approved stock
workflow. Keep the established serial execution and caps:
HOST2GiB/CPU100%/nice15/TCG256/reserve64/swap0, 1 vCPU, SDK1GiB **or**
native512MiB, never both. Reap the SDK before opening the native slot. Use
the legacy `--pci-line` only for the already established stock route and log
PCI metadata; do not rewrite routing. No QEMU boot or lease is used for F2 host-only checks.

The [first target receipt](acceptance/edu-f2-20261208/target-r1.json)
records one capped stock boot. The target reached its shell, but the harness
incorrectly expected `uname -m` to say `x86_64`; it returned `x86pc`. The
harness stopped before transferring either ELF. QEMU was reaped by the host
owner; this was not a guest-initiated shutdown. No native F2 check passed.
The approved SDK and target attempts were both consumed; no retry was made.

## Native pass criteria

- Own the driver PID; no second driver may hold EDU or `/dev/edu`. A startup
  error (including unsupported ABI, missing ability or wrong routing) is
  blocked, not pass. Start the normal driver; run `edu_async_client 10 3628800`,
  and verify exact three-byte reply, IRQ/pulse with zero completion bit after
  ack and exact readback. Capture driver thread identities/state where
  available. Verify separate clients get independent O_RDWR snapshots.
- Restart only the owned driver with `--lesson-missing-reply`. In a separate
  foreground terminal run `edu_async_client 10 EINTR`; use a watchdog (15s)
  to bound the whole subtest. After the trap marker and before Ctrl-C,
  verify that the client is waiting, no result is published, and dispatch
  can still open/read (expect `EAGAIN` before any successful result).
- To test saturation deterministically, while the trap holds slot one,
  launch seven separate blocking observer processes for inputs 2–8 with
  their expected factorials. Wait for each depth marker (2 through 8) before
  starting the next; then run `edu_async_client 9 EAGAIN` and require it
  to return while the other writers are still blocked. In a distinct repeat,
  use `2 EINTR` and send SIGINT to that queued client PID first; require
  its `EINTR`, no IRQ for its request and successful reuse of its slot.
- Ctrl-C the foreground trap client and require the server unblock marker
  and client `EINTR` (exit 0 from the observer). Require the remaining
  clients to drain in enqueue order, with exact snapshots and real
  IRQ/pulse per write. Verify `edu_async_client 10 3628800` on the same PID.
  A separate bounded run should terminate a waiting client to exercise
  disconnect cleanup; validate no stale result or wedged queue.
- Record exit/wait statuses, raw serial, owner-owned process cleanup and
  clean shutdown; save only sanitized receipts with hashes and run caps.
  A missing pulse, hanging client, nonzero ack bit, forced kill, unexpected
  fallback or unproven path does not pass. Do not retry a boot automatically.

## DMA boundary

F2 handles factorial-completion IRQ only. IRQ-backed DMA (up to 4 KiB) is
deferred: it requires separate native evidence for physical addressing,
buffer/cache ownership and DMA-specific completion/ack ordering. Existing
polled DMA remains unchanged and does not count as DMA IRQ evidence.
