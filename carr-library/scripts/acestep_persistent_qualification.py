#!/usr/bin/env python3
"""Opt-in, persistent multi-hour ACE-Step test on an approved local runtime.

No downloads, audio uploads, model mutations or distribution approval. Each
invocation uses the ordinary renderer and its verified checkpoint admission.
The bounded 2–12-window diagnostic remains a separate test.
"""
import argparse
from array import array
from contextlib import nullcontext
import hashlib
from importlib import metadata
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
import wave

sys.dont_write_bytecode = True
from acestep_turbo_inference_qualification import PIN, PINNED, REPO, REVISION
from acestep_turbo_outpaint_qualification import (
    CHUNK, RATE, network_boundary, qualification_output_budget, verify_prefix,
)
from acestep_seam_metrics import measure_joins
from acestep_dependency_lock import inventory, verify

DESCRIPTION = "Original instrumental brass, low strings and soft percussion, no vocals."
NOTICE = "Disposable synthetic evaluation only; no redistribution approval."


def long_plan(windows, stop_after):
    # 2–4 hours, fixed 10-second windows, ordinary PCM16 WAV (< 4 GiB).
    if type(windows) is not int or not 720 <= windows <= 1440:
        raise ValueError("Choose 720–1440 ten-second windows (2–4 hours)")
    if stop_after is not None and (type(stop_after) is not int or not 1 <= stop_after < windows):
        raise ValueError("A controlled Stop must leave at least one window")
    return windows * CHUNK


