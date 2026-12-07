"""Portable extraction contracts with synthetic files and owned process families.

No installer is executed and no Windows/NVDA acceptance is claimed here.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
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


class DataOnlyPreparationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='nvda data copy ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.installer = self.root / 'official.exe'
        self.installer.write_bytes(b'Pinned synthetic archive; never executed')
        self.extractor = self.root / '7zz'
        self.extractor.write_bytes(b'Synthetic archive tool; never executed')
        self.portable, self.log = self.root / 'portable', self.root / 'preparation.json'
        self.members = {
            '$PLUGINSDIR/System.dll': b'NSIS plugin excluded from portable',
            '$PLUGINSDIR/Banner.dll': b'NSIS banner excluded from portable',
            '$PLUGINSDIR/app/nvda_noUIAccess.exe': b'Synthetic no-UIAccess executable',
            '$PLUGINSDIR/app/nvda.exe': b'Original executable must not become the portable alias',
            '$PLUGINSDIR/app/nvda_slave.exe': b'Synthetic slave executable',
            '$PLUGINSDIR/app/appModules/test.pyc': b'Exact original bytecode',
            '$PLUGINSDIR/app/userConfig/nvda.ini': b'User configuration must not be copied',
            '$PLUGINSDIR/app/SystemConfig/private.ini': b'System configuration must not be copied',
        }
        expected = {'nvda_noUIAccess.exe': self.members['$PLUGINSDIR/app/nvda_noUIAccess.exe'],
                    'nvda.exe': self.members['$PLUGINSDIR/app/nvda_noUIAccess.exe'],
                    'nvda_slave.exe': self.members['$PLUGINSDIR/app/nvda_slave.exe'],
                    'appModules/test.pyc': self.members['$PLUGINSDIR/app/appModules/test.pyc']}
        self.manifest = [dict(path=path, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                         for path, raw in sorted(expected.items())]
        canonical = json.dumps(self.manifest, ensure_ascii=True, sort_keys=True,
                               separators=(',', ':')).encode('ascii')
        self.pin = dict(version=setup.VERSION, bytes=self.installer.stat().st_size,
            sha256=hashlib.sha256(self.installer.read_bytes()).hexdigest(),
            portable_copy=dict(files=len(self.manifest), total_bytes=sum(map(len, expected.values())),
                manifest_sha256=hashlib.sha256(canonical).hexdigest(),
                executable_sha256=hashlib.sha256(expected['nvda.exe']).hexdigest(),
                alias_source='nvda_noUIAccess.exe', upstream_commit=setup.UPSTREAM_COMMIT))
        self.started, self.settled = [], []
        self.after_listing = self.after_extraction = None
        self.wait_error = self.stop_error = None
        self.exit_code, self.confirmed = 0, True
        self.owner = SimpleNamespace(start_owned_process=Mock(side_effect=self.start),
                                     stop_owned_process=Mock(side_effect=self.stop))

    def listing(self):
        return ''.join(f'Path = {path}\nSize = {len(raw)}\nAttributes = \n\n'
                       for path, raw in self.members.items()).encode('utf-8')

    def start(self, arguments, **options):
        self.assertEqual(arguments[0], str(self.extractor))
        self.assertIn(arguments[1], ('l', 'x'))
        self.assertNotIn('--create-portable-silent', arguments)
        self.assertNotEqual(arguments[0], str(self.installer))
        private = Path(options['cwd'])
        self.assertTrue(private.is_dir())
        process = SimpleNamespace(private=private, arguments=arguments, options=options)
        def finish(timeout):
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, .05)
            if self.wait_error is not None:
                raise self.wait_error
            if arguments[1] == 'l':
                options['stdout'].write(self.listing())
                options['stdout'].flush()
                if self.after_listing:
                    self.after_listing(private)
            else:
                destination = Path(next(arg[2:] for arg in arguments if arg.startswith('-o')))
                for relative, raw in self.members.items():
                    path = destination / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(raw)
                if self.after_extraction:
                    self.after_extraction(destination)
            return self.exit_code
        process.wait = Mock(side_effect=finish)
        self.started.append(process)
        return process

    def stop(self, process):
        self.assertTrue(process.private.is_dir())
        self.settled.append(process)
        if self.stop_error is not None:
            raise self.stop_error
        return self.confirmed

    def prepare(self):
        return setup.prepare_from_distribution(self.installer, self.portable, self.log,
            owner=self.owner, extractor=self.extractor, pin=self.pin, source_commit='a' * 40)

    def test_exact_data_copy_uses_only_archive_tool_and_official_exclusions_and_alias(self):
        with patch.object(setup, 'extract_portable') as legacy:
            result = self.prepare()
        legacy.assert_not_called()
        self.assertEqual([p.arguments[1] for p in self.started], ['l', 'x'])
        self.assertEqual(self.settled, self.started)
        self.assertTrue(all(not p.private.exists() for p in self.started))
        receipt = json.loads(self.log.read_bytes())
        self.assertEqual(receipt['manifest'], self.manifest)
        self.assertEqual(receipt['status'], 'PREPARED')
        self.assertEqual(receipt['preparation'], 'pinned_distribution_portable_copy')
        self.assertEqual(receipt['owned_family'], 'SETTLED')
        self.assertEqual(receipt['temporary_stage'], 'REMOVED')
        self.assertIs(receipt['nvda_started'], False)
        self.assertEqual(receipt['runtime_acceptance'], 'NOT_RUN')
        self.assertEqual(result['receipt_sha256'], hashlib.sha256(self.log.read_bytes()).hexdigest())
        self.assertEqual((self.portable / 'nvda.exe').read_bytes(),
                         (self.portable / 'nvda_noUIAccess.exe').read_bytes())
        self.assertFalse((self.portable / 'userConfig').exists())
        self.assertFalse((self.portable / 'SystemConfig').exists())
        self.assertFalse((self.portable / 'System.dll').exists())
        self.assertEqual(self.installer.read_bytes(), b'Pinned synthetic archive; never executed')

    def test_unsafe_listing_paths_are_refused_before_any_extraction(self):
        for path in ('/absolute', '../outside', 'C:/outside', '$PLUGINSDIR/app/../outside',
                     '$PLUGINSDIR/app/file:stream', '$PLUGINSDIR/app/CON.txt',
                     '$PLUGINSDIR/app/trailing.', '$PLUGINSDIR/app/folder//file',
                     '$PLUGINSDIR/app/new\nfield', '$PLUGINSDIR/unreviewed.dll'):
            with self.subTest(path=path):
                raw = self.listing() + f'Path = {path}\nSize = 1\n\n'.encode()
                with self.assertRaises(RuntimeError):
                    setup.parse_archive_listing(raw)

    def test_duplicate_case_prefix_and_link_entries_are_refused(self):
        cases = [b'Path = $PLUGINSDIR/app/NVDA_noUIAccess.exe\nSize = 1\n',
                 b'Path = $PLUGINSDIR/app/appModules\nSize = 1\n',
                 b'Path = $PLUGINSDIR/app/link\nSize = 1\nSymbolic Link = outside\n',
                 b'Path = $PLUGINSDIR/app/link\nSize = 1\nHard Link = outside\n',
                 b'Path = $PLUGINSDIR/app/encrypted\nSize = 1\nEncrypted = +\n']
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises(RuntimeError):
                setup.parse_archive_listing(self.listing() + extra)

    def test_only_exact_final_solid_nsis_member_can_have_unknown_listed_size(self):
        raw = self.listing() + ('Path = ' + setup.UNKNOWN_NSIS_SIZE + '\nSize = \n').encode()
        self.assertIsNone(setup.parse_archive_listing(raw)[setup.UNKNOWN_NSIS_SIZE])
        with self.assertRaisesRegex(RuntimeError, 'invalid or unknown size'):
            setup.parse_archive_listing(self.listing() + b'Path = $PLUGINSDIR/app/unknown\nSize = \n')

    def test_listing_and_file_budgets_are_enforced(self):
        with patch.object(setup, 'MAX_LOG_BYTES', 10), self.assertRaisesRegex(RuntimeError, 'byte bound'):
            setup.parse_archive_listing(self.listing())
        raw = self.listing() + f'Path = $PLUGINSDIR/app/large\nSize = {setup.MAX_FILE_BYTES + 1}\n'.encode()
        with self.assertRaisesRegex(RuntimeError, 'file allowance'):
            setup.parse_archive_listing(raw)
        with patch.object(setup, 'MAX_ENTRIES', 2), self.assertRaisesRegex(RuntimeError, 'finite allowance'):
            setup.parse_archive_listing(self.listing())

    def test_unlisted_extracted_file_cannot_be_published(self):
        self.after_extraction = lambda root: (root / '$PLUGINSDIR/app/foreign').write_bytes(b'foreign')
        with self.assertRaisesRegex(RuntimeError, 'admitted member inventory'):
            self.prepare()
        self.assertFalse(self.portable.exists())
        self.assertFalse(self.log.exists())
        self.assertEqual(self.settled, self.started)

    def test_changed_extracted_file_size_is_refused(self):
        self.after_extraction = lambda root: (root / '$PLUGINSDIR/app/nvda_slave.exe').write_bytes(b'x')
        with self.assertRaisesRegex(RuntimeError, 'admitted member inventory'):
            self.prepare()
        self.assertFalse(self.portable.exists())

    def test_link_or_reparse_tree_is_refused(self):
        fake = SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
        with patch.object(Path, 'lstat', return_value=fake), self.assertRaisesRegex(RuntimeError, 'ordinary'):
            setup._tree_manifest(self.root, deadline=setup.monotonic() + 10)
        fake = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path, 'lstat', return_value=fake), self.assertRaisesRegex(RuntimeError, 'reparse'):
            setup._tree_manifest(self.root, deadline=setup.monotonic() + 10)

    def test_nonzero_archive_exit_settles_and_removes_only_private_stage(self):
        self.exit_code = 7
        with self.assertRaisesRegex(RuntimeError, 'extraction failed: 7'):
            self.prepare()
        self.assertEqual(self.settled, self.started)
        self.assertTrue(all(not p.private.exists() for p in self.started))
        self.assertFalse(self.portable.exists())

    def test_interrupt_and_family_failure_preserve_primary_and_live_stage(self):
        primary = KeyboardInterrupt('Original Stop')
        self.wait_error = primary
        self.stop_error = OSError('Owned archive family still live')
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.prepare()
        self.assertIs(caught.exception, primary)
        self.assertIn('Owned archive family still live', ' '.join(primary.__notes__))
        self.assertTrue(self.started[0].private.exists())
        self.assertFalse(self.log.exists())

    def test_unconfirmed_archive_family_cannot_be_success_or_remove_stage(self):
        self.confirmed = False
        with self.assertRaisesRegex(RuntimeError, 'has not confirmed shutdown'):
            self.prepare()
        self.assertTrue(self.started[0].private.exists())
        self.assertFalse(self.log.exists())

    def test_unconfirmed_family_inside_caller_except_stops_before_second_archive_command(self):
        self.confirmed = False
        try:
            raise ValueError('Previously handled caller error')
        except ValueError:
            with self.assertRaisesRegex(RuntimeError, 'has not confirmed shutdown'):
                self.prepare()
        self.assertEqual([process.arguments[1] for process in self.started], ['l'])
        self.owner.stop_owned_process.assert_called_once_with(self.started[0])
        self.assertTrue(self.started[0].private.exists())
        self.assertFalse(self.portable.exists())
        self.assertFalse(self.log.exists())

    def test_operation_error_inside_caller_except_survives_family_cleanup_failure(self):
        primary = KeyboardInterrupt('Original archive interruption')
        self.wait_error = primary
        self.stop_error = OSError('Owned archive family still live')
        try:
            raise ValueError('Previously handled caller error')
        except ValueError:
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.prepare()
        self.assertIs(caught.exception, primary)
        self.assertIn('Owned archive family still live', ' '.join(primary.__notes__))
        self.assertEqual([process.arguments[1] for process in self.started], ['l'])
        self.owner.stop_owned_process.assert_called_once_with(self.started[0])
        self.assertTrue(self.started[0].private.exists())
        self.assertFalse(self.portable.exists())
        self.assertFalse(self.log.exists())

    def test_cleanup_failure_after_copy_is_not_hidden_by_preparation_success(self):
        primary = OSError('Private cleanup denied')
        with patch.object(setup.shutil, 'rmtree', side_effect=primary):
            with self.assertRaises(OSError) as caught:
                self.prepare()
        self.assertIs(caught.exception, primary)
        self.assertFalse(self.log.exists())
        self.assertTrue(self.portable.exists())

    def test_cleanup_failure_cannot_replace_original_archive_error(self):
        primary = KeyboardInterrupt('Original archive interruption')
        self.wait_error = primary
        with patch.object(setup.shutil, 'rmtree', side_effect=OSError('Cleanup denied')):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.prepare()
        self.assertIs(caught.exception, primary)
        self.assertIn('Cleanup denied', ' '.join(primary.__notes__))

    def test_archive_mutation_after_listing_prevents_extraction(self):
        self.after_listing = lambda private: self.installer.write_bytes(b'x' * self.pin['bytes'])
        with self.assertRaisesRegex(RuntimeError, 'SHA256 mismatch'):
            self.prepare()
        self.assertEqual([p.arguments[1] for p in self.started], ['l'])
        self.assertFalse(self.portable.exists())

    def test_extractor_mutation_after_listing_prevents_second_execution(self):
        self.after_listing = lambda private: self.extractor.write_bytes(b'Replaced archive tool')
        with self.assertRaisesRegex(RuntimeError, 'extractor changed before extraction'):
            self.prepare()
        self.assertEqual([p.arguments[1] for p in self.started], ['l'])

    def test_wrong_reviewed_manifest_does_not_publish(self):
        self.pin['portable_copy']['manifest_sha256'] = '0' * 64
        with self.assertRaisesRegex(RuntimeError, 'reviewed distribution manifest'):
            self.prepare()
        self.assertFalse(self.portable.exists())
        self.assertFalse(self.log.exists())

    def test_foreign_empty_destination_racing_publication_is_preserved(self):
        original = setup.runpy.run_path
        def publisher(path):
            module = original(path)
            publish = module['publish_directory_no_replace']
            def raced(stage, destination):
                destination.mkdir()
                publish(stage, destination)
            module['publish_directory_no_replace'] = raced
            return module
        with patch.object(setup.runpy, 'run_path', side_effect=publisher):
            with self.assertRaises(FileExistsError):
                self.prepare()
        self.assertTrue(self.portable.is_dir())
        self.assertEqual(list(self.portable.iterdir()), [])
        self.assertFalse(self.log.exists())

    def test_existing_receipt_is_preserved_without_starting_archive_tool(self):
        self.log.write_bytes(b'Foreign receipt')
        with self.assertRaisesRegex(RuntimeError, 'new and absent'):
            self.prepare()
        self.owner.start_owned_process.assert_not_called()
        self.assertEqual(self.log.read_bytes(), b'Foreign receipt')

    def test_only_known_host_program_files_extractor_is_admitted(self):
        directory = self.root / '7-Zip'
        directory.mkdir()
        expected = directory / '7z.exe'
        expected.write_bytes(b'Host executable fixture')
        expected.with_name('7z.dll').write_bytes(b'Host archive handler fixture')
        with patch.dict(setup.os.environ, {'ProgramFiles': str(self.root)}):
            self.assertEqual(setup.admit_extractor(), expected)
            with self.assertRaisesRegex(RuntimeError, 'known host ProgramFiles'):
                setup.admit_extractor(self.extractor)
        self.owner.start_owned_process.assert_not_called()

    def test_deadline_failure_settles_owned_archive_and_preserves_no_receipt(self):
        original = setup._check_deadline
        def expired(deadline):
            if self.started:
                raise RuntimeError('Portable NVDA data extraction exceeded its deadline.')
            original(deadline)
        with patch.object(setup, '_check_deadline', side_effect=expired):
            with self.assertRaisesRegex(RuntimeError, 'exceeded its deadline'):
                self.prepare()
        self.assertEqual(self.settled, self.started)
        self.started[0].wait.assert_not_called()
        self.assertFalse(self.started[0].private.exists())
        self.assertFalse(self.log.exists())

    def test_cli_uses_only_data_copy_with_exact_manifest_and_no_existing_nvda(self):
        with patch.object(setup, 'admit_runner', return_value=self.root), \
             patch.object(setup, 'verify_asset'), \
             patch.object(setup, 'process_owner', return_value=self.owner), \
             patch.object(setup, 'require_no_nvda') as absent, \
             patch.object(setup, 'admit_extractor', return_value=self.extractor), \
             patch.object(setup, 'prepare_from_distribution', return_value={'status': 'PREPARED'}) as data, \
             patch.object(setup, 'extract_portable') as legacy:
            self.assertEqual(setup.main(['--installer', str(self.installer), '--portable', str(self.portable),
                '--log', str(self.log), '--source-commit', 'a' * 40]), 0)
        self.assertEqual(absent.call_count, 2)
        legacy.assert_not_called()
        self.assertEqual(data.call_count, 1)
        self.assertEqual(data.call_args.kwargs['pin']['portable_copy'], setup.PORTABLE_PIN)

    def test_reviewed_tree_readmission_rejects_tamper_missing_alias_or_foreign_file(self):
        self.prepare()
        with patch.object(setup, 'PORTABLE_PIN', self.pin['portable_copy']):
            self.assertEqual(setup.reviewed_tree_manifest(self.portable), self.manifest)
            for kind in ('tamper', 'missing', 'extra'):
                with self.subTest(kind=kind):
                    executable = self.portable / 'nvda.exe'
                    original = executable.read_bytes()
                    if kind == 'tamper':
                        executable.write_bytes(b'x' * len(original))
                    elif kind == 'missing':
                        executable.unlink()
                    else:
                        (self.portable / 'foreign').write_bytes(b'foreign')
                    with self.assertRaisesRegex(RuntimeError, 'reviewed distribution manifest'):
                        setup.reviewed_tree_manifest(self.portable)
                    executable.write_bytes(original)
                    if kind == 'extra':
                        (self.portable / 'foreign').unlink()


if __name__ == '__main__':
    unittest.main()
