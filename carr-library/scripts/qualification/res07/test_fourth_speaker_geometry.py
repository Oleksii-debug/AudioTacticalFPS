"""Bound the one geometry comparison; synthetic native outputs are not quality evidence."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest import mock

import fourth_speaker_diagnostic as diagnostic
import native_diarization_probe as probe
import test_fourth_speaker_diagnostic as legacy


class GeometryComparisonContracts(unittest.TestCase):
    # Reuse the historical independently copied synthetic pack, including both
    # FEO072 intervals. No download, subprocess or real model is needed here.
    setUp = legacy.FourthSpeakerContracts.setUp
    native_result = legacy.FourthSpeakerContracts.native_result

    def prepare(self):
        card_sha = hashlib.sha256(self.assets["licenses/model-card.md"]).hexdigest()
        patcher = mock.patch.object(diagnostic, "MODEL_CARD_SHA256", card_sha)
        patcher.start()
        self.addCleanup(patcher.stop)
        return diagnostic.prepare(self.work, self.evidence, self.source,
                                  comparison=diagnostic.GEOMETRY_COMPARISON)

    def run_cases(self, prepared, side_effect=None):
        with mock.patch.object(probe, "cpu_preflight", return_value={}), \
                mock.patch.object(probe, "observe_firewall", return_value={"enforced": False}), \
                mock.patch.object(probe, "run_process", side_effect=side_effect or self.native_result) as runner:
            result = diagnostic.qualify(self.work, self.evidence, prepared["manifest_sha256"],
                self.source, self.rules, comparison=diagnostic.GEOMETRY_COMPARISON)
        return result, runner

    def test_exact_native_arguments_cannot_silently_keep_the_old_preset(self):
        expected = ["--diar-spkcache", "264", "--diar-fifo", "40", "--diar-chunk", "340",
                    "--diar-update-period", "300", "--diar-lc", "1", "--diar-rc", "40"]
        for fixture in ("first-half", "baseline"):
            with self.subTest(fixture=fixture):
                baseline = probe.inference_args("native.exe", "fixed.wav", "fixed.gguf", "streaming",
                                                fixture_name=fixture)
                candidate = probe.inference_args("native.exe", "fixed.wav", "fixed.gguf", "streaming",
                    fixture_name=fixture, geometry_profile="model-card-offline")
                prefix = ["native.exe", "diarize", "fixed.wav", "--model", "fixed.gguf", "--backend", "cpu"]
                suffix = ["--no-batching", "--format", "rttm", "--recording-id",
                          probe.fixture_for(fixture)["recording_id"]]
                self.assertEqual(baseline, prefix + ["--preset", "v3-offline"] + suffix)
                self.assertEqual(candidate, prefix + expected + suffix)
                for forbidden in ("--preset", "--diar-preset", "--offline", "--onset", "--offset",
                                  "--min-duration-on", "--min-duration-off", "--pad-onset", "--pad-offset"):
                    self.assertNotIn(forbidden, candidate)

    def test_geometry_rejects_other_modes_crops_and_segmentation_changes(self):
        invalid = [dict(mode="full-attention"), dict(fixture_name="full-recording"),
                   dict(segmentation_profile="lower-short-turns"), dict(geometry_profile="arbitrary"),
                   dict(geometry_profile=["default"])]
        for changed in invalid:
            kwargs = dict(mode="streaming", fixture_name="first-half", geometry_profile="model-card-offline")
            kwargs.update(changed)
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                probe.inference_args("native.exe", "fixed.wav", "fixed.gguf", **kwargs)

    def test_four_case_preparation_preserves_inputs_models_references_and_fourth_speaker(self):
        prepared = self.prepare()
        self.assertEqual(self.download.call_count, len(self.assets))
        plan = diagnostic._plan(self.work, prepared["manifest_sha256"], self.source,
                                comparison=diagnostic.GEOMETRY_COMPARISON)
        self.assertEqual([(r["name"], r["fixture"], r["profile"]) for r in plan["cases"]],
                         list(diagnostic.GEOMETRY_CASES))
        self.assertEqual(plan["defaults"], dict(onset=.641, offset=.561, pad_onset=.229,
            pad_offset=.079, min_duration_on=.511, min_duration_off=.296))
        inventories, identities = [], []
        for row in plan["cases"]:
            pack = self.work / row["name"] / "pack"
            fixture = probe.fixture_for(row["fixture"])
            inventories.append(tuple(probe._digest(pack / path) for path in
                                     (probe.EXE, probe.MODEL_FILE, fixture["pcm"], fixture["reference"])))
            model_info = (pack / probe.MODEL_FILE).stat()
            identities.append((model_info.st_dev, model_info.st_ino))
            self.assertEqual(model_info.st_nlink, 1)
        self.assertEqual(inventories[0], inventories[1])
        self.assertEqual(inventories[2], inventories[3])
        self.assertEqual(inventories[0][:2], inventories[2][:2])
        self.assertNotEqual(inventories[0][2:], inventories[2][2:])
        self.assertEqual(len(set(identities)), 4)
        reference = (self.evidence / "first-default/reference.rttm").read_text()
        self.assertIn("26.750 0.360 <NA> <NA> FEO072", reference)
        self.assertIn("28.370 0.370 <NA> <NA> FEO072", reference)

    def test_actual_runner_receipt_records_sanitized_argv_and_no_quality_certificate(self):
        prepared = self.prepare()
        with mock.patch.dict(probe.os.environ, {"NEMO_SPEECH_DIAR_PRESET": "unreviewed",
                                               "UNRELATED_PRIVATE_VALUE": "must-not-be-forwarded"}):
            result, runner = self.run_cases(prepared)
        self.assertEqual(runner.call_count, 4)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["quality_gate"], "NOT_DEFINED")
        self.assertEqual(result["acceptance"], "NOT_CERTIFIED")
        for call, row, (name, fixture, profile) in zip(runner.call_args_list, result["cases"],
                                                    diagnostic.GEOMETRY_CASES):
            retained = json.loads((self.evidence / name / "native-invocation.json").read_text())
            report = json.loads((self.evidence / name / "report.json").read_text())
            self.assertEqual(retained["argv"], call.args[0])
            self.assertEqual(retained["environment"], call.kwargs["env"])
            self.assertEqual(retained["cwd"], str(call.kwargs["cwd"]))
            self.assertEqual(retained["source_derived_geometry"], probe.GEOMETRY_PROFILES[profile])
            self.assertEqual(retained["geometry_origin"], "PINNED_SOURCE_RESOLUTION")
            self.assertEqual(report["segmentation_profile"], "default")
            self.assertEqual(report["segmentation_options"], [])
            self.assertEqual(report["acceptance"], "NOT_CERTIFIED")
            self.assertNotIn("NEMO_SPEECH_DIAR_PRESET", retained["environment"])
            self.assertNotIn("UNRELATED_PRIVATE_VALUE", retained["environment"])
            self.assertEqual(retained["environment"]["OMP_NUM_THREADS"], "2")
            self.assertEqual(call.kwargs["budget"].timeout, 300)
            self.assertEqual(call.kwargs["budget"].max_log_bytes, 65536)
            self.assertTrue(call.kwargs["owned_tree"])
            self.assertEqual(row["interval_count"], 3)
        # A synthetic three-speaker result still measures the missing fourth;
        # process success does not turn it into model-quality acceptance.
        score = json.loads((self.evidence / "first-model-card/score.json").read_text())
        self.assertEqual(score["metrics"]["der"]["status"], "MEASURED")
        self.assertGreater(score["metrics"]["der"]["result"]["der"], 0)

    def test_changed_geometry_or_threshold_plan_is_rejected_before_native_work(self):
        prepared = self.prepare()
        path = self.work / diagnostic.PLAN
        original = json.loads(path.read_text())
        mutations = (
            lambda p: p["intervention"]["geometry"].update(chunk=264),
            lambda p: p["defaults"].update(onset=.5),
            lambda p: p["cases"][1]["options"].extend(["--preset", "v3-offline"]),
            lambda p: p["cases"].reverse(),
        )
        with mock.patch.object(probe, "qualify") as native:
            for change in mutations:
                plan = json.loads(json.dumps(original))
                change(plan)
                path.write_text(json.dumps(plan))
                with self.assertRaises(ValueError):
                    diagnostic.qualify(self.work, self.evidence, probe._digest(path, 65536),
                        self.source, self.rules, comparison=diagnostic.GEOMETRY_COMPARISON)
            native.assert_not_called()

    def test_wrong_model_card_fails_preparation_before_any_model_execution(self):
        with mock.patch.object(diagnostic, "MODEL_CARD_SHA256", "0" * 64), \
                mock.patch.object(probe, "run_process") as native:
            with self.assertRaises(ValueError):
                diagnostic.prepare(self.work, self.evidence, self.source,
                                   comparison=diagnostic.GEOMETRY_COMPARISON)
            native.assert_not_called()
        report = json.loads((self.evidence / "prepare-failure.json").read_text())
        self.assertEqual(report["inference"], "NOT_RUN")

    def test_existing_scoring_and_observation_sources_remain_exact_historical_blobs(self):
        root = Path(__file__).resolve().parents[4]
        pins = {
            "scripts/qualification/res07/rttm_observation.py": "3eab73b2dd9d6788e5c09e1a2e45928d4ed55f27",
            "scripts/qualification/res07/score_observation.py": "030d54cff9e0a7fab1e88570aa6dadf7943f8ecb",
            "scripts/qualification/res07/score_pcm_observation.py": "b5c095763968d7c44e0b9ade562e2fc18515d29f",
            "scripts/qualification/res07/verify_pcm_observation.py": "2bf5c656ed78f7e8f0307d7622619d69600c6aa8",
            "scripts/qualification/res07/observation_file.py": "e21c51115d527e9269957d1342eeeb7dda859b24",
            "src/carr_library/transcription_quality.py": "4f89889ace1fd8556d4bd71ae1a2f8a467febcb3",
            "src/carr_library/transcription_timing.py": "7156dba437c80900ddac424157d3a8ff4cb9bdc1",
        }
        for relative, expected in pins.items():
            data = (root / "carr-library" / relative).read_bytes()
            actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            with self.subTest(path=relative):
                self.assertEqual(actual, expected)

    def test_workflow_admits_one_explicit_push_route_and_retains_originals(self):
        root = Path(__file__).resolve().parents[4]
        workflow = (root / ".github/workflows/res07-native-diarization.yml").read_text()
        triggers = workflow.split("permissions:", 1)[0]
        branch = "res07/fourth-speaker-diagnostic-geometry-20261206-5df"
        self.assertIn("branches: ['" + branch + "']", triggers)
        for event in ("workflow_dispatch:", "workflow_call:", "pull_request:", "workflow_run:"):
            self.assertNotIn(event, triggers)
        self.assertIn("if: github.event_name == 'push' && github.ref == 'refs/heads/" + branch + "'", workflow)
        self.assertIn("RES07_COMPARISON: model-card-geometry", workflow)
        self.assertEqual(workflow.count("--comparison $env:RES07_COMPARISON"), 2)
        self.assertEqual(workflow.count("uses: actions/upload-artifact@"), 1)
        self.assertIn("if: always()", workflow)
        self.assertIn("if ($actual -ne $env:RES07_SOURCE_SHA)", workflow)


if __name__ == "__main__":
    unittest.main()
