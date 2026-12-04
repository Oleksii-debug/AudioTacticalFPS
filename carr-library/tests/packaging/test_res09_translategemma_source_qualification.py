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
import qualify_res09_translategemma_source as subject
import res09_translategemma_assets as models


class TranslateGemmaControllerContracts(unittest.TestCase):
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
        self.assertEqual(lock['model']['revision'], '8f9add8abb6e225774a4a25d1a86c79a76e57293')
        self.assertEqual(lock['model']['repository'], 'mradermacher/translategemma-27b-it-i1-GGUF')
        self.assertEqual(lock['model']['publisher_card_revision'], 'cfd0eeb71f384d79f07a33d3cb7b2a096e969e62')
        self.assertEqual(lock['model']['upstream'], 'google/translategemma-27b-it')
        self.assertEqual(models.MODEL_NAME, 'translategemma-27b-it.i1-IQ3_XXS.gguf')
        self.assertEqual(models.MAX_FILE, 10 * 1024**3)
        self.assertEqual(models.RESERVE, 512 * 1024**2)
        self.assertEqual(lock['limits'], dict(context_tokens=2048,
            max_input_tokens=1280, max_output_tokens=768, request_seconds=180,
            readiness_seconds=600, probe_seconds=10800, total_seconds=14400))
        self.assertEqual((subject.START_SECONDS, subject.PROBE_SECONDS,
                          subject.TOTAL_SECONDS), (600, 10800, 14400))
        selected = lock['model']['files'][models.MODEL_NAME]
        self.assertLessEqual(selected['bytes'], models.MAX_FILE)
        self.assertEqual(selected['bytes'], 10716494592)
        self.assertEqual(selected['sha256'], '04d71c3305c00b31ed367f509678cfdead487aac809421ef11a99c5a91e04fea')
        old = json.loads((ROOT / 'packaging/qwen3-setup/source-lock.json').read_bytes())
        self.assertEqual(lock['runtime'], old['runtime'])
        self.assertEqual(len(lock['runtime']['files']), 36)
        self.assertNotEqual(lock['model'], old['model'])
        self.assertEqual(lock['model']['license'], 'Gemma')
        self.assertIs(lock['model']['official_google_gguf'], False)
        self.assertEqual(set(lock['notices']), {'LLAMA_LICENSE.txt', 'LLVM_LICENSE.txt', 'NOTICE.txt'})
        subject.runtime_contract(PRODUCT, lock)
        bad = deepcopy(lock)
        bad['sampling']['presence_penalty'] = 1.5
        with self.assertRaisesRegex(ValueError, 'protocol'):
            subject.runtime_contract(PRODUCT, bad)
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            target = folder / 'carr-library/packaging/translategemma-qualification/source-lock.json'
            target.parent.mkdir(parents=True)
            for changed in (raw + b' ', raw.replace(b'IQ3_XXS', b'IQ2_M'), b'x' * (models.MAX_SMALL + 1)):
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
        small, calls = deepcopy(lock), []
        fixtures = {}
        for row, payload in ((small['model']['files'][models.MODEL_NAME], b'synthetic model'),
                             (small['runtime']['archive'], b'synthetic archive')):
            row.update(bytes=len(payload), sha256=models.digest(payload))
            fixtures[row['url']] = payload
        def download(row, target, cancelled):
            self.assertIn(row['url'], fixtures)
            setup._url(row['url'])
            self.assertFalse(cancelled())
            self.assertEqual(calls[:3], ['notice'] * 3)
            calls.append('asset')
            target.write_bytes(fixtures[row['url']])
        def notice(row, target, cancelled):
            self.assertIn(row, small['public_notices'].values())
            calls.append('notice')
            payload = b'Explicit inert public-notice fixture.'
            models._write_notice(target, payload)
            return dict(bytes=len(payload), sha256=models.digest(payload), url=row['url'])
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            destination = folder / 'assets'
            with patch.object(setup, '_download', side_effect=download), \
                    patch.object(models, 'download_notice', side_effect=notice):
                expected = models.download_assets(destination, setup, small, product=PRODUCT)
            self.assertEqual(calls, ['notice'] * 3 + ['asset'] * 2)
            setup._inventory(destination, set(expected))
            with models.held_inventory(destination, expected, setup) as held:
                self.assertEqual(set(held), set(expected))
            self.assertTrue(all(stream.closed for stream in held.values()))
            for name, payload in notices.items():
                self.assertEqual((destination / 'notices' / name).read_bytes(), payload)
            source = folder / 'source'
            notice_root = source / 'carr-library/packaging/translategemma-qualification/notices'
            notice_root.mkdir(parents=True)
            for name, payload in notices.items():
                (notice_root / name).write_bytes(payload)
            (notice_root / 'LLAMA_LICENSE.txt').write_bytes(notices['LLAMA_LICENSE.txt'] + b' ')
            refused = folder / 'refused'
            with patch.object(setup, '_download') as network:
                with self.assertRaises(ValueError):
                    models.download_assets(refused, setup, small, product=source)
            network.assert_not_called()
            self.assertFalse(refused.exists())
            with patch.object(models, 'download_notice', side_effect=OSError('notice refused')), \
                    patch.object(setup, '_download') as network:
                with self.assertRaisesRegex(OSError, 'notice refused'):
                    models.download_assets(folder / 'notice-failed', setup, small, product=PRODUCT)
            network.assert_not_called()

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
            marker = b'HTTP server is listening, hostname: 127.0.0.1, port: 18095,'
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
        self.assertEqual(argv[argv.index('--port') + 1], '18095')
        self.assertEqual(argv[argv.index('--chat-template') + 1], 'gemma')
        self.assertEqual(argv[argv.index('--ctx-size') + 1], '2048')
        for flag, expected in (('--threads', '2'), ('--threads-batch', '2'),
                               ('--parallel', '1'), ('--batch-size', '128'),
                               ('--ubatch-size', '64')):
            self.assertEqual(argv[argv.index(flag) + 1], expected)
        self.assertNotIn('--jinja', argv)
        self.assertEqual(argv[argv.index('--override-tensor') + 1], '.*=CPU')
        self.assertEqual(argv[argv.index('--n-gpu-layers') + 1], '0')
        child = subject.command(subject.source_client_python(), PRODUCT, 'res09_translategemma_runtime_probe.py')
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
            html = root / 'assets/notices/GEMMA_TERMS.html'
            html.parent.mkdir(parents=True)
            html.write_text('<!doctype html><p>Inert terms fixture</p>', encoding='utf-8')
            observed = subject.collect_evidence(root)
            self.assertEqual(observed[html.relative_to(root).as_posix()]['sha256'],
                             models.digest(html.read_bytes()))
            for relative in ('not-a-result.sqlite', 'unexpected.html', 'native/llama.dll'):
                with self.subTest(relative=relative):
                    extra = root / 'probe' / relative
                    extra.parent.mkdir(parents=True, exist_ok=True)
                    extra.write_bytes(b'Unexpected evidence')
                    with self.assertRaisesRegex(ValueError, 'nontext'):
                        subject.collect_evidence(root)
                    extra.unlink()
            with patch.object(subject, 'MAX_EVIDENCE_FILE', 2):
                with self.assertRaisesRegex(ValueError, 'bounded'):
                    subject.collect_evidence(root)


if __name__ == '__main__':
    unittest.main()
