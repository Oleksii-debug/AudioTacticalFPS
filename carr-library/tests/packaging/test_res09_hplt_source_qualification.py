"""Owned-process and refusing-controller contracts; no model acquisition."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
import venv
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualify_res09_hplt_source as subject
import res09_hplt_models as models


class HpltControllerContracts(unittest.TestCase):
    def test_consent_refuses_before_source_or_download_mutation(self):
        args = SimpleNamespace(allow_public_models=False, allow_loopback=True)
        with patch.object(subject, 'admitted_source') as admission:
            with self.assertRaises(PermissionError):
                subject.run(args)
        admission.assert_not_called()

    def test_real_spawn_fault_is_reaped_before_the_log_streams_are_closed(self):
        from carr_library.audio import capture_process
        original_start = capture_process.start_owned_process
        owned = []
        def start(*args, **options):
            child = original_start(*args, **options)
            owned.append((child, options['stdout'], options['stderr']))
            return child
        primary = RuntimeError('after actual live spawn')
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            argv = [str(Path(sys.executable).resolve()), '-I', '-B', '-X', 'utf8', '-u', '-c',
                    'import time; print("READY", flush=True); time.sleep(60)']
            try:
                with patch.object(capture_process, 'start_owned_process', side_effect=start):
                    try:
                        with subject.owned_process(argv, root, 'fault', env=subject.environment(root)) as child:
                            deadline = monotonic() + 10
                            while b'READY' not in (root / 'fault.stdout.log').read_bytes():
                                if child.poll() is not None or monotonic() > deadline:
                                    self.fail('Real test child did not become live.')
                                sleep(.01)
                            raise primary
                    except RuntimeError as actual:
                        self.assertIs(actual, primary)
                    else:
                        self.fail('The operation failure disappeared.')
                child, stdout, stderr = owned[0]
                self.assertIsNotNone(child.poll())
                self.assertTrue(stdout.closed)
                self.assertTrue(stderr.closed)
            finally:
                # Independent cleanup guard also protects a regressing baseline.
                for child, _, _ in owned:
                    capture_process.stop_owned_process(child)

    def test_pending_cleanup_retains_scope_after_close_error_and_interrupted_wait(self):
        from carr_library.audio import capture_process
        from carr_library.audio.capture_types import AudioCleanupPending
        events = []
        class Event:
            done = False
            interrupted = False
            def is_set(self):
                events.append('observe')
                return self.done
            def wait(self, seconds):
                events.append('fallback-wait')
                if not self.interrupted:
                    self.interrupted = True
                    raise KeyboardInterrupt('interrupt while family still lives')
                self.done = True
        event = Event()
        owner = SimpleNamespace(quiescent_event=event)
        original = AudioCleanupPending('original pending owner', cleanup_owner=owner)
        calls = 0
        def wait(error):
            nonlocal calls
            self.assertIs(error, original)
            calls += 1
            if calls == 1:
                raise OSError('first owner close failed')
            event.wait(.1)
        with patch.object(capture_process, 'wait_for_cleanup', side_effect=wait):
            subject.settle_pending(original)
        self.assertTrue(event.done)
        self.assertGreaterEqual(calls, 2)
        self.assertTrue(any('first owner close failed' in note for note in original.__notes__))
        self.assertTrue(any('interrupt while family still lives' in note for note in original.__notes__))
        self.assertIn('fallback-wait', events)

    def test_quiet_real_child_produces_valid_empty_log_observations(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            row = subject.run_command(
                [str(Path(sys.executable).resolve()), '-I', '-B', '-c', 'pass'],
                root, 'quiet', 10, env=subject.environment(root))
            self.assertEqual(row['returncode'], 0)
            self.assertTrue(row['owned_family_settled'])
            expected = {'bytes': 0, 'sha256': models.digest(b'')}
            self.assertEqual(row['stdout'], expected)
            self.assertEqual(row['stderr'], expected)

    def test_readiness_cannot_adopt_another_pid_nonce_or_endpoint(self):
        process = SimpleNamespace(pid=918, poll=lambda: None)
        base = {'schema': 'res09-hplt-owned-server/1', 'status': 'BOUND', 'family': models.FAMILY,
                'pid': 918, 'nonce': 'a' * 32, 'conversion_sha256': 'b' * 64,
                'endpoint': 'http://127.0.0.1:18091'}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            ready = root / 'ready.json'
            for changes in ({'pid': 919}, {'nonce': 'c' * 32},
                            {'endpoint': 'http://example.test:18091'},
                            {'conversion_sha256': 'c' * 64}):
                with self.subTest(changes=changes):
                    ready.write_text(json.dumps(dict(base, **changes)), encoding='utf-8')
                    with patch.object(subject, 'limits'):
                        with self.assertRaisesRegex(ValueError, 'exact bound child'):
                            subject.await_server(process, ready, 'a' * 32, 'b' * 64, root)
            ready.write_text(json.dumps(base), encoding='utf-8')
            with patch.object(subject, 'limits'):
                self.assertEqual(subject.await_server(process, ready, 'a' * 32, 'b' * 64, root), base)

    def test_child_command_is_isolated_utf8_and_environment_excludes_credentials(self):
        root = Path('/explicit-source')
        argv = subject.command(subject.source_client_python(), root, 'res09_hplt_worker.py', 'convert')
        self.assertEqual(argv[1:6], ['-I', '-B', '-X', 'utf8', '-c'])
        with TemporaryDirectory() as temporary:
            with patch.dict(subject.os.environ, {'TEST_PRIVATE_KEY': 'synthetic-secret',
                    'GITHUB_TOKEN': 'synthetic-token', 'HTTP_PROXY': 'http://bad.invalid',
                    'PYTHONPATH': '/foreign', 'LD_PRELOAD': '/foreign.so'}, clear=False):
                child = subject.environment(Path(temporary))
            for key in ('TEST_PRIVATE_KEY', 'GITHUB_TOKEN', 'HTTP_PROXY', 'PYTHONPATH', 'LD_PRELOAD'):
                self.assertNotIn(key, child)
            self.assertEqual(child['HF_HUB_OFFLINE'], '1')
            self.assertEqual(child['TRANSFORMERS_OFFLINE'], '1')

        # This is a real separate environment, not a mocked prefix. Linux's
        # symlinked launcher must retain its venv while Windows uses its copied
        # launcher. No application or third-party distribution is installed.
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            virtual = root / 'client-environment'
            venv.EnvBuilder(with_pip=False, symlinks=os.name != 'nt').create(virtual)
            python = virtual / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
            site = virtual / ('Lib/site-packages' if os.name == 'nt'
                              else 'lib/python{}.{}'.format(
                                  sys.version_info.major, sys.version_info.minor) + '/site-packages')
            (site / 'hplt_environment_fixture.py').write_text(
                "VALUE = 'selected-source-client'\n", encoding='utf-8')
            with patch.object(subject.sys, 'executable', str(python)):
                selected = subject.source_client_python()
            observed = subject.run_command(
                [str(selected), '-I', '-B', '-X', 'utf8', '-c',
                 'import hplt_environment_fixture as f; print(f.VALUE)'],
                root, 'client-environment', 10, env=subject.environment(root))
            self.assertEqual(observed['returncode'], 0)
            self.assertEqual((root / 'client-environment.stdout.log').read_text(
                encoding='utf-8').strip(), 'selected-source-client')


if __name__ == '__main__':
    unittest.main()
