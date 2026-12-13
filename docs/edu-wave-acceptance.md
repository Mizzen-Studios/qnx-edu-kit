# Combined EDU acceptance review — host preparation only

**10 Dec recording:** [video](https://youtu.be/nKoNnGrwyS0) · [recording-run receipt](acceptance/edu-video-capture-20261210/RESULT.md).

HostShare owns admission. This checklist authorizes no SDK launch, QNX boot,
lease takeover, credential change, or publication. Preserve the original
F1 and all three F2 target receipts and keep later attempts separately numbered.

| Gate | Required before reporting success |
| --- | --- |
| F1 | Preserve accepted offline/shared receipt; no replay needed. |
| F2 | [R4](site/docs/acceptance/edu-f2-20261208/target-r4.json) accepted the guarded stock F2 run; do not replay it for F3. Earlier blocked attempts remain historical. R2 timed out after one readback, before execution; no owner final receipt or guest shutdown. [R3](site/docs/acceptance/edu-f2-20261208/target-r3.json) stopped at the first 896-byte probe, before any readback; the host reaped the owner/emulator, but there was no guest-initiated shutdown. Any new attempt requires separate authorization and a supervised-window rehearsal; retained R2 ELFs may be reused only if exact build/source/stock pins and file hashes still match. Require both target readbacks, complete same-boot native oracle, clean shutdown and matching owner teardown/final evidence. |
| F3 | [Owned-child plan](edu-f3-native-plan.md). F2 prerequisite satisfied; native F3 remains blocked. Review and bind the QNX owner adapter and actual errno interpretation. Offline build the opt-in F3 driver, pin ELF/serial readbacks, one approved boot and one replacement; capture ordered owned PID and boot evidence, failed unsignalled write, guarded reprobe before readiness, fresh IRQ/response and cleanup. No retry on uncertain ownership or failed quiescence. |
| F4 | Independent lesson, not a follow-up inside an F2/F3 slot. Resolve same-stock BAR0/IRQ and an unused numeric UID/GID with independently reviewed stock evidence before build; recheck against a read-only live inventory before exec. Run two 15 s invocations of the same checked ELF; require wrong-order registration EPERM, correct registration and identity drop, allowed BAR read and adjacent mmap EPERM, independent numeric credentials and cleanup. No IRQ exercise. |

## Window and ownership

- The 8998dd0 host rehearsal verifies both full payload hashes with mock
  ACKs and verifies owner teardown after controller loss in a user scope.
  Host file size soft/hard limits were unlimited; the workspace filesystem
  had 52 GiB available at inspection. These do not prove the final evidence
  filesystem or a long running tool path. Verify the actual output mount,
  quota and inherited limits, and rehearse a no-guest supervised controller
  and owner for the full window. Do not treat an exec timeout override or
  process-handle return as proof of survival.
- Live host census during this review found a HostShare-owned QEMU and
  canonical lease holder in the same user scope. This was not the failed
  F2 owner. Do not interrupt it; recheck scope, lease, SDK queue and process
  ownership immediately before any future admitted slot. No owner reap
  claim follows from a process being absent.
- Budget proposal: one serialized offline SDK stage (1 GiB guest) or one
  native stage (512 MiB guest), never overlap; host 2 GiB, 1 vCPU, CPU100%,
  nice15, TCG256, reserve64, swap0, isolated NIC. Do not expand caps to
  compensate for transfer stalls. Allow native owner at most 900 s, plus
  at least 120 s outer controller margin for teardown/hash/evidence
  (verify a 1,020 s minimum control path). F3's scenario 120 s and abort
  30 s and F4's two 15 s watchdogs are inside the native slot. Budget
  transfers separately within the slot and stop on any pin, deadline,
  lease or cleanup mismatch. No automatic retry; SDK failure stops before
  a target slot. Keep raw captures private; only reviewed source, docs and
  sanitized receipts are eligible for publication under owner authorization.

### R3 transport review (host only)

The retained private serial, first transfer event stream and command result
hashes match the R3 receipt. The only staging send was the 896-byte line
probe. The old staging code reached its echo rejection only after finding
the exact standalone probe ACK; the sent probe (minus LF) was also present
in the exchange buffer. The staging window was intentionally excluded from
the raw serial file, so its prompt/line framing and whether the shell or
TTY produced the extra copy cannot be reconstructed. This is not evidence
of truncation, an unsupported stock line length or a QNX TTY defect.

The host fix keeps the bounded `stty -echo` attempt, but does not use absence
of an echo as the success criterion. A prompt-prefixed marker, a command
echo alone, a late ACK and a duplicate in the sampled exchange cannot
advance the probe. Even an ACK for every chunk is insufficient without a
successful framed `od` and byte-for-byte comparison. No raw staging window
is published. Linux TTY/host replay results are not QNX readbacks.

### Independent follow-on preparation

- **F3:** The host policy rejects an invalid replacement IRQ before
  requesting its result and rejects an unbound result before normal
  cleanup (the failure path calls bounded abort). The test test uses Linux fixtures. The guest custody helper owns child handles and
  wait status and does not signal the observer; the guarded native serial
  bridge and reviewed QNX errno evidence remain outstanding.
- **F4:** The retained F1 IRQ rows corroborate IRQ source only. For fixture
  review, pair stock hashes and machine identity with the matching PCI
  inventory row (BDF, vendor/device, physical memory BAR base and extent,
  plus named IRQ source/value). Pair the proposed numeric identity with
  matching UID and GID account/group absence and active-process real and
  effective credential absence; retain the supporting inventory privately.
  Have an independent reviewer bind those facts to the same stock fixture
  before compile and compare again against the live inventory before
  execution. No reviewed BAR or unused identity was established.

## Wave-2 host-only evidence boundaries

- F3 review now checks the owner ELF readback against a separate pin and
  requires owned wait rows for both the reader exit and replacement stop.
  This verifies evidence shape and consistency, not the live adapter or
  a QNX process-death outcome on the current tip.
- F4 rejects malformed credential-header pins and mismatched samples.
  Independently verified stock BAR0 extent, IRQ and unused UID/GID remain
  prerequisites. A synthetic credential sample cannot satisfy them.
