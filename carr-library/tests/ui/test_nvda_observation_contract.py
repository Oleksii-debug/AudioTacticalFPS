"""Rejection boundaries for the real NVDA observation oracle.

These synthetic parser tests never qualify NVDA, native input or audio. The
separate Windows probe must observe the original official screen reader.
"""
import ast
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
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


# Exact preserved speech rows from failed 8f run 47058679368, decoded by
# reader run 47081566631. Raw reader log blob 4dc43ffdcffbbe88c658114c76923e927da4d9a6;
# all four original phase records blob c1230d74c05dfd0cc8f468735a2341cd58c4f367.
# The historical acceptance remains FAIL; these are parser regression inputs.
ACTUAL_READER_SPEECH = json.loads(r'''[
  {
    "language": "uk",
    "mode": "installed",
    "transcript_sha256": "ca9d6cfd8b6dbf3c6b3a5a04c9ecfaadc2d1133f7c3652f1992adf0fa1972d65",
    "row": {
      "commands": [
        "LangChangeCommand",
        "FocusLossCancellableSpeechCommand"
      ],
      "focus": {
        "name": "Повна сторінка або фрагмент тексту джерела",
        "process_id": 2352,
        "role": "EDITABLETEXT",
        "states": [
          "FOCUSABLE",
          "FOCUSED",
          "MULTILINE",
          "READONLY"
        ],
        "text_info": "Resonance fixture text a4636d2b9c0844952b82f7433e6186a9118ee9cf9eb741fd. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "value": "Resonance fixture text a4636d2b9c0844952b82f7433e6186a9118ee9cf9eb741fd. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "windowClassName": "Edit",
        "windowHandle": 131896
      },
      "kind": "speech_queued",
      "monotonic": 592.5310027,
      "nonce": "a4636d2b9c0844952b82f7433e6186a9118ee9cf9eb741fd",
      "sequence": 28,
      "text": "Повна сторінка або фрагмент тексту джерела   edit   read only   multi line   Resonance fixture text a 4636d 2b 9c 0844952b 82f 7433e 6186a 9118ee 9cf 9eb 741fd. Український оригінал збережено.  "
    }
  },
  {
    "language": "uk",
    "mode": "source",
    "transcript_sha256": "efed94f60ab6e6282a081c439e026746533651f8e5c483d6f317dd5e623ad0f8",
    "row": {
      "commands": [
        "LangChangeCommand",
        "FocusLossCancellableSpeechCommand"
      ],
      "focus": {
        "name": "Повна сторінка або фрагмент тексту джерела",
        "process_id": 4764,
        "role": "EDITABLETEXT",
        "states": [
          "FOCUSABLE",
          "FOCUSED",
          "MULTILINE",
          "READONLY"
        ],
        "text_info": "Resonance fixture text 269f311f10b08e1ed227a6135e12cbe3ea4500046d2bec08. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "value": "Resonance fixture text 269f311f10b08e1ed227a6135e12cbe3ea4500046d2bec08. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "windowClassName": "Edit",
        "windowHandle": 66330
      },
      "kind": "speech_queued",
      "monotonic": 562.2309905,
      "nonce": "269f311f10b08e1ed227a6135e12cbe3ea4500046d2bec08",
      "sequence": 29,
      "text": "Повна сторінка або фрагмент тексту джерела   edit   read only   multi line   Resonance fixture text 269f 311f 10b 08e 1ed 227a 6135e 12cbe 3ea 4500046d 2bec 08. Український оригінал збережено.  "
    }
  },
  {
    "language": "en",
    "mode": "installed",
    "transcript_sha256": "7a2f5dbed724dfd797e239bbb6b73118f790af9faf6233d610443f7ca5b126b1",
    "row": {
      "commands": [
        "LangChangeCommand",
        "FocusLossCancellableSpeechCommand"
      ],
      "focus": {
        "name": "Full source page or text segment",
        "process_id": 736,
        "role": "EDITABLETEXT",
        "states": [
          "FOCUSABLE",
          "FOCUSED",
          "MULTILINE",
          "READONLY"
        ],
        "text_info": "Resonance fixture text e09dcf8518206b59337639fd19693a1bdd17e617c1aebbcf. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "value": "Resonance fixture text e09dcf8518206b59337639fd19693a1bdd17e617c1aebbcf. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "windowClassName": "Edit",
        "windowHandle": 458800
      },
      "kind": "speech_queued",
      "monotonic": 466.3438116,
      "nonce": "e09dcf8518206b59337639fd19693a1bdd17e617c1aebbcf",
      "sequence": 28,
      "text": "Full source page or text segment   edit   read only   multi line   Resonance fixture text e 09dcf 8518206b 59337639fd 19693a 1bdd 17e 617c 1aebbcf. Український оригінал збережено.  "
    }
  },
  {
    "language": "en",
    "mode": "source",
    "transcript_sha256": "c5f4a7d9eec0fbc77de4c35d494c166754b1daa6d00063dd010b300397c80cd6",
    "row": {
      "commands": [
        "LangChangeCommand",
        "FocusLossCancellableSpeechCommand"
      ],
      "focus": {
        "name": "Full source page or text segment",
        "process_id": 1592,
        "role": "EDITABLETEXT",
        "states": [
          "FOCUSABLE",
          "FOCUSED",
          "MULTILINE",
          "READONLY"
        ],
        "text_info": "Resonance fixture text 336bc5552339ec5daf0a6468e78e663d81a60529cf8d5a6c. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "value": "Resonance fixture text 336bc5552339ec5daf0a6468e78e663d81a60529cf8d5a6c. Український оригінал збережено.\r\nThis source is synthetic, local and unchanged by bookmarks.",
        "windowClassName": "Edit",
        "windowHandle": 66304
      },
      "kind": "speech_queued",
      "monotonic": 435.8997345,
      "nonce": "336bc5552339ec5daf0a6468e78e663d81a60529cf8d5a6c",
      "sequence": 28,
      "text": "Full source page or text segment   edit   read only   multi line   Resonance fixture text 336bc 5552339ec 5daf 0a 6468e 78e 663d 81a 60529cf 8d 5a 6c. Український оригінал збережено.  "
    }
  }
]''')


