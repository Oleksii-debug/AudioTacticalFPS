"""Observe pinned V3 probabilities before default segmentation; no model tuning.

This diagnostic is deliberately separate from product runtime and the native
CLI probe. Its two permitted cases are the first AMI crop with the retained
default or the already observed model-card geometry. Native execution belongs
in the existing owned Windows child runner, never in the coordinating process.
"""
from __future__ import annotations

import argparse
import ctypes as C
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import wave

DLL_RELATIVE = "runtime/nemo-speech-0.3.1-windows-x86_64-cpu/bin/nemo_speech_asr_c.dll"
DLL_SHA256 = "35e6670c97f762ee53435f1d350cb8699f1ff3657301204fdfd445358e61f0b3"
PCM_SHA256 = "40c586ddff506137b6c6d1e905e1c65c9b2ca45d0c0ca20bfa7949113c231c6d"
REFERENCE_SHA256 = "b85bb0ea3b80327216e47d6dde7a45bede2de0cf35e7fcb4b73e138f299c8ea0"
CLI_SOURCE = "610673729cb474cb51ad3206361a56168dce5e5a"
CLI_CONTROLS = {
    "default": ("first-default", "73362bf0cc09a1d47dc8d63b9ac41d45119e7319791a43a8daeed7c88190cc26"),
    "model-card-offline": ("first-model-card", "7af6d29f5d32b626cc7fcd6e8141bd953ac5962d55778d9c1919c6d8ffb90795"),
}
GEOMETRIES = {
    "default": dict(spkcache=264, fifo=0, chunk=264, update_period=188, left_context=1, right_context=1),
    "model-card-offline": dict(spkcache=264, fifo=40, chunk=340, update_period=300,
                               left_context=1, right_context=40),
}
FEO072_WINDOWS_MS = ((26750, 27110), (28370, 28740))
MAX_FRAMES = 4096
MAX_SEGMENTS = 4096
SAMPLE_COUNT = 480000
# The pinned V3 getter widens float window_stride (0.01f) * integer factor 1.
NATIVE_FRAME_SECONDS = C.c_float(.01).value
RAW_NAME = "frame-probabilities.f32le"
CAPTURE_FILES = (RAW_NAME, "frame-probabilities.json", "native-segments.json",
                 "hypothesis.rttm", "segmentation-stages.json")
PLAN_NAME = "probability-plan.json"
CASES = (("first-default", "default"), ("first-model-card", "model-card-offline"))
MODEL_CARD_SHA256 = "5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd"


class ModelConfig(C.Structure):
    # Natural x64 alignment, exactly include/nemo_speech/diar.h@abb0523.
    _fields_ = [("size", C.c_size_t), ("model_path", C.c_char_p), ("gpu", C.c_int32),
                ("preset", C.c_char_p), ("chunk_frames", C.c_int32),
                ("right_context_frames", C.c_int32), ("left_context_frames", C.c_int32),
                ("fifo_frames", C.c_int32), ("spkcache_frames", C.c_int32),
                ("update_period_frames", C.c_int32)]


class Segment(C.Structure):
    _fields_ = [("start_time", C.c_double), ("end_time", C.c_double), ("speaker", C.c_int32)]


def bind(api):
    pointer = C.c_void_p
    signatures = {
        "asr_last_error": (C.c_char_p, []),
        "asr_version": (C.c_char_p, []),
        "diar_create": (C.c_int32, [C.POINTER(ModelConfig), C.POINTER(pointer)]),
        "diar_destroy": (None, [pointer]),
        "diar_num_speakers": (C.c_int32, [pointer]),
        "diar_seconds_per_frame": (C.c_double, [pointer]),
        "diar_stream_open": (C.c_int32, [pointer, C.POINTER(pointer)]),
        "diar_stream_push_f32": (C.c_int32, [pointer, C.POINTER(C.c_float), C.c_size_t, C.c_int32]),
        "diar_stream_finish": (C.c_int32, [pointer]),
        "diar_stream_close": (None, [pointer]),
        "diar_frame_count": (C.c_int64, [pointer]),
        "diar_frame_probs_start": (C.c_int64, [pointer]),
        "diar_frame_probs": (C.c_int32, [pointer, C.POINTER(C.c_float), C.c_size_t]),
        # A NULL configuration is mandatory: retain the pinned native defaults.
        "diar_segments": (C.c_int32, [pointer, pointer, C.POINTER(Segment), C.c_size_t,
                                     C.POINTER(C.c_size_t)]),
    }
    for name, (restype, argtypes) in signatures.items():
        function = getattr(api, "nemo_speech_" + name)
        function.restype, function.argtypes = restype, argtypes
    return api


