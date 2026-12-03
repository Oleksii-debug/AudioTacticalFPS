"""Read-only ACE signal observations around the unchanged product conversion.

The model, worker string, native process owner, FFmpeg command and qualification
oracle remain unchanged. Only statistics and original file hashes are retained;
no generated audio, model file or new inference authority is published.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha1, sha256
import json
import math
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
import wave

QUALIFIER_BLOB = "003752b33de575d855e14c5f7cf5626338a5f418"
MUSIC_BLOB = "496b1c9e248684cccdb6005349bb46be7578bdb7"
WORKER_SHA256 = "5864d427eb048914ef46386c2e5b9ce6214326d566c2f56a394f0b2be1fd5d75"
MAX_WAV = 128 * 1024**2


def require_source(path, expected):
    with Path(path).open("rb") as stream:
        raw = stream.read(262145)
    if len(raw) > 262144:
        raise ValueError("Diagnostic source exceeds its bound.")
    source = raw.replace(b"\r\n", b"\n")
    if sha1(b"blob " + str(len(source)).encode("ascii") + b"\0" + source).hexdigest() != expected:
        raise ValueError("The fixed original source changed.")
    return source


def _identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def _plain(path):
    value = path.lstat()
    if (not stat.S_ISREG(value.st_mode) or value.st_nlink != 1
            or getattr(value, "st_file_attributes", 0) & 0x400 or value.st_size > MAX_WAV):
        raise ValueError("Observe only one bounded ordinary unlinked WAV.")
    return value


def _summary(count, total, square, peak, nonzero):
    rms = math.sqrt(max(0.0, square / count))
    return {"mean": total / count, "rms": rms, "peak": peak, "nonzero_samples": nonzero,
            "rms_dbfs": None if rms == 0 else 20 * math.log10(rms),
            "peak_dbfs": None if peak == 0 else 20 * math.log10(peak),
            "peak_pcm16_equivalent": peak * 32768.0}


def signal_statistics(path):
    """Stream held PCM16/FLOAT WAV samples without codecs or waveform rewriting."""
    path = Path(path)
    before = _plain(path)
    with path.open("rb") as stream:
        held = os.fstat(stream.fileno())
        if _identity(held) != _identity(before):
            raise ValueError("The observed WAV changed before its held read.")
        digest = sha256()
        while block := stream.read(1024 * 1024):
            digest.update(block)
        stream.seek(0)
        header = stream.read(12)
        if (len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WAVE"
                or int.from_bytes(header[4:8], "little") + 8 != held.st_size):
            raise ValueError("Observe only a complete bounded RIFF/WAVE.")
        fmt, data, position, chunks = None, None, 12, 0
        while position < held.st_size:
            if position + 8 > held.st_size or chunks >= 1024:
                raise ValueError("Incomplete or excessive WAV chunk inventory.")
            stream.seek(position)
            name, size = struct.unpack("<4sI", stream.read(8))
            start, end = position + 8, position + 8 + size
            if end + (size & 1) > held.st_size:
                raise ValueError("WAV chunk exceeds the held file.")
            if name == b"fmt ":
                if fmt is not None or not 16 <= size <= 65536:
                    raise ValueError("Ambiguous or oversized WAV format.")
                fmt = stream.read(size)
            elif name == b"data":
                if data is not None:
                    raise ValueError("Ambiguous WAV data.")
                data = (start, size)
            position, chunks = end + (size & 1), chunks + 1
        if fmt is None or data is None:
            raise ValueError("WAV lacks an exact format/data pair.")
        code, channels, rate, byte_rate, alignment, bits = struct.unpack("<HHIIHH", fmt[:16])
        if code == 0xFFFE:
            if len(fmt) < 40 or int.from_bytes(fmt[16:18], "little") < 22:
                raise ValueError("Incomplete extensible WAV format.")
            valid_bits = int.from_bytes(fmt[18:20], "little")
            subtype = fmt[24:40]
            if (subtype[4:] != bytes.fromhex("00001000800000aa00389b71")
                    or valid_bits != bits):
                raise ValueError("Unsupported extensible WAV subtype.")
            code = int.from_bytes(subtype[:4], "little")
        if ((code, bits) not in ((1, 16), (3, 32)) or channels not in (1, 2)
                or not 8000 <= rate <= 192000 or alignment != channels * (bits // 8)
                or byte_rate != rate * alignment or not data[1] or data[1] % alignment):
            raise ValueError("Unsupported or inconsistent bounded PCM16/FLOAT geometry.")
        frames = data[1] // alignment
        sums, squares, peaks, nonzero = [0.0] * channels, [0.0] * channels, [0.0] * channels, [0] * channels
        mix_sum = mix_square = mix_peak = cross = 0.0
        mix_nonzero, observed = 0, 0
        stream.seek(data[0])
        remaining = data[1]
        format_string = "<" + ("h" if code == 1 else "f") * channels
        while remaining:
            requested = min(65536 * alignment, remaining)
            block = stream.read(requested)
            if len(block) != requested:
                raise ValueError("The held WAV ended during sample observation.")
            for packed in struct.iter_unpack(format_string, block):
                values = tuple(value / 32768.0 for value in packed) if code == 1 else packed
                if not all(math.isfinite(value) for value in values):
                    raise ValueError("The original WAV contains a nonfinite sample.")
                for channel, value in enumerate(values):
                    sums[channel] += value
                    squares[channel] += value * value
                    peaks[channel] = max(peaks[channel], abs(value))
                    nonzero[channel] += value != 0
                mixed = sum(values) / channels
                mix_sum += mixed
                mix_square += mixed * mixed
                mix_peak = max(mix_peak, abs(mixed))
                mix_nonzero += mixed != 0
                if channels == 2:
                    cross += values[0] * values[1]
                observed += 1
            remaining -= len(block)
        if observed != frames:
            raise ValueError("The actual observed sample count differs.")
        if (_identity(os.fstat(stream.fileno())) != _identity(held)
                or _identity(_plain(path)) != _identity(held)):
            raise ValueError("The observed WAV changed during its held read.")
    correlation = None
    if channels == 2:
        variance = [max(0.0, squares[i] / frames - (sums[i] / frames)**2) for i in range(2)]
        if variance[0] and variance[1]:
            covariance = cross / frames - (sums[0] / frames) * (sums[1] / frames)
            correlation = max(-1.0, min(1.0, covariance / math.sqrt(variance[0] * variance[1])))
    return {"bytes": held.st_size, "sha256": digest.hexdigest(), "format": "PCM_16" if code == 1 else "FLOAT",
            "frames": frames, "sample_rate": rate, "channels": channels,
            "per_channel": [_summary(frames, sums[i], squares[i], peaks[i], nonzero[i])
                            for i in range(channels)],
            "channel_correlation": correlation,
            "arithmetic_channel_mean": _summary(frames, mix_sum, mix_square, mix_peak, mix_nonzero),
            "arithmetic_channel_mean_scope": "diagnostic (L+R)/2, not an asserted FFmpeg mixing coefficient"}


def stage_waves(stage):
    """Bound the actual worker-owned stage; never follow links or scan models."""
    stage = Path(stage)
    pending, result, count, total = [stage], [], 0, 0
    while pending:
        directory = pending.pop()
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400):
            raise ValueError("The actual worker stage is redirected.")
        for entry in directory.iterdir():
            count += 1
            if count > 4096:
                raise ValueError("The actual worker stage exceeds its original file bound.")
            value = entry.lstat()
            if stat.S_ISLNK(value.st_mode) or getattr(value, "st_file_attributes", 0) & 0x400:
                raise ValueError("The actual worker stage contains a redirected path.")
            if stat.S_ISDIR(value.st_mode):
                pending.append(entry)
            elif stat.S_ISREG(value.st_mode):
                if value.st_nlink != 1:
                    raise ValueError("The actual worker stage contains a linked file.")
                total += value.st_size
                if total > 256 * 1024**2:
                    raise ValueError("The actual worker stage exceeds its original byte bound.")
                if entry.suffix.casefold() == ".wav":
                    result.append(entry)
            else:
                raise ValueError("The actual worker stage contains a special file.")
    return sorted(result)


@contextmanager
def observe_conversion(music, observations):
    original = music._convert_music_chunk

    def convert(raw, output, **options):
        row = {"errors": [], "original_conversion_options": {
            key: options.get(key, 0 if key == "skip_frames" else None)
            for key in ("frame_count", "sample_rate", "gain", "skip_frames")}}
        observations.append(row)
        try:
            selected = Path(raw)
            if selected.name != "selected.wav" or not selected.parent.name.startswith(".ace-step-"):
                raise ValueError("This is not the original ACE worker-owned selection boundary.")
            waves = stage_waves(selected.parent)
            originals = [path for path in waves if path != selected]
            row["stage_wav_names"] = [str(path.relative_to(selected.parent)) for path in waves]
            if waves.count(selected) != 1 or len(originals) != 1:
                raise ValueError("The actual upstream raw WAV cannot be distinguished unambiguously.")
            row["original_upstream_wav"] = signal_statistics(originals[0])
            row["selected_pcm16_before_ffmpeg"] = signal_statistics(selected)
        except Exception as error:
            row["errors"].append({"phase": "before_conversion", "type": type(error).__name__, "error": str(error)[:2048]})
        try:
            return original(raw, output, **options)
        finally:
            try:
                row["actual_ffmpeg_output"] = signal_statistics(output)
            except Exception as error:
                row["errors"].append({"phase": "after_conversion", "type": type(error).__name__, "error": str(error)[:2048]})
    music._convert_music_chunk = convert
    try:
        yield
    finally:
        music._convert_music_chunk = original


def required_option(arguments, name):
    if arguments.count(name) != 1:
        raise ValueError("Use the original explicit render arguments exactly once.")
    index = arguments.index(name)
    if index + 1 >= len(arguments):
        raise ValueError("The original render argument has no value.")
    return arguments[index + 1]


def observe(arguments):
    from carr_library.audio import music
    require_source(Path(music.__file__), MUSIC_BLOB)
    source = require_source(arguments.qualifier, QUALIFIER_BLOB)
    if sha256(music._ACESTEP_WORKER.encode("utf-8")).hexdigest() != WORKER_SHA256:
        raise ValueError("The original ACE worker changed.")
    forwarded = arguments.original
    if forwarded and forwarded[0] == "--":
        forwarded = forwarded[1:]
    if not forwarded or forwarded[0] != "render":
        raise ValueError("Observe only the original render phase.")
    final_output = Path(required_option(forwarded, "--output"))
    namespace = {"__name__": "resonance_original_ace_qualification", "__file__": str(arguments.qualifier)}
    exec(compile(source, str(arguments.qualifier), "exec"), namespace)
    report = {"schema": "resonance-acestep-signal-observation/1", "status": "FAIL",
              "scope": "READ_ONLY_ORIGINAL_CONVERSION_BOUNDARIES", "worker_sha256": WORKER_SHA256,
              "qualifier_git_blob": QUALIFIER_BLOB, "music_git_blob": MUSIC_BLOB,
              "listening": "NOT_RUN", "gain_or_normalization_modified": False, "conversions": []}
    primary = None
    try:
        with observe_conversion(music, report["conversions"]):
            exit_code = namespace["main"](forwarded)
        report["original_qualification_exit"] = exit_code
        report["final_published_wav"] = signal_statistics(final_output)
        if (exit_code != 0 or len(report["conversions"]) != 1
                or report["conversions"][0]["errors"]
                or sha256(music._ACESTEP_WORKER.encode("utf-8")).hexdigest() != WORKER_SHA256):
            raise ValueError("The original native qualification or complete signal observation did not pass.")
        report["status"] = "PASS"
        return 0
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
        raise
    finally:
        try:
            raw = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
            if len(raw) > 128 * 1024:
                raise ValueError("Signal statistics exceed their text-only bound.")
            with arguments.signals.open("xb") as stream:
                stream.write(raw)
            print(raw.decode("ascii"), end="", flush=True)
        except BaseException as observation_error:
            if primary is None:
                raise
            primary.add_note("Signal report retention failed: " + type(observation_error).__name__)


class SignalObservationContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def wav(self, name, rows, *, floating=False, extensible=False):
        channels = len(rows[0])
        bits, code = (32, 3) if floating else (16, 1)
        align = channels * (bits // 8)
        fmt = struct.pack("<HHIIHH", 0xFFFE if extensible else code, channels, 48000, 48000 * align, align, bits)
        if extensible:
            fmt += struct.pack("<HHI", 22, bits, 0) + struct.pack("<I", code) + bytes.fromhex("00001000800000aa00389b71")
        data = b"".join(struct.pack("<" + ("f" if floating else "h") * channels, *row) for row in rows)
        body = b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"RIFF" + struct.pack("<I", len(body) + 4) + b"WAVE" + body)
        return path

    def test_actual_inphase_float_channels_preserve_correlation_and_level(self):
        row = signal_statistics(self.wav("input.wav", [(0.5, 0.5), (-0.5, -0.5)], floating=True))
        self.assertEqual(row["channel_correlation"], 1)
        self.assertEqual(row["arithmetic_channel_mean"]["rms"], 0.5)

    def test_actual_antiphase_float_identifies_cancellation_without_gain(self):
        row = signal_statistics(self.wav("input.wav", [(0.5, -0.5), (-0.5, 0.5)], floating=True))
        self.assertEqual(row["channel_correlation"], -1)
        self.assertEqual(row["arithmetic_channel_mean"]["peak"], 0)
        self.assertEqual(row["per_channel"][0]["peak"], 0.5)

    def test_actual_quiet_source_is_distinguished_from_stereo_cancellation(self):
        row = signal_statistics(self.wav("input.wav", [(0.0002, 0.0002), (-0.0002, -0.0002)], floating=True))
        self.assertAlmostEqual(row["per_channel"][0]["peak"], 0.0002, places=9)
        self.assertEqual(row["arithmetic_channel_mean"]["peak"], row["per_channel"][0]["peak"])
        self.assertEqual(row["channel_correlation"], 1)

    def test_actual_pcm16_uses_original_signed_full_scale(self):
        row = signal_statistics(self.wav("input.wav", [(-32768,), (32767,), (0,)]))
        self.assertEqual(row["per_channel"][0]["peak_pcm16_equivalent"], 32768)
        self.assertEqual(row["per_channel"][0]["nonzero_samples"], 2)

    def test_actual_extensible_pcm16_preserves_geometry(self):
        row = signal_statistics(self.wav("input.wav", [(100, -100)], extensible=True))
        self.assertEqual((row["format"], row["channels"], row["frames"]), ("PCM_16", 2, 1))

    def test_zero_signal_has_no_fabricated_db_or_correlation(self):
        row = signal_statistics(self.wav("input.wav", [(0, 0), (0, 0)]))
        self.assertIsNone(row["per_channel"][0]["peak_dbfs"])
        self.assertIsNone(row["channel_correlation"])

    def test_nonfinite_original_float_is_refused(self):
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            signal_statistics(self.wav("input.wav", [(math.nan,)], floating=True))

    def test_truncated_original_riff_is_refused(self):
        path = self.wav("input.wav", [(100,)])
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "complete"):
            signal_statistics(path)

    def test_duplicate_data_chunk_is_refused(self):
        path = self.wav("input.wav", [(100,)])
        raw = path.read_bytes() + b"data" + struct.pack("<I", 2) + b"\0\0"
        path.write_bytes(raw[:4] + struct.pack("<I", len(raw) - 8) + raw[8:])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            signal_statistics(path)

    def test_actual_source_hash_is_required_before_execution(self):
        path = self.root / "source.py"
        path.write_bytes(b"raise AssertionError('must not execute')\n")
        with self.assertRaisesRegex(ValueError, "source changed"):
            require_source(path, "0" * 40)

    def test_observer_preserves_exact_conversion_arguments_result_and_original_files(self):
        raw = self.wav(".ace-step-real/selected.wav", [(100,), (-100,)])
        source = self.wav(".ace-step-real/original.wav", [(0.01,), (-0.01,)], floating=True)
        before = (raw.read_bytes(), source.read_bytes())
        target = self.root / "final.wav"
        sentinel, calls, rows = object(), [], []
        def original(actual_raw, actual_output, **options):
            calls.append((actual_raw, actual_output, options))
            actual_output.write_bytes(actual_raw.read_bytes())
            return sentinel
        music = SimpleNamespace(_convert_music_chunk=original)
        options = {"gain": 0.18, "sample_rate": 48000, "frame_count": 2, "cancelled": lambda: False}
        with observe_conversion(music, rows):
            self.assertIs(music._convert_music_chunk(raw, target, **options), sentinel)
        self.assertIs(music._convert_music_chunk, original)
        self.assertEqual(calls, [(raw, target, options)])
        self.assertEqual((raw.read_bytes(), source.read_bytes()), before)
        self.assertEqual(rows[0]["errors"], [])
        self.assertEqual(rows[0]["actual_ffmpeg_output"]["sha256"], sha256(target.read_bytes()).hexdigest())

    def test_observation_failure_preserves_original_exception_and_restores_function(self):
        failure = RuntimeError("original conversion failure")
        def original(*args, **kwargs):
            raise failure
        music, rows = SimpleNamespace(_convert_music_chunk=original), []
        with self.assertRaises(RuntimeError) as caught:
            with observe_conversion(music, rows):
                music._convert_music_chunk(self.root / "missing.wav", self.root / "output.wav")
        self.assertIs(caught.exception, failure)
        self.assertIs(music._convert_music_chunk, original)
        self.assertEqual([row["phase"] for row in rows[0]["errors"]], ["before_conversion", "after_conversion"])

    def test_ambiguous_upstream_files_cannot_be_reported_as_a_single_raw_source(self):
        raw = self.wav(".ace-step-real/selected.wav", [(1,)])
        self.wav(".ace-step-real/one.wav", [(1,)])
        self.wav(".ace-step-real/two.wav", [(1,)])
        target, rows = self.root / "output.wav", []
        def original(actual_raw, actual_output, **options):
            actual_output.write_bytes(actual_raw.read_bytes())
        music = SimpleNamespace(_convert_music_chunk=original)
        with observe_conversion(music, rows):
            music._convert_music_chunk(raw, target)
        self.assertIn("unambiguously", rows[0]["errors"][0]["error"])
        self.assertTrue(target.exists())

    def test_original_output_option_is_never_inferred_from_another_path(self):
        for args in ([], ["--output"], ["--output", "a", "--output", "b"]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                required_option(args, "--output")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--qualifier", type=Path)
    parser.add_argument("--signals", type=Path)
    parser.add_argument("original", nargs=argparse.REMAINDER)
    arguments = parser.parse_args()
    if arguments.selftest:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(SignalObservationContracts)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not result.wasSuccessful() or result.testsRun != 14 or result.skipped:
            raise SystemExit(1)
        return 0
    if arguments.qualifier is None or arguments.signals is None:
        parser.error("Supply the unchanged qualifier and a new bounded signal report.")
    return observe(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
