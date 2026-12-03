"""Stdlib contracts for retained NVDA evidence; no simulated NVDA PASS."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_installed_nvda_smoke.py'
spec = importlib.util.spec_from_file_location('installed_nvda_probe_contracts', SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def segment(text):
    return ('IO - inputCore.InputManager.executeGesture (12:00:00.000) - winInputHook (1):\n'
            'Input: kb(desktop):NVDA+tab\n'
            'IO - speech.speech.speak (12:00:00.020) - MainThread (2):\n'
            'Speaking ' + repr([text, 'button']) + '\n').encode('utf-8')


class RetainedAnnouncementContracts(unittest.TestCase):
    def evidence(self):
        raw, observations = b'', []
        for control, label, action in probe.EXPECTED:
            start = len(raw)
            raw += segment(label)
            observations.append(dict(control=control, expected_name=label, navigation=action,
                query='NVDA+Tab', speech=probe.captured_speech(raw[start:]),
                log_start=start, log_end=len(raw), native_focus='PASS', foreground_owner='PASS'))
        return raw, observations

    def test_requires_an_actual_focus_query_before_speech(self):
        stale = b"Speaking ['old label']\n"
        self.assertEqual(probe.captured_speech(stale), [])
        raw = stale + segment('Бібліотека й тема дослідження')
        self.assertEqual(probe.captured_speech(raw), ['Бібліотека й тема дослідження button'])

    def test_handles_utf8_and_nonliteral_speech_commands_without_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / 'must-not-exist'
            expression = ("[LangChangeCommand('uk'), 'Назва', "
                          "__import__('pathlib').Path(" + repr(str(marker)) + ").touch(), 'button']")
            raw = ('Input: kb(desktop):NVDA+tab\nSpeaking ' + expression + '\n').encode('utf-8')
            self.assertEqual(probe.captured_speech(raw), ['Назва button'])
            self.assertFalse(marker.exists())

    def test_wrong_input_and_incomplete_logger_records_are_not_evidence(self):
        self.assertEqual(probe.captured_speech(b"Input: kb(desktop):tab\nSpeaking ['label']\n"), [])
        self.assertEqual(probe.captured_speech(b"Input: kb(desktop):NVDA+tab\nSpeaking ['unfinished\n"), [])

    def test_parent_rederives_every_retained_announcement(self):
        raw, observations = self.evidence()
        probe.validate_observations(observations, raw)
        observations[2]['speech'] = ['fabricated announcement']
        with self.assertRaisesRegex(AssertionError, 'retained NVDA log'):
            probe.validate_observations(observations, raw)

    def test_stale_log_ranges_and_missing_focus_are_refused(self):
        raw, observations = self.evidence()
        observations[1]['log_start'] = 0
        with self.assertRaisesRegex(AssertionError, 'log boundaries'):
            probe.validate_observations(observations, raw)
        raw, observations = self.evidence()
        observations[3]['native_focus'] = 'NOT_RUN'
        with self.assertRaisesRegex(AssertionError, 'retained NVDA log'):
            probe.validate_observations(observations, raw)

    def test_missing_case_cannot_be_a_success(self):
        raw, observations = self.evidence()
        with self.assertRaisesRegex(AssertionError, 'five'):
            probe.validate_observations(observations[:-1], raw)

    def test_launch_is_profile_scoped_and_never_uses_global_quit(self):
        args = probe.nvda_arguments(Path('private-profile'), Path('private.log'))
        self.assertIn('--config-path=private-profile', args)
        self.assertIn('--log-file=private.log', args)
        self.assertIn('--ease-of-access', args)
        self.assertIn('--disable-addons', args)
        self.assertIn('--no-sr-flag', args)
        self.assertNotIn('--quit', args)
        self.assertNotIn('-q', args)


    def test_native_profile_formatting_preserves_exact_semantics_and_raw_identity(self):
        original = probe.PROFILE.encode('utf-8')
        native = ('\r\n'.join('\t' + line.lstrip(' \t') if line else ''
                              for line in probe.PROFILE.split('\n'))).encode('utf-8')
        before, after = probe.profile_identity(original), probe.profile_identity(native)
        self.assertEqual(before['schema_version'], 25)
        self.assertEqual(before['canonical_sha256'], after['canonical_sha256'])
        self.assertNotEqual(before['sha256'], after['sha256'])
        self.assertEqual(after['bytes'], len(native))

    def test_profile_refuses_changed_keys_values_sections_and_migration_fields(self):
        original = probe.PROFILE
        changed = (
            original.replace('schemaVersion = 25', 'schemaVersion = 26'),
            original.replace('synth = silence', 'synth = auto'),
            original.replace('[speech]', '[otherSpeech]'),
            original.replace('enableScratchpadDir = False', 'enableScratchpadDir = True'),
            original + 'unexpected = True\n',
            original + 'schemaVersion = 25\n',
        )
        for value in changed:
            with self.subTest(value=value[-100:]):
                with self.assertRaisesRegex(AssertionError, 'fixed configuration'):
                    probe.profile_identity(value.encode('utf-8'))

    def test_profile_does_not_normalize_trailing_spaces_bare_cr_or_added_lines(self):
        for value in (
            probe.PROFILE.replace('synth = silence', 'synth = silence '),
            probe.PROFILE.replace('\n', '\r'),
            probe.PROFILE + '\n',
            probe.PROFILE.replace('[speech]\n', '[speech]\n# extra configuration comment\n'),
        ):
            with self.subTest(value=value[-100:]):
                with self.assertRaisesRegex(AssertionError, 'fixed configuration'):
                    probe.profile_identity(value.encode('utf-8'))

    def test_profile_rejects_invalid_utf8_and_oversized_input(self):
        with self.assertRaises(UnicodeDecodeError):
            probe.profile_identity(b'\xff')
        with self.assertRaisesRegex(AssertionError, 'input bound'):
            probe.profile_identity(b'x' * 65537)

    def test_non_windows_never_creates_a_portable_copy_or_reports_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report, work = root / 'result.json', root / 'portable'
            with patch.object(probe.sys, 'platform', 'linux'):
                code = probe.main(['--run', '--bundle', str(root / 'absent-bundle'),
                                   '--source-commit', 'a' * 40, '--work-dir', str(work),
                                   '--report', str(report)])
            value = json.loads(report.read_bytes())
            self.assertEqual(code, 77)
            self.assertEqual(value['status'], 'NOT_RUN')
            self.assertEqual(value['nvda_generated_speech'], 'NOT_RUN')
            self.assertEqual(value['audio_listening'], 'NOT_RUN')
            self.assertFalse(work.exists())


if __name__ == '__main__':
    unittest.main()
