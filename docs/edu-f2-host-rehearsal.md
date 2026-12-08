# F2 serial transfer / teardown — host rehearsal only

The historical `docs/acceptance/edu-f2-20261208/target-r2.json` remains
unchanged: one ELF verified, zero executions, no owner final receipt.
The retained raw serial ends at exactly 1 MiB and does not reach the
last progress line in the controller log. This is not proof of a
particular file-size limit or kill mechanism.

The owner preserves the 128-byte octal shell chunks and line pacing,
but no longer sleeps after the final fragment or rewrites the whole
serial transcript on every read. An ACK needs a complete exact line
and is emitted only on successful guest writes. A stalled write or
partial ACK stays subject to the owner deadline and controller loss
checks. Target-side full readback and hash verification still gate
chmod and execution; host ACK simulation does not replace them.

Host reproduction (point the variable to the retained R2 SDK **output**
directory containing both ELF files; no binaries are executed):

```sh
EDU_F2_REHEARSAL_BUILD=/path/to/retained/sdk-case/build \
EDU_F2_REHEARSAL_SCOPE=1 ./verify.sh --host-only
```

Verified against the retained build receipt SHA-256
`99b13d71a7cb2751ec729c0ffba1833e7bb59abc8960c5c956be221142c46371`:

| ELF | Bytes | SHA-256 | Host mock ACKs (including truncate) |
| --- | ---: | --- | ---: |
| edu_async | 174664 | 8db0e84b1d833af453aac6321efb941180e48992a97cc81ce77b74f78e684e01 | 1366 |
| edu_async_client | 66464 | 54a0fad3b6e8642bb5abaeb3c20fa4e79f40d71574186330f991f509caf95f2f | 521 |

Fragmented ACKs reconstructed both exact hashes. A lost LF drove the
marker timeout and stopped later chunks; a TERM-resistant Python
stand-in was killed and reaped. Its atomic, fsynced teardown receipt
survived an injected final-evidence failure. A separate user-scope
rehearsal inherited the same lifetime pipe and recorded the child reap
after the controller was SIGKILLed. Neither test used the lease, SDK,
QEMU, or QNX. Full suite: 206 cases, 2 unrelated skips.

## Still gated

- No retry or new boot is authorized. A future separately authorized
  run needs a supervised host path with enough wall time for the full
  bounded 900-second target window plus teardown and final hashing.
  Verify that path's timeout does not kill the owner scope with the
  controller and that file-size/free-space limits allow the complete logs.
- `owner-teardown.json` records the owner's actual child wait status
  before final hashing; it is not a native acceptance receipt. If the
  owner itself is hard-killed, it cannot attest to the reap. A separate
  supervisor/census must preserve that distinction; absence of processes
  must not be promoted to an owner clean-exit claim.
- Preserve prior receipts; require fresh control and unchanged input pins,
  same-boot target readbacks and F2 oracle results, clean guest shutdown,
  matching owner teardown/final evidence, and post-run host checks.
