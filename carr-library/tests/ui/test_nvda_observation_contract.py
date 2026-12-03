"""Rejection boundaries for the real NVDA observation oracle.

These synthetic parser tests never qualify NVDA, native input or audio. The
separate Windows probe must observe the original official screen reader.
"""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_nvda_smoke.py'
spec = importlib.util.spec_from_file_location('nvda_observation_contract', SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / 'observations.jsonl'
        self.nonce = 'owned-session'

    def write(self, rows):
        self.path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')

    def test_absence_or_partial_record_is_never_complete_evidence(self):
        self.assertEqual([], probe.records(self.path, self.nonce))
        self.path.write_bytes(b'{"sequence":1')
        self.assertEqual([], probe.records(self.path, self.nonce))
        with self.assertRaises(ValueError):
            probe.records(self.path, self.nonce, complete=True)

    def test_live_reader_ignores_only_the_incomplete_tail(self):
        row = dict(sequence=1, nonce=self.nonce, kind='startup_complete')
        self.write([row])
        with self.path.open('ab') as stream:
            stream.write(b'{"sequence":2')
        self.assertEqual([row], probe.records(self.path, self.nonce))
        with self.assertRaises(ValueError):
            probe.records(self.path, self.nonce, complete=True)

    def test_session_identity_and_contiguous_sequence_are_required(self):
        for rows in (
            [dict(sequence=1, nonce='other-session')],
            [dict(sequence=True, nonce=self.nonce)],
            [dict(sequence=2, nonce=self.nonce)],
            [dict(sequence=1, nonce=self.nonce), dict(sequence=1, nonce=self.nonce)],
            [dict(sequence=1, nonce=self.nonce), dict(sequence=3, nonce=self.nonce)],
            [None],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.write(rows)
                probe.records(self.path, self.nonce)

    def test_malformed_complete_record_and_oversized_transcript_fail(self):
        self.path.write_bytes(b'{broken}\n')
        with self.assertRaises(json.JSONDecodeError):
            probe.records(self.path, self.nonce)
        self.path.write_bytes(b' ' * (probe.MAX_TRANSCRIPT_BYTES + 1))
        with self.assertRaises(ValueError):
            probe.records(self.path, self.nonce)


class SpeechAndTextInfoTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(sequence=7, kind='speech_queued', text='First exact source proof-token',
                        focus=dict(process_id=17, name='Full source', text_info='Exact Україна.\r\nNext.'))

    def test_only_fresh_owned_real_speech_records_qualify(self):
        self.assertEqual([self.row], probe.fresh_speech([self.row], 6, 17))
        self.assertEqual([], probe.fresh_speech([self.row], 7, 17))
        self.assertEqual([], probe.fresh_speech([self.row], 6, 18))
        for key, value in dict(kind='focus', text=['invented', 'parts']).items():
            self.assertEqual([], probe.fresh_speech([{**self.row, key: value}], 6, 17))

    def test_textinfo_requires_exact_control_process_sequence_and_content(self):
        self.assertTrue(probe.observed_native_text(
            [self.row], 6, 17, 'Full source', 'Exact Україна.\nNext.'))
        for after, pid, name, text in (
            (7, 17, 'Full source', 'Exact Україна.\nNext.'),
            (6, 18, 'Full source', 'Exact Україна.\nNext.'),
            (6, 17, 'Another field', 'Exact Україна.\nNext.'),
            (6, 17, 'Full source', 'Exact Україна.\nNext. '),
            (6, 17, 'Full source', 'Changed Україна.\nNext.'),
        ):
            with self.subTest(after=after, pid=pid, name=name, text=text):
                self.assertFalse(probe.observed_native_text([self.row], after, pid, name, text))
        changed = deepcopy(self.row)
        changed['focus']['text_info'] = None
        self.assertFalse(probe.observed_native_text(
            [changed], 6, 17, 'Full source', 'Exact Україна.\nNext.'))

    def test_line_end_normalization_does_not_change_other_source_characters(self):
        expected = 'Original {title} & text 😀.\nUnknown printed page.'
        self.assertTrue(probe.native_text_matches(expected.replace('\n', '\r\n'), expected))
        self.assertFalse(probe.native_text_matches(None, expected))
        self.assertFalse(probe.native_text_matches(expected + ' ', expected))


class CheckboxSpeechTests(unittest.TestCase):
    def setUp(self):
        self.name = "NVDA keyboard acceptance"
        self.row = dict(kind="speech_queued", text=self.name + " check box checked",
                        focus=dict(process_id=17, name=self.name, role="CHECKBOX",
                                   states=["CHECKED", "FOCUSABLE", "FOCUSED", "SELECTED"]))

    def matches(self, row, checked):
        return probe.checkbox_speech_matches(row, checked, pid=17, name=self.name)

    def test_real_role_state_and_positive_speech_are_required_together(self):
        self.assertTrue(self.matches(self.row, True))
        row = deepcopy(self.row)
        row["text"] = "  CHECKED\t"
        self.assertTrue(self.matches(row, True))
        row["text"] = self.name + " check box"
        self.assertFalse(self.matches(row, True))

    def test_unchecked_speech_qualifies_while_row_remains_selected(self):
        row = deepcopy(self.row)
        row["focus"]["states"].remove("CHECKED")
        row["text"] = "not\nchecked"
        self.assertTrue(self.matches(row, False))
        self.assertFalse(self.matches(row, True))
        row["focus"]["states"].remove("SELECTED")
        self.assertTrue(self.matches(row, False))

    def test_selection_words_and_listitem_role_never_establish_check_state(self):
        row = deepcopy(self.row)
        row["focus"]["states"].remove("CHECKED")
        for role, text in (("LISTITEM", "not selected"), ("LISTITEM", "not checked"),
                           ("CHECKBOX", "not selected"), ("CHECKBOX", self.name)):
            with self.subTest(role=role, text=text):
                row["focus"]["role"], row["text"] = role, text
                self.assertFalse(self.matches(row, False))

    def test_negative_speech_cannot_pass_as_the_substring_checked(self):
        for text in ("not checked", "unchecked", "checked not checked",
                     "checked unchecked", "prechecked"):
            with self.subTest(text=text):
                self.assertFalse(self.matches({**self.row, "text": text}, True))

    def test_speech_and_native_state_cannot_contradict_each_other(self):
        row = deepcopy(self.row)
        row["text"] = "not checked"
        self.assertFalse(self.matches(row, False))
        row["focus"]["states"].remove("CHECKED")
        row["text"] = "checked"
        self.assertFalse(self.matches(row, True))
        self.assertFalse(self.matches(row, False))

    def test_other_process_name_role_or_event_does_not_qualify(self):
        for field, value in (("process_id", 18), ("process_id", True),
                             ("name", "Other library"), ("role", "LISTITEM")):
            with self.subTest(field=field):
                row = deepcopy(self.row)
                row["focus"][field] = value
                self.assertFalse(self.matches(row, True))
        self.assertFalse(self.matches({**self.row, "kind": "focus"}, True))

    def test_missing_or_malformed_observations_fail_closed(self):
        for row in (None, [], {}, {**self.row, "focus": None},
                    {**self.row, "text": ["checked"]}):
            with self.subTest(row=row):
                self.assertFalse(self.matches(row, True))
        for states in (None, "CHECKED", ["CHECKED", None]):
            with self.subTest(states=states):
                row = deepcopy(self.row)
                row["focus"]["states"] = states
                self.assertFalse(self.matches(row, True))


class StartupIdentityTests(unittest.TestCase):
    def test_actual_identity_and_isolated_paths_are_required(self):
        with TemporaryDirectory() as temporary:
            profile = Path(temporary) / 'profile'
            observer = profile / 'scratchpad/globalPlugins/resonanceObserver.py'
            row = dict(kind='startup_complete', nvda_version=probe.NVDA_VERSION,
                       nvda_pid=91, target_pid=17, synthesizer='espeak',
                       config_path=str(profile), observer_path=str(observer))
            kwargs = dict(pid=91, target_pid=17, profile=profile, observer=observer)
            probe.validate_startup(row, **kwargs)
            for key, value in dict(kind='speech_queued', nvda_version='different',
                    nvda_pid=92, target_pid=18, config_path=str(profile.parent),
                    observer_path=str(profile), synthesizer='speechSpySynthDriver').items():
                with self.subTest(field=key), self.assertRaises(ValueError):
                    probe.validate_startup({**row, key: value}, **kwargs)
            # Original NVDA's documented fallback is recorded, never replaced
            # with a synthetic driver. Queue qualification is separate from audio.
            probe.validate_startup({**row, 'synthesizer': 'silence'}, **kwargs)


if __name__ == '__main__':
    unittest.main()
