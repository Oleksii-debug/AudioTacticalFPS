import random
import struct
import unittest
from unittest.mock import patch

from carr_library.audio import pcm_peak


def encode(values):
    return struct.pack(f'<{len(values)}h', *values)


class PCM16PeakTests(unittest.TestCase):
    def check_peak(self, values):
        self.assertEqual(pcm_peak.pcm16_peak(encode(values)), max(map(abs, values)))

    def test_every_single_sample(self):
        for value in range(-32768, 32768):
            self.check_peak([value])

    def test_every_high_byte_band_and_boundary(self):
        for band in range(128):
            for low in (0, 1, 127, 254, 255):
                positive = 256 * band + low
                negative = 256 * (255 - band) + low - 65536
                for order in ((positive, negative), (negative, positive)):
                    self.check_peak([0] * 2048 + list(order) + [0] * 2048)

    def test_dense_and_silent_blocks(self):
        for value in (0, 1, -1, 256, -256, 32767, -32768):
            self.check_peak([value] * 32768)
        self.check_peak([273, -222] * 32768)

    def test_sparse_extreme_at_each_end_and_middle(self):
        for value in (256, -256, 32767, -32768):
            for index in (0, 1, 2047, 2048, 4095):
                values = [0] * 4096
                values[index] = value
                self.check_peak(values)

    def test_random_mixed_ranges(self):
        rng = random.Random(20261208)
        for size in (1, 2047, 2048, 2049, 8192, 32768):
            for _ in range(12):
                lower = rng.randint(-32768, 32767)
                upper = rng.randint(lower, 32767)
                self.check_peak([rng.randint(lower, upper) for _ in range(size)])

    def test_full_block_and_final_partial_block(self):
        values = [0] * 524288
        values[-1] = -32768
        self.check_peak(values)
        self.check_peak([32767, -1234, 17])

    def test_sparse_and_silent_use_no_array_scan(self):
        with patch.object(pcm_peak, '_array_peak', side_effect=AssertionError('unexpected fallback')):
            self.assertEqual(pcm_peak.pcm16_peak(bytes(1048576)), 0)
            self.check_peak([0] * 524287 + [-32768])

    def test_dense_fallback_preserves_old_scan(self):
        with patch.object(pcm_peak, '_array_peak', wraps=pcm_peak._array_peak) as old:
            self.check_peak([273, -222] * 32768)
            old.assert_called_once()

    def test_malformed_block_rejected(self):
        for block in (b'', b'\x00', b'\x00' * 4097):
            with self.assertRaises(ValueError):
                pcm_peak.pcm16_peak(block)


class MeasurePeakIntegrationTests(unittest.TestCase):
    def make_wave(self, root, samples, channels=2):
        import wave
        from pathlib import Path
        path = Path(root) / 'майстер.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((channels, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(encode(samples))
        return path

    def test_exact_report_across_block_boundary(self):
        import tempfile
        from carr_library.audio import ffmpeg
        for peak in (0, 32766, 32767, -32768):
            with self.subTest(peak=peak), tempfile.TemporaryDirectory() as root:
                samples = [0] * 524288 + [peak, 0]
                path = self.make_wave(root, samples)
                report = ffmpeg.measure_peak(path)
                self.assertEqual(report, {'peak': abs(peak) / 32768,
                    'clipped': abs(peak) >= 32767, 'frames': len(samples) // 2,
                    'sample_rate': 24000, 'channels': 2,
                    'duration_seconds': len(samples) // 2 / 24000})

    def test_cancel_after_first_block(self):
        import tempfile
        from carr_library.audio import ffmpeg
        from carr_library.audio.jobs import RenderCancelled
        with tempfile.TemporaryDirectory() as root:
            path = self.make_wave(root, [0] * 524288 + [123, 0])
            scans = []
            def scan(block):
                scans.append(len(block))
                return pcm_peak.pcm16_peak(block)
            with patch.object(ffmpeg, 'pcm16_peak', side_effect=scan):
                with self.assertRaises(RenderCancelled):
                    ffmpeg.measure_peak(path, cancelled=lambda: bool(scans))
            self.assertEqual(scans, [1048576])

    def test_wrong_expected_identity_rejected_before_scan(self):
        import tempfile
        from carr_library.audio import ffmpeg
        with tempfile.TemporaryDirectory() as root:
            path = self.make_wave(root, [0, 17])
            with patch.object(ffmpeg, 'pcm16_peak', side_effect=AssertionError('unexpected scan')):
                with self.assertRaisesRegex(RuntimeError, 'changed after it was validated'):
                    ffmpeg.measure_peak(path, expected_identity=object())
