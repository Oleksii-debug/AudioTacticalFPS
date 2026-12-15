"""Synthetic source-contract tests; no model inference or musical quality claim."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import long_audio_benchmark as benchmark
from acestep_turbo_inference_qualification import PIN, REPO, REVISION


TESTED = 'a' * 40


def wav(path, samples, rate=48000, channels=1):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(samples)


def synthetic_receipts(root):
    """A labelled test double for the prior actual qualifier's receipt contract."""
    source, receipt = root / 'source.wav', root / 'long-acceptance.json'
    wav(source, b'\x10\x00\xf0\xff' * (20 * 48000 // 2))
    checksum = benchmark.sha256_file(source)
    record = dict(status='PASS', actual_inference='PASS', parent_context_outpainting='PASS',
                  verified_pcm_assembly='PASS', cancellation='PASS', resume='PASS', windows=2,
                  duration_seconds=20, tested_sha=TESTED, source_revision=PIN,
                  model_revision=REVISION, manifest_sha256='b' * 64, final_sha256=checksum)
    recipe = dict(engine='ace-step', rights='MIT', model=dict(engine='ace-step', model_id=REPO,
                  license='MIT', revision=REVISION, manifest_sha256='b' * 64),
                  listening_acceptance='NOT_RUN', frames=20 * 48000, sample_rate=48000,
                  channels=1, sha256=checksum)
    profile = dict(status='PASS', rights='test-only', tested_sha=TESTED,
                   continuation_mode='right-outpaint-v1', outpaint_manifest_sha256='b' * 64)
    for path, data in ((receipt, record), (source.with_suffix('.music.json'), recipe),
                       (root / 'outpaint-profile.json', profile)):
        benchmark.write_new_json(path, data)
    return source, receipt


class GeneratedLongAudioTests(unittest.TestCase):
    def test_receiving_binds_actual_wav_recipe_profile_and_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, receipt = synthetic_receipts(root)
            identity = benchmark.generated_source_identity(source, receipt, TESTED)
            self.assertEqual(identity['distinct_generated_windows'], 2)
            self.assertEqual(identity['classification'], benchmark.GENERATED_FIXTURE)
            self.assertEqual(identity['source_sha256'], benchmark.sha256_file(source))
            for path, field, invalid in ((receipt, 'actual_inference', 'NOT_RUN'),
                (receipt, 'tested_sha', 'c' * 40), (receipt, 'final_sha256', 'd' * 64),
                (receipt, 'windows', True), (receipt, 'model_revision', 'other'),
                (source.with_suffix('.music.json'), 'sha256', 'd' * 64),
                (source.with_suffix('.music.json'), 'channels', True),
                (root / 'outpaint-profile.json', 'rights', 'unreviewed'),
                (root / 'outpaint-profile.json', 'outpaint_manifest_sha256', 'd' * 64)):
                original = path.read_bytes()
                changed = json.loads(original)
                changed[field] = invalid
                path.write_text(json.dumps(changed), encoding='utf-8')
                try:
                    with self.subTest(path=path.name, field=field), self.assertRaises(ValueError):
                        benchmark.generated_source_identity(source, receipt, TESTED)
                finally:
                    path.write_bytes(original)
            with source.open('r+b') as stream:
                stream.seek(80)
                stream.write(b'\x00\x00')
            with self.assertRaisesRegex(ValueError, 'PCM differs'):
                benchmark.generated_source_identity(source, receipt, TESTED)

    def test_full_pcm_comparison_rejects_middle_corruption_unchanged_endpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, final = root / 'source.wav', root / 'final.wav'
            wav(source, b'\x11\x00\x22\x00', rate=8000)
            benchmark.concatenate([source] * 5, final)
            result = benchmark.verify_repetition(final, source, 5)
            self.assertEqual(result['compared_pcm_bytes'], 20)
            info = benchmark.wav_info(final)
            with final.open('r+b') as stream:
                stream.seek(info.data_offset + 8)
                stream.write(b'\x77\x00')
            with self.assertRaisesRegex(ValueError, 'PCM payload differs'):
                benchmark.verify_repetition(final, source, 5)

    def test_repetition_rejects_missing_block_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, final = root / 'source.wav', root / 'final.wav'
            wav(source, b'\x11\x00\x22\x00', rate=8000)
            benchmark.concatenate([source] * 4, final)
            with self.assertRaisesRegex(ValueError, 'geometry differs'):
                benchmark.verify_repetition(final, source, 5)

    def test_midpoint_cache_survives_and_new_process_verifies_all_scaled_outputs(self):
        binary = shutil.which('ffmpeg')
        self.assertIsNotNone(binary, 'This source contract requires installed FFmpeg.')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, receipt = synthetic_receipts(root)
            work, result = root / 'work', root / 'result.json'
            network = {'scope': 'synthetic contract; no inference'}
            # Preserve the 6-block/hour, 60-block/long-output topology while
            # scaling wall duration to 120/360/1200 seconds for source tests.
            with patch.object(benchmark, 'BLOCK_SECONDS', 20), patch.object(benchmark, 'HOUR_SECONDS', 120), patch('builtins.print'):
                state = benchmark.prepare_generated(work, Path(binary), source, receipt, TESTED, network)
                self.assertEqual(state['copied_seconds_before_stop'], 600)
                self.assertFalse((work / 'interrupted-ten-hours.wav').exists())
                with self.assertRaisesRegex(ValueError, 'different Python process'):
                    benchmark.resume_generated(work, Path(binary), source, receipt, TESTED, network)
            code = '''import json,sys
from pathlib import Path
import long_audio_benchmark as b
b.BLOCK_SECONDS=20
b.HOUR_SECONDS=120
value=b.resume_generated(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),Path(sys.argv[4]),sys.argv[5],{'scope':'synthetic contract; no inference'})
b.write_new_json(Path(sys.argv[6]),value)
'''
            subprocess.run([sys.executable, '-B', '-c', code, str(work), binary, str(source),
                            str(receipt), TESTED, str(result)], check=True, timeout=120, capture_output=True)
            final = json.loads(result.read_text(encoding='utf-8'))
            self.assertNotEqual(final['prepare_pid'], final['resume_pid'])
            self.assertEqual(final['observed_midpoint_file_bytes'], 600 * 48000 * 4 + 44)
            self.assertEqual([x['duration_seconds'] for x in final['checks']], [120, 360, 1200])
            self.assertEqual(final['fresh_neural_calls_during_assembly'], 0)
            self.assertEqual(final['full_length_original_neural_music'], 'NOT_RUN')
            self.assertTrue(all(x['compared_pcm_bytes'] == x['frames'] * 4 for x in final['checks']))
            self.assertFalse(list(work.glob('*-hours.wav')))
            self.assertEqual(benchmark.sha256_file(source), state['source']['source_sha256'])

    def test_changed_source_receipt_prevents_recovery_before_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, receipt = synthetic_receipts(root)
            work = root / 'work'
            work.mkdir()
            identity = benchmark.generated_source_identity(source, receipt, TESTED)
            benchmark.write_new_json(work / 'generated-state.json', dict(
                schema=1, classification=benchmark.GENERATED_FIXTURE, source=identity,
                ffmpeg_sha256='d' * 64))
            value = json.loads(receipt.read_text(encoding='utf-8'))
            value['final_sha256'] = 'e' * 64
            receipt.write_text(json.dumps(value), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'PCM differs'):
                benchmark.resume_generated(work, Path(__file__), source, receipt, TESTED, {})
            self.assertFalse(list(work.glob('*.wav')))


if __name__ == '__main__':
    unittest.main()
