"""Boundaries for owned virtual gain and passive native session observations.

These synthetic native-call fixtures do not establish Windows or audio PASS.
"""
import importlib.util
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


capture = load('owned_gain_capture_contract', 'windows_wasapi_capture.py')
gain = load('owned_gain_preparation_contract', 'prepare_owned_audio_gain.py')
core = load('owned_gain_existing_capture_fixtures', '../tests/ui/test_windows_wasapi_capture.py')


class NativeFixture(capture._NativeWasapi):
    def __init__(self):
        super().__init__('explicit-owned-endpoint')
        self.calls = []
        self.values = {'IAudioEndpointVolume.GetChannelCount': 2,
            'IAudioEndpointVolume.GetMasterVolumeLevelScalar': .25,
            'IAudioEndpointVolume.GetMute': 1,
            'IAudioEndpointVolume.GetChannelVolumeLevelScalar': .25,
            'IAudioSessionEnumerator.GetCount': 1,
            'IAudioSessionControl.GetState': 1,
            'IAudioSessionControl2.GetProcessId': 4321,
            'ISimpleAudioVolume.GetMasterVolume': .75,
            'ISimpleAudioVolume.GetMute': 0}
        self.process_status = 0

    def _interface(self, pointer, slot, types, args, operation):
        self.calls.append((operation, slot, args, ()))
        return operation

    def _call(self, pointer, slot, types, args, operation, allowed=(0,)):
        self.calls.append((operation, slot, args, allowed))
        if operation in self.values:
            args[-1]._obj.value = self.values[operation]
        return self.process_status if operation == 'IAudioSessionControl2.GetProcessId' else 0

    def _id(self):
        return self.endpoint_id

    def snapshot(self):
        return dict(endpoint_id=self.endpoint_id, state=1, flow=0)


ENDPOINT = dict(endpoint_id='explicit-owned-endpoint', adapter_device_id='owned-adapter-device',
                adapter_instance_id='ROOT\\MEDIA\\0000', state=1, data_flow='eRender',
                connector_count=1, form_factor=1)


class PreparationFixture:
    def __init__(self):
        self.events = []
        self.after = dict(endpoint_id=ENDPOINT['endpoint_id'], volume=1.0, muted=False)
        self.count = 0

    def __enter__(self):
        self.events.append('open')
        return self

    def __exit__(self, *args):
        self.events.append('close')

    def render_levels(self):
        self.count += 1
        return dict(self.after) if self.count > 1 else dict(
            endpoint_id=ENDPOINT['endpoint_id'], volume=0.0, muted=True)

    def prepare_owned_endpoint_gain(self):
        self.events.append('prepare-owned-gain')


