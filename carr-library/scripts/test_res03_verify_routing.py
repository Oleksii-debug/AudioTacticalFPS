"""Negative controls for the historical episode routing oracle."""
import struct
import unittest
from res03_verify_routing import bounded_aux, isolated_channel


def pcm(pairs):
    return b''.join(struct.pack('<hh', *p) for p in pairs)


VALID = [(0, 0), (4, 0), (5, 0), (0, 0), (0, 0)]


class RoutingOracleTests(unittest.TestCase):
    def test_role_positive(self):
        isolated_channel(pcm(VALID), 0, [(1, 3)])

    def test_aux_positive(self):
        bounded_aux(pcm(VALID), 1, 3)

    def test_opposite_channel(self):
        with self.assertRaisesRegex(ValueError, 'opposite channel'):
            isolated_channel(pcm([(0, 0), (4, 1), *VALID[2:]]), 0, [(1, 3)])

    def test_early_role_leak(self):
        with self.assertRaisesRegex(ValueError, 'outside scheduled'):
            isolated_channel(pcm([(2, 0), *VALID[1:]]), 0, [(1, 3)])

    def test_late_role_leak(self):
        with self.assertRaisesRegex(ValueError, 'after final'):
            isolated_channel(pcm([*VALID[:-1], (2, 0)]), 0, [(1, 3)])

    def test_silent_role(self):
        with self.assertRaisesRegex(ValueError, 'silent scheduled'):
            isolated_channel(pcm([(0, 0)] * 5), 0, [(1, 3)])

    def test_overlapping_role_intervals(self):
        with self.assertRaisesRegex(ValueError, 'invalid role interval'):
            isolated_channel(pcm(VALID), 0, [(1, 3), (2, 4)])

    def test_clip_leak(self):
        with self.assertRaisesRegex(ValueError, 'auxiliary leakage'):
            bounded_aux(pcm([*VALID[:-1], (0, 2)]), 1, 3)

    def test_silent_clip(self):
        with self.assertRaisesRegex(ValueError, 'silent auxiliary'):
            bounded_aux(pcm([(0, 0)] * 5), 1, 3)


if __name__ == '__main__':
    unittest.main()
