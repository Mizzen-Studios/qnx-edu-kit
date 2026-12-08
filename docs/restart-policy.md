# Restart-safe re-probe contract

Design specification, NOT a QNX implementation or measured recovery result.
Host model: host/edu_model.py:Reprobe; tests: tests/test_model.py:RestartDesign.

## Invariants

- Publish the endpoint only after all setup succeeds; readiness is not process existence.
- Stop accepting requests before teardown. Resolve or explicitly fail existing clients.
- Process death does not reset device state. Inspect busy and owned IRQ status on re-probe.
- Busy work requires a bounded drain or explicit failure. Do not guess that reset is supported.
- Release endpoint, IST, abilities bookkeeping, BAR mapping and PCI attachment in reverse acquisition order.
- A replacement must acquire fresh handles and mappings; no pointer/handle survives process death.
- Drain only owned stale interrupt causes before readiness. Do not acknowledge unrelated shared IRQs.
- Preserve generation/counters in an external observer if survival is needed; the driver cannot certify its own crash.

## Host design tests

Every acquisition position is fault-injected and reverse unwind is asserted.
Stale status is cleared on re-probe; busy re-probe fails closed, duplicate attach
is rejected, stop is idempotent. These model tests are deterministic and do not
exercise QNX, actual masking, kernel cleanup, client wakeup or PCI server ownership.

## Target acceptance still required

Capture PID, build hash and device identity before and after controlled process
replacement. Test idle, in-flight factorial, IRQ pending, client blocked and each
partial setup failure. Assert bounded client errors, no stale success, no leaked
PCI ownership and no IRQ storm. Use only a verified driver PID, never a broad
process-name kill. Supervisor choice/commands and retry limits remain target
review work; no executable SLM/HAM recipe is fabricated here.

## F3: one-boot recovery gate (not run)

Use a separate approved slot after F2. Reuse the reviewed F2 driver and
observers only after their own gates pass. Use two invocations of the exact
same ELF, recording its binary hash and serial byte readback. Use the
missing-reply mode only to hold the first observer after an acknowledged
completion; this is **not** proof of recovery during active DMA.

1. Capture stock, owner, boot identity, `procnto` PID and a guest monotonic
   clock sample. Record the owned driver and observer PIDs. Confirm the
   client's REPLY state and no published result before killing only that
   driver. A watchdog bounds each transition. Do not cancel or signal the
   client: capture its actual failed syscall, numeric errno and exit status.
   Never substitute the F2 EINTR cancellation result.
2. Require old PID and endpoint gone. Inspect EDU busy and own IRQ status;
   drain only an observed owned stale cause, and verify idle before any
   replacement registration. If ownership or quiescence cannot be verified,
   stop/reap under the bounded VM owner. Never reboot, retry a wedged device,
   or claim a PCI function reset. The replacement starts with fresh handles.
3. Start exactly one replacement (different PID) and verify registration.
   Require a new client's actual `10 → 3628800` plus IRQ/ack, not a cached
   result. Capture `procnto` identity and a later monotonic clock sample in
   the same boot. Require clean process and guest shutdown. Monotonic clock
   samples establish order only, not recovery latency.

### Host-only observer and receipt fragment

`edu_async_client 10 PROCESS_DEATH` emits the waiting PID before one blocking
`write`, records its raw return and numeric errno immediately, and does not
read, retry, or install the F2 cancellation handler. Exit 3 means a failed
write was observed; exit 4 means the write unexpectedly returned a byte count.
Neither exit establishes process-death causality. An interrupted write is not
the required death observation; preserve it without promoting it.

After collecting the dedicated observer capture and its independently observed
exit status, produce a JSON fragment using:

```sh
python3 tools/edu_f3_observation.py "$OBSERVER_LOG" \
  --observer-pid "$OWNED_OBSERVER_PID" --exit-status "$OBSERVER_STATUS" \
  --source QNX_SERIAL > f3-write-observation.json
```

The fragment does not evaluate native acceptance. Preserve the original log
and bind it and the fragment to the owner, source/ELF hashes, same boot and
the ordered evidence above. The remaining native supervision, kill boundary,
quiescence and fresh I/O checks are not automated by this parser.

Host fixtures use `SYNTHETIC_HOST`: an inherited Linux pipe with no reader
produces a real host `EPIPE` (with SIGPIPE suppressed only in the fixture); a
pipe with a reader exercises unexpected success. Neither models QNX driver
death or predicts QNX errno. Parser-only fixtures use deliberately synthetic
rows. Run these checks with `sh verify.sh --host-only`.

### Host-prepared supervision and quiescence

The opt-in `-DEDU_F3_RECOVERY` build uses an exclusive PCI attachment to
sample factorial status, the DMA run bit, and IRQ status before endpoint
registration. A busy engine or unknown IRQ bit fails without an ack.
Only an observed, sole factorial pending bit can be cleared; a second idle
and IRQ-clear sample is mandatory. The F3 build removes broad startup and
shutdown acks and attaches the IST before registration. Default F2 and
the F1 route do not select this build. The C host test injects register
values; it does not exercise MMIO or an actual IRQ.

`tools.edu_f3_gate.supervise` implements the fixed one-replacement policy
against a trusted owner adapter; the test adapter is synthetic. The policy
stops before kill if the owned observer is not held in REPLY with no
published result, and stops before replacement on an unbound or
unreviewed write error. It binds the original observer rows by SHA-256,
checks actual write return, numeric errno and independent wait status,
and compares independent stock/ELF pins and ordered same-boot records.
The gate requires a separately reviewed QNX error interpretation; it
does not guess an errno from the Linux test or accept F2 cancellation.

A QNX owner adapter is still required: it must preserve exact child
handles, recheck owned wait/REPLY state at signal time, enforce absolute
deadlines itself, gate execution on ELF readbacks, and persist original
capture, abort and reap records even on controller loss. The policy's
120 s scenario cap and 30 s abort budget do not include boot, transfers
or host-owner teardown. Neither the Python gate nor the tests are
admission or native acceptance. See [combined review](edu-wave-acceptance.md).
