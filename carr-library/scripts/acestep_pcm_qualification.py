"""Real WAV compatibility qualification; no model, synthesis or listening claim.

Runs the production ACE worker's exact output function against actual RIFF
files and the selected SoundFile/libsndfile runtime. Missing dependencies fail.
"""
from __future__ import annotations

import argparse
import array
import ast
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave


def converter_from_source(path: Path):
    module = ast.parse(path.read_text(encoding="utf-8"))
    workers = [
        node.value.value for node in module.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_ACESTEP_WORKER" for target in node.targets)
        and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    ]
    if len(workers) != 1:
        raise AssertionError("Expected one actual production ACE worker")
    worker = ast.parse(workers[0])
    definitions = [node for node in worker.body if isinstance(node, ast.FunctionDef) and node.name == "export_pcm16"]
    calls = [node for node in ast.walk(worker) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == "export_pcm16"]
    if len(definitions) != 1 or len(calls) != 1:
        raise AssertionError("Production worker must invoke its one PCM conversion function")
    code = compile(ast.Module(body=definitions, type_ignores=[]), str(path) + ":ACE-output", "exec")
    return code, hashlib.sha256(path.read_bytes()).hexdigest()


def float_wav(path: Path, samples, channels=1, rate=48000):
    """Write IEEE float32 directly, without using the conversion library."""
    data = array.array("f", samples)
    if sys.byteorder != "little":
        data.byteswap()
    payload = data.tobytes()
    fmt = struct.pack("<HHIIHH", 3, channels, rate, rate * channels * 4, channels * 4, 32)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"fact" + struct.pack("<II", 4, len(data) // channels)
    body += b"data" + struct.pack("<I", len(payload)) + payload
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


class ActualFileCases(unittest.TestCase):
    production_code = None

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="resonance-ace-pcm-")
        self.stage = Path(self.temporary.name).resolve()
        self.source = self.stage / "upstream-музика-🎵.wav"
        self.output = self.stage / "selected.wav"
        namespace = {"os": os, "pathlib": __import__("pathlib"), "wave": wave, "stage": self.stage}
        exec(self.production_code, namespace)
        self.convert = namespace["export_pcm16"]

    def tearDown(self):
        self.temporary.cleanup()

    def check_source(self, operation):
        before = hashlib.sha256(self.source.read_bytes()).hexdigest()
        result = operation()
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), before)
        return result

    def assert_rejected(self):
        before = self.source.read_bytes()
        with self.assertRaises((RuntimeError, ValueError)):
            self.convert(self.source, self.output)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse(self.output.exists())

    def test_actual_float_amplitude_and_block_boundaries(self):
        pattern = [-1.0, -0.5, -0.25, 0.0, 0.25, 0.5, 1.0]
        expected = [-32768, -16384, -8192, 0, 8192, 16384, 32767]
        for channels, rate in ((1, 8000), (2, 48000), (2, 192000)):
            with self.subTest(channels=channels, rate=rate):
                frames = 65541
                values = [pattern[n % len(pattern)] for n in range(frames * channels)]
                float_wav(self.source, values, channels, rate)
                # This is the exact stdlib boundary that the former worker used.
                with self.assertRaises(wave.Error):
                    with wave.open(str(self.source), "rb"):
                        pass
                receipt = self.check_source(lambda: self.convert(self.source, self.output))
                self.assertEqual(receipt, {"engine": "ace-step", "frames": frames,
                                           "sample_rate": rate, "channels": channels})
                with wave.open(str(self.output), "rb") as converted:
                    self.assertEqual(converted.getparams()[:4], (channels, 2, rate, frames))
                    actual = array.array("h", converted.readframes(frames))
                    if sys.byteorder != "little":
                        actual.byteswap()
                self.assertEqual(actual.tolist(), [expected[n % len(expected)] for n in range(frames * channels)])
                self.output.unlink()

    def test_existing_pcm16_samples_are_unchanged(self):
        samples = array.array("h", [-32768, -16384, -1, 0, 1, 16384, 32767] * 23)
        if sys.byteorder != "little":
            samples.byteswap()
        with wave.open(str(self.source), "wb") as original:
            original.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            original.writeframes(samples.tobytes())
        receipt = self.check_source(lambda: self.convert(self.source, self.output))
        with wave.open(str(self.output), "rb") as converted:
            self.assertEqual(converted.readframes(receipt["frames"]), samples.tobytes())

    def test_pcm16_does_not_require_optional_codecs(self):
        import builtins
        from unittest.mock import patch

        with wave.open(str(self.source), "wb") as original:
            original.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
            original.writeframes(b"\x00\x10\x00\xe0" * 31)
        source_bytes = self.source.read_bytes()
        original_import = builtins.__import__

        def without_optional_codec(name, *args, **kwargs):
            if name.split(".")[0] in {"numpy", "soundfile"}:
                raise AssertionError("The existing PCM16 path must not import an optional codec")
            return original_import(name, *args, **kwargs)

        with patch("builtins.__import__", without_optional_codec):
            receipt = self.convert(self.source, self.output)
        self.assertEqual(receipt, {"engine": "ace-step", "frames": 31,
                                   "sample_rate": 48000, "channels": 2})
        self.assertEqual(self.source.read_bytes(), source_bytes)
        self.assertEqual(self.output.read_bytes(), source_bytes)

    def test_nonfinite_and_out_of_range_audio_is_not_clipped(self):
        for value in (math.nan, math.inf, -math.inf, 1.0001, -1.0001):
            with self.subTest(value=value):
                # Invalid value in a later block exercises partial-output cleanup.
                float_wav(self.source, [0.25] * 65536 + [value])
                self.assert_rejected()

    def test_truncated_source_is_not_repaired(self):
        float_wav(self.source, [0.25] * 40)
        self.source.write_bytes(self.source.read_bytes()[:-4])
        self.assert_rejected()

    def test_empty_audio_is_not_accepted(self):
        float_wav(self.source, [])
        self.assert_rejected()

    def test_unsupported_channel_count_is_not_reduced(self):
        float_wav(self.source, [0.25] * 12, channels=3)
        self.assert_rejected()

    def test_existing_destination_is_preserved(self):
        float_wav(self.source, [0.25] * 8)
        self.output.write_bytes(b"existing owner file")
        original = self.source.read_bytes()
        with self.assertRaises(FileExistsError):
            self.convert(self.source, self.output)
        self.assertEqual(self.output.read_bytes(), b"existing owner file")
        self.assertEqual(self.source.read_bytes(), original)

    def test_source_cannot_be_used_as_destination(self):
        float_wav(self.source, [0.25] * 8)
        original = self.source.read_bytes()
        with self.assertRaises(RuntimeError):
            self.convert(self.source, self.source)
        self.assertEqual(self.source.read_bytes(), original)

    def test_output_outside_owned_stage_is_refused(self):
        float_wav(self.source, [0.25] * 8)
        with tempfile.TemporaryDirectory(prefix="resonance-ace-other-") as other:
            destination = Path(other) / "selected.wav"
            with self.assertRaises(RuntimeError):
                self.convert(self.source, destination)
            self.assertFalse(destination.exists())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1] / "src/carr_library/audio/music.py")
    parser.add_argument("--result", type=Path)
    args = parser.parse_args(argv)
    import numpy
    import soundfile

    ActualFileCases.production_code, source_hash = converter_from_source(args.source)
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ActualFileCases))
    summary = {
        "schema": "resonance-ace-pcm-file-qualification/1",
        "scope": "Actual RIFF files and exact production conversion function only",
        "source_sha256": source_hash,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "soundfile": soundfile.__version__,
        "libsndfile": soundfile.__libsndfile_version__,
        "numpy": numpy.__version__,
        "tests": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "status": "PASS" if result.wasSuccessful() and not result.skipped else "FAIL",
        "model_inference": "NOT_RUN",
        "model_output_peak": "NOT_RUN",
        "listening": "NOT_RUN",
    }
    rendered = json.dumps(summary, ensure_ascii=True, indent=2) + "\n"
    print(rendered, flush=True)
    if args.result:
        with args.result.open("x", encoding="utf-8") as stream:
            stream.write(rendered)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
