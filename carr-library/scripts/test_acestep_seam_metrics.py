"""Synthetic PCM fixtures for final-wave join diagnostics."""
import math
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from acestep_seam_metrics import measure_joins


class SeamMetricsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "test.wav"

    def write(self, samples, rate=48000, channels=1):
        with wave.open(str(self.path), "wb") as stream:
            stream.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
            stream.writeframes(struct.pack(f"<{len(samples)}h", *samples))

    def measure(self, count=2, chunk=1920, rate=48000):
        return measure_joins(self.path, rate=rate, chunk_frames=chunk, count=count)

    def test_constant_no_jump(self):
        self.write([1000] * 3840)
        result = self.measure()
        self.assertEqual(result["window_frames_per_side"], 960)
        self.assertEqual(result["joins"], [dict(frame=1920, jump_pcm16=0,
            adjacent_max_step_pcm16=0, left_rms_pcm16=1000, right_rms_pcm16=1000,
            full_scale_samples=0)])

    def test_discontinuity_and_final_attenuation(self):
        for factor in (1, 2, 4):
            with self.subTest(factor=factor):
                self.write([12000 // factor] * 1920 + [-12000 // factor] * 1920)
                j = self.measure()["joins"][0]
                self.assertEqual(j["jump_pcm16"], 24000 // factor)
                self.assertEqual(j["adjacent_max_step_pcm16"], 0)
                self.assertEqual(j["left_rms_pcm16"], 12000 // factor)

    def test_continuous_ramp(self):
        self.write(list(range(-1920, 1920)))
        j = self.measure()["joins"][0]
        self.assertEqual(j["jump_pcm16"], 1)
        self.assertEqual(j["adjacent_max_step_pcm16"], 1)
        self.assertAlmostEqual(j["left_rms_pcm16"], math.sqrt(sum(x*x for x in range(-960, 0))/960))

    def test_multiple_joins_and_extreme_pcm(self):
        self.write([-32768] * 1920 + [32767] * 1920 + [0] * 1920)
        j = self.measure(count=3)["joins"]
        self.assertEqual([x["frame"] for x in j], [1920, 3840])
        self.assertEqual([x["jump_pcm16"] for x in j], [65535, 32767])
        self.assertEqual([x["full_scale_samples"] for x in j], [1920, 960])

    def test_short_windows_do_not_cross_other_joins(self):
        self.write([1, 2, 3, 4, 5, 6], rate=100)
        result = self.measure(count=3, chunk=2, rate=100)
        self.assertEqual(result["window_frames_per_side"], 2)
        self.assertEqual([x["jump_pcm16"] for x in result["joins"]], [1, 1])

    def test_reject_bad_geometry(self):
        self.write([0] * 3840)
        for kwargs in (dict(rate=44100), dict(chunk=1921), dict(count=3),
                       dict(chunk=True), dict(count=1), dict(rate=0)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.measure(**kwargs)
        self.write([0] * 7680, channels=2)
        with self.assertRaises(ValueError):
            self.measure()

    def test_truncated_data_rejected(self):
        self.write([0] * 3840)
        data = self.path.read_bytes()
        self.path.write_bytes(data[:44 + 2200 * 2])
        with self.assertRaisesRegex(ValueError, "Truncated"):
            self.measure()


if __name__ == "__main__":
    unittest.main()
