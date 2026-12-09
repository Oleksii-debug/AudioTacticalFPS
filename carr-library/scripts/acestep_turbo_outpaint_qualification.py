#!/usr/bin/env python3
"""Real bounded multi-window ACE-Step outpainting CPU qualification using the reviewed setup.

No audio or model is exported. Parent-context inference is not a listening verdict.
The only mutable model is the disposable test copy; restore it before inference.
"""
import argparse
from array import array
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import wave

from acestep_turbo_inference_qualification import dump, sha, PIN, REVISION, PINNED
from acestep_seam_metrics import measure_joins

RATE = 48000
CHUNK = 10


def window_plan(windows, stop_after, second_stop_after=None):
    if type(windows) is not int or not 2 <= windows <= 12:
        raise ValueError("Expected 2 to 12 qualification windows")
    if type(stop_after) is not int or not 1 <= stop_after < windows:
        raise ValueError("Cancellation must leave at least one window to resume")
    if second_stop_after is not None and (type(second_stop_after) is not int
            or not stop_after < second_stop_after < windows):
        raise ValueError("Second cancellation must follow the first and leave a window to resume")
    return windows * CHUNK, windows, stop_after


def qualification_output_budget(seconds):
    # FFmpeg WAV with -rf64 auto contains JUNK/ds64 and metadata chunks.
    # The 44-byte minimum is not a sufficient bound on the actual container.
    # Keep a small explicit allowance; production still checks actual bytes.
    return max(8 * 1024**2, seconds * RATE * 2 + 4096)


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


def verify_prefix(work, count, seconds):
    state = json.loads((work / "state.json").read_text(encoding="utf-8"))
    if set(state["chunks"]) != {str(i) for i in range(count)}:
        raise ValueError("Unexpected accepted checkpoint set")
    if state['settings'].get('acestep_outpaint_revision') != 1:
        raise ValueError('Missing outpainting recipe revision')
    result = []
    parent_digest = None
    for i in range(count):
        frames = min(CHUNK, seconds-i*CHUNK)*RATE
        path = work / f"part-{i:08d}.wav"
        record = state["chunks"][str(i)]
        digest = sha(path)
        if (record['sha256'] != digest or record['frames'] != frames or
                record['parent_sha256'] != parent_digest):
            raise ValueError('Unexpected ACE-Step checkpoint identity or parent')
        result.append(dict(number=i, sha256=digest, parent_sha256=parent_digest,
                           **pcm_summary(path, frames)))
        parent_digest = digest
    return result


def require_rejection(call, expected_type, message_fragment):
    try:
        call()
    except expected_type as exc:
        if message_fragment not in str(exc):
            raise
        return str(exc)
    raise RuntimeError("Unexpected acceptance: " + message_fragment)


