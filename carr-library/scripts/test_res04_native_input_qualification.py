"""Portable verifier contracts; actual device execution remains separate."""
from array import array
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import qualify_res04_native_input as probe
from carr_library.audio.recording import RecordingDevice
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


def input_fixture(backend='dshow'):
    alternative = '@device_cm_identity' if backend == 'dshow' else 'opaque-input-interface'
    identity = sha256((('winmm:' if backend == 'winmm' else '') + alternative).encode()).hexdigest()
    device = RecordingDevice(identity, 'Display name only', alternative, backend)
    endpoint = dict(endpoint_id='opaque-capture-endpoint', adapter_device_id='opaque-adapter-device',
                    adapter_instance_id='OWNED\\INSTANCE', data_flow='eCapture', state=1, connector_count=1)
    inputs = [dict(index=0, interface='opaque-input-interface', name='Display name only',
                   endpoint_id='opaque-capture-endpoint')]
    monikers = [dict(alternative='@device_cm_identity', wave_in_id=0,
                     moniker='@device:cm:identity', property_hresult=0)]
    return [device], [endpoint], inputs, monikers, 'OWNED\\INSTANCE'


class BindingContracts(unittest.TestCase):
    def test_directshow_exact_moniker_wavein_zero_and_topology(self):
        fixture = input_fixture()
        selected, binding = probe.select_input(*fixture)
        self.assertEqual(selected, fixture[0][0])
        self.assertEqual(binding['wave_input']['index'], 0)
        self.assertEqual(binding['capture_endpoint'], fixture[1][0])
        self.assertEqual(binding['matched_moniker'], fixture[3][0])

    def test_real_winmm_alternative_binds_without_display_name(self):
        fixture = input_fixture('winmm')
        fixture[2][0]['name'] = 'Different harmless display name'
        selected, binding = probe.select_input(*fixture)
        self.assertEqual(selected.backend, 'winmm')
        self.assertIsNone(binding['matched_moniker'])

    def test_same_display_name_cannot_authorize_foreign_moniker(self):
        fixture = input_fixture()
        fixture[3][0]['alternative'] = '@device_foreign'
        with self.assertRaisesRegex(AssertionError, 'RecordingService'):
            probe.select_input(*fixture)

    def test_missing_wavein_property_cannot_guess_index(self):
        fixture = input_fixture()
        fixture[3][0]['wave_in_id'] = None
        with self.assertRaisesRegex(AssertionError, 'RecordingService'):
            probe.select_input(*fixture)

    def test_foreign_adapter_and_displaced_wavein_endpoint_rejected(self):
        for changed in ('adapter', 'wave_endpoint'):
            with self.subTest(changed=changed):
                fixture = input_fixture()
                if changed == 'adapter':
                    fixture[1][0]['adapter_instance_id'] = 'OTHER\\INSTANCE'
                else:
                    fixture[2][0]['endpoint_id'] = 'foreign-endpoint'
                with self.assertRaises(AssertionError):
                    probe.select_input(*fixture)

    def test_ambiguous_owned_capture_or_wavein_cannot_choose_first(self):
        for changed in ('capture', 'wave'):
            with self.subTest(changed=changed):
                fixture = input_fixture()
                if changed == 'capture':
                    fixture[1].append(dict(fixture[1][0]))
                else:
                    fixture[2].append(dict(fixture[2][0]))
                with self.assertRaises(AssertionError):
                    probe.select_input(*fixture)

    def test_variants_match_native_x64_storage(self):
        self.assertEqual(probe.C.sizeof(probe._Variant), 24)
        self.assertEqual(probe._Variant.value.offset, 8)
        value = probe._Variant()
        value.vt = 3
        value.value.integer = 0
        self.assertEqual((value.vt, value.value.integer), (3, 0))


