# EDU video capture — 10 Dec 2026

One guarded stock boot, approved on 10 Dec 2026 specifically for recording.
[Watch the recording](https://youtu.be/nKoNnGrwyS0) · [Sanitized JSON](receipt-sanitized.json)

**PASS — F2 R4 recorded lesson.** Two factorial requests completed with PCI-line IRQ pulses. The deliberate missing reply held the client in REPLY; interrupt produced EINTR and the driver recorded unblock. A new request succeeded on the same boot. This is not F3/F4 acceptance.

QEMU exited 0 and was reaped; detached service subtree was removed.

## Pinned SHA-256 values

- IFS: `68bbe1b49a9b723c09d152773ee323ec6ab576eb29de933bfe3f08fdae21c753`
- Stock disk: `0aee00c281f8eeb5b02c66555ed9517e317bb1503002a19dbf2b0155de336532`
- edu_async: `8db0e84b1d833af453aac6321efb941180e48992a97cc81ce77b74f78e684e01`
- edu_async_client: `54a0fad3b6e8642bb5abaeb3c20fa4e79f40d71574186330f991f509caf95f2f`

## Recorded evidence

Command timing uses the host clock (Unix seconds), not per-line serial timestamps.

| Command | Started | Ended |
|---|---:|---:|
| `mkdir` | 1796915802.647771 | 1796915803.070689 |
| `edu_async-transfer` | 1796915803.172322 | 1796916216.734635 |
| `edu_async_client-transfer` | 1796916216.836220 | 1796916376.201384 |
| `chmod` | 1796916376.302831 | 1796916376.413152 |
| `normal-start` | 1796916376.514848 | 1796916378.400240 |
| `normal` | 1796916378.455877 | 1796916378.735848 |
| `normal-stop` | 1796916378.837592 | 1796916378.901250 |
| `trap-start` | 1796916378.952405 | 1796916380.478330 |
| `trap-observe` | 1796916380.529602 | 1796916382.282558 |
| `trap-interrupt` | 1796916382.333450 | 1796916382.420100 |
| `recover` | 1796916382.521989 | 1796916394.361382 |
| `trap-stop` | 1796916394.463530 | 1796916394.517847 |
| `shutdown` | 1796916394.568841 | 1796916395.277164 |
