# EDU F3 — owned-child recovery (host-reviewed, not run on QNX)

F2 stock R4 is the prerequisite, not F3 evidence. This follow-on requires
separate offline-build and capped target-slot approval. Do not run with
F1, F2, F4, or another EDU driver. Retain all attempts separately.

## Build and transport gate

- Pin original stock image/config, toolchain and clean source. Build
  `native/edu_async.c` with the same stock PCI/IRQ configuration as F2
  and `-DEDU_F3_RECOVERY`, the POSIX observer `native/edu_async_client.c`,
  and `native/edu_f3_owner.c`. The first requires the QNX PCI, interrupt
  and resource-manager interfaces; the owner requires native POSIX spawn
  file actions, poll, wait semantics and signals. Host CC is not qcc.
- Use a fresh private root-owned staging directory, no symlinks or
  alternate executables, and no inherited SIGCHLD autoreap. Hash all three
  ELFs and require exact serial byte readback before execution. Finish and
  reap the offline SDK phase before taking the separately authorized
  target slot. Verify one EDU and the stock same-boot PCI inventory,
  `procnto`, path absence, lease, resources, owner identity and boot pins.
- The owner expects a dedicated pipe/console command channel. Keep a
  separate observation channel for logs, `pidin`, endpoint inspection and
  a bounded read-only result check. The outer controller must map its
  observations to `tools/edu_f3_gate.py`, bind them to actual owned child
  handles and logs, and durably retain evidence. That guarded serial
  integration is not supplied or verified by the host custody test.
  Retain the fresh private `owner.log` as well as the live replies. The
  owner syncs operation outcomes to that file before reporting them on
  stdout, ignores SIGPIPE itself (not in spawned children), and records
  each abort stop/wait outcome there if the reply pipe is lost. The
  journal is evidence to inspect on failure, not a substitute for a
  working transport or for outer cleanup.
- Host policy rehearsal uses a recorded stop row only; the host adapter
  is never sent the owned-driver kill action. Both paths must pass the
  same held-write/ACK/REPLY and EAGAIN checks before proceeding.

## Single sequence (no retry)

1. Issue `start-trap`, verify spawn, quiescence and readiness, then
   `start-observer`. Capture the exact IRQ/ACK trap row and observer
   waiting row, matching owned PID in a fresh `pidin -p PID threads`
   sample in REPLY, and independent pre-result read returning EAGAIN.
   Compare errno and signal numbers from the QNX build/fixture, not Linux.
2. Only then issue `stop-trap`. The child-reaping owner sends SIGKILL
   to the retained unreaped child, never to a PID from the console.
   Require SIGKILL wait status, old PID and endpoint absent, and
   `collect-observer` with independent exit 3. Bind the raw write row
   and numeric errno to the owned observer and review the actual QNX
   process-death meaning. Do not signal/restart that observer; EINTR,
   EAGAIN, a short write and a normal result do not demonstrate death.
3. Only then issue `start-replacement`. Require exclusive PCI attach,
   idle factorial and DMA engines, no unknown pending bits, and an
   independently parsed zero pending readback before readiness. The
   opt-in driver can acknowledge only the stale factorial cause; no
   reset, DMA writes, or broad ACK. Once ready issue `start-reader`;
   require fresh sequence 1 IRQ, factorial 3628800, ACK zero, three-byte
   write and reader exit 0 at `collect-reader`.
4. Issue `stop-replacement`, confirm its separately collected SIGKILL
   wait, the endpoint absent and all children reaped, unchanged
   procnto and stock pins, then clean guest shutdown, outer owner reap
   and lease release. The driver SIGKILL is not a guest shutdown.
   On mismatch close the command channel, retain failure evidence and
   bound abort; if reap is uncertain or the owner disappears, only the outer
   owner may terminate its disposable guest. No automatic retry.

No native build, observation, errno claim, shutdown, lease acquisition
or clock/cap claim follows from the host tests.
