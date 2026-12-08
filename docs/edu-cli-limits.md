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
