#!/usr/bin/env python3
"""Prepare/replay a bounded posterior trace; never starts a native/model process.

An existing supervised native runner must retain its observed execution receipt.
Only matching same-context output can expose segmentation-stage diagnostics.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import struct
import tempfile
import wave

import native_diarization_probe as probe

UPSTREAM = "abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8"
MAX_TRACE = 327680
MAX_REPORT = 524288
MAX_FRAMES = 4096
MAX_CHANNELS = 8
MAX_EVENTS = 8192
PATCH = Path(__file__).with_name("posterior_trace.patch")
PROFILES = {"default", "lower-short-turns"}


def _sha(value):
    if type(value) is not str or re.fullmatch("[0-9a-f]{64}", value) is None:
        raise ValueError("Expected lowercase SHA256.")
    return value


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def _read(path, limit, expected=None):
    probe._ordinary(path)
    digest, data = probe.read_bound(path, limit, lambda: False, retain=True)
    if expected is not None and digest != _sha(expected):
        raise ValueError("Retained bytes differ from their independently held digest.")
    return digest, bytes(data)


def _object(raw):
    value = json.loads(raw, object_pairs_hook=probe._unique)
    if type(value) is not dict:
        raise ValueError("Expected a JSON object.")
    return value


def _bits(value, width):
    return struct.pack(">f" if width == 4 else ">d", value).hex()


def _float(word, width):
    if type(word) is not str or re.fullmatch("[0-9a-f]{" + str(2 * width) + "}", word) is None:
        raise ValueError("Expected exact IEEE754 hexadecimal bits.")
    value = struct.unpack(">f" if width == 4 else ">d", bytes.fromhex(word))[0]
    if not math.isfinite(value):
        raise ValueError("Nonfinite trace value.")
    return value


def segmentation_bits(profile):
    if profile not in PROFILES:
        raise ValueError("Unsupported predeclared streaming profile.")
    values = dict(probe.SEGMENTATION_DEFAULTS)
    if profile == "lower-short-turns":
        values.update(onset=0.5, offset=0.5, min_duration_on=0.1)
    return {name + ("_f32" if name in ("onset", "offset") else "_f64"):
            _bits(value, 4 if name in ("onset", "offset") else 8)
            for name, value in values.items()}


def prepare(executable, model, pcm, parent, *, expected_executable_sha256,
            expected_pcm_sha256, recording_id, profile="default"):
    """Seal inputs/argv before a future supervised invocation, without executing it."""
    if type(recording_id) is not str or re.fullmatch("[A-Za-z0-9_.-]{1,128}", recording_id) is None:
        raise ValueError("Invalid RTTM recording identifier.")
    parameters = segmentation_bits(profile)
    parent = Path(parent).absolute()
    probe._ordinary(parent, directory=True)
    paths = dict(executable=Path(executable).absolute(), model=Path(model).absolute(),
                 pcm=Path(pcm).absolute())
    assets = {}
    expected = dict(executable=_sha(expected_executable_sha256),
                    model=probe.MODEL["sha256"], pcm=_sha(expected_pcm_sha256))
    for name, path in paths.items():
        probe._ordinary(path)
        digest = probe._digest(path, 256 * 1024**2)
        if digest != expected[name]:
            raise ValueError("Predeclared " + name + " identity differs.")
        assets[name] = dict(path=str(path), sha256=digest, bytes=path.stat().st_size)
    with wave.open(str(paths["pcm"]), "rb") as incoming:
        if (incoming.getnchannels(), incoming.getsampwidth(), incoming.getframerate(),
                incoming.getnframes(), incoming.getcomptype()) != (1, 2, 16000, 480000, "NONE"):
            raise ValueError("Require the fixed 30-second mono PCM16/16kHz crop.")
    root = Path(tempfile.mkdtemp(prefix="res07-trace-", dir=parent))
    binding = dict(schema="res07-posterior-binding/1", upstream=UPSTREAM,
        trace_patch_sha256=probe._digest(PATCH), nonce=secrets.token_hex(32),
        directory=str(root), assets=assets, recording_id=recording_id,
        mode="streaming", preset="v3-offline", profile=profile, segmentation=parameters,
        execution="NOT_RUN", acceptance="NOT_CERTIFIED")
    raw = _json_bytes(binding)
    probe._publish(root / "binding.json", raw)
    digest = hashlib.sha256(raw).hexdigest()
    return dict(directory=str(root), binding_sha256=digest, argv=command(binding, digest),
                execution="NOT_RUN", acceptance="NOT_CERTIFIED")


def command(binding, digest):
    assets = binding["assets"]
    return [assets["executable"]["path"], "diarize", assets["pcm"]["path"],
        "--model", assets["model"]["path"], "--backend", "cpu", "--preset", "v3-offline",
        *probe.segmentation_args("streaming", binding["profile"]), "--no-batching",
        "--format", "rttm", "--recording-id", binding["recording_id"],
        "--posterior-trace", binding["directory"],
        "--trace-model-sha256", assets["model"]["sha256"],
        "--trace-pcm-sha256", assets["pcm"]["sha256"],
        "--trace-binding-sha256", _sha(digest)]


def decode(raw, *, binding_sha256, model_sha256, pcm_sha256, profile):
    if type(raw) is not bytes or len(raw) > MAX_TRACE:
        raise ValueError("Trace byte bound exceeded.")
    trace = _object(raw)
    keys = {"schema", "upstream", "model_sha256", "pcm_sha256", "binding_sha256",
        "mode", "preset", "layout", "frame_probs_start", "frame_count", "num_speakers",
        "seconds_per_frame_f64", "audio_duration_f64", "segmentation", "probability_f32_hex"}
    if (set(trace) != keys or trace["schema"] != "res07-posterior-trace/1" or
            trace["upstream"] != UPSTREAM or trace["model_sha256"] != _sha(model_sha256) or
            trace["pcm_sha256"] != _sha(pcm_sha256) or
            trace["binding_sha256"] != _sha(binding_sha256) or
            trace["mode"] != "streaming" or trace["preset"] != "v3-offline" or
            trace["layout"] != "frame-major-ieee754-hex-word" or
            trace["segmentation"] != segmentation_bits(profile)):
        raise ValueError("Trace schema or sealed execution context differs.")
    n, channels, start = (trace[key] for key in ("frame_count", "num_speakers", "frame_probs_start"))
    if (type(n) is not int or not 1 <= n <= MAX_FRAMES or type(channels) is not int or
            not 1 <= channels <= MAX_CHANNELS or type(start) is not int or start != 0):
        raise ValueError("Require all bounded channels/frames from the beginning of the crop.")
    period = _float(trace["seconds_per_frame_f64"], 8)
    duration = _float(trace["audio_duration_f64"], 8)
    if (not 0 < period <= 1 or duration != 30.0 or
            abs(n * period - duration) > period + 1e-6):
        raise ValueError("Trace timebase differs from the fixed complete 30-second crop.")
    matrix = trace["probability_f32_hex"]
    if type(matrix) is not str or len(matrix) != n * channels * 8:
        raise ValueError("Truncated or surplus probability matrix.")
    probabilities = [_float(matrix[i:i+8], 4) for i in range(0, len(matrix), 8)]
    if any(not 0 <= value <= 1 for value in probabilities):
        raise ValueError("Probability lies outside [0,1].")
    return trace, probabilities, period


def _native_lines(raw):
    if type(raw) is not bytes or len(raw) > probe.MAX_RTTM:
        raise ValueError("Native RTTM byte bound exceeded.")
    if not raw:
        return [], "EMPTY"
    ending = "LF"
    normalized = raw
    if b"\r" in raw:
        if raw.count(b"\n") != raw.count(b"\r\n"):
            raise ValueError("Mixed native RTTM line endings.")
        normalized = raw.replace(b"\r\n", b"\n")
        ending = "CRLF"
    if b"\r" in normalized or not normalized.endswith(b"\n"):
        raise ValueError("Invalid native RTTM line ending.")
    lines = normalized.splitlines(keepends=True)
    if any(line == b"\n" for line in lines):
        raise ValueError("Unexpected empty native RTTM row.")
    return lines, ending


def replay(trace, probabilities, period, recording_id, native_rttm):
    """Retain intermediate stages, but release them only after complete RTTM equality."""
    n, channels = trace["frame_count"], trace["num_speakers"]
    cfg = {key.rsplit("_", 1)[0]: _float(value, 4 if key.endswith("f32") else 8)
           for key, value in trace["segmentation"].items()}
    total, rows, stages, events = n * period, [], [], 0
    for channel in range(channels):
        active, first, padded, boundaries = False, 0, [], []
        for frame in range(n):
            p = probabilities[frame * channels + channel]
            if not active and p > cfg["onset"]:
                active, first = True, frame
                boundaries.append(dict(frame=frame, action="open"))
            elif active and p < cfg["offset"]:
                active = False
                boundaries.append(dict(frame=frame, action="close"))
                padded.append([max(0.0, first * period - cfg["pad_onset"]),
                               min(total, frame * period + cfg["pad_offset"])])
        if active:
            padded.append([max(0.0, first * period - cfg["pad_onset"]), total])
        events += len(boundaries) + len(padded)
        if events > MAX_EVENTS:
            raise ValueError("Intermediate diagnostic event bound exceeded.")
        merged = []
        for begin, end in padded:
            if merged and begin - merged[-1][1] < cfg["min_duration_off"]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([begin, end])
        decisions = [dict(start=begin, end=end, kept=end-begin >= cfg["min_duration_on"])
                     for begin, end in merged]
        for row in decisions:
            if row["kept"]:
                rows.append((row["start"], "SPEAKER " + recording_id + " 1 " +
                    format(row["start"], ".3f") + " " + format(row["end"]-row["start"], ".3f") +
                    " <NA> <NA> speaker_" + str(channel + 1) + " <NA> <NA>\n"))
        stages.append(dict(channel=channel, boundaries=boundaries, padded=padded, merged=decisions))
    expected = [line.encode("ascii") for _, line in sorted(rows, key=lambda row: row[0])]
    native_lines, line_ending = _native_lines(native_rttm)
    if (Counter(native_lines) != Counter(expected) or
            [row.split()[3] for row in native_lines] != [row.split()[3] for row in expected]):
        raise ValueError("Replayed RTTM rows differ; no stage attribution is admissible.")
    # std::sort's tie order is unspecified upstream; equality includes every
    # exact formatted line and multiplicity, without inventing a tie order.
    report = dict(status="REPLAY_MATCH", comparison="exact RTTM line content/multiplicity; declared LF or CRLF",
        native_line_ending=line_ending,
        native_rttm_sha256=hashlib.sha256(native_rttm).hexdigest(),
        channel_count=channels, frame_count=n, interval_count=len(rows), stages=stages,
        causal_classification="NOT_INFERRED", quality="NOT_SCORED", acceptance="NOT_CERTIFIED")
    if len(_json_bytes(report)) > MAX_REPORT:
        raise ValueError("Diagnostic report byte bound exceeded.")
    return report


def verify(directory, binding_sha256, execution_receipt_sha256):
    """Verify a caller-observed receipt; this driver does not attest process execution."""
    root = Path(directory).absolute()
    probe._ordinary(root, directory=True)
    report = dict(status="FAIL", causal_classification="NOT_INFERRED", acceptance="NOT_CERTIFIED")
    try:
        _, raw = _read(root / "binding.json", 32768, binding_sha256)
        binding = _object(raw)
        if (binding["schema"] != "res07-posterior-binding/1" or binding["upstream"] != UPSTREAM or
                binding["directory"] != str(root) or binding["trace_patch_sha256"] != probe._digest(PATCH) or
                binding["segmentation"] != segmentation_bits(binding["profile"]) or
                binding["mode"] != "streaming" or binding["preset"] != "v3-offline"):
            raise ValueError("Binding provenance differs.")
        for name, asset in binding["assets"].items():
            if name not in {"executable", "model", "pcm"}:
                raise ValueError("Unexpected bound asset.")
            if probe._digest(asset["path"], 256 * 1024**2) != _sha(asset["sha256"]):
                raise ValueError("Bound asset changed since preparation.")
        trace_sha, raw = _read(root / "posterior.json", MAX_TRACE)
        trace, probabilities, period = decode(raw, binding_sha256=binding_sha256,
            model_sha256=binding["assets"]["model"]["sha256"],
            pcm_sha256=binding["assets"]["pcm"]["sha256"], profile=binding["profile"])
        rttm_sha, rttm = _read(root / "native.rttm", probe.MAX_RTTM)
        _, raw = _read(root / "execution.json", 32768, execution_receipt_sha256)
        observed = _object(raw)
        expected = dict(schema="res07-posterior-execution/1", binding_sha256=binding_sha256,
            argv=command(binding, binding_sha256), returncode=0,
            stdout_sha256=rttm_sha, trace_sha256=trace_sha)
        if _json_bytes(observed) != _json_bytes(expected):
            raise ValueError("Same-invocation process receipt differs.")
        report = replay(trace, probabilities, period, binding["recording_id"], rttm)
        report.update(binding_sha256=binding_sha256, trace_sha256=trace_sha,
            execution_receipt_sha256=execution_receipt_sha256,
            execution="BOUND_TO_CALLER_OBSERVED_RECEIPT_NOT_INDEPENDENTLY_OBSERVED")
    except Exception as error:
        report.update(error_type=type(error).__name__, error=str(error)[:512])
    probe._publish(root / "verification.json", _json_bytes(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    prep = commands.add_parser("prepare")
    for name in ("executable", "model", "pcm", "parent"):
        prep.add_argument("--" + name, type=Path, required=True)
    for name in ("expected-executable-sha256", "expected-pcm-sha256", "recording-id"):
        prep.add_argument("--" + name, required=True)
    prep.add_argument("--profile", choices=sorted(PROFILES), default="default")
    check = commands.add_parser("verify")
    check.add_argument("--directory", type=Path, required=True)
    check.add_argument("--binding-sha256", required=True)
    check.add_argument("--execution-receipt-sha256", required=True)
    args = vars(parser.parse_args())
    mode = args.pop("mode")
    result = prepare(**args) if mode == "prepare" else verify(**args)
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 1 if result.get("status") == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
