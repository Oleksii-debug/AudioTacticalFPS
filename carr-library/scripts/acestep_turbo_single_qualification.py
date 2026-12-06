#!/usr/bin/env python3
"""Qualify one full 61-second ACE-Step request using the existing adapter.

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
SECONDS = 61
WINDOW = 61


def run(a):
    from carr_library.audio import music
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
    data["settings"]["chunk_seconds"] = WINDOW
    data["settings"]["timeout_seconds"] = 3600
    dump(manifest_path, data)
    manifest = LocalModelManifest.load(manifest_path, engine="ace-step")
    music._verify_music_manifest(manifest, lambda: False)
    music._music_profile(manifest, "ace-step")
    dump(a.results / "single-profile.json", dict(
        original_manifest_sha256=original.manifest_sha256,
        tested_manifest_sha256=manifest.manifest_sha256, seconds=SECONDS,
        window_seconds=WINDOW, gain=.18, seed=77, tempo=123))
    target = a.work / "single.wav"
    binary = str(Path(shutil.which("ffmpeg")).resolve())
    calls = []
    actual = music._render_acestep_chunk

    def observe(*args, **kwargs):
        calls.append(dict(frames=kwargs["frame_count"], rate=kwargs["sample_rate"],
                          seed=kwargs["seed"]))
        return actual(*args, **kwargs)

    # Count the actual production boundary invocations; do not mock inference.
    music._render_acestep_chunk = observe
    start = time.monotonic()
    try:
        result = music.render_music(target, duration=SECONDS, mood="dark", tempo=123,
            seed=77, engine="ace-step", ffmpeg=binary, gain=.18, sample_rate=RATE,
            manifest=manifest, max_output_bytes=8*1024**2,
            description="Original instrumental brass, low strings and soft percussion, no vocals.",
            on_status=lambda s: print(s, flush=True))
    finally:
        music._render_acestep_chunk = actual
    elapsed = time.monotonic() - start
    if calls != [dict(frames=SECONDS*RATE, rate=RATE, seed=77)]:
        raise ValueError("Expected exactly one full-duration production adapter call")
    provenance = result["provenance"]
    state = json.loads((a.work / "single.music-work" / "state.json").read_text(encoding="utf-8"))
    part = a.work / "single.music-work" / "part-00000000.wav"
    if (set(state["chunks"]) != {"0"} or provenance["chunks"] != 1
            or provenance["reused_chunks"] != 0 or provenance["frames"] != SECONDS*RATE
            or provenance["engine"] != "ace-step" or provenance["sha256"] != sha(target)
            or state["chunks"]["0"]["sha256"] != sha(part)
            or state["chunks"]["0"]["frames"] != SECONDS*RATE
            or state["chunks"]["0"]["parent_sha256"] is not None):
        raise ValueError("Single-window checkpoint or output identity differs")
    pcm = pcm_summary(target, SECONDS*RATE)
    with wave.open(str(target), "rb") as stream:
        samples = array("h", stream.readframes(SECONDS*RATE))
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
    dump(a.results / "single-acceptance.json", dict(
        status="PASS", tested_sha=a.tested_sha, actual_inference="PASS",
        full_duration_single_adapter_call="PASS", calls=calls,
        duration_seconds=SECONDS, source_gain=.18, pcm=pcm,
        pcm_rail_samples=rails, integrated_lufs=lufs, true_peak_dbtp=peak,
        candidate_headroom_criterion_dbtp=-1.0, headroom=headroom,
        output_sha256=sha(target), elapsed_seconds=elapsed, realtime_factor=elapsed/SECONDS,
        child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        manifest_sha256=manifest.manifest_sha256, model_revision=REVISION,
        source_revision=PIN, network_isolated=True, cancellation="NOT_RUN",
        listening="NOT_RUN", prompt_adherence="NOT_RUN", musical_continuity="NOT_RUN",
        windows_native="NOT_RUN", nvda="NOT_RUN", redistribution="NOT_RUN"))
    print("Actual single full-duration ACE-Step adapter call PASS; headroom " + headroom, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "root", "results", "work"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--parent-netns", required=True)
    parser.add_argument("--tested-sha", required=True)
    a = parser.parse_args()
    for name in ("source_root", "root", "results", "work"):
        setattr(a, name, getattr(a, name).absolute())
    a.results.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(a.source_root / "src"))
    run(a)


if __name__ == "__main__":
    main()
