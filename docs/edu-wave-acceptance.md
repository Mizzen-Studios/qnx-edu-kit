# Combined EDU acceptance review — host preparation only

HostShare owns admission. This checklist authorizes no SDK launch, QNX boot,
lease takeover, credential change, or publication. Preserve the original
F1 and both F2 target receipts and keep later attempts separately numbered.

| Gate | Required before reporting success |
| --- | --- |
| F1 | Preserve accepted offline/shared receipt; no replay needed. |
| F2 | Two target attempts consumed. R2 timed out after one readback, before any execution; no owner final receipt or guest shutdown. Any new attempt requires separate authorization and a supervised-window rehearsal; retained R2 ELFs may be reused only if exact build/source/stock pins and file hashes still match. Require both target readbacks, complete same-boot native oracle, clean shutdown and matching owner teardown/final evidence. |
| F3 | Only after accepted F2. Review and bind the QNX owner adapter and actual errno interpretation. Offline build the opt-in F3 driver, pin ELF/serial readbacks, one approved boot and one replacement; capture ordered owned PID and boot evidence, failed unsignalled write, guarded reprobe before readiness, fresh IRQ/response and cleanup. No retry on uncertain ownership or failed quiescence. |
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
  a target slot. Keep private raw captures and publish nothing from this
  work.
