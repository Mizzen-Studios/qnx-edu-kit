# Learn to write a QNX device driver

**10 Dec recording:** [video](https://youtu.be/nKoNnGrwyS0) · [recording-run receipt](docs/acceptance/edu-video-capture-20261210/RESULT.md).

**Managed QNX host:** Native and SDK launch recipes below are historical
or standalone. Do not run them on the shared host. Only the
[guarded F2 R4 route](docs/f2-r4-payload-gate.md) is a current managed-host
candidate, and it requires coordinated cutover and separate approval.


For programmers who know C and are new to QNX. Build a driver for a virtual
device, break it on purpose, and learn why a program can succeed while the
device still gives the wrong answer.

- [Follow the tutorial](codelab/codelab.md)
- [Watch the demo](https://youtu.be/hI8-QtwMg8A) — 15 Nov 2026 capture, 106 files, source `6822229b` ([recording-20261115b/retry-20261115c](docs/acceptance/recording-20261115b/retry-20261115c/RESULT.md)).
- **2-minute host check:** run `sh verify.sh --host-only` with Python 3 in a Git checkout. No QNX setup needed.

See [STATUS.md](STATUS.md) for requirements, technical details and what has been tested.

## Try the QNX trap checker — HOST ONLY

[Open the five-step worksheet](docs/site/codelab/qnx-traps/index.html): messages, pulses, finite resource-manager reads, abilities and the exit-zero trap. Per-step diagnosis and fixes, no SDK. **Native validation NOT_RUN.** [Codelab and CLI](codelab/qnx-traps/qnx-traps.md).

## Five-minute HOST ONLY judge path

No QNX hardware, SDK, image or QEMU required. From the repository root with Python 3, Git, a host C compiler and a POSIX shell (make is optional):

1. Read [the source-bound wrong/correct/finish journey](docs/JUDGES.md).
2. Inspect [the one-notebook checklist](docs/coherent-journey.md) and [codelab](codelab/codelab.md); reading does not execute native commands.
3. Run HOST checks only:

~~~sh
sh verify.sh --host-only
python3 scripts/render_site.py --check
~~~

No EDU_* variables are required. The sh invocation avoids permission-denied errors when an archive/download loses executable bits; do not use sudo. Native setup is a separate optional route.

Then open [the local tutorial](docs/site/index.html). Predictions and HOST provenance checks are not QNX runtime proof or independent human learning acceptance.

## Evidence at a glance

| Evidence route | State |
|---|---|
| Recorded journey | Bounded source-bound observations; not current live health. |
| HOST checks | 179 Python tests (177 passed / 2 skipped); not native acceptance. |
| Native / reproduction scope | [Complete current status and limits](STATUS.md); separate licensed setup required. |
| Repository | PUBLIC; earlier private-state wording is stale. |

**Demo in QEMU; not a safety or latency claim.** Native evidence remains bound to its recorded source/image, not the current documentation tip.

[Current independent-stock result](docs/acceptance/independent-stock-20261119/RESULT.md) · [Canonical licensed learner route](docs/learner-route.md) · [Capability ledger](docs/capabilities.md) · [Dated history](docs/HISTORY.md) · [Path preservation policy](docs/PATHS.md).

Apache-2.0; Python stdlib only. No licensed SDK, image, secret or binary is distributed. Missing legal setup is BLOCKED; HOST checks cannot replace it. Native/full verify is not part of the judge path.

## Why QNX

The lesson uses QNX PCI attachment, MMIO, interrupt acknowledgement, a same-owner private pulse and resource-manager read/write handling at /dev/edu. Wrong and corrected observations teach why application exit 0 alone is not a device oracle.

## How we used AI

Developed with an AI coding agent under human direction: implementation, tests, documentation and evidence review were AI-assisted. HOST checks and recorded native receipts support only their stated scope; AI output is not independent human learner validation, attestation or QNX acceptance.
