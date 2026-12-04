"""Whole current-source/ordinary-owner contracts; no model download or inference."""
from contextlib import redirect_stdout
from copy import deepcopy
import base64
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
import qualify_res09_hymt2_source as subject
import res09_hymt2_assets as models
import res09_hymt2_gguf as gguf


class HyMT2ControllerContracts(unittest.TestCase):
    def test_consent_refuses_before_source_or_download_mutation(self):
        for public, loopback in ((False, False), (False, True), (True, False)):
            with self.subTest(public=public, loopback=loopback):
                args = SimpleNamespace(allow_public_models=public, allow_loopback=loopback)
                with patch.object(subject, 'admitted_source') as admission:
                    with self.assertRaises(PermissionError):
                        subject.run(args)
                admission.assert_not_called()


    def test_exact_original_inspection_model_runtime_and_protocol_inputs_are_bound(self):
        lock, raw = models.load_lock(PRODUCT)
        self.assertEqual(models.digest(raw), models.LOCK_SHA256)
        self.assertEqual(lock['inspection']['proof_commit'], '052c9960be2ebd0af49e3f90ddc22ef297c34d5d')
        self.assertEqual(lock['model']['repository'], 'tencent/Hy-MT2-7B-GGUF')
        self.assertEqual(lock['model']['revision'], '0924f827befbb4f3db4cea8a07dc74fa94024662')
        self.assertEqual(models.MODEL_NAME, 'HY-MT2-7B-Q8_0.gguf')
        selected = lock['model']['files'][models.MODEL_NAME]
        self.assertEqual(selected['bytes'], 7981928896)
        self.assertEqual(selected['sha256'], '58b3ad55dd6f6fa08c695cddc34fb5f8f708a844f78ae10508071914b0ed67c0')
        self.assertEqual(models.MAX_FILE, 10 * 1024**3)
        self.assertEqual(lock['runtime']['revision'], '25726898e855ec6dffba227f2233a63c57184036')
        self.assertEqual(len(lock['runtime']['files']), 36)
        self.assertEqual(lock['limits'], dict(cpu_threads=2, context_tokens=2048,
            max_input_tokens=1280, max_output_tokens=768, request_seconds=180,
            readiness_seconds=600, probe_seconds=10800, total_seconds=14400,
            maximum_model_file_bytes=10 * 1024**3))
        self.assertEqual((subject.START_SECONDS, subject.PROBE_SECONDS, subject.TOTAL_SECONDS),
                         (600, 10800, 14400))
        setup = subject.load_setup(PRODUCT)
        originals = models.bundled_originals(PRODUCT, setup, lock)
        self.assertEqual(set(originals), set(lock['originals']))
        value = models.admit_originals(originals, lock)
        self.assertEqual(value['control_ids'], subject.wire.CONTROL_IDS)
        self.assertEqual(value['generation']['eos_token_id'], [127960, 127967])
        self.assertEqual(value['generation']['top_p'], 0.8)
        self.assertEqual(subject.wire.SAMPLING['top_p'], 0.6)
        subject.runtime_contract(PRODUCT, lock)
        changed = deepcopy(lock)
        changed['sampling']['temperature'] = 0
        with self.assertRaisesRegex(ValueError, 'protocol'):
            subject.runtime_contract(PRODUCT, changed)
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / 'carr-library/packaging/hymt2-qualification/source-lock.json'
            target.parent.mkdir(parents=True)
            for replacement in (raw + b' ', raw.replace(b'Q8_0', b'Q4_K'), b'x' * (models.MAX_SMALL + 1)):
                target.write_bytes(replacement)
                with self.assertRaisesRegex(ValueError, 'lock changed'):
                    models.load_lock(Path(temporary))

    def test_authentic_originals_are_copied_before_first_fixed_transport_boundary(self):
        lock, _ = models.load_lock(PRODUCT)
        setup = subject.load_setup(PRODUCT)
        originals = models.bundled_originals(PRODUCT, setup, lock)
        primary, calls = OSError('inert transport boundary'), []
        with TemporaryDirectory() as temporary:
            destination = Path(temporary).resolve() / 'assets'
            def refuse(row, path, cancelled):
                calls.append((row, path))
                self.assertEqual(row, lock['model']['files'][models.MODEL_NAME])
                self.assertEqual(path, destination / 'models' / models.MODEL_NAME)
                setup._url(row['url'])
                self.assertFalse(cancelled())
                for name, original in originals.items():
                    self.assertEqual((destination / 'originals' / name).read_bytes(), original)
                raise primary
            with patch.object(setup, '_download', side_effect=refuse):
                with self.assertRaises(OSError) as caught:
                    models.download_assets(destination, setup, lock, product=PRODUCT)
            self.assertIs(caught.exception, primary)
            self.assertEqual(len(calls), 1)
            self.assertFalse((destination / 'models' / models.MODEL_NAME).exists())

    def test_tampered_original_metadata_and_disk_refuse_before_transport(self):
        lock, _ = models.load_lock(PRODUCT)
        setup = subject.load_setup(PRODUCT)
        originals = models.bundled_originals(PRODUCT, setup, lock)
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / 'source'
            for name, raw in originals.items():
                target = source / 'carr-library/packaging/hymt2-qualification/originals' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
            changed = source / 'carr-library/packaging/hymt2-qualification/originals/hf/base/config.json'
            changed.write_bytes(changed.read_bytes() + b' ')
            with patch.object(setup, '_download') as transport:
                with self.assertRaises(ValueError):
                    models.download_assets(root / 'bad-original', setup, lock, product=source)
                self.assertFalse((root / 'bad-original').exists())
                with patch.object(models.shutil, 'disk_usage', return_value=SimpleNamespace(free=1)):
                    with self.assertRaises(OSError):
                        models.download_assets(root / 'no-space', setup, lock, product=PRODUCT)
                self.assertFalse((root / 'no-space').exists())
            transport.assert_not_called()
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


    def test_quiescence_predicate_interrupt_keeps_original_input_and_logs_owned(self):
        from carr_library.audio import capture_process
        setup = subject.load_setup(PRODUCT)
        primary = RuntimeError('original operation')
        class Process:
            pid = 123
            done = False
            checks = 0
            @property
            def _carr_family_quiescent(self):
                self.checks += 1
                if self.checks == 1:
                    raise SystemExit('predicate interrupted')
                return self.done
        process, streams, stops = Process(), [], []
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            inputs = root / 'inputs'
            inputs.mkdir()
            (inputs / 'held.bin').write_bytes(b'ordinary retained bytes')
            expected = {'held.bin': models.file_row(inputs / 'held.bin')}
            with models.held_inventory(inputs, expected, setup) as held:
                def start(*args, **options):
                    streams.extend((options['stdout'], options['stderr']))
                    return process
                def stop(selected):
                    self.assertIs(selected, process)
                    self.assertFalse(held['held.bin'].closed)
                    self.assertTrue(all(not stream.closed for stream in streams))
                    stops.append(True)
                    if len(stops) == 1:
                        raise OSError('transient native owner')
                    process.done = True
                    return True
                receipt = {}
                with patch.object(capture_process, 'start_owned_process', side_effect=start), \
                        patch.object(capture_process, 'stop_owned_process', side_effect=stop):
                    with self.assertRaises(RuntimeError) as caught:
                        with subject.owned_process([str(Path(sys.executable).absolute()), '-c', 'pass'],
                                root, 'inert-owner', env=subject.environment(root), record=receipt):
                            raise primary
                self.assertIs(caught.exception, primary)
                self.assertTrue(receipt['owned_family_settled'])
                self.assertEqual(len(stops), 2)
                self.assertFalse(held['held.bin'].closed)
                self.assertTrue(all(stream.closed for stream in streams))
            self.assertTrue(held['held.bin'].closed)
        self.assertTrue(any('predicate interrupted' in note for note in primary.__notes__))
        self.assertTrue(any('transient native owner' in note for note in primary.__notes__))

    def test_readiness_requires_owned_bind_loaded_tokens_and_live_server(self):
        process = SimpleNamespace(pid=123, poll=lambda: None)
        plan = {'argv_overrides': []}
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            marker = b'HTTP server is listening, hostname: 127.0.0.1, port: 18095,'
            def folder(name):
                target = root / name
                target.mkdir()
                (target / 'server.stdout.log').write_bytes(b'')
                (target / 'server.stderr.log').write_bytes(marker)
                return target
            selected = folder('first')
            (selected / 'server.stderr.log').write_bytes(marker[:-3])
            self.assertFalse(subject.owns_bound_log(selected))
            (selected / 'server.stderr.log').write_bytes(marker)
            self.assertTrue(subject.owns_bound_log(selected))
            with patch.object(subject, 'owns_bound_log', side_effect=(False, True)), \
                    patch.object(subject, 'ready_response', return_value={'health': {'status': 'ok'}}) as http, \
                    patch.object(subject, 'native_token_snapshot', return_value={'eog': 'inert'}) as loaded, \
                    patch.object(subject, 'sleep') as waiting, patch.object(subject, 'limits'):
                actual = subject.await_server(process, selected, plan)
            self.assertEqual(http.call_count, 1)
            self.assertEqual(loaded.call_count, 1)
            self.assertEqual(waiting.call_count, 1)
            self.assertEqual(actual['effective_loaded_tokens'], {'eog': 'inert'})
            self.assertEqual(actual['leader_pid'], 123)
            self.assertIs(actual['api_weight_attestation'], False)
            with patch.object(subject, 'ready_response') as http, patch.object(subject, 'limits'):
                with self.assertRaisesRegex(RuntimeError, 'exited'):
                    subject.await_server(SimpleNamespace(pid=124, poll=lambda: 3), folder('dead'), plan)
            http.assert_not_called()
            with patch.object(subject, 'ready_response', side_effect=ValueError('wrong native model')), \
                    patch.object(subject, 'limits'):
                with self.assertRaisesRegex(ValueError, 'wrong native model'):
                    subject.await_server(process, folder('wrong'), plan)
            with patch.object(subject, 'ready_response', return_value={}), \
                    patch.object(subject, 'native_token_snapshot', side_effect=ValueError('wrong loaded EOG')), \
                    patch.object(subject, 'limits'):
                with self.assertRaisesRegex(ValueError, 'wrong loaded EOG'):
                    subject.await_server(process, folder('bad-eog'), plan)

    def test_fixed_command_eos_only_override_and_environment_preserve_all_budgets(self):
        argv = subject.server_command(Path('/native/llama-server.exe'), Path('/public-inputs'),
                                      {'argv_overrides': [gguf.EOS_OVERRIDE]})
        self.assertEqual(argv[0], str(Path('/native/llama-server.exe')))
        self.assertEqual(argv[argv.index('--model') + 1],
                         str(Path('/public-inputs') / 'models' / models.MODEL_NAME))
        self.assertEqual(argv[argv.index('--alias') + 1], models.FAMILY)
        for flag, expected in (('--port', '18095'), ('--ctx-size', '2048'),
                ('--threads', '2'), ('--threads-batch', '2'), ('--parallel', '1'),
                ('--batch-size', '128'), ('--ubatch-size', '64'),
                ('--override-tensor', '.*=CPU'), ('--n-gpu-layers', '0')):
            self.assertEqual(argv[argv.index(flag) + 1], expected)
        self.assertNotIn('--jinja', argv)
        self.assertNotIn('--chat-template', argv)
        self.assertNotIn('--no-warmup', argv)
        self.assertNotIn('--ignore-eos', argv)
        self.assertEqual(argv.count('--override-kv'), 1)
        self.assertEqual(argv[-2:], ['--override-kv', 'tokenizer.ggml.eos_token_id=int:127967'])
        for invalid in (None, [], [gguf.EOS_OVERRIDE] * 2,
                ['tokenizer.ggml.eos_token_id=int:3'], ['tokenizer.ggml.eos_token_id=int:127960'],
                ['tokenizer.ggml.eot_token_id=int:127967'], ['tokenizer.ggml.eom_token_id=int:127967']):
            with self.subTest(overrides=invalid), self.assertRaises(ValueError):
                subject.server_command(Path('/native/server.exe'), Path('/inputs'), {'argv_overrides': invalid})
        child = subject.command(subject.source_client_python(), PRODUCT, 'res09_hymt2_runtime_probe.py')
        self.assertEqual(child[1:6], ['-I', '-B', '-X', 'utf8', '-c'])
        with TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {'GITHUB_TOKEN': 'inert', 'GH_TOKEN': 'inert',
                    'ACTIONS_RUNTIME_TOKEN': 'inert', 'HTTP_PROXY': 'http://bad.invalid',
                    'PYTHONPATH': '/other', 'LD_PRELOAD': '/other.so'}, clear=False):
                env = subject.environment(Path(temporary).resolve())
            for key in ('GITHUB_TOKEN', 'GH_TOKEN', 'ACTIONS_RUNTIME_TOKEN', 'HTTP_PROXY',
                        'PYTHONPATH', 'LD_PRELOAD'):
                self.assertNotIn(key, env)
            self.assertEqual(env['OMP_NUM_THREADS'], '2')

    def test_public_evidence_keeps_exact_original_metadata_and_refuses_binary_extra(self):
        lock, _ = models.load_lock(PRODUCT)
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'probe').mkdir()
            (root / 'probe/result.json').write_text('{"public":true}', encoding='utf-8')
            self.assertEqual(set(subject.collect_evidence(root, lock)), {'probe/result.json'})
            original = 'runtime-notices/LICENSE-curl'
            target = root / 'assets/originals' / original
            target.parent.mkdir(parents=True)
            target.write_bytes((ROOT / 'packaging/hymt2-qualification/originals' / original).read_bytes())
            observed = subject.collect_evidence(root, lock)
            self.assertEqual(observed['assets/originals/' + original]['sha256'],
                             lock['originals'][original]['sha256'])
            for relative in ('not-a-result.sqlite', 'unexpected.html', 'native/llama.dll'):
                extra = root / 'probe' / relative
                extra.parent.mkdir(parents=True, exist_ok=True)
                extra.write_bytes(b'Unexpected evidence')
                with self.subTest(relative=relative), self.assertRaises(ValueError):
                    subject.collect_evidence(root, lock)
                extra.unlink()
            with patch.object(subject, 'MAX_EVIDENCE_FILE', 2), self.assertRaises(ValueError):
                subject.collect_evidence(root, lock)

    def test_original_frames_keep_raw_bytes_and_preserve_read_failure_through_close(self):
        from carr_library.audio import jobs
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            raw = b'\x00\xfforiginal HTTP bytes\n'
            target = root / 'response.json'
            target.write_bytes(raw)
            provenance = {'qualification': {'status': 'FAIL', 'source': {'fixture': True}},
                          'files': {'response.json': models.file_row(target)}}
            subject.save(root / 'provenance.json', provenance)
            output = io.StringIO()
            with redirect_stdout(output):
                subject.emit_original_evidence(root, provenance)
            frames = [json.loads(line.split(' ', 1)[1]) for line in output.getvalue().splitlines()]
            original = b''.join(base64.b64decode(row['base64']) for row in frames
                                if row['kind'] == 'data' and row['path'] == 'response.json')
            self.assertEqual(original, raw)
            self.assertEqual(frames[-1]['kind'], 'evidence-complete')
            self.assertEqual(frames[-1]['quality'], 'NOT_ACCEPTED')
            self.assertEqual(frames[-1]['status'], 'FAIL')
            (root / 'provenance.json').unlink()
            first, later = OSError('original retained read'), OSError('later retained close')
            class Stream:
                def read(self, count):
                    raise first
            class Held:
                closed = False
                def __enter__(self):
                    return Stream()
                def __exit__(self, *args):
                    self.closed = True
                    raise later
            held = Held()
            with patch.object(jobs, 'verified_reader', return_value=held), redirect_stdout(io.StringIO()):
                with self.assertRaises(OSError) as caught:
                    subject.emit_original_evidence(root, provenance)
            self.assertIs(caught.exception, first)
            self.assertTrue(held.closed)
            self.assertTrue(any('later retained close' in note for note in first.__notes__))

    def test_current_source_admission_uses_exact_checkout_and_sanitized_git(self):
        commit = subject.git(PRODUCT, 'rev-parse', 'HEAD')
        root, identity = subject.admitted_source(PRODUCT, commit)
        self.assertEqual(root, PRODUCT)
        self.assertEqual(identity['application_source_tree'], '1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c')
        with patch.dict(os.environ, {'GIT_DIR': '/nonexistent-inert-repo',
                                    'GITHUB_TOKEN': 'inert'}, clear=False):
            self.assertEqual(subject.git(PRODUCT, 'rev-parse', 'HEAD'), commit)
        with self.assertRaises(ValueError):
            subject.admitted_source(PRODUCT, '0' * 40)

    def test_observed_nonzero_stays_primary_across_log_and_receipt_retention_failures(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            argv = [str(Path(sys.executable).absolute()), '-I', '-B', '-X', 'utf8', '-c',
                    'import sys; print("original stdout"); print("original stderr",file=sys.stderr); sys.exit(7)']
            with patch.object(models, 'file_row', side_effect=OSError('later original-log observation')), \
                    patch.object(subject, 'save', side_effect=OSError('later receipt storage')):
                with self.assertRaisesRegex(RuntimeError, 'exit 7') as caught:
                    subject.run_command(argv, root, 'failed-late-retention', 10, env=subject.environment(root))
            self.assertIn(b'original stdout', (root / 'failed-late-retention.stdout.log').read_bytes())
            self.assertIn(b'original stderr', (root / 'failed-late-retention.stderr.log').read_bytes())
            self.assertTrue(any('later original-log observation' in note for note in caught.exception.__notes__))
            self.assertTrue(any('later receipt storage' in note for note in caught.exception.__notes__))
            class BadLater(OSError):
                def __str__(self):
                    raise RuntimeError('unusable secondary message')
            self.assertIs(models.retain(caught.exception, BadLater(), 'secondary'), caught.exception)


if __name__ == '__main__':
    unittest.main(verbosity=2)
