"""Consent and publication boundaries of the actual optional setup entrypoint.

These small tests do not download models or claim inference. Real native
preparation and six WAVs are exercised by the separate Windows runtime job.
"""
from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('res02_setup_contract', ROOT / 'packaging/setup_local_piper.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class LocalPiperSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.helpers = self.root / 'installed/tools/piper-setup'
        self.helpers.mkdir(parents=True)
        self.output = self.root / 'external/piper'
        self.scope = patch.object(setup, 'HERE', self.helpers)
        self.scope.start()
        self.addCleanup(self.scope.stop)

    def invoke(self, arguments, **options):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), patch.dict(os.environ):
            return setup.main(arguments, **options)

    def test_plan_never_prepares_or_creates_output(self):
        with patch.object(setup, 'prepare', side_effect=AssertionError('Plan reached preparation')):
            self.assertEqual(self.invoke(['--output', str(self.output)]), 0)
        self.assertFalse(self.output.parent.exists())

    def test_interactive_decline_and_eof_never_prepare(self):
        for reply in ('NO', '', 'yes', EOFError()):
            with self.subTest(reply=type(reply).__name__ if isinstance(reply, Exception) else reply):
                options = {'side_effect': reply} if isinstance(reply, Exception) else {'return_value': reply}
                with patch('builtins.input', **options), patch.object(
                        setup, 'prepare', side_effect=AssertionError('Decline reached preparation')):
                    self.assertEqual(self.invoke(['--interactive', '--output', str(self.output)]), 0)
                self.assertFalse(self.output.parent.exists())

    def test_exact_consent_reaches_only_selected_new_output(self):
        result = dict(status='PREPARED', manifest=str(self.output / 'piper-manifest.json'),
                      manifest_sha256='1' * 64)
        with patch('builtins.input', return_value='YES'), patch.object(
                setup, 'prepare', return_value=result) as prepare:
            self.assertEqual(self.invoke(['--interactive', '--output', str(self.output)]), 0)
        prepare.assert_called_once_with(self.output.resolve())
        self.assertFalse(self.output.exists())

    def test_unattended_download_requires_explicit_license_acceptance(self):
        with patch.object(setup, 'prepare', side_effect=AssertionError('Missing consent reached preparation')):
            with self.assertRaises(SystemExit) as stopped:
                self.invoke(['--download', '--output', str(self.output)])
        self.assertEqual(stopped.exception.code, 2)
        self.assertFalse(self.output.parent.exists())

    def test_interrupt_returns_130_without_registration_or_publication(self):
        with patch('builtins.input', return_value='YES'), patch.object(
                setup, 'prepare', side_effect=KeyboardInterrupt()):
            self.assertEqual(self.invoke(['--interactive', '--output', str(self.output)]), 130)
        self.assertFalse(self.output.exists())

    def test_existing_or_installation_output_refuses_before_prompt(self):
        self.output.mkdir(parents=True)
        sentinel = self.output / 'retained.txt'
        sentinel.write_bytes(b'owned preexisting bytes')
        for output in (self.output, self.helpers, self.helpers.parent.parent / 'optional'):
            with self.subTest(output=output), patch('builtins.input', side_effect=AssertionError(
                    'Invalid output reached confirmation')), patch.object(setup, 'prepare',
                    side_effect=AssertionError('Invalid output reached preparation')):
                self.assertEqual(self.invoke(['--interactive', '--output', str(output)]), 1)
        self.assertEqual(sentinel.read_bytes(), b'owned preexisting bytes')


if __name__ == '__main__':
    unittest.main()
