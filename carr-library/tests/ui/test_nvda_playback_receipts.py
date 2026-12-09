"""Reject non-native or wrong-process speech used as player acceptance evidence."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

PATH = Path(__file__).with_name("native_nvda_playback_smoke.py")
SPEC = importlib.util.spec_from_file_location("player_nvda_receipt_contract", PATH)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


class SpeechReceiptTests(unittest.TestCase):
    def fixture(self):
        rows, assertions = [], []
        requirements = probe.speech_requirements("en")
        for seq, name in enumerate(sorted(probe.SPEECH_NAMES), 1):
            actual = "native " + " ".join(requirements[name])
            rows.append(dict(sequence=seq, kind="synth_speech", pid=2, synth="espeak",
                focus={"process_id": 3}, text=actual))
            assertions.append(dict(name=name, sequences=[seq], actual_text=[actual],
                                   required_text=requirements[name]))
        return dict(nvda={"pid": 2}, product_pid=3, ui_language="en", speech_assertions=assertions), rows

    def test_exact_native_transcript_is_admitted(self):
        report, rows = self.fixture()
        probe.verify_assertions(report, rows)

    def test_generated_text_is_not_synthesizer_input(self):
        report, rows = self.fixture()
        rows[0]["kind"] = "generated_speech"
        with self.assertRaises(AssertionError):
            probe.verify_assertions(report, rows)

    def test_other_nvda_or_product_process_is_refused(self):
        for field in ("pid", "focus"):
            with self.subTest(field=field):
                report, rows = self.fixture()
                rows[0][field] = 900 if field == "pid" else {"process_id": 900}
                with self.assertRaises(AssertionError):
                    probe.verify_assertions(report, rows)

    def test_other_speech_driver_is_refused(self):
        report, rows = self.fixture()
        rows[0]["synth"] = "silence"
        with self.assertRaises(AssertionError):
            probe.verify_assertions(report, rows)

    def test_label_substitution_is_not_actual_speech(self):
        report, rows = self.fixture()
        report["speech_assertions"][0]["actual_text"] = ["claimed control label"]
        with self.assertRaises(AssertionError):
            probe.verify_assertions(report, rows)

    def test_missing_status_route_and_duplicate_route_are_refused(self):
        for replacement in (None, "open"):
            report, rows = self.fixture()
            row = next(item for item in report["speech_assertions"] if item["name"] == "seek refusal")
            if replacement is None:
                report["speech_assertions"].remove(row)
            else:
                row["name"] = replacement
            with self.assertRaises(AssertionError):
                probe.verify_assertions(report, rows)

    def test_duplicate_transcript_sequence_is_refused(self):
        report, rows = self.fixture()
        rows.append(deepcopy(rows[0]))
        with self.assertRaises(AssertionError):
            probe.verify_assertions(report, rows)

    def test_claimed_error_must_occur_in_actual_speech(self):
        report, rows = self.fixture()
        report["speech_assertions"][0]["required_text"] = ["a different error"]
        with self.assertRaises(AssertionError):
            probe.verify_assertions(report, rows)

    def test_pre_action_and_foreign_events_cannot_satisfy_checkpoint(self):
        _, rows = self.fixture()
        self.assertEqual(probe.owned_speech(rows, len(rows), nvda_pid=2, product_pid=3), [])
        self.assertEqual(probe.owned_speech(rows, 0, nvda_pid=2, product_pid=999), [])

    def test_self_declared_caption_cannot_weaken_fixed_locale_expectations(self):
        report, rows = self.fixture()
        report["speech_assertions"][0]["required_text"] = ["native"]
        with self.assertRaises(AssertionError):
            probe.verify_assertions(report, rows)

    def test_wrong_locale_cannot_relabel_english_speech_as_ukrainian(self):
        report, rows = self.fixture()
        report["ui_language"] = "uk"
        with self.assertRaises(AssertionError):
            probe.verify_assertions(report, rows)


class PlaybackEditNameTests(unittest.TestCase):
    def test_composite_spin_names_the_actual_owned_edit_in_both_locales(self):
        from carr_library.ui import playback_controls

        class Edit:
            pass

        edit = Edit()
        control = Mock()
        control.GetChildren.return_value = [object(), edit]
        wx = SimpleNamespace(Platform="__WXMSW__", TextCtrl=Edit)
        with patch.object(playback_controls, "set_accessible_edit_name") as native_name:
            for label in ("Playback speed multiplier", "Множник швидкості відтворення"):
                playback_controls._name_playback_spin(wx, control, label)
                control.SetName.assert_called_with(label)
                native_name.assert_called_with(edit, label)
            self.assertEqual(native_name.call_count, 2)

    def test_unexpected_composite_structure_cannot_silently_pass(self):
        from carr_library.ui import playback_controls

        class Edit:
            pass

        control = Mock()
        wx = SimpleNamespace(Platform="__WXMSW__", TextCtrl=Edit)
        with patch.object(playback_controls, "set_accessible_edit_name") as native_name:
            for children in ([], [Edit(), Edit()]):
                control.GetChildren.return_value = children
                with self.assertRaises(RuntimeError):
                    playback_controls._name_playback_spin(wx, control, "Speed")
            native_name.assert_not_called()

    def test_other_wx_ports_keep_normal_control_name(self):
        from carr_library.ui import playback_controls
        control = Mock()
        with patch.object(playback_controls, "set_accessible_edit_name") as native_name:
            playback_controls._name_playback_spin(SimpleNamespace(Platform="__WXGTK__"), control, "Speed")
        control.SetName.assert_called_once_with("Speed")
        control.GetChildren.assert_not_called()
        native_name.assert_not_called()


if __name__ == "__main__":
    unittest.main()
