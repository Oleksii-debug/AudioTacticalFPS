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
                 "required_runtime_files": 475, "payload_files": 547, "wheel_sha256": "f" * 64}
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
        row = {"sequence": 1, "kind": "generated_speech", "pid": 77, "synth": "SpeechSpySynthDriver",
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
                        {"role": "PANE"}, {"name": "Install another program"}, {"synth": "silence"}, {"kind": "focus"}, {"text": "Cancel"}):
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


class ExitConfirmationSelectionContracts(unittest.TestCase):
    def fixture(self, *, frames=None, foreground=30):
        message = ("Setup is not complete. If you exit now, the program will not be installed."
                   "\r\n\r\nYou may run Setup again at another time to complete the installation."
                   "\r\n\r\nExit Setup?")
        windows = {
            10: {"class": "TWizardForm", "title": "Setup - Resonance version 0.2.0.dev3",
                 "enabled": True, "owned": True, "controls": []},
            20: {"class": "TApplication", "title": "Setup",
                 "enabled": True, "owned": True, "controls": []},
            30: {"class": "#32770", "title": "Exit Setup", "enabled": True, "owned": True,
                 "controls": [
                     {"class": "Button", "text": "&Yes", "enabled": True, "hwnd": 31},
                     {"class": "Button", "text": "&No", "enabled": True, "hwnd": 32},
                     {"class": "Static", "text": message, "enabled": True, "hwnd": 33},
                 ]},
        }
        state = {"frames": frames or [[30]], "reads": 0, "foreground": foreground,
                 "foreground_requests": [], "control_reads": []}
        native = subject.Native.__new__(subject.Native)
        def owned(hwnd):
            subject.require(windows[hwnd]["owned"], "The native window is outside the exact owned Setup job.")
            return 88
        def roots():
            value = state["frames"][min(state["reads"], len(state["frames"]) - 1)]
            state["reads"] += 1
            return value
        def controls(hwnd):
            owned(hwnd)
            state["control_reads"].append(hwnd)
            return windows[hwnd]["controls"]
        def foreground_request(hwnd):
            state["foreground_requests"].append(hwnd)
            return True
        native.owned, native.roots, native.controls = owned, roots, controls
        native.name = lambda hwnd: windows[hwnd]["class"]
        native.text = lambda hwnd: windows[hwnd]["title"]
        native.api = SimpleNamespace(
            IsWindowEnabled=lambda hwnd: windows[hwnd]["enabled"],
            GetForegroundWindow=lambda: state["foreground"],
            SetForegroundWindow=foreground_request)
        observer = subject.Observer.__new__(subject.Observer)
        observer.native, observer.report = native, {}
        def wait(predicate, seconds, message):
            self.assertGreater(seconds, 0)
            for _ in range(4):
                value = predicate()
                if value:
                    return value
            raise AssertionError(message)
        observer.wait = wait
        return observer, native, windows, state

    def test_exact_confirmation_requires_enabled_unique_buttons_and_complete_question(self):
        observer, native, windows, state = self.fixture()
        self.assertTrue(native.exit_confirmation(30))
        variants = ("disabled-root", "wrong-title", "missing-yes", "duplicate-no",
                    "disabled-no", "wrong-button-class", "wrong-question")
        for variant in variants:
            with self.subTest(variant=variant):
                observer, native, windows, state = self.fixture()
                target = windows[30]
                if variant == "disabled-root":
                    target["enabled"] = False
                elif variant == "wrong-title":
                    target["title"] = "Exit another application"
                elif variant == "missing-yes":
                    target["controls"].pop(0)
                elif variant == "duplicate-no":
                    target["controls"].append(dict(target["controls"][1], hwnd=34))
                elif variant == "disabled-no":
                    target["controls"][1]["enabled"] = False
                elif variant == "wrong-button-class":
                    target["controls"][0]["class"] = "Static"
                else:
                    target["controls"][2]["text"] = "Do you want to delete a document?"
                self.assertFalse(native.exit_confirmation(30))
                self.assertEqual(state["foreground_requests"], [])

    def test_foreign_process_identity_is_refused_before_confirmation_or_focus(self):
        observer, native, windows, state = self.fixture()
        windows[30]["owned"] = False
        with self.assertRaisesRegex(AssertionError, "outside the exact owned Setup job"):
            observer.root(wizard=False, seconds=10)
        self.assertEqual(state["control_reads"], [])
        self.assertEqual(state["foreground_requests"], [])
        self.assertEqual(observer.report, {})

    def test_transient_owned_application_window_is_not_selected_before_actual_confirmation(self):
        observer, native, windows, state = self.fixture(frames=[[10, 20], [10, 20, 30]])
        self.assertEqual(observer.root(wizard=False, seconds=10), 30)
        self.assertEqual(state["reads"], 2)
        self.assertNotIn(20, state["control_reads"])
        self.assertEqual(state["foreground_requests"], [])
        self.assertEqual(observer.report["native_root_selections"], [{
            "wizard": False, "hwnd": 30, "class": "#32770", "title": "Exit Setup",
            "setup_pid": 88, "foreground_before": 30}])

    def test_two_exact_owned_confirmations_remain_ambiguous(self):
        observer, native, windows, state = self.fixture(frames=[[30, 40]])
        windows[40] = copy.deepcopy(windows[30])
        with self.assertRaisesRegex(AssertionError, "ownership is ambiguous"):
            observer.root(wizard=False, seconds=10)
        self.assertEqual(state["foreground_requests"], [])
        self.assertEqual(observer.report, {})

    def test_confirmation_still_requires_real_foreground_after_a_positive_request(self):
        observer, native, windows, state = self.fixture(foreground=99)
        with self.assertRaisesRegex(AssertionError, "did not receive foreground"):
            observer.root(wizard=False, seconds=10)
        self.assertEqual(state["foreground_requests"], [30])
        selected = observer.report["native_root_selections"]
        self.assertEqual(len(selected), 1)
        self.assertEqual((selected[0]["hwnd"], selected[0]["foreground_before"]), (30, 99))

    def test_wizard_class_path_keeps_its_original_admission_without_confirmation_buttons(self):
        observer, native, windows, state = self.fixture(frames=[[20, 10]], foreground=10)
        def unexpected(root):
            self.fail("The original TWizardForm path must not require confirmation controls.")
        native.exit_confirmation = unexpected
        self.assertEqual(observer.root(wizard=True), 10)
        self.assertEqual(state["foreground_requests"], [])
        self.assertEqual(observer.report["native_root_selections"][0]["class"], "TWizardForm")



class NvdaFocusSynchronizationContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.fixture_number = 0

    def tearDown(self):
        self.temporary.cleanup()

    def fixture(self, *, initial=None, ready_after=None, reply_hwnd=200):
        self.fixture_number += 1
        work = self.root / str(self.fixture_number)
        work.mkdir()
        log, events = work / "nvda.log", work / "events.jsonl"
        log.write_bytes(b"")
        events.write_bytes(b"")
        state = SimpleNamespace(now=10.0, sequence=0, foreground=100, hwnd=200,
                                alive=True, ready_after=ready_after, ready_written=False,
                                actions=[], on_sleep=lambda: None)
        def append(row):
            state.sequence += 1
            with events.open("ab") as stream:
                stream.write(encoded({"sequence": state.sequence, **row}))
        def focus(pid=77, process_id=88, hwnd=200, states=("FOCUSED",), kind="focus"):
            append({"kind": kind, "pid": pid, "process_id": process_id,
                    "window_handle": hwnd, "states": list(states)})
        if initial is None:
            focus(hwnd=100, states=("FOCUSABLE",))
        else:
            for row in initial:
                focus(**row)
        def sleep(seconds):
            state.now += seconds
            if (state.ready_after is not None and not state.ready_written
                    and state.now >= 10.0 + state.ready_after):
                focus()
                state.ready_written = True
            state.on_sleep()
        timing = SimpleNamespace(monotonic=lambda: state.now, sleep=sleep)
        def foreground(root):
            subject.require(root == 100 and state.foreground == root, "The wizard lost native foreground.")
            return 88
        def owned(root):
            subject.require(root == 100 and state.alive, "The retained native process is not alive.")
            return 88
        def down(key):
            state.actions.append(("down", key, state.now))
            return True
        def char(key):
            state.actions.append(("query", key, state.now))
            self.assertEqual(key, wx.WXK_TAB)
            with log.open("ab") as stream:
                stream.write(b"Input: kb(desktop):NVDA+tab\n")
            append({"kind": "generated_speech", "pid": 77, "synth": "SpeechSpySynthDriver",
                    "text": "Select Destination Location Resonance",
                    "focus": {"process_id": 88, "window_handle": reply_hwnd}})
            return True
        def up(key):
            state.actions.append(("up", key, state.now))
            return True
        wx = SimpleNamespace(WXK_INSERT=45, WXK_TAB=9)
        observer = subject.Observer.__new__(subject.Observer)
        observer.native = SimpleNamespace(foreground=foreground, focus=lambda root: state.hwnd, owned=owned)
        observer.nvda_child = SimpleNamespace(pid=77)
        observer.nvda_tools = {"read_log": lambda path: path.read_bytes()}
        observer.log, observer.events = log, events
        observer.last_query, observer.deadline = 0, 100.0
        observer.simulator = SimpleNamespace(KeyDown=down, Char=char, KeyUp=up)
        observer.report = {"observations": []}
        observer.live = lambda: None
        def query():
            with patch.object(subject, "time", timing), patch.dict("sys.modules", {"wx": wx}):
                observer.query(100, "destination-page", ("Select Destination Location", "Resonance"), hwnd=200)
        return observer, state, query

    def test_focused_query_retains_its_successful_snapshot_when_more_evidence_arrives(self):
        observer, state, query = self.fixture(initial=[{"hwnd": 200}])
        original_match = subject.speech_match
        appended = []
        def match_then_append(rows, **arguments):
            selected = original_match(rows, **arguments)
            if selected and not appended:
                late = copy.deepcopy(selected[-1])
                late.update(sequence=late["sequence"] + 1, text="Later owned control speech")
                with observer.events.open("ab") as stream:
                    stream.write(encoded(late))
                with observer.log.open("ab") as stream:
                    stream.write(b"Input: kb(desktop):NVDA+tab\n")
                appended.append(late)
            return selected
        with patch.object(subject, "speech_match", side_effect=match_then_append):
            query()
        item = observer.report["observations"][0]
        raw, events = observer.log.read_bytes(), subject.event_rows(observer.events)
        self.assertEqual(len(appended), 1)
        self.assertEqual(item["events_end"], len(events) - 1)
        self.assertEqual(item["log_end"], len(raw) // 2)
        self.assertNotIn(appended[0], item["generated_speech"])
        with patch.object(subject, "REQUIRED_OBSERVATIONS", ("destination-page",)):
            subject.verify_observations(observer.report, raw, events)
            for field, end, message in (
                    ("events_end", len(events), "Retained actual NVDA speech differs"),
                    ("log_end", len(raw), "Retained NVDA query evidence differs")):
                bad = copy.deepcopy(observer.report)
                bad["observations"][0][field] = end
                with self.subTest(field=field), self.assertRaisesRegex(AssertionError, message):
                    subject.verify_observations(bad, raw, events)

    def test_dialog_to_edit_focus_settles_before_the_single_focused_control_query(self):
        observer, state, query = self.fixture(ready_after=.125)
        query()
        actions = [row for row in state.actions if row[0] == "query"]
        self.assertEqual(len(actions), 1)
        self.assertGreaterEqual(actions[0][2], 10.125)
        self.assertLess(actions[0][2], 12.0)
        self.assertEqual([row[0] for row in state.actions], ["down", "query", "up"])
        self.assertEqual(len(observer.report["observations"]), 1)
        self.assertEqual(observer.report["observations"][0]["hwnd"], 200)
        self.assertEqual(observer.report["observations"][0]["generated_speech"][0]["focus"]["window_handle"], 200)

    def test_wrong_or_stale_nvda_focus_cannot_authorize_any_keyboard_query(self):
        variants = [
            [{"pid": 78}],
            [{"process_id": 89}],
            [{"hwnd": 201}],
            [{"states": ["FOCUSABLE"]}],
            [{"kind": "generated_speech"}],
            [{}, {"process_id": 89}],
        ]
        for initial in variants:
            with self.subTest(initial=initial):
                observer, state, query = self.fixture(initial=initial)
                with self.assertRaisesRegex(AssertionError, "exact native focus did not settle"):
                    query()
                self.assertEqual(state.actions, [])
                self.assertEqual(observer.report["observations"], [])
                self.assertLessEqual(state.now, 12.026)

    def test_foreground_native_focus_and_live_owner_are_rechecked_during_settling(self):
        for field, value, message in (("foreground", 999, "lost native foreground"),
                                      ("hwnd", 999, "Native focus changed"),
                                      ("alive", False, "not alive")):
            with self.subTest(field=field):
                observer, state, query = self.fixture()
                state.on_sleep = lambda: setattr(state, field, value)
                with self.assertRaisesRegex(AssertionError, message):
                    query()
                self.assertEqual(state.actions, [])
                self.assertEqual(observer.report["observations"], [])

    def test_existing_query_spacing_remains_required_after_exact_focus_is_ready(self):
        observer, state, query = self.fixture(initial=[{}])
        observer.last_query = state.now
        query()
        action = next(row for row in state.actions if row[0] == "query")
        self.assertGreaterEqual(action[2], 10.9)
        self.assertLess(action[2], 12.0)
        self.assertEqual(len(observer.report["observations"]), 1)

    def test_focus_after_the_original_two_second_bound_does_not_trigger_a_late_query(self):
        observer, state, query = self.fixture(ready_after=2.1)
        with self.assertRaisesRegex(AssertionError, "exact native focus did not settle"):
            query()
        self.assertFalse(state.ready_written)
        self.assertEqual(state.actions, [])
        self.assertLessEqual(state.now, 12.026)

    def test_root_window_speech_still_cannot_replace_the_exact_focused_child_receipt(self):
        observer, state, query = self.fixture(initial=[{}], reply_hwnd=100)
        with self.assertRaisesRegex(AssertionError, "exact owned wizard state: destination-page"):
            query()
        self.assertEqual([row[0] for row in state.actions], ["down", "query", "up"])
        self.assertEqual(observer.report["observations"], [])
        self.assertGreaterEqual(state.now, 20.0)
        self.assertLessEqual(state.now, 20.026)



class ReadonlySummarySelectionContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.fixture_number = 0

    def tearDown(self):
        self.temporary.cleanup()

    def fixture(self):
        self.fixture_number += 1
        work = self.root / str(self.fixture_number)
        work.mkdir()
        log, events = work / "nvda.log", work / "events.jsonl"
        log.write_bytes(b"Input: kb(desktop):control+home\nInput: kb(desktop):control+shift+end\n")
        events.write_bytes(b"")
        target = r"D:\Resonance Україна Ω" + "\U0001f600"
        content = "Destination location:\r\n      " + target + "\r\n"
        memo = {"hwnd": 200, "class": "TNewMemo", "enabled": True,
                "style": 0x10800, "text": content}
        state = SimpleNamespace(now=10.0, foreground=100, hwnd=200, alive=True,
                                current=dict(memo), positions=(7, 7), pending=None,
                                delays=[.125, .125], emit=True, complete=True,
                                wrong_gesture=None, refuse=None, refuse_up=None, raise_char=False,
                                preparations=[], queries=[],
                                actions=[], sequence=0, on_sleep=lambda: None)
        def append(row):
            state.sequence += 1
            with events.open("ab") as stream:
                stream.write(encoded({"sequence": state.sequence, **row}))
        focus = {"process_id": 88, "window_handle": 200, "role": "EDITABLETEXT",
                 "states": ["FOCUSED", "READONLY", "MULTILINE"]}
        append({"kind": "focus", "pid": 77, **focus})
        def owned(hwnd):
            subject.require(hwnd in (100, 200) and state.alive, "The retained native process is not alive.")
            return 88
        def foreground(root):
            subject.require(root == 100 and state.foreground == root, "The wizard lost native foreground.")
            return owned(root)
        def control(root, predicate):
            foreground(root)
            self.assertTrue(predicate(state.current))
            return dict(state.current)
        def sleep(seconds):
            state.now += seconds
            state.on_sleep()
            pending = state.pending
            if pending is not None and state.now >= pending["due"]:
                if state.complete:
                    state.positions = pending["selection"]
                if state.emit:
                    with log.open("ab") as stream:
                        stream.write(("Input: kb(desktop):" + pending["gesture"] + "\n").encode())
                state.pending = None
        wx = SimpleNamespace(WXK_HOME=313, WXK_END=312, MOD_CONTROL=2, MOD_SHIFT=4,
                             WXK_INSERT=45, WXK_TAB=9, WXK_CONTROL=308, WXK_SHIFT=306)
        units = len(content.encode("utf-16-le")) // 2
        def char(key, modifiers=0):
            state.actions.append(("char", key, modifiers, state.now))
            if modifiers:
                number = len(state.preparations)
                expected = [(wx.WXK_HOME, wx.MOD_CONTROL, "control+home", (0, 0)),
                            (wx.WXK_END, wx.MOD_CONTROL | wx.MOD_SHIFT,
                             "control+shift+end", (0, units))][number]
                self.assertEqual((key, modifiers), expected[:2])
                state.preparations.append(expected[2])
                if state.raise_char:
                    raise OSError("Synthetic native keyboard exception")
                if state.refuse == number:
                    return False
                state.pending = {"due": state.now + state.delays[number],
                                 "gesture": state.wrong_gesture or expected[2],
                                 "selection": expected[3]}
                return True
            self.assertEqual(key, wx.WXK_TAB)
            state.queries.append((key, state.now))
            with log.open("ab") as stream:
                stream.write(b"Input: kb(desktop):NVDA+tab\n")
            spoken = content if state.positions == (0, units) else content.splitlines()[0]
            append({"kind": "generated_speech", "pid": 77, "synth": "SpeechSpySynthDriver",
                    "text": spoken, "focus": focus})
            return True
        def modifier(action, key):
            state.actions.append((action, key, state.now))
            return not (action == "up" and key == state.refuse_up)
        observer = subject.Observer.__new__(subject.Observer)
        observer.native = SimpleNamespace(foreground=foreground, owned=owned,
                                          focus=lambda root: state.hwnd, control=control,
                                          selection=lambda hwnd: state.positions)
        observer.simulator = SimpleNamespace(Char=char,
            KeyDown=lambda key: modifier("down", key),
            KeyUp=lambda key: modifier("up", key))
        observer.nvda_child = SimpleNamespace(pid=77)
        observer.nvda_tools = {"read_log": lambda path: path.read_bytes()}
        observer.log, observer.events = log, events
        observer.last_query, observer.deadline = 0, 100.0
        observer.report = {"observations": []}
        observer.live = lambda: None
        timing = SimpleNamespace(monotonic=lambda: state.now, sleep=sleep)
        def run():
            with patch.object(subject, "time", timing), patch.dict("sys.modules", {"wx": wx}):
                observer.select_readonly_summary(100, memo)
                observer.query(100, "ready-summary", (target,), hwnd=200, role="EDITABLETEXT")
        return observer, state, memo, run

    def test_native_selection_is_an_owned_read_only_bounded_em_getsel(self):
        native = subject.Native.__new__(subject.Native)
        calls = []
        state = SimpleNamespace(packed=(103 << 16) | 7, accepted=True, alive=True)
        def owned(hwnd):
            calls.append(("owned", hwnd))
            subject.require(state.alive, "owner ended")
            return 88
        def send(hwnd, message, first, second, flags, milliseconds, result):
            calls.append(("send", hwnd, message, first, second, flags, milliseconds))
            result._obj.value = state.packed
            return state.accepted
        native.owned = owned
        native.api = SimpleNamespace(SendMessageTimeoutW=send)
        self.assertEqual(native.selection(200), (7, 103))
        self.assertEqual(calls, [("owned", 200), ("send", 200, 0xB0, 0, 0, 2, 1000)])
        for packed, accepted in ((0xFFFFFFFF, True), ((7 << 16) | 103, True), (0, False)):
            with self.subTest(packed=packed, accepted=accepted):
                state.packed, state.accepted = packed, accepted
                with self.assertRaises(AssertionError):
                    native.selection(200)
        calls.clear()
        state.alive = False
        with self.assertRaisesRegex(AssertionError, "owner ended"):
            native.selection(200)
        self.assertEqual(calls, [("owned", 200)])

    def test_two_native_chords_select_unchanged_unicode_memo_before_one_exact_query(self):
        observer, state, memo, run = self.fixture()
        original = dict(memo)
        run()
        self.assertEqual(state.preparations, ["control+home", "control+shift+end"])
        self.assertEqual(len(state.queries), 1)
        self.assertEqual([row[1] for row in state.actions if row[0] == "up"], [308, 306, 308, 45])
        units = len(memo["text"].encode("utf-16-le")) // 2
        self.assertGreater(units, len(memo["text"]))
        self.assertEqual(state.positions, (0, units))
        self.assertEqual(state.current, original)
        receipt = observer.report["readonly_summary_selection"]
        self.assertEqual(receipt["selection"], [0, units])
        self.assertEqual(receipt["utf16_units"], units)
        self.assertEqual(receipt["text_sha256"], digest(memo["text"].encode()))
        self.assertTrue(receipt["readonly"] and receipt["text_unchanged"])
        self.assertEqual(receipt["native_preparation"], state.preparations)
        self.assertEqual(len(observer.report["observations"]), 1)
        observed = observer.report["observations"][0]
        self.assertEqual((observed["key"], observed["hwnd"], observed["role"]),
                         ("ready-summary", 200, "EDITABLETEXT"))
        self.assertIn(memo["text"], observed["generated_speech"][0]["text"])
        self.assertEqual(subject.input_names(observer.log.read_bytes()[receipt["log_start"]:receipt["log_end"]]),
                         ["control+home", "control+shift+end"])

    def test_wrong_control_content_readonly_bound_or_owner_refuses_before_keyboard(self):
        variants = (("class", "OtherEdit"), ("enabled", False), ("style", 0x10000),
                    ("text", "Changed summary"), ("foreground", 999), ("hwnd", 999),
                    ("alive", False), ("oversized", "x" * 512), ("empty", ""))
        for field, value in variants:
            with self.subTest(field=field):
                observer, state, memo, run = self.fixture()
                if field in ("class", "enabled", "style", "text"):
                    state.current[field] = value
                elif field in ("oversized", "empty"):
                    memo["text"] = state.current["text"] = value
                else:
                    setattr(state, field, value)
                with self.assertRaises(AssertionError):
                    run()
                self.assertEqual(state.actions, [])
                self.assertNotIn("readonly_summary_selection", observer.report)

    def test_stale_io_incomplete_selection_and_each_preparation_timeout_cannot_trigger_query(self):
        for variant in ("first-timeout", "second-timeout", "stale-io", "incomplete-selection"):
            with self.subTest(variant=variant):
                observer, state, memo, run = self.fixture()
                if variant == "first-timeout":
                    state.delays[0] = 3.0
                elif variant == "second-timeout":
                    state.delays[1] = 3.0
                elif variant == "stale-io":
                    state.emit = False
                else:
                    state.complete = False
                with self.assertRaisesRegex(AssertionError, "summary selection did not settle"):
                    run()
                self.assertEqual(state.queries, [])
                self.assertNotIn("readonly_summary_selection", observer.report)
                self.assertLessEqual(state.now, 12.3)
                self.assertEqual(observer.report["observations"], [])

    def test_owner_focus_readonly_and_exact_text_remain_checked_while_keys_settle(self):
        for field, value in (("foreground", 999), ("hwnd", 999), ("alive", False),
                             ("text", "Modified while waiting"), ("style", 0x10000)):
            with self.subTest(field=field):
                observer, state, memo, run = self.fixture()
                def change(field=field, value=value):
                    if field in ("text", "style"):
                        state.current[field] = value
                    else:
                        setattr(state, field, value)
                state.on_sleep = change
                with self.assertRaises(AssertionError):
                    run()
                self.assertEqual(state.queries, [])
                self.assertNotIn("readonly_summary_selection", observer.report)

    def test_refused_or_different_native_selection_actions_never_reach_nvda_query(self):
        for variant in ("first-refused", "second-refused", "wrong-io", "char-raises",
                        "shift-release-refused", "control-release-refused"):
            with self.subTest(variant=variant):
                observer, state, memo, run = self.fixture()
                if variant == "first-refused":
                    state.refuse = 0
                elif variant == "second-refused":
                    state.refuse = 1
                elif variant == "wrong-io":
                    state.wrong_gesture = "control+end"
                elif variant == "char-raises":
                    state.raise_char = True
                elif variant == "shift-release-refused":
                    state.refuse_up = 306
                else:
                    state.refuse_up = 308
                with self.assertRaises((AssertionError, OSError)):
                    run()
                releases = [row[1] for row in state.actions if row[0] == "up"]
                self.assertEqual(releases, [308, 306, 308] if variant in
                                 ("second-refused", "shift-release-refused") else [308])
                self.assertEqual(state.queries, [])
                self.assertEqual(observer.report["observations"], [])
                self.assertNotIn("readonly_summary_selection", observer.report)


class InstallingCaptionDiscoveryContracts(unittest.TestCase):
    def fixture(self):
        native = subject.Native.__new__(subject.Native)
        rows = {
            21: {"class": "TNewStaticText", "text": subject.PROGRESS, "enabled": True, "style": 0, "visible": True},
            22: {"class": "TNewMemo", "text": "Unrelated preparing memo", "enabled": True, "style": 0x800, "visible": True},
            23: {"class": "TNewButton", "text": "&Finish", "enabled": True, "style": 0x10000, "visible": True},
            24: {"class": "TNewPathEdit", "text": r"D:\Old page", "enabled": True, "style": 0, "visible": True},
            25: {"class": "TNewMemo", "text": "Hidden memo", "enabled": True, "style": 0, "visible": False},
        }
        state = SimpleNamespace(rows=rows, enumeration=list(rows), owned=[], named=[], text=[],
                                foreign=None, visibility_error=False)
        def owned(hwnd):
            state.owned.append(hwnd)
            subject.require(hwnd != state.foreign, "The native window is outside the exact owned Setup job.")
            return 88
        def name(hwnd):
            state.named.append(hwnd)
            return rows[hwnd]["class"]
        def read(hwnd):
            state.text.append(hwnd)
            if "Memo" in rows[hwnd]["class"] or "Edit" in rows[hwnd]["class"]:
                raise AssertionError("The native text control did not answer its bounded read-only query.")
            return rows[hwnd]["text"]
        def enumerate_children(root, callback, value):
            self.assertEqual((root, value), (100, 0))
            for hwnd in state.enumeration:
                if not callback(hwnd, 0):
                    return False
            return True
        def visible(hwnd):
            if state.visibility_error:
                raise OSError("Native visibility query failed")
            return rows.get(hwnd, {}).get("visible", False)
        native.owned, native.name, native.text = owned, name, read
        native.callback = lambda function: function
        native.api = SimpleNamespace(EnumChildWindows=enumerate_children, IsWindowVisible=visible,
            IsWindowEnabled=lambda hwnd: rows[hwnd]["enabled"],
            GetWindowLongPtrW=lambda hwnd, index: rows[hwnd]["style"])
        return native, state

    def test_fixed_progress_and_finish_classes_avoid_unrelated_text_queries_only(self):
        native, state = self.fixture()
        progress = native.controls(100, classes=("TNewStaticText",))
        finish = native.controls(100, classes=("TNewButton",))
        self.assertEqual([(row["hwnd"], row["text"]) for row in progress], [(21, subject.PROGRESS)])
        self.assertEqual([(row["hwnd"], subject.caption(row["text"]), row["enabled"]) for row in finish],
                         [(23, "Finish", True)])
        self.assertEqual(state.text, [21, 23])
        self.assertEqual(state.owned, [100, 21, 22, 23, 24] * 2)
        self.assertEqual(state.named, [21, 22, 23, 24] * 2)

    def test_default_complete_inventory_still_refuses_the_original_text_failure(self):
        native, state = self.fixture()
        with self.assertRaisesRegex(AssertionError, "bounded read-only query"):
            native.controls(100)
        self.assertEqual(state.text, [21, 22])
        self.assertEqual(state.owned, [100, 21, 22])

    def test_filtered_out_visible_controls_still_require_exact_owned_process(self):
        native, state = self.fixture()
        state.foreign = 22
        with self.assertRaisesRegex(AssertionError, "outside the exact owned Setup job"):
            native.controls(100, classes=("TNewStaticText",))
        self.assertEqual(state.owned, [100, 21, 22])
        self.assertEqual(state.text, [21])
        self.assertNotIn(22, state.named)

    def test_class_filter_keeps_full_enumeration_bound_and_callback_failure(self):
        native, state = self.fixture()
        state.enumeration = list(range(1000, 1513))
        with self.assertRaisesRegex(AssertionError, "inventory exceeds its bound"):
            native.controls(100, classes=("TNewStaticText",))
        self.assertEqual(state.owned, [100])
        self.assertEqual(state.named, [])
        self.assertEqual(state.text, [])
        native, state = self.fixture()
        state.visibility_error = True
        with self.assertRaisesRegex(OSError, "visibility query failed"):
            native.controls(100, classes=("TNewButton",))
        self.assertEqual(state.owned, [100])
        self.assertEqual(state.text, [])


class RebuiltSetupAuthorityContracts(unittest.TestCase):
    """Real finite archives with explicit test-only authority; no installer execution."""
    def write_archive(self, path, members):
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, raw in members.items():
                archive.writestr(name, raw)
        return path.read_bytes()

    def rewrite(self, args, members, owner):
        if "wrapper/source-authority.json" in members:
            owner["corresponding_sources"]["members"]["wrapper-source-authority.json"] = {
                "bytes": len(members["wrapper/source-authority.json"]),
                "sha256": digest(members["wrapper/source-authority.json"])}
        owner["evidence"] = {name: {"bytes": len(raw), "sha256": digest(raw)}
                             for name, raw in members.items()}
        raw = self.write_archive(args.qualification, {
            **members, "setup-owner-qualification.json": encoded(owner)})
        args.qualification_bytes, args.qualification_sha256 = len(raw), digest(raw)

    def fixture(self, root):
        root = Path(root)
        args, original = StandardSetupNvdaContracts.fixture(SimpleNamespace(root=root))
        with zipfile.ZipFile(args.qualification) as archive:
            members = {info.filename: archive.read(info) for info in archive.infolist()
                       if info.filename != "setup-owner-qualification.json"}
        authority = copy.deepcopy(subject.REBUILT_WRAPPER)
        manifest = json.loads(members["bundle-manifest.json"])
        manifest["files"] = {"runtime/public-fixture.bin": {
            "bytes": 5, "sha256": digest(b"CORE\n")}}
        members["bundle-manifest.json"] = encoded(manifest)
        manifest_hash = digest(members["bundle-manifest.json"])
        authority["manifest_sha256"] = manifest_hash
        original["complete_bundle_manifest_sha256"] = manifest_hash
        for name, field in (
                ("setup-build.json", "bundle_manifest_sha256"),
                ("gates/ci-results/standard-installer/result.json", "bundle_manifest_sha256"),
                ("delivery/application-installation-qualification.json", "prior_full_platform_manifest_sha256")):
            value = json.loads(members[name])
            value[field] = manifest_hash
            members[name] = encoded(value)
        original["original_lifecycle"] = json.loads(
            members["gates/ci-results/standard-installer/result.json"])
        original_sources = b"Public synthetic original corresponding source; never executed.\n"
        authority["original_assets"]["sources"].update(
            bytes=len(original_sources), sha256=digest(original_sources))
        original["corresponding_sources"] = {
            name: authority["original_assets"]["sources"][name]
            for name in ("name", "bytes", "sha256")}
        authority["original_assets"]["setup"].update(original["setup"])
        original["evidence"] = {name: {"bytes": len(raw), "sha256": digest(raw)}
                                for name, raw in members.items()}
        original_raw = self.write_archive(root / "nested-original.zip", {
            **members, "setup-owner-qualification.json": encoded(original)})
        authority["original_assets"]["qualification"].update(
            bytes=len(original_raw), sha256=digest(original_raw))
        template_raw = b"Public synthetic corrected wrapper template; never compiled.\n"
        authority["template"].update(
            git_blob=subject.blob(template_raw), bytes=len(template_raw), sha256=digest(template_raw))
        source_row = {"git_blob": subject.blob(b""), "bytes": 0, "sha256": digest(b"")}
        source_rows = {f"carr-library/src/carr_library/fixture_{i:03d}.py": dict(source_row)
                       for i in range(530)}
        source_rows.update({f"carr-library/packaging/fixture_{i:03d}.txt": dict(source_row)
                            for i in range(120)})
        source_rows[authority["template"]["path"]] = {
            name: authority["template"][name] for name in ("git_blob", "bytes", "sha256")}
        wrapper = {
            "schema": "resonance-visible-progress-wrapper-source/1",
            "repository": "Oleksii-debug/AudioTacticalFPS",
            "wrapper_commit": authority["commit"], "wrapper_tree": authority["tree"],
            "qualification_parent": authority["parent"],
            "payload_commit": subject.APP_COMMIT, "payload_tree": subject.APP_TREE,
            "payload_manifest_sha256": manifest_hash, "template": copy.deepcopy(authority["template"]),
            "consumed_sources": source_rows,
            "original_release": copy.deepcopy(authority["original_release"]),
            "original_assets": copy.deepcopy(authority["original_assets"]),
            "original_full_application_run": 47258194135,
            "original_acceptance": "Preserved original CORE acceptance; no new full application test claim.",
            "source_wheel_proof": "Original source proof carried by exact whole-wheel SHA256 and complete sealed manifest equality.",
            "actual_current_acceptance": "Current unchanged install/repair/uninstall lifecycle passed.",
            "installer_nvda": "PENDING_SEPARATE_FULL16",
        }
        current = b"Public synthetic rebuilt executable identity; never executed.\n"
        args.setup.write_bytes(current)
        args.setup_bytes, args.setup_sha256 = len(current), digest(current)
        owner = copy.deepcopy(original)
        owner.update(
            setup={"name": args.setup.name, "bytes": len(current), "sha256": digest(current)},
            wrapper_source=wrapper, full_application_native_generated_speech="ORIGINAL_PASS",
            full_application_semantic_inference="ORIGINAL_PASS")
        generated = b"Public synthetic generated Inno source; never compiled.\n"
        build = json.loads(members["setup-build.json"])
        build.update(setup_sha256=digest(current), setup_bytes=len(current),
                     template_sha256=digest(generated))
        lifecycle = json.loads(members["gates/ci-results/standard-installer/result.json"])
        lifecycle["setup_sha256"] = digest(current)
        owner["original_lifecycle"] = lifecycle
        recovery = {
            "schema": 1, "status": "PASS",
            "original_setup": copy.deepcopy(authority["original_assets"]["setup"]),
            "original_qualification": copy.deepcopy(authority["original_assets"]["qualification"]),
            "application_commit": subject.APP_COMMIT, "application_tree": subject.APP_TREE,
            "manifest_sha256": manifest_hash, "sealed_files": len(manifest["files"]),
            "every_sealed_payload_file_reverified": True,
            "installed_venv_and_mutable_data_copied": False, "payload_bytes_rebuilt": False,
            "original_owned_uninstall": "PASS"}
        members.update({
            "setup-build.json": encoded(build),
            "gates/ci-results/standard-installer/result.json": encoded(lifecycle),
            "ResonanceSetup.iss": generated, "wrapper/setup.iss.in": template_raw,
            "wrapper/source-authority.json": encoded(wrapper),
            "wrapper/core-recovery.json": encoded(recovery),
            "original/" + authority["original_assets"]["qualification"]["name"]: original_raw,
        })
        wrapper_source_raw = self.write_archive(root / "wrapper-source-fixture.zip", {
            "carr-library/packaging/empty_fixture.py": b"",
            authority["template"]["path"]: template_raw})
        source_members = {
            "core/" + authority["original_assets"]["sources"]["name"]: original_sources,
            "wrapper-source.zip": wrapper_source_raw,
            "wrapper-source-authority.json": encoded(wrapper),
            "SOURCE_IDENTITIES.txt": b"Explicit synthetic CORE and wrapper fixture identities.\n"}
        source_name = ("Resonance-Sources-" + subject.APP_COMMIT[:12] + "-setup-"
                       + authority["commit"][:12] + ".zip")
        source_raw = self.write_archive(root / source_name, source_members)
        owner["corresponding_sources"] = {
            "name": source_name, "bytes": len(source_raw), "sha256": digest(source_raw),
            "members": {name: {"bytes": len(raw), "sha256": digest(raw)}
                        for name, raw in source_members.items()}}
        self.rewrite(args, members, owner)
        return args, authority, members, owner, original

    def test_real_rebuilt_archive_preserves_legacy_proof_and_separate_wrapper_scope(self):
        with TemporaryDirectory() as directory:
            args, authority, members, owner, original = self.fixture(directory)
            snapshot = {path.name: path.read_bytes() for path in Path(directory).iterdir()}
            frozen = copy.deepcopy(authority)
            with patch.object(subject, "REBUILT_WRAPPER", authority):
                legacy = subject.retained_inputs(args, RETENTION)
                result = subject.rebuilt_retained_inputs(args, RETENTION)
            self.assertEqual({name: result[name] for name in legacy}, legacy)
            self.assertEqual(result["original"], owner)
            self.assertEqual(result["original"]["source_wheel"], original["source_wheel"])
            self.assertEqual(result["wrapper_admission"]["wrapper_commit"], authority["commit"])
            self.assertEqual(result["wrapper_admission"]["payload_commit"], subject.APP_COMMIT)
            self.assertEqual(result["wrapper_admission"]["original_core_proof"], "UNCHANGED_RETAINED_BYTES")
            self.assertEqual(result["wrapper_admission"]["current_wrapper_lifecycle"], "PASS")
            self.assertEqual(result["wrapper_admission"]["visible_nvda"], "NOT_RUN_BY_INPUT_ADMISSION")
            self.assertIn("METADATA_ONLY", result["wrapper_admission"]["source_capsule"])
            self.assertNotEqual(owner["setup"]["sha256"], original["setup"]["sha256"])
            self.assertEqual(authority, frozen)
            self.assertEqual(snapshot, {path.name: path.read_bytes() for path in Path(directory).iterdir()})

    def test_wrapper_identity_template_and_complete_source_inventory_cannot_drift(self):
        variants = ("commit", "tree", "parent", "payload", "missing-source",
                    "unsafe-source", "template-bytes", "generated-template", "missing-authority")
        for variant in variants:
            with self.subTest(variant=variant), TemporaryDirectory() as directory:
                args, authority, members, owner, original = self.fixture(directory)
                wrapper = owner["wrapper_source"]
                if variant in ("commit", "tree", "parent", "payload"):
                    field = {"commit": "wrapper_commit", "tree": "wrapper_tree",
                             "parent": "qualification_parent", "payload": "payload_commit"}[variant]
                    wrapper[field] = "0" * 40
                elif variant == "missing-source":
                    del wrapper["consumed_sources"]["carr-library/src/carr_library/fixture_000.py"]
                elif variant == "unsafe-source":
                    row = wrapper["consumed_sources"].pop("carr-library/src/carr_library/fixture_000.py")
                    wrapper["consumed_sources"]["carr-library/src/carr_library/../escape.py"] = row
                elif variant == "template-bytes":
                    members["wrapper/setup.iss.in"] += b"changed\n"
                elif variant == "generated-template":
                    members["ResonanceSetup.iss"] += b"changed\n"
                members["wrapper/source-authority.json"] = encoded(wrapper)
                if variant == "missing-authority":
                    del members["wrapper/source-authority.json"]
                self.rewrite(args, members, owner)
                with patch.object(subject, "REBUILT_WRAPPER", authority), self.assertRaises(AssertionError):
                    subject.rebuilt_retained_inputs(args, RETENTION)

    def test_original_nested_proof_and_exact_recovery_remain_mandatory_after_repacking(self):
        variants = ("nested-bytes", "carried-wheel-proof", "recovery-count",
                    "payload-rebuilt", "numeric-bool", "original-uninstall")
        for variant in variants:
            with self.subTest(variant=variant), TemporaryDirectory() as directory:
                args, authority, members, owner, original = self.fixture(directory)
                if variant == "nested-bytes":
                    name = "original/" + authority["original_assets"]["qualification"]["name"]
                    members[name] += b"changed"
                elif variant == "carried-wheel-proof":
                    owner["source_wheel"]["wheel_sha256"] = "a" * 64
                    name = "delivery/application-installation-qualification.json"
                    value = json.loads(members[name])
                    value["first_party_wheel_sha256"] = "a" * 64
                    members[name] = encoded(value)
                else:
                    value = json.loads(members["wrapper/core-recovery.json"])
                    if variant == "recovery-count":
                        value["sealed_files"] += 1
                    elif variant == "payload-rebuilt":
                        value["payload_bytes_rebuilt"] = True
                    elif variant == "numeric-bool":
                        value["every_sealed_payload_file_reverified"] = 1
                    else:
                        value["original_owned_uninstall"] = "NOT_RUN"
                    members["wrapper/core-recovery.json"] = encoded(value)
                self.rewrite(args, members, owner)
                with patch.object(subject, "REBUILT_WRAPPER", authority), self.assertRaises(AssertionError):
                    subject.rebuilt_retained_inputs(args, RETENTION)

    def test_scope_sources_and_executable_cannot_be_relabelled_or_bypass_original_lifecycle(self):
        variants = ("fresh-app-claim", "nvda-claim", "capsule-name", "original-source-hash",
                    "same-executable", "legacy-lifecycle")
        for variant in variants:
            with self.subTest(variant=variant), TemporaryDirectory() as directory:
                args, authority, members, owner, original = self.fixture(directory)
                if variant == "fresh-app-claim":
                    owner["full_application_semantic_inference"] = "PASS"
                elif variant == "nvda-claim":
                    owner["installer_nvda_verified"] = True
                elif variant == "capsule-name":
                    owner["corresponding_sources"]["name"] = "unrelated-sources.zip"
                elif variant == "original-source-hash":
                    name = "core/" + authority["original_assets"]["sources"]["name"]
                    owner["corresponding_sources"]["members"][name]["sha256"] = "0" * 64
                elif variant == "same-executable":
                    args.setup.write_bytes(b"Public synthetic setup identity; never executed.")
                    args.setup_bytes = args.setup.stat().st_size
                    args.setup_sha256 = digest(args.setup.read_bytes())
                    owner["setup"] = copy.deepcopy(original["setup"])
                    build = json.loads(members["setup-build.json"])
                    build.update(setup_sha256=args.setup_sha256, setup_bytes=args.setup_bytes)
                    members["setup-build.json"] = encoded(build)
                    owner["original_lifecycle"]["setup_sha256"] = args.setup_sha256
                    members["gates/ci-results/standard-installer/result.json"] = encoded(owner["original_lifecycle"])
                else:
                    owner["original_lifecycle"]["actual_repair"] = False
                    members["gates/ci-results/standard-installer/result.json"] = encoded(owner["original_lifecycle"])
                self.rewrite(args, members, owner)
                expected = ValueError if variant == "legacy-lifecycle" else AssertionError
                with patch.object(subject, "REBUILT_WRAPPER", authority), self.assertRaises(expected):
                    subject.rebuilt_retained_inputs(args, RETENTION)


class ForegroundWindowQueryContracts(unittest.TestCase):
    """Window reading is bound to exact observed foreground, never stale focus."""
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    @staticmethod
    def event(*, foreground_pid=88, foreground_hwnd=101, **changes):
        value = {"sequence": 1, "kind": "generated_speech", "pid": 77, "synth": "SpeechSpySynthDriver",
                 "text": subject.PROGRESS,
                 "focus": {"process_id": 999, "window_handle": 999,
                           "role": "BUTTON", "name": "Unrelated stale focus"},
                 "foreground": {"process_id": foreground_pid, "window_handle": foreground_hwnd}}
        value.update(changes)
        return value

    def observer(self, *, initial=None, emitted=None, char_ok=True, change_owner=False):
        import sys
        log = self.root / "nvda.log"
        events = self.root / "resonance-speech.jsonl"
        log.write_bytes(b"")
        first = self.event(kind="focus") if initial is None else initial
        events.write_text(json.dumps(first) + "\n", encoding="utf-8")
        actions, waits, foreground = [], [], []
        state = {"pid": 88}
        def forbidden_focus(*args):
            raise AssertionError("A window query must never require a native focused child.")
        def owned(root):
            self.assertEqual(root, 101)
            return state["pid"]
        native = SimpleNamespace(foreground=lambda root: foreground.append(root),
                                 owned=owned, focus=forbidden_focus)
        def char(key):
            actions.append(("char", key))
            if not char_ok:
                return False
            log.write_bytes(log.read_bytes() + b"Input: kb(desktop):NVDA+b\n")
            row = self.event() if emitted is None else copy.deepcopy(emitted)
            row["sequence"] = 2
            with events.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
            if change_owner:
                state["pid"] = 89
            return True
        simulator = SimpleNamespace(
            KeyDown=lambda key: actions.append(("down", key)) or True,
            Char=char, KeyUp=lambda key: actions.append(("up", key)) or True)
        observer = subject.Observer(native, SimpleNamespace(pid=88),
            SimpleNamespace(pid=77), {"read_log": lambda path: path.read_bytes()},
            self.root, self.root, {"observations": []}, lambda: None, simulator, 1000)
        def wait(predicate, seconds, message):
            waits.append(seconds)
            value = predicate()
            if not value:
                raise AssertionError(message)
            return value
        observer.wait = wait
        wx = SimpleNamespace(WXK_INSERT=45, WXK_TAB=9)
        return observer, actions, waits, foreground, patch.dict(sys.modules, {"wx": wx})

    def test_foreground_matching_and_latest_metadata_require_exact_owned_window(self):
        valid = self.event()
        kwargs = dict(nvda_pid=77, setup_pid=88, root=101, required=(subject.PROGRESS,))
        self.assertEqual(subject.window_speech_match([valid], **kwargs), [valid])
        self.assertTrue(subject.window_metadata_ready([valid], nvda_pid=77, setup_pid=88, root=101))
        variants = [
            self.event(foreground_pid=89), self.event(foreground_hwnd=102),
            self.event(pid=78), self.event(synth="silence"), self.event(kind="focus"),
            self.event(text="Some other progress"), self.event(foreground=None),
        ]
        for row in variants:
            with self.subTest(row=row):
                self.assertEqual(subject.window_speech_match([row], **kwargs), [])
        self.assertFalse(subject.window_metadata_ready([], nvda_pid=77, setup_pid=88, root=101))
        self.assertFalse(subject.window_metadata_ready(
            [valid, self.event(foreground_hwnd=102)], nvda_pid=77, setup_pid=88, root=101))
        # A perfect focused-child context cannot replace wrong foreground identity.
        bad = self.event(foreground_hwnd=102)
        bad["focus"] = {"process_id": 88, "window_handle": 101}
        self.assertEqual(subject.window_speech_match([bad], **kwargs), [])

    def test_window_query_retains_its_successful_snapshot_when_more_evidence_arrives(self):
        observer, actions, waits, foreground, wx = self.observer()
        original_match = subject.window_speech_match
        appended = []
        def match_then_append(rows, **arguments):
            selected = original_match(rows, **arguments)
            if selected and not appended:
                late = copy.deepcopy(selected[-1])
                late.update(sequence=late["sequence"] + 1, text="Later owned window speech")
                with observer.events.open("ab") as stream:
                    stream.write(encoded(late))
                with observer.log.open("ab") as stream:
                    stream.write(b"Input: kb(desktop):NVDA+b\n")
                appended.append(late)
            return selected
        with wx, patch.object(subject, "window_speech_match", side_effect=match_then_append):
            observer.query(101, "install-progress", (subject.PROGRESS,), window=True)
        item = observer.report["observations"][0]
        raw, events = observer.log.read_bytes(), subject.event_rows(observer.events)
        self.assertEqual(len(appended), 1)
        self.assertEqual(item["events_end"], len(events) - 1)
        self.assertEqual(item["log_end"], len(raw) // 2)
        self.assertNotIn(appended[0], item["generated_speech"])
        with patch.object(subject, "REQUIRED_OBSERVATIONS", ("install-progress",)):
            subject.verify_observations(observer.report, raw, events)
            for field, end, message in (
                    ("events_end", len(events), "Retained actual NVDA speech differs"),
                    ("log_end", len(raw), "Retained NVDA query evidence differs")):
                bad = copy.deepcopy(observer.report)
                bad["observations"][0][field] = end
                with self.subTest(field=field), self.assertRaisesRegex(AssertionError, message):
                    subject.verify_observations(bad, raw, events)

    def test_window_query_reads_exact_foreground_without_calling_native_focus(self):
        observer, actions, waits, foreground, wx = self.observer()
        with wx:
            observer.query(101, "install-progress", (subject.PROGRESS,), window=True)
        self.assertEqual(actions, [("down", 45), ("char", ord("B")), ("up", 45)])
        self.assertEqual(waits, [2, subject.QUERY_SECONDS])
        self.assertGreaterEqual(len(foreground), 3)
        self.assertEqual(set(foreground), {101})
        row = observer.report["observations"][0]
        self.assertEqual((row["key"], row["root"], row["hwnd"], row["target"], row["gesture"]),
                         ("install-progress", 101, 101, "foreground_window", "nvda+b"))
        self.assertEqual((row["setup_pid"], row["nvda_pid"], row["role"], row["name"]),
                         (88, 77, None, None))
        self.assertEqual(row["generated_speech"], [self.event(sequence=2)])
        self.assertEqual(observer.log.read_bytes(), b"Input: kb(desktop):NVDA+b\n")
        self.assertEqual(len(subject.event_rows(observer.events)), 2)

    def test_foreign_foreground_metadata_or_owner_cannot_satisfy_readiness_or_speech(self):
        variants = (
            {"initial": self.event(foreground_pid=89)},
            {"emitted": self.event(foreground_hwnd=102)},
            {"change_owner": True},
        )
        for index, options in enumerate(variants):
            with self.subTest(index=index):
                observer, actions, waits, foreground, wx = self.observer(**options)
                with wx, self.assertRaises(AssertionError):
                    observer.query(101, "install-progress", (subject.PROGRESS,), window=True)
                self.assertEqual(observer.report["observations"], [])
                self.assertEqual(actions, [] if index == 0 else
                                 [("down", 45), ("char", ord("B")), ("up", 45)])
                self.assertEqual(waits, [2] if index == 0 else [2, subject.QUERY_SECONDS])
                self.assertEqual(set(foreground), {101})

    def test_window_dispatch_refuses_control_selectors_and_always_releases_its_modifier(self):
        for selector in ({"hwnd": 101}, {"role": "BUTTON"}, {"name": "Install"}):
            with self.subTest(selector=selector):
                observer, actions, waits, foreground, wx = self.observer()
                with wx, self.assertRaisesRegex(AssertionError, "focused control"):
                    observer.query(101, "install", ("Install",), window=True, **selector)
                self.assertEqual((actions, waits, foreground), ([], [], []))
        observer, actions, waits, foreground, wx = self.observer(char_ok=False)
        with wx, self.assertRaisesRegex(AssertionError, "NVDA query was refused"):
            observer.query(101, "install-progress", (subject.PROGRESS,), window=True)
        self.assertEqual(actions, [("down", 45), ("char", ord("B")), ("up", 45)])
        self.assertEqual(observer.report["observations"], [])
        self.assertEqual(waits, [2])

    def test_retained_replay_preserves_focused_controls_and_rederives_exact_window_context(self):
        raw, events, observations = b"", [], []
        legacy = StandardSetupNvdaContracts()
        for index, key in enumerate(subject.REQUIRED_OBSERVATIONS):
            window = key == "install-progress"
            gesture = "nvda+b" if window else "nvda+tab"
            a, c = len(raw), len(events)
            raw += ("Input: kb(desktop):" + gesture + "\n").encode()
            event = self.event() if window else legacy.speech()
            event["sequence"] = index + 1
            events.append(event)
            row = {"key": key, "root": 101, "log_start": a, "log_end": len(raw),
                   "events_start": c, "events_end": len(events), "gesture": gesture,
                   "nvda_pid": 77, "setup_pid": 88, "hwnd": 101 if window else 99,
                   "required": [subject.PROGRESS] if window else ["Install"],
                   "role": None if window else "BUTTON", "name": None if window else "Install",
                   "native_foreground": "PASS", "owned_process": "PASS", "generated_speech": [event]}
            if window:
                row["target"] = "foreground_window"
            observations.append(row)
        report = {"observations": observations}
        subject.verify_observations(report, raw, events)
        selected = subject.REQUIRED_OBSERVATIONS.index("install-progress")
        for variant in ("wrong-root", "unknown-target", "wrong-gesture", "foreign-foreground", "no-foreground"):
            bad, rows = copy.deepcopy(report), copy.deepcopy(events)
            row = bad["observations"][selected]
            if variant == "wrong-root":
                row["root"] = 102
            elif variant == "unknown-target":
                row["target"] = "any-window"
            elif variant == "wrong-gesture":
                row["gesture"] = "nvda+tab"
            elif variant == "foreign-foreground":
                rows[selected]["foreground"]["window_handle"] = 102
                row["generated_speech"] = [rows[selected]]
            else:
                del rows[selected]["foreground"]
                row["generated_speech"] = [rows[selected]]
            with self.subTest(variant=variant), self.assertRaises(AssertionError):
                subject.verify_observations(bad, raw, rows)

    def test_disposable_observer_records_real_cached_foreground_without_altering_speech(self):
        import ast
        source = PROJECT.parent / subject.WINDOW_OBSERVER
        raw = source.read_bytes()
        self.assertEqual(subject.blob(raw), subject.WINDOW_OBSERVER_BLOB)
        tree = ast.parse(raw)
        classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
                   and node.name == "GlobalPlugin"]
        self.assertEqual(len(classes), 1)
        names = {"_object", "_generated", "_speech", "event_gainFocus"}
        methods = [node for node in classes[0].body if isinstance(node, ast.FunctionDef)
                   and node.name in names]
        self.assertEqual({node.name for node in methods}, names)
        focus = SimpleNamespace(name="Old focused button", role=SimpleNamespace(name="BUTTON"),
            states=[SimpleNamespace(name="FOCUSED")], processID=999, windowHandle=999,
            appModule=SimpleNamespace(appName="old-context"))
        foreground = SimpleNamespace(name="Setup - Resonance", role=SimpleNamespace(name="DIALOG"),
            states=[], processID=88, windowHandle=101, appModule=SimpleNamespace(appName="setup"))
        calls, records = [], []
        def observed(name, obj):
            calls.append(name)
            return obj
        env = {"api": SimpleNamespace(getFocusObject=lambda: observed("focus", focus),
               getForegroundObject=lambda: observed("foreground", foreground)),
               "synthDriverHandler": SimpleNamespace(getSynth=lambda: SimpleNamespace(name="SpeechSpySynthDriver")),
               "IndexCommand": type("IndexCommand", (), {})}
        selected = ast.ClassDef(name="Observed", bases=[], keywords=[], body=methods, decorator_list=[])
        module = ast.fix_missing_locations(ast.Module(body=[selected], type_ignores=[]))
        exec(compile(module, "<exact-qualification-observer-methods>", "exec"), env)
        instance = env["Observed"]()
        instance._write = lambda kind, **values: records.append({"kind": kind, **values})
        command = object()
        sequence = ["Native generated text", command]
        instance._generated(sequence, None, None)
        instance._speech(sequence)
        next_calls = []
        instance.event_gainFocus(focus, lambda: next_calls.append(True))
        self.assertEqual(sequence, ["Native generated text", command])
        self.assertEqual(calls, ["focus", "foreground", "focus", "foreground", "foreground"])
        self.assertEqual([row["kind"] for row in records], ["generated_speech", "synth_speech", "focus"])
        for row in records:
            self.assertEqual((row["foreground"]["process_id"], row["foreground"]["window_handle"]), (88, 101))
        self.assertEqual(records[0]["focus"]["process_id"], 999)
        self.assertEqual(records[0]["text"], "Native generated text")
        self.assertEqual(next_calls, [True])
        def failed_write(*args, **kwargs):
            raise OSError("finite observation failure")
        instance._write = failed_write
        with self.assertRaises(OSError):
            instance.event_gainFocus(focus, lambda: next_calls.append(True))
        self.assertEqual(next_calls, [True, True])



class GenuineSynthStartupContracts(unittest.TestCase):
    """Finite data/source controls; actual NVDA callbacks remain separate native evidence."""

    @staticmethod
    def startup():
        common = {"pid": 77, "synth": "SpeechSpySynthDriver"}
        sent = {**common, "sequence": 4, "monotonic": 1.0, "kind": "synth_speech",
                "text": "Existing startup focus speech", "indexes": [7]}
        completed = {**common, "sequence": 5, "monotonic": 1.025, "kind": "synth_index", "index": 7}
        return sent, completed

    def test_only_disposable_wizard_profile_changes_and_original_preparation_stays_exact(self):
        path = PROJECT / "scripts/windows_installed_nvda_smoke.py"
        raw = path.read_bytes()
        self.assertEqual(subject.blob(raw), subject.PINNED["scripts/windows_installed_nvda_smoke.py"])
        prepared = runpy.run_path(str(path))["PROFILE"]
        original = prepared.encode("utf-8")
        actual = subject.wizard_configuration(prepared)
        self.assertEqual(prepared.encode("utf-8"), original)
        self.assertNotIn("\n", actual.replace("\r\n", ""))
        self.assertEqual(actual.count("\tsynth = speechSpySynthDriver\r\n"), 1)
        self.assertNotIn("volume", actual)
        recovered = actual.replace("\tsynth = speechSpySynthDriver\r\n",
                                   "\tsynth = silence\r\n").replace(
            "\tenableScratchpadDir = True\r\n", "\tenableScratchpadDir = False\r\n")
        self.assertEqual(recovered.encode("utf-8"), original)
        for changed in (prepared.replace("synth = silence", "synth = auto"),
                        prepared + "\tsynth = silence\r\n",
                        prepared + "\tsynth = speechSpySynthDriver\r\n",
                        prepared.replace("enableScratchpadDir = False", "enableScratchpadDir = True"),
                        prepared.replace("\r\n", "\n"), None):
            with self.subTest(changed=repr(changed)[:80]), self.assertRaises(AssertionError):
                subject.wizard_configuration(changed)
        self.assertEqual(path.read_bytes(), raw)
        driver = (PROJECT.parent / subject.SYSTEM_TEST_SYNTH).read_bytes()
        self.assertEqual(subject.blob(driver), "994865f480671d1037ff8e2526063e5df74592a3")
        self.assertEqual(digest(driver), "2d6b90aa9abb85fd43687865094432b34370002b52ac2149d297b148a842a3a2")

    def test_current_ordered_real_index_pair_is_required_without_manufacturing_completion(self):
        sent, completed = self.startup()
        original = copy.deepcopy([sent, completed])
        self.assertEqual(subject.synth_preflight([sent, completed], nvda_pid=77),
                         {"sent": sent, "completed": completed})
        self.assertEqual([sent, completed], original)
        refusals = [
            [], [sent], [completed], [completed, sent],
            [sent, {**completed, "index": 8}],
            [sent, {**completed, "index": True}],
            [{**sent, "indexes": [True]}, completed],
            [{**sent, "indexes": [0]}, completed],
            [{**sent, "indexes": [10000]}, completed],
            [{**sent, "indexes": [7, "8"]}, completed],
            [{**sent, "indexes": (7,)}, completed],
            [sent, {**completed, "kind": "synth_done"}],
            [{**sent, "kind": "generated_speech"}, completed],
            [sent, {**completed, "sequence": sent["sequence"]}],
            [sent, {**completed, "sequence": True}],
            [sent, {**completed, "monotonic": .5}],
        ]
        for position in (0, 1):
            for changes in ({"pid": 78}, {"synth": "silence"}, {"synth": "oneCore"},
                            {"synth": "espeak"}, {"synth": "speechSpySynthDriver"},
                            {"monotonic": float("nan")}, {"monotonic": float("inf")},
                            {"monotonic": True}):
                rows = copy.deepcopy([sent, completed])
                rows[position].update(changes)
                refusals.append(rows)
        for index, rows in enumerate(refusals):
            with self.subTest(index=index):
                self.assertEqual(subject.synth_preflight(rows, nvda_pid=77), {})
        self.assertEqual(subject.synth_preflight([sent, completed], nvda_pid=78), {})

    def test_exact_live_driver_identity_is_required_for_both_speech_matchers(self):
        focused = StandardSetupNvdaContracts().speech()
        window = ForegroundWindowQueryContracts.event()
        focus_args = dict(nvda_pid=77, setup_pid=88, hwnd=99, required=("Install",),
                          role="BUTTON", name="Install")
        window_args = dict(nvda_pid=77, setup_pid=88, root=101, required=(subject.PROGRESS,))
        self.assertEqual(subject.speech_match([focused], **focus_args), [focused])
        self.assertEqual(subject.window_speech_match([window], **window_args), [window])
        for other in ("silence", "espeak", "oneCore", "speechSpySynthDriver", None):
            with self.subTest(synth=other):
                self.assertEqual(subject.speech_match([{**focused, "synth": other}], **focus_args), [])
                self.assertEqual(subject.window_speech_match([{**window, "synth": other}], **window_args), [])

    def test_passive_observer_retains_real_index_values_and_unregisters_without_speech_changes(self):
        import ast
        import threading
        import time

        class Action:
            def __init__(self):
                self.handlers = []
            def register(self, handler):
                self.handlers.append(handler)
            def unregister(self, handler):
                self.handlers.remove(handler)
            def notify(self, **kwargs):
                for handler in list(self.handlers):
                    handler(**kwargs)

        class IndexCommand:
            def __init__(self, index):
                self.index = index

        stopped = []
        class Base:
            def terminate(self):
                stopped.append(True)

        raw = (PROJECT.parent / subject.WINDOW_OBSERVER).read_bytes()
        self.assertEqual(subject.blob(raw), subject.WINDOW_OBSERVER_BLOB)
        classes = [node for node in ast.parse(raw).body
                   if isinstance(node, ast.ClassDef) and node.name == "GlobalPlugin"]
        self.assertEqual(len(classes), 1)
        startup, generated, outgoing, done, index_reached = (Action() for _ in range(5))
        class SpeechSpySynthDriver:
            __module__ = "synthDrivers.speechSpySynthDriver"
            name = "SpeechSpySynthDriver"
            supportedNotifications = {done, index_reached}
        synth = SpeechSpySynthDriver()
        obj = SimpleNamespace(name="Existing host focus", role=SimpleNamespace(name="TERMINAL"),
            states=[SimpleNamespace(name="FOCUSED")], processID=88, windowHandle=101,
            appModule=SimpleNamespace(appName="finite-source-fixture"))
        driver_path = PROJECT.parent / subject.SYSTEM_TEST_SYNTH
        with TemporaryDirectory() as directory:
            env = {
                "__file__": str(PROJECT.parent / subject.WINDOW_OBSERVER),
                "json": json, "os": os, "Path": Path, "threading": threading, "time": time,
                "sys": SimpleNamespace(executable=__import__("sys").executable,
                    modules={SpeechSpySynthDriver.__module__: SimpleNamespace(__file__=str(driver_path))}),
                "globalPluginHandler": SimpleNamespace(GlobalPlugin=Base),
                "globalVars": SimpleNamespace(appArgs=SimpleNamespace(configPath=directory)),
                "core": SimpleNamespace(postNvdaStartup=startup),
                "pre_speech": generated, "IndexCommand": IndexCommand,
                "versionInfo": SimpleNamespace(version="finite-source-fixture"),
                "synthDriverHandler": SimpleNamespace(getSynth=lambda: synth,
                    pre_synthSpeak=outgoing, synthDoneSpeaking=done, synthIndexReached=index_reached),
                "api": SimpleNamespace(getFocusObject=lambda: obj, getForegroundObject=lambda: obj),
            }
            module = ast.fix_missing_locations(ast.Module(body=classes, type_ignores=[]))
            exec(compile(module, "<exact-passive-index-observer>", "exec"), env)
            observed = env["GlobalPlugin"]()
            actions = (startup, generated, outgoing, done, index_reached)
            self.assertEqual([len(action.handlers) for action in actions], [1] * 5)
            command = IndexCommand(7)
            sequence = ["Existing stock speech", command]
            startup.notify()
            generated.notify(speechSequence=sequence, symbolLevel=None, priority=None)
            outgoing.notify(speechSequence=sequence)
            before_completion = subject.event_rows(Path(directory) / "resonance-speech.jsonl")
            self.assertEqual(subject.synth_preflight(before_completion, nvda_pid=os.getpid()), {})
            index_reached.notify(synth=synth, index=7)
            done.notify(synth=synth)
            rows = subject.event_rows(Path(directory) / "resonance-speech.jsonl")
            completed = subject.synth_preflight(rows, nvda_pid=os.getpid())
            self.assertEqual((completed["sent"]["indexes"], completed["completed"]["index"]), ([7], 7))
            self.assertLess(completed["sent"]["sequence"], completed["completed"]["sequence"])
            self.assertLessEqual(completed["sent"]["monotonic"], completed["completed"]["monotonic"])
            ready = next(row for row in rows if row["kind"] == "ready")
            self.assertEqual(ready["synth"], "SpeechSpySynthDriver")
            self.assertEqual(ready["synth_module"], "synthDrivers.speechSpySynthDriver")
            self.assertEqual(ready["synth_path"], str(driver_path.resolve()))
            self.assertNotIn("synth_volume", ready)
            self.assertIs(ready["index_notifications"], True)
            self.assertIs(ready["done_notifications"], True)
            self.assertEqual(sequence, ["Existing stock speech", command])
            self.assertEqual(command.index, 7)
            observed.terminate()
            self.assertTrue(observed._stream.closed)
            self.assertEqual([action.handlers for action in actions], [[]] * 5)
            self.assertEqual(stopped, [True])
            self.assertEqual(subject.event_rows(Path(directory) / "resonance-speech.jsonl")[-1]["kind"],
                             "observer_stopped")



if __name__ == "__main__":
    unittest.main()


class SuccessorSetupAuthorityContracts(unittest.TestCase):
    """Finite real archives; source/lifecycle dictionaries are explicit test-only data."""
    def archive(self, path, members):
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as packed:
            for name, raw in members.items():
                packed.writestr(name, raw)
        return path.read_bytes()

    def rewrite(self, fixture, *, refresh_receipt=True):
        members, owner = fixture.members, fixture.owner
        if refresh_receipt:
            for member, key in (
                    ("successor/source-authority.json", "source_authority"),
                    ("successor/reseal.json", "reseal"),
                    ("gates/ci-results/standard-installer/result.json", "current_native_lifecycle")):
                if member in members:
                    owner[key] = json.loads(members[member])
            owner["evidence"] = {name: {"bytes": len(raw), "sha256": digest(raw)}
                                 for name, raw in members.items()}
            if "successor/source-authority.json" in members:
                owner["corresponding_sources"]["members"]["successor-source-authority.json"] = {
                    "bytes": len(members["successor/source-authority.json"]),
                    "sha256": digest(members["successor/source-authority.json"])}
        raw = self.archive(fixture.args.qualification, {
            **members, "setup-owner-qualification.json": encoded(owner)})
        fixture.args.qualification_bytes = len(raw)
        fixture.args.qualification_sha256 = digest(raw)

    def fixture(self, directory):
        root = Path(directory)
        old_args, original = StandardSetupNvdaContracts.fixture(SimpleNamespace(root=root))
        with zipfile.ZipFile(old_args.qualification) as packed:
            prior = {row.filename: packed.read(row) for row in packed.infolist()
                     if row.filename != "setup-owner-qualification.json"}
        original_proof = original["source_wheel"]
        original_proof.update(project_name="universal-research-library",
                              project_version="0.2.0.dev3", wheel_sha256=digest(b"old finite wheel"))
        wheel_name = "wheelhouse/universal_research_library-0.2.0.dev3-py3-none-any.whl"
        old_files = {wheel_name: original_proof["wheel_sha256"],
                     "application-source.json": digest(encoded(original_proof)),
                     "install.lock": digest(b"old exact fixture lock\n")}
        old_files.update({f"runtime/unchanged-{index:04d}.bin": digest(str(index).encode())
                          for index in range(4415)})
        old_manifest = json.loads(prior["bundle-manifest.json"])
        old_manifest["files"] = old_files
        prior["bundle-manifest.json"] = encoded(old_manifest)
        old_manifest_sha = digest(prior["bundle-manifest.json"])
        original["complete_bundle_manifest_sha256"] = old_manifest_sha
        for name, field in (
                ("setup-build.json", "bundle_manifest_sha256"),
                ("gates/ci-results/standard-installer/result.json", "bundle_manifest_sha256"),
                ("delivery/application-installation-qualification.json", "prior_full_platform_manifest_sha256")):
            value = json.loads(prior[name])
            value[field] = old_manifest_sha
            if name.startswith("delivery/"):
                value["first_party_wheel_sha256"] = original_proof["wheel_sha256"]
            prior[name] = encoded(value)
        original["original_lifecycle"] = json.loads(prior["gates/ci-results/standard-installer/result.json"])
        historical_authority = copy.deepcopy(subject.REBUILT_WRAPPER)
        historical_authority["manifest_sha256"] = old_manifest_sha
        historical_authority["original_assets"]["setup"].update(original["setup"])
        original_sources = b"Finite synthetic original source capsule; never executed.\n"
        historical_authority["original_assets"]["sources"].update(
            bytes=len(original_sources), sha256=digest(original_sources))
        original["corresponding_sources"] = {
            key: historical_authority["original_assets"]["sources"][key]
            for key in ("name", "bytes", "sha256")}
        original["evidence"] = {name: {"bytes": len(raw), "sha256": digest(raw)}
                                for name, raw in prior.items()}
        historical_raw = self.archive(root / "immutable-historical-fixture.zip", {
            **prior, "setup-owner-qualification.json": encoded(original)})
        historical_authority["original_assets"]["qualification"].update(
            bytes=len(historical_raw), sha256=digest(historical_raw))

        spec = importlib.util.spec_from_file_location(
            "_successor_native_archive_validator",
            PROJECT / "scripts/rebuild_application_successor_setup.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        builder.MANIFEST_SHA256 = old_manifest_sha
        build_authority = copy.deepcopy(subject.SUCCESSOR_BUILD)
        build_authority.update(commit="a" * 40, tree="b" * 40)
        current_sources = {}
        original_package = {}
        for index, (name, identity) in enumerate(subject.SUCCESSOR_PACKAGE_FILES.items()):
            old_raw, new_raw = ("old finite module " + str(index)).encode(), ("new finite module " + str(index)).encode()
            original_package[name] = {"git_blob": subject.blob(old_raw), "bytes": len(old_raw), "sha256": digest(old_raw)}
            current_sources[name] = {"git_blob": identity, "bytes": len(new_raw), "sha256": digest(new_raw)}
        for index in range(648):
            name = f"carr-library/src/carr_library/source_fixture_{index:03d}.py"
            current_sources[name] = {"git_blob": subject.blob(b""), "bytes": 0, "sha256": digest(b"")}
        current_sources[historical_authority["template"]["path"]] = {
            key: historical_authority["template"][key] for key in ("git_blob", "bytes", "sha256")}
        checked = {"target_sources": current_sources, "original_package_sources": original_package}
        current_raw = b"Finite successor executable; never executed.\n"
        setup = root / ("ResonanceSetup-" + subject.TARGET_APP[:12] + ".exe")
        setup.write_bytes(current_raw)
        setup_row = {"name": setup.name, "bytes": len(current_raw), "sha256": digest(current_raw)}
        proof = {**original_proof, "source_commit": subject.TARGET_APP,
                 "source_tree": subject.TARGET_TREE, "wheel_sha256": digest(b"new finite wheel")}
        manifest = copy.deepcopy(old_manifest)
        manifest.update(source_commit=subject.TARGET_APP, source_tree=subject.TARGET_TREE)
        manifest["files"].update({
            wheel_name: proof["wheel_sha256"], "application-source.json": digest(encoded(proof)),
            "install.lock": digest(b"new exact fixture lock\n")})
        manifest_raw = encoded(manifest)
        manifest_sha = digest(manifest_raw)
        record_name = "universal_research_library-0.2.0.dev3.dist-info/RECORD"
        changed_names = sorted([*(name.removeprefix("carr-library/src/") for name in original_package), record_name])
        changes = {name.removeprefix("carr-library/src/"): {
            "before_sha256": old["sha256"], "after_sha256": current_sources[name]["sha256"],
            "before_bytes": old["bytes"], "after_bytes": current_sources[name]["bytes"]}
            for name, old in original_package.items()}
        changes[record_name] = {"before_sha256": digest(b"old record"), "after_sha256": digest(b"new record"),
                                "before_bytes": 10, "after_bytes": 10}
        resealed = {
            "schema": "resonance-reviewed-application-successor-payload/1",
            "status": "RESEALED_NOT_INSTALLED",
            "original_source_commit": subject.APP_COMMIT, "original_source_tree": subject.APP_TREE,
            "original_manifest_sha256": old_manifest_sha,
            "source_commit": subject.TARGET_APP, "source_tree": subject.TARGET_TREE,
            "manifest_sha256": manifest_sha, "source_wheel": proof,
            "qualified_wheel_sha256": proof["wheel_sha256"],
            "wheel_delta": {"members": 564, "changed": changed_names,
                            "unchanged_members": 561, "changed_files": changes},
            "changed_payload_files": sorted((wheel_name, "application-source.json", "install.lock")),
            "unchanged_payload_files": 4415, "all_other_payload_files_byte_identical": True,
            "original_payload_unchanged": True, "installed_venv_or_mutable_data_copied": False,
            "native_installation": "NOT_RUN", "nvda": "NOT_RUN", "inherited_acceptance_relabelled": False}
        wheel = {"schema": builder.SOURCE_SCHEMA, "status": "PASS",
                 "stage": "INSTALLED_CORE_SOURCE_IDENTITY_PASS",
                 "application_commit": subject.TARGET_APP, "application_tree": subject.TARGET_TREE,
                 "wheel": {"name": Path(wheel_name).name, "bytes": len(b"new finite wheel"),
                           "sha256": proof["wheel_sha256"]}, "source_proof": proof}
        wheel_raw = encoded(wheel)
        authority = {
            "schema": "resonance-reviewed-application-successor-build-source/1",
            "repository": "Oleksii-debug/AudioTacticalFPS",
            "source_commit": subject.TARGET_APP, "source_tree": subject.TARGET_TREE,
            "qualification_commit": build_authority["commit"], "qualification_tree": build_authority["tree"],
            "original_source_commit": subject.APP_COMMIT, "original_source_tree": subject.APP_TREE,
            "original_manifest_sha256": old_manifest_sha, "manifest_sha256": manifest_sha,
            "original_full_application_run": 47258194135,
            "original_full_application_qualification": "PRESERVED_ORIGINAL_ONLY",
            "current_native_lifecycle": "PASS", "current_translation_quality": "SEPARATE_ACCEPTANCE_REQUIRED",
            "current_visible_nvda": "PENDING_SEPARATE_FULL16",
            "reviewed_runtime_source_changes": {
                **subject.SUCCESSOR_PACKAGE_FILES,
                historical_authority["template"]["path"]: historical_authority["template"]["git_blob"]},
            "consumed_sources": current_sources,
            "reseal_helper": {"path": "carr-library/scripts/qualification/reseal_application_payload.py",
                              "blob": "7458e54e101a45017adcc6d3a57291e5bf4c3e56"},
            "qualified_windows_wheel_receipt_sha256": digest(wheel_raw),
            "inherited_acceptance_relabelled": False}
        driver = {"commit": subject.APP_COMMIT, "tree": subject.APP_TREE,
                  "installed_python_files": 475, "installed_wheel_members": 563, "wheel_archive_members": 564}
        recovery = {
            "schema": "resonance-successor-original-payload-recovery/1", "status": "PASS",
            "original_source_commit": subject.APP_COMMIT, "original_source_tree": subject.APP_TREE,
            "manifest_sha256": old_manifest_sha, "sealed_files": 4418,
            "original_assets": historical_authority["original_assets"],
            "original_owned_uninstall": "PASS", "every_sealed_payload_file_reverified": True,
            "installed_venv_and_mutable_data_copied": False,
            "driver_before": driver, "driver_after": copy.deepcopy(driver), "copied_sources": current_sources}
        build = json.loads(prior["setup-build.json"])
        generated = b"Finite generated successor Inno source; never compiled.\n"
        maintenance = b"Finite pinned maintenance source; never executed.\n"
        build.update(source_commit=subject.TARGET_APP, bundle_manifest_sha256=manifest_sha,
                     setup_bytes=len(current_raw), setup_sha256=digest(current_raw),
                     template_sha256=digest(generated), maintenance_sha256={"maintenance.py": digest(maintenance)})
        lifecycle = json.loads(prior["gates/ci-results/standard-installer/result.json"])
        lifecycle.update(source_commit=subject.TARGET_APP, bundle_manifest_sha256=manifest_sha,
                         setup_sha256=digest(current_raw))
        members = {
            "bundle-manifest.json": manifest_raw, "application-source.json": encoded(proof),
            "setup-build.json": encoded(build), "toolchain-receipt.json": prior["toolchain-receipt.json"],
            "ResonanceSetup.iss": generated,
            "gates/ci-results/standard-installer/result.json": encoded(lifecycle),
            "gates/ci-results/standard-installer/empty-process.log": b"",
            "successor/source-authority.json": encoded(authority),
            "successor/recovery.json": encoded(recovery), "successor/reseal.json": encoded(resealed),
            "successor/qualified-windows-wheel.json": wheel_raw,
            "original/application-installation-qualification.json":
                prior["delivery/application-installation-qualification.json"],
            "original/" + historical_authority["original_assets"]["qualification"]["name"]: historical_raw,
            "maintenance/maintenance.py": maintenance}
        source_members = {
            "original/" + historical_authority["original_assets"]["sources"]["name"]: original_sources,
            "successor-application.zip": b"finite current application capsule",
            "successor-qualification.zip": b"finite current qualification capsule",
            "successor-source-authority.json": encoded(authority),
            "SOURCE_IDENTITIES.txt": b"Explicit finite original and current source identities.\n"}
        capsule_name = ("Resonance-Sources-" + subject.TARGET_APP[:12] + "-setup-"
                        + build_authority["commit"][:12] + ".zip")
        source_raw = self.archive(root / capsule_name, source_members)
        owner = {
            "schema": builder.SETUP_SCHEMA, "status": builder.SETUP_STATUS,
            "source_commit": subject.TARGET_APP, "source_tree": subject.TARGET_TREE,
            "qualification_commit": build_authority["commit"], "qualification_tree": build_authority["tree"],
            "driver_source_commit": subject.APP_COMMIT, "driver_source_tree": subject.APP_TREE,
            "release_status": "unsigned-private-candidate", "authenticode_verified": False,
            "installer_nvda_verified": False, "human_nvda_acceptance": "NOT_RUN",
            "audio_listening": "NOT_RUN", "unprivileged_account_qualification": "NOT_RUN",
            "installer_native_network_trace": "NOT_RUN", "complete_bundle_manifest_sha256": manifest_sha,
            "source_wheel": proof, "reseal": resealed, "source_authority": authority, "setup": setup_row,
            "corresponding_sources": {"name": capsule_name, "bytes": len(source_raw), "sha256": digest(source_raw),
                "members": {name: {"bytes": len(raw), "sha256": digest(raw)}
                            for name, raw in source_members.items()}},
            "current_native_lifecycle": lifecycle,
            "original_full_application": {
                "source_commit": subject.APP_COMMIT, "source_tree": subject.APP_TREE,
                "manifest_sha256": old_manifest_sha, "run": 47258194135,
                "qualification_asset": historical_authority["original_assets"]["qualification"],
                "evidence_scope": "PRESERVED_ORIGINAL_NOT_REEXECUTED_OR_RELABELLED"},
            "translation_acceptance": "REQUIRED_SEPARATELY_BEFORE_FINAL_DELIVERY",
            "inherited_acceptance_relabelled": False}
        args = SimpleNamespace(setup=setup, setup_bytes=len(current_raw), setup_sha256=digest(current_raw),
                               qualification=root / "successor-qualification.zip")
        value = SimpleNamespace(args=args, historical_authority=historical_authority,
            build_authority=build_authority, builder=builder, checked=checked, members=members,
            owner=owner, original=original, manifest=manifest, old_manifest=old_manifest,
            wheel_name=wheel_name)
        self.rewrite(value)
        return value

    def admitted(self, fixture, retention=None):
        with patch.object(subject, "REBUILT_WRAPPER", fixture.historical_authority), \
                patch.object(subject, "SUCCESSOR_BUILD", fixture.build_authority):
            return subject.successor_retained_inputs(fixture.args, retention or RETENTION,
                                                      vars(fixture.builder), fixture.checked)

    def test_actual_byte_archives_keep_current_target_and_historical_full_gates_distinct(self):
        with TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            before = {path.name: path.read_bytes() for path in Path(directory).iterdir()}
            calls = []
            original_validate = RETENTION["validate_bindings"]
            def validate(*args):
                calls.append((args[5], args[6], args[7]))
                return original_validate(*args)
            result = self.admitted(fixture, {**RETENTION, "validate_bindings": validate})
            self.assertEqual(calls, [(subject.APP_COMMIT, subject.APP_TREE,
                                     fixture.historical_authority["manifest_sha256"])])
            self.assertEqual(result["current"], fixture.owner)
            self.assertNotIn("original", result)
            admission = result["successor_admission"]
            self.assertEqual(admission["target_application_commit"], subject.TARGET_APP)
            self.assertEqual(admission["driver_source_commit"], subject.APP_COMMIT)
            self.assertNotEqual(admission["current_manifest_sha256"], admission["original_manifest_sha256"])
            self.assertEqual(admission["current_native_lifecycle"], "PASS")
            self.assertEqual(admission["visible_nvda"], "NOT_RUN_BY_INPUT_ADMISSION")
            self.assertEqual(admission["actual_current_translation"], "SEPARATE_ACCEPTANCE_REQUIRED")
            self.assertEqual(result["archive_inventory"]["gates/ci-results/standard-installer/empty-process.log"]["bytes"], 0)
            self.assertEqual(len(fixture.checked["target_sources"]), 651)
            self.assertEqual(before, {path.name: path.read_bytes() for path in Path(directory).iterdir()})

    def test_target_build_driver_and_unexecuted_scope_cannot_be_relabelled(self):
        changes = (
            ("source_commit", subject.APP_COMMIT), ("source_tree", subject.APP_TREE),
            ("driver_source_commit", subject.TARGET_APP), ("driver_source_tree", subject.TARGET_TREE),
            ("qualification_commit", "c" * 40), ("qualification_tree", "d" * 40),
            ("schema", 1), ("status", "PASS"), ("installer_nvda_verified", True),
            ("authenticode_verified", True), ("human_nvda_acceptance", "PASS"),
            ("audio_listening", "PASS"), ("inherited_acceptance_relabelled", True),
            ("translation_acceptance", "PASS"), ("installer_native_network_trace", "PASS"))
        for field, value in changes:
            with self.subTest(field=field), TemporaryDirectory() as directory:
                fixture = self.fixture(directory)
                fixture.owner[field] = value
                self.rewrite(fixture)
                with self.assertRaises((AssertionError, ValueError)):
                    self.admitted(fixture)
        with TemporaryDirectory() as directory:
            fixture = self.fixture(directory)
            fixture.build_authority["commit"] = "@@UNBOUND@@"
            with self.assertRaisesRegex(AssertionError, "not bound"):
                self.admitted(fixture)

    def test_all_current_lifecycle_gates_and_installed_wheel_receipt_are_mandatory(self):
        for field in RETENTION["LIFECYCLE"]:
            with self.subTest(lifecycle=field), TemporaryDirectory() as directory:
                fixture = self.fixture(directory)
                value = json.loads(fixture.members["gates/ci-results/standard-installer/result.json"])
                value[field] = False
                fixture.members["gates/ci-results/standard-installer/result.json"] = encoded(value)
                self.rewrite(fixture)
                with self.assertRaisesRegex(ValueError, "Every unchanged actual native lifecycle"):
                    self.admitted(fixture)
        for field, value in (("stage", "SOURCE_ONLY"), ("application_commit", subject.APP_COMMIT),
                             ("application_tree", subject.APP_TREE), ("status", "NOT_RUN")):
            with self.subTest(wheel=field), TemporaryDirectory() as directory:
                fixture = self.fixture(directory)
                wheel = json.loads(fixture.members["successor/qualified-windows-wheel.json"])
                wheel[field] = value
                fixture.members["successor/qualified-windows-wheel.json"] = encoded(wheel)
                authority = json.loads(fixture.members["successor/source-authority.json"])
                authority["qualified_windows_wheel_receipt_sha256"] = digest(
                    fixture.members["successor/qualified-windows-wheel.json"])
                fixture.members["successor/source-authority.json"] = encoded(authority)
                self.rewrite(fixture)
                with self.assertRaisesRegex(AssertionError, "installed Windows wheel authority"):
                    self.admitted(fixture)

    def test_independent_complete_payload_and_wheel_delta_refuse_fourth_change_or_source_drift(self):
        for variant in ("fourth-payload", "payload-flag", "wheel-source", "wheel-extra",
                        "source-inventory", "recovery-driver", "recovery-venv"):
            with self.subTest(variant=variant), TemporaryDirectory() as directory:
                fixture = self.fixture(directory)
                if variant in ("fourth-payload", "payload-flag"):
                    manifest = json.loads(fixture.members["bundle-manifest.json"])
                    if variant == "fourth-payload":
                        manifest["files"]["runtime/unchanged-0000.bin"] = "e" * 64
                    else:
                        manifest["bundled_model"] = False
                    fixture.members["bundle-manifest.json"] = encoded(manifest)
                    manifest_sha = digest(fixture.members["bundle-manifest.json"])
                    fixture.owner["complete_bundle_manifest_sha256"] = manifest_sha
                    for member, field in (
                            ("setup-build.json", "bundle_manifest_sha256"),
                            ("gates/ci-results/standard-installer/result.json", "bundle_manifest_sha256"),
                            ("successor/reseal.json", "manifest_sha256"),
                            ("successor/source-authority.json", "manifest_sha256")):
                        row = json.loads(fixture.members[member]); row[field] = manifest_sha
                        fixture.members[member] = encoded(row)
                elif variant in ("wheel-source", "wheel-extra"):
                    row = json.loads(fixture.members["successor/reseal.json"])
                    delta = row["wheel_delta"]
                    if variant == "wheel-source":
                        name = next(iter(subject.SUCCESSOR_PACKAGE_FILES)).removeprefix("carr-library/src/")
                        delta["changed_files"][name]["after_sha256"] = "e" * 64
                    else:
                        delta["changed"].append("carr_library/unreviewed.py")
                    fixture.members["successor/reseal.json"] = encoded(row)
                elif variant == "source-inventory":
                    row = json.loads(fixture.members["successor/source-authority.json"])
                    del row["consumed_sources"][next(iter(row["consumed_sources"]))]
                    fixture.members["successor/source-authority.json"] = encoded(row)
                else:
                    row = json.loads(fixture.members["successor/recovery.json"])
                    if variant == "recovery-driver":
                        row["driver_after"]["commit"] = subject.TARGET_APP
                    else:
                        row["installed_venv_and_mutable_data_copied"] = True
                    fixture.members["successor/recovery.json"] = encoded(row)
                self.rewrite(fixture)
                with self.assertRaises((AssertionError, ValueError)):
                    self.admitted(fixture)

    def test_full_archive_historical_bytes_source_capsule_and_current_assets_cannot_drift(self):
        for variant in ("nested-history", "unknown-member", "case-alias", "duplicate-json",
                        "original-delivery", "maintenance", "source-capsule", "setup-bytes"):
            with self.subTest(variant=variant), TemporaryDirectory() as directory:
                fixture = self.fixture(directory)
                if variant == "nested-history":
                    name = "original/" + fixture.historical_authority["original_assets"]["qualification"]["name"]
                    fixture.members[name] += b"changed"
                elif variant == "unknown-member":
                    fixture.members["unexpected-file.log"] = b"unadmitted"
                elif variant == "case-alias":
                    fixture.members["SETUP-BUILD.json"] = fixture.members["setup-build.json"]
                elif variant == "duplicate-json":
                    fixture.members["successor/recovery.json"] = b'{"schema":1,"schema":1}'
                elif variant == "original-delivery":
                    fixture.members["original/application-installation-qualification.json"] += b"\n"
                elif variant == "maintenance":
                    fixture.members["maintenance/maintenance.py"] += b"changed"
                elif variant == "source-capsule":
                    fixture.owner["corresponding_sources"]["members"]["successor-application.zip"]["sha256"] = "invalid"
                else:
                    fixture.args.setup.write_bytes(b"Changed after original exact pin.")
                self.rewrite(fixture, refresh_receipt=variant != "unknown-member")
                with self.assertRaises((AssertionError, ValueError)):
                    self.admitted(fixture)

    def test_bad_successor_helper_identity_is_refused_before_its_code_can_execute(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            sentinel = root / "unexpected-execution"
            body = ("from pathlib import Path\nPath(" + repr(str(sentinel)) + ").write_text('executed')\n").encode()
            args = SimpleNamespace(qualification_root=root, qualification_commit="a" * 40)
            shared = {"committed": lambda *args: body}
            with self.assertRaisesRegex(AssertionError, "validator changed"):
                subject.successor_tools(args, shared)
            self.assertFalse(sentinel.exists())
