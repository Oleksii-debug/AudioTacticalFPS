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
        label = "Fixture local voice — en-US — " + self.voice
        start = probe.SPAN_VOICE_SOURCE.index(probe.SPAN_VOICE_TEXT)
        end = start + len(probe.SPAN_VOICE_TEXT)
        self.evidence = dict(status="PASS", fixture="owned literal source; no synthesis",
            project_id=studio.project_id, source_sha256=studio.draft.source_sha256,
            routes=["select", "cancel", "assign", "save", "reopen", "remove", "reopen"],
            source_preserved=True, reopened_by_keyboard=True, production_synthesis="NOT_RUN",
            selected_voice=self.voice, voice_choice=label, voice_choices=[label],
            selection=dict(source_start=start, source_end=end, text=probe.SPAN_VOICE_TEXT,
                           native_start=start + 1, native_end=end + 1),
            reopened_assignment=f"{start}–{end}: {probe.SPAN_VOICE_TEXT} — {self.voice}", artifacts={})
        baseline = studio.project_path.read_bytes()
        self.retain("baseline", baseline)
        self.retain("cancelled", baseline)
        studio.assign_span_voice(start, end, self.voice)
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
        self.retain("cancelled", (self.root / "span-assigned.json").read_bytes())
        with self.assertRaises(AssertionError):
            self.verify()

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


if __name__ == "__main__":
    unittest.main()
