"""Short real FFmpeg measurement and fail-closed qualification fixtures; no weights."""
import importlib.util
import math
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

from carr_library.audio import ffmpeg as dsp

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "musicgen_qualification.py"
SPEC = importlib.util.spec_from_file_location("musicgen_qualification", SCRIPT)
qualification = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qualification)


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "sample.wav"
        executable = shutil.which("ffmpeg")
        if not executable:
            self.fail("FFmpeg is required for the qualification measurement fixtures.")
        self.binary = Path(executable).resolve()

    def fixture(self, amplitude, frames=96000):
        with wave.open(str(self.path), "wb") as stream:
            stream.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            stream.writeframes(b"".join(struct.pack("<h", round(amplitude *
                math.sin(2 * math.pi * 1000 * index / 48000))) for index in range(frames)))
        return qualification.digest(self.path)

    def test_real_sine_measurement(self):
        expected = self.fixture(3277)
        result = qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha=expected)
        self.assertEqual(result["peak_pcm16"], 3277)
        self.assertAlmostEqual(result["true_peak_dbfs"], -20, delta=0.3)
        self.assertTrue(-25 < result["integrated_lufs"] < -20)
        self.assertEqual(qualification.digest(self.path), expected)

    def test_provenance_mismatch(self):
        self.fixture(3277)
        with self.assertRaisesRegex(ValueError, "published provenance"):
            qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha="0" * 64)

    def test_wrong_geometry(self):
        expected = self.fixture(3277, 95999)
        with self.assertRaisesRegex(ValueError, "geometry"):
            qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha=expected)

    def test_silence_rejected(self):
        expected = self.fixture(0)
        with self.assertRaisesRegex(ValueError, "silent"):
            qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha=expected)

    def test_clipped_rejected(self):
        expected = self.fixture(32767)
        with self.assertRaisesRegex(ValueError, "sample-clipped"):
            qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha=expected)

    def test_changed_pcm_rejected(self):
        expected = self.fixture(3277)
        def changed(*args, **kwargs):
            self.fixture(4096)
            return {"integrated_lufs": -20, "true_peak_dbfs": -17, "loudness_range_lu": 0}
        with patch.object(dsp, "measure_loudness", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "changed during"):
                qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha=expected)

    def test_nonfinite_and_overrange_measurements_rejected(self):
        expected = self.fixture(3277)
        for value in (None, float("nan"), float("inf")):
            with self.subTest(value=value), patch.object(dsp, "measure_loudness",
                    return_value={"integrated_lufs": value, "true_peak_dbfs": -20, "loudness_range_lu": 0}):
                with self.assertRaisesRegex(ValueError, "not finite"):
                    qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha=expected)
        with patch.object(dsp, "measure_loudness",
                return_value={"integrated_lufs": -20, "true_peak_dbfs": 0, "loudness_range_lu": 0}):
            with self.assertRaisesRegex(ValueError, "true-peak ceiling"):
                qualification.measure_generated_pcm(self.path, ffmpeg=self.binary, expected_sha=expected)


if __name__ == "__main__":
    unittest.main()
