# F2 attempt R4: host payload gate only

This gate does not spend a boot, authorize production cutover, or count as
QNX acceptance. Keep earlier attempt receipts unchanged. Reuse only the
pinned retained R2 build, with the recorded build-receipt hash, both ELF
hashes/sizes, exact source/build inputs, toolchain provenance and immutable
stock pins validated by the production runner. Do not rebuild to make a
rehearsal pass.

Run `python3 tools/rehearse_f2_staging.py --echo-enabled BUILD_JSON ELF_DIR NEW_RECEIPT_DIR`
against those two retained ELFs. With no chroot the host substitutes private
paths of identical wire length after production command construction; the
host tty must echo every complete command, including the failure-prone
896-byte probe. Verify status VERIFIED, per-file ELF digest and size,
production target path, 192-byte chunk size and 912/349 total ACKs
(including probe and init), max command 896, and 1265 echoed commands
(including both echo-disable requests and both readbacks). Require shell
reaped and both files removed. The rehearsal executes neither ELF.

Before a separately admitted stock attempt, bind this receipt to actual
runner/stager bytes, retained build and stock pins; require clean exact-
commit CI, a successful shared-guard route and custody rehearsal, and a
single time-bounded slot including cleanup. Any mismatch, doubtful ownership,
missing/double ACK, short readback or teardown uncertainty is a stop, not a
retry or fallback. A target pass still needs both same-boot byte-exact
readbacks before execution, the complete native oracle, guest-initiated
shutdown and matching durable owner teardown evidence.

## Managed host cutover

R4 uses the standalone shared guard specified in CANopy's
[qnx-host-guard-cutover.md](https://github.com/Mizzen-Studios/canopy-qnx/blob/f9c83ca/docs/qnx-host-guard-cutover.md).
The capped 1,020-second user service starts the guard, which supervises
the complete target transaction for at most 1,010 seconds, including
the guard's separate teardown allowance. The target owner stays in that
same service subtree and uses a controller-lifetime pipe, not a lease
descriptor. Missing guard, journal, guard verdict, owner teardown or
service-subtree evidence is not success. Do not rerun a refused or
ambiguous dispatch without reviewing the original receipts.

After coordinated cutover and separate boot authorization, use a fresh
private work directory directly under the controller share, containing
only the reviewed retained build receipt and matching SDK evidence/build
tree. Do not reuse a work directory containing `native-control`. No SDK
startup or rebuild is needed. Prepare a fresh echo-enabled proof using
the current checkout as above. With `R4_WORK`, `STOCK`, `STAGING_RESULT`
(the new proof's `result.json`), `SERVICE_RECEIPT` (not yet existing), and
the existing absolute `EDU_CONTROLLER` set:

```sh
env -u EDU_LEASE_PATH -u EDU_STOCK_LEASE_FD -u EDU_STOCK_LOCAL_LOCK \
  EDU_SPLIT_APPROVED=1 EDU_CONTROLLER="$EDU_CONTROLLER" \
  python3 tools/edu_f2_target.py --execute-target --work "$R4_WORK" \
  --pinned "$STOCK" --staging-result "$STAGING_RESULT" \
  --service-receipt "$SERVICE_RECEIPT"
python3 tools/bounded_runner.py collect "$SERVICE_RECEIPT" --wait 30
```

Check `guard-verified.json`, `reaped.json`, and the original owner and
target receipts. Repeated collection is readback, not a new launch.

Old split-host native/SDK execution routes are retired. Standalone
QEMU/qtest routes are not managed-host entrypoints; offline host tests,
provenance checks and build/plan documentation are retained. Repository
history, older external copies and arbitrary local/operator dispatch
are outside this source gate and must stay disabled on the shared host.
Inspect and quarantine unresolved SDK queue files before admission;
historical `.running` files are not terminal proof.
