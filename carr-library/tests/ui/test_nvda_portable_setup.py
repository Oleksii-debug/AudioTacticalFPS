"""Portable extraction contracts with synthetic files and owned process families.

No installer is executed and no Windows/NVDA acceptance is claimed here.
"""
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('nvda_portable_setup_contract',
                                            ROOT / 'scripts/prepare_nvda_portable.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='nvda preparation ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.installer = self.root / 'official.exe'
        self.installer.write_bytes(b'Synthetic pinned bytes; never executed')
        self.portable = self.root / 'portable output'
        self.log = self.root / 'setup.log'

    def test_exact_current_official_pin_is_admitted(self):
        pin = setup.release_pin()
        self.assertEqual(pin['version'], '2026.3.2')
        self.assertEqual(pin['bytes'], 70215952)
        self.assertEqual(pin['sha256'],
                         'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e')
        self.assertTrue(pin['url'].endswith('/release-2026.3.2/nvda_2026.3.2.exe'))

    def test_old_or_unreviewed_pin_is_refused(self):
        original = setup.release_pin()
        for field, value in (('version', '2026.3.1'), ('bytes', 1), ('sha256', '0' * 64),
                             ('url', 'https://example.invalid/nvda.exe')):
            with self.subTest(field=field), patch.object(setup.json, 'loads',
                                                       return_value={**original, field: value}):
                with self.assertRaisesRegex(RuntimeError, 'reviewed official NVDA'):
                    setup.release_pin()

    def test_size_and_digest_are_both_required_before_execution(self):
        raw = self.installer.read_bytes()
        pin = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        setup.verify_asset(self.installer, pin)
        with self.assertRaisesRegex(RuntimeError, 'size mismatch'):
            setup.verify_asset(self.installer, {**pin, 'bytes': len(raw) + 1})
        self.installer.write_bytes(b'x' * len(raw))
        with self.assertRaisesRegex(RuntimeError, 'SHA256 mismatch'):
            setup.verify_asset(self.installer, pin)

    def test_personal_or_non_windows_desktop_is_refused_before_source_checks(self):
        good = dict(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted', RUNNER_OS='Windows')
        cases = [('linux', good), ('win32', {**good, 'RUNNER_ENVIRONMENT': 'self-hosted'}),
                 ('win32', {**good, 'GITHUB_ACTIONS': 'false'})]
        for platform, environment in cases:
            with self.subTest(platform=platform, environment=environment), \
                 patch.object(setup.sys, 'platform', platform), \
                 patch.dict(setup.os.environ, environment, clear=True), \
                 patch.object(setup, 'admit_source') as source:
                with self.assertRaisesRegex(RuntimeError, 'disposable GitHub-hosted'):
                    setup.admit_runner('a' * 40)
                source.assert_not_called()

    def test_nonisolated_preparation_is_refused(self):
        with patch.object(setup.sys, 'platform', 'win32'), \
             patch.object(setup.sys, 'flags', SimpleNamespace(isolated=0)), \
             patch.dict(setup.os.environ, dict(GITHUB_ACTIONS='true',
                                              RUNNER_ENVIRONMENT='github-hosted', RUNNER_OS='Windows')), \
             patch.object(setup, 'admit_source') as source:
            with self.assertRaisesRegex(RuntimeError, 'Python -I -B'):
                setup.admit_runner('a' * 40)
            source.assert_not_called()

    def test_wrong_source_commit_is_refused_before_loading_helpers(self):
        with patch.object(setup.subprocess, 'check_output', return_value='b' * 40 + '\n'), \
             patch.object(setup.subprocess, 'run') as check:
            with self.assertRaisesRegex(RuntimeError, 'checkout differs'):
                setup.admit_source('a' * 40)
            check.assert_not_called()

    def test_untracked_or_modified_preparation_inputs_are_refused(self):
        for codes in ((1,), (0, 1)):
            with self.subTest(codes=codes), \
                 patch.object(setup.subprocess, 'check_output', return_value='a' * 40 + '\n'), \
                 patch.object(setup.subprocess, 'run',
                              side_effect=[SimpleNamespace(returncode=code) for code in codes]):
                with self.assertRaisesRegex(RuntimeError, 'inputs differ'):
                    setup.admit_source('a' * 40)

    def test_preexisting_outputs_are_preserved(self):
        for path in (self.portable, self.log):
            with self.subTest(path=path):
                path.write_bytes(b'Foreign output')
                with self.assertRaisesRegex(RuntimeError, 'new and absent'):
                    setup.admit_paths(self.installer, self.portable, self.log, self.root)
                self.assertEqual(path.read_bytes(), b'Foreign output')
                path.unlink()

    def test_runtime_outside_owned_runner_directory_is_refused(self):
        owned = self.root / 'runner'
        owned.mkdir()
        with self.assertRaisesRegex(RuntimeError, 'inside RUNNER_TEMP'):
            setup.admit_paths(self.installer, owned / 'portable', self.log, owned)
        installer = owned / 'official.exe'
        installer.write_bytes(b'Synthetic fixture')
        with self.assertRaisesRegex(RuntimeError, 'inside RUNNER_TEMP'):
            setup.admit_paths(installer, self.portable, self.log, owned)

    def test_private_owner_import_does_not_change_product_modules_or_sys_path(self):
        before = {name: module for name, module in sys.modules.items()
                  if name == 'carr_library' or name.startswith('carr_library.')}
        paths = list(sys.path)
        owner = setup.process_owner()
        after = {name: module for name, module in sys.modules.items()
                 if name == 'carr_library' or name.startswith('carr_library.')}
        self.assertEqual(before, after)
        self.assertEqual(paths, sys.path)
        self.assertEqual(Path(owner.__file__).resolve(),
                         ROOT / 'src/carr_library/audio/capture_process.py')

    def test_existing_or_unobserved_nvda_processes_are_refused(self):
        with patch.dict(setup.os.environ, {'SystemRoot': str(self.root)}):
            for output in ('1', '2\n', '', 'diagnostic\n0'):
                with self.subTest(output=output), patch.object(setup.subprocess, 'run',
                                                              return_value=SimpleNamespace(stdout=output)):
                    with self.assertRaisesRegex(RuntimeError, 'NVDA process already exists'):
                        setup.require_no_nvda()
            with patch.object(setup.subprocess, 'run', return_value=SimpleNamespace(stdout='0\n')):
                setup.require_no_nvda()


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='nvda extraction ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.installer = self.root / 'official.exe'
        self.installer.write_bytes(b'Synthetic fixture; never executed')
        self.portable = self.root / 'portable output'
        self.log = self.root / 'setup.log'
        self.family = SimpleNamespace(wait=Mock(side_effect=self.finish), descendants_live=True)
        self.owner = SimpleNamespace(start_owned_process=Mock(side_effect=self.start),
                                     stop_owned_process=Mock(side_effect=self.stop))
        self.private = None
        self.profile = None

    def start(self, arguments, **options):
        self.private = Path(options['cwd'])
        self.profile = Path(next(item.split('=', 1)[1] for item in arguments
                                 if item.startswith('--config-path=')))
        self.assertTrue((self.profile / 'nvda.ini').is_file())
        self.assertEqual(self.profile.parent, self.private)
        self.arguments = arguments
        self.options = options
        return self.family

    def finish(self, timeout):
        self.assertEqual(timeout, 120)
        self.assertTrue(self.profile.is_dir())
        self.portable.mkdir()
        (self.portable / 'nvda.exe').write_bytes(b'Synthetic extracted executable; never launched')
        return 0

    def stop(self, family):
        self.assertIs(family, self.family)
        self.assertTrue(self.family.descendants_live)
        self.assertTrue((self.profile / 'nvda.ini').is_file())
        self.family.descendants_live = False
        return True

    def extract(self):
        return setup.extract_portable(self.installer, self.portable, self.log, owner=self.owner)

    def test_success_waits_for_exited_launchers_family_before_removing_private_profile(self):
        environment = dict(os.environ)
        executable = self.extract()
        self.owner.stop_owned_process.assert_called_once_with(self.family)
        self.assertFalse(self.family.descendants_live)
        self.assertFalse(self.private.exists())
        self.assertEqual(executable, self.portable / 'nvda.exe')
        self.assertIn('--ease-of-access', self.arguments)
        self.assertIn('--minimal', self.arguments)
        self.assertIn('--no-sr-flag', self.arguments)
        self.assertIn('--portable-path=' + str(self.portable), self.arguments)
        self.assertIn('--log-file=' + str(self.log), self.arguments)
        self.assertNotIn('--quit', self.arguments)
        for name in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP'):
            self.assertTrue(Path(self.options['env'][name]).is_relative_to(self.private))
        self.assertEqual(dict(os.environ), environment)
        self.assertEqual(self.options['stdout'], subprocess.DEVNULL)
        self.assertEqual(self.options['stderr'], subprocess.DEVNULL)

    def test_timeout_preserves_original_failure_after_settling_family(self):
        primary = subprocess.TimeoutExpired(str(self.installer), 120)
        self.family.wait.side_effect = primary
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            self.extract()
        self.assertIs(caught.exception, primary)
        self.owner.stop_owned_process.assert_called_once_with(self.family)
        self.assertFalse(self.family.descendants_live)
        self.assertFalse(self.private.exists())

    def test_stop_request_preserves_interrupt_after_settling_family(self):
        primary = KeyboardInterrupt('Original Stop')
        self.family.wait.side_effect = primary
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.extract()
        self.assertIs(caught.exception, primary)
        self.assertFalse(self.family.descendants_live)
        self.assertFalse(self.private.exists())

    def test_nonzero_extraction_still_settles_family(self):
        self.family.wait.side_effect = None
        self.family.wait.return_value = 7
        with self.assertRaisesRegex(RuntimeError, 'extraction failed: 7'):
            self.extract()
        self.assertFalse(self.family.descendants_live)
        self.assertFalse(self.private.exists())

    def test_exit_zero_without_executable_is_not_success(self):
        self.family.wait.side_effect = None
        self.family.wait.return_value = 0
        with self.assertRaises(FileNotFoundError):
            self.extract()
        self.assertFalse(self.family.descendants_live)
        self.assertFalse(self.private.exists())

    def test_empty_executable_is_not_success(self):
        def finish(timeout):
            self.portable.mkdir()
            (self.portable / 'nvda.exe').touch()
            return 0
        self.family.wait.side_effect = finish
        with self.assertRaisesRegex(RuntimeError, 'nonempty portable nvda.exe'):
            self.extract()
        self.assertFalse(self.family.descendants_live)

    def test_nonregular_executable_is_not_success(self):
        def finish(timeout):
            (self.portable / 'nvda.exe').mkdir(parents=True)
            return 0
        self.family.wait.side_effect = finish
        with self.assertRaisesRegex(RuntimeError, 'ordinary files'):
            self.extract()
        self.assertFalse(self.family.descendants_live)

    def test_spawn_failure_cleans_private_profile_without_inventing_a_process_owner(self):
        primary = OSError('CreateProcess failed')
        self.owner.start_owned_process.side_effect = primary
        with self.assertRaises(OSError) as caught:
            self.extract()
        self.assertIs(caught.exception, primary)
        self.owner.stop_owned_process.assert_not_called()
        self.assertEqual(list(self.root.glob('nvda-bootstrap-*')), [])

    def test_family_cleanup_error_cannot_replace_primary_or_remove_live_profile(self):
        primary = subprocess.TimeoutExpired(str(self.installer), 120)
        self.family.wait.side_effect = primary
        self.owner.stop_owned_process.side_effect = OSError('Family cleanup failed')
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            self.extract()
        self.assertIs(caught.exception, primary)
        self.assertIn('Family cleanup failed', ' '.join(primary.__notes__))
        self.assertTrue(self.family.descendants_live)
        self.assertTrue((self.profile / 'nvda.ini').is_file())

    def test_failed_family_settlement_after_exit_zero_cannot_be_success(self):
        primary = OSError('Family cleanup failed')
        self.owner.stop_owned_process.side_effect = primary
        with self.assertRaises(OSError) as caught:
            self.extract()
        self.assertIs(caught.exception, primary)
        self.assertTrue(self.private.exists())

    def test_unconfirmed_family_settlement_retains_profile(self):
        self.owner.stop_owned_process.side_effect = None
        self.owner.stop_owned_process.return_value = False
        with self.assertRaisesRegex(RuntimeError, 'has not confirmed shutdown'):
            self.extract()
        self.assertTrue(self.private.exists())

    def test_profile_cleanup_error_preserves_primary_extraction_error(self):
        primary = KeyboardInterrupt('Original Stop')
        self.family.wait.side_effect = primary
        with patch.object(setup.shutil, 'rmtree', side_effect=OSError('Profile cleanup failed')):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.extract()
        self.assertIs(caught.exception, primary)
        self.assertIn('Profile cleanup failed', ' '.join(primary.__notes__))
        self.assertFalse(self.family.descendants_live)

    def test_profile_cleanup_failure_after_success_is_reported(self):
        with patch.object(setup.shutil, 'rmtree', side_effect=OSError('Profile cleanup failed')):
            with self.assertRaisesRegex(OSError, 'Profile cleanup failed'):
                self.extract()
        self.assertFalse(self.family.descendants_live)

    def test_foreign_output_is_preserved_without_starting_extraction(self):
        self.portable.mkdir()
        foreign = self.portable / 'nvda.exe'
        foreign.write_bytes(b'Existing portable installation')
        with self.assertRaisesRegex(RuntimeError, 'new and absent'):
            self.extract()
        self.assertEqual(foreign.read_bytes(), b'Existing portable installation')
        self.owner.start_owned_process.assert_not_called()
        self.assertEqual(list(self.root.glob('nvda-bootstrap-*')), [])


if __name__ == '__main__':
    unittest.main()
