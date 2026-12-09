"""Owned process-boundary regressions; no native NVDA acceptance is claimed."""
import importlib.util
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from carr_library.audio import capture_process


ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


research = load('nvda_family_research', 'tests/ui/native_nvda_research_smoke.py')
reader = load('nvda_family_reader', 'scripts/windows_nvda_reader_smoke.py')
installed = load('nvda_family_installed', 'scripts/windows_nvda_smoke.py')


class Family:
    pid = 12345

    def __init__(self, returncode=None):
        self.returncode = returncode
        self.family_live = True

    def poll(self):
        return self.returncode

    def wait(self, timeout):
        self.returncode = 0
        return 0

    def terminate(self):
        self.returncode = -15


def settle(family):
    family.family_live = False
    family.returncode = 0


class ResearchStartupTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'nvda.exe').write_bytes(b'Not an executable; never launched')
        self.process = Family()
        self.start = self.enterContext(patch.object(capture_process, 'start_owned_process',
                                                    return_value=self.process))
        # Also intercept the old launcher for a meaningful pre-fix execution.
        self.raw = self.enterContext(patch.object(research.subprocess, 'Popen',
                                                  return_value=self.process))
        self.enterContext(patch.object(research.subprocess, 'run',
                                       return_value=SimpleNamespace(returncode=1)))
        self.stop = self.enterContext(patch.object(capture_process, 'stop_owned_process',
                                                   side_effect=settle))

    def launch(self, observe):
        return research.start_nvda(self.root, self.root / 'profile', self.root / 'nvda.log',
                                   'espeak', event_reader=observe)

    def test_bad_observation_settles_owned_family_and_preserves_original_error(self):
        primary = ValueError('Invalid real observer payload')
        with self.assertRaises(ValueError) as caught:
            self.launch(Mock(side_effect=primary))
        self.assertIs(caught.exception, primary)
        self.start.assert_called_once()
        self.raw.assert_not_called()
        self.stop.assert_called_once_with(self.process)
        self.assertFalse(self.process.family_live)

    def test_exited_launcher_still_settles_its_descendants(self):
        self.process.returncode = 7
        with self.assertRaisesRegex(RuntimeError, 'exited during startup'):
            self.launch(Mock())
        self.stop.assert_called_once_with(self.process)
        self.assertFalse(self.process.family_live)

    def test_cleanup_error_cannot_replace_observer_failure(self):
        primary = KeyboardInterrupt('Original startup Stop')
        self.stop.side_effect = OSError('Cleanup error')
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.launch(Mock(side_effect=primary))
        self.assertIs(caught.exception, primary)
        self.assertIn('Cleanup error', ' '.join(primary.__notes__))

    def test_launch_cannot_replace_nvda_started_after_the_precheck(self):
        with self.assertRaises(ValueError):
            self.launch(Mock(side_effect=ValueError('Fixture boundary')))
        command = (self.start.call_args or self.raw.call_args).args[0]
        self.assertIn('--ease-of-access', command)
        self.assertNotIn('--replace', command)


class ReaderCleanupTests(unittest.TestCase):
    def test_exited_leader_never_skips_family_cleanup(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            process = Family(0)
            with patch.object(reader, 'shutdown_owned_nvda'), \
                 patch.object(capture_process, 'stop_owned_process', side_effect=settle) as stop:
                reader.finish_owned_reader(process, object(), root / 'missing-events',
                                            {'checks': []}, root, {})
            stop.assert_called_once_with(process)
            self.assertFalse(process.family_live)

    def test_shutdown_and_cleanup_failure_preserve_primary_and_restore_environment(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            primary = RuntimeError('Original reader failure')
            process = Family(0)
            with patch.object(reader, 'shutdown_owned_nvda', side_effect=OSError('Window gone')), \
                 patch.object(capture_process, 'stop_owned_process', side_effect=KeyboardInterrupt('Cleanup Stop')) as stop, \
                 patch.dict(reader.os.environ, {'RESONANCE_TEST_LOCATION': 'temporary'}):
                reader.finish_owned_reader(process, object(), root / 'missing', {'checks': []}, root,
                                            {'RESONANCE_TEST_LOCATION': 'original'}, primary)
                self.assertEqual(reader.os.environ['RESONANCE_TEST_LOCATION'], 'original')
            stop.assert_called_once_with(process)
            self.assertIn('Window gone', ' '.join(primary.__notes__))
            self.assertIn('Cleanup Stop', ' '.join(primary.__notes__))


class InstalledScenarioTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.app, self.nvda = Family(), Family()
        self.nvda.pid = 23456
        self.primary = ValueError('Original scenario evidence failure')
        self.streams, self.commands, self.stopped = [], [], []

        def start(command, **kwargs):
            self.commands.append(command)
            self.streams.append(kwargs['stdout'])
            if len(self.commands) == 1:
                (self.root / 'en/app-identity.json').write_text('{}')
                return self.app
            return self.nvda

        self.enterContext(patch.object(capture_process, 'start_owned_process', side_effect=start))
        self.enterContext(patch.object(installed, 'owned_app_identity', return_value=self.app.pid))
        self.enterContext(patch.object(installed, 'read_events', side_effect=self.primary))

    def run_scenario(self):
        args = SimpleNamespace(synthesizer='oneCore', source_commit='a' * 40,
                               nvda_exe=self.root / 'nvda.exe')
        return installed.run_language(args, self.root, 'en')

    def test_app_cleanup_failure_does_not_skip_nvda_streams_or_replace_primary(self):
        def stop(process):
            self.stopped.append(process)
            settle(process)
            if process is self.app:
                raise OSError('App cleanup error')
        with patch.object(capture_process, 'stop_owned_process', side_effect=stop):
            with self.assertRaises(ValueError) as caught:
                self.run_scenario()
        self.assertIs(caught.exception, self.primary)
        self.assertEqual(self.stopped, [self.app, self.nvda])
        self.assertFalse(self.nvda.family_live)
        self.assertTrue(all(stream.closed for stream in self.streams))
        self.assertIn('App cleanup error', ' '.join(self.primary.__notes__))

    def test_interrupted_nvda_wait_still_settles_all_resources(self):
        self.nvda.wait = Mock(side_effect=KeyboardInterrupt('Interrupted wait'))
        with patch.object(capture_process, 'stop_owned_process', side_effect=settle) as stop:
            with self.assertRaises(BaseException) as caught:
                self.run_scenario()
        self.assertIs(caught.exception, self.primary)
        self.assertEqual(stop.call_count, 2)
        self.assertFalse(self.nvda.family_live)
        self.assertTrue(all(stream.closed for stream in self.streams))

    def test_installed_nvda_launch_does_not_replace_an_existing_instance(self):
        with patch.object(capture_process, 'stop_owned_process', side_effect=settle):
            with self.assertRaises(ValueError):
                self.run_scenario()
        self.assertIn('--ease-of-access', self.commands[1])
        self.assertNotIn('--replace', self.commands[1])


if __name__ == '__main__':
    unittest.main()
