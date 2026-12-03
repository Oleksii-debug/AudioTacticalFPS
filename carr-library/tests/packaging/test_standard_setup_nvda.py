"""Bounded real-file and observation contracts; no native/NVDA execution claim."""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import runpy
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

PROJECT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("setup_nvda_contract_subject",
                                             PROJECT / "scripts/windows_setup_nvda_smoke.py")
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)
RETENTION = runpy.run_path(str(PROJECT / "scripts/retain_standard_setup.py"))


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def digest(raw):
    return subject.sha256(raw).hexdigest()


class StandardSetupNvdaContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def fixture(self, *, owner_change=None, lifecycle_change=None, evidence_change=None, extra=None):
        setup = self.root / ("ResonanceSetup-" + subject.APP_COMMIT[:12] + ".exe")
        setup.write_bytes(b"Public synthetic setup identity; never executed.")
        setup_row = {"name": setup.name, "bytes": setup.stat().st_size, "sha256": digest(setup.read_bytes())}
        manifest = {"source_commit": subject.APP_COMMIT, "source_tree": subject.APP_TREE,
                    **dict.fromkeys(("bundled_python", "bundled_ocr", "bundled_model", "bundled_launcher",
                                     "bundled_native_runtime", "bundled_audio_runtime"), True)}
        manifest_raw = encoded(manifest)
        manifest_sha = digest(manifest_raw)
        tool = {"schema": 1, "version": "6.7.4",
                "archive_sha256": "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c",
                "upstream_signature": "Valid", "publisher": "Pyrsys B.V."}
        common = {"source_commit": subject.APP_COMMIT, "release_status": "unsigned-private-candidate",
                  "authenticode_verified": False, "nvda_verified": False,
                  "bundle_manifest_sha256": manifest_sha, "setup_sha256": setup_row["sha256"]}
        build = {**common, "schema": 1, "status": "BUILT_NOT_INSTALLED", "toolchain": tool}
        lifecycle = {**common, "schema": 1, "status": "PASS",
                     **dict.fromkeys(RETENTION["LIFECYCLE"], True),
                     "unprivileged_account_qualification": "NOT_RUN", "native_network_trace": "NOT_RUN"}
        if lifecycle_change:
            lifecycle.update(lifecycle_change)
        proof = {"source_commit": subject.APP_COMMIT, "source_tree": subject.APP_TREE,
                 "required_runtime_files": 474, "payload_files": 546, "wheel_sha256": "f" * 64}
        delivery = {"source_commit": subject.APP_COMMIT, "source_tree": subject.APP_TREE,
                    "status": "PASS", "third_party_dependencies": 55,
                    "prior_full_platform_manifest_sha256": manifest_sha,
                    **dict.fromkeys(RETENTION["DELIVERY"], "PASS"),
                    "installed_semantic_cases": 10, "actual_ukrainian_desktop_checks": 8,
                    "every_transferred_file_identical_in_accepted_full_platform": True,
                    "every_transferred_file_identical_in_tested_installation": True,
                    "signed_release": "NOT_RUN", "nvda_audio_listening": "NOT_RUN",
                    "human_nvda_acceptance": "NOT_RUN", "first_party_wheel_sha256": proof["wheel_sha256"],
                    "native_academic_publication_editions": {"en": {"status": "PASS"}, "uk": {"status": "PASS"}},
                    "nvda_research_generated_text": {"en": {"status": "PASS"}, "uk": {"status": "PASS"}}}
        members = {
            "setup-build.json": encoded(build), "bundle-manifest.json": manifest_raw,
            "toolchain-receipt.json": encoded(tool),
            "gates/ci-results/standard-installer/result.json": encoded(lifecycle),
            "delivery/application-installation-qualification.json": encoded(delivery),
            "gates/empty-native-output.log": b"",
        }
        owner = {"schema": 1, "status": "PASS", "source_commit": subject.APP_COMMIT,
                 "source_tree": subject.APP_TREE, "installer_nvda_verified": False,
                 "authenticode_verified": False, "human_nvda_acceptance": "NOT_RUN",
                 "audio_listening": "NOT_RUN", "setup": setup_row,
                 "source_wheel": proof, "complete_bundle_manifest_sha256": manifest_sha,
                 "original_lifecycle": lifecycle,
                 "evidence": {name: {"bytes": len(raw), "sha256": digest(raw)} for name, raw in members.items()}}
        if owner_change:
            owner_change(owner)
        if evidence_change:
            evidence_change(members)
        members["setup-owner-qualification.json"] = encoded(owner)
        if extra:
            members.update(extra)
        archive = self.root / "qualification.zip"
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as packed:
            for name, raw in members.items():
                packed.writestr(name, raw)
        args = SimpleNamespace(setup=setup, setup_bytes=setup_row["bytes"], setup_sha256=setup_row["sha256"],
                               qualification=archive, qualification_bytes=archive.stat().st_size,
                               qualification_sha256=digest(archive.read_bytes()))
        return args, owner

    def test_complete_original_evidence_is_read_as_data_without_changing_its_scope(self):
        args, owner = self.fixture()
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        result = subject.retained_inputs(args, RETENTION)
        self.assertEqual(result["original"], owner)
        self.assertIs(result["original"]["installer_nvda_verified"], False)
        self.assertEqual(result["archive_inventory"]["gates/empty-native-output.log"]["bytes"], 0)
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.root.iterdir()})

    def test_changed_compiled_setup_is_refused_before_any_native_operation(self):
        args, _ = self.fixture()
        args.setup.write_bytes(b"Changed synthetic setup.")
        with self.assertRaisesRegex(AssertionError, "compiled Setup"):
            subject.retained_inputs(args, RETENTION)

    def test_changed_outer_evidence_digest_is_refused(self):
        args, _ = self.fixture()
        args.qualification_sha256 = "0" * 64
        with self.assertRaisesRegex(AssertionError, "qualification archive"):
            subject.retained_inputs(args, RETENTION)

    def test_repacked_member_tamper_cannot_inherit_the_original_member_receipt(self):
        args, _ = self.fixture(evidence_change=lambda members: members.update(
            {"gates/empty-native-output.log": b"inserted text"}))
        with self.assertRaisesRegex(AssertionError, "complete original retained evidence"):
            subject.retained_inputs(args, RETENTION)

    def test_another_application_or_prior_nvda_claim_cannot_be_relabelled(self):
        for field, value in (("source_commit", "0" * 40), ("source_tree", "1" * 40),
                             ("installer_nvda_verified", True), ("human_nvda_acceptance", "PASS")):
            with self.subTest(field=field), TemporaryDirectory() as directory:
                original = self.root
                try:
                    self.root = Path(directory)
                    args, _ = self.fixture(owner_change=lambda row: row.update({field: value}))
                    with self.assertRaisesRegex(AssertionError, "original private Setup scope"):
                        subject.retained_inputs(args, RETENTION)
                finally:
                    self.root = original

    def test_all_original_lifecycle_gates_remain_mandatory(self):
        args, _ = self.fixture(lifecycle_change={"actual_repair": False})
        with self.assertRaisesRegex(ValueError, "Every original actual Setup lifecycle"):
            subject.retained_inputs(args, RETENTION)

    def test_unknown_and_case_aliased_evidence_members_are_refused(self):
        for name in ("gates/new-unadmitted.log", "GATES/empty-native-output.log"):
            with self.subTest(name=name), TemporaryDirectory() as directory:
                original = self.root
                try:
                    self.root = Path(directory)
                    args, _ = self.fixture(extra={name: b"synthetic"})
                    with self.assertRaisesRegex(AssertionError, "Duplicate|complete original"):
                        subject.retained_inputs(args, RETENTION)
                finally:
                    self.root = original

    def test_zip_paths_and_nonordinary_types_are_never_extracted_or_executed(self):
        for name in ("../outside", "/absolute", "C:/drive", "a\\b", "a/./b", "dir/"):
            with self.subTest(name=name):
                with self.assertRaises(AssertionError):
                    subject.ordinary_member(zipfile.ZipInfo(name))
        linked = zipfile.ZipInfo("link")
        linked.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaisesRegex(AssertionError, "Unsafe"):
            subject.ordinary_member(linked)
        encrypted = zipfile.ZipInfo("encrypted")
        encrypted.flag_bits = 1
        with self.assertRaises(AssertionError):
            subject.ordinary_member(encrypted)
        self.assertEqual(list(self.root.iterdir()), [])

    def speech(self, text="Install", **changes):
        row = {"sequence": 1, "kind": "generated_speech", "pid": 77, "synth": "silence",
               "text": text, "focus": {"process_id": 88, "window_handle": 99, "role": "BUTTON", "name": "Install"}}
        for name, value in changes.items():
            if name in row["focus"]:
                row["focus"][name] = value
            else:
                row[name] = value
        return row

    def test_only_actual_current_owned_nvda_generated_speech_can_satisfy_a_target(self):
        expected = dict(nvda_pid=77, setup_pid=88, hwnd=99, required=("Install",), role="BUTTON", name="Install")
        row = self.speech()
        self.assertEqual(subject.speech_match([row], **expected), [row])
        for changes in ({"pid": 78}, {"process_id": 89}, {"window_handle": 100},
                        {"role": "PANE"}, {"name": "Install another program"}, {"synth": "espeak"}, {"kind": "focus"}, {"text": "Cancel"}):
            with self.subTest(changes=changes):
                self.assertEqual(subject.speech_match([self.speech(**changes)], **expected), [])

    def observed(self):
        raw, events, observations = b"", [], []
        for index, key in enumerate(subject.REQUIRED_OBSERVATIONS):
            a, c = len(raw), len(events)
            raw += b"Input: kb(desktop):NVDA+tab\n"
            event = self.speech()
            event["sequence"] = index + 1
            events.append(event)
            observations.append({"key": key, "log_start": a, "log_end": len(raw),
                "events_start": c, "events_end": len(events), "gesture": "nvda+tab",
                "nvda_pid": 77, "setup_pid": 88, "hwnd": 99, "required": ["Install"],
                "role": "BUTTON", "name": "Install", "native_foreground": "PASS", "owned_process": "PASS",
                "generated_speech": [event]})
        return {"observations": observations}, raw, events

    def test_complete_retained_input_and_speech_ranges_rederive_every_observation(self):
        report, raw, events = self.observed()
        subject.verify_observations(report, raw, events)
        for change in ("wrong-query", "stale-range", "wrong-speech", "missing-step"):
            with self.subTest(change=change):
                copied, copied_raw, copied_events = copy.deepcopy(report), raw, copy.deepcopy(events)
                if change == "wrong-query":
                    copied_raw = raw.replace(b"NVDA+tab", b"control", 1)
                elif change == "stale-range":
                    copied["observations"][1]["events_start"] = 0
                elif change == "wrong-speech":
                    copied_events[-1]["text"] = "Unrelated spoken text"
                else:
                    copied["observations"].pop()
                with self.assertRaises(AssertionError):
                    subject.verify_observations(copied, copied_raw, copied_events)

    def test_partial_event_tail_is_retried_but_complete_invalid_or_reordered_rows_fail(self):
        path = self.root / "events.jsonl"
        first = self.speech()
        path.write_bytes(encoded(first) + b'{"sequence":')
        self.assertEqual(subject.event_rows(path), [first])
        path.write_bytes(encoded(first) + b'{"sequence":\n')
        with self.assertRaises(json.JSONDecodeError):
            subject.event_rows(path)
        path.write_bytes(encoded({**first, "sequence": 2}))
        with self.assertRaisesRegex(AssertionError, "sequence"):
            subject.event_rows(path)

    def test_exclusive_report_and_hardlink_admission_keep_existing_bytes(self):
        path = self.root / "retained.json"
        path.write_bytes(b"Existing unrelated bytes")
        with self.assertRaises(FileExistsError):
            subject.save(path, {"status": "PASS"})
        self.assertEqual(path.read_bytes(), b"Existing unrelated bytes")
        link = self.root / "linked.json"
        os.link(path, link)
        with self.assertRaisesRegex(AssertionError, "ordinary"):
            subject.file_hash(path, 1024)
        self.assertEqual(path.read_bytes(), link.read_bytes())

    def test_native_callback_errors_escape_ctypes_instead_of_becoming_a_partial_inventory(self):
        native = subject.Native.__new__(subject.Native)
        native.callback = lambda function: function
        native.child = SimpleNamespace(_process_ids=lambda: (88,))
        native.api = SimpleNamespace(IsWindowVisible=lambda hwnd: True,
                                     EnumWindows=lambda callback, _: callback(123, 0))
        native.pid = lambda hwnd: (_ for _ in ()).throw(RuntimeError("Native identity failed"))
        with self.assertRaisesRegex(RuntimeError, "Native identity failed"):
            native.roots()
        native.owned = lambda root: 88
        native.api.EnumChildWindows = lambda root, callback, _: [callback(i, 0) for i in range(513)]
        with self.assertRaisesRegex(AssertionError, "inventory exceeds"):
            native.controls(123)

    def test_disabled_native_tab_target_fails_before_any_keyboard_action(self):
        observer = subject.Observer.__new__(subject.Observer)
        observer.native = SimpleNamespace(control=lambda *args: {
            "enabled": False, "style": 0x10000, "hwnd": 123})
        with patch.dict("sys.modules", {"wx": SimpleNamespace(WXK_TAB=9)}):
            with self.assertRaisesRegex(AssertionError, "enabled native Tab stop"):
                observer.tab_to(123, lambda row: True)

    def test_cancel_and_finish_are_distinct_required_keyboard_observations(self):
        report, _, _ = self.observed()
        for key in ("cancel-default-no", "cancel-message", "cancel-yes", "install-progress", "finish"):
            with self.subTest(key=key):
                copied = copy.deepcopy(report)
                copied["observations"] = [row for row in copied["observations"] if row["key"] != key]
                with self.assertRaisesRegex(AssertionError, "complete actual wizard"):
                    subject.required_complete(copied["observations"])

    def test_native_api_construction_failure_stops_setup_before_its_log_closes(self):
        state = {}
        child = object()
        def launch(*args, **kwargs):
            state["stream"] = kwargs["stdout"]
            self.assertFalse(state["stream"].closed)
            return child
        def stop(value):
            self.assertIs(value, child)
            self.assertFalse(state["stream"].closed)
            state["stopped"] = True
        modules = {
            "carr_library": SimpleNamespace(__path__=[]),
            "carr_library.audio": SimpleNamespace(__path__=[]),
            "carr_library.audio.windows_job": SimpleNamespace(JobProcess=launch),
            "carr_library.audio.capture_types": SimpleNamespace(AudioCleanupPending=type("Pending", (Exception,), {})),
        }
        with patch.dict("sys.modules", modules), patch.object(
                subject, "Native", side_effect=RuntimeError("native API initialization failed")):
            with self.assertRaisesRegex(RuntimeError, "native API initialization failed"):
                with subject.setup_process(self.root / "setup.exe", self.root / "new-install",
                                           self.root, "constructor-failure", {"stop_owned_process": stop}):
                    self.fail("The native constructor failure must not admit a body.")
        self.assertTrue(state["stopped"])
        self.assertTrue(state["stream"].closed)

    def test_native_mnemonics_are_removed_without_changing_literal_ampersands(self):
        self.assertEqual(subject.caption("< &Back"), "< Back")
        self.assertEqual(subject.caption("N&o"), "No")
        self.assertEqual(subject.caption("Files && folders"), "Files & folders")


if __name__ == "__main__":
    unittest.main()
