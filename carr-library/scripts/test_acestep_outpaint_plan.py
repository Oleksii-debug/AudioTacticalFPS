#!/usr/bin/env python3
"""Synthetic qualification-plan and multi-window checkpoint chain tests."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import acestep_turbo_outpaint_qualification as q


class OutpaintPlanTests(unittest.TestCase):
    def test_all_bounded_plans(self):
        for windows in range(2, 13):
            for stop in range(1, windows):
                with self.subTest(windows=windows, stop=stop):
                    self.assertEqual(q.window_plan(windows, stop),
                                     (10 * windows, windows, stop))

    def test_reject_invalid_plans(self):
        for windows, stop in ((1, 1), (13, 1), (6, 0), (6, 6), (6, 7),
                              (True, 1), (6, False), (6.0, 3), (6, 3.0)):
            with self.subTest(windows=windows, stop=stop), self.assertRaises(ValueError):
                q.window_plan(windows, stop)

    def test_all_ordered_second_stops(self):
        for windows in range(3, 13):
            for first in range(1, windows - 1):
                for second in range(first + 1, windows):
                    with self.subTest(windows=windows, first=first, second=second):
                        self.assertEqual(q.window_plan(windows, first, second),
                                         (10 * windows, windows, first))

    def test_reject_invalid_second_stops(self):
        for second in (0, 1, 3, 6, 7, True, False, 4.0, "4"):
            with self.subTest(second=second), self.assertRaises(ValueError):
                q.window_plan(6, 3, second)
        self.assertEqual(q.window_plan(6, 3, None), (60, 6, 3))
        self.assertEqual(q.window_plan(12, 4, 8), (120, 12, 4))

    def test_output_budget_covers_container_overhead(self):
        for windows in range(2, 13):
            seconds = windows * q.CHUNK
            frames = seconds * q.RATE
            with self.subTest(windows=windows):
                self.assertEqual(q.qualification_output_budget(seconds),
                                 max(8 * 1024**2, frames * 2 + 4096))
                self.assertGreaterEqual(q.qualification_output_budget(seconds),
                                        frames * 2 + 114)
        self.assertEqual(q.qualification_output_budget(120), 11524096)

    def test_three_window_parent_chain_and_reject_wrong_parent(self):
        with tempfile.TemporaryDirectory() as root, patch.object(q, "RATE", 8):
            work = Path(root)
            state = {"settings": {"acestep_outpaint_revision": 1}, "chunks": {}}
            parent = None
            for i in range(3):
                path = work / f"part-{i:08d}.wav"
                with wave.open(str(path), "wb") as stream:
                    stream.setnchannels(1)
                    stream.setsampwidth(2)
                    stream.setframerate(8)
                    stream.writeframes((i + 1).to_bytes(2, "little") * 80)
                digest = q.sha(path)
                state["chunks"][str(i)] = dict(sha256=digest, frames=80, parent_sha256=parent)
                parent = digest
            q.dump(work / "state.json", state)
            verified = q.verify_prefix(work, 3, 60)
            self.assertEqual(len(verified), 3)
            self.assertEqual(verified[2]["parent_sha256"], verified[1]["sha256"])
            self.assertEqual(sum(row["frames"] for row in verified), 240)
            state["chunks"]["2"]["parent_sha256"] = verified[0]["sha256"]
            q.dump(work / "state.json", state)
            with self.assertRaisesRegex(ValueError, "identity or parent"):
                q.verify_prefix(work, 3, 60)


if __name__ == "__main__":
    unittest.main()