class OwnedGainTests(unittest.TestCase):
    def adapters(self, fixture, rows=None):
        endpoints = SimpleNamespace(observe_endpoints=Mock(return_value=[dict(ENDPOINT)] if rows is None else rows),
            select_endpoint=Mock(return_value=ENDPOINT['endpoint_id']))
        return endpoints, SimpleNamespace(_NativeWasapi=Mock(return_value=fixture))

    def test_native_levels_keep_real_values_and_never_set_session_gain(self):
        native = NativeFixture()
        row = native.render_levels()
        self.assertEqual(row, dict(endpoint_id=ENDPOINT['endpoint_id'], volume=.25, muted=True,
            channels=[.25, .25], sessions=[dict(pid=4321, single_process=True,
                process_status=0, state=1, volume=.75, muted=False)]))
        self.assertFalse(any('.Set' in op for op, *_ in native.calls))
        slots = {op: slot for op, slot, *_ in native.calls}
        self.assertEqual(slots['IAudioSessionControl2.GetProcessId'], 14)
        self.assertEqual(slots['IAudioSessionManager2.GetSessionEnumerator'], 5)
        self.assertEqual(slots['IAudioEndpointVolume.GetMasterVolumeLevelScalar'], 9)
        self.assertEqual(slots['IAudioEndpointVolume.GetMute'], 15)

    def test_cross_process_success_is_recorded_without_sole_pid_attribution(self):
        native = NativeFixture()
        native.process_status = capture.NO_SINGLE_PROCESS
        row = native.render_levels()['sessions'][0]
        self.assertFalse(row['single_process'])
        self.assertEqual(row['process_status'], 0x0889000D)
        call = next(row for row in native.calls if row[0] == 'IAudioSessionControl2.GetProcessId')
        self.assertEqual(call[3], (0, capture.NO_SINGLE_PROCESS))

    def test_native_volume_and_session_bounds_reject_invalid_values(self):
        for field, value in (
            ('IAudioEndpointVolume.GetChannelCount', 0),
            ('IAudioEndpointVolume.GetChannelCount', 33),
            ('IAudioEndpointVolume.GetMasterVolumeLevelScalar', float('nan')),
            ('IAudioEndpointVolume.GetMasterVolumeLevelScalar', 1.1),
            ('IAudioEndpointVolume.GetMute', 2),
            ('IAudioEndpointVolume.GetChannelVolumeLevelScalar', -.1),
            ('IAudioSessionEnumerator.GetCount', -1),
            ('IAudioSessionEnumerator.GetCount', 65),
            ('IAudioSessionControl.GetState', 3),
            ('ISimpleAudioVolume.GetMasterVolume', float('inf')),
            ('ISimpleAudioVolume.GetMute', -1)):
            with self.subTest(field=field, value=value), self.assertRaises(capture.CaptureError):
                native = NativeFixture()
                native.values[field] = value
                native.render_levels()

    def test_gain_sets_only_the_current_endpoint_master_and_mute(self):
        native = NativeFixture()
        native.prepare_owned_endpoint_gain()
        writes = [row for row in native.calls if '.Set' in row[0]]
        self.assertEqual([(row[0], row[1], row[2]) for row in writes], [
            ('IAudioEndpointVolume.SetMasterVolumeLevelScalar', 7, (1.0, None)),
            ('IAudioEndpointVolume.SetMute', 14, (0, None))])
        self.assertTrue(all(row[3] == (0, 1) for row in writes))

    def test_gain_refuses_an_active_capture_or_changed_endpoint_before_write(self):
        for change in ('started', 'different', 'inactive', 'capture'):
            native = NativeFixture()
            if change == 'started':
                native.started = True
            else:
                row = native.snapshot()
                row.update({'different': {'endpoint_id': 'other'}, 'inactive': {'state': 2},
                            'capture': {'flow': 1}}[change])
                native.snapshot = Mock(return_value=row)
            with self.subTest(change=change), self.assertRaises(capture.CaptureError):
                native.prepare_owned_endpoint_gain()
            self.assertFalse(any('.Set' in op for op, *_ in native.calls))

    def test_preparation_preserves_before_after_and_requires_owned_cleanup(self):
        fixture = PreparationFixture()
        endpoints, native = self.adapters(fixture)
        result = gain.prepare(ENDPOINT, endpoints=endpoints, capture=native)
        self.assertEqual(fixture.events, ['open', 'prepare-owned-gain', 'close'])
        self.assertEqual(endpoints.observe_endpoints.call_count, 2)
        native._NativeWasapi.assert_called_once_with(ENDPOINT['endpoint_id'])
        self.assertTrue(result['before']['muted'])
        self.assertFalse(result['after']['muted'])
        self.assertEqual(result['non_silent_acceptance'], 'NOT_RUN')
        self.assertFalse(result['default_routing_changed'])
        self.assertFalse(result['session_gain_changed'])

    def test_foreign_topology_is_refused_before_any_native_gain_operation(self):
        fixture = PreparationFixture()
        endpoints, native = self.adapters(fixture, [{**ENDPOINT, 'adapter_instance_id': 'foreign'}])
        with self.assertRaisesRegex(RuntimeError, 'topology changed'):
            gain.prepare(ENDPOINT, endpoints=endpoints, capture=native)
        native._NativeWasapi.assert_not_called()
        self.assertEqual(fixture.events, [])

    def test_failed_or_retargeted_gain_readback_cannot_claim_prepared(self):
        for field, value in (('volume', 0), ('muted', True), ('endpoint_id', 'other')):
            fixture = PreparationFixture()
            fixture.after[field] = value
            endpoints, native = self.adapters(fixture)
            with self.subTest(field=field), self.assertRaisesRegex(RuntimeError, 'audible gain'):
                gain.prepare(ENDPOINT, endpoints=endpoints, capture=native)
            self.assertEqual(fixture.events[-1], 'close')

    def test_changed_topology_after_mutation_cannot_claim_prepared(self):
        fixture = PreparationFixture()
        endpoints, native = self.adapters(fixture)
        endpoints.observe_endpoints.side_effect = [[dict(ENDPOINT)], [{**ENDPOINT, 'state': 2}]]
        with self.assertRaisesRegex(RuntimeError, 'topology changed'):
            gain.prepare(ENDPOINT, endpoints=endpoints, capture=native)
        self.assertEqual(fixture.events[-1], 'close')

    def test_previous_or_foreign_adapters_are_rejected_before_source_helpers(self):
        audio = dict(schema=2, preparation='ordinary_signed_vbcable_pack46_win10_x64',
                     status='PASS', initial_state='ABSENT', installation_started=True,
                     run_id='123', run_attempt='1')
        for field, value in (('schema', 1), ('preparation', 'other'), ('status', 'FAIL'),
                             ('initial_state', 'PRESENT'), ('installation_started', 1),
                             ('run_id', 'other'), ('run_attempt', '2')):
            with self.subTest(field=field), patch.object(gain, 'load') as loader, \
                 self.assertRaisesRegex(RuntimeError, 'newly installed owned'):
                gain.admit_owned_endpoint({**audio, field: value}, {},
                    runner_temp=Path('/unused'), run_id='123', run_attempt='1')
            loader.assert_not_called()

    def test_complete_real_signed_shape_validator_admits_the_owned_preparation(self):
        fixtures = load('owned_gain_signed_receipt_fixtures',
                        '../tests/ui/test_nvda_acceptance_evidence.py')
        receipt = fixtures.VbCablePinTests().receipt()
        endpoint = dict(receipt['render_capture']['endpoint'], form_factor=1)
        observation = dict(status='PASS', kind='carr-render-endpoint-inventory',
            actual_native='MMDEVICE_TOPOLOGY_OBSERVED', observation_passes=2,
            requested_form_factor=1, selected_endpoint=endpoint, endpoints=[endpoint],
            requested_adapter_instance_id=endpoint['adapter_instance_id'])
        # Only the Windows filesystem-presence seam is synthetic. Both real
        # complete signed-audio and exact render-receipt validators execute.
        class ExistingWindowsDirectory(PureWindowsPath):
            def resolve(self, strict=False):
                return self
            def is_dir(self):
                return True
        def filesystem_path(value):
            return ExistingWindowsDirectory(value) if str(value).startswith('C:') else Path(value)
        with patch.object(gain, 'Path', side_effect=filesystem_path):
            result = gain.admit_owned_endpoint(receipt['audio_endpoint'], observation,
                runner_temp=ExistingWindowsDirectory(r'C:\runner\temp'),
                run_id=receipt['run_id'], run_attempt=receipt['run_attempt'])
        self.assertEqual(result, endpoint)

    def test_non_hosted_use_is_refused_before_git_or_native_access(self):
        with patch.dict(gain.os.environ, {'GITHUB_ACTIONS': 'false'}), \
             patch.object(gain.subprocess, 'check_output') as git, \
             self.assertRaisesRegex(RuntimeError, 'disposable hosted Windows'):
            gain.admit_source('1' * 40)
        git.assert_not_called()

    def test_zero_pcm_still_fails_with_good_gain_and_observed_sessions(self):
        fixtures = core.WasapiContracts()
        fixtures.setUp()
        self.addCleanup(fixtures.doCleanups)
        backend = core.Backend(core.capture.MixFormat.parse(core.pcm()),
            [core.sample_packet(raw=b'\0' * 4)])
        backend.render_levels = Mock(return_value=dict(volume=1.0, muted=False, sessions=[]))
        with self.assertRaises(core.capture.CaptureError) as caught:
            fixtures.run_core(backend)
        self.assertIn('no non-silent', str(caught.exception))
        self.assertEqual(caught.exception.evidence['render_levels_before']['volume'], 1.0)
        self.assertEqual(caught.exception.evidence['render_levels_after']['volume'], 1.0)
        self.assertEqual(caught.exception.evidence['nonzero_samples'], 0)


if __name__ == '__main__':
    unittest.main()
