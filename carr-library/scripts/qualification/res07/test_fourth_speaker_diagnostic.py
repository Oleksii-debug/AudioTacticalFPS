"""Synthetic lifecycle contracts; no download or native model execution."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

import fourth_speaker_diagnostic as diagnostic
import native_diarization_probe as probe
from test_native_diarization_probe import rttm, wav_bytes


class FourthSpeakerContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.work, self.evidence = self.root / "work", self.root / "evidence"
        self.source = "1" * 40
        self.rules = ["RES07-Native-" + format(index, "032x") for index in range(4)]
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr(probe.EXE.removeprefix("runtime/"), b"synthetic native executable")
        self.assets = {
            "runtime.zip": archive.getvalue(),
            probe.MODEL_FILE: b"GGUFsynthetic model; never executed",
            "fixture/source.wav": wav_bytes(60),
            "fixture/source.rttm": rttm([
                ("MEE071", 0, 15610), ("FEO070", 2500, 2890), ("MEE073", 2860, 3120),
                ("FEO072", 26750, 27110), ("FEO070", 28030, 31130), ("FEO072", 28370, 28740),
                ("FEO070", 32320, 39530), ("MEE073", 33910, 34090), ("MEE071", 48550, 51160),
            ], "ami_en2002d_2132"),
            "licenses/model-card.md": b"---\nlicense: openmdw-1.1\n---\nSynthetic fixture.\n",
        }
        def acquire(url, path, **pins):
            name = url.removeprefix("https://example.invalid/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(self.assets[name])
            return probe._verify_asset(path, **pins)
        runtime = dict(probe.RUNTIME, archive_bytes=len(self.assets["runtime.zip"]),
            archive_sha256=hashlib.sha256(self.assets["runtime.zip"]).hexdigest())
        model = dict(probe.MODEL, bytes=len(self.assets[probe.MODEL_FILE]),
            sha256=hashlib.sha256(self.assets[probe.MODEL_FILE]).hexdigest())
        entries = tuple((name, "https://example.invalid/" + name, len(data),
                         hashlib.sha256(data).hexdigest(), None) for name, data in self.assets.items())
        for key, value in (("RUNTIME", runtime), ("MODEL", model), ("ASSETS", entries)):
            patcher = mock.patch.object(probe, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(probe, "_download", side_effect=acquire)
        self.download = patcher.start()
        self.addCleanup(patcher.stop)

    def prepare(self):
        return diagnostic.prepare(self.work, self.evidence, self.source)

    def native_result(self, args, **kwargs):
        from carr_library.audio.capture_process import ProcessResult
        recording_id = args[args.index("--recording-id") + 1]
        return ProcessResult(rttm([("a", 0, 1000), ("b", 2000, 3000), ("c", 4000, 5000)],
                                  recording_id), b"synthetic native diagnostic", .01, 0)

    def run_cases(self, prepared, side_effect=None):
        with mock.patch.object(probe, "cpu_preflight", return_value={}), \
                mock.patch.object(probe, "observe_firewall", return_value={"enforced": False}), \
                mock.patch.object(probe, "run_process", side_effect=side_effect or self.native_result) as runner:
            result = diagnostic.qualify(self.work, self.evidence, prepared["manifest_sha256"],
                                        self.source, self.rules)
        return result, runner

    def test_prepare_acquires_once_and_binds_four_independent_exact_packs(self):
        prepared = self.prepare()
        self.assertEqual(self.download.call_count, len(self.assets))
        self.assertEqual(len(prepared["executables"]), 4)
        self.assertEqual(len(set(prepared["executables"])), 4)
        plan = diagnostic._plan(self.work, prepared["manifest_sha256"], self.source)
        self.assertEqual(plan["defaults"], dict(onset=.641, offset=.561, pad_onset=.229,
            pad_offset=.079, min_duration_on=.511, min_duration_off=.296))
        self.assertEqual(plan["intervention"], dict(onset=.5, offset=.5, min_duration_on=.1))
        models, inputs = [], {}
        for row in plan["cases"]:
            pack = self.work / row["name"] / "pack"
            model = pack / probe.MODEL_FILE
            models.append((model.stat().st_dev, model.stat().st_ino))
            self.assertEqual(model.stat().st_nlink, 1)
            meta = probe.review_pack(self.work / row["name"], row["manifest_sha256"],
                self.source, fixture_name=row["fixture"])
            inputs[row["name"]] = meta["files"][meta["fixture"]["reference"]]["sha256"]
        self.assertEqual(len(set(models)), 4)
        self.assertEqual(inputs["first-default"], inputs["first-variant"])
        self.assertEqual(inputs["second-default"], inputs["second-variant"])
        self.assertNotEqual(inputs["first-default"], inputs["second-default"])

    def test_combined_streaming_variant_reaches_all_four_serial_calls_without_quality_pass(self):
        result, runner = self.run_cases(self.prepare())
        self.assertEqual(runner.call_count, 4)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["quality_gate"], "NOT_DEFINED")
        self.assertEqual(result["acceptance"], "NOT_CERTIFIED")
        for call, row, (name, fixture, profile) in zip(runner.call_args_list, result["cases"], diagnostic.CASES):
            args = call.args[0]
            self.assertIn("--preset", args)
            self.assertIn("v3-offline", args)
            self.assertNotIn("--offline", args)
            self.assertEqual(call.kwargs["budget"].timeout, 300)
            self.assertEqual(call.kwargs["budget"].max_log_bytes, 65536)
            self.assertEqual(row["interval_count"], 3)
            self.assertEqual(row["duration_ms_sorted"], [1000, 1000, 1000])
            for flag, value in (("--onset", "0.5"), ("--offset", "0.5"), ("--min-duration-on", "0.1")):
                if profile == "default":
                    self.assertNotIn(flag, args)
                else:
                    self.assertEqual(args[args.index(flag) + 1], value)
            self.assertTrue((self.evidence / name / "report.json").exists())
            self.assertTrue((self.evidence / name / "hypothesis.rttm").exists())
        with self.assertRaises(ValueError):
            probe.segmentation_args("full-attention", "lower-short-turns")

    def test_original_failure_is_retained_and_later_fixed_cases_still_execute(self):
        from carr_library.audio.capture_process import ProcessResult
        prepared = self.prepare()
        count = 0
        def execute(args, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                return ProcessResult(b"invalid original RTTM", b"original synthetic failure", .01, 0)
            return self.native_result(args, **kwargs)
        result, runner = self.run_cases(prepared, execute)
        self.assertEqual(runner.call_count, 4)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual([r["status"] for r in result["cases"]], ["PASS", "FAIL", "PASS", "PASS"])
        failure = json.loads((self.evidence / "first-variant/report.json").read_text())
        self.assertEqual(failure["status"], "FAIL")
        self.assertEqual(failure["phase"], "observation_admission")
        self.assertEqual((self.evidence / "first-variant/hypothesis.rttm").read_bytes(), b"invalid original RTTM")

    def test_changed_plan_is_rejected_before_any_native_work(self):
        prepared = self.prepare()
        plan_path = self.work / diagnostic.PLAN
        plan = json.loads(plan_path.read_text())
        plan["cases"].reverse()
        plan_path.write_text(json.dumps(plan))
        with mock.patch.object(probe, "qualify") as native:
            for digest in (prepared["manifest_sha256"], probe._digest(plan_path, 65536)):
                with self.subTest(digest=digest), self.assertRaises(ValueError):
                    diagnostic.qualify(self.work, self.evidence, digest, self.source, self.rules)
            native.assert_not_called()

    def test_native_interruption_leaves_unstarted_cases_explicitly_not_run(self):
        prepared = self.prepare()
        with self.assertRaises(KeyboardInterrupt):
            self.run_cases(prepared, KeyboardInterrupt())
        report = json.loads((self.evidence / "comparison.json").read_text())
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual([r["status"] for r in report["cases"]], ["FAIL", "NOT_RUN", "NOT_RUN", "NOT_RUN"])

    def test_settled_cleanup_preserves_interrupt_cause_and_cleanup_context(self):
        from threading import Event
        from types import SimpleNamespace
        for index, (kind, indirect) in enumerate((
                (KeyboardInterrupt, False), (SystemExit, False),
                (KeyboardInterrupt, True), (SystemExit, True))):
            with self.subTest(interrupt=kind.__name__, indirect=indirect):
                self.work = self.root / ("work-" + str(index))
                self.evidence = self.root / ("evidence-" + str(index))
                prepared = self.prepare()
                owner = SimpleNamespace(quiescent_event=Event())
                owner.quiescent_event.set()
                original = kind("original synthetic interruption")
                pending = probe.AudioCleanupPending("settled cleanup wrapper", cleanup_owner=owner)
                if indirect:
                    cleanup = RuntimeError("initial cleanup failure")
                    cleanup.__context__ = original
                    pending.__cause__ = cleanup
                else:
                    pending.__cause__ = original
                with self.assertRaises(kind) as captured:
                    self.run_cases(prepared, pending)
                self.assertIs(captured.exception, original)
                report = json.loads((self.evidence / "comparison.json").read_text())
                self.assertEqual([r["status"] for r in report["cases"]],
                                 ["FAIL", "NOT_RUN", "NOT_RUN", "NOT_RUN"])
                self.assertEqual(report["cases"][0]["interrupted_by"], kind.__name__)

    def test_corrupted_copy_fails_preparation_without_model_execution(self):
        original = diagnostic.shutil.copytree
        def corrupt(source, target, *args, **kwargs):
            result = original(source, target, *args, **kwargs)
            if Path(source).name == "pack":
                (Path(target) / probe.MODEL_FILE).write_bytes(b"corrupted copy")
            return result
        with mock.patch.object(diagnostic.shutil, "copytree", side_effect=corrupt), \
                mock.patch.object(probe, "qualify") as native:
            with self.assertRaisesRegex(ValueError, "copied public pack"):
                self.prepare()
            native.assert_not_called()
        report = json.loads((self.evidence / "prepare-failure.json").read_text())
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["inference"], "NOT_RUN")


if __name__ == "__main__":
    unittest.main()
