# Step 8 — a completed IRQ is not a completed write

Run only in the separately authorized native lab; see the
[F2 acceptance plan](../../docs/edu-f2-native-plan.md). This is an opt-in,
one-shot lesson, not the default service behavior.

1. Start `edu_async` with `--lesson-missing-reply` and start the foreground
   observer `edu_async_client 10 EINTR`. Wait for
   `EDU ASYNC trap missing MsgReply … result=3628800 ack=00000000`.
2. The hardware operation is done, but the client still waits. Point out the
   missing `MsgReply` in the trap branch of `completion_pulse`: returning
   from the pulse handler doesn't reply to the earlier write.
3. Ctrl-C the **client**, not the driver. The client's SIGINT handler does not
   restart the write. The resource manager's unblock handler checks the
   sender and the kernel unblock flag, removes the reply right and returns
   `EINTR`. If canceled before hardware completion, the active slot instead
   keeps only its hardware reservation until the pulse arrives.
4. From the same driver process, run `edu_async_client 10 3628800` without
   restarting the server. The trap is spent; the next write must get its own
   byte-count reply and read back its own factorial.
