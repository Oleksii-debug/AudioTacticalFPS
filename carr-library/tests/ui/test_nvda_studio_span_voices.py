"""Native span-voice evidence admission; these source tests do not run a GUI."""
import ast
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from carr_library.application import LibraryApp
from carr_library.ui.studio_labels import studio_text


PROBE = Path(__file__).with_name("native_nvda_research_smoke.py")
spec = importlib.util.spec_from_file_location("span_native_probe_contract", PROBE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class SpanVoiceArtifactTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        library = LibraryApp(self.root / "library")
        library.create_workspace("Span source evidence fixture")
        studio = probe.director_span_voice_fixture(library)
        self.voice = "sapi5:HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices\\Tokens\\Fixture"
        self.language = "en-US"
        label = "Fixture local voice — en-US — " + self.voice
        start = probe.SPAN_VOICE_SOURCE.index(probe.SPAN_VOICE_TEXT)
        end = start + len(probe.SPAN_VOICE_TEXT)
        self.evidence = dict(status="PASS", fixture="owned literal source; no synthesis",
            project_id=studio.project_id, source_sha256=studio.draft.source_sha256,
            routes=["select", "cancel", "assign", "save", "reopen", "remove", "reopen"],
            language_routes=["cancel", "choose_fixed", "save", "reopen", "remove"],
            source_preserved=True, reopened_by_keyboard=True, production_synthesis="NOT_RUN",
            selected_voice=self.voice, voice_choice=label, voice_choices=[label],
            selected_language=self.language, language_choices=["Project language (en)", self.language],
            selection=dict(source_start=start, source_end=end, text=probe.SPAN_VOICE_TEXT,
                           native_start=start + 1, native_end=end + 1),
            reopened_assignment=f"{start}–{end}: {probe.SPAN_VOICE_TEXT} — {self.voice} — {self.language}", artifacts={})
        baseline = studio.project_path.read_bytes()
        self.retain("baseline", baseline)
        self.retain("cancelled", baseline)
        self.retain("language-cancelled", baseline)
        studio.assign_span_voice(start, end, self.voice, language=self.language)
        studio.save()
        assigned = studio.project_path.read_bytes()
        self.retain("assigned", assigned)
        self.retain("reopened", assigned)
        studio.clear_span_voices()
        studio.save()
        self.retain("removed", studio.project_path.read_bytes())
        self.retain("removed-reopened", studio.project_path.read_bytes())

    def retain(self, stage, data):
        leaf = "span-" + stage + ".json"
        (self.root / leaf).write_bytes(data)
        self.evidence["artifacts"][leaf] = sha256(data).hexdigest()

    def verify(self, evidence=None):
        return probe.verify_director_span_voices(self.root, self.evidence if evidence is None else evidence)

    def test_exact_saved_source_and_explicit_voice_roundtrip(self):
        self.assertTrue(self.verify())
        baseline = (self.root / "span-baseline.json").read_bytes()
        self.assertEqual((self.root / "span-removed.json").read_bytes(), baseline)
        self.assertIn("🌿", probe.SPAN_VOICE_SOURCE)
        self.assertIn("\r\n", probe.SPAN_VOICE_SOURCE)

    def test_report_flags_cannot_replace_missing_or_modified_bytes(self):
        path = self.root / "span-assigned.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(AssertionError):
            self.verify()
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()

    def test_recomputed_digest_does_not_hide_default_voice_or_source_change(self):
        for field, value in (("voice", self.voice), ("language", "uk"), ("title", "Changed")):
            original = (self.root / "span-assigned.json").read_bytes()
            with self.subTest(field=field):
                payload = json.loads(original)
                payload[field] = value
                changed = json.dumps(payload).encode("utf-8")
                self.retain("assigned", changed)
                self.retain("reopened", changed)
                with self.assertRaises(AssertionError):
                    self.verify()
                self.retain("assigned", original)
                self.retain("reopened", original)

    def test_cancel_cannot_commit_the_annotation(self):
        for stage in ("cancelled", "language-cancelled"):
            with self.subTest(stage=stage):
                original = (self.root / ("span-" + stage + ".json")).read_bytes()
                self.retain(stage, (self.root / "span-assigned.json").read_bytes())
                with self.assertRaises(AssertionError):
                    self.verify()
                self.retain(stage, original)

    def test_fixed_language_requires_exact_version_two_and_declared_voice_language(self):
        original = (self.root / "span-assigned.json").read_bytes()
        for language in (None, "uk", "en"):
            with self.subTest(language=language):
                payload = json.loads(original)
                payload["span_voices"]["selections"][0]["language"] = language
                changed = json.dumps(payload).encode("utf-8")
                self.retain("assigned", changed)
                self.retain("reopened", changed)
                with self.assertRaises(AssertionError):
                    self.verify()
        self.retain("assigned", original)
        self.retain("reopened", original)
        inherited = json.loads(original)
        inherited["span_voices"]["version"] = 1
        del inherited["span_voices"]["selections"][0]["language"]
        changed = json.dumps(inherited).encode("utf-8")
        self.retain("assigned", changed)
        self.retain("reopened", changed)
        with self.assertRaises(AssertionError):
            self.verify()
        self.retain("assigned", original)
        self.retain("reopened", original)
        for key, value in (("selected_language", "uk"), ("language_choices", ["Project language (en)"]),
                           ("language_routes", ["choose_fixed", "save"]),
                           ("reopened_assignment", self.evidence["reopened_assignment"].removesuffix(" — en-US"))):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                self.verify({**self.evidence, key: value})

    def test_removal_cannot_leave_the_annotation(self):
        for stage in ("removed", "removed-reopened"):
            with self.subTest(stage=stage):
                original = (self.root / ("span-" + stage + ".json")).read_bytes()
                self.retain(stage, (self.root / "span-assigned.json").read_bytes())
                with self.assertRaises(AssertionError):
                    self.verify()
                self.retain(stage, original)

    def test_native_offsets_are_not_interchangeable_with_source_offsets(self):
        evidence = deepcopy(self.evidence)
        evidence["selection"]["source_start"] += 1
        evidence["selection"]["source_end"] += 1
        with self.assertRaises(AssertionError):
            self.verify(evidence)
        evidence = deepcopy(self.evidence)
        evidence["selection"]["native_start"] = True
        with self.assertRaises(AssertionError):
            self.verify(evidence)

    def test_recomputed_artifact_hash_cannot_hide_a_different_span(self):
        payload = json.loads((self.root / "span-assigned.json").read_bytes())
        for key in ("start", "source_start"):
            payload["span_voices"]["selections"][0][key] += 1
        data = json.dumps(payload).encode("utf-8")
        self.retain("assigned", data)
        self.retain("reopened", data)
        with self.assertRaises((ValueError, AssertionError)):
            self.verify()

    def test_concrete_available_voice_and_exact_reopened_label_required(self):
        for key, value in (("selected_voice", "sapi5:default"), ("voice_choices", []),
                           ("voice_choice", "Different voice"), ("reopened_assignment", "other")):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                self.verify({**self.evidence, key: value})

    def test_scope_and_actual_route_flags_cannot_be_promoted(self):
        for key, value in (("status", "NOT_RUN"), ("source_preserved", False),
                           ("reopened_by_keyboard", "true"), ("production_synthesis", "PASS"),
                           ("routes", ["assign", "save"]), ("fixture", "model output")):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                self.verify({**self.evidence, key: value})


class SpanVoiceChoiceSpeechTests(unittest.TestCase):
    def setUp(self):
        # Source-only counterexamples model the observed NVDA digit spacing.
        # They are not native execution or synthesized audio evidence.
        self.label = "Microsoft David Desktop — en-US — sapi5:a4a21a4d14ca43b3714c2898"
        self.spoken = "Microsoft David Desktop — en-US — sapi 5:a 4a 21a 4d 14ca 43b 3714c 2898  "
        self.owners = dict(control_handle=333, product_pid=444, nvda_pid=555)
        focus = dict(name=self.label, role="LISTITEM", window_handle=333, process_id=444,
                     states=["FOCUSABLE", "FOCUSED", "SELECTABLE", "SELECTED"], app_name="python")
        common = dict(pid=555, synth="espeak", focus=focus)
        self.events = [dict(sequence=9, perf_counter_ns=90),
            dict(common, sequence=10, perf_counter_ns=100, kind="generated_speech", text=self.label,
                 commands=["FocusLossCancellableSpeechCommand"]),
            dict(deepcopy(common), sequence=11, perf_counter_ns=110, kind="synth_speech", text=self.spoken,
                 commands=["LangChangeCommand", "IndexCommand"], speech_indices=[17],
                 speech_link=dict(schema="nvda-generated-synth-link/1", generated_sequence=10, utterance_index=17))]

    def observed(self, events=None, boundary=1):
        return probe.director_span_choice_speech(self.events if events is None else events,
            boundary, self.label, **self.owners)

    def test_only_whitespace_changes_preserve_exact_spoken_identifier(self):
        receipt = self.observed()
        self.assertEqual(receipt["generated_sequence"], 10)
        self.assertEqual(receipt["synth_sequence"], 11)
        self.assertEqual(receipt["expected_native_label"], self.label)
        for value in (self.label, self.spoken, self.spoken.replace(" ", "\t")):
            with self.subTest(value=value):
                events = deepcopy(self.events)
                events[2]["text"] = value
                self.assertEqual(self.observed(events), receipt)
        for value in (self.spoken[:-5], self.spoken.replace("a 4a", "a 4b"),
                      self.spoken.lower(), self.spoken.replace("—", "-"),
                      "prefix " + self.spoken, self.spoken + "suffix"):
            with self.subTest(value=value):
                events = deepcopy(self.events)
                events[2]["text"] = value
                self.assertIsNone(self.observed(events))

    def test_generated_and_native_labels_and_owners_remain_exact(self):
        mutations = [((1, "text"), self.label + " "), ((1, "pid"), 999),
                     ((2, "pid"), 999), ((2, "synth"), "silence"),
                     ((1, "focus", "name"), self.label + " "),
                     ((2, "focus", "window_handle"), 999),
                     ((2, "focus", "process_id"), 999),
                     ((2, "focus", "states"), ["SELECTED"]),
                     ((2, "focus", "app_name"), "different")]
        for path, value in mutations:
            with self.subTest(path=path):
                events = deepcopy(self.events)
                target = events
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.assertIsNone(self.observed(events))

    def test_explicit_causal_link_is_required_not_event_proximity(self):
        for key in ("speech_link", "speech_indices", "commands"):
            events = deepcopy(self.events)
            del events[2][key]
            with self.subTest(missing=key):
                self.assertIsNone(self.observed(events))
        for field, value in (("schema", "other"), ("generated_sequence", 9),
                             ("generated_sequence", True), ("utterance_index", 18),
                             ("utterance_index", True)):
            events = deepcopy(self.events)
            events[2]["speech_link"][field] = value
            with self.subTest(field=field, value=value):
                self.assertIsNone(self.observed(events))
        for indices in ([17, 17], [True], []):
            events = deepcopy(self.events)
            events[2]["speech_indices"] = indices
            with self.subTest(indices=indices):
                self.assertIsNone(self.observed(events))
        for index in (0, 10000):
            events = deepcopy(self.events)
            events[2]["speech_indices"] = [index]
            events[2]["speech_link"]["utterance_index"] = index
            with self.subTest(outside_observer_index_range=index):
                self.assertIsNone(self.observed(events))

    def test_stale_reordered_or_missing_synthesis_does_not_pass(self):
        self.assertIsNone(self.observed(boundary=2))
        self.assertIsNone(self.observed(self.events[:2]))
        self.assertIsNone(self.observed([self.events[0], self.events[2], self.events[1]]))
        self.assertIsNone(self.observed(self.events + [self.events[2]]))
        for index, value in ((1, 90), (1, 110), (2, 100)):
            events = deepcopy(self.events)
            events[index]["perf_counter_ns"] = value
            with self.subTest(index=index, time=value):
                self.assertIsNone(self.observed(events))

    def test_receipt_consumer_replays_exact_pair_without_promoting_other_speech(self):
        assertion = dict(name="selected-span concrete local voice", required_text=[self.label],
            sequences=[11], actual_text=[self.spoken], native_choice_speech=self.observed())
        owners = {key: value for key, value in self.owners.items() if key != "control_handle"}
        self.assertTrue(probe.verify_director_span_choice_speech(self.events, assertion, self.label, **owners))
        for key, value in (("name", "assistant review"), ("required_text", ["Microsoft David"]),
                           ("sequences", [10]), ("actual_text", [self.label])):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                probe.verify_director_span_choice_speech(self.events, {**assertion, key: value}, self.label, **owners)
        altered = deepcopy(assertion)
        altered["native_choice_speech"]["boundary"]["sequence"] = 8
        with self.assertRaises(AssertionError):
            probe.verify_director_span_choice_speech(self.events, altered, self.label, **owners)

    def test_explicit_language_choice_requires_its_own_exact_causal_speech(self):
        events = deepcopy(self.events)
        for event in events[1:]:
            event["focus"]["name"] = "en-US"
            event["text"] = "en-US"
        receipt = probe.director_span_choice_speech(events, 1, "en-US", **self.owners)
        assertion = dict(name="selected-span explicit language choice", required_text=["en-US"],
            sequences=[11], actual_text=["en-US"], native_choice_speech=receipt)
        owners = {key: value for key, value in self.owners.items() if key != "control_handle"}
        self.assertIn(assertion["name"], probe.SPAN_VOICE_SPEECH)
        self.assertTrue(probe.verify_director_span_choice_speech(events, assertion, "en-US", **owners))
        for value in ("en", "en-us", "uk", "Project language (en)"):
            with self.subTest(value=value), self.assertRaises(AssertionError):
                probe.verify_director_span_choice_speech(events, assertion, value, **owners)


class SpanVoiceNativeFixtureTests(unittest.TestCase):
    def setUp(self):
        self.tree = ast.parse(PROBE.read_text(encoding="utf-8"))
        self.sequence, = [node for node in ast.walk(self.tree)
                          if isinstance(node, ast.FunctionDef) and node.name == "span_voice_sequence"]

    def test_fixture_captions_match_actual_ukrainian_product(self):
        assignment, = [node for node in self.sequence.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "translations"
                               for target in node.targets)]
        for original, translated in ast.literal_eval(assignment.value).items():
            with self.subTest(caption=original):
                self.assertEqual(translated, studio_text("uk", original))

    def test_new_native_route_keeps_real_discovery_predicate_and_deadline(self):
        call, = [node for node in ast.walk(self.sequence) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == "wait"
                 and len(node.args) == 3 and isinstance(node.args[1], ast.Constant)
                 and node.args[1].value == "Studio voice discovery settled"]
        self.assertEqual(ast.literal_eval(call.args[2]), 30)
        body = ast.unparse(call.args[0])
        self.assertEqual(body, "lambda: script.IsEnabled() and (not discovery_cancel.IsEnabled())")
        forbidden = {"assign_span_voice", "clear_span_voices", "SetSelection", "SetFocus", "SetValue"}
        self.assertFalse([node.func.attr for node in ast.walk(self.sequence)
                          if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                          and node.func.attr in forbidden])
        # A cancellation postimage must follow an actual Save, otherwise an
        # unintended in-memory annotation could disappear during later use.
        body = self.sequence.body
        cancelled, = [index for index, node in enumerate(body)
                      if isinstance(node, ast.Expr) and isinstance(node.value, ast.YieldFrom)
                      and isinstance(node.value.value, ast.Call)
                      and isinstance(node.value.value.func, ast.Name)
                      and node.value.value.func.id == "accept_choice"
                      and any(item.arg == "cancel" and ast.literal_eval(item.value) is True
                              for item in node.value.value.keywords)]
        self.assertEqual(ast.unparse(body[cancelled + 1]),
                         "saved_message = text('Project saved, including the original and current reading copy.')")
        freshness = body[cancelled + 2].value
        self.assertEqual(freshness.func.id, "check")
        self.assertEqual(ast.unparse(freshness.args[1]), "status.GetValue() != saved_message")
        self.assertEqual(ast.unparse(body[cancelled + 3]), "press(ord('S'), wx.MOD_CONTROL)")
        completed = body[cancelled + 4].value.value
        self.assertEqual(completed.func.id, "wait")
        self.assertEqual(ast.unparse(completed.args[0]),
                         "lambda: script.IsEnabled() and status.GetValue() == saved_message")
        self.assertEqual(ast.literal_eval(completed.args[2]), 30)
        postimage = body[cancelled + 5].value
        self.assertEqual(postimage.func.id, "check")
        self.assertEqual(ast.unparse(postimage.args[1]), "retain('cancelled') == baseline")
        language_cancelled, = [index for index, node in enumerate(body)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.YieldFrom)
            and isinstance(node.value.value, ast.Call) and isinstance(node.value.value.func, ast.Name)
            and node.value.value.func.id == "choose_language"
            and any(item.arg == "cancel" and ast.literal_eval(item.value) is True
                    for item in node.value.value.keywords)]
        freshness = body[language_cancelled + 1].value
        self.assertEqual(freshness.func.id, "check")
        self.assertEqual(ast.unparse(freshness.args[1]), "status.GetValue() != saved_message")
        self.assertEqual(ast.unparse(body[language_cancelled + 2]), "press(ord('S'), wx.MOD_CONTROL)")
        completed = body[language_cancelled + 3].value.value
        self.assertEqual(completed.func.id, "wait")
        self.assertEqual(ast.unparse(completed.args[0]),
                         "lambda: script.IsEnabled() and status.GetValue() == saved_message")
        self.assertEqual(ast.literal_eval(completed.args[2]), 30)
        postimage = body[language_cancelled + 4].value
        self.assertEqual(postimage.func.id, "check")
        self.assertEqual(ast.unparse(postimage.args[1]), "retain('language-cancelled') == baseline")


if __name__ == "__main__":
    unittest.main()