def config_for(model_path, profile):
    if type(profile) is not str or profile not in GEOMETRIES:
        raise ValueError("Only the two retained first-crop geometries are admitted.")
    if (C.sizeof(C.c_void_p), C.sizeof(ModelConfig), C.sizeof(Segment), sys.byteorder) != (8, 56, 24, "little"):
        raise RuntimeError("The admitted DLL requires the reviewed Windows x64 ABI layout.")
    cfg = ModelConfig()
    cfg.size, cfg.model_path, cfg.gpu = C.sizeof(cfg), os.fsencode(model_path), -1
    cfg.left_context_frames = 1  # Zero is an explicit LC0 override in this ABI.
    if profile == "default":
        cfg.preset = b"v3-offline"
    else:
        cfg.preset = None  # The C ABI applies explicit fields after any preset.
        geo = GEOMETRIES[profile]
        cfg.chunk_frames, cfg.right_context_frames = geo["chunk"], geo["right_context"]
        cfg.fifo_frames, cfg.spkcache_frames = geo["fifo"], geo["spkcache"]
        cfg.update_period_frames = geo["update_period"]
    return cfg


def _call(api, name, *args):
    status = getattr(api, "nemo_speech_" + name)(*args)
    if status != 0:
        detail = (api.nemo_speech_asr_last_error() or b"")[:512].decode("utf-8", "replace")
        raise RuntimeError(f"{name} returned status {status}: {detail}")


def _cleanup(api, stream, model):
    primary = sys.exception()
    errors = []
    for handle, name in ((stream, "diar_stream_close"), (model, "diar_destroy")):
        if handle.value:
            try:
                getattr(api, "nemo_speech_" + name)(handle)
            except BaseException as error:
                errors.append(error)
    if errors:
        if primary is not None:
            for error in errors:
                primary.add_note(f"Native cleanup also failed: {type(error).__name__}")
        else:
            raise errors[0]


