"""Rejection boundaries for the real NVDA observation oracle.

These synthetic parser tests never qualify NVDA, native input or audio. The
separate Windows probe must observe the original official screen reader.
"""
from copy import deepcopy
import importlib.util
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_nvda_smoke.py'
spec = importlib.util.spec_from_file_location('nvda_observation_contract', SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class SpokenNonceTests(unittest.TestCase):
    def test_encoding_preserves_all_192_bits_and_every_nibble(self):
        entropy = bytes.fromhex('0123456789abcdef' * 3)
        with patch.object(probe.secrets, 'token_hex', return_value=entropy.hex()) as random_hex:
            nonce = probe.spoken_nonce()
        random_hex.assert_called_once_with(24)
        self.assertEqual(len(nonce), 48)
        self.assertRegex(nonce, r'^[a-p]{48}$')
        self.assertEqual(len(set(nonce)), 16)
        recovered = bytes.fromhex(''.join(format(ord(letter) - ord('a'), 'x')
                                         for letter in nonce))
        self.assertEqual(recovered, entropy)

    def test_each_marker_uses_fresh_randomness(self):
        with patch.object(probe.secrets, 'token_hex',
                          side_effect=['0' * 48, 'f' * 48]) as random_hex:
            first = probe.spoken_nonce()
            second = probe.spoken_nonce()
        self.assertEqual(random_hex.call_count, 2)
        self.assertEqual([call.args for call in random_hex.call_args_list], [(24,), (24,)])
        self.assertEqual(first, 'a' * 48)
        self.assertEqual(second, 'p' * 48)
        self.assertNotEqual(first, second)

    def test_pinned_nvda_dictionary_splits_hex_but_preserves_the_encoded_marker(self):
        # Official NVDA source/builtin.dic at the probe's pinned commit.
        # Git blob: 78e30608dd1e81e3ae91509f12eb177d0f3d138c.
        self.assertEqual(probe.NVDA_UPSTREAM_COMMIT,
                         '08788e99cd9db570966063b549d2cd1f7496493a')
        word_to_digit = re.compile(r'(?=\d)(?<=[^\W\d])')
        observed_id = '42ef56309d414d519403834d1533571b'
        self.assertEqual(word_to_digit.sub(' ', observed_id),
                         '42ef 56309d 414d 519403834d 1533571b')
        original_nonce = '533df3df88385fee7fe20243a2217503579fd84e52caa5a8'
        self.assertNotIn(original_nonce, word_to_digit.sub(' ', original_nonce))
        with patch.object(probe.secrets, 'token_hex', return_value=original_nonce):
            nonce = probe.spoken_nonce()
        source = 'Resonance fixture text ' + nonce + '. Україна.'
        self.assertEqual(word_to_digit.sub(' ', source), source)
        self.assertIn(nonce, word_to_digit.sub(' ', source))

    def test_letter_marker_keeps_exact_session_source_and_fresh_speech_checks(self):
        with patch.object(probe.secrets, 'token_hex', return_value='0' * 48):
            nonce = probe.spoken_nonce()
        altered = 'b' + nonce[1:]
        source = 'Resonance fixture text ' + nonce + '. Україна.\nExact next line.'
        row = dict(sequence=1, nonce=nonce, kind='speech_queued',
                   text='Full source ' + source,
                   focus=dict(process_id=17, name='Full source', text_info=source))
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'observations.jsonl'
            path.write_text(json.dumps(row) + '\n', encoding='utf-8')
            self.assertEqual(probe.records(path, nonce, complete=True), [row])
            with self.assertRaises(ValueError):
                probe.records(path, altered, complete=True)
        self.assertTrue(probe.observed_native_text([row], 0, 17, 'Full source', source))
        changed_source = deepcopy(row)
        changed_source['focus']['text_info'] = source.replace(nonce, altered)
        self.assertFalse(probe.observed_native_text(
            [changed_source], 0, 17, 'Full source', source))
        self.assertIn(nonce, '\n'.join(item['text'] for item in probe.fresh_speech([row], 0, 17)))
        self.assertEqual(probe.fresh_speech([row], 1, 17), [])
        self.assertEqual(probe.fresh_speech([row], 0, 18), [])
        changed_speech = {**row, 'text': row['text'].replace(nonce, altered)}
        self.assertNotIn(nonce, '\n'.join(
            item['text'] for item in probe.fresh_speech([changed_speech], 0, 17)))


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



class FailureDiagnosticsTests(unittest.TestCase):
    """Synthetic diagnostics do not qualify an actual NVDA run."""

    def setUp(self):
        self.expected = "Resonance fixture text proof-token. Україна.\nExact next line."
        self.step = dict(label="Ctrl+R reader", predicate=lambda: True,
                         expected=("Full source", "Resonance fixture text", "proof-token"),
                         native_text=("Full source", self.expected))
        self.focus = dict(process_id=17, name="Full source")

    def snapshot(self, rows, **kwargs):
        return probe.failure_diagnostics(
            self.step, after=23, process_id=17,
            read_rows=kwargs.get("read_rows", lambda: rows),
            read_focus=kwargs.get("read_focus", lambda: "Full source"))

    def test_value_change_is_retained_without_qualifying_native_text_or_speech(self):
        rows = [
            dict(sequence=23, kind="focus", focus={**self.focus, "text_info": self.expected}),
            dict(sequence=24, kind="focus", focus={**self.focus, "text_info": ""}),
            dict(sequence=25, kind="value_change", focus={**self.focus, "text_info": self.expected}),
            dict(sequence=26, kind="speech_queued", text="Full source edit blank", focus=self.focus),
        ]
        original = deepcopy(rows)
        result = self.snapshot(rows)
        self.assertTrue(result["diagnostic_only"])
        self.assertTrue(result["predicate_matched"])
        self.assertFalse(result["native_text_matched"])
        self.assertFalse(result["speech_matched"])
        self.assertEqual(result["native_text_expectation"], dict(name="Full source", text=self.expected))
        self.assertEqual(result["raw_rows"], rows[1:])
        self.assertEqual(result["raw_rows_total"], 3)
        self.assertEqual(result["raw_rows_omitted"], 0)
        self.assertEqual(result["diagnostic_errors"], [])
        self.assertEqual(rows, original)
        self.assertNotIn("status", result)

    def test_native_text_and_speech_are_diagnosed_even_when_ui_predicate_is_false(self):
        self.step["predicate"] = lambda: False
        self.step["native_text"] = ("Full source", lambda: self.expected)
        rows = [dict(sequence=24, kind="speech_queued",
                     text="Full source Resonance fixture text proof-token",
                     focus={**self.focus, "text_info": self.expected.replace("\n", "\r\n")})]
        result = self.snapshot(rows)
        self.assertFalse(result["predicate_matched"])
        self.assertTrue(result["native_text_matched"])
        self.assertTrue(result["speech_matched"])
        self.assertEqual(result["native_text_expectation"]["text"], self.expected)
        self.assertEqual(result["step"], "Ctrl+R reader")
        self.assertEqual(result["after_sequence"], 23)

    def test_diagnostic_reader_errors_do_not_hide_other_observations(self):
        def unavailable():
            raise RuntimeError("native wrapper destroyed")

        self.step["predicate"] = unavailable
        self.step["native_text"] = ("Full source", unavailable)
        rows = [dict(sequence=24, kind="speech_queued",
                     text="Full source Resonance fixture text proof-token", focus=self.focus)]
        result = self.snapshot(rows, read_focus=unavailable)
        self.assertIsNone(result["focus_name"])
        self.assertIsNone(result["predicate_matched"])
        self.assertIsNone(result["native_text_matched"])
        self.assertTrue(result["speech_matched"])
        self.assertEqual(result["raw_rows"], rows)
        self.assertEqual([item["field"] for item in result["diagnostic_errors"]],
                         ["focus_name", "predicate_matched", "native_text_matched"])
        self.assertTrue(all(item["error_type"] == "RuntimeError"
                            for item in result["diagnostic_errors"]))
        json.dumps(result, ensure_ascii=False)

    def test_transcript_read_error_is_unavailable_never_a_false_match(self):
        def invalid_transcript():
            raise ValueError("wrong nonce")

        result = self.snapshot([], read_rows=invalid_transcript)
        self.assertTrue(result["predicate_matched"])
        self.assertIsNone(result["native_text_matched"])
        self.assertIsNone(result["speech_matched"])
        self.assertIsNone(result["raw_rows_total"])
        self.assertIsNone(result["raw_rows_omitted"])
        self.assertEqual(result["raw_rows"], [])
        self.assertEqual(result["native_text_expectation"]["text"], self.expected)
        self.assertEqual(result["diagnostic_errors"],
                         [dict(field="raw_rows", error_type="ValueError", message="wrong nonce")])

    def test_raw_row_count_is_bounded_and_omission_is_explicit(self):
        rows = [dict(sequence=index, kind="value_change", focus=self.focus)
                for index in range(24, 29)]
        with patch.object(probe, "MAX_FAILURE_ROWS", 2):
            result = self.snapshot(rows)
        self.assertEqual(result["raw_rows"], rows[:2])
        self.assertEqual(result["raw_rows_total"], 5)
        self.assertEqual(result["raw_rows_omitted"], 3)

    def test_raw_utf8_bytes_are_bounded_without_altering_kept_rows(self):
        rows = [
            dict(sequence=24, kind="focus", focus=self.focus),
            dict(sequence=25, kind="value_change", focus={**self.focus, "text_info": "😀" * 300}),
            dict(sequence=26, kind="name_change", focus=self.focus),
        ]
        with patch.object(probe, "MAX_FAILURE_ROW_BYTES", 1000):
            result = self.snapshot(rows)
        self.assertEqual(result["raw_rows"], rows[:1])
        self.assertEqual(result["raw_rows_total"], 3)
        self.assertEqual(result["raw_rows_omitted"], 2)
        serialized = json.dumps(result["raw_rows"], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertEqual(result["raw_rows_json_bytes"], len(serialized))
        self.assertLessEqual(len(serialized), 1000)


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