class NonceSpeechTests(unittest.TestCase):
    def matches(self, rows, nonce, *, after=23, pid=None, label=None):
        first = rows[0]
        pid = first['focus']['process_id'] if pid is None else pid
        label = first['focus']['name'] if label is None else label
        return probe.observed_speech(rows, after, pid,
            (label, 'Resonance fixture text', nonce), nonce=nonce)

    def assert_actual_case(self, index):
        original = ACTUAL_READER_SPEECH[index]['row']
        row = deepcopy(original)
        nonce, focus = row['nonce'], row['focus']
        expected = ('Resonance fixture text ' + nonce
            + '. Український оригінал збережено.\n'
            + 'This source is synthetic, local and unchanged by bookmarks.')
        self.assertNotIn(nonce, row['text'])
        self.assertTrue(self.matches([row], nonce))
        self.assertTrue(probe.observed_native_text(
            [row], 23, focus['process_id'], focus['name'], expected))
        self.assertEqual(row, original)

    def test_actual_uk_installed_nonce_spacing(self):
        self.assert_actual_case(0)

    def test_actual_uk_source_nonce_spacing(self):
        self.assert_actual_case(1)

    def test_actual_en_installed_nonce_spacing(self):
        self.assert_actual_case(2)

    def test_actual_en_source_nonce_spacing(self):
        self.assert_actual_case(3)

    def source_row(self, token):
        row = deepcopy(ACTUAL_READER_SPEECH[3]['row'])
        row['text'] = (row['focus']['name'] + ' edit read only multi line '
                       + 'Resonance fixture text ' + token + '. Український оригінал збережено.')
        return row

    def test_changed_missing_and_reordered_nonce_are_rejected(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        for token in ('', 'not the nonce', 'f' + nonce[1:], nonce[::-1],
                      nonce[:12] + '-' + nonce[12:], nonce[:12] + '_' + nonce[12:]):
            with self.subTest(token=token):
                self.assertFalse(self.matches([self.source_row(token)], nonce))

    def test_all_48_characters_and_the_complete_nonce_span_are_required(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        for token in (nonce[:-1], nonce[1:], 'a ' + nonce, nonce + ' a',
                      nonce + 'x', 'x' + nonce):
            with self.subTest(token=token):
                self.assertFalse(self.matches([self.source_row(token)], nonce))

    def test_only_internal_whitespace_of_this_explicit_nonce_is_normalized(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        self.assertTrue(self.matches([self.source_row(nonce)], nonce))
        self.assertTrue(self.matches([self.source_row(' '.join(nonce))], nonce))
        row = self.source_row(' '.join(nonce))
        row['text'] = row['text'].replace('Resonance fixture text', 'Resonancefixturetext')
        self.assertFalse(self.matches([row], nonce))
        for invalid in (nonce[:-1], nonce + 'a', 'z' * 48):
            with self.subTest(invalid=invalid):
                self.assertFalse(self.matches([self.source_row(invalid)], invalid))

    def test_non_ascii_or_non_space_nonce_separators_are_rejected(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        for separator in ('\t', '\n', '\u00a0'):
            with self.subTest(separator=repr(separator)):
                token = nonce[:12] + separator + nonce[12:]
                self.assertFalse(self.matches([self.source_row(token)], nonce))

    def test_nonce_cannot_be_reassembled_from_different_speech_rows(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        first, second = self.source_row(nonce[:24]), self.source_row(nonce[24:])
        second['sequence'] = first['sequence'] + 1
        self.assertFalse(self.matches([first, second], nonce))

    def test_nonce_requires_fresh_owned_real_speech_and_same_row_context(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        row = self.source_row(' '.join(nonce))
        self.assertFalse(self.matches([row], nonce, after=row['sequence']))
        self.assertFalse(self.matches([row], nonce, pid=row['focus']['process_id'] + 1))
        self.assertFalse(self.matches([{**row, 'kind': 'focus'}], nonce))
        self.assertFalse(self.matches([{**row, 'text': ['invented', nonce]}], nonce))
        missing = deepcopy(row)
        missing['text'] = missing['text'].replace(missing['focus']['name'], 'Another field')
        other = deepcopy(row)
        other['sequence'] += 1
        other['text'] = other['focus']['name']
        self.assertFalse(self.matches([missing, other], nonce))

    def test_ordinary_expected_speech_keeps_its_existing_literal_semantics(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        first, second = self.source_row(''), self.source_row('')
        first['text'], second['text'] = 'Reading operation', 'Source verified'
        second['sequence'] += 1
        expected = ('reading operation', 'source verified')
        pid = first['focus']['process_id']
        self.assertTrue(probe.observed_speech([first, second], 23, pid, expected, nonce=nonce))
        first['text'] = 'Readingoperation'
        self.assertFalse(probe.observed_speech([first, second], 23, pid, expected, nonce=nonce))

    def test_nonce_context_must_be_in_the_same_actual_utterance(self):
        nonce = ACTUAL_READER_SPEECH[3]['row']['nonce']
        first, second = self.source_row(''), self.source_row(' '.join(nonce))
        second['sequence'] += 1
        second['text'] = second['text'].replace('Resonance fixture text', 'Another source')
        self.assertFalse(self.matches([first, second], nonce))


class NativeTextInjectionTests(unittest.TestCase):
    """Exercise the real probe helper against wx's bytes-only Text contract.

    This source-level regression does not qualify native keyboard delivery;
    the unchanged Windows scenarios must still perform all actual actions.
    """
    def setUp(self):
        tree = ast.parse(SCRIPT.read_text(encoding='utf-8'), filename=str(SCRIPT))
        helpers = [node for node in ast.walk(tree)
                   if isinstance(node, ast.FunctionDef) and node.name == 'write_text']
        self.assertEqual(1, len(helpers))
        self.events = []
        self.accept = True

        def text(value):
            if type(value) is not bytes:
                raise TypeError("UIActionSimulator.Text requires bytes")
            self.events.append(('text', value))
            return self.accept

        self.namespace = {
            'own_foreground': lambda: self.events.append(('foreground',)),
            'simulator': SimpleNamespace(Text=text),
        }
        module = ast.Module(body=helpers, type_ignores=[])
        exec(compile(module, str(SCRIPT), 'exec'), self.namespace)
        self.write_text = self.namespace['write_text']

    def test_actual_scenario_strings_reach_native_api_as_unchanged_ascii_bytes(self):
        for value in ('0', '1', 'NVDA keyboard bookmark', 'Resonance fixture'):
            with self.subTest(value=value):
                self.events.clear()
                self.write_text(value)
                self.assertEqual([('foreground',), ('text', value.encode('ascii'))],
                                 self.events)

    def test_non_ascii_remains_rejected_before_native_text_injection(self):
        with self.assertRaisesRegex(RuntimeError, 'Native synthetic text input failed'):
            self.write_text('Україна')
        self.assertEqual([('foreground',)], self.events)

    def test_native_api_failure_remains_an_action_failure(self):
        self.accept = False
        with self.assertRaisesRegex(RuntimeError, 'Native synthetic text input failed'):
            self.write_text('0')
        self.assertEqual([('foreground',), ('text', b'0')], self.events)

    def test_unowned_foreground_prevents_any_native_text_input(self):
        def refuse():
            raise RuntimeError('Foreground is not owned')
        self.namespace['own_foreground'] = refuse
        with self.assertRaisesRegex(RuntimeError, 'Foreground is not owned'):
            self.write_text('0')
        self.assertEqual([], self.events)


if __name__ == '__main__':
    unittest.main()
