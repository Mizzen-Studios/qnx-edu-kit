# Optional step 9 — register before dropping privilege

**Host-tested ordering model only.** This isolated lesson does not change the
default driver or take over `/dev/edu`. Its QNX adapter is neither cross-built
nor target-tested.

**Predict:** If you deny and lock PATHSPACE before calling `resmgr_attach()`,
will the path appear? Is mapping the next BAR page allowed after dropping root?

**Run (host):**

```sh
python3 -m unittest discover -s tests -p test_edu_f4_flow.py -v
```

**See:** The host test supplies errors to the same ordering code used by the
adapter. It accepts only `EPERM` at the wrong-order attach, and only `EPERM`
for the out-of-range map after successful registration, credential drop, I/O
level check and in-range mapping. A simulated success at either denial, or
any other error, fails the check. These are expectations, not observed QNX
errors.

**Explain:** Register the fixed teaching node before switching to the locked
non-root profile. PATHSPACE has no subrange; the fixed name is a program
constraint, not kernel pathname scoping. The non-root profile requests IO
level 1, one physical page and one IRQ source; it does not retain PATHSPACE.
The scoped SETUID/SETGID bootstrap grants are root-domain only. This lesson
does not attach an IRQ, drive MMIO, accept client I/O or install a security
policy.

For the separately authorized stock experiment, see the
[bounded F4 plan](../../docs/edu-f4-native-plan.md).
