# EDU F4 — bounded native acceptance plan (not run)

[Step 9](../steps/step9/README.md) is a standalone registration and ability
experiment. It does not use or replace the accepted F1 route or the opt-in
F2 asynchronous driver. No production least-privilege, secpol, QNX
compatibility or target-validation claim follows from the host test.

## Gate the fixture first

- Separately authorize one capped native slot and an offline compile. Use
  the existing licensed SDP only, with no install, activation, network
  licence login or redistribution. Complete and reap the SDK phase before
  starting the target. Use the established stock artifact and caps from the
  [F2 plan](edu-f2-native-plan.md): host 2 GiB, native 512 MiB, 1 vCPU,
  CPU100%/nice15/TCG256/reserve64/swap0. Do not run F2 as part of this plan.
- Pin a clean source SHA and stock artifact/config hashes. Bind build
  parameters to trusted stock PCI metadata: exactly one EDU (1234:11e8),
  physical memory BAR0 with at least two 4 KiB pages, and documented IRQ
  source for that boot. Verify the actual read-only PCI inventory against
  those values before running the ELF. No routing writes, guessed addresses,
  overlapping fixtures or arbitrary MMIO. Keep other EDU drivers stopped.
- Use a fresh, disposable guest and dedicated unused non-root numeric UID
  and GID with the same number. Require a fresh root exec context without
  unwanted locked abilities or inherited subranges. QNX *adds* subranges;
  it cannot remove older ones. EOL affects only unlocked abilities. Do not
  assume this demo can sanitize arbitrary launch contexts. If the stock
  context cannot be established, stop rather than changing platform policy.
- Require the lesson path to be absent; no test or unrelated client should
  connect to it. The probe registers the name temporarily with mode 0000
  and does not dispatch requests. It is not a driver activation.

In an isolated output directory outside Git (preflight must supply
`BAR0`, `IRQ` and `RUN_ID` as numeric constants):

```sh
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror \
  -DEDU_F4_BAR0="$BAR0" -DEDU_F4_IRQ="$IRQ" -DEDU_F4_IDENTITY="$RUN_ID" \
  -o edu_f4 "$src/native/edu_f4.c"
```

Record full ELF hash and verify transferred bytes. Treat any compile failure,
ability setup error or unsupported operation as blocked, with no automatic
retry or wider ability grant.

## One boot, two isolated invocations

1. Check the pinned stock machine identity (`x86pc` on this fixture),
   actual BAR/IRQ, path absence and PID ownership. Run `edu_f4 --wrong-order`
   as root, with a 15 s watchdog. Require ability seal success,
   `resmgr_attach` failure with observed numeric `EPERM`, normal exit 0, no
   credential or mapping steps, and no residual node. Compare with the exact
   same ELF and path in the next invocation.
2. Run `edu_f4 --correct-order` as root, with a 15 s watchdog. Require
   seal and registration success, credential drop, bounded IO level 1
   request and relinquishment, and an uncached read-only first-page mapping
   that matches the EDU ID. The same mapping request for the next page of
   the **same BAR** must fail with observed numeric `EPERM`; no read is
   performed on the denied page. An unexpectedly successful mapping is
   unmapped and fails the run. At `EDU F4 OBSERVE`, capture
   `pidin -p PID -f '%a %U %W %V %X'` for the owned PID during the
   five-second observation window. The [pidin format reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/p/pidin.html)
   specifies PID, real UID, effective UID, real GID, and effective GID in
   that order. Require an unambiguous numeric tuple: the same owned PID
   and four copies of the intended non-root identity, matching the probe.
   Preserve the raw observation; do not infer missing fields. Require exit 0, node gone, and process
   reaped. Missing pidin evidence or forced termination is not a pass.
3. On watchdog expiry terminate only the owned process, capture the stop
   reason, stop/reap the guest and release the lease. On normal exit
   independently verify cleanup and release the lease. Commit sanitized raw
   compile and serial logs with UTC date, exact source SHA, fixture/ELF
   hashes, caps, exit codes and cleanup evidence. Keep proprietary material
   outside Git.

The IRQ subrange is configured but intentionally not exercised (no IRQ
routing or mask effects); the test does not prove all other abilities are
denied. PATHSPACE is only a bootstrap permission, not a pathname filter.
See QNX's [ability reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.security.system/topic/manual/abilities_reference.html),
[`procmgr_ability()`](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/p/procmgr_ability.html)
and [`setuid()`](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/s/setuid.html).

## Host-only admission boundary

The portable ordering tests use injected results; do not use those errno
values as evidence of actual enforcement. Before the separately approved
compile, supply BAR0, IRQ and the unused identity from reviewed evidence, not
the F2 IRQ default alone. Repeat the PCI and credential checks on the live
fixture before execution; if they disagree with the compiled parameters,
preserve the blocked record without widening the subrange or recompiling in
the target slot. Neither a license login nor a fixture-changing trial boot
is part of host preparation.

The retained F1 serial is useful corroboration for an IRQ *source*:
PCI API 10, config line 11, pin 1, effective legacy line 11. This is not
a universal IRQ mapping and F4 does not exercise it. The qtest-assigned
BAR0 is not stock-guest BAR evidence. No reviewed same-stock physical BAR
base/size or unused numeric identity has been selected. Do not bake in
either from a default. Review UID/GID and group emptiness against the
target account databases and active process table; compare independent
numeric process credentials with the probe's UID/EUID/GID/EGID, not its
self-report alone. If clearing supplementary groups or any other contact
with the QNX API fails, preserve the exact failure; do not expand grants.

The offline `tools/edu_f4_gate.py` review checks fixture and ELF pins,
non-overlap, ordered application rows, watchdog window, wait status and
path/PID custody evidence. It also requires a successful PID-scoped
command entirely between the observed OBSERVE and END markers and
completed less than five seconds after OBSERVE. Collect command start,
completion, exit status, and full raw pidin output together as a
`credential_sample` bound to the owned PID, boot, owner run, and the
monotonic timestamp of this OBSERVE marker. Use the same monotonic clock
for marker and command timestamps. Require exactly one matching credential
row (and an optionally pinned exact stock header). The outer owner must
capture the markers promptly and verify custody; the offline gate cannot
authenticate timestamps or prove native acceptance.
