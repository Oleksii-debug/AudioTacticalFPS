"""Finite three-scene extension of the existing ACE-Step outpainting qualifier.

One saved production plan, twelve actual ten-second windows, four independent
controller invocations. Only synthetic-plan text, measurements and hashes may
be exported; listening, physical NVDA and redistribution remain unaccepted.
"""
from array import array
from collections import Counter
from dataclasses import asdict
import json
import math
from pathlib import Path
import re
import shutil
import sys
import time
import wave

from acestep_turbo_outpaint_qualification import (
    CHUNK, RATE, PIN, REVISION, PINNED, dump, sha, verify_prefix, network_boundary,
    require_rejection, qualification_output_budget,
)
from acestep_persistent_qualification import (
    require_source, require_profile, runtime_dependency_identity, streaming_pcm_audit,
)
from acestep_seam_metrics import measure_joins

STAGES = ("first-stop", "second-stop", "complete", "verify")
COUNTS = (2, 6, 12, 12)
SCENE_SECONDS = 40
MODEL_REFERENCE = "ace-step/manifest.json"


def scene_plan():
    from carr_library.audio.production import parse_script
    return parse_script("\n".join((
        "[output format=wav sample_rate=48000 stems=true disk_budget_mb=512]",
        "# Arrival",
        "[music engine=ace-step model_manifest=ace-step/manifest.json mood=dark tempo=123 gain=0.8 seed=77 genre=cinematic instrumentation=brass key=A mode=minor meter=4/4 intensity=0.5]",
        "[duration 40]",
        "# Reflection",
        "[music engine=ace-step model_manifest=ace-step/manifest.json mood=calm tempo=90 gain=0.8 seed=78 genre=cinematic instrumentation=piano key=C mode=major meter=4/4 intensity=0.3]",
        "[duration 40]",
        "# Departure",
        "[music engine=ace-step model_manifest=ace-step/manifest.json mood=bright tempo=123 gain=0.8 seed=79 genre=cinematic instrumentation=strings key=C mode=major meter=4/4 intensity=0.7]",
        "[duration 40]",
    )), title="Original three-scene instrumental qualification")


def validate_request(a):
    if (a.multi_scene_stage not in STAGES or (a.windows, a.stop_after, a.second_stop_after) != (12, 2, 6)
            or any(type(v) is not int for v in (a.windows, a.stop_after, a.second_stop_after))):
        raise ValueError("Three scenes require exactly twelve windows and controlled Stops at two and six")


class WorkerLaunches:
    """Observe real Popen audit events without replacing the production engine."""
    def __init__(self, project, python, worker):
        self.project = Path(project).resolve()
        self.python, self.worker = str(Path(python).resolve()), worker
        self.calls = []
        self.active = False

    def observe(self, event, args):
        if not self.active or event != "subprocess.Popen":
            return
        executable, argv, cwd, _environment = args
        if not isinstance(argv, (list, tuple)) or self.worker not in argv:
            return
        if (str(Path(executable).resolve()) != self.python
                or list(argv) != [self.python, "-I", "-S", "-B", "-u", "-c", self.worker]):
            raise ValueError("Unexpected actual ACE-Step worker command")
        stage = Path(cwd).resolve()
        relative = stage.relative_to(self.project)
        if (len(relative.parts) != 4 or relative.parts[0] != "music-jobs"
                or not re.fullmatch("[0-9a-f]{64}", relative.parts[1])
                or relative.parts[2] != "cue.music-work" or not relative.parts[3].startswith(".ace-step-")):
            raise ValueError("Actual model worker is outside the production cue workspace")
        self.calls.append(relative.parts[1])
        print("ACTUAL_ACE_WORKER " + json.dumps({"number": len(self.calls), "job_key": relative.parts[1]}), flush=True)


