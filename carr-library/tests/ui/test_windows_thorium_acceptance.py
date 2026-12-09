"""False-positive and ownership boundaries for the independent reader probe.

Synthetic WAVs test the receipt analyzer, never assert native reader success.
The separate Windows workflow executes the original packaged application.
"""
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[2]


def load(name):
    path = ROOT / 'scripts' / (name + '.py')
    spec = importlib.util.spec_from_file_location('test_' + name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


probe = load('windows_thorium_reader_smoke')
prepare = load('prepare_thorium_acceptance')
control = load('res13_reader_control')


class NativeReceiptContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix='thorium-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def wave(self, frequency=440, *, amplitude=.1, seconds=2, floating=False, channels=1):
        rate = 8000
        frames = int(seconds * rate)
        values = [amplitude * math.sin(2 * math.pi * frequency * index / rate) for index in range(frames)]
        if floating:
            data = b''.join(struct.pack('<f', value) * channels for value in values)
            bits, kind, tag = 32, 'float', 3
        else:
            data = b''.join(struct.pack('<h', int(value * 32767)) * channels for value in values)
            bits, kind, tag = 16, 'pcm', 1
        align = channels * (bits // 8)
        fmt = struct.pack('<HHIIHHH', tag, channels, rate, rate * align, align, bits, 0)
        body = b'WAVEfmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(data)) + data
        raw = b'RIFF' + struct.pack('<I', len(body)) + body
        target = self.root / ('sample-' + str(len(list(self.root.iterdir()))) + '.wav')
        target.write_bytes(raw)
        packets = [dict(frames=min(400, frames - start), qpc_100ns=100000000 + start * 10000000 // rate,
                        payload_sha256=sha256(data[start * align:min(start + 400, frames) * align]).hexdigest())
                   for start in range(0, frames, 400)]
        return target, dict(wav_sha256=sha256(raw).hexdigest(), wav_bytes=len(raw),
                            audio_sha256=sha256(data).hexdigest(), audio_bytes=len(data), frames=frames,
                            format=dict(sample_rate=rate, channels=channels, block_align=align,
                                        container_bits=bits, kind=kind, waveformat_hex=fmt.hex()),
                            packets=packets, timestamp_errors=0)

    def analyze(self, frequency=440, **kwargs):
        path, record = self.wave(frequency, **kwargs)
        return probe.pcm_windows(path, record)

    def test_native_button_enter_is_bound_to_exact_focused_provider(self):
        target = object()
        row = dict(name='TTS options', role=probe.BUTTON, focused=True,
                   offscreen=False, enabled=True)
        actions = []
        desktop = SimpleNamespace(
            target=lambda name, role: (target, row),
            focus=lambda element: actions.append(('focus', element)),
            describe=lambda element: row,
            key=lambda key: actions.append(('key', key)),
            record={})
        self.assertIs(probe.NativeDesktop.activate(desktop, 'TTS options'), row)
        self.assertEqual(actions, [('focus', target), ('key', 13)])
        self.assertEqual(desktop.record['native_activations'],
                         [dict(name='TTS options', role=probe.BUTTON, vk=13, provider=row)])

    def test_native_button_refuses_changed_focus_before_enter(self):
        target = object()
        row = dict(name='Activate Readaloud', role=probe.BUTTON, focused=False,
                   offscreen=False, enabled=True)
        desktop = SimpleNamespace(
            target=lambda name, role: (target, row),
            focus=lambda element: None,
            describe=lambda element: row,
            key=lambda key: self.fail('Changed focus must not receive native input'),
            record={})
        with self.assertRaises(AssertionError):
            probe.NativeDesktop.activate(desktop, 'Activate Readaloud')
        self.assertEqual(desktop.record, {})

    def test_exact_tone_qualifies_packet_backed_play_phase(self):
        windows = self.analyze()
        result = probe.evaluate_phase(windows, 10000000000, 11600000000, tone=True)
        self.assertEqual(result['status'], 'PASS')
        self.assertGreaterEqual(result['authored_tone_fraction'], .99)

    def test_unrelated_tone_does_not_count_as_authored_content(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(1000), 10000000000, 11600000000, tone=True)

    def test_silence_does_not_count_as_playback(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(amplitude=0), 10000000000, 11600000000, tone=True)

    def test_quiet_numerical_tone_below_signal_floor_is_not_playback(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(amplitude=.0001), 10000000000, 11600000000, tone=True)

    def test_real_captured_silence_can_qualify_pause(self):
        result = probe.evaluate_phase(self.analyze(amplitude=0), 10000000000, 11600000000, tone=False)
        self.assertEqual(result['authored_tone_windows'], 0)

    def test_continued_authored_tone_refuses_pause(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(), 10000000000, 11600000000, tone=False)

    def test_missing_packets_are_not_silence(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase([], 10000000000, 11600000000, tone=False)

    def test_capture_gap_cannot_qualify_a_pause(self):
        windows = self.analyze(amplitude=0)
        for row in windows[20:]:
            row['qpc_100ns'] += 20000000
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(windows, 10000000000, 14000000000, tone=False)

    def test_nonmonotonic_packets_cannot_qualify_a_phase(self):
        windows = self.analyze()
        windows[10]['qpc_100ns'] = windows[9]['qpc_100ns']
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(windows, 10000000000, 11600000000, tone=True)

    def test_short_observation_does_not_qualify(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(seconds=.5), 10000000000, 10500000000, tone=True)

    def test_invalid_phase_boundaries_refused(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(), 11600000000, 10000000000, tone=True)

    def test_float_stereo_capture_is_measured_without_pcm_reinterpretation(self):
        result = probe.evaluate_phase(self.analyze(floating=True, channels=2), 10000000000, 11600000000, tone=True)
        self.assertEqual(result['status'], 'PASS')

    def test_modified_wave_is_refused_before_analysis(self):
        path, record = self.wave()
        with path.open('ab') as stream:
            stream.write(b'changed')
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_missing_frame_receipt_is_refused(self):
        path, record = self.wave()
        record['frames'] += 1
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_timestamp_error_is_not_an_alignment_oracle(self):
        path, record = self.wave()
        record['timestamp_errors'] = 1
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_incomplete_packet_inventory_is_refused(self):
        path, record = self.wave()
        record['packets'].pop()
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_packet_payload_digest_cannot_describe_different_wav_samples(self):
        path, record = self.wave()
        record['packets'][4]['payload_sha256'] = '0' * 64
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_packet_extents_cannot_be_shifted_while_preserving_total_frames(self):
        path, record = self.wave()
        record['packets'][4]['frames'] += 1
        record['packets'][5]['frames'] -= 1
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_payload_digest_cannot_be_replaced_by_a_matching_container_digest(self):
        path, record = self.wave()
        record['audio_sha256'] = record['wav_sha256']
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_wrong_negotiated_format_is_refused(self):
        path, record = self.wave()
        record['format']['waveformat_hex'] = bytes(18).hex()
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_positive_control_supports_the_python311_winsound_surface(self):
        # Public API compatibility only. The driver, decoder and packet receipt
        # below are explicit doubles and never establish native playback.
        from carr_library.audio import runtime
        wave, record = self.wave()
        raw = wave.read_bytes()
        fixtures = self.root / 'fixtures'
        fixtures.mkdir()
        audio = b'synthetic retained MP3 identity for API compatibility'
        with zipfile.ZipFile(fixtures / 'epub-narrated-from-wav.epub', 'x') as out:
            out.writestr('audio/master.mp3', audio)
        processor = self.root / 'decoder-fixture'
        processor.write_bytes(b'Not a native executable')
        calls = []
        sound = SimpleNamespace(SND_FILENAME=0x20000, PlaySound=lambda path, flags: calls.append((path, flags)))
        class Capture:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def evidence(self):
                return record
        def capture(receipt, path):
            path.write_bytes(raw)
            return Capture()
        def decode(argv, **kwargs):
            Path(argv[-1]).write_bytes(raw)
        with (patch.dict(sys.modules, {'winsound': sound, 'prepare_thorium_acceptance': prepare}),
              patch.dict(prepare.PIN['fixture_artifact'], {'audio_sha256': sha256(audio).hexdigest()}),
              patch.object(runtime, 'resolve_ffmpeg', return_value=processor),
              patch.object(probe.subprocess, 'run', side_effect=decode),
              patch.object(probe, 'same_default_endpoint', return_value={}),
              patch.object(probe, 'perf_counter_ns', side_effect=[10000000000, 12000000000]),
              patch.object(probe, 'sleep')):
            result = probe.positive_control(fixtures, self.root / 'control', {},
                                            SimpleNamespace(create_render_capture=capture), self.root)
        self.assertEqual(len(calls), 1)
        self.assertEqual(Path(calls[0][0]).name, 'positive.wav')
        self.assertEqual(calls[0][1], sound.SND_FILENAME)
        self.assertEqual(result['measurement']['status'], 'PASS')

    def test_unmodified_documented_import_and_read_commands(self):
        executable, profile, book = self.root / 'Thorium.exe', self.root / 'profile', self.root / 'book.epub'
        self.assertEqual(probe.reader_arguments(executable, profile, publication=book),
                         [str(executable), '--user-data-dir=' + str(profile), str(book)])
        self.assertEqual(probe.reader_arguments(executable, profile, title='Назва & original'),
                         [str(executable), '--user-data-dir=' + str(profile), 'read', 'Назва & original'])

    def test_conflicting_native_launch_routes_are_refused(self):
        with self.assertRaises(AssertionError):
            probe.reader_arguments(self.root / 'Thorium.exe', self.root / 'profile', publication='x', title='y')

    def test_upstream_guard_cannot_be_bypassed_by_a_path_argument(self):
        with self.assertRaises(AssertionError):
            probe.reader_arguments(self.root / 'Thorium.exe', self.root / '--remote-debugging-profile', title='Book')

    def test_fresh_environment_is_owned_and_does_not_mutate_parent(self):
        before = dict(os.environ)
        with patch.dict(os.environ, {'ELECTRON_TEST': '1', 'NODE_OPTIONS': '--inspect', 'NODE_EXTRA_CA_CERTS': 'x'}):
            environment = probe.clean_environment(self.root)
            self.assertNotIn('ELECTRON_TEST', environment)
            self.assertNotIn('NODE_OPTIONS', environment)
            for key in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP'):
                self.assertTrue(Path(environment[key]).is_relative_to(self.root))
            self.assertEqual(os.environ['NODE_OPTIONS'], '--inspect')
        self.assertEqual(dict(os.environ), before)

    def test_literal_epub_title_is_preserved(self):
        path = self.root / 'title.epub'
        with zipfile.ZipFile(path, 'x') as out:
            out.writestr('package.opf', '<package xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Україна &amp; source</dc:title></package>')
        self.assertEqual(probe.publication_title(path), 'Україна & source')

    def test_ambiguous_package_title_is_refused(self):
        path = self.root / 'title.epub'
        with zipfile.ZipFile(path, 'x') as out:
            out.writestr('first.opf', '<package/>')
            out.writestr('second.opf', '<package/>')
        with self.assertRaises(AssertionError):
            probe.publication_title(path)

    def test_wrong_official_archive_never_executes_an_unpacker(self):
        path = self.root / 'unqualified.exe'
        path.write_bytes(b'Not the official reader')
        with patch.object(prepare.subprocess, 'run') as execute:
            with self.assertRaises(ValueError):
                prepare.prepare_runtime(path, self.root / 'payload', self.root / '7z.exe')
        execute.assert_not_called()
        self.assertFalse((self.root / 'payload').exists())

    def test_wrong_retained_artifact_creates_no_fixture_directory(self):
        path = self.root / 'unqualified.zip'
        path.write_bytes(b'Not the retained artifact')
        with self.assertRaises(ValueError):
            prepare.prepare_fixtures(path, self.root / 'fixtures', 'a' * 40)
        self.assertFalse((self.root / 'fixtures').exists())

    def test_inventory_detects_changed_original_reader_bytes(self):
        payload = self.root / 'payload'
        payload.mkdir()
        path = payload / 'Thorium.exe'
        path.write_bytes(b'Original synthetic byte inventory')
        before = prepare.file_inventory(payload)
        path.write_bytes(b'Changed synthetic byte inventory')
        self.assertNotEqual(before, prepare.file_inventory(payload))

    def test_control_generator_preserves_exact_common_audio_and_original(self):
        source = self.root / 'product.epub'
        audio = b'synthetic codec bytes, not a decoded/native evidence claim'
        with zipfile.ZipFile(source, 'x') as book:
            book.writestr('audio/master.mp3', audio)
        original = source.read_bytes()
        rows = control.controls(self.root, dict(file=source.name, sha256=sha256(original).hexdigest(), intervals=[dict(end=54.2)]))
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual({row['format'] for row in rows}, {'epub', 'daisy-2.02'})
        for row in rows:
            with zipfile.ZipFile(self.root / row['file']) as book:
                self.assertEqual(book.read('EPUB/tone.mp3' if row['format'] == 'epub' else 'tone.mp3'), audio)

    def test_control_generator_refuses_unqualified_short_audio(self):
        source = self.root / 'product.epub'
        with zipfile.ZipFile(source, 'x') as book:
            book.writestr('audio/master.mp3', b'codec bytes')
        with self.assertRaises(ValueError):
            control.controls(self.root, dict(file=source.name, sha256=sha256(source.read_bytes()).hexdigest(), intervals=[dict(end=.8)]))

    def test_non_windows_entry_never_reports_native_pass(self):
        output = self.root / 'failure'
        with patch.object(probe.sys, 'platform', 'linux'):
            result = probe.main(['--runtime-report', str(self.root / 'runtime.json'),
                '--nvda-receipt', str(self.root / 'nvda.json'), '--fixtures', str(self.root / 'fixtures'),
                '--source-commit', 'a' * 40, '--output', str(output)])
        self.assertEqual(result, 1)
        report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['status'], 'FAIL')
        self.assertEqual(report['native_keyboard'], 'NOT_RUN')
        self.assertEqual(report['results'], [])


if __name__ == '__main__':
    unittest.main()
