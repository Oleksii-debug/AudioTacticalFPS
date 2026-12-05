"""Bounded calibration stays separate from actual native NVDA acceptance."""
import copy
import ctypes
import hashlib
import importlib.util
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


diagnostic = load('owned_render_diagnostic_fixture', 'diagnose_owned_render_signal.py')
capture = load('owned_render_diagnostic_capture', 'windows_wasapi_capture.py')
FORMAT = SimpleNamespace(kind='float', bits=32, valid_bits=32,
                         channels=2, sample_rate=48000, block_align=8)
ENDPOINT = {'endpoint_id': 'exact-new-owned-render'}
COMMIT = '4' * 40


def reports():
    rows = {}
    for pid, name in enumerate(('source', 'research-en', 'research-uk'), 123):
        rows[name] = dict(status='FAIL', source_commit=COMMIT, mode='source',
            selected_render_endpoint=dict(ENDPOINT),
            nvda_shutdown=dict(status='PASS', forced_termination=False, owned_pid=pid, exit_code=0))
        rows[name]['nvda_startup' if name == 'source' else 'nvda'] = {
            'nvda_pid' if name == 'source' else 'pid': pid}
    return rows


class RenderFixture(diagnostic.backend_type(capture)):
    def __init__(self):
        super().__init__('exact-new-owned-render')
        self.format = FORMAT
        self.renderer, self.render = 'client', 'render'
        self.render_frames, self.padding = 960, 0
        self.buffer = ctypes.create_string_buffer(960 * 8)
        self.calls = []
        self.null_buffer = self.release_failure = self.stop_failure = False

    def _call(self, pointer, slot, types, args, operation, allowed=(0,)):
        self.calls.append((operation, slot, args))
        if operation == 'IAudioClient.GetCurrentPadding(calibration)':
            args[0]._obj.value = self.padding
        elif operation == 'IAudioRenderClient.GetBuffer(calibration)':
            args[1]._obj.value = None if self.null_buffer else ctypes.addressof(self.buffer)
        elif operation == 'IAudioRenderClient.ReleaseBuffer(calibration)' and self.release_failure:
            raise RuntimeError('release failed')
        elif operation == 'IAudioClient.Stop(calibration render)' and self.stop_failure:
            raise RuntimeError('render stop failed')
        return 0


