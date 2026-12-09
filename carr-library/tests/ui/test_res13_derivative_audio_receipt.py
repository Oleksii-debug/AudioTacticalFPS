"""Derivative event/capture regression contracts; no native execution claims."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import math
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import uuid


SOURCE = Path(__file__).with_name('native_res13_derivative_audio_smoke.py')
spec = importlib.util.spec_from_file_location('derivative_audio_probe_contract', SOURCE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class SpeechCompletionTests(unittest.TestCase):
    def setUp(self):
        self.boundary = {'event_index': 0, 'sequence': 209, 'perf_counter_ns': 1000}
        self.focus = {'process_id': 8088, 'window_handle': 66444}
        self.events = [
            {'kind': 'generated_speech', 'sequence': 213, 'perf_counter_ns': 1200,
             'pid': 3808, 'synth': 'espeak', 'text': probe.DERIVATIVE, 'focus': self.focus},
            {'kind': 'synth_speech', 'sequence': 214, 'perf_counter_ns': 1300,
             'pid': 3808, 'synth': 'espeak', 'text': probe.DERIVATIVE, 'focus': self.focus},
            {'kind': 'synth_done', 'sequence': 217, 'perf_counter_ns': 1500,
             'pid': 3808, 'synth': 'espeak'}]

    def read(self, events=None):
        return probe.derivative_speech_evidence(self.events if events is None else events,
            self.boundary, observer_pid=3808, process_id=8088,
            hwnd=66444, is_child=lambda parent, child: False)

    def test_completed_owned_speech_readiness_needs_no_live_capture_counters(self):
        proof = self.read()
        self.assertEqual(proof['generated'], [self.events[0]])
        self.assertEqual(proof['synthesized'], [self.events[1]])
        self.assertEqual(proof['synth_completed'], [self.events[2]])

    def test_text_without_completed_synthesis_does_not_close_the_capture(self):
        self.assertIsNone(self.read(self.events[:2]))
        stale = {**self.events[2], 'sequence': 211, 'perf_counter_ns': 1100}
        self.assertIsNone(self.read([stale, *self.events[:2]]))

    def test_each_generated_and_synthesized_text_is_required(self):
        for index in (0, 1):
            rows = deepcopy(self.events)
            rows[index]['text'] = 'Unrelated speech'
            with self.subTest(event=index):
                self.assertIsNone(self.read(rows))

    def test_wrong_observer_or_synth_cannot_supply_completion(self):
        for index in (0, 1, 2):
            for key, value in (('pid', 99), ('synth', 'silence')):
                rows = deepcopy(self.events)
                rows[index][key] = value
                with self.subTest(event=index, key=key):
                    self.assertIsNone(self.read(rows))

    def test_wrong_or_stale_control_events_are_rejected(self):
        for index in (0, 1):
            for field, value in (('process_id', 99), ('window_handle', 99)):
                rows = deepcopy(self.events)
                rows[index]['focus'][field] = value
                with self.subTest(event=index, field=field):
                    self.assertIsNone(self.read(rows))
            for field, value in (('sequence', 209), ('perf_counter_ns', 1000)):
                rows = deepcopy(self.events)
                rows[index][field] = value
                with self.subTest(event=index, field=field):
                    self.assertIsNone(self.read(rows))

    def test_original_wrapped_say_all_spacing_preserves_the_full_words(self):
        self.events[0]['text'] = 'CONTROLLED  LOCAL DERIVATIVE:  The archive keeps  this exact text.'
        self.events[1]['text'] = 'CONTROLLED   LOCAL DERIVATIVE:   The archive keeps   this exact text.  '
        self.assertIsNotNone(self.read())


def synthetic_capture(path, *, floating=True, amplitude=.25, nonfinite=False):
    """Use explicit synthetic samples at the native receipt boundary."""
    rate, channels, bits = 48000, 2, 32 if floating else 16
    align = channels * (bits // 8)
    if floating:
        fmt = struct.pack('<HHIIHHHHI', 65534, channels, rate, rate * align,
                          align, bits, 22, bits, 3)
        fmt += uuid.UUID('00000003-0000-0010-8000-00aa00389b71').bytes_le
    else:
        fmt = struct.pack('<HHIIHHH', 1, channels, rate, rate * align, align, bits, 0)
    data = b''
    packets = []
    for index in range(10):
        values = [amplitude * math.sin(2 * math.pi * 440 * frame / rate)
                  for frame in range(index * 480, (index + 1) * 480)]
        if nonfinite and index == 0:
            values[0] = float('nan')
        if floating:
            payload = b''.join(struct.pack('<ff', value, value) for value in values)
        else:
            payload = b''.join(struct.pack('<hh', int(value * 32767), int(value * 32767))
                               for value in values)
        packets.append({'frames': 480, 'qpc_100ns': 1_000_000 + index * 100000,
                        'payload_sha256': sha256(payload).hexdigest()})
        data += payload
    body = b'fmt ' + struct.pack('<I', len(fmt)) + fmt
    body += b'fact' + struct.pack('<II', 4, 4800)
    body += b'data' + struct.pack('<I', len(data)) + data
    raw = b'RIFF' + struct.pack('<I', len(body) + 4) + b'WAVE' + body
    path.write_bytes(raw)
    return {'status': 'PASS', 'actual_native': 'WASAPI_CAPTURED',
            'cleanup': 'OWNED_RESOURCES_CLOSED', 'capture_error': None,
            'packet_count': 10, 'nonzero_packets': 10,
            'wav_bytes': len(raw), 'wav_sha256': sha256(raw).hexdigest(),
            'audio_bytes': len(data), 'audio_sha256': sha256(data).hexdigest(),
            'frames': 4800, 'timestamp_errors': 0, 'packets': packets,
            'format': {'waveformat_hex': fmt.hex(), 'sample_rate': rate,
                       'channels': channels, 'block_align': align,
                       'container_bits': bits, 'kind': 'float' if floating else 'pcm'}}


class FinalizedCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'synthetic-unrendered.wav'

    def test_genuine_endpoint_format_float_extensible_is_supported(self):
        receipt = synthetic_capture(self.path)
        proof = probe.verify_derivative_wave(self.path, receipt)
        self.assertEqual(proof['status'], 'PASS')
        self.assertEqual(proof['format_kind'], 'float')
        self.assertEqual(proof['packet_hashes'], 'VERIFIED')
        self.assertEqual(proof['acoustic_content_alignment'], 'NOT_RUN')

    def test_pcm_is_verified_with_the_same_packet_contract(self):
        receipt = synthetic_capture(self.path, floating=False)
        self.assertEqual(probe.verify_derivative_wave(self.path, receipt)['format_kind'], 'pcm')

    def test_unfinalized_or_insufficient_packet_totals_cannot_pass(self):
        receipt = synthetic_capture(self.path)
        for key, value in (('status', 'FAIL'), ('actual_native', 'NOT_RUN'),
                           ('cleanup', 'NOT_COMPLETE'), ('capture_error', 'failed'),
                           ('packet_count', 0), ('nonzero_packets', 9)):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                probe.verify_derivative_wave(self.path, {**receipt, key: value})

    def test_changed_wav_or_packet_hash_is_rejected(self):
        receipt = synthetic_capture(self.path)
        changed = deepcopy(receipt)
        changed['packets'][3]['payload_sha256'] = '0' * 64
        with self.assertRaises(AssertionError):
            probe.verify_derivative_wave(self.path, changed)
        raw = self.path.read_bytes()
        self.path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        with self.assertRaises(AssertionError):
            probe.verify_derivative_wave(self.path, receipt)

    def test_silence_cannot_pass_even_with_claimed_nonzero_counts(self):
        receipt = synthetic_capture(self.path, amplitude=0)
        with self.assertRaises(AssertionError):
            probe.verify_derivative_wave(self.path, receipt)

    def test_nonfinite_float_samples_are_rejected(self):
        receipt = synthetic_capture(self.path, nonfinite=True)
        with self.assertRaises(AssertionError):
            probe.verify_derivative_wave(self.path, receipt)


if __name__ == '__main__':
    unittest.main()
