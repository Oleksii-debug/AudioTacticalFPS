"""Keep the saved comparison equal to its accepted, returned measurements."""
import json
import os
import tempfile
import unittest
import wave
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from carr_library.audio import voiceworkshop_review as workshop


class ReportPublicationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.wav = [self.root / (label + '.wav') for label in ('reference', 'candidate')]
        for index, path in enumerate(self.wav, 1):
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(bytes([index, 0]) * 8000)
        self.destination = self.root / 'report'
        self.active = False
        self.boundaries = 0
        self.output = None
        self.patch('_workshop_assets', return_value=())
        self.patch('_workshop_fingerprint', return_value=('source', 'decoder'))
        self.patch('_run_workshop', side_effect=self.worker)
        original = workshop._publish_workshop_output

        def publish(stage, destination, cancelled):
            self.output = stage
            self.active = True
            # Use the actual atomic publisher, including both Stop boundaries.
            return original(stage, destination, cancelled)

        self.patch('_publish_workshop_output', side_effect=publish)

    def patch(self, name, **kwargs):
        context = patch.object(workshop, name, **kwargs)
        result = context.start()
        self.addCleanup(context.stop)
        return result

    def worker(self, code, assets, request, exported, **kwargs):
        for row in json.loads(request.read_bytes()):
            folder = exported / row['label']
            folder.mkdir(parents=True)
            (folder / 'profile.json').write_text(json.dumps({
                'quality': {'duration_s': 1.0},
                'sha256': sha256(Path(row['audio_path']).read_bytes()).hexdigest()}), encoding='utf-8')
        (exported / 'comparison.json').write_text(json.dumps({
            'schema_version': 1, 'reference': 'reference/profile.json',
            'candidate': 'candidate/profile.json', 'transcript_comparison': None,
            'observed_speed_ratio': 1.0, 'median_pitch_ratio': 1.0,
            'reference_pause_median_s': 0.1, 'candidate_pause_median_s': 0.1}), encoding='utf-8')

    def compare(self, *, phase=0, changed=None, removed=False, stop=False):
        def observe():
            if not self.active:
                return False
            self.boundaries += 1
            if self.boundaries == phase:
                if changed is not None:
                    path = self.output / changed
                    if removed:
                        path.unlink()
                    else:
                        before = path.stat()
                        raw = path.read_bytes()
                        replacement = raw.replace(b'1.0', b'2.0', 1)
                        self.assertNotEqual(raw, replacement)
                        self.assertEqual(len(raw), len(replacement))
                        path.write_bytes(replacement)
                        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                return stop
            return False

        return workshop.compare_voiceworkshop_delivery(*self.wav, self.root, self.destination,
            ffmpeg=self.root / 'decoder', cancelled=observe)

    def assert_clean(self):
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.root.glob('.voiceworkshop-measurement-*')))
        for path in self.wav:
            path.write_bytes(path.read_bytes())

    def reject_changed(self, phase, changed):
        before = [path.read_bytes() for path in self.wav]
        with self.assertRaises((ValueError, RuntimeError, OSError)):
            self.compare(phase=phase, changed=changed)
        self.assertEqual(self.boundaries, phase)
        self.assertEqual(before, [path.read_bytes() for path in self.wav])
        self.assert_clean()

    def test_comparison_changed_on_publication_entry(self):
        self.reject_changed(1, 'comparison.json')

    def test_comparison_changed_after_stage_flush(self):
        self.reject_changed(2, 'comparison.json')

    def test_reference_profile_changed_on_publication_entry(self):
        self.reject_changed(1, 'reference/profile.json')

    def test_reference_profile_changed_after_stage_flush(self):
        self.reject_changed(2, 'reference/profile.json')

    def test_candidate_profile_changed_on_publication_entry(self):
        self.reject_changed(1, 'candidate/profile.json')

    def test_candidate_profile_changed_after_stage_flush(self):
        self.reject_changed(2, 'candidate/profile.json')

    def test_unchanged_measurements_publish_exact_returned_values(self):
        result = self.compare()
        self.assertEqual(self.boundaries, 2)
        self.assertEqual(result, json.loads((self.destination / 'comparison.json').read_bytes()))
        for label, wav in zip(('reference', 'candidate'), self.wav):
            profile = json.loads((self.destination / label / 'profile.json').read_bytes())
            self.assertEqual(profile['sha256'], sha256(wav.read_bytes()).hexdigest())
        self.assertFalse(list(self.root.glob('.voiceworkshop-measurement-*')))

    def test_stop_on_publication_entry_keeps_output_unpublished(self):
        with self.assertRaises(InterruptedError):
            self.compare(phase=1, stop=True)
        self.assertEqual(self.boundaries, 1)
        self.assert_clean()

    def test_stop_after_stage_flush_keeps_output_unpublished(self):
        with self.assertRaises(InterruptedError):
            self.compare(phase=2, stop=True)
        self.assertEqual(self.boundaries, 2)
        self.assert_clean()

    def test_missing_receipt_on_publication_entry_is_rejected(self):
        with self.assertRaises((ValueError, RuntimeError, OSError)):
            self.compare(phase=1, changed='reference/profile.json', removed=True)
        self.assert_clean()

    def test_missing_receipt_after_stage_flush_is_rejected(self):
        with self.assertRaises((ValueError, RuntimeError, OSError)):
            self.compare(phase=2, changed='candidate/profile.json', removed=True)
        self.assert_clean()

    def test_existing_destination_is_unchanged(self):
        self.destination.mkdir()
        prior = self.destination / 'comparison.json'
        prior.write_bytes(b'previous report')
        with self.assertRaises(FileExistsError):
            self.compare()
        self.assertEqual(prior.read_bytes(), b'previous report')
        self.assertEqual(self.boundaries, 0)
        self.assertFalse(list(self.root.glob('.voiceworkshop-measurement-*')))
