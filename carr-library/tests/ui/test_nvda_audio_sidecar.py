"""Portable owned-sampler lifecycle contracts; actual Windows/audio NOT_RUN."""
from contextlib import redirect_stdout
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('nvda_audio_sidecar_contract', ROOT / 'scripts/nvda_audio_sidecar.py')
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)
READER_SPEC = importlib.util.spec_from_file_location('nvda_sidecar_reader_contract', ROOT / 'scripts/windows_nvda_reader_smoke.py')
reader = importlib.util.module_from_spec(READER_SPEC)
READER_SPEC.loader.exec_module(reader)
ENDPOINT = '{0.0.0.00000000}.{owned-speaker-Україна}'


class Family:
    def __init__(self, pid=456, returncode=None):
        self.pid, self.returncode, self.closed = pid, returncode, False

    def poll(self):
        return self.returncode


class AdvancingStop:
    def __init__(self, now):
        self.now, self.cancelled = now, False

    def is_set(self):
        return self.cancelled

    def set(self):
        self.cancelled = True

    def wait(self, seconds):
        self.now[0] += seconds
        return self.cancelled


class SamplerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.private, self.output = self.root / 'private', self.root / 'evidence'
        self.private.mkdir()
        self.output.mkdir()
        self.nvda, self.child = Family(), Family(789, 0)
        self.report = {'status': 'FAIL', 'required_pcm': 'NOT_RUN'}
        self.evidence = dict(audio_acceptance='NOT_ESTABLISHED', audio_settings_changed=False)
        self.start = self.enterContext(patch.object(subject, 'start_owned_process', side_effect=self.launch))
        self.stop = self.enterContext(patch.object(subject, 'stop_owned_process', side_effect=self.settle))
        self.sampler = None
        self.payload_changes = {}

    def settle(self, process):
        process.closed = True
        process.returncode = 0
        return True

    def make(self):
        self.sampler = subject.AudioSessionSampler(self.nvda, ENDPOINT, self.private, self.output, self.evidence)
        return self.sampler

    def payload(self):
        sampler = self.sampler
        return dict(schema=1, status='OBSERVED', kind='carr-nvda-audio-session-samples',
                    nvda_pid=self.nvda.pid, selected_endpoint_id=ENDPOINT, observer_pid=self.child.pid,
                    source_script_sha256=sampler.sources[subject.SOURCES[0]],
                    endpoint_helper_sha256=sampler.sources[subject.SOURCES[1]],
                    routing_changed=False, volume_changed=False, audio_generated=False,
                    sample_count=1, snapshots=[{'actual_native': 'CORE_AUDIO_SESSIONS_OBSERVED'}],
                    actual_native='CORE_AUDIO_SESSIONS_OBSERVED', ended_by='time_bound')

    def launch(self, argv, **kwargs):
        self.assertFalse(self.sampler.output.exists())
        self.assertFalse(self.sampler.stop_file.exists())
        payload = self.payload()
        payload.update(self.payload_changes)
        self.sampler.output.write_text(json.dumps(payload), encoding='utf-8')
        return self.child

    def execute(self):
        self.make().start()
        return self.sampler.collect()

    def windows_interpreters(self):
        self.launcher = self.root / 'venv/Scripts/python.exe'
        self.base_interpreter = self.root / 'base/python.exe'
        for path in (self.launcher, self.base_interpreter):
            path.parent.mkdir(parents=True)
            path.write_bytes(b'Synthetic interpreter identity; never executed.')
        return SimpleNamespace(platform='win32', executable=str(self.launcher),
                               _base_executable=str(self.base_interpreter))

    def launch_actual_cli(self, argv, **kwargs):
        """Run the real CLI schema/writer with finite synthetic Core Audio data.

        The Windows redirector creates a second process: its os.getpid() is
        different from the owned launcher's PID. A direct base executable has
        the exact owned PID. No Windows COM or synthetic audio is executed.
        """
        spec = importlib.util.spec_from_file_location('nvda_sampler_actual_cli',
            subject.ROOT / subject.SOURCES[0])
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        actual_sample = cli.sample_sessions
        now = [0.0]
        observer_pid = self.child.pid + (argv[0] == str(self.launcher.resolve()))
        def observe(**request):
            return dict(cli._metadata(request['selected_endpoint_id'], request['nvda_pid']),
                        actual_native='CORE_AUDIO_SESSIONS_OBSERVED', endpoints=[],
                        selected_endpoint_present=False)
        def sample(**request):
            return actual_sample(**request, clock=lambda: now[0],
                                 sleep=lambda seconds: now.__setitem__(0, now[0] + seconds))
        with patch.object(cli, 'observe_sessions', side_effect=observe), \
             patch.object(cli, 'sample_sessions', side_effect=sample), \
             patch.object(cli.os, 'getpid', return_value=observer_pid), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(argv[6:]), 0)
        return self.child

    def test_actual_cli_windows_base_interpreter_keeps_exact_owned_pid(self):
        identity = self.windows_interpreters()
        self.start.side_effect = self.launch_actual_cli
        with patch.object(subject, 'sys', identity):
            result = self.execute()
        self.assertEqual(result['status'], 'OBSERVED')
        self.assertEqual(self.sampler.command[0], str(self.base_interpreter.resolve()))
        self.assertEqual(result['diagnostic_interpreter']['selection'], 'sys._base_executable')
        self.assertEqual(result['diagnostic_interpreter']['current_executable'], str(self.launcher.resolve()))
        retained = json.loads((self.output / 'audio-session-samples.json').read_bytes())
        self.assertEqual(retained['observer_pid'], result['diagnostic_pid'])
        self.assertEqual(retained['nvda_pid'], self.nvda.pid)
        self.assertEqual(retained['selected_endpoint_id'], ENDPOINT)
        self.assertEqual(retained['sample_count'], 48)
        self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')
        self.assertTrue(self.child.closed)

    def test_windows_embedded_interpreter_keeps_same_owned_executable(self):
        identity = self.windows_interpreters()
        identity.executable = identity._base_executable
        self.start.side_effect = self.launch_actual_cli
        with patch.object(subject, 'sys', identity):
            result = self.execute()
        self.assertEqual(result['status'], 'OBSERVED')
        self.assertEqual(self.sampler.command[0], str(self.base_interpreter.resolve()))
        selected = result['diagnostic_interpreter']
        self.assertEqual(selected['current_executable'], selected['executable'])
        self.assertTrue(selected['stdlib_only'])
        self.assertTrue(selected['isolated'])
        self.assertFalse(selected['bytecode_writes'])
        self.assertEqual(result['raw_report_status'], 'ADMITTED_DIAGNOSTIC_ONLY')
        self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')

    def test_actual_cli_redirector_child_pid_remains_strictly_rejected(self):
        identity = self.windows_interpreters()
        self.start.side_effect = self.launch_actual_cli
        with patch.object(subject, 'sys', identity):
            sampler = self.make()
            sampler.command[0] = str(self.launcher.resolve())
            sampler.start()
            result = sampler.collect()
        self.assertEqual(result['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('owned PID', result['collection_error'])
        self.assertNotIn('report_file', result)
        rejected = json.loads((self.output / result['rejected_report_file']).read_bytes())
        self.assertNotEqual(rejected['observer_pid'], result['diagnostic_pid'])
        self.assertEqual(result['rejected_report_status'], 'REJECTED_NOT_ADMITTED')
        self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')

    def test_non_windows_keeps_current_executable_when_base_differs(self):
        current = subject.sys.executable
        identity = self.windows_interpreters()
        identity.platform, identity.executable = 'linux', current
        with patch.object(subject, 'sys', identity):
            sampler = self.make()
        self.assertEqual(sampler.command[0], str(Path(current).resolve(strict=True)))
        self.assertEqual(self.evidence['diagnostic_interpreter']['selection'], 'sys.executable')
        self.start.assert_not_called()

    def test_windows_missing_base_identity_cannot_fall_back_to_redirector(self):
        identity = self.windows_interpreters()
        del identity._base_executable
        with patch.object(subject, 'sys', identity), self.assertRaisesRegex(ValueError, 'absolute executable'):
            self.make()
        self.start.assert_not_called()

    def test_rejected_binding_retains_exact_bounded_bytes_and_hash(self):
        self.payload_changes['nvda_pid'] = 999
        result = self.execute()
        raw = self.sampler.output.read_bytes()
        self.assertEqual(result['status'], 'DIAGNOSTIC_ERROR')
        self.assertEqual(result['rejected_report_status'], 'REJECTED_NOT_ADMITTED')
        self.assertEqual((self.output / result['rejected_report_file']).read_bytes(), raw)
        self.assertEqual(result['raw_report_status'], 'REJECTED_NOT_ADMITTED')
        self.assertEqual(result['raw_report_file'], result['rejected_report_file'])
        self.assertEqual(result['rejected_report_bytes'], len(raw))
        self.assertEqual(result['rejected_report_sha256'], sha256(raw).hexdigest())
        self.assertLessEqual(len(raw), result['maximum_report_bytes'])
        self.assertNotIn('sample_count', result)
        self.assertNotIn('report_file', result)
        self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')

    def test_malformed_json_is_retained_only_as_rejected_diagnostic(self):
        raw = b'{"schema":'
        def malformed(*args, **kwargs):
            self.sampler.output.write_bytes(raw)
            return self.child
        self.start.side_effect = malformed
        result = self.execute()
        self.assertEqual(result['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('JSONDecodeError', result['collection_error'])
        self.assertEqual(result['rejected_report_status'], 'REJECTED_NOT_ADMITTED')
        self.assertEqual((self.output / result['rejected_report_file']).read_bytes(), raw)
        self.assertNotIn('report_file', result)

    def test_existing_rejected_report_is_never_overwritten(self):
        destination = self.output / 'audio-session-samples.json'
        destination.write_bytes(b'Earlier rejected diagnostic.')
        self.payload_changes['observer_pid'] = 999
        result = self.execute()
        self.assertEqual(destination.read_bytes(), b'Earlier rejected diagnostic.')
        self.assertEqual(result['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('FileExistsError', result['collection_error'])
        self.assertIn('FileExistsError', result['rejected_report_retention_error'])
        self.assertNotIn('rejected_report_file', result)

    def test_rejected_bytes_cannot_be_read_before_family_quiescence(self):
        sampler = self.make().start()
        self.assertTrue(sampler.done.wait(2))
        self.evidence['family_quiescent'] = False
        result = sampler.collect()
        self.assertEqual(result['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('did not confirm shutdown', result['collection_error'])
        self.assertFalse((self.output / 'audio-session-samples.json').exists())

    def test_exact_owned_command_and_retained_original_bytes(self):
        result = self.execute()
        argv, = self.start.call_args.args
        self.assertEqual(argv[1:5], ['-I', '-B', '-X', 'utf8'])
        self.assertEqual(argv[5], str(subject.ROOT / subject.SOURCES[0]))
        self.assertEqual(argv[6:], ['--selected-endpoint-id', ENDPOINT, '--nvda-pid', '456',
            '--output', str(self.sampler.output), '--stop-file', str(self.sampler.stop_file),
            '--seconds', '12', '--interval', '0.25', '--timeout-seconds', '2'])
        self.assertEqual(self.start.call_args.kwargs,
            dict(cwd=str(subject.ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        self.assertTrue(self.child.closed)
        self.stop.assert_called_once_with(self.child)
        self.assertEqual(result['status'], 'OBSERVED')
        self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')
        self.assertFalse(result['audio_settings_changed'])
        self.assertEqual(self.report, {'status': 'FAIL', 'required_pcm': 'NOT_RUN'})
        retained = (self.output / 'audio-session-samples.json').read_bytes()
        self.assertEqual(retained, self.sampler.output.read_bytes())
        self.assertEqual(sha256(retained).hexdigest(), result['report_sha256'])
        self.assertFalse(self.sampler.stop_file.exists())

    def test_launch_occurs_on_worker_and_returns_before_launcher_completes(self):
        entered, release = threading.Event(), threading.Event()
        launcher_thread = []
        def launch(argv, **kwargs):
            launcher_thread.append(threading.get_ident())
            entered.set()
            self.assertTrue(release.wait(2))
            return self.launch(argv, **kwargs)
        self.start.side_effect = launch
        sampler = self.make().start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertNotEqual(launcher_thread, [threading.get_ident()])
            self.assertFalse(sampler.done.is_set())
        finally:
            release.set()
            sampler.collect()

    def test_thread_start_failure_before_thread_exists_never_waits_or_launches(self):
        sampler = self.make()
        error = RuntimeError('Synthetic thread admission failure')
        with patch.object(sampler.worker, 'start', side_effect=error), \
             patch.object(sampler.done, 'wait', side_effect=AssertionError('Never-created thread must not wait')):
            with self.assertRaises(RuntimeError) as caught:
                sampler.start()
        self.assertIs(caught.exception, error)
        self.assertTrue(sampler.cancel.is_set())
        self.assertTrue(self.evidence['family_quiescent'])
        self.start.assert_not_called()

    def test_thread_start_interrupt_after_actual_thread_creation_settles_before_propagating(self):
        sampler = self.make()
        start = sampler.worker.start
        interrupt = KeyboardInterrupt('Synthetic Thread.start handoff Stop')
        def partial_start():
            start()
            raise interrupt
        with patch.object(sampler.worker, 'start', side_effect=partial_start):
            with self.assertRaises(KeyboardInterrupt) as caught:
                sampler.start()
        self.assertIs(caught.exception, interrupt)
        self.assertTrue(sampler.done.is_set())
        self.assertFalse(sampler.worker.is_alive())
        self.assertTrue(self.evidence['family_quiescent'])
        self.start.assert_not_called()

    def test_late_thread_after_start_interrupt_cannot_touch_released_private_paths(self):
        sampler = self.make()
        interrupt = KeyboardInterrupt('Synthetic pre-bootstrap handoff Stop')
        def interrupted_start():
            raise interrupt
        sampler.worker = SimpleNamespace(ident=None, start=interrupted_start)
        with self.assertRaises(KeyboardInterrupt):
            sampler.start()
        sampler.directory.rmdir()
        self.private.rmdir()
        with patch.object(self.nvda, 'poll', side_effect=AssertionError('Released NVDA must not be inspected')):
            sampler._run()
        self.start.assert_not_called()
        self.assertTrue(sampler.done.is_set())
        self.assertTrue(self.evidence['family_quiescent'])

    def test_expired_before_worker_launch_never_starts_child(self):
        now = [0.0]
        with patch.object(subject.time, 'monotonic', side_effect=lambda: now[0]):
            sampler = self.make()
            now[0] = 16.0
            sampler.start().collect()
        self.start.assert_not_called()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('expired before', self.evidence['error'])

    def test_launch_time_does_not_reset_absolute_deadline(self):
        now = [0.0]
        def delayed(argv, **kwargs):
            process = self.launch(argv, **kwargs)
            now[0] = 16.01
            return process
        self.start.side_effect = delayed
        with patch.object(subject.time, 'monotonic', side_effect=lambda: now[0]):
            self.execute()
        self.assertIn('16-second', self.evidence['error'])
        self.assertTrue(self.child.closed)
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_hung_child_is_stopped_at_original_deadline_without_foreground_poll(self):
        now = [0.0]
        self.child.returncode = None
        with patch.object(subject.time, 'monotonic', side_effect=lambda: now[0]):
            sampler = self.make()
            sampler.cancel = AdvancingStop(now)
            sampler.start()
            self.assertTrue(sampler.done.wait(2))
            sampler.collect()
        self.assertGreaterEqual(now[0], 16)
        self.assertLess(now[0], 16.1)
        self.assertTrue(self.child.closed)
        self.assertIn('16-second', self.evidence['error'])
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_owned_nvda_death_invalidates_diagnostic_and_settles_child(self):
        def dead(argv, **kwargs):
            child = self.launch(argv, **kwargs)
            self.nvda.returncode = 7
            return child
        self.start.side_effect = dead
        self.execute()
        self.assertIn('NVDA process ended', self.evidence['error'])
        self.assertTrue(self.child.closed)

    def test_owned_pid_change_is_rejected(self):
        def changed(argv, **kwargs):
            child = self.launch(argv, **kwargs)
            self.nvda.pid = 999
            return child
        self.start.side_effect = changed
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.assertTrue(self.child.closed)

    def test_nonzero_sidecar_retains_failure_payload_without_audio_acceptance(self):
        self.child.returncode = 1
        self.payload_changes.update(status='FAIL', error='Native diagnostic failed')
        self.execute()
        self.assertEqual(self.evidence['returncode'], 1)
        self.assertEqual(self.evidence['sampler_status'], 'FAIL')
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.assertTrue((self.output / 'audio-session-samples.json').is_file())
        self.assertEqual(self.evidence['audio_acceptance'], 'NOT_ESTABLISHED')

    def test_missing_output_is_explicit_diagnostic_failure(self):
        self.start.side_effect = lambda *a, **k: self.child
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('FileNotFoundError', self.evidence['collection_error'])
        self.assertTrue(self.child.closed)

    def test_wrong_payload_pid_is_rejected(self):
        self.payload_changes['nvda_pid'] = 999
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('owned PID', self.evidence['collection_error'])

    def test_wrong_payload_endpoint_is_rejected(self):
        self.payload_changes['selected_endpoint_id'] = 'another endpoint'
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_wrong_observer_process_is_rejected(self):
        self.payload_changes['observer_pid'] = 999
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_wrong_source_helper_hash_is_rejected(self):
        self.payload_changes['source_script_sha256'] = '0' * 64
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_mutated_routing_flag_is_rejected(self):
        self.payload_changes['routing_changed'] = True
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_changed_admitted_source_is_rejected_before_collection(self):
        sampler = self.make().start()
        self.assertTrue(sampler.done.wait(2))
        actual = subject._regular_bytes
        def modified(path, maximum):
            raw = actual(path, maximum)
            return raw + b'\n' if path == subject.ROOT / subject.SOURCES[0] else raw
        with patch.object(subject, '_regular_bytes', side_effect=modified):
            sampler.collect()
        self.assertIn('helper changed', self.evidence['collection_error'])
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_oversized_payload_is_rejected_without_retaining_it(self):
        def large(argv, **kwargs):
            self.sampler.output.write_bytes(b'X' * (subject.MAX_REPORT_BYTES + 1))
            return self.child
        self.start.side_effect = large
        self.execute()
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.assertFalse((self.output / 'audio-session-samples.json').exists())

    def test_existing_retained_file_is_never_overwritten(self):
        existing = self.output / 'audio-session-samples.json'
        existing.write_bytes(b'earlier evidence')
        self.execute()
        self.assertEqual(existing.read_bytes(), b'earlier evidence')
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')

    def test_repeated_collection_does_not_rewrite_or_restop(self):
        result = self.execute()
        self.assertIs(self.sampler.collect(), result)
        self.stop.assert_called_once_with(self.child)
        self.assertEqual(result['status'], 'OBSERVED')

    def test_existing_private_directory_is_not_reused(self):
        (self.private / 'audio-session-sampler').mkdir()
        with self.assertRaises(FileExistsError):
            self.make()
        self.start.assert_not_called()

    def test_default_endpoint_is_rejected_before_launch(self):
        with self.assertRaisesRegex(ValueError, 'exact admitted'):
            subject.AudioSessionSampler(self.nvda, 'default', self.private, self.output, self.evidence)
        self.start.assert_not_called()

    def test_dead_nvda_is_rejected_before_launch(self):
        self.nvda.returncode = 0
        with self.assertRaisesRegex(ValueError, 'live owned'):
            self.make()
        self.start.assert_not_called()

    def test_no_endpoint_reports_not_run_without_child(self):
        self.assertIsNone(subject.start_audio_sampler(self.nvda, None, self.private, self.output, self.report))
        self.assertEqual(self.report['audio_session_sampler']['status'], 'NOT_RUN')
        self.assertEqual(self.report['status'], 'FAIL')
        self.start.assert_not_called()

    def test_launch_failure_is_separate_and_has_no_unowned_child(self):
        self.start.side_effect = OSError('Synthetic launch refusal')
        self.execute()
        self.assertIn('Synthetic launch refusal', self.evidence['error'])
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.stop.assert_not_called()

    def test_cleanup_interrupt_survives_ordinary_primary_after_retained_cleanup(self):
        self.child.returncode = None
        interrupt = KeyboardInterrupt('Synthetic owned cleanup Stop')
        def cleanup(process):
            if not process.closed:
                process.closed = True
                raise interrupt
            return True
        self.stop.side_effect = cleanup
        now = [0.0]
        with patch.object(subject.time, 'monotonic', side_effect=lambda: now[0]):
            sampler = self.make()
            sampler.cancel = AdvancingStop(now)
            sampler.start()
            with self.assertRaises(KeyboardInterrupt) as caught:
                sampler.collect()
        self.assertIs(caught.exception, interrupt)
        self.assertIn('16-second', self.evidence['error'])
        self.assertTrue(self.evidence['family_quiescent'])
        self.assertGreaterEqual(self.stop.call_count, 2)

    def test_unconfirmed_cleanup_is_retained_and_retried_before_collection(self):
        calls = []
        def cleanup(process):
            calls.append(process)
            if len(calls) == 1:
                return False
            return self.settle(process)
        self.stop.side_effect = cleanup
        self.execute()
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(self.child.closed)
        self.assertTrue(self.evidence['family_quiescent'])
        self.assertEqual(self.evidence['status'], 'DIAGNOSTIC_ERROR')
        self.assertIn('not confirmed', self.evidence['cleanup_error'])

    def test_retained_cleanup_cannot_lose_family_at_second_thread_start_boundary(self):
        attempted, allow_cleanup, settled = threading.Event(), threading.Event(), threading.Event()
        original_start = threading.Thread.start
        interrupt = KeyboardInterrupt('Synthetic retained-cleanup Thread.start handoff Stop')
        secondary_starts, worker_errors = [], []
        def interrupted_secondary_start(thread):
            value = original_start(thread)
            if thread.name == 'audio-cleanup':
                secondary_starts.append(thread.name)
                raise interrupt
            return value
        def settle_after_release(process):
            attempted.set()
            if not allow_cleanup.is_set():
                return False
            result = self.settle(process)
            settled.set()
            return result
        self.stop.side_effect = settle_after_release
        with patch.object(threading.Thread, 'start', interrupted_secondary_start), \
             patch.object(threading, 'excepthook', lambda args: worker_errors.append(args.exc_value)):
            sampler = self.make().start()
            try:
                self.assertTrue(attempted.wait(2))
                self.assertFalse(sampler.done.wait(.05), 'Collection cannot outlive an unsettled family.')
                self.assertFalse(self.child.closed)
            finally:
                allow_cleanup.set()
                self.assertTrue(settled.wait(2))
                result = sampler.collect()
        self.assertTrue(result['family_quiescent'])
        self.assertTrue(self.child.closed)
        self.assertEqual(secondary_starts, [])
        self.assertEqual(worker_errors, [])
        self.assertEqual(result['audio_acceptance'], 'NOT_ESTABLISHED')

    def test_reader_collects_before_original_nvda_shutdown(self):
        order = []
        sampler = SimpleNamespace(collect=lambda: order.append('collect'))
        with patch.object(reader, 'shutdown_owned_nvda', side_effect=lambda *a: order.append('shutdown')), \
             patch('carr_library.audio.capture_process.stop_owned_process', side_effect=lambda p: order.append('stop')):
            reader.finish_owned_reader(self.nvda, object(), self.root / 'absent', {'checks': []},
                                       self.output, {}, sampler=sampler)
        self.assertEqual(order, ['collect', 'shutdown', 'stop'])

    def test_reader_sampler_interrupt_cannot_skip_nvda_shutdown_or_hide_in_primary(self):
        order = []
        interrupt = KeyboardInterrupt('Synthetic sampler Stop')
        def collect():
            order.append('collect')
            raise interrupt
        sampler = SimpleNamespace(collect=collect)
        with patch.object(reader, 'shutdown_owned_nvda', side_effect=lambda *a: order.append('shutdown')), \
             patch('carr_library.audio.capture_process.stop_owned_process', side_effect=lambda p: order.append('stop')):
            with self.assertRaises(KeyboardInterrupt) as caught:
                reader.finish_owned_reader(self.nvda, object(), self.root / 'absent', {'checks': []},
                    self.output, {}, primary=ValueError('Original native failure'), sampler=sampler)
        self.assertIs(caught.exception, interrupt)
        self.assertEqual(order, ['collect', 'shutdown', 'stop'])


if __name__ == '__main__':
    unittest.main()
