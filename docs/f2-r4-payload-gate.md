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