class EvidenceContracts(unittest.TestCase):
    def test_late_ready_state_does_not_extend_fixed_deadline(self):
        with patch.object(probe, 'monotonic', side_effect=(0, 0, 10)):
            with self.assertRaisesRegex(AssertionError, 'after its deadline'):
                probe.wait_for(lambda: True, timeout=10)

    def test_all_postflights_run_and_primary_failure_is_retained(self):
        primary = ValueError('original failure')
        observed, report = [], {}
        def failure(name):
            observed.append(name)
            raise RuntimeError(name + ' failure')
        def source():
            observed.append('source')
            return 'UNCHANGED'
        probe.cleanup_steps((('player', lambda: failure('player')),
                             ('resources', lambda: failure('resources')), ('source', source)),
                            report, primary=primary)
        self.assertEqual(observed, ['player', 'resources', 'source'])
        self.assertEqual(len(report['errors']), 2)
        self.assertEqual(report['source'], 'UNCHANGED')
        self.assertEqual(len(primary.__notes__), 2)
        self.assertEqual(str(primary), 'original failure')

    def test_cleanup_failure_cannot_turn_into_success_without_primary(self):
        observed, report = [], {}
        def failure():
            raise RuntimeError('unreleased device')
        with self.assertRaisesRegex(RuntimeError, 'cleanup/postflight failed'):
            probe.cleanup_steps((('owner', failure), ('next', lambda: observed.append('ran'))), report)
        self.assertEqual(observed, ['ran'])

    def test_changed_microphone_policy_retains_both_snapshots_and_strict_failure(self):
        before = [dict(hive='HKCU', path='owned-read-only-observation',
                       status='OBSERVED_READ_ONLY', values={})]
        after = deepcopy(before)
        after[0]['values']['Value'] = dict(value='Deny', kind=1)
        primary, report, later = ValueError('native input failed'), {}, []
        with patch.object(probe, 'permissions', return_value=after) as observe:
            probe.cleanup_steps((
                ('microphone_policy', lambda: probe.verify_microphone_policy(before, report)),
                ('later', lambda: later.append('checked'))), report, primary=primary)
        observe.assert_called_once_with()
        observed = report['microphone_policy']
        self.assertEqual(observed['before'], before)
        self.assertEqual(observed['observed'], after)
        self.assertEqual(observed['status'], 'CHANGED')
        self.assertEqual(observed['policy_changes'], 'NOT_RUN')
        self.assertEqual(observed['change_attribution'], 'NOT_ESTABLISHED')
        self.assertEqual(observed['changes'], [dict(hive='HKCU', path='owned-read-only-observation',
            field='values.Value', before=dict(present=False, value=None),
            after=dict(present=True, value=dict(value='Deny', kind=1)))])
        self.assertEqual(report['errors'][0]['step'], 'microphone_policy')
        self.assertEqual(later, ['checked'])
        self.assertEqual(str(primary), 'native input failed')
        self.assertIn('microphone_policy', primary.__notes__[0])
        self.assertEqual(before[0]['values'], {})
        with patch.object(probe, 'permissions', return_value=after):
            with self.assertRaisesRegex(RuntimeError, 'cleanup/postflight failed'):
                probe.cleanup_steps((('microphone_policy', lambda:
                    probe.verify_microphone_policy(before, report)),), report)

    def test_unchanged_microphone_policy_retains_empty_structural_diff(self):
        before = [dict(hive='HKLM', path='owned-read-only-observation',
                       status='OBSERVED_READ_ONLY', values={'Value':dict(value='Allow', kind=1)})]
        report = {}
        with patch.object(probe, 'permissions', return_value=deepcopy(before)):
            result = probe.verify_microphone_policy(before, report)
        self.assertIs(report['microphone_policy'], result)
        self.assertEqual(result['status'], 'UNCHANGED')
        self.assertEqual(result['changes'], [])
        self.assertEqual(result['before'], result['observed'])

    def test_join_hash_and_contiguous_ranges_are_independently_verified(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'recorded.wav'
            frames = probe.RATE * probe.SEGMENT_SECONDS
            block = b'\x11\x22' * frames
            with wave.open(str(path), 'wb') as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(probe.RATE)
                stream.writeframes(block * 2)
            record = dict(path=str(path), completion='stopped',
                          audio=dict(frames=frames * 2, sha256=probe.digest(path), size_bytes=path.stat().st_size),
                          segments=[
                              dict(start_frame=0, frames=frames, pcm_sha256=sha256(block).hexdigest(), ended_by='paused'),
                              dict(start_frame=frames, frames=frames, pcm_sha256=sha256(block).hexdigest(), ended_by='stopped')])
            self.assertEqual(probe.validate_take(record, tones_required=False)['status'], 'PASS')
            for changed in ('hash', 'range', 'history'):
                with self.subTest(changed=changed):
                    invalid = deepcopy(record)
                    if changed == 'hash':
                        invalid['segments'][1]['pcm_sha256'] = '0' * 64
                    elif changed == 'range':
                        invalid['segments'][1]['start_frame'] += 1
                    else:
                        invalid['segments'][1]['ended_by'] = 'paused'
                    with self.assertRaises(AssertionError):
                        probe.validate_take(invalid, tones_required=False)
            with self.assertRaisesRegex(AssertionError, 'two complete ordered'):
                probe.validate_take(record)


class ActualMixContracts(unittest.TestCase):
    def test_actual_ffmpeg_edit_two_foreground_stems_exports_and_reopen(self):
        binary = shutil.which('ffmpeg')
        self.assertIsNotNone(binary, 'Actual FFmpeg is required; this integration contract cannot skip.')
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.wav'
            probe.tones.write_source(source)
            library = root / 'library'
            library.mkdir()
            broker = ResourceBroker.for_app(library, limits=ResourceLimits(
                cpu_slots=2, memory_bytes=1024**3, disk_bytes=512 * 1024**2,
                min_free_disk_bytes=32 * 1024**2))
            result = probe.edit_and_mix(source, root / 'project', ffmpeg=binary, broker=broker)
            self.assertEqual(result['status'], 'PASS')
            self.assertEqual(result['measured_mix']['samples'], 480000)
            self.assertLessEqual(result['measured_mix']['maximum_pcm_error'], 1.0)
            self.assertTrue(result['original_unchanged'])
            self.assertTrue(result['retained_production_reopen'])
            missing = deepcopy(result['wav'])
            del missing['stem_labels'][next(iter(missing['stem_labels']))]
            with self.assertRaisesRegex(AssertionError, 'exactly two'):
                probe.verify_mix(missing)
            master = Path(result['wav']['output'])
            geometry, data = probe.pcm(master)
            changed = array('h', data)
            if sys.byteorder != 'little':
                changed.byteswap()
            index = next(index for index, value in enumerate(changed) if abs(value) > 100)
            changed[index] //= 2
            if sys.byteorder != 'little':
                changed.byteswap()
            with wave.open(str(master), 'wb') as stream:
                stream.setnchannels(geometry['channels'])
                stream.setsampwidth(geometry['sample_width'])
                stream.setframerate(geometry['sample_rate'])
                stream.writeframes(changed.tobytes())
            with self.assertRaisesRegex(AssertionError, 'measured sum'):
                probe.verify_mix(result['wav'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