def capture(api, model_path, samples, profile, retain_raw):
    """One whole-PCM push, finish, immutable raw copy, then default segments."""
    cfg = config_for(model_path, profile)
    if len(samples) != SAMPLE_COUNT:
        raise ValueError("Require the unchanged 30-second mono 16 kHz crop.")
    model, stream = C.c_void_p(), C.c_void_p()
    try:
        _call(api, "diar_create", C.byref(cfg), C.byref(model))
        if not model.value:
            raise RuntimeError("Native create returned no model handle.")
        speakers = api.nemo_speech_diar_num_speakers(model)
        cadence = api.nemo_speech_diar_seconds_per_frame(model)
        if speakers != 8 or cadence != NATIVE_FRAME_SECONDS:
            raise ValueError("Observed model capacity/cadence differs from admitted V3 metadata: "
                f"speakers={speakers!r}, seconds_per_frame={cadence!r}; "
                f"required 8 and {NATIVE_FRAME_SECONDS!r}.")
        _call(api, "diar_stream_open", model, C.byref(stream))
        if not stream.value:
            raise RuntimeError("Native stream_open returned no stream handle.")
        # The pinned CLI's Diarizer::diarize uses this same one-push boundary.
        _call(api, "diar_stream_push_f32", stream, samples, len(samples), 16000)
        before_finish = api.nemo_speech_diar_frame_count(stream)
        _call(api, "diar_stream_finish", stream)
        start = api.nemo_speech_diar_frame_probs_start(stream)
        count = api.nemo_speech_diar_frame_count(stream)
        if start != 0 or not 0 <= before_finish <= count <= MAX_FRAMES or count == 0:
            raise ValueError("Unexpected retained frame range; never clip or rebase a trace.")
        probabilities = (C.c_float * ((count - start) * speakers))()
        _call(api, "diar_frame_probs", stream, probabilities, len(probabilities))
        if any(not math.isfinite(p) or not 0 <= p <= 1 for p in probabilities):
            raise ValueError("Native probability buffer contains invalid values.")
        raw = bytes(probabilities)
        metadata = dict(schema="res07-native-probabilities/1", profile=profile,
            source_derived_geometry=GEOMETRIES[profile], observed_num_speakers=speakers,
            observed_seconds_per_frame=cadence, frames_before_finish=before_finish,
            frame_probs_start=start, frame_count=count, sample_count=len(samples),
            sample_rate_hz=16000, push_count=1, dtype="little-endian float32",
            layout="frame-major", raw_bytes=len(raw), raw_sha256=hashlib.sha256(raw).hexdigest(),
            capture_order="finish; frame_probs copy and durable publication; default segments",
            config_size=C.sizeof(cfg), segment_size=C.sizeof(Segment),
            config_fields={name: (getattr(cfg, name).decode() if name in ("model_path", "preset")
                                  and getattr(cfg, name) else getattr(cfg, name))
                           for name, _ in cfg._fields_},
            runtime_version=(api.nemo_speech_asr_version() or b"").decode("utf-8", "replace"),
            quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED")
        retain_raw(metadata, raw)  # Must finish before the first segments call.
        needed = C.c_size_t()
        _call(api, "diar_segments", stream, None, None, 0, C.byref(needed))
        if needed.value > MAX_SEGMENTS:
            raise ValueError("Native segment count exceeds this bounded observation.")
        capacity = needed.value
        native = (Segment * capacity)()
        if capacity:
            _call(api, "diar_segments", stream, None, native, capacity, C.byref(needed))
        if needed.value != capacity:
            raise ValueError("Native segment count changed between the two read calls.")
        segments = [dict(start=s.start_time, end=s.end_time, speaker=s.speaker) for s in native]
        for s in segments:
            if (not math.isfinite(s["start"]) or not math.isfinite(s["end"])
                    or not 0 <= s["start"] < s["end"] <= count * cadence + 1e-12
                    or not 1 <= s["speaker"] <= speakers):
                raise ValueError("Native segment is outside its observed grid/channel capacity.")
        return metadata, raw, segments
    finally:
        _cleanup(api, stream, model)


def pcm_samples(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes(),
                wav.getcomptype()) != (1, 2, 16000, SAMPLE_COUNT, "NONE"):
            raise ValueError("The observed PCM must be the exact admitted crop format.")
        raw = wav.readframes(SAMPLE_COUNT)
    if len(raw) != SAMPLE_COUNT * 2:
        raise ValueError("The admitted PCM is truncated.")
    # Exact upstream PCM16 conversion; no normalization/resampling/channel mix.
    return (C.c_float * SAMPLE_COUNT)(*(s[0] / 32768.0 for s in struct.iter_unpack("<h", raw)))


def render_rttm(segments, recording_id):
    # The retained Windows CLI stdout uses CRLF. Preserve those wire bytes;
    # timestamps, durations, ordering and speaker IDs are compared exactly.
    return "".join(f"SPEAKER {recording_id} 1 {s['start']:.3f} {s['end']-s['start']:.3f} "
                   f"<NA> <NA> speaker_{s['speaker']} <NA> <NA>\r\n" for s in segments).encode("ascii")


def segmentation_stages(metadata, raw, native_segments):
    """Read-only replay of exact pinned defaults, retaining every native channel."""
    count, channels, dt = (metadata["frame_count"], metadata["observed_num_speakers"],
                           metadata["observed_seconds_per_frame"])
    if (metadata["frame_probs_start"] != 0 or channels != 8 or not 0 < count <= MAX_FRAMES
            or dt != NATIVE_FRAME_SECONDS
            or len(raw) != count * channels * 4
            or hashlib.sha256(raw).hexdigest() != metadata["raw_sha256"]):
        raise ValueError("Raw probability identity or geometry differs.")
    values = [v[0] for v in struct.iter_unpack("<f", raw)]
    if any(not math.isfinite(p) or not 0 <= p <= 1 for p in values):
        raise ValueError("Invalid probability; diagnostics never clip native values.")
    onset, offset = C.c_float(.641).value, C.c_float(.561).value
    total, rows, reproduced = count * dt, [], []
    for channel in range(channels):
        probs = values[channel::channels]
        intervals, active, beginning = [], False, 0
        for frame, probability in enumerate(probs):
            if not active and probability > onset:
                active, beginning = True, frame
            elif active and probability < offset:
                active = False
                intervals.append((beginning, frame))
        if active:
            intervals.append((beginning, count))
        padded = [(max(0., start * dt - .229), min(total, end * dt + .079))
                  for start, end in intervals]
        merged = []
        for start, end in padded:
            if merged and start - merged[-1][1] < .296:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        kept = [(start, end) for start, end in merged if end - start >= .511]
        dropped = [(start, end) for start, end in merged if end - start < .511]
        reproduced.extend(dict(start=start, end=end, speaker=channel + 1) for start, end in kept)
        windows = []
        for start_ms, end_ms in FEO072_WINDOWS_MS:
            frames = [f for f in range(count) if f * dt < end_ms / 1000
                      and (f + 1) * dt > start_ms / 1000]
            observed = [probs[f] for f in frames]
            windows.append(dict(reference_window_ms=[start_ms, end_ms], frame_indices=frames,
                maximum=max(observed) if observed else None,
                mean=sum(observed) / len(observed) if observed else None,
                frames_above_default_onset=sum(p > onset for p in observed)))
        rows.append(dict(native_channel_index=channel, native_speaker_id=channel + 1,
            maximum=max(probs), hysteresis_frame_intervals=[list(row) for row in intervals],
            padded_seconds=[list(row) for row in padded], merged_seconds=[list(row) for row in merged],
            retained_seconds=[list(row) for row in kept], dropped_seconds=[list(row) for row in dropped],
            windows=windows))
    key = lambda s: (s["start"], s["end"], s["speaker"])
    left, right = sorted(reproduced, key=key), sorted(native_segments, key=key)
    if len(left) != len(right) or any(a["speaker"] != b["speaker"]
            or any(not math.isclose(a[k], b[k], rel_tol=0, abs_tol=1e-12) for k in ("start", "end"))
            for a, b in zip(left, right)):
        raise ValueError("Pinned-default replay differs from actual native default segments.")
    return dict(schema="res07-pinned-segmentation-replay/1", native_defaults_reproduced=True,
        probability_threshold_storage="float32", onset=onset, offset=offset,
        pad_onset=.229, pad_offset=.079, min_duration_on=.511, min_duration_off=.296,
        channels=rows, speaker_identity_inference="NOT_PERFORMED", quality_gate="NOT_DEFINED",
        acceptance="NOT_CERTIFIED")


def _probe():
    # -I removes the script directory; insert only this reviewed source folder.
    folder = str(Path(__file__).resolve().parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import native_diarization_probe
    return native_diarization_probe


def admitted_pack(work, manifest_sha256, source_commit):
    probe = _probe()
    meta = probe.review_pack(work, manifest_sha256, source_commit, fixture_name="first-half")
    if meta["files"].get(DLL_RELATIVE) != dict(bytes=61440, sha256=DLL_SHA256):
        raise ValueError("The captured DLL must be the originally admitted binary.")
    pack = Path(work) / "pack"
    probe._verify_asset(pack / probe.fixture_for("first-half")["pcm"], sha256=PCM_SHA256)
    probe._verify_asset(pack / probe.fixture_for("first-half")["reference"], sha256=REFERENCE_SHA256)
    return meta


def prepare(work, evidence, source_commit):
    """Reuse the pinned downloader once; two independent copies of one crop."""
    probe = _probe()
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    probe._ordinary(work.parent, directory=True)
    probe._ordinary(evidence.parent, directory=True)
    if work == evidence or work in evidence.parents or evidence in work.parents:
        raise ValueError("Require separate new work and evidence roots.")
    work.mkdir(mode=0o700)
    evidence.mkdir(mode=0o700)
    try:
        seed = work / "seed"
        result = probe.prepare(seed, evidence / "preparation", source_commit, fixture_name="first-half")
        original = admitted_pack(seed, result["manifest_sha256"], source_commit)
        probe._verify_asset(seed / "pack/licenses/model-card.md", sha256=MODEL_CARD_SHA256)
        _, manifest_raw = probe.read_bound(seed / "pack-manifest.json", 1024**2, lambda: False, retain=True)
        plan = dict(schema="res07-native-probability-plan/1", source_commit=source_commit,
            native_case_count=2, fixture="first-half", segmentation_defaults=probe.SEGMENTATION_DEFAULTS,
            model_card_sha256=MODEL_CARD_SHA256, cli_source_commit=CLI_SOURCE,
            quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED", cases=[])
        for name, profile in CASES:
            target, retained = work / name, evidence / name
            target.mkdir(mode=0o700)
            retained.mkdir(mode=0o700)
            shutil.copytree(seed / "pack", target / "pack", symlinks=True)
            probe._publish(target / "pack-manifest.json", manifest_raw)
            if admitted_pack(target, result["manifest_sha256"], source_commit) != original:
                raise ValueError("Copied pack differs from the admitted public seed.")
            for entry in sorted(p for p in original["files"] if p.startswith("licenses/")):
                probe._publish(retained / Path(entry).name, (target / "pack" / entry).read_bytes())
            fixture = probe.fixture_for("first-half")
            probe._publish(retained / "public-input.wav", (target / "pack" / fixture["pcm"]).read_bytes())
            probe._publish(retained / "reference.rttm", (target / "pack" / fixture["reference"]).read_bytes())
            probe._publish(retained / "pack-manifest.json", manifest_raw)
            plan["cases"].append(dict(name=name, profile=profile, manifest_sha256=result["manifest_sha256"],
                geometry=GEOMETRIES[profile], cli_control_sha256=CLI_CONTROLS[profile][1]))
        if admitted_pack(seed, result["manifest_sha256"], source_commit) != original:
            raise ValueError("The admitted seed changed while copying the two cases.")
        probe._json(work / PLAN_NAME, plan)
        probe._json(evidence / PLAN_NAME, plan)
        return dict(manifest_sha256=probe._digest(work / PLAN_NAME, 65536), native_case_count=2,
                    python_executable=str(Path(sys.executable).absolute()))
    except BaseException as error:
        try:
            probe._json(evidence / "prepare-failure.json", dict(status="FAIL", inference="NOT_RUN",
                error_type=type(error).__name__, quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED"))
        except Exception:
            pass
        raise


def admitted_plan(work, expected_sha, source_commit):
    probe = _probe()
    digest, raw = probe.read_bound(Path(work) / PLAN_NAME, 65536, lambda: False, retain=True)
    if digest != expected_sha:
        raise ValueError("The independently retained probability-plan digest differs.")
    plan = json.loads(raw, object_pairs_hook=probe._unique)
    expected = dict(schema="res07-native-probability-plan/1", source_commit=source_commit,
        native_case_count=2, fixture="first-half", segmentation_defaults=probe.SEGMENTATION_DEFAULTS,
        model_card_sha256=MODEL_CARD_SHA256, cli_source_commit=CLI_SOURCE,
        quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED")
    if type(plan) is not dict or set(plan) != set(expected) | {"cases"} or any(
            plan[k] != v for k, v in expected.items()) or type(plan["cases"]) is not list or len(plan["cases"]) != 2:
        raise ValueError("Require the fixed two-case first-crop probability plan.")
    for row, (name, profile) in zip(plan["cases"], CASES):
        if (type(row) is not dict or type(row.get("manifest_sha256")) is not str
                or re.fullmatch("[0-9a-f]{64}", row["manifest_sha256"]) is None
                or row != dict(name=name, profile=profile, manifest_sha256=row["manifest_sha256"],
                               geometry=GEOMETRIES[profile], cli_control_sha256=CLI_CONTROLS[profile][1])):
            raise ValueError("Probability cases, geometry or original CLI controls changed.")
    return plan


def child_capture(work, output, manifest_sha256, source_commit, profile):
    probe = _probe()
    work, output = Path(work).absolute(), Path(output).absolute()
    before = admitted_pack(work, manifest_sha256, source_commit)
    probe.cpu_preflight()
    probe._ordinary(output, directory=True)
    pack, fixture = work / "pack", probe.fixture_for("first-half")
    dll = pack / DLL_RELATIVE
    samples = pcm_samples(pack / fixture["pcm"])
    if os.name != "nt":
        raise RuntimeError("Native observation requires the admitted Windows x64 DLL.")
    with os.add_dll_directory(str(dll.parent)):
        api = bind(C.CDLL(str(dll), winmode=0x100 | 0x1000))
        def retain(metadata, raw):
            metadata.update(source_commit=source_commit, upstream_commit=probe.UPSTREAM,
                manifest_sha256=manifest_sha256, dll_sha256=DLL_SHA256,
                pcm_sha256=PCM_SHA256, reference_sha256=REFERENCE_SHA256)
            probe._publish(output / RAW_NAME, raw)
            probe._json(output / "frame-probabilities.json", metadata)
        metadata, raw, segments = capture(api, pack / probe.MODEL_FILE, samples, profile, retain)
        probe._json(output / "native-segments.json", segments)
        probe._publish(output / "hypothesis.rttm", render_rttm(segments, fixture["recording_id"]))
        probe._json(output / "segmentation-stages.json", segmentation_stages(metadata, raw, segments))
    if admitted_pack(work, manifest_sha256, source_commit) != before:
        raise ValueError("The admitted pack changed during C ABI observation.")


def cli_control(profile):
    if profile not in CLI_CONTROLS:
        raise ValueError("Unknown probability diagnostic profile.")
    case, expected = CLI_CONTROLS[profile]
    path = (Path(__file__).resolve().parents[3] / "docs/acceptance/res07-model-card-geometry-20261206"
            / "actual-47594212053/original-readback" / case / "hypothesis.rttm")
    probe = _probe()
    digest, raw = probe.read_bound(path, probe.MAX_RTTM, lambda: False, retain=True)
    if digest != expected:
        raise ValueError("The retained original CLI equivalence control changed.")
    return raw


def retain_outputs(run_dir, evidence, *, result=None, primary=None):
    """Only call after the owned child family is confirmed quiescent."""
    probe, captured = _probe(), {}
    entries = [(name, None) for name in CAPTURE_FILES]
    if result is not None:
        entries = [("native-stderr.txt", result.stderr), ("native-stdout.txt", result.stdout)] + entries
    for name, data in entries:
        try:
            if data is None:
                path = run_dir / name
                if not path.exists():
                    continue
                _, data = probe.read_bound(path, 512 * 1024, lambda: False, retain=True)
            if len(data) > 512 * 1024:
                raise ValueError("Diagnostic output exceeds its retained-file bound.")
            probe._publish(evidence / name, data)
            captured[name] = data
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note(f"Retaining {name} also failed: {type(error).__name__}")
    return {name: data for name, data in captured.items() if name in CAPTURE_FILES}


def qualify(work, evidence, manifest_sha256, source_commit, profile, firewall_rule):
    probe = _probe()
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    probe._ordinary(evidence, directory=True)
    report = dict(schema="res07-native-probability-run/1", status="FAIL", phase="preflight",
        source_commit=source_commit, profile=profile, manifest_sha256=manifest_sha256,
        quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED", inference="NOT_RUN",
        cli_source_commit=CLI_SOURCE, cli_equivalence="NOT_RUN", os_network_isolation=False)
    try:
        expected = cli_control(profile)
        original = admitted_pack(work, manifest_sha256, source_commit)
        probe.cpu_preflight()
        interpreter = Path(sys.executable).absolute()
        report["firewall_before"] = probe.observe_firewall(firewall_rule, interpreter)
        if not report["firewall_before"].get("enforced"):
            raise ValueError("Require the existing active outbound firewall rule for this Python child.")
        run_dir = work / "probability-execution"
        run_dir.mkdir()
        (run_dir / "cache").mkdir()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "NUMBER_OF_PROCESSORS",
                                "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432")}
        env.update(PATH=str((work / "pack" / DLL_RELATIVE).parent),
            NEMO_SPEECH_MODEL_DIR=str(run_dir / "cache"), HF_HUB_OFFLINE="1",
            HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1", OMP_NUM_THREADS="2",
            MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2")
        args = [str(interpreter), "-I", "-B", str(Path(__file__).resolve()), "capture",
                "--work-dir", str(work), "--evidence-dir", str(run_dir),
                "--manifest-sha256", manifest_sha256, "--source-commit", source_commit,
                "--profile", profile]
        probe._json(evidence / "native-invocation.json", dict(argv=args, environment=env,
            cwd=str(run_dir), source_commit=source_commit, script_sha256=probe._digest(Path(__file__)),
            source_derived_geometry=GEOMETRIES[profile], manifest_sha256=manifest_sha256,
            dll_sha256=DLL_SHA256, source_derived_segmentation=probe.SEGMENTATION_DEFAULTS,
            segmentation_config="NULL", push_count=1, quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED"))
        probe._publish(evidence / "cli-control.rttm", expected)
        report["phase"] = "native_capture"
        report["inference"] = "NATIVE_INVOCATION_ATTEMPTED"
        try:
            result = probe.run_process(args, cwd=run_dir, env=env, owned_tree=True, allow_failure=True,
                budget=probe.AudioBudget(timeout=300, max_log_bytes=probe.MAX_RTTM,
                    max_output_bytes=1024**2, max_staging_files=16), watch=(run_dir,))
        except BaseException as error:
            report["inference"] = "NATIVE_INVOCATION_FAILED_NOT_ACCEPTED"
            report["diagnostic_pipes"] = "UNAVAILABLE_ON_RUNNER_EXCEPTION"
            if isinstance(error, probe.AudioCleanupPending):
                try:
                    probe.wait_for_cleanup(error)
                except BaseException as interrupted:
                    if error.cleanup_owner.quiescent_event.is_set():
                        retain_outputs(run_dir, evidence, primary=interrupted)
                    else:
                        report["partial_output_retention"] = "NOT_READ_UNSETTLED_CHILD"
                    raise
                if not error.cleanup_owner.quiescent_event.is_set():
                    report["partial_output_retention"] = "NOT_READ_UNSETTLED_CHILD"
                    raise
            # Ordinary runner exceptions occur after its owned-family cleanup.
            retain_outputs(run_dir, evidence, primary=error)
            raise
        report.update(child_exit_code=result.returncode, elapsed_inference_seconds=result.elapsed,
                      inference="NATIVE_CHILD_RETURNED_NOT_ACCEPTED")
        if result.returncode != 0:
            error = RuntimeError(f"The C ABI observation child did not exit successfully (exit {result.returncode}).")
            retain_outputs(run_dir, evidence, result=result, primary=error)
            raise error
        captured = retain_outputs(run_dir, evidence, result=result)
        if set(captured) != set(CAPTURE_FILES):
            raise ValueError("The native observation is missing a required original output.")
        report["phase"] = "strict_original_equivalence"
        if captured["hypothesis.rttm"] != expected:
            report["cli_equivalence"] = "FAIL"
            raise ValueError("C ABI default segments differ from the unchanged original CLI RTTM.")
        metadata = json.loads(captured["frame-probabilities.json"], object_pairs_hook=probe._unique)
        if any(metadata.get(k) != v for k, v in dict(profile=profile, source_commit=source_commit,
                upstream_commit=probe.UPSTREAM, manifest_sha256=manifest_sha256,
                dll_sha256=DLL_SHA256, pcm_sha256=PCM_SHA256, reference_sha256=REFERENCE_SHA256,
                source_derived_geometry=GEOMETRIES[profile]).items()):
            raise ValueError("Native probability provenance differs from the admitted invocation.")
        native_segments = json.loads(captured["native-segments.json"], object_pairs_hook=probe._unique)
        if render_rttm(native_segments, probe.fixture_for("first-half")["recording_id"]) != expected:
            raise ValueError("Native full-precision segments do not reproduce the original RTTM.")
        replay = segmentation_stages(metadata, captured[RAW_NAME], native_segments)
        if replay != json.loads(captured["segmentation-stages.json"], object_pairs_hook=probe._unique):
            raise ValueError("Retained fixed-default segmentation stages differ from the raw matrix.")
        if admitted_pack(work, manifest_sha256, source_commit) != original:
            raise ValueError("The admitted pack changed during native observation.")
        report["firewall_after"] = probe.observe_firewall(firewall_rule, interpreter)
        if not report["firewall_after"].get("enforced"):
            raise ValueError("The required native child firewall rule changed during observation.")
        report.update(status="PASS", phase="complete", inference="NATIVE_PROBABILITIES_OBSERVED",
            cli_equivalence="BYTE_EXACT", native_default_replay="MATCH", os_network_isolation=True,
            observed_num_speakers=metadata["observed_num_speakers"],
            frame_count=metadata["frame_count"], frame_probs_start=metadata["frame_probs_start"],
            observed_seconds_per_frame=metadata["observed_seconds_per_frame"],
            raw_sha256=metadata["raw_sha256"], raw_bytes=metadata["raw_bytes"])
        return report
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error)[:512])
        raise
    finally:
        primary = sys.exception()
        try:
            probe._json(evidence / "report.json", report)
        except Exception:
            if primary is None:
                raise


def qualify_comparison(work, evidence, manifest_sha256, source_commit, firewall_rule):
    probe = _probe()
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    plan = admitted_plan(work, manifest_sha256, source_commit)
    report = dict(schema="res07-native-probability-comparison/1", source_commit=source_commit,
        manifest_sha256=manifest_sha256, status="FAIL", cases=[],
        quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED")
    errors = []
    try:
        for row in plan["cases"]:
            try:
                observed = qualify(work / row["name"], evidence / row["name"], row["manifest_sha256"],
                                   source_commit, row["profile"], firewall_rule)
                report["cases"].append(dict(name=row["name"], status=observed["status"],
                    cli_equivalence=observed["cli_equivalence"], raw_sha256=observed["raw_sha256"]))
            except Exception as error:
                if isinstance(error, probe.AudioCleanupPending) and not error.cleanup_owner.quiescent_event.is_set():
                    raise
                errors.append(error)
                report["cases"].append(dict(name=row["name"], status="FAIL", error_type=type(error).__name__))
        if errors:
            raise errors[0]
        report["status"] = "PASS"
        return report
    finally:
        primary = sys.exception()
        try:
            probe._json(evidence / "comparison.json", report)
        except Exception:
            if primary is None:
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "capture", "qualify", "qualify-comparison"))
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--profile", choices=tuple(GEOMETRIES))
    parser.add_argument("--firewall-rule")
    args = parser.parse_args()
    if args.action == "prepare":
        print(json.dumps(prepare(args.work_dir, args.evidence_dir, args.source_commit), sort_keys=True))
        return
    if not args.manifest_sha256:
        parser.error("--manifest-sha256 is required for native qualification.")
    if args.action == "qualify-comparison":
        qualify_comparison(args.work_dir, args.evidence_dir, args.manifest_sha256, args.source_commit,
                           args.firewall_rule)
        return
    if not args.profile:
        parser.error("--profile is required for one fixed native case.")
    common = (args.work_dir, args.evidence_dir, args.manifest_sha256, args.source_commit, args.profile)
    if args.action == "capture":
        child_capture(*common)
    else:
        qualify(*common, args.firewall_rule)


if __name__ == "__main__":
    main()
