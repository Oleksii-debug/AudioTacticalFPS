"""Pure contracts for choosing a single modal on director failure."""
from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


_spec = importlib.util.spec_from_file_location(
    "native_director_probe", Path(__file__).with_name("native_nvda_research_smoke.py"))
_probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_probe)
choose = _probe.director_modal_to_close


class Modal:
    def __init__(self, handle):
        self.handle = handle

    def GetHandle(self):
        return self.handle


class DirectorModalCleanupTests(unittest.TestCase):
    def setUp(self):
        self.assistant = Modal(1)
        self.studio = Modal(2)
        self.error = Modal(3)
        self.stack = [self.assistant, self.studio]

    def test_child_before_parent_even_if_parent_is_foreground(self):
        self.assertIs(choose([self.assistant, self.studio], self.stack, 1),
                      self.studio)

    def test_known_stack_independent_of_enumeration(self):
        self.assertIs(choose([self.studio, self.assistant], self.stack, 0),
                      self.studio)

    def test_unknown_foreground_error_before_known_child(self):
        self.assertIs(choose([self.assistant, self.studio, self.error], self.stack, 3),
                      self.error)

    def test_parent_only_after_child_has_returned(self):
        self.assertIs(choose([self.assistant], self.stack, 0), self.assistant)

    def test_empty_returns_none(self):
        self.assertIsNone(choose([], self.stack, 0))

    def test_unknown_modal_fallback(self):
        self.assertIs(choose([self.error], [], 0), self.error)


class DirectorPlanSpeechTests(unittest.TestCase):
    def row(self, name, text, handle=2, states=("READONLY", "FOCUSED")):
        return {"text": text, "focus": {"name": name, "window_handle": handle, "states": states}}

    def test_rejects_ffmpeg_name_even_when_value_contains_english_plan(self):
        label = "Production plan; exact roles, directions and local output"
        row = self.row("FFmpeg: not found", "F Fmpeg: not found edit read only Local production plan")
        self.assertEqual(_probe.director_plan_speech([row], 2, label), [])

    def test_rejects_another_control_and_editable_control(self):
        label = "Production plan; exact roles, directions and local output"
        rows = [self.row(label, label, 3), self.row(label, label, states=("FOCUSED",))]
        self.assertEqual(_probe.director_plan_speech(rows, 2, label), [])

    def test_accepts_localized_native_name_and_spoken_caption(self):
        for label in ("Production plan; exact roles, directions and local output",
                      "План виробництва; точні ролі, вказівки й локальний результат"):
            with self.subTest(label=label):
                row = self.row(label, label + "   edit read only")
                self.assertEqual(_probe.director_plan_speech([row], 2, label), [row])

    def test_rejects_correct_name_when_only_value_contains_caption(self):
        label = "Production plan; exact roles, directions and local output"
        row = self.row(label, "wrong caption edit Local production plan")
        self.assertEqual(_probe.director_plan_speech([row], 2, label), [])


class DirectorNativePromptTests(unittest.TestCase):
    def matches(self, handle=2, owner=1, pid=42, title="Save"):
        return _probe.director_native_prompt_owned(handle, owner, pid, title,
            expected_owner=1, expected_pid=42, expected_title="Save")

    def test_exact_owned_native_child(self):
        self.assertTrue(self.matches())

    def test_rejects_parent_or_missing_handle(self):
        for handle in (0, None, 1, True):
            with self.subTest(handle=handle):
                self.assertFalse(self.matches(handle=handle))

    def test_rejects_unrelated_owner(self):
        self.assertFalse(self.matches(owner=3))

    def test_rejects_other_process(self):
        self.assertFalse(self.matches(pid=43))

    def test_rejects_wrong_caption(self):
        self.assertFalse(self.matches(title="Other prompt"))


class DirectorChoiceButtonTests(unittest.TestCase):
    ids = {"cancel": 5101, "save": 5103, "discard": 5104}

    def choose(self, rows, choice="cancel", language="uk"):
        return _probe.director_choice_button(rows, choice, language, self.ids)

    def test_native_zero_ids_both_locales(self):
        for language, labels in (("en", ("Save changes", "Discard changes", "Cancel")),
                                 ("uk", ("Зберегти зміни", "Відхилити зміни", "Скасувати"))):
            rows = [(10+i, 0, label) for i, label in enumerate(labels)]
            for i, choice in enumerate(("save", "discard", "cancel")):
                self.assertEqual(self.choose(rows, choice, language), (10+i, labels[i]))

    def test_known_id_with_wrong_language_rejected(self):
        self.assertIsNone(self.choose([(12, 2, "Cancel")]))

    def test_contradictory_id_rejected(self):
        self.assertIsNone(self.choose([(12, 6, "Скасувати")]))

    def test_duplicate_caption_rejected(self):
        self.assertIsNone(self.choose([(12, 0, "Скасувати"), (13, 2, "Скасувати")]))

    def test_native_and_toolkit_ids_and_mnemonic(self):
        for cid in (2, self.ids["cancel"]):
            self.assertEqual(self.choose([(12, cid, "&Скасувати")]), (12, "&Скасувати"))

    def test_missing_handle_rejected(self):
        self.assertIsNone(self.choose([(0, 0, "Скасувати")]))


class DirectorBoundedUnwindTests(unittest.TestCase):
    def test_never_reenters_same_modal_and_stops_after_bound(self):
        state, action = _probe.director_unwind_step((None, 0), 2, limit=2)
        self.assertEqual(action, "close")
        state, action = _probe.director_unwind_step(state, 2, limit=2)
        self.assertEqual(action, "wait")
        state, action = _probe.director_unwind_step(state, 2, limit=2)
        self.assertEqual(action, "wait")
        self.assertEqual(_probe.director_unwind_step(state, 2, limit=2), (state, "stop"))

    def test_next_parent_can_close_only_after_selection_changes(self):
        state, action = _probe.director_unwind_step((2, 1), 1)
        self.assertEqual((state, action), ((1, 0), "close"))


class DirectorDiagnosticsTests(unittest.TestCase):
    def test_native_fault_diagnostics_leave_other_threads_to_the_hang_watchdog(self):
        # Stop at the platform boundary: this exercises actual probe startup
        # and failure cleanup without importing wx or starting native processes.
        diagnostics = Mock()
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "result"
            argv = ["probe", "--nvda-root", temporary, "--output", str(output),
                    "--journey", "director"]
            with patch.object(_probe.sys, "argv", argv), \
                 patch.object(_probe.sys, "platform", "contract-only"), \
                 patch.object(_probe, "faulthandler", diagnostics), \
                 redirect_stdout(StringIO()):
                self.assertEqual(_probe.main(), 1)
            report = json.loads((output / "result.json").read_text(encoding="utf-8"))
        diagnostics.enable.assert_called_once_with(all_threads=False)
        diagnostics.dump_traceback_later.assert_called_once_with(120, repeat=True)
        diagnostics.cancel_dump_traceback_later.assert_called_once_with()
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["checks"], [])
        self.assertEqual(len(report["failures"]), 1)
        self.assertIn("requires actual Windows", report["failures"][0])


if __name__ == "__main__":
    unittest.main()