def chain_identity(rows):
    return hashlib.sha256(json.dumps(
        [[r["sha256"], r["parent_sha256"], r["frames"]] for r in rows],
        separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def validate_stop(receipt, rows, plan_digest):
    n = receipt.get("count")
    if (receipt.get("status") != "CONTROLLED_STOP" or type(n) is not int
            or not 0 < n <= len(rows) or receipt.get("plan_sha256") != plan_digest
            or receipt.get("prefix_sha256") != chain_identity(rows[:n])
            or not isinstance(receipt.get("invocation"), str)):
        raise ValueError("Earlier controlled-Stop receipt differs from the accepted prefix")
    return n


def streaming_pcm_audit(target, checkpoint, *, count, chunk_frames, rate, guard=None):
    """Compare every final PCM sample with accepted chunks, bounded memory."""
    factor = 1.0 if guard is None else guard["gain_factor"]
    if guard is not None and (not math.isfinite(factor) or not 0 < factor < 1
            or not math.isfinite(guard["output_dbtp"]) or guard["output_dbtp"] > -1.0):
        raise ValueError("Invalid assembly peak-guard receipt")
    frames = count * chunk_frames
    total, squares, peak, max_error = 0, 0, 0, 0.0
    with wave.open(str(target), "rb") as final:
        if (final.getnframes(), final.getframerate(), final.getnchannels(),
                final.getsampwidth()) != (frames, rate, 1, 2):
            raise ValueError("Unexpected final PCM geometry")
        for i in range(count):
            with wave.open(str(checkpoint / f"part-{i:08d}.wav"), "rb") as part:
                if (part.getnframes(), part.getframerate(), part.getnchannels(),
                        part.getsampwidth()) != (chunk_frames, rate, 1, 2):
                    raise ValueError("Unexpected checkpoint PCM geometry")
                remaining = chunk_frames
                while remaining:
                    n = min(32768, remaining)
                    before, after = part.readframes(n), final.readframes(n)
                    if len(before) != 2*n or len(after) != 2*n:
                        raise ValueError("Truncated PCM")
                    if guard is None and before != after:
                        raise ValueError("Published PCM differs from accepted parts")
                    samples = array("h", after)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    if guard is not None:
                        original = array("h", before)
                        if sys.byteorder != "little":
                            original.byteswap()
                        max_error = max(max_error, max(abs(y-x*factor) for x,y in zip(original,samples)))
                        if max_error > 1:
                            raise ValueError("Published PCM differs from guarded parts")
                    squares += sum(x*x for x in samples)
                    peak = max(peak, max(abs(x) for x in samples))
                    total += n
                    remaining -= n
                if part.readframes(1):
                    raise ValueError("Trailing checkpoint PCM")
        if final.readframes(1) or total != frames or not peak:
            raise ValueError("Trailing, short or digitally silent final PCM")
    return dict(frames=total, rms=math.sqrt(squares/total), sample_peak=peak,
                maximum_pcm_quantization_error=max_error)


def require_source(root, expected):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    if git("rev-parse", "HEAD") != expected or git(
            "status", "--porcelain", "--untracked-files=all", "--", "src", "scripts"):
        raise ValueError("Require exact clean product source and qualification scripts")


def require_profile(m):
    if (m.model_id != REPO or m.revision != REVISION or m.license != "MIT"
            or not m.personal_noncommercial or not m.trusted_weights or not m.license_accepted
            or m.settings.get("source_revision") != PIN
            or m.settings.get("continuation_mode") != "right-outpaint-v1"
            or m.settings.get("chunk_seconds") != CHUNK
            or m.settings.get("output_rights_notice") != NOTICE
            or any(dict(m.files).get("checkpoints/"+name) != digest for name,digest in PINNED.items())):
        raise ValueError("Require the exact reviewed test-only outpainting profile")


def runtime_dependency_identity(root):
    """Check the live CPU package inventory, not a stale preparation receipt."""
    platform = {"linux": "linux", "win32": "windows"}.get(sys.platform)
    if platform is None:
        raise ValueError("No reviewed persistent CPU dependency lock for this platform")
    root = Path(root).resolve()
    rows = []
    for dist in metadata.distributions():
        if not Path(dist.locate_file("")).resolve().is_relative_to(root):
            raise ValueError("Dependency metadata is outside the reviewed runtime")
        rows.append(dict(name=dist.metadata["Name"], version=dist.version))
    count = verify(platform, rows)
    canonical = json.dumps(inventory(rows), sort_keys=True, separators=(",", ":"),
                           allow_nan=False).encode("utf-8")
    return dict(platform=platform, count=count, sha256=hashlib.sha256(canonical).hexdigest(),
                python=sys.version.split()[0])


def stage(a, network, invocation, memory=None):
    from carr_library.audio import music
    from carr_library.audio.jobs import atomic_json, regular_file
    from carr_library.audio.model_manifest import LocalModelManifest, digest_file, local_path, read_json
    seconds = long_plan(a.windows, a.stop_after)
    root, work, source = map(local_path, (a.root, a.work, a.source_root))
    for left,right in ((work,root),(work,source),(root,source)):
        if left.is_relative_to(right) or right.is_relative_to(left):
            raise ValueError("Separate local runtime, source and qualification directories")
    require_source(source, a.tested_sha)
    dependencies = runtime_dependency_identity(root)
    m = LocalModelManifest.load(root/"manifest.json", engine="ace-step")
    require_profile(m)
    binary = local_path(a.ffmpeg)
    binary_sha = digest_file(binary)
    opts = dict(duration=seconds, mood="dark", tempo=123, seed=77, gain=.8,
                description=DESCRIPTION)
    plan = dict(schema=2, tested_sha=a.tested_sha, model=m.cache_identity(),
                source_revision=PIN, dependency_lock=dependencies,
                ffmpeg_sha256=binary_sha, windows=a.windows, **opts)
    plan_file, target = work/"plan.json", work/"long.wav"
    checkpoint = work/"long.music-work"
    dest = work/(f"stop-{a.stop_after:08d}.json" if a.stop_after is not None else "final-acceptance.json")
    with music._audio_cue_lock(work/"qualification.wav"):
        if dest.exists():
            raise FileExistsError(dest)
        if plan_file.exists():
            if read_json(plan_file) != plan:
                raise ValueError("Persistent qualification plan changed; use a different directory")
        else:
            if any(p.name != "qualification.wav.music.lock" for p in work.iterdir()):
                raise ValueError("Require an empty initial qualification directory")
            if a.stop_after is None:
                raise ValueError("First invocation must schedule a controlled Stop")
            atomic_json(plan_file, plan)
        plan_digest = digest_file(plan_file)
        music._verify_music_manifest(m, lambda: False)
        music._music_profile(m, "ace-step")
        metadata = target.with_suffix(".music.json")
        already_published = target.exists()
        if already_published:
            if a.stop_after is not None:
                raise ValueError("Published output is immutable; only final audit is possible")
            admitted = ()
            rows = verify_prefix(checkpoint, a.windows, seconds)
        else:
            credit, admitted = music.neural_resume_admission(target, engine="ace-step", manifest=m, **opts)
            if credit != len(admitted)*CHUNK*RATE*2:
                raise ValueError("Unexpected verified resume credit")
            rows = verify_prefix(checkpoint, len(admitted), seconds) if (checkpoint/"state.json").exists() else []
            if [(r["number"],r["sha256"]) for r in rows] != list(admitted):
                raise ValueError("Checkpoint bytes differ from admitted prefix")
        stops = []
        for p in sorted(work.glob("stop-*.json")):
            if regular_file(p).st_nlink != 1:
                raise ValueError("Linked qualification receipt")
            stops.append(validate_stop(read_json(p), rows, plan_digest))
        if a.stop_after is None and not stops:
            raise ValueError("Final qualification requires a previous controlled-Stop receipt")
        if a.stop_after is not None and a.stop_after <= len(rows):
            raise ValueError("Next controlled Stop must advance beyond the admitted prefix")
        old_count, old_chain = len(rows), chain_identity(rows)
        start = time.monotonic()
        stopped = False

        def status(message):
            nonlocal stopped
            print(message, flush=True)
            if a.stop_after is not None and message.startswith(
                    f"Music chunk {a.stop_after} of {a.windows} verified;"):
                stopped = True

        if not already_published:
            try:
                result = music.render_music(target, engine="ace-step", manifest=m, ffmpeg=str(binary),
                    sample_rate=RATE, max_output_bytes=qualification_output_budget(seconds),
                    resume_chunks=admitted, cancelled=lambda: stopped, on_status=status, **opts)
            except InterruptedError:
                if not stopped or target.exists() or metadata.exists():
                    raise
                new = verify_prefix(checkpoint, a.stop_after, seconds)
                if chain_identity(new[:old_count]) != old_chain:
                    raise ValueError("Controlled Stop changed admitted prefix")
                receipt = dict(status="CONTROLLED_STOP", count=len(new), prefix_sha256=chain_identity(new),
                    reused_windows=old_count, elapsed_seconds=time.monotonic()-start)
            else:
                if a.stop_after is not None:
                    raise RuntimeError("Renderer did not honor controlled Stop")
                provenance = result["provenance"]
        else:
            provenance = read_json(metadata)
        if a.stop_after is None:
            final = verify_prefix(checkpoint, a.windows, seconds)
            if (chain_identity(final[:old_count]) != old_chain or provenance["engine"] != "ace-step"
                    or provenance["model"] != m.cache_identity()
                    or provenance["chunks"] != a.windows or provenance["frames"] != seconds*RATE
                    or provenance["reused_chunks"] < max(stops)
                    or "right-outpainting" not in provenance["assembly"]):
                raise ValueError("Final output differs from accepted neural continuation")
            state = read_json(checkpoint/"state.json", max_bytes=16*1024**2)
            settings = state["settings"]
            expected_settings = dict(engine="ace-step", frames=seconds*RATE, sample_rate=RATE,
                mood=opts["mood"], tempo=opts["tempo"], seed=opts["seed"], gain=opts["gain"],
                model=m.cache_identity(), ffmpeg_sha256=binary_sha, description=DESCRIPTION,
                acestep_outpaint_revision=1)
            if (any(settings.get(k) != v for k,v in expected_settings.items())
                    or state["settings_sha256"] != provenance["settings_sha256"]
                    or hashlib.sha256(json.dumps(settings, sort_keys=True, separators=(",", ":"),
                            allow_nan=False).encode("utf-8")).hexdigest() != state["settings_sha256"]
                    or (not already_published and provenance["reused_chunks"] != old_count)):
                raise ValueError("Final score or resume identity differs from persistent plan")
            state_hash = digest_file(checkpoint/"state.json")
            final_hash = digest_file(target)
            if final_hash != provenance["sha256"]:
                raise ValueError("Published WAV digest differs from provenance")
            pcm = streaming_pcm_audit(target, checkpoint, count=a.windows, chunk_frames=CHUNK*RATE,
                                      rate=RATE, guard=provenance.get("assembly_peak_guard"))
            joins = measure_joins(target, rate=RATE, chunk_frames=CHUNK*RATE, count=a.windows)
            proc = subprocess.run([str(binary), "-hide_banner", "-nostdin", "-i", str(target),
                "-af", "loudnorm=I=-18:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
                capture_output=True, text=True, timeout=max(120,seconds*2), check=True)
            metrics = json.loads(proc.stderr[proc.stderr.rfind("{"):proc.stderr.rfind("}")+1])
            lufs, peak = float(metrics["input_i"]), float(metrics["input_tp"])
            if not math.isfinite(lufs) or not math.isfinite(peak) or peak > -1:
                raise ValueError("Unmeasurable actual output or excessive true peak")
            if (digest_file(target) != final_hash or digest_file(checkpoint/"state.json") != state_hash
                    or chain_identity(verify_prefix(checkpoint,a.windows,seconds)) != chain_identity(final)):
                raise ValueError("Published WAV or checkpoint chain changed during audit")
            receipt = dict(status="ACTUAL_MULTI_HOUR_PCM_PASS", duration_seconds=seconds,
                windows=a.windows, controlled_stop_boundaries=stops, prefix_sha256=chain_identity(final),
                final_sha256=final_hash, pcm=pcm, joins=joins, integrated_lufs=lufs, true_peak_dbtp=peak,
                reused_windows=provenance["reused_chunks"], audit_only=already_published,
                elapsed_seconds=time.monotonic()-start, listening="NOT_RUN",
                musical_continuity="NOT_RUN", nvda="NOT_RUN", redistribution="NOT_RUN")
        require_source(source, a.tested_sha)
        if runtime_dependency_identity(root) != dependencies:
            raise ValueError("Live runtime dependency identity changed")
        if digest_file(binary) != binary_sha or digest_file(plan_file) != plan_digest:
            raise ValueError("Qualification identity changed")
        music._verify_music_manifest(m, lambda: False)
        # Recheck the network boundary before publishing any success receipt.
        network_boundary(a)
        receipt.update(plan_sha256=plan_digest, tested_sha=a.tested_sha,
                       dependency_lock=dependencies, invocation=invocation, **network)
        if sys.platform == "win32":
            from acestep_windows_qualification import require_blocked
            receipt["post_render_outbound_block_probe"] = require_blocked(a.blocked_ip)
            receipt["sampled_process_tree_memory"] = memory.receipt()
        else:
            import resource
            receipt["child_peak_rss_kib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        if dest.exists():
            raise FileExistsError(dest)
        atomic_json(dest, receipt)
        print(receipt["status"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root","root","work","ffmpeg"):
        parser.add_argument("--"+name, type=Path, required=True)
    net = parser.add_mutually_exclusive_group(required=True)
    net.add_argument("--parent-netns")
    net.add_argument("--blocked-ip")
    parser.add_argument("--tested-sha", required=True)
    parser.add_argument("--windows", type=int, required=True)
    parser.add_argument("--stop-after", type=int)
    a = parser.parse_args()
    long_plan(a.windows,a.stop_after)
    if Path(sys.prefix).resolve() != a.root.resolve():
        raise ValueError("Run using the exact reviewed isolated Python runtime")
    if any(os.environ.get(k) != "1" for k in ("HF_HUB_OFFLINE","TRANSFORMERS_OFFLINE")):
        raise ValueError("Explicit offline flags required")
    sys.path.insert(0,str(a.source_root.absolute()/"src"))
    if sys.platform == "win32":
        from acestep_windows_qualification import TreeRSS
        context = TreeRSS()
    else:
        context = nullcontext()
    with context as memory:
        stage(a,network_boundary(a),uuid.uuid4().hex,memory)


if __name__ == "__main__":
    main()