def checkpoint_snapshot(project, plan, *, model_identity, binary_sha):
    result = {}
    for path in sorted((project / "music-jobs").glob("*/cue.music-work/state.json")):
        state = json.loads(path.read_text(encoding="utf-8"))
        settings = state["settings"]
        candidates = [s for s in plan.scenes if s.music.seed == settings.get("seed")]
        if len(candidates) != 1:
            raise ValueError("Unknown production music cue")
        scene, count = candidates[0], len(state["chunks"])
        expected = dict(engine="ace-step", frames=SCENE_SECONDS * RATE, sample_rate=RATE,
            mood=scene.music.mood, tempo=scene.music.tempo, seed=scene.music.seed, gain=0.35,
            direction=asdict(scene.music.direction), model=model_identity, ffmpeg_sha256=binary_sha)
        if (scene.id in result or not 1 <= count <= 4
                or any(settings.get(k) != v for k, v in expected.items())):
            raise ValueError("Checkpoint differs from the saved scene intent or reviewed runtime")
        rows = verify_prefix(path.parent, count, SCENE_SECONDS)
        cue = path.parent.parent / "cue.wav"
        result[scene.id] = dict(job_key=path.parent.parent.name, count=count, chunks=rows,
            state_sha256=sha(path), cue_sha256=sha(cue) if cue.exists() else None)
    return result


def preserve_prefix(before, after):
    for scene, old in before.items():
        new = after.get(scene)
        if (new is None or new["job_key"] != old["job_key"]
                or new["chunks"][:old["count"]] != old["chunks"]):
            raise ValueError("A resumed scene changed its accepted parent chain")
        if old["cue_sha256"] is not None and (new["cue_sha256"] != old["cue_sha256"]
                or new["state_sha256"] != old["state_sha256"]):
            raise ValueError("An unaffected completed scene was regenerated")


def verify_launches(previous, current, snapshot, expected_count):
    calls = [*previous, *current]
    expected = Counter({row["job_key"]: row["count"] for row in snapshot.values()})
    if sum(expected.values()) != expected_count or Counter(calls) != expected or len(calls) != expected_count:
        raise ValueError("Actual model calls differ from unique accepted windows")
    return calls


