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
