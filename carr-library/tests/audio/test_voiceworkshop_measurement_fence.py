import json
import os
import tempfile
import unittest
import wave
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from carr_library.audio import voiceworkshop_review as workshop


class MeasurementFenceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.wav = [self.root / (name + '.wav') for name in ('reference', 'candidate')]
        self.text = [self.root / (name + '.json') for name in ('reference', 'candidate')]
        for index, path in enumerate(self.wav):
            with wave.open(str(path), 'wb') as out:
                out.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                out.writeframes(bytes([index + 1, 0]) * 8000)
        for path in self.text:
            path.write_text('{"segments": []}', encoding='utf-8')
        self.destination = self.root / 'report'
        self.patch('_workshop_assets', return_value=())
        self.patch('_workshop_fingerprint', return_value=('source', 'decoder'))

    def patch(self, name, **kwargs):
        context = patch.object(workshop, name, **kwargs)
        result = context.start()
        self.addCleanup(context.stop)
        return result

    def worker(self, change=None, fail=False):
        def execute(code, assets, request, exported, **kwargs):
            if change is not None:
                original = change.read_bytes()
                info = change.stat()
                try:
                    change.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                except PermissionError:
                    # Native Windows read fence may prevent the write outright.
                    raise RuntimeError('input changed or write refused')
                change.write_bytes(original)
                os.utime(change, ns=(info.st_atime_ns, info.st_mtime_ns))
            if fail:
                raise InterruptedError('worker cancelled')
            for row in json.loads(request.read_bytes()):
                folder = exported / row['label']
                folder.mkdir(parents=True)
                audio = Path(row['audio_path']).read_bytes()
                (folder / 'profile.json').write_text(json.dumps({
                    'quality': {'duration_s': 1.0}, 'sha256': sha256(audio).hexdigest()}))
            (exported / 'comparison.json').write_text(json.dumps({
                'schema_version': 1, 'reference': 'reference/profile.json',
                'candidate': 'candidate/profile.json', 'transcript_comparison': None,
                'observed_speed_ratio': None, 'median_pitch_ratio': None,
                'reference_pause_median_s': None, 'candidate_pause_median_s': None}))
        self.patch('_run_workshop', side_effect=execute)

    def compare(self, transcripts=True):
        return workshop.compare_voiceworkshop_delivery(*self.wav, self.root, self.destination,
            ffmpeg=self.root / 'decoder', reference_transcript=self.text[0] if transcripts else None,
            candidate_transcript=self.text[1] if transcripts else None)

    def assert_rejected(self, change):
        before = change.read_bytes()
        self.worker(change)
        with self.assertRaises((RuntimeError, ValueError)):
            self.compare()
        self.assertFalse(self.destination.exists())
        self.assertEqual(change.read_bytes(), before)
        self.assertFalse(list(self.root.glob('.voiceworkshop-measurement-*')))

    def test_reference_wav_mutated_and_restored(self):
        self.assert_rejected(self.wav[0])

    def test_candidate_wav_mutated_and_restored(self):
        self.assert_rejected(self.wav[1])

    def test_reference_transcript_mutated_and_restored(self):
        self.assert_rejected(self.text[0])

    def test_candidate_transcript_mutated_and_restored(self):
        self.assert_rejected(self.text[1])

    def test_unchanged_inputs_publish(self):
        self.worker()
        self.assertEqual(self.compare()['schema_version'], 1)
        self.assertTrue((self.destination / 'comparison.json').is_file())

    def test_optional_transcripts_absent(self):
        self.worker()
        self.assertEqual(self.compare(False)['schema_version'], 1)
        self.assertTrue(self.destination.is_dir())

    def test_worker_failure_preserves_destination_and_releases_inputs(self):
        self.worker(fail=True)
        with self.assertRaises(InterruptedError):
            self.compare()
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.root.glob('.voiceworkshop-measurement-*')))
        for path in self.wav + self.text:
            path.write_bytes(path.read_bytes())

    def test_input_changed_between_admission_and_worker_is_rejected(self):
        real = workshop._comparison_inputs
        calls = 0
        def changed(audio, transcript, cancelled):
            nonlocal calls
            result = real(audio, transcript, cancelled)
            calls += 1
            if calls == 2:
                path = self.text[0]
                path.write_bytes(b'{"segments":[1]}')
            return result
        self.patch('_comparison_inputs', side_effect=changed)
        worker = self.patch('_run_workshop', side_effect=AssertionError('worker must not start'))
        with self.assertRaises(ValueError):
            self.compare()
        worker.assert_not_called()
        self.assertFalse(self.destination.exists())