def stereo_output_evidence(result, plan):
    from carr_library.audio import ffmpeg as audio
    master = Path(result["output"])
    info = audio.wav_info(master)
    expected_frames = 3 * SCENE_SECONDS * RATE
    if (result["status"] != "complete" or result["frames"] != expected_frames
            or (info.rate, info.channels, info.frames) != (RATE, 2, expected_frames)):
        raise ValueError("Unexpected actual three-scene output geometry")
    chapters = result["chapters"]
    if len(chapters) != 3:
        raise ValueError("Missing production chapters")
    with wave.open(str(master), "rb") as full:
        for i, (chapter, scene) in enumerate(zip(chapters, plan.scenes)):
            if (chapter["id"] != scene.id or chapter["title"] != scene.title
                    or chapter["start_frame"] != i * SCENE_SECONDS * RATE
                    or chapter["end_frame"] != (i + 1) * SCENE_SECONDS * RATE):
                raise ValueError("Chapter timing or scene identity changed")
            with wave.open(str(master.parent / f"chapter-{i + 1:06d}.wav"), "rb") as part:
                if part.getparams()[:3] != (2, 2, RATE) or part.getnframes() != SCENE_SECONDS * RATE:
                    raise ValueError("Unexpected chapter PCM geometry")
                while block := part.readframes(32768):
                    if full.readframes(len(block) // 4) != block:
                        raise ValueError("Master PCM differs from actual chapter PCM")
        if full.readframes(1):
            raise ValueError("Trailing master PCM")
    joins = []
    with wave.open(str(master), "rb") as stream:
        span = RATE // 50
        for n in range(1, 12):
            frame = n * CHUNK * RATE
            stream.setpos(frame - span)
            samples = array("h", stream.readframes(2 * span))
            if sys.byteorder != "little":
                samples.byteswap()
            if len(samples) != 4 * span:
                raise ValueError("Truncated master join PCM")
            channels = []
            for ch in range(2):
                values = samples[ch::2]
                left, right = values[:span], values[span:]
                channels.append(dict(jump_pcm16=abs(right[0] - left[-1]),
                    left_rms_pcm16=math.sqrt(sum(v*v for v in left) / span),
                    right_rms_pcm16=math.sqrt(sum(v*v for v in right) / span),
                    full_scale_samples=sum(v in (-32768, 32767) for v in values)))
            joins.append(dict(frame=frame, boundary="scene" if n in (4, 8) else "window", channels=channels))
    stems = {}
    expected_stem = "stem-001.wav"
    if (not plan.export_stems or result["stem_names"] != [expected_stem]
            or result["stem_labels"] != {expected_stem: "Music (dry)"}
            or result["stems"] != [str(master.parent / expected_stem)]
            or sorted(p.name for p in master.parent.glob("stem-*.wav")) != [expected_stem]):
        raise ValueError("Music-only production must publish exactly its music stem")
    for name, label in result["stem_labels"].items():
        stem = master.parent / name
        geometry = audio.wav_info(stem)
        peak = audio.measure_peak(stem)
        if ((geometry.frames, geometry.rate, geometry.channels) != (expected_frames, RATE, 2)
                or not peak["peak"] or peak["clipped"]):
            raise ValueError("Music stem is incomplete, silent, clipped or wrongly routed")
        digest = sha(stem)
        if [r for r in result["files"] if r["name"] == name] != [
                dict(name=name, size=stem.stat().st_size, sha256=digest)]:
            raise ValueError("Actual music stem differs from the declared file inventory")
        # The production master applies its existing 250 ms scene fades; the
        # dry stem deliberately preserves those tails. In this music-only plan,
        # the remaining PCM must agree within one integer conversion unit.
        compared, max_delta, fade_frames = 0, 0, RATE // 4
        with wave.open(str(master), "rb") as full, wave.open(str(stem), "rb") as dry:
            for scene_index in range(3):
                position = scene_index * SCENE_SECONDS * RATE + fade_frames
                full.setpos(position); dry.setpos(position)
                remaining = SCENE_SECONDS * RATE - 2 * fade_frames
                while remaining:
                    count = min(remaining, 32768)
                    left, right = array("h", full.readframes(count)), array("h", dry.readframes(count))
                    if sys.byteorder != "little":
                        left.byteswap(); right.byteswap()
                    if len(left) != count * 2 or len(right) != count * 2:
                        raise ValueError("Truncated music stem or master PCM")
                    max_delta = max(max_delta, max(abs(a - b) for a, b in zip(left, right)))
                    remaining -= count
                    compared += count
        if max_delta > 1:
            raise ValueError("Dry music stem differs from the music-only master outside scene fades")
        stems[name] = dict(label=label, frames=geometry.frames, sample_rate=geometry.rate,
            channels=geometry.channels, sha256=digest, peak=peak["peak"],
            master_compared_frames=compared, max_master_delta_pcm16=max_delta,
            excluded_scene_fade_frames_each_end=fade_frames)
    return dict(frames=info.frames, sample_rate=info.rate, channels=info.channels,
        master_sha256=sha(master), chapters=chapters, joins=joins, stems=stems,
        chapter_pcm_matches_master=True, interpretation="objective diagnostics; musical listening NOT_RUN")


def reject_resume_changes(a, project, plan, snapshot, model, binary):
    from carr_library.audio import music
    from carr_library.audio.model_manifest import ModelManifestError
    import os
    first = plan.scenes[0]
    target = project / "music-jobs" / snapshot[first.id]["job_key"] / "cue.wav"
    options = dict(duration=SCENE_SECONDS, mood=first.music.mood, tempo=first.music.tempo,
        seed=first.music.seed, direction=first.music.direction, gain=0.35, sample_rate=RATE,
        engine="ace-step", manifest=model, ffmpeg=str(binary),
        max_output_bytes=qualification_output_budget(SCENE_SECONDS))
    rejected = {}
    for field, value in (("seed", first.music.seed + 1), ("tempo", first.music.tempo + 1)):
        changed = dict(options, **{field: value})
        rejected[field] = require_rejection(lambda: music.render_music(target, **changed), ValueError,
            "Existing music checkpoints belong to another score")
    rejected["output_budget"] = require_rejection(
        lambda: music.render_music(target, **dict(options, max_output_bytes=100)), ValueError, "output disk budget")
    rel = "acestep-v15-turbo/silence_latent.pt"
    tensor = a.root / "checkpoints" / rel
    if sha(tensor) != PINNED[rel]:
        raise ValueError("Unexpected initial tensor identity")
    with tensor.open("r+b") as stream:
        original = stream.read(1)
        if len(original) != 1:
            raise ValueError("Empty tensor")
        try:
            stream.seek(0); stream.write(bytes([original[0] ^ 1])); stream.flush(); os.fsync(stream.fileno())
            rejected["weight_mutation"] = require_rejection(
                lambda: music.render_music(target, **options), ModelManifestError,
                "Checksum mismatch for local asset: checkpoints/" + rel)
        finally:
            stream.seek(0); stream.write(original); stream.flush(); os.fsync(stream.fileno())
    if sha(tensor) != PINNED[rel] or target.exists() or target.with_suffix(".music.json").exists():
        raise ValueError("Negative resume probe did not preserve the disposable input or incomplete output")
    return rejected


def render_multiscene(a, network):
    from carr_library.audio import music, production, ffmpeg as audio
    from carr_library.audio.jobs import RenderCancelled
    from carr_library.audio.model_manifest import LocalModelManifest
    validate_request(a)
    if Path(sys.prefix).resolve() != a.root.resolve():
        raise ValueError("Use the exact reviewed isolated CPU runtime")
    index = STAGES.index(a.multi_scene_stage)
    destination = a.results / f"multiscene-{a.multi_scene_stage}.json"
    if destination.exists():
        raise FileExistsError(destination)
    require_source(a.source_root, a.tested_sha)
    dependencies = runtime_dependency_identity(a.root)
    expected = scene_plan()
    if expected.synthesis_roles or len(expected.scenes) != 3:
        raise ValueError("This qualifier requires exactly three music-only production scenes")
    project, plan_file = a.work / "project", a.work / "plan.json"
    manifest_path = a.root / "manifest.json"
    if index == 0:
        a.work.mkdir()
        project.mkdir()
        original_sha = sha(manifest_path)
        profile = json.loads(manifest_path.read_text(encoding="utf-8"))
        if profile["settings"].get("continuation_mode", "independent") != "independent":
            raise ValueError("Require the disposable reviewed independent base profile")
        profile["settings"]["continuation_mode"] = "right-outpaint-v1"
        dump(manifest_path, profile)
        production.save_plan(expected, plan_file)
        dump(a.results / "outpaint-profile.json", dict(original_manifest_sha256=original_sha,
            outpaint_manifest_sha256=sha(manifest_path), tested_sha=a.tested_sha, rights="test-only"))
    plan = production.load_plan(plan_file)
    if plan.to_dict() != expected.to_dict():
        raise ValueError("Saved scene, cue, role or original script changed")
    plan_sha = sha(plan_file)
    model = LocalModelManifest.load(manifest_path, engine="ace-step")
    require_profile(model)
    music._verify_music_manifest(model, lambda: False)
    music._music_profile(model, "ace-step")
    binary = Path(shutil.which("ffmpeg") or "").resolve(strict=True)
    binary_sha = sha(binary)
    identity = dict(tested_sha=a.tested_sha, plan_sha256=plan_sha, model=model.cache_identity(),
                    dependency_lock=dependencies, ffmpeg_sha256=binary_sha)
    previous_calls, before = [], {}
    if index:
        previous = json.loads((a.results / f"multiscene-{STAGES[index - 1]}.json").read_text(encoding="utf-8"))
        required_status = "CONTROLLED_STOP" if index < 3 else "ACTUAL_MULTISCENE_PCM_PASS"
        if (previous["status"] != required_status or previous["accepted_windows"] != COUNTS[index - 1]
                or any(previous.get(k) != v for k, v in identity.items())):
            raise ValueError("Previous stage does not belong to this exact saved production")
        previous_calls, before = previous["model_worker_calls"], previous["checkpoints"]
        current = checkpoint_snapshot(project, plan, model_identity=model.cache_identity(), binary_sha=binary_sha)
        if current != before:
            raise ValueError("Persisted production changed between controller invocations")

    def resolver(reference, engine, *, cancelled):
        if reference != MODEL_REFERENCE or engine != "ace-step" or cancelled():
            raise ValueError("Unexpected scene model resolution")
        return LocalModelManifest.load(manifest_path, engine="ace-step", expected_sha256=model.manifest_sha256)

    stopped = False
    def status(message):
        nonlocal stopped
        print(message, flush=True)
        if index < 2 and message.startswith("Music chunk "):
            count = sum(len(json.loads(path.read_text(encoding="utf-8"))["chunks"])
                        for path in (project / "music-jobs").glob("*/cue.music-work/state.json"))
            stopped = count == COUNTS[index]

    observer = WorkerLaunches(project, model.asset(model.settings["python"]), music._ACESTEP_WORKER)
    sys.addaudithook(observer.observe)
    observer.active = True
    started = time.monotonic()
    result = None
    try:
        try:
            result = production.render_project(plan, project, engine=None, ffmpeg=binary,
                cancelled=lambda: stopped, on_status=status, music_manifest_resolver=resolver)
        except (InterruptedError, RenderCancelled):
            if not stopped or index >= 2:
                raise
        else:
            if index < 2:
                raise RuntimeError("Production did not honor the controlled Stop")
        snapshot = checkpoint_snapshot(project, plan, model_identity=model.cache_identity(), binary_sha=binary_sha)
        if index < 2 and list((project / "renders").glob("*/complete.json")):
            raise ValueError("Controlled Stop published a completed production")
        preserve_prefix(before, snapshot)
        rejected = {}
        if index == 0:
            rejected = reject_resume_changes(a, project, plan, snapshot, model, binary)
            if checkpoint_snapshot(project, plan, model_identity=model.cache_identity(), binary_sha=binary_sha) != snapshot:
                raise ValueError("Rejected resume requests changed the actual production prefix")
        calls = verify_launches(previous_calls, observer.calls, snapshot, COUNTS[index])
    finally:
        observer.active = False

    receipt = dict(schema=1, stage=a.multi_scene_stage, status="CONTROLLED_STOP" if index < 2 else "ACTUAL_MULTISCENE_PCM_PASS",
        **identity, **network, windows=12, duration_seconds=120, accepted_windows=COUNTS[index],
        model_worker_calls=calls, new_model_calls=len(observer.calls), checkpoints=snapshot,
        production_plan=plan.to_dict(), source_revision=PIN, model_revision=REVISION,
        original_script_sha256=plan.source_sha256, elapsed_seconds=time.monotonic() - started,
        prior_prefix_unchanged=True, rejected_requests=rejected, controller_process_reopened=index > 0,
        music_only=True, voice_inference="NOT_RUN", listening="NOT_RUN", neural_continuity="NOT_RUN",
        physical_keyboard="NOT_RUN", nvda="NOT_RUN", redistribution="NOT_RUN")
    if index >= 2:
        receipt["output"] = stereo_output_evidence(result, plan)
        receipt["run_key"] = result["run_key"]
        measurements = audio.measure_loudness(result["output"], ffmpeg=binary)
        if (not math.isfinite(measurements["integrated_lufs"])
                or not math.isfinite(measurements["true_peak_dbfs"]) or measurements["true_peak_dbfs"] > -1
                or audio.measure_peak(result["output"])["clipped"]):
            raise ValueError("Actual master is unmeasurable or exceeds the existing peak gate")
        receipt["measurements"] = measurements
        receipt["scene_pcm"] = {}
        for scene in plan.scenes:
            row = snapshot[scene.id]
            work = project / "music-jobs" / row["job_key"]
            provenance = json.loads((work / "cue.music.json").read_text(encoding="utf-8"))
            expected_cue = dict(engine="ace-step", frames=SCENE_SECONDS * RATE, sample_rate=RATE,
                mood=scene.music.mood, tempo=scene.music.tempo, seed=scene.music.seed,
                direction=asdict(scene.music.direction), model=model.cache_identity(), chunks=4)
            if (any(provenance.get(k) != v for k, v in expected_cue.items())
                    or provenance["sha256"] != row["cue_sha256"] or "right-outpainting" not in provenance["assembly"]):
                raise ValueError("Actual music provenance differs from its typed scene cue")
            receipt["scene_pcm"][scene.id] = dict(
                pcm=streaming_pcm_audit(work / "cue.wav", work / "cue.music-work", count=4,
                    chunk_frames=CHUNK * RATE, rate=RATE, guard=provenance.get("assembly_peak_guard")),
                joins=measure_joins(work / "cue.wav", rate=RATE, chunk_frames=CHUNK * RATE, count=4))
        if len({r["sha256"] for s in snapshot.values() for r in s["chunks"]}) != 12:
            raise ValueError("Expected twelve distinct actual generated windows")
        if index == 3 and (observer.calls or receipt["output"] != previous["output"]
                or result["run_key"] != previous["run_key"]):
            raise ValueError("Completed production was changed or synthesized again on reopen")
    require_source(a.source_root, a.tested_sha)
    if (runtime_dependency_identity(a.root) != dependencies or sha(plan_file) != plan_sha
            or sha(binary) != binary_sha or sha(manifest_path) != model.manifest_sha256):
        raise ValueError("Qualification source, runtime, plan, model or FFmpeg identity changed")
    music._verify_music_manifest(model, lambda: False)
    network_boundary(a)
    return receipt
