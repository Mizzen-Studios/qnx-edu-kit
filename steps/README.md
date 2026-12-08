# Six teaching snapshots — reference, not the entry route

**Start here:** [working stock learner route](../docs/learner-route.md), then the [coherent own notebook](../docs/coherent-journey.md). Advanced lab prerequisites: existing licensed SDP, exclusive SDK/QEMU lease and approved hashed stock IFS/disk handoff. Do not use reference checks as learner completion. The [new coherent own result](../docs/acceptance/coherent-stock-20261113/RESULT.md) is bound to runtime source769a4c9, not automatically to later teaching edits.

Follow [E2 build order](../docs/e2-build-order.md) in a separate learner copy.
Each step has starter/main.c (deliberately incomplete) and solution/main.c.

| Step | Boundary | Native observation still required for this snapshot |
|---|---|---|
| 1 | QNX process | Actual target identity and STEP1 marker |
| 2 | PCI attach | Exclusive EDU attach and STEP2 marker |
| 3 | BAR registers | ID/complement operation and STEP3 marker |
| 4 | Factorial polling | Input10, result3628800 and STEP4 marker |
| 5 | IAT plus polled DMA | IRQ raise/wait/ack and64-byte exact roundtrip |
| 6 | IAT resource manager | Actual client shell echo10/cat3628800 |

All twelve snapshots have source-bound qcc compilation evidence, not native
execution acceptance. The separately accepted accumulated E1 reference is not
a substitute for executing these exact binaries. make check-stepN boots that
reference after checking source equivalence; it does not deploy learner code.

Keep each future runtime receipt bound to snapshot source, executable and image
hashes, effective caps, fresh raw serial and exit status. Run one exclusive
guest at a time under the canonical caps: HOST2GiB/CPU100%/nice15/TCG256/reserve64/swap0; SDK1GiB or native512MiB, each1vCPU. No SDK/binaries in git.
Step6 stays in dispatch:collect functional output before stopping its owned
process. Starter TODO exits must never be relabelled as native PASS.

## Optional F2 extension — native acceptance pending

[Step 7: separate IST and queued writes](step7/README.md) and
[Step 8: missing reply and Ctrl-C](step8/README.md) are host-stage lessons,
not a change to the six reference snapshots or their evidence.

Optional extension: [step 9 — register before dropping privilege](step9/README.md) (host ordering test only; no native result).
