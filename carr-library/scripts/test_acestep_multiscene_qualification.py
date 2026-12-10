"""Source contracts and actual procedural PCM only; no neural inference here."""
from array import array
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import replace
import json
import math
from pathlib import Path
import shutil
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import acestep_multiscene_qualification as q


class MultisceneContracts(unittest.TestCase):
    def test_saved_typed_plan_has_three_distinct_intents_and_no_tts(self):
        from carr_library.audio.production import save_plan, load_plan
        plan = q.scene_plan()
        self.assertEqual((plan.schema_version, plan.audio_schema_version), (4, 2))
        self.assertEqual([s.minimum_duration for s in plan.scenes], [40, 40, 40])
        self.assertEqual([s.music.seed for s in plan.scenes], [77, 78, 79])
        self.assertEqual(len({s.music.direction.instrumentation for s in plan.scenes}), 3)
        self.assertEqual(len({s.music.tempo for s in plan.scenes}), 2)
        self.assertFalse(plan.synthesis_roles)
        self.assertEqual(len(plan.roles), 1)
        self.assertTrue(all(not s.events and s.music.engine == "ace-step" for s in plan.scenes))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "plan.json"
            save_plan(plan, path)
            self.assertEqual(load_plan(path).to_dict(), plan.to_dict())
            self.assertEqual(load_plan(path).original_script, plan.original_script)

    def test_fixed_twelve_window_extent_and_ordered_stops(self):
        for stage in q.STAGES:
            q.validate_request(SimpleNamespace(multi_scene_stage=stage, windows=12, stop_after=2, second_stop_after=6))
        for field, value in (("multi_scene_stage", "unknown"), ("windows", 11), ("windows", 12.0),
                             ("stop_after", True), ("stop_after", 4), ("second_stop_after", 8)):
            args = dict(multi_scene_stage="first-stop", windows=12, stop_after=2, second_stop_after=6)
            args[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                q.validate_request(SimpleNamespace(**args))

    def test_audit_counts_only_the_exact_actual_worker_and_workspace(self):
        with tempfile.TemporaryDirectory() as root:
            project = Path(root)
            python = Path(sys.executable).resolve()
            observer = q.WorkerLaunches(project, python, "bounded synthetic worker identity")
            argv = [str(python), "-I", "-S", "-B", "-u", "-c", observer.worker]
            cwd = project / "music-jobs" / ("a" * 64) / "cue.music-work" / ".ace-step-owned"
            event = (str(python), argv, str(cwd), {})
            observer.observe("subprocess.Popen", event)
            self.assertEqual(observer.calls, [])
            observer.active = True
            observer.observe("subprocess.Popen", ("ffmpeg", ["ffmpeg", "-version"], root, {}))
            observer.observe("unrelated", event)
            with patch("builtins.print"):
                observer.observe("subprocess.Popen", event)
            self.assertEqual(observer.calls, ["a" * 64])
            bad = [
                ("/other/python", argv, str(cwd), {}),
                (str(python), argv[:-2] + ["-c", "prefix" + observer.worker], str(cwd), {}),
                (str(python), argv, str(project / "foreign" / ".ace-step-owned"), {}),
            ]
            # A different code object is ignored, not reported as the qualified worker.
            observer.observe("subprocess.Popen", bad[1])
            for args in (bad[0], bad[2]):
                with self.assertRaises(ValueError):
                    observer.observe("subprocess.Popen", args)
            self.assertEqual(observer.calls, ["a" * 64])

    def test_duplicate_missing_and_wrong_cue_worker_calls_are_refused(self):
        snapshot = {"one": {"job_key": "a", "count": 4}, "two": {"job_key": "b", "count": 2}}
        self.assertEqual(q.verify_launches(["a"] * 2, ["a"] * 2 + ["b"] * 2, snapshot, 6),
                         ["a"] * 4 + ["b"] * 2)
        for current in (["a"] * 3 + ["b"], ["a"] * 2 + ["b"], ["a"] * 2 + ["b"] * 3):
            with self.subTest(current=current), self.assertRaises(ValueError):
                q.verify_launches(["a"] * 2, current, snapshot, 6)

    def test_partial_parent_chain_and_completed_scene_must_remain_exact(self):
        old = {"one": dict(job_key="a", count=2, chunks=[1, 2], state_sha256="old", cue_sha256=None),
               "two": dict(job_key="b", count=4, chunks=[3, 4, 5, 6], state_sha256="ready", cue_sha256="wave")}
        new = deepcopy(old)
        new["one"].update(count=4, chunks=[1, 2, 7, 8], state_sha256="new", cue_sha256="finished")
        q.preserve_prefix(old, new)
        for scene, key, value in (("one", "chunks", [0, 2, 7, 8]), ("two", "cue_sha256", "changed"),
                                  ("two", "state_sha256", "changed"), ("one", "job_key", "other")):
            bad = deepcopy(new); bad[scene][key] = value
            with self.subTest(scene=scene, key=key), self.assertRaises(ValueError):
                q.preserve_prefix(old, bad)

    def test_pcm_snapshot_binds_typed_cue_and_parent_hash(self):
        plan = q.scene_plan()
        with tempfile.TemporaryDirectory() as root:
            project = Path(root)
            work = project / "music-jobs" / ("a" * 64) / "cue.music-work"
            work.mkdir(parents=True)
            cue = plan.scenes[0].music
            settings = dict(engine="ace-step", frames=40*q.RATE, sample_rate=q.RATE,
                mood=cue.mood, tempo=cue.tempo, seed=cue.seed, gain=0.35,
                direction=q.asdict(cue.direction), model={"revision": "pinned"},
                ffmpeg_sha256="binary", acestep_outpaint_revision=1)
            state = {"settings": settings, "chunks": {}}
            parent = None
            for i in range(2):
                path = work / f"part-{i:08d}.wav"
                with wave.open(str(path), "wb") as stream:
                    stream.setparams((1, 2, q.RATE, 0, "NONE", "PCM"))
                    stream.writeframes((100 + i).to_bytes(2, "little") * (q.RATE*q.CHUNK))
                digest = q.sha(path)
                state["chunks"][str(i)] = dict(frames=q.RATE*q.CHUNK, sha256=digest, parent_sha256=parent)
                parent = digest
            path = work / "state.json"
            q.dump(path, state)
            kwargs = dict(model_identity={"revision": "pinned"}, binary_sha="binary")
            result = q.checkpoint_snapshot(project, plan, **kwargs)
            self.assertEqual(result[plan.scenes[0].id]["count"], 2)
            settings["tempo"] += 1
            q.dump(path, state)
            with self.assertRaises(ValueError):
                q.checkpoint_snapshot(project, plan, **kwargs)
            settings["tempo"] -= 1
            state["chunks"]["1"]["parent_sha256"] = "wrong"
            q.dump(path, state)
            with self.assertRaises(ValueError):
                q.checkpoint_snapshot(project, plan, **kwargs)

    def test_actual_production_pcm_and_join_checks_on_explicit_procedural_fixture(self):
        from carr_library.audio import production
        binary = shutil.which("ffmpeg")
        self.assertIsNotNone(binary, "The source contract requires the existing actual FFmpeg")
        neural_plan = q.scene_plan()
        plan = replace(neural_plan, scenes=tuple(replace(s,
            music=replace(s.music, engine="procedural", model_manifest=None)) for s in neural_plan.scenes))
        with tempfile.TemporaryDirectory() as root:
            result = production.render_project(plan, Path(root) / "project", engine=None, ffmpeg=Path(binary))
            proof = q.stereo_output_evidence(result, plan)
            self.assertEqual((proof["frames"], proof["channels"]), (120*q.RATE, 2))
            self.assertEqual(len(proof["joins"]), 11)
            self.assertEqual([r["frame"] for r in proof["joins"] if r["boundary"] == "scene"],
                             [40*q.RATE, 80*q.RATE])
            self.assertTrue(proof["chapter_pcm_matches_master"])
            self.assertEqual(list(proof["stems"]), ["stem-001.wav"])
            self.assertEqual(proof["stems"]["stem-001.wav"]["master_compared_frames"], 3*(40*q.RATE-q.RATE//2))
            # The current receiver binds the expanded subtitle inventory to the
            # completed run identity, even when the score has no spoken lines.
            self.assertEqual(result["subtitle_formats_revision"], production.SUBTITLE_FORMATS_REVISION)
            captions = {"srt": b"", "vtt": b"WEBVTT\n\n",
                        "lrc": b"[re:Resonance measured line starts]\n"}
            self.assertEqual(set(result["subtitle_files"]), set(captions))
            inventory = {row["name"]: row for row in result["files"]}
            for ext, payload in captions.items():
                path = Path(result["subtitle_files"][ext])
                self.assertEqual(path.read_bytes(), payload)
                self.assertEqual(inventory[path.name]["sha256"], q.sha(path))
            repeated = production.render_project(plan, Path(root) / "project", engine=None, ffmpeg=Path(binary))
            self.assertEqual(q.stereo_output_evidence(repeated, plan), proof)
            self.assertEqual(repeated["run_key"], result["run_key"])
            self.assertEqual(repeated["files"], result["files"])
            # Corrupt only a newly required sidecar. A fresh ordinary render
            # must refuse stale receipt reuse and restore the exact inventory.
            Path(repeated["subtitle_files"]["lrc"]).write_bytes(b"tampered")
            recovered = production.render_project(plan, Path(root) / "project", engine=None, ffmpeg=Path(binary))
            self.assertEqual(recovered["run_key"], result["run_key"])
            self.assertEqual(recovered["files"], result["files"])
            self.assertEqual(q.stereo_output_evidence(recovered, plan), proof)
            self.assertEqual(Path(recovered["subtitle_files"]["lrc"]).read_bytes(), captions["lrc"])
            for key, value in (("stem_names", []), ("stem_labels", {"stem-001.wav": "Narrator"}),
                               ("files", [r for r in result["files"] if r["name"] != "stem-001.wav"] )):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    q.stereo_output_evidence(dict(result, **{key: value}), plan)
            chapter = Path(result["output"]).parent / "chapter-000002.wav"
            with chapter.open("r+b") as stream:
                stream.seek(-2, 2); stream.write(b"\xff\x7f")
            with self.assertRaises(ValueError):
                q.stereo_output_evidence(result, plan)

    def test_four_controller_stages_with_synthetic_worker_and_actual_production(self):
        """No model: only its subprocess response is synthetic; render/cache/PCM are real."""
        from carr_library.audio import music
        import acestep_turbo_outpaint_qualification as driver
        self.assertIsNotNone(shutil.which("ffmpeg"))
        observers, requests = [], []
        original_run = music._run

        class Observed(q.WorkerLaunches):
            def __init__(self, *args):
                super().__init__(*args)
                observers.append(self)

        def synthetic_worker(argv, **kwargs):
            if not argv or argv[-1] != music._ACESTEP_WORKER:
                return original_run(argv, **kwargs)
            # Feed the exact production argv/cwd into the observer contract;
            # this source test does not claim an actual neural subprocess.
            self.assertTrue(observers[-1].active)
            observers[-1].observe("subprocess.Popen", (str(argv[0]), [str(v) for v in argv],
                str(kwargs["cwd"]), kwargs["env"]))
            self.assertFalse(kwargs["cancelled"]())
            request = json.loads(kwargs["data"])
            requests.append(request)
            if "continuation" in request:
                previous = Path(request["continuation"]["src_audio"])
                with wave.open(str(previous), "rb") as stream:
                    self.assertEqual((stream.getnframes(), stream.getframerate()), (5*q.RATE, q.RATE))
            frames = round(request["duration"] * q.RATE)
            period = 97 + len(requests)
            cycle = array("f", (.3*math.sin(2*math.pi*i/period) for i in range(period)))
            samples = (cycle * (frames//period + 1))[:frames]
            if sys.byteorder != "little":
                samples.byteswap()
            raw = samples.tobytes()
            header = b"RIFF" + struct.pack("<I", len(raw)+36) + b"WAVEfmt "
            header += struct.pack("<IHHIIHH", 16, 3, 1, q.RATE, q.RATE*4, 4, 32)
            Path(request["output"]).write_bytes(header + b"data" + struct.pack("<I", len(raw)) + raw)
            receipt = dict(engine="ace-step", frames=frames, sample_rate=q.RATE, channels=1)
            if "continuation" in request:
                receipt["continuation"] = "right-outpaint-v1"
            return json.dumps(receipt).encode()

        with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
            root = Path(temporary)
            runtime, results = root / "runtime", root / "results"
            (runtime / "package").mkdir(parents=True)
            results.mkdir()
            (runtime / "python").write_bytes(b"synthetic source fixture; never executed")
            (runtime / "package" / "stub.py").write_bytes(b"# no installed model\n")
            files = {str(p.relative_to(runtime)): q.sha(p) for p in runtime.rglob("*") if p.is_file()}
            q.dump(runtime / "manifest.json", dict(schema_version=1, engine="ace-step",
                model_id="synthetic-source-test-only", revision="a"*40, license="MIT",
                files=files, license_accepted=True, trusted_weights=True,
                settings=dict(python="python", package_dir="package", model_name="acestep-v15-turbo",
                    chunk_seconds=10, continuation_mode="independent", device="cpu",
                    output_rights_notice="Synthetic source fixture only; no model or inference.")))
            for target, name, value in (
                (q, "WorkerLaunches", Observed),
                (q, "require_source", lambda *a: None),
                (q, "require_profile", lambda *a: None),
                (q, "runtime_dependency_identity", lambda *a: {"synthetic_source_contract": True}),
                (q, "reject_resume_changes", lambda *a: {"not_exercised_in_this_source_fixture": True}),
                (q, "network_boundary", lambda *a: {"network_scope": "source-fixture-only"}),
                (driver, "network_boundary", lambda *a: {"network_scope": "source-fixture-only"}),
                (music, "_music_profile", lambda *a: None),
                (music, "_run", synthetic_worker),
                (sys, "prefix", str(runtime)),
            ):
                stack.enter_context(patch.object(target, name, value))
            stack.enter_context(patch("builtins.print"))
            args = SimpleNamespace(root=runtime, results=results, work=root / "work",
                source_root=Path(__file__).resolve().parents[1], tested_sha="b"*40,
                windows=12, stop_after=2, second_stop_after=6)
            receipts = []
            for stage in q.STAGES:
                args.multi_scene_stage = stage
                driver.run(args)
                receipts.append(json.loads((results / f"multiscene-{stage}.json").read_text()))
            self.assertEqual([r["accepted_windows"] for r in receipts], [2, 6, 12, 12])
            self.assertEqual([r["new_model_calls"] for r in receipts], [2, 4, 6, 0])
            self.assertEqual(receipts[2]["output"], receipts[3]["output"])
            self.assertEqual(receipts[1]["checkpoints"][q.scene_plan().scenes[0].id],
                             receipts[2]["checkpoints"][q.scene_plan().scenes[0].id])
            self.assertEqual(len(receipts[2]["checkpoints"]), 3)
            self.assertEqual(len(requests), 12)
            self.assertEqual(sum("continuation" in r for r in requests), 9)
            self.assertEqual(len({r["prompt"] for r in requests}), 3)
            self.assertTrue(all(r["listening"] == "NOT_RUN" for r in receipts))
            with self.assertRaises(FileExistsError):
                driver.run(args)


if __name__ == "__main__":
    unittest.main()
