id: qnx-edu-kit
title: Build and debug a QNX device driver in QEMU
summary: Make a device test fail despite exit zero, correct it, and finish with /dev/edu.
categories: QNX, PCI
tags: intermediate
platforms: QEMU
published: 2026-11-15
featured: false
status: published
authors: Mizzen Studios
feedback_link: https://github.com/Mizzen-Studios/qnx-edu-kit/issues

# Build and debug a QNX device driver in QEMU

## Overview
Duration: 2:00

Build a driver for QEMU's teaching device. You will deliberately produce a wrong device result, explain why exit zero didn't catch it, and exercise the driver through a file.

### What you'll need

- Basic C and shell skills, a Git checkout, and Python 3.
- For native exercises: a Linux host with an existing licensed QNX SDP 8.0, QEMU x86_64, and systemd user scopes.
- An external work directory and the operator's exclusive guest slot.

[Video](https://youtu.be/hI8-QtwMg8A): 15 Nov 2026, recording-20261115b/retry-20261115c, 106 files, source 6822229b. Its [receipt](../docs/acceptance/recording-20261115b/retry-20261115c/RESULT.md) describes the earlier split-host route, not validation of this CLI. See [Limits](../docs/edu-cli-limits.md) before starting a guest.

## 1. Predict the trap
Duration: 2:00

**Predict:** Does exit zero prove a peripheral did the requested operation?

**Run:** Open the [host reasoning lab](../docs/site/codelab/qnx-traps/index.html), answer the oracle question, and check it. No guest starts.

**See — 15 Nov:** `LEARNER_RC=0` follows the wrong readback in the [wrong native capture](../docs/acceptance/recording-20261115b/retry-20261115c/wrong-native.txt).

**Explain:** Process success and the experiment's fixed expected value are different checks.

## 2. Find the device
Duration: 3:00

**Predict:** What makes the same source talk to a physical or virtual device without using a hard-coded guest address?

**Run:** Compare the [PCI discovery example](../steps/step2/solution/main.c) with this mapping. These are conceptual equivalents, not interchangeable APIs.

| Linux concept | In this QNX lab |
|---|---|
| PCI match and bind | PCI server lookup and exclusive attach |
| BAR mapping and register access | Checked BAR lookup and device memory mapping |
| Interrupt handling | InterruptAttachThread and InterruptWait |
| Character-device operations | Resource-manager callbacks and per-open state |

**See — 15 Nov:** `LEARNER_MMIO id=010000ed` starts the [recorded probe line](../docs/acceptance/recording-20261115b/retry-20261115c/correct-native.txt).

**Explain:** PCI discovers the region; the EDU ID verifies the registers respond as the intended device.

## 3. Prepare your own image
Duration: 5:00

**Predict:** Will a default QEMU guest have EDU without an added device?

**Run:** In the repository root, set the first two paths to your own; set the shared lease path if your host has one. First run doctor, then build the image.

```sh
export EDU_SDP_ENV=/path/to/existing/qnxsdp-env.sh
export EDU_WORK="$HOME/edu-work"
python3 tools/edu.py doctor
python3 tools/edu.py image
```

**See — 15 Nov:** The capture's [serial output](../docs/acceptance/recording-20261115b/retry-20261115c/wrong-native.txt) includes `EDU TARGET QNX 8.0.0 x86pc`. Your output is not assumed to match until you run it.

**Explain:** The CLI sources SDP, builds a stock guest with an EDU device snippet, and keeps licensed files outside Git.

## 4. Observe the wrong edit
Duration: 5:00

**Predict:** Writing `0x12345679` will still produce a valid complement. Will it pass the lesson?

**Run:** Copy the [step 3 learner source](../docs/acceptance/coherent-stock-20261113/correct.c) to `$EDU_WORK/step3.c`. Change only the `chosen` operand from `0x12345678` to `0x12345679`. Don't change the host oracle.

```sh
python3 tools/edu.py build step3 --source "$EDU_WORK/step3.c"
python3 tools/edu.py run step3
```

**See — 15 Nov:** `LEARNER_MMIO id=010000ed write=12345679 read=edcba986` in the [wrong capture](../docs/acceptance/recording-20261115b/retry-20261115c/wrong-native.txt). The captured learner process exited zero; the oracle failed.

**Explain:** A consistent complement isn't enough when the input itself was wrong. Preserve the failed attempt before correcting it.

## 5. Fix the input, not the check
Duration: 4:00

**Predict:** What happens if you correct the operand but don't rebuild?

**Run:** Correct only the operand and repeat the build and run above. Then inspect the recorded checks:

```sh
python3 tools/edu.py check step3
```

**See — 15 Nov:** `LEARNER_MMIO id=010000ed write=12345678 read=edcba987` in the [corrected capture](../docs/acceptance/recording-20261115b/retry-20261115c/correct-native.txt).

**Explain:** The tool binds source bytes to the built binary and readback. Editing invalidates the previous observation for current-source purposes.

## 6. Follow an interrupt
Duration: 4:00

**Predict:** Why check and clear a device's pending bit rather than trusting a wakeup?

**Run:** Trace the interrupt path in the [step 6 source](../steps/step6/solution/main.c). Sketch where the driver waits, checks, acknowledges, and publishes.

![Driver and resource-manager design](../docs/diagrams/resmgr.svg)

**See — 15 Nov:** `EDU RESMGR IRQ completion=1 input=10 result=3628800 ack=00000000` in the [finish capture](../docs/acceptance/recording-20261115b/retry-20261115c/finish-native.txt).

**Explain:** A wakeup alone doesn't identify its cause. The device status and the cleared pending bit provide the observation.

## 7. Go through /dev/edu
Duration: 5:00

**Predict:** Will writing 10 return the result through the same interface as reading a register?

**Run:** Copy the [step 6 worked source](../steps/step6/solution/main.c) to `$EDU_WORK/step6.c`, then run:

```sh
python3 tools/edu.py build step6 --source "$EDU_WORK/step6.c"
python3 tools/edu.py run step6
python3 tools/edu.py check step6
```

**See — 15 Nov:** `LEARNER_DEV_EDU write_rc=0 read_rc=0 result=3628800` in the [finish capture](../docs/acceptance/recording-20261115b/retry-20261115c/finish-native.txt).

**Explain:** The resource manager translates file operations into a device operation and a bounded result read. The client doesn't need to know the register addresses.

## 8. Keep evidence separate
Duration: 3:00

**Predict:** Can the video certify a small edit you make today?

**Run:** In your workspace, compare each attempt's `manifest.json` with its dated `native-*.json` and matching log. Redact paths, identities and licensed bytes before sharing evidence. The [reference](reference.md) preserves the earlier stock route; the [legacy custom IFS route](../docs/learner-route-custom-legacy.md) is separate.

**See — 15 Nov:** `LEARNER_BIND source=...` in the [corrected capture](../docs/acceptance/recording-20261115b/retry-20261115c/correct-native.txt) identifies that run, not your source.

**Explain:** A durable result needs a date, source SHA, observed output, and cleanup status. Read the [Limits](../docs/edu-cli-limits.md) before drawing broader conclusions.
