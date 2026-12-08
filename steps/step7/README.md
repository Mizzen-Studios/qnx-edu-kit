# Step 7 — hand off an IRQ to dispatch

F2 extension to Step 6; **host-tested queue only, native candidate unverified**.
Leave the accepted Step 6 binary and evidence untouched. The reference source
for this extension is [edu_async.c](../../native/edu_async.c).

1. Trace a regular `write("10\n", 3)` through `edu_write`. The handler copies
   the receive ID, sender identity and byte count into the FIFO, then returns
   `_RESMGR_NOREPLY`. Why would saving `ctp` instead be wrong?
2. Follow `start_next` to the factorial registers, and `edu_ist` from
   `InterruptAttachThread` through `InterruptWait`, own-bit acknowledgement
   and the pulse. The mutex protects the tiny MMIO/mailbox handoff; dispatch
   never waits on the device and the IST never replies to a write.
3. Follow the pulse back to `completion_pulse`: match the mailbox generation,
   recheck the pending sender, reply with the original byte count, and publish
   a result only on a successful reply. The active operation occupies one of
   eight slots; an additional valid blocking write gets `EAGAIN`.
4. Run the portable FIFO test from the repository root:
   `python3 -m unittest discover -s tests -p test_edu_async_queue.py -v`.
   It exercises the actual queue code but no QNX interfaces.

Continue to [Step 8](../step8/README.md) for the reply/unblock exercise.
