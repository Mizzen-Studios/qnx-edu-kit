"""Fast staging contract checks without an ELF, lease, or native target."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from serial_readback import ACK, parse_readback, transfer


class FastStage(unittest.TestCase):
    def test_probe_before_mutation_and_no_retry_after_duplicate(self):
        wires = []

        def exchange(wire, marker, timeout):
            wires.append(wire)
            self.assertTrue(ACK.fullmatch(marker))
            return b"\n" + marker + b"\n" + marker + b"\n"

        with self.assertRaisesRegex(ValueError, "duplicate"):
            transfer(b"abc", "/data/edu-f2/edu_async", exchange, lambda _: None,
                     readback=lambda *_: self.fail("readback after failed probe"))
        self.assertEqual(len(wires), 1)
        self.assertEqual(len(wires[0]), 896)
        self.assertNotIn(b"edu_async", wires[0])

    def test_ack_never_substitutes_for_actual_bytes(self):
        wires = []

        def exchange(wire, marker, timeout):
            wires.append(wire)
            return b"\r\n" + marker + b"\r\n"

        with self.assertRaisesRegex(ValueError, "byte readback mismatch"):
            transfer(bytes(193), "/data/edu-f2/edu_async", exchange, lambda _: None,
                     readback=lambda *_: bytes(192))
        self.assertEqual(len(wires), 4)
        self.assertTrue(all(len(wire) <= 896 for wire in wires))

    def test_full_production_line_bounds(self):
        for name, size in (("edu_async", 174664), ("edu_async_client", 66464),
                           ("x" * 24, 256 * 1024)):
            wires = []
            payload = b"\xff" * size
            target = "/data/edu-f2/" + name

            def exchange(wire, marker, timeout):
                wires.append(wire)
                return b"\n" + marker + b"\n"

            result = transfer(payload, target, exchange, lambda _: None,
                              readback=lambda *_: payload)
            self.assertEqual(len(wires[0]), 896)
            self.assertIn(target.encode(), wires[1])
            self.assertTrue(all(len(wire) <= 896 for wire in wires))
            self.assertEqual(result["bytes"], size)

    def test_readback_rejects_ambiguous_or_malformed_frames(self):
        self.assertEqual(parse_readback(b"BEGIN\r\n 00 ff\r\nEND\n", b"BEGIN", b"END"),
                         b"\x00\xff")
        for raw in (b"BEGIN\n00\nBEGIN\nEND\n", b"BEGIN\nzz\nEND\n", b"END\nBEGIN\n"):
            with self.assertRaises(ValueError):
                parse_readback(raw, b"BEGIN", b"END")
