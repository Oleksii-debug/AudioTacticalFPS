#!/usr/bin/env python3
"""Real long-window ACE-Step CPU qualification using the reviewed short-run setup.

No audio or model is exported. Independent windows are not acoustic continuation.
The only mutable model is the disposable test copy; restore it before inference.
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

from acestep_turbo_inference_qualification import dump, sha, PIN, REVISION, PINNED

RATE = 48000
SECONDS = 61
CHUNK = 10
COUNT = 7
STOP_AFTER = 2


def pcm_summary(path, frames):
    with wave.open(str(path), "rb") as stream:
        if (stream.getnframes(), stream.getframerate(), stream.getnchannels(),
                stream.getsampwidth()) != (frames, RATE, 1, 2):
            raise ValueError("Unexpected PCM geometry: " + path.name)
        samples = array("h", stream.readframes(frames))
    if sys.byteorder != "little":
        samples.byteswap()
    if len(samples) != frames or not any(samples):
        raise ValueError("Short or digitally silent PCM: " + path.name)
    return dict(frames=frames, first=samples[0], last=samples[-1],
                sample_peak=max(abs(x) for x in samples),
                rms=math.sqrt(sum(x*x for x in samples)/frames))


def verify_prefix(work, count):
    state = json.loads((work / "state.json").read_text(encoding="utf-8"))
    if set(state["chunks"]) != {str(i) for i in range(count)}:
        raise ValueError("Unexpected accepted checkpoint set")
    result = []
    for i in range(count):
        frames = min(CHUNK, SECONDS-i*CHUNK)*RATE
        path = work / f"part-{i:08d}.wav"
        record = state["chunks"][str(i)]
        digest = sha(path)
        # ACE-Step receives no previous audio. Do not equate this with the
        # MusicGen parent-linked acoustic context contract.
        if (record["sha256"] != digest or record["frames"] != frames or
                record["parent_sha256"] is not None):
            raise ValueError("Unexpected ACE-Step checkpoint identity or parent")
        result.append(dict(number=i, sha256=digest, **pcm_summary(path, frames)))
    return result


def require_rejection(call, expected_type, message_fragment):
    try:
        call()
    except expected_type as exc:
        if message_fragment not in str(exc):
            raise
        return str(exc)
    raise RuntimeError("Unexpected acceptance: " + message_fragment)


def run(a):
    from carr_library.audio import music
    from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError

    if not a.parent_netns or os.readlink("/proc/self/ns/net") == a.parent_netns:
        raise RuntimeError("Distinct OS network namespace required")
    if os.environ.get("TORCH_FORCE_WEIGHTS_ONLY_LOAD") != "1":
        raise RuntimeError("Explicit safe Torch load policy required")
    a.work.mkdir()
    target = a.work / "long.wav"
    work = a.work / "long.music-work"
    manifest_path = a.root / "manifest.json"
    manifest = LocalModelManifest.load(manifest_path, engine="ace-step")
    if manifest.settings.get("chunk_seconds") != CHUNK:
        raise ValueError("Long test must use the reviewed ten-second windows")
    options = dict(duration=SECONDS, mood="dark", tempo=123, seed=77,
                   engine="ace-step", ffmpeg=str(Path(shutil.which("ffmpeg")).resolve()),
                   gain=.8, sample_rate=RATE, manifest=manifest,
                   max_output_bytes=8*1024**2,
                   description="Original instrumental brass, low strings and soft percussion, no vocals.")
    stopped = False

    def stop_status(message):
        nonlocal stopped
        print(message, flush=True)
        if message.startswith(f"Music chunk {STOP_AFTER} of {COUNT} verified;"):
            stopped = True

    start = time.monotonic()
    try:
        music.render_music(target, **options, cancelled=lambda: stopped,
                           on_status=stop_status)
    except InterruptedError:
        if not stopped or target.exists() or target.with_suffix(".music.json").exists():
            raise
    else:
        raise RuntimeError("Expected cancellation after accepted prefix")
    prefix_elapsed = time.monotonic() - start
    prefix = verify_prefix(work, STOP_AFTER)
    state_hash = sha(work / "state.json")
    dump(a.results / "long-prefix.json", dict(status="PASS", tested_sha=a.tested_sha,
        elapsed_seconds=prefix_elapsed, chunks=prefix, network_isolated=True))

    # Admission failures must not consume or discard accepted actual chunks.
    negative = {}
    for field, value in (("seed", 78), ("tempo", 124)):
        changed = dict(options, **{field: value})
        negative[field] = require_rejection(
            lambda: music.render_music(target, **changed), ValueError,
            "Existing music checkpoints belong to another score")
    changed = dict(options, max_output_bytes=100)
    negative["output_budget"] = require_rejection(
        lambda: music.render_music(target, **changed), ValueError, "output disk budget")
    # Change one byte of the disposable, pinned serialized tensor. Do not
    # deserialize it. The exact manifest must reject it even on resume.
    rel = "acestep-v15-turbo/silence_latent.pt"
    tensor = a.root / "checkpoints" / rel
    if sha(tensor) != PINNED[rel]:
        raise ValueError("Unexpected initial tensor identity")
    with tensor.open("r+b") as f:
        original = f.read(1)
        if len(original) != 1:
            raise ValueError("Empty tensor")
        try:
            f.seek(0)
            f.write(bytes([original[0] ^ 1]))
            f.flush()
            os.fsync(f.fileno())
            negative["weight_mutation"] = require_rejection(
                lambda: music.render_music(target, **options), ModelManifestError,
                "Checksum mismatch for local asset: checkpoints/" + rel)
        finally:
            f.seek(0)
            f.write(original)
            f.flush()
            os.fsync(f.fileno())
    if sha(tensor) != PINNED[rel]:
        raise ValueError("Disposable tensor restoration failed")
    if (sha(work / "state.json") != state_hash or verify_prefix(work, STOP_AFTER) != prefix
            or target.exists() or target.with_suffix(".music.json").exists()):
        raise ValueError("Rejected requests changed actual accepted state")
    dump(a.results / "long-negative.json", dict(status="PASS", checks=negative,
        tensor_restored=True, prefix_unchanged=True))

    options["manifest"] = LocalModelManifest.load(manifest_path, engine="ace-step")
    start = time.monotonic()
    result = music.render_music(target, **options, on_status=lambda s: print(s, flush=True))
    resume_elapsed = time.monotonic() - start
    chunks = verify_prefix(work, COUNT)
    p = result["provenance"]
    if (chunks[:STOP_AFTER] != prefix or p["chunks"] != COUNT
            or p["reused_chunks"] != STOP_AFTER or p["engine"] != "ace-step"
            or p["frames"] != SECONDS*RATE or "independent" not in p["assembly"]):
        raise ValueError("Actual resumed output differs from accepted contract")
    pcm = pcm_summary(target, SECONDS*RATE)
    final_digest = sha(target)
    if final_digest != p["sha256"]:
        raise ValueError("Published PCM hash mismatch")
    proc = subprocess.run([options["ffmpeg"], "-hide_banner", "-nostdin",
        "-i", str(target), "-af", "loudnorm=I=-18:TP=-1:LRA=11:print_format=json",
        "-f", "null", "-"], capture_output=True, text=True, timeout=120, check=True)
    metrics = json.loads(proc.stderr[proc.stderr.rfind("{"):proc.stderr.rfind("}")+1])
    lufs, peak = float(metrics["input_i"]), float(metrics["input_tp"])
    if not math.isfinite(lufs) or not math.isfinite(peak):
        raise ValueError("Unmeasurable actual output")
    joins = [abs(chunks[i]["last"]-chunks[i+1]["first"]) for i in range(COUNT-1)]
    dump(a.results / "long-acceptance.json", dict(status="PASS", tested_sha=a.tested_sha,
        actual_inference="PASS", independent_window_assembly="PASS",
        cancellation="PASS", resume="PASS", rejected_requests=negative,
        duration_seconds=SECONDS, windows=COUNT, reused_windows=STOP_AFTER,
        chunks=chunks, final_sha256=final_digest, pcm=pcm,
        join_sample_deltas=joins, integrated_lufs=lufs, true_peak_dbtp=peak,
        elapsed_prefix_seconds=prefix_elapsed, elapsed_resume_seconds=resume_elapsed,
        realtime_factor_excluding_negative_probes=(prefix_elapsed+resume_elapsed)/SECONDS,
        child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        manifest_sha256=options["manifest"].manifest_sha256, model_revision=REVISION,
        source_revision=PIN, network_isolated=True,
        continuous_neural_composition="NOT_RUN", neural_continuity="NOT_RUN",
        listening="NOT_RUN", windows_native="NOT_RUN", nvda="NOT_RUN",
        redistribution="NOT_RUN"))
    print("Actual long independent ACE-Step window assembly PASS", flush=True)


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
