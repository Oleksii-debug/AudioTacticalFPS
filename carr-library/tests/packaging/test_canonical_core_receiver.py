"""Source-only boundaries for receiving a fixed artifact, never a product PASS."""
from __future__ import annotations
from contextlib import redirect_stdout
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECEIVER = load("_core_receiver_source_contract", "scripts/receive_canonical_core.py")
PUBLISHER = load("_core_receiver_original_archive_verifier", "packaging/create_delivery.py")


class StreamedBuffer(io.BytesIO):
    def seek(self, *args):
        raise io.UnsupportedOperation("Explicit unseekable Actions-style transport fixture")


class ReceiverBoundaries(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="core receiver \u041f\u0435\u0440\u0435\u0432\u0456\u0440\u043a\u0430 ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def binding(self):
        return {
            "schema": "resonance.canonical-core-provider/1",
            "repository": RECEIVER.REPOSITORY,
            "source_commit": RECEIVER.SOURCE_COMMIT,
            "source_tree": RECEIVER.SOURCE_TREE,
            "producer_run": RECEIVER.PRODUCER_RUN,
            "producer_job": RECEIVER.PRODUCER_JOB,
            "producer_attempt": RECEIVER.PRODUCER_ATTEMPT,
            "artifact": {"id": 12345, "name": RECEIVER.ARTIFACT_NAME, "bytes": 100,
                         "sha256": hashlib.sha256(b"explicit inert artifact").hexdigest()},
            "retained_files": {name: {"bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
                               for name in RECEIVER.RETAINED_NAMES},
        }

    def producer(self, binding):
        run = {"id": RECEIVER.PRODUCER_RUN, "head_sha": RECEIVER.SOURCE_COMMIT,
            "run_attempt": RECEIVER.PRODUCER_ATTEMPT, "path": RECEIVER.PRODUCER_WORKFLOW,
            "head_branch": RECEIVER.PRODUCER_BRANCH, "event": "push",
            "status": "completed", "conclusion": "success",
            "repository": {"full_name": RECEIVER.REPOSITORY}}
        jobs = {"total_count": len(RECEIVER.PRODUCER_JOBS),
            "jobs": [{"id": number, "name": name, "run_id": RECEIVER.PRODUCER_RUN,
                      "head_sha": RECEIVER.SOURCE_COMMIT, "status": "completed",
                      "conclusion": "success"} for number, name in RECEIVER.PRODUCER_JOBS.items()]}
        artifact = {"id": binding["artifact"]["id"], "name": binding["artifact"]["name"],
            "size_in_bytes": binding["artifact"]["bytes"],
            "digest": "sha256:" + binding["artifact"]["sha256"], "expired": False,
            "workflow_run": {"id": RECEIVER.PRODUCER_RUN, "head_sha": RECEIVER.SOURCE_COMMIT}}
        return run, jobs, artifact

    def archive(self, *, streamed=False, damaged=False, duplicate=False, linked=False):
        binding = self.binding()
        buffer = StreamedBuffer() if streamed else io.BytesIO()
        names = sorted(RECEIVER.RETAINED_NAMES)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for index, name in enumerate(names):
                    selected = names[0] if duplicate and index == 1 else name
                    info = zipfile.ZipInfo(selected)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    if linked and index == 0:
                        info.create_system = 3
                        info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(info, b"z" if damaged and index == 0 else b"x")
        raw = buffer.getvalue()
        buffer.close()
        path = self.root / "outer.zip"
        path.write_bytes(raw)
        binding["artifact"].update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        return path, binding

    def test_explicit_source_fixture_accepts_only_all_original_producer_members(self):
        binding = self.binding()
        RECEIVER.validate_producer(*self.producer(binding), binding)
        self.assertEqual(len(binding["retained_files"]), 15)

    def test_another_product_commit_is_refused(self):
        binding = self.binding()
        binding["source_commit"] = "0" * 40
        with self.assertRaises(ValueError):
            RECEIVER.validate_binding(binding)

    def test_boolean_attempt_is_not_a_real_attempt_number(self):
        binding = self.binding()
        binding["producer_attempt"] = True
        with self.assertRaises(ValueError):
            RECEIVER.validate_binding(binding)

    def test_missing_retained_file_is_refused(self):
        binding = self.binding()
        del binding["retained_files"]["ResonanceSetup.exe"]
        with self.assertRaises(ValueError):
            RECEIVER.validate_binding(binding)

    def test_foreign_retained_path_is_refused(self):
        binding = self.binding()
        binding["retained_files"]["../unexpected.exe"] = {"bytes": 1, "sha256": "0" * 64}
        with self.assertRaises(ValueError):
            RECEIVER.validate_binding(binding)

    def test_unbounded_aggregate_cannot_hide_behind_bounded_members(self):
        binding = self.binding()
        for row in binding["retained_files"].values():
            row["bytes"] = RECEIVER.MAX_TRANSFER
        with self.assertRaises(ValueError):
            RECEIVER.validate_binding(binding)

    def test_incomplete_or_failed_producer_is_refused(self):
        binding = self.binding()
        for status, conclusion in (("in_progress", None), ("completed", "failure")):
            with self.subTest(status=status, conclusion=conclusion):
                run, jobs, artifact = self.producer(binding)
                run.update(status=status, conclusion=conclusion)
                with self.assertRaises(ValueError):
                    RECEIVER.validate_producer(run, jobs, artifact, binding)

    def test_missing_original_producer_job_is_refused(self):
        binding = self.binding()
        run, jobs, artifact = self.producer(binding)
        jobs["jobs"].pop()
        jobs["total_count"] -= 1
        with self.assertRaises(ValueError):
            RECEIVER.validate_producer(run, jobs, artifact, binding)

    def test_an_artifact_from_another_head_is_refused(self):
        binding = self.binding()
        run, jobs, artifact = self.producer(binding)
        artifact["workflow_run"]["head_sha"] = "0" * 40
        with self.assertRaises(ValueError):
            RECEIVER.validate_producer(run, jobs, artifact, binding)

    def test_expired_artifact_is_refused(self):
        binding = self.binding()
        run, jobs, artifact = self.producer(binding)
        artifact["expired"] = True
        with self.assertRaises(ValueError):
            RECEIVER.validate_producer(run, jobs, artifact, binding)

    def test_duplicate_json_fields_are_refused(self):
        with self.assertRaises(ValueError):
            RECEIVER.decode(b'{"source_commit":"first","source_commit":"second"}')

    def test_bound_read_checks_real_file_size(self):
        path = self.root / "input.json"
        path.write_bytes(b"exact original bytes")
        self.assertEqual(RECEIVER.read_bound(path, 20), b"exact original bytes")
        with self.assertRaises(ValueError):
            RECEIVER.read_bound(path, 4)

    def test_a_real_hardlinked_input_is_refused(self):
        path, alias = self.root / "original", self.root / "alias"
        path.write_bytes(b"held")
        os.link(path, alias)
        with self.assertRaises(ValueError):
            RECEIVER.read_bound(path)

    def test_complete_seekable_outer_transport_extracts_exact_declared_files(self):
        path, binding = self.archive()
        proof = RECEIVER.verify_actions_outer(PUBLISHER, path, binding)
        self.assertEqual(proof["streamed_data_descriptors"], 0)
        target = self.root / "received"
        expected = {name: row["sha256"] for name, row in binding["retained_files"].items()}
        RECEIVER.extract_verified(PUBLISHER, path, target, expected, proof)
        self.assertEqual({child.name for child in target.iterdir()}, RECEIVER.RETAINED_NAMES)
        self.assertTrue(all(child.read_bytes() == b"x" for child in target.iterdir()))

    def test_actual_streaming_data_descriptors_are_admitted_only_for_the_outer_transport(self):
        path, binding = self.archive(streamed=True)
        proof = RECEIVER.verify_actions_outer(PUBLISHER, path, binding)
        self.assertEqual(proof["streamed_data_descriptors"], 15)
        with self.assertRaises(ValueError):
            PUBLISHER._verify_archive(path,
                {name: row["sha256"] for name, row in binding["retained_files"].items()},
                lambda: False, prefix="")
        expected = {name: row["sha256"] for name, row in binding["retained_files"].items()}
        RECEIVER.extract_verified(PUBLISHER, path, self.root / "received", expected, proof)

    def test_whole_transport_hash_does_not_replace_independent_member_hashes(self):
        path, binding = self.archive(streamed=True, damaged=True)
        with self.assertRaises(ValueError):
            RECEIVER.verify_actions_outer(PUBLISHER, path, binding)
        self.assertFalse((self.root / "received").exists())

    def test_duplicate_outer_names_are_refused_even_with_exact_transport_hash(self):
        path, binding = self.archive(duplicate=True)
        with self.assertRaises(ValueError):
            RECEIVER.verify_actions_outer(PUBLISHER, path, binding)

    def test_linked_outer_entry_is_refused_even_with_exact_transport_hash(self):
        path, binding = self.archive(linked=True)
        with self.assertRaises(ValueError):
            RECEIVER.verify_actions_outer(PUBLISHER, path, binding)

    def test_existing_extraction_target_is_never_overwritten(self):
        path, binding = self.archive()
        proof = RECEIVER.verify_actions_outer(PUBLISHER, path, binding)
        target = self.root / "received"
        target.mkdir()
        (target / "owner.txt").write_bytes(b"owner data")
        with self.assertRaises(ValueError):
            RECEIVER.extract_verified(PUBLISHER, path, target,
                {name: row["sha256"] for name, row in binding["retained_files"].items()}, proof)
        self.assertEqual((target / "owner.txt").read_bytes(), b"owner data")

    def test_changed_archive_bytes_are_refused_even_with_a_current_stat_stamp(self):
        path, binding = self.archive()
        proof = RECEIVER.verify_actions_outer(PUBLISHER, path, binding)
        changed = bytearray(path.read_bytes())
        changed[20] ^= 1
        path.write_bytes(changed)
        proof["_verified_stamp"] = PUBLISHER._stamp(path.stat())
        with self.assertRaises(ValueError):
            RECEIVER.extract_verified(PUBLISHER, path, self.root / "received",
                {name: row["sha256"] for name, row in binding["retained_files"].items()}, proof)
        self.assertFalse(any((self.root / "received").iterdir()))


    def test_receipt_collision_preserves_the_original_failure(self):
        path = self.root / "original-receipt.json"
        path.write_bytes(b"original evidence")
        primary = RuntimeError("actual original native failure")
        self.assertIs(RECEIVER.publish_final(path, {"status": "FAIL"}, primary), primary)
        self.assertEqual(path.read_bytes(), b"original evidence")
        self.assertEqual(len(primary.__notes__), 1)
        self.assertIn("FileExistsError", primary.__notes__[0])

    def test_receipt_failure_is_returned_when_there_was_no_prior_error(self):
        path = self.root / "missing-parent/receipt.json"
        error = RECEIVER.publish_final(path, {"status": "PASS"}, None)
        self.assertIsInstance(error, FileNotFoundError)
        self.assertFalse(path.exists())


    def test_held_reread_discards_a_primed_buffer_even_when_metadata_is_frozen(self):
        path, binding = self.archive()
        original = path.read_bytes()
        self.assertLess(len(original), io.DEFAULT_BUFFER_SIZE)
        proof = RECEIVER.verify_actions_outer(PUBLISHER, path, binding)
        with path.open("rb") as held:
            self.assertEqual(held.read(1), original[:1])
            changed = bytearray(original)
            changed[20] ^= 1
            with path.open("r+b", buffering=0) as mutation:
                self.assertEqual(mutation.write(changed), len(changed))
                mutation.flush()
                os.fsync(mutation.fileno())
            with patch.object(PUBLISHER, "_stamp", return_value=proof["_verified_stamp"]):
                with self.assertRaisesRegex(ValueError, "Verified archive bytes changed"):
                    RECEIVER.recheck_archive(PUBLISHER, held, proof)
        self.assertEqual(path.read_bytes(), changed)

    def observe_fixture(self, *, changed=False):
        from carr_library import installation_lease
        from carr_library.audio.jobs import verified_reader
        managed = self.root / "managed"
        environment = managed / "app/.venv"
        environment.mkdir(parents=True)
        (managed / installation_lease.MARKER).write_text("[installation]\nstate=complete\n", encoding="utf-8")
        (managed / installation_lease.LEASE).write_bytes(b"")
        (environment / ".installation-complete").write_bytes(b"")
        work = self.root / "work"
        (work / "evidence").mkdir(parents=True)
        plan = {"bundle": str(managed / "app"), "product": str(self.root / "product"),
                "work": str(work), "bundle_manifest_sha256": "3" * 64}
        calls = []
        socket_calls = []

        def installed_identity(*arguments):
            self.assertTrue(installation_lease._application_holds)
            calls.append(arguments)
            return {"explicit_inert_inventory": True}, {
                "python_files": 474, "fixture_revision": len(calls) if changed else 1}

        class DeniedSocket:
            def settimeout(self, seconds):
                socket_calls.append(("timeout", seconds))
            def connect(self, address):
                socket_calls.append(("connect", address))
                error = PermissionError(13, "Explicit source-only socket fixture")
                error.winerror = 10013
                raise error
            def close(self):
                socket_calls.append(("close",))

        control = SimpleNamespace(SOCKET_CODE=RECEIVER.support().SOCKET_CODE)
        identity = SimpleNamespace(installed_entrypoint=installation_lease.installed_entrypoint,
            verified_reader=verified_reader, installed_identity=installed_identity)
        arguments = SimpleNamespace(observation="before")
        self.assertFalse(installation_lease._application_holds)
        captured = io.StringIO()
        with patch.object(RECEIVER, "read_plan", return_value=(control, PUBLISHER, plan, {}, b"fixture")), \
                patch.object(RECEIVER, "load_checked", return_value=identity), \
                patch.object(sys, "prefix", str(environment)), \
                patch("socket.socket", return_value=DeniedSocket()), redirect_stdout(captured):
            if changed:
                with self.assertRaises(ValueError):
                    RECEIVER.installed_observe(arguments)
            else:
                self.assertEqual(RECEIVER.installed_observe(arguments), 0)
        self.assertFalse(installation_lease._application_holds)
        self.assertEqual(len(calls), 2)
        self.assertEqual(socket_calls, [("timeout", 3), ("connect", ("1.1.1.1", 443)), ("close",)])
        self.assertEqual(json.loads(captured.getvalue()), {
            "external_socket": "DENIED", "errno": 13, "winerror": 10013})
        return work

    def test_actual_installed_callback_uses_original_lease_and_releases_it(self):
        work = self.observe_fixture()
        receipt = json.loads((work / "evidence/installed-before.json").read_bytes())
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(receipt["full_shipped_python_files"], 474)

    def test_changed_installed_identity_cannot_publish_a_receipt_or_keep_the_lease(self):
        work = self.observe_fixture(changed=True)
        self.assertFalse((work / "evidence/installed-before.json").exists())


    def completed_core_fixture(self):
        plan = {"bundle_manifest_sha256": "a" * 64}
        core = {"schema": "resonance.canonical-core-native/1", "status": "PASS",
            "source_commit": RECEIVER.SOURCE_COMMIT, "source_tree": RECEIVER.SOURCE_TREE,
            "plan_sha256": "b" * 64, "bundle_manifest_sha256": "a" * 64,
            "source_unchanged": True, "complete_bundle_unchanged": True}
        profiles = [{"Name": name, "Enabled": True} for name in ("Domain", "Private", "Public")]
        policy = {"schema": "resonance.canonical-receiver.firewall/1",
            "status": "ENFORCED_BEFORE_AND_AFTER", "operation": "native-core",
            "source_commit": RECEIVER.SOURCE_COMMIT, "source_tree": RECEIVER.SOURCE_TREE,
            "plan_sha256": "b" * 64, "controller_passed": True, "primary_error": None,
            "cleanup_errors": [], "profiles_modified_by_probe": False,
            "original_persistent_profiles": profiles, "final_persistent_profiles": copy.deepcopy(profiles),
            "removed_rule_names": ["explicit-inert-fixed-" + str(i) for i in range(4)]}
        return core, policy, plan, "b" * 64

    def test_model_preparation_requires_completed_same_core_and_restored_policy(self):
        values = self.completed_core_fixture()
        self.assertEqual(RECEIVER.validate_core_receipts(*values), values[:2])
        self.assertFalse((self.root / "qwen-runtime").exists())

    def test_failed_or_other_core_policy_cannot_authorize_model_preparation(self):
        for section, key, value in (
            (0, "status", "FAIL"), (0, "source_commit", "0" * 40),
            (0, "plan_sha256", "0" * 64), (0, "complete_bundle_unchanged", False),
            (1, "status", "FAIL"), (1, "controller_passed", False),
            (1, "cleanup_errors", ["Explicit cleanup failure"]),
            (1, "profiles_modified_by_probe", True),
            (1, "final_persistent_profiles", []), (1, "removed_rule_names", []),
        ):
            with self.subTest(section=section, key=key):
                values = self.completed_core_fixture()
                values[section][key] = value
                with self.assertRaises(ValueError):
                    RECEIVER.validate_core_receipts(*values)

    def qwen_result_fixture(self, mode):
        result = {"schema": "resonance.qwen-selected-fields.installed/1",
            "status": "PASS", "mode": mode, "source_commit": RECEIVER.SOURCE_COMMIT,
            "source_tree": RECEIVER.SOURCE_TREE, "held_contexts_exited": True,
            "source_after_equal": True, "installed_before": {"python_files": 474, "explicit_inert": True},
            "installed_after": {"python_files": 474, "explicit_inert": True}}
        if mode == "prepare":
            result["preparation"] = {"status": "PREPARED", "registered": False,
                "endpoint": "http://127.0.0.1:18089", "model_alias": "qwen2.5-7b-instruct-q4_k_m"}
        else:
            result["cases"] = [{"locale": locale, "status": "PASS", "model_calls": 1,
                "jobs_before_separate_submit": 0, "separate_submit": True,
                "saved_reopened_equal": True, "literal_source_unchanged": True,
                "job_checkpoint_unchanged": True} for locale in ("en", "uk")]
            result["native_owner"] = {"original_start_delegations": 1, "original_stop_delegations": 1,
                "owned_family_stopped": True, "native_reader_released_after_family": True}
            result["original_run"] = {"status": "STOPPED", "endpoint": "http://127.0.0.1:18089",
                "owned_family_stopped": True}
            result["external_socket_before"] = {"external_socket": "DENIED", "winerror": 10013}
            result["external_socket_after"] = {"external_socket": "DENIED", "winerror": 10013}
        return result

    def test_original_preparation_result_must_remain_unregistered_and_source_complete(self):
        original = self.qwen_result_fixture("prepare")
        self.assertIs(RECEIVER.validate_qwen_result(original, "prepare"), original)
        for key, value in (("registered", True), ("endpoint", "http://example.invalid"),
                           ("model_alias", "explicit-other-model")):
            result = copy.deepcopy(original)
            result["preparation"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                RECEIVER.validate_qwen_result(result, "prepare")

    def test_changed_installed_or_unclosed_qwen_result_is_refused(self):
        for mode in ("prepare", "qualify"):
            for key, value in (("status", "FAIL"), ("held_contexts_exited", False),
                               ("source_after_equal", False), ("source_tree", "0" * 40),
                               ("installed_after", {"python_files": 473})):
                result = self.qwen_result_fixture(mode)
                result[key] = value
                with self.subTest(mode=mode, key=key), self.assertRaises(ValueError):
                    RECEIVER.validate_qwen_result(result, mode)

    def test_two_locales_each_require_one_call_and_separate_unchanged_saved_draft(self):
        result = self.qwen_result_fixture("qualify")
        self.assertIs(RECEIVER.validate_qwen_result(result, "qualify"), result)
        for index, key, value in (
            (1, "locale", "en"), (0, "model_calls", 0), (0, "model_calls", 2),
            (0, "model_calls", True), (1, "separate_submit", False),
            (1, "saved_reopened_equal", False), (0, "literal_source_unchanged", False),
            (0, "job_checkpoint_unchanged", False), (1, "jobs_before_separate_submit", 1),
        ):
            changed = self.qwen_result_fixture("qualify")
            changed["cases"][index][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                RECEIVER.validate_qwen_result(changed, "qualify")

    def test_live_or_restarted_qwen_family_and_missing_native_denial_are_refused(self):
        for section, key, value in (
            ("native_owner", "original_start_delegations", 2),
            ("native_owner", "original_stop_delegations", 0),
            ("native_owner", "owned_family_stopped", False),
            ("native_owner", "native_reader_released_after_family", False),
            ("original_run", "status", "RUNNING"),
            ("external_socket_before", "winerror", None),
            ("external_socket_after", "external_socket", "CONNECTED"),
        ):
            result = self.qwen_result_fixture("qualify")
            result[section][key] = value
            with self.subTest(section=section, key=key), self.assertRaises(ValueError):
                RECEIVER.validate_qwen_result(result, "qualify")


    def qwen_completion_fixture(self):
        actual = self.qwen_result_fixture("qualify")
        native = {"schema": "resonance.canonical-qwen-native/1", "status": "PASS",
            "source_commit": RECEIVER.SOURCE_COMMIT, "source_tree": RECEIVER.SOURCE_TREE,
            "plan_sha256": "c" * 64, "source_unchanged": True, "complete_bundle_unchanged": True,
            "actual_model_calls": 2, "separately_submitted_saved_drafts": 2, "original_family_stopped": True}
        _, policy, plan, _ = self.completed_core_fixture()
        names = ["explicit-inert-fixed-" + str(i) for i in range(4)] + ["explicit-inert-qwen-server"]
        policy.update(operation="qwen-selected-fields", plan_sha256="c" * 64,
            removed_rule_names=names, native_server={"firewall_service": "Running",
                "programs": [{"name": name, "explicit_inert": True} for name in names]})
        return native, policy, actual, plan, "c" * 64

    def test_voice_requires_both_actual_qwen_drafts_and_original_policy_cleanup(self):
        values = self.qwen_completion_fixture()
        self.assertIs(RECEIVER.validate_qwen_completion(*values), values[2])
        self.assertFalse((self.root / "voice-selected").exists())

    def test_unsettled_qwen_or_unrestored_rules_cannot_admit_voice_preparation(self):
        for section, key, value in (
            (0, "status", "FAIL"), (0, "actual_model_calls", 1),
            (0, "separately_submitted_saved_drafts", 1), (0, "original_family_stopped", False),
            (0, "plan_sha256", "0" * 64), (1, "operation", "native-core"),
            (1, "cleanup_errors", ["Explicit original cleanup failure"]),
            (1, "removed_rule_names", ["same"] * 5),
            (1, "native_server", []), (1, "final_persistent_profiles", []),
        ):
            values = self.qwen_completion_fixture()
            values[section][key] = value
            with self.subTest(section=section, key=key), self.assertRaises(ValueError):
                RECEIVER.validate_qwen_completion(*values)

    def voice_input_fixture(self):
        work = self.root / "voice-selected"
        result = {"schema": "resonance.canonical-voice-inputs/1", "status": "INPUTS_PREPARED",
            "acquisition_commit": "4658ac9ef4ced69ac942e8ba5a32c1686402711c",
            "acquisition_tree": "8e6340a495ad27fce4425f568c282568047a6c92",
            "helper_consumer": "4fb660975d74a13e4d20b484bfb60d2715fb83b4",
            "helper_consumer_tree": "b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c",
            "omnivoice_inference": "NOT_RUN", "reference_generation": "NOT_REPEATED",
            "personal_recording": "NOT_USED", "input_seconds": 3600,
            "inputs": {
                "artifact": str(work / "input-observations/producer-original.zip"),
                "reference": str(work / "input-observations/original-public-reference/public_piper_reference_24000.wav"),
                "model": str(work / "inputs/public-models/omnivoice-base-Q4_K_M.gguf"),
                "tokenizer": str(work / "inputs/public-models/omnivoice-tokenizer-Q4_K_M.gguf"),
                "ffmpeg_runtime": str(work / "ffmpeg")},
            "ffmpeg": {"path": str(work / "ffmpeg/ffmpeg.exe"),
                "sha256": "3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf",
                "native_validation": "PASS"}}
        return result, work

    def test_fixed_original_public_inputs_do_not_authorize_another_reference_or_path(self):
        result, work = self.voice_input_fixture()
        self.assertIs(RECEIVER.validate_voice_inputs(result, work), result)
        for field in result["inputs"]:
            changed = copy.deepcopy(result)
            changed["inputs"][field] = str(self.root / "other-owner-file")
            with self.subTest(field=field), self.assertRaises(ValueError):
                RECEIVER.validate_voice_inputs(changed, work)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_foreign_public_input_authority_or_unverified_media_is_refused(self):
        for field, value in (
            ("status", "FAIL"), ("acquisition_commit", "0" * 40),
            ("helper_consumer", "0" * 40), ("reference_generation", "REPEATED"),
            ("personal_recording", "USED"), ("input_seconds", 7200),
            ("ffmpeg", {"native_validation": "NOT_RUN"}),
        ):
            result, work = self.voice_input_fixture()
            result[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                RECEIVER.validate_voice_inputs(result, work)

    def voice_result_fixture(self, mode):
        qwen = {"path": str(self.root / "qwen-selected/selected-fields-qualify/qualification.json"),
                "bytes": 12, "sha256": "d" * 64}
        result = {"schema": "resonance.omnivoice-drafts.installed/1", "status": "PASS",
            "mode": mode, "source_commit": RECEIVER.SOURCE_COMMIT, "source_tree": RECEIVER.SOURCE_TREE,
            "held_contexts_exited": True, "source_after_equal": True,
            "installed_before": {"python_files": 480, "explicit_inert": True},
            "installed_after": {"python_files": 480, "explicit_inert": True}}
        if mode == "prepare":
            result["toolkit_preparation"] = {
                "status": "LOCAL_TOOLKIT_PREPARED", "runtime_family": "resonance-omnivoice-avx2-fma-v1",
                "native_execution": "NOT_RUN", "profile_registration": "NOT_RUN"}
        else:
            result.update(qwen_qualification=qwen, prior_qwen_projects_unchanged=True,
                owned_families_settled=True, toolkit_unchanged=True, ffmpeg_unchanged=True,
                reader={"status": "PASS", "stop_owned_family_settled": True,
                        "state_reopen_without_synthesis": True},
                drafts=[{"status": "PASS", "locale": locale, "render_completed": True,
                         "cached_reopen_no_native": True, "source_project_unchanged": True}
                        for locale in ("en", "uk")],
                external_socket_before={"external_socket": "DENIED", "winerror": 10013},
                external_socket_after={"external_socket": "DENIED", "winerror": 10013})
        return result, qwen

    def test_installed_toolkit_preparation_is_separate_from_registration_and_inference(self):
        result, _ = self.voice_result_fixture("prepare")
        self.assertIs(RECEIVER.validate_voice_result(result, "prepare"), result)
        for field, value in (("runtime_family", "legacy-omnivoice"), ("native_execution", "RUN"),
                             ("profile_registration", "RUN"), ("status", "PARTIAL")):
            changed = copy.deepcopy(result)
            changed["toolkit_preparation"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                RECEIVER.validate_voice_result(changed, "prepare")

    def test_voice_refuses_other_installation_or_incomplete_held_closure(self):
        for mode in ("prepare", "qualify"):
            for field, value in (("held_contexts_exited", False), ("source_after_equal", False),
                    ("source_commit", "0" * 40), ("installed_after", {"python_files": 479})):
                result, qwen = self.voice_result_fixture(mode)
                result[field] = value
                with self.subTest(mode=mode, field=field), self.assertRaises(ValueError):
                    RECEIVER.validate_voice_result(result, mode, qwen=qwen)
        result, qwen = self.voice_result_fixture("qualify")
        result["installed_before"] = result["installed_after"] = {"python_files": True}
        with self.assertRaises(ValueError):
            RECEIVER.validate_voice_result(result, "qualify", qwen=qwen)

    def test_actual_voice_result_binds_two_preserved_drafts_reader_stop_and_cache(self):
        result, qwen = self.voice_result_fixture("qualify")
        self.assertIs(RECEIVER.validate_voice_result(result, "qualify", qwen=qwen), result)
        for field in ("render_completed", "cached_reopen_no_native", "source_project_unchanged"):
            changed = copy.deepcopy(result)
            changed["drafts"][1][field] = False
            with self.subTest(field=field), self.assertRaises(ValueError):
                RECEIVER.validate_voice_result(changed, "qualify", qwen=qwen)
        for field in ("stop_owned_family_settled", "state_reopen_without_synthesis"):
            changed = copy.deepcopy(result)
            changed["reader"][field] = False
            with self.subTest(field=field), self.assertRaises(ValueError):
                RECEIVER.validate_voice_result(changed, "qualify", qwen=qwen)
        changed = copy.deepcopy(result)
        changed["drafts"][1]["locale"] = "en"
        with self.assertRaises(ValueError):
            RECEIVER.validate_voice_result(changed, "qualify", qwen=qwen)

    def test_changed_qwen_voice_inputs_or_missing_actual_denial_cannot_report_pass(self):
        for field, value in (("qwen_qualification", {"sha256": "0" * 64}),
                ("prior_qwen_projects_unchanged", False), ("owned_families_settled", False),
                ("toolkit_unchanged", False), ("ffmpeg_unchanged", False),
                ("external_socket_before", {"external_socket": "CONNECTED", "winerror": None}),
                ("external_socket_after", {"external_socket": "DENIED", "winerror": True})):
            result, qwen = self.voice_result_fixture("qualify")
            result[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                RECEIVER.validate_voice_result(result, "qualify", qwen=qwen)


if __name__ == "__main__":
    unittest.main()