def network_boundary(a):
    if os.environ.get("TORCH_FORCE_WEIGHTS_ONLY_LOAD") != "1":
        raise RuntimeError("Explicit safe Torch load policy required")
    if sys.platform == "win32":
        if a.parent_netns or not a.blocked_ip or Path(sys.prefix).resolve() != a.root.resolve():
            raise RuntimeError("Native Windows isolated venv and scoped outbound block required")
        if any(os.environ.get(key) != "1" for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE")):
            raise RuntimeError("Explicit Windows offline policy required")
        from acestep_windows_qualification import require_blocked
        return dict(network_isolated=False, network_scope="windows-scoped-program-block",
                    scoped_outbound_block_probe=require_blocked(a.blocked_ip))
    if sys.platform != "linux" or a.blocked_ip or not a.parent_netns or os.readlink("/proc/self/ns/net") == a.parent_netns:
        raise RuntimeError("Distinct OS network namespace required")
    return dict(network_isolated=True, network_scope="linux-distinct-network-namespace")


def run(a):
    network = network_boundary(a)
    renderer = render
    stage = getattr(a, "multi_scene_stage", None)
    if stage is not None:
        from acestep_multiscene_qualification import render_multiscene
        renderer = render_multiscene
    if sys.platform == "win32":
        from acestep_windows_qualification import TreeRSS, require_blocked
        with TreeRSS() as memory:
            result = renderer(a, network)
        result["sampled_process_tree_memory"] = memory.receipt()
        result["post_render_outbound_block_probe"] = require_blocked(a.blocked_ip)
        result["child_peak_rss_kib"] = None
        result["windows_native"] = "PASS"
    else:
        import resource
        result = renderer(a, network)
        result["child_peak_rss_kib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    if stage is None:
        dump(a.results / "long-acceptance.json", result)
        print(f"Actual {result['windows']}-window parent-context ACE-Step inference and resume PASS", flush=True)
    else:
        destination = a.results / f"multiscene-{stage}.json"
        if destination.exists():
            raise FileExistsError(destination)
        dump(destination, result)
        print(f"Three-scene ACE-Step {stage}: {result['status']}", flush=True)


def render(a, network):
    from carr_library.audio import music
    from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
    seconds, count, stop_after = window_plan(a.windows, a.stop_after, a.second_stop_after)
    initial_stop_after = stop_after
    a.work.mkdir()
    target = a.work / "long.wav"
    work = a.work / "long.music-work"
    manifest_path = a.root / "manifest.json"
    original_manifest_sha = sha(manifest_path)
    profile = json.loads(manifest_path.read_text(encoding="utf-8"))
    if profile["settings"].get("continuation_mode", "independent") != "independent":
        raise ValueError("Expected disposable independent base profile")
    profile["settings"]["continuation_mode"] = "right-outpaint-v1"
    dump(manifest_path, profile)
    manifest = LocalModelManifest.load(manifest_path, engine="ace-step")
    music._verify_music_manifest(manifest, lambda: False)
    music._music_profile(manifest, "ace-step")
    dump(a.results / "outpaint-profile.json", dict(
        status="PASS", original_manifest_sha256=original_manifest_sha,
        outpaint_manifest_sha256=manifest.manifest_sha256, tested_sha=a.tested_sha,
        continuation_mode="right-outpaint-v1", rights="test-only"))
    if manifest.settings.get("chunk_seconds") != CHUNK:
        raise ValueError("Long test must use the reviewed ten-second windows")
    options = dict(duration=seconds, mood="dark", tempo=123, seed=77,
                   engine="ace-step", ffmpeg=str(Path(os.environ["CARR_FFMPEG"] if sys.platform == "win32" else shutil.which("ffmpeg")).resolve(strict=True)),
                   gain=.8, sample_rate=RATE, manifest=manifest,
                   max_output_bytes=qualification_output_budget(seconds),
                   description="Original instrumental brass, low strings and soft percussion, no vocals.")
    stopped = False

    def stop_status(message):
        nonlocal stopped
        print(message, flush=True)
        if message.startswith(f"Music chunk {stop_after} of {count} verified;"):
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
    prefix = verify_prefix(work, stop_after, seconds)
    state_hash = sha(work / "state.json")
    dump(a.results / "long-prefix.json", dict(status="PASS", tested_sha=a.tested_sha,
        elapsed_seconds=prefix_elapsed, chunks=prefix, **network))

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
    if (sha(work / "state.json") != state_hash or verify_prefix(work, stop_after, seconds) != prefix
            or target.exists() or target.with_suffix(".music.json").exists()):
        raise ValueError("Rejected requests changed actual accepted state")
    dump(a.results / "long-negative.json", dict(status="PASS", checks=negative,
        tensor_restored=True, prefix_unchanged=True))

    options["manifest"] = LocalModelManifest.load(manifest_path, engine="ace-step")
    def admission(prefix_count):
        credit, admitted = music.neural_resume_admission(
            target, engine="ace-step", manifest=options["manifest"], duration=seconds,
            mood=options["mood"], tempo=options["tempo"], seed=options["seed"],
            gain=options["gain"], description=options["description"])
        if credit != prefix_count * CHUNK * RATE * 2 or len(admitted) != prefix_count:
            raise ValueError("Incorrect actual resume credit")
        return admitted

    admitted = admission(stop_after)
    second_elapsed = 0.0
    if a.second_stop_after is not None:
        stop_after = a.second_stop_after
        stopped = False
        start = time.monotonic()
        try:
            music.render_music(target, **options, resume_chunks=admitted,
                               cancelled=lambda: stopped, on_status=stop_status)
        except InterruptedError:
            if not stopped or target.exists() or target.with_suffix(".music.json").exists():
                raise
        else:
            raise RuntimeError("Expected second cancellation after accepted prefix")
        second_elapsed = time.monotonic() - start
        second_prefix = verify_prefix(work, stop_after, seconds)
        if second_prefix[:initial_stop_after] != prefix:
            raise ValueError("Second cancellation changed the first accepted prefix")
        dump(a.results / "long-second-prefix.json", dict(
            status="PASS", tested_sha=a.tested_sha, elapsed_seconds=second_elapsed,
            initial_reused_windows=initial_stop_after, chunks=second_prefix,
            prefix_unchanged=True, **network))
        prefix = second_prefix
        # Re-open the exact profile before the second independent admission.
        options["manifest"] = LocalModelManifest.load(manifest_path, engine="ace-step")
        admitted = admission(stop_after)

    start = time.monotonic()
    result = music.render_music(target, **options, resume_chunks=admitted,
                                on_status=lambda s: print(s, flush=True))
    resume_elapsed = second_elapsed + time.monotonic() - start
    chunks = verify_prefix(work, count, seconds)
    p = result["provenance"]
    if (chunks[:stop_after] != prefix or p["chunks"] != count
            or p["reused_chunks"] != stop_after or p["engine"] != "ace-step"
            or p["frames"] != seconds*RATE or "right-outpainting" not in p["assembly"]):
        raise ValueError("Actual resumed output differs from accepted contract")
    pcm = pcm_summary(target, seconds*RATE)
    # Final assembly may legitimately receive uniform true-peak attenuation;
    # the accepted checkpoint bytes must remain untouched in both cases.
    guard = p.get("assembly_peak_guard")
    factor = 1.0 if guard is None else guard["gain_factor"]
    if guard is not None and (not 0 < factor < 1 or guard["output_dbtp"] > -1.0):
        raise ValueError("Invalid assembly guard receipt")
    max_pcm_error = 0.0
    with wave.open(str(target), "rb") as final:
        for i in range(count):
            with wave.open(str(work / f"part-{i:08d}.wav"), "rb") as part:
                while block := part.readframes(32768):
                    actual = final.readframes(len(block)//2)
                    if len(actual) != len(block):
                        raise ValueError("Truncated published PCM")
                    if guard is None:
                        if actual != block:
                            raise ValueError("Unguarded PCM differs from accepted parts")
                    else:
                        before, after = array("h", block), array("h", actual)
                        if sys.byteorder != "little":
                            before.byteswap()
                            after.byteswap()
                        max_pcm_error = max(max_pcm_error,
                            max(abs(y - x * factor) for x, y in zip(before, after)))
                        if max_pcm_error > 1.0:
                            raise ValueError("Published PCM differs from uniformly guarded parts")
        if final.readframes(1):
            raise ValueError("Unexpected trailing published PCM")
    final_join_diagnostics = measure_joins(target, rate=RATE, chunk_frames=CHUNK*RATE, count=count)
    final_digest = sha(target)
    if final_digest != p["sha256"]:
        raise ValueError("Published PCM hash mismatch")
    proc = subprocess.run([options["ffmpeg"], "-hide_banner", "-nostdin",
        "-i", str(target), "-af", "loudnorm=I=-18:TP=-1:LRA=11:print_format=json",
        "-f", "null", "-"], capture_output=True, text=True, timeout=120, check=True)
    metrics = json.loads(proc.stderr[proc.stderr.rfind("{"):proc.stderr.rfind("}")+1])
    lufs, peak = float(metrics["input_i"]), float(metrics["input_tp"])
    if not math.isfinite(lufs) or not math.isfinite(peak) or peak > -1.0:
        raise ValueError("Unmeasurable actual output")
    joins = [abs(chunks[i]["last"]-chunks[i+1]["first"]) for i in range(count-1)]
    return dict(status="PASS", tested_sha=a.tested_sha,
        actual_inference="PASS", parent_context_outpainting="PASS",
        verified_pcm_assembly="PASS", assembly_peak_guard=guard,
        maximum_pcm_quantization_error=max_pcm_error,
        cancellation="PASS", resume="PASS", rejected_requests=negative,
        duration_seconds=seconds, windows=count, reused_windows=stop_after,
        initial_reused_windows=initial_stop_after,
        cancellation_boundaries=([initial_stop_after, stop_after] if a.second_stop_after is not None
                                 else [initial_stop_after]),
        elapsed_second_prefix_seconds=second_elapsed,
        chunks=chunks, final_sha256=final_digest, pcm=pcm,
        join_sample_deltas=joins, join_sample_deltas_scope="pre-guard accepted checkpoint PCM",
        final_join_diagnostics=final_join_diagnostics, integrated_lufs=lufs, true_peak_dbtp=peak,
        elapsed_prefix_seconds=prefix_elapsed, elapsed_resume_seconds=resume_elapsed,
        realtime_factor_excluding_negative_probes=(prefix_elapsed+resume_elapsed)/seconds,
        manifest_sha256=options["manifest"].manifest_sha256, model_revision=REVISION,
        source_revision=PIN, **network,
        continuous_neural_composition="NOT_RUN", neural_continuity="NOT_RUN",
        listening="NOT_RUN", windows_native="NOT_RUN", nvda="NOT_RUN",
        redistribution="NOT_RUN")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "root", "results", "work"):
        parser.add_argument("--"+name, type=Path, required=True)
    network = parser.add_mutually_exclusive_group(required=True)
    network.add_argument("--parent-netns")
    network.add_argument("--blocked-ip")
    parser.add_argument("--tested-sha", required=True)
    parser.add_argument("--windows", type=int, default=2)
    parser.add_argument("--stop-after", type=int, default=1)
    parser.add_argument("--second-stop-after", type=int)
    parser.add_argument("--multi-scene-stage", choices=("first-stop", "second-stop", "complete", "verify"))
    a = parser.parse_args()
    try:
        window_plan(a.windows, a.stop_after, a.second_stop_after)
    except ValueError as exc:
        parser.error(str(exc))
    for name in ("source_root", "root", "results", "work"):
        setattr(a, name, getattr(a, name).absolute())
    a.results.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(a.source_root / "src"))
    run(a)


if __name__ == "__main__":
    main()
