"""Portable source/owner contracts only; no public model download or inference."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import qualify_res09_qwen3_source as subject
import res09_qwen3_assets as models


class Qwen3ControllerContracts(unittest.TestCase):
    def test_consent_refuses_before_source_or_download_mutation(self):
        for public, loopback in ((False, False), (False, True), (True, False)):
            with self.subTest(public=public, loopback=loopback):
                args = SimpleNamespace(allow_public_models=public, allow_loopback=loopback)
                with patch.object(subject, 'admitted_source') as admission:
                    with self.assertRaises(PermissionError):
                        subject.run(args)
                admission.assert_not_called()

    def test_distinct_fixed_model_notices_runtime_and_prompt_are_bound(self):
        lock, raw = models.load_lock(PRODUCT)
        self.assertEqual(models.digest(raw), models.LOCK_SHA256)
        self.assertEqual(lock['model']['revision'], '7c41481f57cb95916b40956ab2f0b139b296d974')
        selected = lock['model']['files']['Qwen3-8B-Q6_K.gguf']
        self.assertEqual(selected['bytes'], 6725899040)
        self.assertEqual(selected['sha256'], 'cb042ccd76795a8830d6be6bd4165245847cc68e41797b13bd61aed4c2cfbce6')
        old = json.loads((ROOT / 'packaging/qwen-setup/source-lock.json').read_bytes())
        self.assertEqual(lock['runtime'], old['runtime'])
        self.assertEqual(len(lock['runtime']['files']), 36)
        self.assertNotEqual(lock['model'], old['model'])
        self.assertEqual(lock['notices']['QWEN3_LICENSE.txt']['bytes'], 11544)
        self.assertEqual(lock['notices']['QWEN3_MODEL_CARD.md']['sha256'],
                         '913fd918b4afb4511accca0874f701248b024013e804fa7a463639ead74e4dcb')
        self.assertNotIn('QWEN_LICENSE.txt', lock['notices'])
        subject.runtime_contract(PRODUCT, lock)
        bad = deepcopy(lock)
        bad['sampling']['presence_penalty'] = 0
        with self.assertRaisesRegex(ValueError, 'wire'):
            subject.runtime_contract(PRODUCT, bad)
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            target = folder / 'carr-library/packaging/qwen3-qualification/source-lock.json'
            target.parent.mkdir(parents=True)
            for changed in (raw + b' ', raw.replace(b'Q6_K', b'Q4_K'), b'x' * (models.MAX_SMALL + 1)):
                with self.subTest(bytes=len(changed)):
                    target.write_bytes(changed)
                    with self.assertRaisesRegex(ValueError, 'lock changed'):
                        models.load_lock(folder)

        setup = subject.load_setup(PRODUCT)
        notices = models.bundled_notices(PRODUCT, setup, lock)
        self.assertEqual(set(notices), set(lock['notices']))
        for name, notice in notices.items():
            self.assertEqual(len(notice), lock['notices'][name]['bytes'])
            self.assertEqual(models.digest(notice), lock['notices'][name]['sha256'])
        # Use only explicit small synthetic weight/archive bytes. The real
        # notice reader/copier and unchanged download-host policy are exercised.
        small = deepcopy(lock)
        fixture_inputs = {}
        for row, raw in ((small['model']['files'][models.MODEL_NAME], b'synthetic model'),
                         (small['runtime']['archive'], b'synthetic archive')):
            row.update(bytes=len(raw), sha256=models.digest(raw))
            fixture_inputs[row['url']] = raw
        called = []
        def download(row, target, cancelled):
            self.assertIn(row['url'], fixture_inputs)
            setup._url(row['url'])
            self.assertFalse(cancelled())
            called.append(row['url'])
            target.write_bytes(fixture_inputs[row['url']])
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            destination = folder / 'assets'
            with patch.object(setup, '_download', side_effect=download):
                expected = models.download_assets(destination, setup, small, product=PRODUCT)
            self.assertEqual(set(called), set(fixture_inputs))
            self.assertEqual(len(called), 2)
            setup._inventory(destination, set(expected))
            for name, raw in notices.items():
                self.assertEqual((destination / 'notices' / name).read_bytes(), raw)
            source = folder / 'source'
            notice_root = source / 'carr-library/packaging/qwen3-qualification/notices'
            notice_root.mkdir(parents=True)
            for name, raw in notices.items():
                (notice_root / name).write_bytes(raw)
            altered = notice_root / 'LLAMA_LICENSE.txt'
            altered.write_bytes(notices[altered.name] + b' ')
            refused = folder / 'refused'
            with patch.object(setup, '_download') as download:
                with self.assertRaises(ValueError):
                    models.download_assets(refused, setup, small, product=source)
            download.assert_not_called()
            self.assertFalse(refused.exists())

    def test_real_spawn_failure_settles_before_retained_inputs_and_logs_close(self):
        from carr_library.audio import capture_process
        actual_start, owned = capture_process.start_owned_process, []
        setup = subject.load_setup(PRODUCT)
        primary = RuntimeError('after actual owned child became ready')
        def start(*args, **options):
            process = actual_start(*args, **options)
            owned.append((process, options['stdout'], options['stderr']))
            return process
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            inputs = root / 'inputs'
            inputs.mkdir()
            (inputs / 'fixture.bin').write_bytes(b'bounded held input')
            expected = {'fixture.bin': models.file_row(inputs / 'fixture.bin')}
            argv = [str(Path(sys.executable).absolute()), '-I', '-B', '-X', 'utf8', '-u', '-c',
                    'import json,os,time; print("READY "+json.dumps({"pid":os.getpid()}), flush=True); time.sleep(60)']
            receipt = {}
            try:
                with models.held_inventory(inputs, expected, setup) as held:
                    with patch.object(capture_process, 'start_owned_process', side_effect=start):
                        with self.assertRaises(RuntimeError) as caught:
                            with subject.owned_process(argv, root, 'fault', env=subject.environment(root),
                                                       record=receipt) as child:
                                deadline = monotonic() + 10
                                while True:
                                    raw = (root / 'fault.stdout.log').read_bytes()
                                    if raw.startswith(b'READY ') and b'\n' in raw:
                                        self.assertGreater(json.loads(raw.splitlines()[0][6:])['pid'], 0)
                                        break
                                    if child.poll() is not None or monotonic() > deadline:
                                        self.fail('The actual test child never became ready.')
                                    sleep(.01)
                                self.assertFalse(held['fixture.bin'].closed)
                                raise primary
                    self.assertIs(caught.exception, primary)
                    self.assertIsNotNone(child.poll())
                    self.assertTrue(receipt['owned_family_settled'])
                    self.assertFalse(held['fixture.bin'].closed)
                    self.assertTrue(owned[0][1].closed and owned[0][2].closed)
                self.assertTrue(held['fixture.bin'].closed)
            finally:
                # Independent guard keeps a regressing baseline from leaking.
                for child, _, _ in owned:
                    capture_process.stop_owned_process(child)

            secondary = OSError('post-operation retained hash failure')
            with patch.object(models, 'rehash', side_effect=secondary):
                with self.assertRaises(RuntimeError) as caught:
                    with models.held_inventory(inputs, expected, setup) as held:
                        raise primary
            self.assertIs(caught.exception, primary)
            self.assertTrue(held['fixture.bin'].closed)
            self.assertTrue(any('post-operation retained hash failure' in note for note in primary.__notes__))

    def test_pending_cleanup_retains_inputs_through_errors_and_interrupts(self):
        from carr_library.audio import capture_process
        from carr_library.audio.capture_types import AudioCleanupPending
        class Event:
            done = False
            interrupted = False
            probes = 0
            def is_set(self):
                self.probes += 1
                if self.probes == 1:
                    raise SystemExit('interrupted observation')
                return self.done
            def wait(self, seconds):
                if not self.interrupted:
                    self.interrupted = True
                    raise KeyboardInterrupt('interrupted pending wait')
                self.done = True
        event = Event()
        original = AudioCleanupPending('original pending family',
                                       cleanup_owner=SimpleNamespace(quiescent_event=event))
        calls = 0
        def wait(error):
            nonlocal calls
            self.assertIs(error, original)
            calls += 1
            if calls == 1:
                raise OSError('owner close error')
            event.wait(.1)
        with patch.object(capture_process, 'wait_for_cleanup', side_effect=wait):
            subject.settle_pending(original)
        self.assertTrue(event.done)
        for marker in ('interrupted observation', 'owner close error', 'interrupted pending wait'):
            self.assertTrue(any(marker in note for note in original.__notes__))

    def test_quiet_and_failed_real_commands_keep_settlement_and_first_error(self):
        from carr_library.audio import capture_process
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            argv = [str(Path(sys.executable).absolute()), '-I', '-B', '-X', 'utf8', '-c']
            result = subject.run_command(argv + ['pass'], root, 'quiet', 10, env=subject.environment(root))
            self.assertEqual(result['returncode'], 0)
            self.assertTrue(result['owned_family_settled'])
            self.assertEqual(result['stdout'], {'bytes': 0, 'sha256': models.digest(b'')})
            self.assertEqual(result['stderr'], result['stdout'])
            settled = False
            original_stop = capture_process.stop_owned_process
            def stop(process):
                nonlocal settled
                result = original_stop(process)
                settled = True
                return result
            def clock():
                if settled:
                    raise OSError('late timing failure')
                return monotonic()
            with patch.object(capture_process, 'stop_owned_process', side_effect=stop), \
                    patch.object(subject, 'monotonic', side_effect=clock):
                with self.assertRaisesRegex(RuntimeError, 'exit 7') as caught:
                    subject.run_command(argv + ['raise SystemExit(7)'], root, 'failed', 10,
                                        env=subject.environment(root))
            self.assertTrue(any('late timing failure' in note for note in caught.exception.__notes__))
            receipt = json.loads((root / 'failed.process.json').read_bytes())
            self.assertEqual(receipt['returncode'], 7)
            self.assertTrue(receipt['owned_family_settled'])
            self.assertEqual(receipt['status'], 'FAIL')
            self.assertIn('exit 7', receipt['error'])

    def test_native_readiness_requires_owned_bind_before_http_and_live_completion(self):
        process = SimpleNamespace(pid=123, poll=lambda: None)
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            marker = b'HTTP server is listening, hostname: 127.0.0.1, port: 18093,'
            (root / 'server.stdout.log').write_bytes(b'')
            (root / 'server.stderr.log').write_bytes(marker[:-3])
            self.assertFalse(subject.owns_bound_log(root))
            (root / 'server.stderr.log').write_bytes(marker)
            self.assertTrue(subject.owns_bound_log(root))
            with patch.object(subject, 'owns_bound_log', side_effect=(False, True)), \
                    patch.object(subject, 'ready_response', return_value={'health': {'status': 'ok'}}) as http, \
                    patch.object(subject, 'sleep') as sleep, patch.object(subject, 'limits'):
                actual = subject.await_server(process, root)
            self.assertEqual(http.call_count, 1)
            self.assertEqual(sleep.call_count, 1)
            self.assertEqual(actual['leader_pid'], 123)
            self.assertIs(actual['api_weight_attestation'], False)
            with patch.object(subject, 'ready_response') as http, patch.object(subject, 'limits'):
                with self.assertRaisesRegex(RuntimeError, 'exited'):
                    subject.await_server(SimpleNamespace(pid=124, poll=lambda: 3), root)
            http.assert_not_called()
            with patch.object(subject, 'ready_response', side_effect=ValueError('wrong native model')), \
                    patch.object(subject, 'limits'):
                with self.assertRaisesRegex(ValueError, 'wrong native model'):
                    subject.await_server(process, root)

    def test_fixed_native_command_and_isolated_environment_do_not_add_remote_authority(self):
        argv = subject.server_command(Path('/native/llama-server.exe'), Path('/public-inputs'))
        self.assertEqual(argv[0], str(Path('/native/llama-server.exe')))
        self.assertEqual(argv[argv.index('--model') + 1],
                         str(Path('/public-inputs') / 'models' / models.MODEL_NAME))
        self.assertEqual(argv[argv.index('--alias') + 1], models.FAMILY)
        self.assertEqual(argv[argv.index('--port') + 1], '18093')
        self.assertEqual(argv[argv.index('--override-tensor') + 1], '.*=CPU')
        self.assertEqual(argv[argv.index('--n-gpu-layers') + 1], '0')
        child = subject.command(subject.source_client_python(), PRODUCT, 'res09_qwen3_runtime_probe.py')
        self.assertEqual(child[1:6], ['-I', '-B', '-X', 'utf8', '-c'])
        with TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {'GITHUB_TOKEN': 'not-a-real-token',
                    'HTTP_PROXY': 'http://bad.invalid', 'PYTHONPATH': '/other',
                    'LD_PRELOAD': '/other.so'}, clear=False):
                env = subject.environment(Path(temporary).resolve())
            for key in ('GITHUB_TOKEN', 'HTTP_PROXY', 'PYTHONPATH', 'LD_PRELOAD'):
                self.assertNotIn(key, env)

    def test_public_evidence_refuses_binary_extra_and_oversized_files(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'probe').mkdir()
            (root / 'probe/result.json').write_text('{"public":true}', encoding='utf-8')
            self.assertEqual(set(subject.collect_evidence(root)), {'probe/result.json'})
            extra = root / 'probe/not-a-result.sqlite'
            extra.write_bytes(b'SQLite fixture')
            with self.assertRaisesRegex(ValueError, 'nontext'):
                subject.collect_evidence(root)
            extra.unlink()
            with patch.object(subject, 'MAX_EVIDENCE_FILE', 2):
                with self.assertRaisesRegex(ValueError, 'bounded'):
                    subject.collect_evidence(root)


if __name__ == '__main__':
    unittest.main()
