"""Portable refusal/ABI contracts and actual FFmpeg oracle for the D04 harness.

Synthetic COM and PCM in these source contracts never count as native input.
The production run has no injectable microphone, player or loopback backend.
"""
from __future__ import annotations

import argparse
from array import array
from contextlib import redirect_stdout
from copy import deepcopy
import ctypes as C
from hashlib import sha256
import json
import io
import os
from pathlib import Path
import shutil
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts'), str(ROOT)]
import qualify_res04_native_input as subject
import windows_capture_endpoints as inputs
import windows_nvda_player_smoke as tones
from carr_library.audio.recording import RecordingDevice
from carr_library.operations import ResourceBroker
from tests.ui.test_windows_render_endpoints import FakeMMDevice, _Function, FAILURE


def write_pcm(path, payload, channels=1):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, subject.RATE, 0, 'NONE', 'PCM'))
        stream.writeframes(payload)
    return path


def tone_payload(cycles=3):
    values = tones.synthetic_samples(cycles=cycles)
    if sys.byteorder != 'little':
        values.byteswap()
    return values.tobytes()


def binding_fixture(backend='dshow'):
    display = '@device:cm:{33D9A762-90C8-11D0-BD43-00A0C911CE86}\\wave:0'
    alternative = inputs.dshow_alternative(display) if backend == 'dshow' else 'opaque native input interface'
    identity = sha256((alternative if backend == 'dshow' else 'winmm:' + alternative).encode()).hexdigest()
    device = RecordingDevice(identity, 'Display name never grants authority', alternative, backend)
    observation = dict(observation_passes=2, cleanup='OWNED_RESOURCES_CLOSED',
        endpoints=[dict(endpoint_id='opaque capture endpoint', adapter_device_id='opaque topology node',
            adapter_instance_id='ROOT\\OWNED_AUDIO\\0000', data_flow='eCapture', state=1, connector_count=1, form_factor=4)],
        wavein=[dict(index=0, endpoint_id='opaque capture endpoint', interface='opaque native input interface')],
        monikers=[dict(display_name=display, alternative=inputs.dshow_alternative(display), hresult=0, wave_in_id=0)])
    return device, observation


class CaptureFake(FakeMMDevice):
    """The existing portable native-ABI substitute with explicit eCapture only."""
    def enumerate(self, this, flow, state, output):
        if flow != 1:
            return FAILURE
        return super().enumerate(this, 0, state, output)


def capture_owner(fake):
    fake.library.CreateBindCtx = _Function(lambda *args: FAILURE)
    winmm = SimpleNamespace(waveInGetNumDevs=_Function(lambda: 0), waveInMessage=_Function(lambda *args: FAILURE))
    automation = SimpleNamespace(VariantClear=_Function(lambda *args: 0))
    class TopologyOnly(inputs._CaptureNative):
        def snapshot(self, enumerator):
            return self.endpoints(enumerator)
    return TopologyOnly(fake.library, winmm, automation, clock=fake.clock)


class InputQualificationContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix='res04-source-contract-')
        self.root = Path(self.temporary.name)
        self.addCleanup(self.temporary.cleanup)

    def test_native_variant_abi_and_exact_ffmpeg_moniker_transformation(self):
        self.assertEqual((C.sizeof(inputs._Variant), inputs._Variant.value.offset), (24, 8))
        self.assertEqual((C.sizeof(inputs.GUID), C.sizeof(inputs.topology._PropertyKey)), (16, 20))
        self.assertEqual(inputs.dshow_alternative('@device:cm:opaque:value'), '@device_cm_opaque_value')
        for invalid in ('friendly device', '@device_cm_partial', '@device:bad\0identity'):
            with self.subTest(invalid=invalid), self.assertRaises(inputs.topology.InventoryError):
                inputs.dshow_alternative(invalid)

    def test_both_real_discovery_shapes_require_complete_native_chain(self):
        for backend in ('dshow', 'winmm'):
            with self.subTest(backend=backend):
                device, native = binding_fixture(backend)
                result = inputs.select_input((device,), native, 'ROOT\\OWNED_AUDIO\\0000')
                self.assertEqual(result['device']['id'], device.id)
                self.assertEqual(result['wavein']['index'], 0)
                self.assertEqual(result['endpoint'], native['endpoints'][0])

    def test_name_identity_and_partial_adapter_never_admit_capture(self):
        device, observation = binding_fixture()
        defects = [lambda row: row['endpoints'][0].update(adapter_instance_id='ROOT\\OWNED_AUDIO\\00001'),
                   lambda row: row['endpoints'][0].update(data_flow='eRender'),
                   lambda row: row['endpoints'][0].update(state=2),
                   lambda row: row['endpoints'][0].update(connector_count=2),
                   lambda row: row['monikers'][0].update(wave_in_id=1),
                   lambda row: row['monikers'][0].update(alternative=device.name),
                   lambda row: row['monikers'][0].update(hresult=0x80004005),
                   lambda row: row.update(observation_passes=1)]
        for mutate in defects:
            native = deepcopy(observation)
            mutate(native)
            with self.subTest(native=native), self.assertRaises(inputs.topology.InventoryError):
                inputs.select_input((device,), native, 'ROOT\\OWNED_AUDIO\\0000')

    def test_duplicate_native_rows_and_two_owned_inputs_are_refused(self):
        device, observation = binding_fixture()
        for field in ('wavein', 'monikers', 'endpoints'):
            native = deepcopy(observation)
            native[field].append(deepcopy(native[field][0]))
            with self.subTest(field=field), self.assertRaises(inputs.topology.InventoryError):
                inputs.select_input((device,), native, 'ROOT\\OWNED_AUDIO\\0000')
        other = RecordingDevice(sha256(b'winmm:opaque native input interface').hexdigest(),
                                device.name, 'opaque native input interface', 'winmm')
        with self.assertRaises(inputs.topology.InventoryError):
            inputs.select_input((device, other), observation, 'ROOT\\OWNED_AUDIO\\0000')

    def test_capture_topology_walker_performs_two_observations_and_releases_all_objects(self):
        fake = CaptureFake()
        for snapshot in fake.snapshots:
            snapshot[0]['flow'] = 1
        result = capture_owner(fake).observe()
        self.assertEqual(fake.pass_number, 2)
        self.assertEqual(result[0]['data_flow'], 'eCapture')
        self.assertEqual(result[0]['adapter_instance_id'], r'ROOT\OWNED_AUDIO\0000')
        fake.assert_clean(self)

    def test_capture_topology_refuses_changed_binding_and_wrong_flow_with_cleanup(self):
        for defect in ('flow', 'instance'):
            fake = CaptureFake()
            for snapshot in fake.snapshots:
                snapshot[0]['flow'] = 1
            fake.snapshots[1][0][defect] = 0 if defect == 'flow' else 'another adapter'
            with self.subTest(defect=defect), self.assertRaises(inputs.topology.InventoryError):
                capture_owner(fake).observe()
            fake.assert_clean(self)

    def test_wavein_endpoint_size_query_uses_pointer_width_and_requires_terminator(self):
        expected = 'opaque endpoint 🙂'
        data = (expected + '\0').encode('utf-16-le')
        calls = []
        def query(index, message, target, extent):
            calls.append(message)
            if message == inputs.FUNCTION_INSTANCE_ID_SIZE:
                C.cast(target, C.POINTER(C.c_size_t))[0] = len(data)
            else:
                self.assertEqual(extent, len(data))
                C.memmove(target, data, len(data))
            return 0
        owner = SimpleNamespace(check=lambda: None, winmm=SimpleNamespace(waveInMessage=query))
        self.assertEqual(inputs._CaptureNative.wavein_string(owner, 0, inputs.FUNCTION_INSTANCE_ID_SIZE,
            inputs.FUNCTION_INSTANCE_ID, C.c_size_t(0), 4096), expected)
        self.assertEqual(calls, [2066, 2065])
        data = data[:-2] + b'xx'
        with self.assertRaises(inputs.topology.InventoryError):
            inputs._CaptureNative.wavein_string(owner, 0, 2066, 2065, C.c_size_t(0), 4096)

    def test_wavein_property_reads_signed_i4_and_always_clears_variant(self):
        for tag, value in ((3, 0), (3, 127), (19, 0), (3, -1), (3, 128)):
            cleared = []
            def call(pointer, slot, types, name, target, log):
                self.assertEqual((slot, name, log), (3, 'WaveInID', None))
                target._obj.vt = tag
                target._obj.value.signed = value
                return 0
            owner = SimpleNamespace(call=call,
                automation=SimpleNamespace(VariantClear=lambda pointer: cleared.append(pointer._obj.vt) or 0))
            if tag == 3 and 0 <= value < 128:
                self.assertEqual(inputs._CaptureNative.wavein_property(owner, None)['wave_in_id'], value)
            else:
                with self.assertRaises(inputs.topology.InventoryError):
                    inputs._CaptureNative.wavein_property(owner, None)
            self.assertEqual(cleared, [tag])

    def test_independent_pcm_parser_refuses_trailing_partial_and_wrong_format_data(self):
        path = write_pcm(self.root / 'valid.wav', tone_payload())
        raw = path.read_bytes()
        self.assertEqual(subject.pcm16(path)[0]['frames'], 9 * subject.RATE)
        malformed = [raw + b'x', raw[:-1], raw[:20] + b'\x03\x00' + raw[22:],
                     raw[:32] + b'\x03\x00' + raw[34:]]
        for data in malformed:
            path.write_bytes(data)
            with self.subTest(length=len(data)), self.assertRaises(AssertionError):
                subject.pcm16(path)

    def test_two_segments_need_both_independent_tone_codes_and_exact_joined_hashes(self):
        payload = tone_payload()
        path = write_pcm(self.root / 'take.wav', payload * 2)
        info, _, _ = subject.pcm16(path)
        receipt = dict(completion='stopped', audio=dict(sha256=info['sha256'], size_bytes=info['bytes'], frames=info['frames']),
            segments=[dict(start_frame=index * 9 * subject.RATE, frames=9 * subject.RATE,
                           ended_by='paused' if index == 0 else 'stopped', pcm_sha256=sha256(payload).hexdigest())
                      for index in range(2)])
        result = subject.verify_joined_take(path, receipt, payload)
        self.assertTrue(all(row['tone_proof']['cycles'] == 2 for row in result['segments']))
        wrong = deepcopy(receipt)
        wrong['segments'][1]['pcm_sha256'] = '0' * 64
        with self.assertRaises(AssertionError):
            subject.verify_joined_take(path, wrong, payload)
        with self.assertRaises(AssertionError):
            subject.verify_joined_take(path, receipt, payload[:-2] + b'xx')

    def test_existing_tone_scorer_refuses_silence_and_one_cycle_without_lowered_thresholds(self):
        self.assertEqual(subject.score_pcm(tone_payload())['speed'], 1.0)
        for payload in (bytes(len(tone_payload())), tone_payload(cycles=1)):
            with self.assertRaises(AssertionError):
                subject.score_pcm(payload)

    def test_master_oracle_requires_every_sample_both_stems_and_inactive_limiter(self):
        values = [1200, -900] * 500
        stems = [self.root / 'first.wav', self.root / 'second.wav']
        def packed(rows):
            return struct.pack('<' + 'h' * len(rows), *rows)
        write_pcm(stems[0], packed(values), 2)
        write_pcm(stems[1], packed([value * 2 for value in values]), 2)
        master = self.root / 'master.wav'
        correct = [round(value * 3 * 10 ** (-3 / 20)) for value in values]
        write_pcm(master, packed(correct), 2)
        self.assertEqual(subject.verify_master_sum(master, stems)['maximum_pcm16_error'], 0)
        for replacement in ([round(value * 10 ** (-3 / 20)) for value in values],
                            [correct[0] + 2, *correct[1:]], [0] * len(values)):
            write_pcm(master, packed(replacement), 2)
            with self.assertRaises(AssertionError):
                subject.verify_master_sum(master, stems)
        write_pcm(stems[0], packed([20000] * len(values)), 2)
        write_pcm(stems[1], packed([20000] * len(values)), 2)
        with self.assertRaises(AssertionError):
            subject.verify_master_sum(master, stems)

    def test_primary_failure_survives_all_cleanup_failures_and_later_actions_execute(self):
        visited = []
        primary = ValueError('primary capture failure')
        def fail(label):
            visited.append(label)
            raise RuntimeError(label)
        rows, retained = subject.cleanup_all([('first', lambda: fail('first')),
            ('second', lambda: fail('second')), ('third', lambda: visited.append('third'))], primary)
        self.assertIs(retained, primary)
        self.assertEqual(visited, ['first', 'second', 'third'])
        self.assertEqual([row['status'] for row in rows], ['FAIL', 'FAIL', 'PASS'])
        self.assertEqual(len(primary.__notes__), 2)
        _, error = subject.cleanup_all([('only', lambda: fail('only'))])
        self.assertIsInstance(error, RuntimeError)

    def test_output_binding_failure_keeps_native_observations_and_original_error(self):
        device, observation = binding_fixture('winmm')
        report = dict(input_before=observation,
                      selected_input=inputs.select_input((device,), observation, 'ROOT\\OWNED_AUDIO\\0000'))
        before = deepcopy(report)
        render = [dict(endpoint_id='prepared exact endpoint', adapter_instance_id='ROOT\\OWNED_AUDIO\\0000')]
        rows = [dict(index=0, endpoint_id='different actual endpoint', interface='observed interface')]
        primary = None
        def bind(endpoint_id, *, receipt):
            nonlocal primary
            receipt.update(inventory=deepcopy(rows), verified_inventory=deepcopy(rows), observation_passes=2)
            try:
                receipt['selected'] = tones.select_explicit_device(rows, endpoint_id)
            except AssertionError as error:
                primary = error
                raise
        with patch.object(inputs.topology, 'observe_endpoints', return_value=render), \
                patch.object(tones, 'observe_player_device', side_effect=bind), \
                self.assertRaises(AssertionError) as failed:
            subject.observe_output_binding('prepared exact endpoint', report, 'output_before')
        self.assertIs(failed.exception, primary)
        self.assertEqual(str(primary), 'The prepared endpoint has no unique WinMM device; no fallback selected.')
        self.assertEqual(report['input_before'], before['input_before'])
        self.assertEqual(report['selected_input'], before['selected_input'])
        self.assertEqual(report['output_before_render_topology'], render)
        self.assertEqual(report['output_before']['inventory'], rows)
        self.assertEqual(report['output_before']['verified_inventory'], rows)
        self.assertEqual(report['output_before']['observation_passes'], 2)
        self.assertNotIn('selected', report['output_before'])

    def test_output_binding_retains_exact_existing_successful_selection(self):
        render = [dict(endpoint_id='prepared exact endpoint', adapter_instance_id='ROOT\\OWNED_AUDIO\\0000')]
        rows = [dict(index=7, endpoint_id='prepared exact endpoint', interface='observed interface')]
        report = {}
        def bind(endpoint_id, *, receipt):
            receipt.update(inventory=deepcopy(rows), verified_inventory=deepcopy(rows), observation_passes=2,
                           selected=tones.select_explicit_device(rows, endpoint_id))
            return receipt
        with patch.object(inputs.topology, 'observe_endpoints', return_value=render), \
                patch.object(tones, 'observe_player_device', side_effect=bind):
            before = subject.observe_output_binding('prepared exact endpoint', report, 'output_before')
            after = subject.observe_output_binding('prepared exact endpoint', report, 'output_after')
        self.assertIs(before, report['output_before'])
        self.assertIs(after, report['output_after'])
        self.assertEqual(before, after)
        self.assertEqual(before['selected'], rows[0])
        self.assertEqual(report['output_after_render_topology'], render)

    def test_actual_ffmpeg_edit_two_foreground_stems_master_export_and_reopen(self):
        executable = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
        self.assertTrue(executable and Path(executable).is_file(), 'This source contract requires actual FFmpeg; no skip.')
        source = write_pcm(self.root / 'controlled-source.wav', tone_payload(cycles=6))
        library = self.root / 'library'
        library.mkdir()
        broker = ResourceBroker.for_app(library)
        edit, mix = subject.edit_and_mix(source, self.root / 'production', Path(executable), broker)
        self.assertEqual(edit['status'], 'PASS')
        self.assertEqual(set(mix['results']), {'wav', 'mp3'})
        self.assertEqual(mix['proofs']['mp3']['mp3_tone']['cycles'], 2)
        self.assertEqual(subject.validate_no_leases(broker)['leases'], [])

    def final_fixture(self):
        report = subject.new_report('a' * 40)
        source = dict(tracked_sha256={path: str(index) * 64 for index, path in enumerate(subject.QUALIFIER_PATHS)})
        audio = dict(run_id='1', run_attempt='1', work_directory='owned', device_ids=['owned'],
            preparation='ordinary_signed_vbcable_pack46_win10_x64', initial_state='ABSENT',
            download={}, files=[], signatures=[], installed_driver={}, held_inputs_unchanged='PASS',
            cleanup='PASS', loopback_registry=dict(cleanup='PASS', cleanup_verified_absent=['owned-key'],
                                                  created_keys=['owned-key'], pending_key=None))
        report.update(status='NATIVE_PASS_PENDING_FIXTURE_CLEANUP', fixture=dict(audio_endpoint=deepcopy(audio)),
                      source_before=source, source_after=source)
        report['rows'] = {key: dict(status='PASS') for key in subject.ROWS}
        report['rows']['cleanup']['status'] = 'PENDING_FIXTURE_CLEANUP'
        contracts = dict(status='PASS', tests=18, failures=0, errors=0, skipped=0, expected_failures=0,
                         unexpected_successes=0, qualifier_sha256=source['tracked_sha256'])
        args = SimpleNamespace(source_commit='a' * 40, report=self.root / 'report.json',
                               audio_cleanup=self.root / 'cleanup.json', contracts=self.root / 'contracts.json')
        return args, report, audio, contracts, source

    def test_finalization_requires_signed_fixture_cleanup_exact_source_and_every_row(self):
        for fault in ('fixture-cleanup', 'missing-registry-cleanup', 'native-failed', 'row-failed', 'contracts-skipped', 'source-changed'):
            args, report, audio, contracts, source = self.final_fixture()
            if fault == 'fixture-cleanup':
                audio['cleanup'] = 'FAIL'
            elif fault == 'missing-registry-cleanup':
                audio['loopback_registry']['cleanup_verified_absent'] = []
            elif fault == 'native-failed':
                report['status'] = 'FAIL'
            elif fault == 'row-failed':
                report['rows']['capture']['status'] = 'FAIL'
            elif fault == 'contracts-skipped':
                contracts['skipped'] = 1
            elif fault == 'source-changed':
                source = dict(different=True)
            for path, value in ((args.report, report), (args.audio_cleanup, audio), (args.contracts, contracts)):
                subject.save(path, value)
            with self.subTest(fault=fault), patch.object(subject, 'source_identity', return_value=source), redirect_stdout(io.StringIO()), self.assertRaises(AssertionError):
                subject.finalize(args)
            self.assertEqual(subject.read_json(args.report)['status'], 'FAIL')

    def test_only_complete_reviewed_native_and_cleanup_evidence_can_finalize(self):
        args, report, audio, contracts, source = self.final_fixture()
        for path, value in ((args.report, report), (args.audio_cleanup, audio), (args.contracts, contracts)):
            subject.save(path, value)
        with patch.object(subject, 'source_identity', return_value=source), redirect_stdout(io.StringIO()):
            subject.finalize(args)
        self.assertEqual(subject.read_json(args.report)['status'], 'PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(InputQualificationContracts)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    verdict = dict(schema=1, status='PASS' if result.wasSuccessful() and not result.skipped else 'FAIL',
        tests=result.testsRun, failures=len(result.failures), errors=len(result.errors), skipped=len(result.skipped),
        expected_failures=len(result.expectedFailures), unexpected_successes=len(result.unexpectedSuccesses),
        qualifier_sha256={path: subject.digest_file(ROOT.parent / path) for path in subject.QUALIFIER_PATHS},
        actual_ffmpeg=os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg'),
        actual_windows_input='NOT_RUN', physical_listening='NOT_RUN')
    subject.save(args.report, verdict)
    print(json.dumps(verdict), flush=True)
    return 0 if verdict['status'] == 'PASS' and verdict['tests'] == 18 else 1


if __name__ == '__main__':
    raise SystemExit(main())