class OwnedRenderDiagnosticTests(unittest.TestCase):
    def test_waveform_is_bounded_stereo_signal_with_continuous_chunk_phase(self):
        whole = diagnostic.tone(FORMAT, 0, 72000)
        chunks = b''.join(diagnostic.tone(FORMAT, start, 960) for start in range(0, 72000, 960))
        self.assertEqual(whole, chunks)
        self.assertEqual(len(whole), 576000)
        values = list(struct.iter_unpack('<ff', whole))
        self.assertTrue(all(left == right for left, right in values))
        self.assertAlmostEqual(max(abs(left) for left, _ in values), .125, places=6)
        self.assertGreater(sum(left != 0 for left, _ in values), 71000)

    def test_waveform_refuses_other_formats_and_excess_duration(self):
        for field, value in (('kind', 'pcm'), ('bits', 64), ('valid_bits', 24),
                             ('channels', 1), ('sample_rate', 44100), ('block_align', 4)):
            fmt = copy.copy(FORMAT)
            setattr(fmt, field, value)
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                diagnostic.tone(fmt, 0, 1)
        for start, count in ((-1, 1), (0, 0), (0, 72001), (71999, 2), (True, 1), (0, True)):
            with self.subTest(start=start, count=count), self.assertRaises(RuntimeError):
                diagnostic.tone(FORMAT, start, count)

    def test_failed_native_scenarios_remain_failed_when_admitting_later_diagnostic(self):
        rows = reports()
        before = copy.deepcopy(rows)
        self.assertEqual(diagnostic.admit_completed_speech(rows, COMMIT, ENDPOINT), [123, 124, 125])
        self.assertEqual(rows, before)
        self.assertTrue(all(row['status'] == 'FAIL' for row in rows.values()))

    def test_incomplete_foreign_or_unsettled_speech_is_rejected(self):
        mutations = (
            lambda x: x.pop('source'),
            lambda x: x['source'].update(source_commit='5' * 40),
            lambda x: x['source'].update(mode='installed'),
            lambda x: x['research-en'].update(selected_render_endpoint={'endpoint_id': 'foreign'}),
            lambda x: x['source']['nvda_startup'].update(nvda_pid=True),
            lambda x: x['research-uk']['nvda_shutdown'].update(owned_pid=999),
            lambda x: x['source']['nvda_shutdown'].update(status='FAIL'),
            lambda x: x['source']['nvda_shutdown'].update(forced_termination=True),
            lambda x: x['source']['nvda_shutdown'].update(exit_code=1),
            lambda x: x['source']['nvda_shutdown'].update(exit_code=False))
        for mutate in mutations:
            rows = reports()
            mutate(rows)
            with self.subTest(mutation=mutate), self.assertRaises(RuntimeError):
                diagnostic.admit_completed_speech(rows, COMMIT, ENDPOINT)

    def test_native_render_copies_exact_stereo_bytes_and_commits_only_released_frames(self):
        backend = RenderFixture()
        backend.pump()
        payload = diagnostic.tone(FORMAT, 0, 960)
        self.assertEqual(backend.buffer.raw, payload)
        self.assertEqual(backend.sent_frames, 960)
        self.assertEqual(backend.sent_digest.hexdigest(), hashlib.sha256(payload).hexdigest())
        self.assertEqual([(op, slot) for op, slot, _ in backend.calls], [
            ('IAudioClient.GetCurrentPadding(calibration)', 6),
            ('IAudioRenderClient.GetBuffer(calibration)', 3),
            ('IAudioRenderClient.ReleaseBuffer(calibration)', 4)])
        self.assertEqual(backend.calls[-1][2], (960, 0))

    def test_final_partial_buffer_never_exceeds_bounded_tone(self):
        backend = RenderFixture()
        backend.sent_frames = 71900
        backend.pump()
        self.assertEqual(backend.sent_frames, 72000)
        self.assertEqual(backend.calls[-1][2], (100, 0))
        before = list(backend.calls)
        backend.pump()
        self.assertEqual(backend.calls, before)

    def test_full_or_invalid_padding_never_acquires_a_render_buffer(self):
        backend = RenderFixture()
        backend.padding = 960
        backend.pump()
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(backend.sent_frames, 0)
        backend.padding = 961
        with self.assertRaisesRegex(RuntimeError, 'padding'):
            backend.pump()
        self.assertEqual(len(backend.calls), 2)

    def test_null_native_buffer_is_released_without_claiming_written_samples(self):
        backend = RenderFixture()
        backend.null_buffer = True
        with self.assertRaisesRegex(RuntimeError, 'null'):
            backend.pump()
        self.assertEqual(backend.calls[-1][2], (0, 0))
        self.assertEqual(backend.sent_frames, 0)

    def test_failed_release_never_claims_written_frames_and_preserves_primary_error(self):
        backend = RenderFixture()
        backend.release_failure = True
        with self.assertRaisesRegex(RuntimeError, 'release failed'):
            backend.pump()
        self.assertEqual(backend.sent_frames, 0)
        backend.null_buffer = True
        with self.assertRaisesRegex(RuntimeError, 'null') as raised:
            backend.pump()
        self.assertIn('release failed', raised.exception.__notes__[0])

    def test_render_stop_failure_still_releases_owned_capture_resources(self):
        backend = RenderFixture()
        backend.render_started = backend.stop_failure = True
        with patch.object(capture._NativeWasapi, 'close') as close:
            with self.assertRaisesRegex(RuntimeError, 'render stop failed'):
                backend.close()
            close.assert_called_once_with()
        self.assertFalse(backend.render_started)

    def test_native_pid_observation_never_terminates_and_keeps_primary_refusal(self):
        for handle, error, wait, closed, expected in (
                (0, 87, 0, 1, None), (0, 5, 0, 1, 'proven absent'),
                (17, 0, 0, 1, None), (17, 0, 258, 1, 'still live'),
                (17, 0, 0, 0, 'did not close'), (17, 0, 258, 0, 'still live')):
            kernel = SimpleNamespace(OpenProcess=Mock(return_value=handle),
                WaitForSingleObject=Mock(return_value=wait), CloseHandle=Mock(return_value=closed))
            with self.subTest(handle=handle, error=error, wait=wait, closed=closed), \
                    patch.object(diagnostic.ctypes, 'WinDLL', return_value=kernel, create=True), \
                    patch.object(diagnostic.ctypes, 'set_last_error', create=True), \
                    patch.object(diagnostic.ctypes, 'get_last_error', return_value=error, create=True):
                if expected is None:
                    diagnostic.require_exited([123])
                else:
                    with self.assertRaisesRegex(RuntimeError, expected) as raised:
                        diagnostic.require_exited([123])
                    if handle and wait and not closed:
                        self.assertIn('did not close', raised.exception.__notes__[0])
                kernel.OpenProcess.assert_called_once_with(0x00100000, 0, 123)
                if handle:
                    kernel.WaitForSingleObject.assert_called_once_with(17, 0)
                    kernel.CloseHandle.assert_called_once_with(17)
                else:
                    kernel.WaitForSingleObject.assert_not_called()
                    kernel.CloseHandle.assert_not_called()


if __name__ == '__main__':
    unittest.main()
