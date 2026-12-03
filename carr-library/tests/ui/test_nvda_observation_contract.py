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
