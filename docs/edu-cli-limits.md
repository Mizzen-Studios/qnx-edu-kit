# EDU CLI: limits and route choices

**Status: HOST review only; the current EDU CLI has no native acceptance receipt.**
The 15 Nov captures demonstrate the earlier split-host recipe and cannot certify
this CLI, a fresh image, or your source. No hardware, timing, safety, second SDK,
human completion, async, DMA IRQ, privilege, or restart claim follows.

- **Standard route:** existing SDP 8 on the same Linux host as QEMU. Initialize
  an external work directory. `edu image` uses `mkqnximage` with one vCPU,
  512 MiB and the EDU device. It never installs a licence or an SDK.
- **Historical evidence reproduction:** provide `--pinned /path/to/stock`
  before the command. Exact stock pins are checked; image regeneration is
  not attempted. Read the [pinned learner recipe](learner-route.md).
- **Split host:** an operator-provided executable selected with `--adapter`
  or `EDU_ADAPTER` receives the CLI arguments and the same environment.
  Use the [lease/controller recipe](coherent-journey.md) for the installation
  with an existing SDK VM. Do not try to start it through the default route.
- **Resources:** use one guest at a time. The stock serial runner uses a 2 GiB
  host scope, no swap and explicit guest teardown. Use `EDU_LEASE_PATH` for
  the lock shared with every other project (the local default is
  `$XDG_RUNTIME_DIR/qnx-native.lock`). Do not substitute an uncapped launch.
- **Output:** attempts are private; the raw serial may contain transfer bytes.
  Only commit sanitized, dated output explicitly bound to source. Exit 1
  indicates a failed check; exit 2 indicates a blocked invocation.

## Split-host F1 acceptance (operator review required)

`--adapter split-host` uses the existing capped SDK controller, the canonical
shared lease, and exact `--pinned` artifacts. Its `doctor` and `image` actions
only verify host files and hashes; neither starts the SDK or regenerates stock.
For `build`, `run`, and `check`, use a private external work directory directly
under the controller's shared mount. Set `EDU_CONTROLLER` to the absolute
reviewed controller path, and optionally set `EDU_SDP_ENV` to the existing
SDK guest environment path (default `/home/qnx/qnx800/qnxsdp-env.sh`).

With `EDU_CONTROLLER`, `EDU_STOCK` and a **fresh** `EDU_WORK` set, preview:

```sh
python3 tools/edu.py --adapter split-host --pinned "$EDU_STOCK" \
  --work "$EDU_WORK" accept-f1
```

After the operator reviews the exact commit and grants an exclusive slot,
prefix the same command with `EDU_SPLIT_APPROVED=1` and
`EDU_LEASE_PATH=/home/ubuntu/qnx-host/native-test.lock`, and append `--execute`.
The canonical lock must already exist; alternate paths and inherited locks
are refused.
Do not wrap it in another lease. One canonical lock covers two sequential
SDK sessions and three fresh target boots. Wait for SDK reaping and an
empty queue before each native phase. Use the checked-in original C examples
from the coherent November lab as inputs; **do not import its receipts**.
Only after the wrong run shows actual 12345679→edcba986, application rc 0 and
sole readback failure (CLI 1) does the batch create the one-constant correction.
It requires corrected PASS, then fresh step6 PASS with the existing stock
IRQ oracle and actual /dev/edu 10→3628800. Stop on any unexpected result;
do not resubmit a timed-out queue request or reuse a case.

Keep owner/queue logs, source/build hashes and all three native result bundles
private. Report an exact dated commit and sanitized excerpts only after review;
raw transfer logs and SDK artifacts must never be committed. Batch host tests
and preflight are not native acceptance.

### Optional one-boot F1 lane

Append `--shared-boot` to the preview (still no lease or launch). With parent
admission, the same execution prerequisites apply, including the canonical
lock and a fresh private case. This lane uses **one existing SDK session and
one target boot**. It prebuilds three separate ELFs with distinct slog2 set
names, reaps the SDK, transfers each ELF privately, and checks its exact byte
readback before executing it. The corrected ELF is not transferred until
the wrong attempt shows only the expected readback failure with application
exit zero; step6 is not transferred until corrected PASS. No retry.

Each phase has its own observation, source/object/ELF hashes and serial command
result. Final acceptance additionally requires the shared owner receipt,
unchanged pinned stock, serial digest and reaping. A failed or interrupted
batch can leave partial observations but has no final PASS. This is not a
fresh boot per phase or a correction built after failure; the strict lane
and historical evidence remain separate. Native status: NOT_RUN. Requires
review of the exact commit, an idle existing capped controller and queue,
2 GiB plus 64 MiB of available host memory, and an approved exclusive slot.

The shared-boot lane requires an **offline SDK build and a verified clean
shutdown before target launch**. The CLI derives a private controller from
the checked-in capped owner-lab source; it reuses the existing SDK disk via
QEMU snapshot mode, seed and 9p queue, and never edits the installed
controller. The builder has no NIC. Readiness has a 600-second owner deadline
and a 620-second caller limit; dispatch has a 600-second queue deadline and a
620-second caller limit. Stop uses ACPI only, with a 150-second hard owner
limit on the stop command and a 240-second caller limit for owner cleanup.
It requires a guest-originated QMP shutdown event and explicit zero statuses
for the build job, stop command, QEMU, controller child and SDK owner.
An empty process census alone is not enough. The private `offline-sdk.json`
binds the shutdown evidence; the final batch receipt binds its digest.
A missing or failed check blocks target launch. Preserve the case and
reconcile the original slot before any later attempt.
