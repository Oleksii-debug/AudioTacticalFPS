"""Data-only finalization contracts using the complete actual native36 originals.

The native replay fixture is the already executed, source-pinned evidence. The
translation-authority fixtures are explicitly finite synthetic metadata and
cannot satisfy the finalizer's intentionally unbound committed authority.
No Setup, NVDA, model, network or private-payload acquisition occurs here.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "carr-library/scripts/finalize_successor_setup.py"
M = runpy.run_path(str(SCRIPT), run_name="_finalizer_contracts")
HELPER = runpy.run_path(str(ROOT / "carr-library/scripts/windows_setup_nvda_smoke.py"),
                        run_name="_finalizer_native_replay_contracts")
PUBLISHER = runpy.run_path(str(ROOT / "carr-library/scripts/publish_owner_draft.py"),
                           run_name="_finalizer_stock_manifest_contracts")

def fixture_acceptance():
    evidence = {}
    for key in ("full64_source_output", "both_long_source_output", "all14_exports",
                "actual_wire_and_runtime", "review_en_to_uk", "review_uk_to_en", "private_publication"):
        raw = ("finite synthetic metadata for " + key + "\n").encode("utf-8")
        evidence[key] = {"path": "carr-library/packaging/final-setup-evidence/translation/" + key + ".json",
                         "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                         "git_blob": M["git_blob"](raw)}
    return {"schema": "resonance-final-translation-acceptance/2", "status": "ACCEPTED_FOR_OWNER_DELIVERY",
        "application_commit": M["APP"], "application_tree": M["APP_TREE"],
        "application_wheel": copy.deepcopy(M["WHEEL"]), "recipe": copy.deepcopy(M["RECIPE"]),
        "actual": {"qualifier": "1" * 40, "tree": "2" * 40, "run_id": 1234, "job_id": 5678, "attempt": 1},
        "coverage": {"short_cases": 64, "directions": ["en-to-uk", "uk-to-en"],
                     "note_sources": 2, "long_sources": 2, "source_parts": 464,
                     "export_files": 14, "provider_posts": 93, "retained_wire": 94,
                     "native_generation_calls": 328, "native_scoring_calls": 2624},
        "semantic_review": "INDEPENDENT_COMPLETE_SOURCE_AND_OUTPUT_REVIEW_PASS",
        "prior_failed_results": "PRESERVED_SEPARATELY_NOT_RELABELLED",
        "owner": {"release_id": 99, "tag": "resonance-owner-1234-1-1234abcd",
                  "container_commit": "3" * 40,
                  "url": "https://github.com/Oleksii-debug/AudioTacticalFPS/releases/tag/untagged-abcdef",
                  "publication": "PASS_GUARDED_PRIVATE_DRAFT_AND_GENUINE_ANONYMOUS404",
                  "publication_evidence": copy.deepcopy(evidence["private_publication"])},
        "evidence": evidence}

class FinalizationContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index_raw = (ROOT / M["NATIVE_INDEX"]).read_bytes()
        cls.index = M["decoded"](cls.index_raw)
        if M["git_blob"](cls.index_raw) != M["NATIVE_INDEX_BLOB"]:
            raise AssertionError("Use the exact actual native36 index.")
        cls.raw, cls.chunk_files = M["reassemble_native"](
            ROOT, cls.index, lambda relative: (ROOT / relative).read_bytes())
        cls.original = M["decoded"](cls.raw)
        cls.native = M["decoded"](cls.original["retained_original_text"]["execution/nvda-run.json"])
        cls.source = M["decoded"](cls.original["retained_original_text"]["source/result.json"])
        cls.retained = {"current": cls.native["current_retention_scope"],
                        "successor_admission": cls.native["successor_admission"]}
        cls.checked = cls.source["checked_target_sources"]
        cls.authority = {"report_bytes": len(cls.raw), "report_sha256": hashlib.sha256(cls.raw).hexdigest(),
            "report_git_identity": M["git_blob"](cls.raw),
            "run_id": 47420155399, "job_id": 145346249362, "attempt": 1,
            "qualification_commit": M["NATIVE_COMMIT"], "artifact_id": 15890305305,
            "artifact_bytes": 444720,
            "artifact_sha256": "ef4b78582df4dc76acef50ea8279160f750f9c3feb4e3adecb28524c64c7094e",
            "setup_qualification_sha256": cls.native["input_archive_sha256"]}

    def replay(self, raw=None, authority=None):
        return M["native_evidence"](self.raw if raw is None else raw,
                                   self.authority if authority is None else authority,
                                   HELPER, self.retained, self.checked)

    def changed_evidence(self, replacements):
        """Coherently rehash a negative fixture so its semantic guard is exercised."""
        value = copy.deepcopy(self.original)
        for name, raw in replacements.items():
            value["retained_original_text"][name] = raw.decode("utf-8")
            row = value["files"][name]
            row.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                       crc32=format(zlib.crc32(raw) & 0xffffffff, "08x"))
        inventory = M["decoded"](value["retained_original_text"]["inventory.json"])
        inventory["files"] = {name: {key: row[key] for key in ("bytes", "sha256")}
                              for name, row in value["files"].items() if name != "inventory.json"}
        raw_inventory = M["encoded"](inventory)
        value["retained_original_text"]["inventory.json"] = raw_inventory.decode("utf-8")
        value["files"]["inventory.json"].update(bytes=len(raw_inventory),
            sha256=hashlib.sha256(raw_inventory).hexdigest(),
            crc32=format(zlib.crc32(raw_inventory) & 0xffffffff, "08x"))
        raw = M["encoded"](value)
        authority = dict(self.authority, report_bytes=len(raw),
                         report_sha256=hashlib.sha256(raw).hexdigest(),
                         report_git_identity=M["git_blob"](raw))
        return raw, authority

    def test_complete_actual36_and_all16_strict_observations_rederive(self):
        result = self.replay()
        self.assertEqual(result["observations_rederived"], 16)
        self.assertEqual(result["event_count"], 225)
        self.assertEqual(result["original_bytes_rederived"], 2264264)
        self.assertEqual(len(result["files"]), 36)
        self.assertEqual(result["report"]["source_commit"], M["APP"])
        self.assertEqual(result["report"]["driver_source_commit"], M["ORIGINAL_APP"])
        self.assertEqual(result["source_before"]["actual_source140"]["full_contracts"], 140)
        self.assertFalse(result["source_before"]["actual_source140"]["rerun"])
        self.assertEqual(result["source_before"]["fresh_source65"]["contracts"], 65)
        self.assertEqual([row["run"] for row in result["source_before"]["fresh_source65"]["modules"]], [61, 4])
        self.assertEqual(result["source_before"]["reused_unchanged_source75"]["contracts"], 75)
        self.assertFalse(result["source_before"]["reused_unchanged_source75"]["rerun"])
        self.assertEqual([name for name, raw in result["files"].items() if raw.startswith(b"\xef\xbb\xbf")],
            ["wizard/cancel-setup.log", "wizard/install-setup.log", "wizard/uninstall-setup.log"])
        finish = next(row for row in result["report"]["observations"] if row["key"] == "finished-page")
        self.assertEqual([row["sequence"] for row in finish["generated_speech"]], [193, 198, 199, 205, 209])
        self.assertEqual(result["report"]["synth_preflight"]["sent"]["sequence"], 5)
        self.assertEqual(result["report"]["synth_preflight"]["completed"]["sequence"], 6)
        self.assertEqual(result["report"]["native_uninstall_cleanup"], "PASS")

    def test_changed_reordered_missing_and_extra_chunks_are_refused(self):
        with tempfile.TemporaryDirectory(prefix="finalizer-chunk-contract-") as temporary:
            root = Path(temporary)
            for name, raw in self.chunk_files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            read = lambda relative: (root / relative).read_bytes()
            self.assertEqual(M["reassemble_native"](root, self.index, read)[0], self.raw)
            for change in ("order", "whole_hash", "extra"):
                value = copy.deepcopy(self.index)
                if change == "order":
                    value["chunks"][0], value["chunks"][1] = value["chunks"][1], value["chunks"][0]
                elif change == "whole_hash":
                    value["whole_sha256"] = "0" * 64
                else:
                    value["chunks"].append(copy.deepcopy(value["chunks"][-1]))
                with self.subTest(change=change):
                    with self.assertRaises(ValueError):
                        M["reassemble_native"](root, value, read)
            first = root / next(iter(self.chunk_files))
            raw = first.read_bytes()
            first.write_bytes(b"X" + raw[1:])
            with self.assertRaisesRegex(ValueError, "native chunk changed"):
                M["reassemble_native"](root, self.index, read)
            first.unlink()
            with self.assertRaises(FileNotFoundError):
                M["reassemble_native"](root, self.index, read)

    def test_coherently_rehashed_failures_and_identity_scope_changes_are_refused(self):
        replacements = (
            ("status", "FAIL"),
            ("cleanup_error", "retained failure"),
            ("source_commit", M["ORIGINAL_APP"]),
            ("driver_source_commit", M["APP"]),
            ("audio_listening", "PASS"),
            ("speech_scope", "VOICE_PLAYBACK"),
            ("authenticode_verified", True),
            ("native_default_no_and_cancel", "NOT_RUN"),
            ("input_archive_sha256", "0" * 64),
        )
        for key, value in replacements:
            with self.subTest(field=key):
                native = copy.deepcopy(self.native)
                native[key] = value
                raw, authority = self.changed_evidence({"execution/nvda-run.json": M["encoded"](native)})
                with self.assertRaises(ValueError):
                    self.replay(raw, authority)

        # Coherently hashed current source metadata must still prove the
        # newly executed65; original historical140/75 cannot replace it.
        for section, key, wrong in (
                ("fresh_source65", "contracts", 64),
                ("reused_unchanged_source75", "rerun", True),
                ("actual_source140", "application_commit", M["APP"])):
            with self.subTest(source_section=section, source_key=key):
                changed = copy.deepcopy(self.source)
                changed[section][key] = wrong
                raw, authority = self.changed_evidence({"source/result.json": M["encoded"](changed)})
                with self.assertRaises(ValueError):
                    self.replay(raw, authority)
        changed = copy.deepcopy(self.source)
        changed["fresh_source65"]["modules"][0]["errors"] = 1
        raw, authority = self.changed_evidence({"source/result.json": M["encoded"](changed)})
        with self.assertRaises(ValueError):
            self.replay(raw, authority)

    def test_real_late_speech_and_changed_input_cannot_be_relabelled_as_replay(self):
        native = copy.deepcopy(self.native)
        finish = next(row for row in native["observations"] if row["key"] == "finished-page")
        self.assertEqual(finish["events_end"], 212)
        events = [M["decoded"](line) for line in
                  self.original["retained_original_text"]["wizard/resonance-speech.jsonl"].splitlines()]
        self.assertEqual(events[213]["kind"], "generated_speech")
        self.assertEqual(events[213]["sequence"], 214)
        finish["events_end"] = 214
        raw, authority = self.changed_evidence({"execution/nvda-run.json": M["encoded"](native)})
        with self.assertRaisesRegex(AssertionError, "Retained actual NVDA speech differs"):
            self.replay(raw, authority)
        log = self.original["retained_original_text"]["wizard/nvda.log"].encode("utf-8")
        self.assertIn(b"Input: kb(desktop):NVDA+tab", log)
        changed = log.replace(b"Input: kb(desktop):NVDA+tab", b"Input: kb(desktop):NVDA+foo", 1)
        self.assertEqual(len(changed), len(log))
        raw, authority = self.changed_evidence({"wizard/nvda.log": changed})
        with self.assertRaisesRegex(AssertionError, "Retained NVDA query evidence differs"):
            self.replay(raw, authority)

    def test_complete_translation_authority_refuses_wrong_recipe_coverage_and_owner(self):
        original = fixture_acceptance()
        self.assertIs(M["validate_acceptance"](original), original)
        changes = (
            (("application_wheel", "sha256"), "0" * 64),
            (("recipe", "policy", "beam_size"), 3),
            (("recipe", "model_revision"), "0" * 40),
            (("recipe", "max_request_characters"), 16000),
            (("coverage", "short_cases"), 63),
            (("coverage", "long_sources"), 1),
            (("coverage", "export_files"), 13),
            (("coverage", "native_scoring_calls"), 2623),
            (("semantic_review",), "PENDING"),
            (("prior_failed_results",), "RELABELLED"),
            (("owner", "url"), "https://example.org/package"),
            (("owner", "publication"), "PUBLIC"),
        )
        for keys, new_value in changes:
            with self.subTest(keys=keys):
                value = copy.deepcopy(original)
                parent = value
                for key in keys[:-1]:
                    parent = parent[key]
                parent[keys[-1]] = new_value
                with self.assertRaises(ValueError):
                    M["validate_acceptance"](value)
        value = copy.deepcopy(original)
        del value["evidence"]["review_uk_to_en"]
        with self.assertRaises(ValueError):
            M["validate_acceptance"](value)
        self.assertNotEqual(M["git_blob"](M["encoded"](original)), M["ACCEPTANCE_BLOB"],
                            "Synthetic metadata cannot be the committed actual acceptance authority.")

    def test_all_full_review_files_require_current_bytes_and_git_identity(self):
        value = fixture_acceptance()
        with tempfile.TemporaryDirectory(prefix="finalizer-review-contract-") as temporary:
            root = Path(temporary)
            original = {}
            for key, row in value["evidence"].items():
                raw = ("finite synthetic metadata for " + key + "\n").encode("utf-8")
                path = root / row["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
                original[row["path"]] = raw
            self.assertEqual(len(M["acceptance_files"](root, value, original.__getitem__)), 7)
            selected = value["evidence"]["review_uk_to_en"]
            path = root / selected["path"]
            before = path.read_bytes()
            path.write_bytes(b"X" + before[1:])
            with self.assertRaisesRegex(ValueError, "translation evidence changed"):
                M["acceptance_files"](root, value, lambda relative: (root / relative).read_bytes())
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                M["acceptance_files"](root, value, original.__getitem__)

    def test_complete_guide_retains_every_original_byte_except_the_one_actual_url_slot(self):
        base = (ROOT / M["GUIDE"]).read_bytes()
        url = fixture_acceptance()["owner"]["url"]
        setup = self.native["setup"]
        guides = M["guides"](base, url, setup)
        expected_prefix = base.replace(M["GUIDE_SLOT"].encode("utf-8"), url.encode("ascii"))
        self.assertTrue(guides["START_SETUP_UK.txt"].startswith(expected_prefix))
        self.assertEqual(set(guides), {"START_SETUP_UK.txt", "START_SETUP_EN.txt"})
        for raw in guides.values():
            self.assertIn(setup["sha256"].encode("ascii"), raw)
            self.assertNotIn(b"@@", raw)
        self.assertIn(b"upstream system-test synthesizer", guides["START_SETUP_EN.txt"])
        self.assertIn(b"voice playback", guides["START_SETUP_EN.txt"])
        self.assertIn(b"were not run", guides["START_SETUP_EN.txt"])
        with self.assertRaises(ValueError):
            M["guides"](base, "https://example.org/forged", setup)
        with self.assertRaises(ValueError):
            M["guides"](base + b"\n", url, setup)
        with self.assertRaises(ValueError):
            M["guides"](base, url, dict(setup, name="old-setup.exe"))

    def test_real_five_asset_readback_refuses_mutation_missing_asset_and_foreign_path(self):
        with tempfile.TemporaryDirectory(prefix="finalizer-inputs-contract-") as temporary:
            root = Path(temporary)
            input_dir = root / "inputs"
            input_dir.mkdir()
            names = {"setup": "Setup.exe", "qualification": "Qualification.zip",
                     "sources": "Sources.zip", "guide_uk": "UK.txt", "guide_en": "EN.txt"}
            files, rows = {}, {}
            for number, (key, name) in enumerate(names.items(), 1):
                raw = ("finite original " + key + "\n").encode("utf-8")
                path = input_dir / name
                path.write_bytes(raw)
                files[key] = {"id": number, "name": name, "bytes": len(raw),
                              "sha256": hashlib.sha256(raw).hexdigest()}
                rows[key] = {"path": str(path), "bytes": len(raw), "sha256": files[key]["sha256"]}
            release = {"id": 10, "asset_count": 5, "tag": "finite", "container_commit": "0" * 40}
            admitted = {"release": release, "files": files}
            extras = {key: copy.deepcopy(files[key]) for key in ("sources", "guide_uk", "guide_en")}
            source = {"finite.py": {"bytes": 1, "sha256": "a" * 64, "git_blob": "b" * 40}}
            reader = {"EXTRA_ASSETS": extras, "source_records": lambda root, commit: copy.deepcopy(source)}
            args = SimpleNamespace(qualification_commit="c" * 40, qualification_root=root, inputs_dir=input_dir)
            receipt = {"schema": 1, "status": "PASS", "repository": M["REPOSITORY"],
                "application_commit": M["APP"], "application_tree": M["APP_TREE"],
                "qualification_commit": args.qualification_commit, "release": release,
                "purpose": "successor-setup-native-finalization", "selected_asset_count": 5,
                "original_contract_asset_count": 2, "anonymous_draft_asset_denial": "PASS",
                "setup_execution": "NOT_RUN", "source_pinned_extra_assets": extras, "inputs": rows,
                "contract_sha256": "d" * 64}
            observation = {"schema": "resonance-successor-setup-finalization-input-observation/1",
                "status": "PASS_EXACT_PRIVATE_SETUP_FINALIZATION_INPUTS_WITH_SERVER_WAIT",
                "application_commit": M["APP"], "application_tree": M["APP_TREE"],
                "qualification_commit": args.qualification_commit, "publisher_class_restored": True,
                "source_before": source, "source_after": copy.deepcopy(source),
                "contract_sha256": receipt["contract_sha256"], "active_transfer_seconds": 900,
                "response_bodies_retained": False}
            paths, before = M["verified_inputs"](args, admitted, receipt, observation, reader, PUBLISHER)
            self.assertEqual(set(paths), set(files))
            self.assertEqual(set(before), set(files))
            for key in files:
                path = paths[key]
                raw = path.read_bytes()
                path.write_bytes(b"X" + raw[1:])
                with self.subTest(changed=key):
                    with self.assertRaisesRegex(ValueError, "original private asset changed"):
                        M["verified_inputs"](args, admitted, receipt, observation, reader, PUBLISHER)
                path.write_bytes(raw)
            missing = copy.deepcopy(receipt)
            del missing["inputs"]["guide_en"]
            with self.assertRaises(ValueError):
                M["verified_inputs"](args, admitted, missing, observation, reader, PUBLISHER)
            outside = root / files["sources"]["name"]
            outside.write_bytes(paths["sources"].read_bytes())
            changed = copy.deepcopy(receipt)
            changed["inputs"]["sources"]["path"] = str(outside)
            with self.assertRaisesRegex(ValueError, "escaped"):
                M["verified_inputs"](args, admitted, changed, observation, reader, PUBLISHER)
            wrong_schema = copy.deepcopy(observation)
            wrong_schema["schema"] = "resonance-standard-setup-input-observation/1"
            with self.assertRaises(ValueError):
                M["verified_inputs"](args, admitted, receipt, wrong_schema, reader, PUBLISHER)
            stale = copy.deepcopy(observation)
            stale["source_after"] = {}
            with self.assertRaises(ValueError):
                M["verified_inputs"](args, admitted, receipt, stale, reader, PUBLISHER)
            self.assertEqual(M["verified_inputs"](args, admitted, receipt, observation, reader, PUBLISHER)[1], before)

if __name__ == "__main__":
    unittest.main(verbosity=2)
