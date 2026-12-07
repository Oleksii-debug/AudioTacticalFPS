#!/usr/bin/env python3
"""Qualify one full ACE-Step request up to the reviewed 120-second window.

A single model call is not a listening verdict. No audio or assets are exported.
Only the disposable evaluation manifest is changed, before rendering.
"""
import argparse
from array import array
import json
import math
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time
import wave

from acestep_turbo_inference_qualification import dump, sha, PIN, REVISION
from acestep_turbo_long_qualification import pcm_summary

RATE = 48000
DEFAULT_SECONDS = 61


def run(a):
    seconds = a.seconds
    from carr_library.audio import music
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.loudness_measurement import parse_loudnorm_input
    from carr_library.audio.model_manifest import LocalModelManifest

    if not a.parent_netns or os.readlink("/proc/self/ns/net") == a.parent_netns:
        raise RuntimeError("Distinct OS network namespace required")
    if os.environ.get("TORCH_FORCE_WEIGHTS_ONLY_LOAD") != "1":
        raise RuntimeError("Explicit safe Torch load policy required")
    a.work.mkdir()
    manifest_path = a.root / "manifest.json"
    original = LocalModelManifest.load(manifest_path, engine="ace-step")
    if original.settings.get("chunk_seconds") != 10:
        raise ValueError("Unexpected starting qualification profile")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["settings"]["chunk_seconds"] = seconds
    data["settings"]["timeout_seconds"] = 3600
    dump(manifest_path, data)
    manifest = LocalModelManifest.load(manifest_path, engine="ace-step")
    music._verify_music_manifest(manifest, lambda: False)
    music._music_profile(manifest, "ace-step")
    dump(a.results / "single-profile.json", dict(
        original_manifest_sha256=original.manifest_sha256,
        tested_manifest_sha256=manifest.manifest_sha256, seconds=seconds,
        window_seconds=seconds, gain=a.gain, seed=77, tempo=123,
        require_guard=a.require_guard))
    target = a.work / "single.wav"
    binary = str(Path(shutil.which("ffmpeg")).resolve())
    calls = []
    actual = music._render_acestep_chunk
    original_run = music._run
    measurements = []
    transports = []
    original_convert = music._convert_music_chunk

    def observe_convert(raw, output, **kwargs):
        info = wav_info(raw, allow_float32=True)
        transports.append(dict(frames=info.frames, rate=info.rate, channels=info.channels,
            bytes_per_sample=info.data_size // (info.frames * info.channels)))
        return original_convert(raw, output, **kwargs)

    def observe_run(command, **kwargs):
        result = original_run(command, **kwargs)
        args = [str(x) for x in command]
        if '-af' in args and 'loudnorm=' in args[args.index('-af') + 1]:
            peak = parse_loudnorm_input(result.decode('utf-8', errors='replace'))['true_peak_dbfs']
            measurements.append(peak)
        return result

    def observe(*args, **kwargs):
        calls.append(dict(frames=kwargs["frame_count"], rate=kwargs["sample_rate"],
                          seed=kwargs["seed"]))
        return actual(*args, **kwargs)

    # Count the actual production boundary invocations; do not mock inference.
    music._render_acestep_chunk = observe
    music._run = observe_run
    music._convert_music_chunk = observe_convert
    start = time.monotonic()
    try:
        result = music.render_music(target, duration=seconds, mood="dark", tempo=123,
            seed=77, engine="ace-step", ffmpeg=binary, gain=a.gain, sample_rate=RATE,
            manifest=manifest, max_output_bytes=16*1024**2,
            description="Original instrumental brass, low strings and soft percussion, no vocals.",
            on_status=lambda s: print(s, flush=True))
    finally:
        music._render_acestep_chunk = actual
        music._run = original_run
        music._convert_music_chunk = original_convert
    elapsed = time.monotonic() - start
    if calls != [dict(frames=seconds*RATE, rate=RATE, seed=77)]:
        raise ValueError("Expected exactly one full-duration production adapter call")
    provenance = result["provenance"]
    state = json.loads((a.work / "single.music-work" / "state.json").read_text(encoding="utf-8"))
    part = a.work / "single.music-work" / "part-00000000.wav"
    if (set(state["chunks"]) != {"0"} or provenance["chunks"] != 1
            or provenance["reused_chunks"] != 0 or provenance["frames"] != seconds*RATE
            or provenance["engine"] != "ace-step" or provenance["sha256"] != sha(target)
            or state["chunks"]["0"]["sha256"] != sha(part)
            or state["chunks"]["0"]["frames"] != seconds*RATE
            or state["chunks"]["0"]["parent_sha256"] is not None):
        raise ValueError("Single-window checkpoint or output identity differs")
    pcm = pcm_summary(target, seconds*RATE)
    with wave.open(str(target), "rb") as stream:
        samples = array("h", stream.readframes(seconds*RATE))
    if sys.byteorder != "little":
        samples.byteswap()
    rails = sum(x in (-32768, 32767) for x in samples)
    proc = subprocess.run([binary, "-hide_banner", "-nostdin", "-i", str(target),
        "-af", "loudnorm=I=-18:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, timeout=120, check=True)
    metrics = json.loads(proc.stderr[proc.stderr.rfind("{"):proc.stderr.rfind("}")+1])
    lufs, peak = float(metrics["input_i"]), float(metrics["input_tp"])
    if not math.isfinite(lufs) or not math.isfinite(peak):
        raise ValueError("Unmeasurable actual output")
    headroom = "PASS" if peak <= -1.0 and rails == 0 else "FAIL"
    guard_measured = len(measurements) == 1 and measurements[0] is not None
    guard_exercised = guard_measured and measurements[0] > -1.2
    float_transport = len(transports) == 1 and transports[0]['bytes_per_sample'] == 4
    accepted = (headroom == "PASS" and float_transport and guard_measured and
        state["settings"].get("acestep_float_peak_revision") == music.ACESTEP_FLOAT_PEAK_REVISION == 2
        and (not a.require_guard or guard_exercised))
    dump(a.results / "single-acceptance.json", dict(
        status="PASS" if accepted else "FAIL", tested_sha=a.tested_sha, actual_inference="PASS",
        full_duration_single_adapter_call="PASS", calls=calls,
        duration_seconds=seconds, source_gain=a.gain, pcm=pcm,
        guard_required=a.require_guard, guard_input_peaks_dbtp=measurements,
        raw_transport=transports, float_transport="PASS" if float_transport else "FAIL",
        guard_exercised=guard_exercised, guard_revision=state["settings"].get("acestep_float_peak_revision"),
        pcm_rail_samples=rails, integrated_lufs=lufs, true_peak_dbtp=peak,
        candidate_headroom_criterion_dbtp=-1.0, headroom=headroom,
        output_sha256=sha(target), elapsed_seconds=elapsed, realtime_factor=elapsed/seconds,
        child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        manifest_sha256=manifest.manifest_sha256, model_revision=REVISION,
        source_revision=PIN, network_isolated=True, cancellation="NOT_RUN",
        listening="NOT_RUN", prompt_adherence="NOT_RUN", musical_continuity="NOT_RUN",
        windows_native="NOT_RUN", nvda="NOT_RUN", redistribution="NOT_RUN"))
    print("Actual single full-duration ACE-Step adapter call PASS; headroom " + headroom, flush=True)
    if not accepted:
        raise RuntimeError("Peak qualification failed or required attenuation not exercised; see preserved evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "root", "results", "work"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--parent-netns", required=True)
    parser.add_argument("--tested-sha", required=True)
    parser.add_argument("--seconds", type=int, choices=(61, 120), default=DEFAULT_SECONDS)
    parser.add_argument("--gain", type=float, default=.18)
    parser.add_argument("--require-guard", action="store_true")
    a = parser.parse_args()
    if not math.isfinite(a.gain) or not 0 <= a.gain <= 1:
        parser.error("--gain must be finite and between 0 and 1")
    for name in ("source_root", "root", "results", "work"):
        setattr(a, name, getattr(a, name).absolute())
    a.results.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(a.source_root / "src"))
    run(a)


if __name__ == "__main__":
    main()
