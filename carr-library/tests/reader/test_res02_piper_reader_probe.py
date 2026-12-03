"""Synthetic PCM evidence contract; no real inference claimed by these tests."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
import wave
import sys

# Supports the repository test path and an extracted evidence directory.
for folder in (Path(__file__).resolve().parents[2] / 'scripts', Path(__file__).parent):
    if (folder / 'res02_piper_reader_probe.py').is_file():
        sys.path.insert(0, str(folder))
        break
from res02_piper_reader_probe import FIRST, SECOND, TEXT, MAX_PCM_BYTES, validate_reader_pcm


class ReaderEvidence(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.path = Path(self.scratch.name) / 'sample.wav'
        self.write_pcm()
        self.excerpt = SimpleNamespace(selection=SimpleNamespace(start=0, end=len(FIRST)),
            language='uk', text_sha256=hashlib.sha256(FIRST.encode()).hexdigest(),
            path=self.path, sha256=self.digest(), frames=32, sample_rate=22050)

    def digest(self):
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def write_pcm(self, channels=1, width=2, rate=22050, samples=None):
        if samples is None:
            samples = b'\x01\x00' * 32
        with wave.open(str(self.path), 'wb') as audio:
            audio.setnchannels(channels)
            audio.setsampwidth(width)
            audio.setframerate(rate)
            audio.writeframes(samples)

    def check(self):
        return validate_reader_pcm(self.excerpt, TEXT, FIRST, 'uk')

    def test_valid(self):
        self.assertEqual(self.check()['frames'], 32)

    def test_wrong_range(self):
        self.excerpt.selection.start = 1
        with self.assertRaisesRegex(AssertionError, 'source range'):
            self.check()

    def test_out_of_bounds(self):
        self.excerpt.selection.end = len(TEXT) + 1
        with self.assertRaisesRegex(AssertionError, 'source range'):
            self.check()

    def test_wrong_language(self):
        self.excerpt.language = 'en'
        with self.assertRaisesRegex(AssertionError, 'language'):
            self.check()

    def test_wrong_text_digest(self):
        self.excerpt.text_sha256 = '0' * 64
        with self.assertRaisesRegex(AssertionError, 'text digest'):
            self.check()

    def test_wrong_pcm_digest(self):
        self.excerpt.sha256 = '0' * 64
        with self.assertRaisesRegex(AssertionError, 'PCM digest'):
            self.check()

    def test_wrong_channels(self):
        self.write_pcm(channels=2)
        self.excerpt.sha256 = self.digest()
        with self.assertRaisesRegex(AssertionError, 'format'):
            self.check()

    def test_wrong_width(self):
        self.write_pcm(width=1)
        self.excerpt.sha256 = self.digest()
        with self.assertRaisesRegex(AssertionError, 'format'):
            self.check()

    def test_wrong_rate(self):
        self.write_pcm(rate=24000)
        self.excerpt.sha256 = self.digest()
        with self.assertRaisesRegex(AssertionError, 'format'):
            self.check()

    def test_wrong_frames(self):
        self.excerpt.frames = 31
        with self.assertRaisesRegex(AssertionError, 'metadata'):
            self.check()

    def test_wrong_declared_sample_rate(self):
        self.excerpt.sample_rate = 24000
        with self.assertRaisesRegex(AssertionError, 'metadata'):
            self.check()

    def test_silent(self):
        self.write_pcm(samples=b'\x00\x00' * 32)
        self.excerpt.sha256 = self.digest()
        with self.assertRaisesRegex(AssertionError, 'silent'):
            self.check()

    def test_truncated(self):
        self.path.write_bytes(self.path.read_bytes()[:-2])
        self.excerpt.sha256 = self.digest()
        with self.assertRaisesRegex(AssertionError, 'incomplete'):
            self.check()

    def test_artifact_exact_verified_bytes(self):
        target = self.path.with_name('preserved.wav')
        record = validate_reader_pcm(self.excerpt, TEXT, FIRST, 'uk', artifact=target)
        self.assertEqual(target.read_bytes(), self.path.read_bytes())
        self.assertEqual(record['wav'], target.name)
        self.assertEqual(record['wav_sha256'], self.digest())

    def test_artifact_is_create_only(self):
        target = self.path.with_name('preserved.wav')
        target.write_bytes(b'old evidence')
        with self.assertRaises(FileExistsError):
            validate_reader_pcm(self.excerpt, TEXT, FIRST, 'uk', artifact=target)
        self.assertEqual(target.read_bytes(), b'old evidence')

    def test_invalid_pcm_does_not_publish_artifact(self):
        target = self.path.with_name('preserved.wav')
        self.excerpt.sha256 = '0' * 64
        with self.assertRaisesRegex(AssertionError, 'PCM digest'):
            validate_reader_pcm(self.excerpt, TEXT, FIRST, 'uk', artifact=target)
        self.assertFalse(target.exists())

    def test_pcm_byte_budget(self):
        with self.path.open('r+b') as stream:
            stream.truncate(MAX_PCM_BYTES + 1)
        with self.assertRaisesRegex(AssertionError, 'byte budget'):
            self.check()

    def test_exact_second_utterance(self):
        self.excerpt.selection.start = len(FIRST) + 2
        self.excerpt.selection.end = len(TEXT)
        self.excerpt.text_sha256 = hashlib.sha256(SECOND.encode()).hexdigest()
        self.assertEqual(validate_reader_pcm(self.excerpt, TEXT, SECOND, 'uk')['start'], len(FIRST) + 2)


if __name__ == '__main__':
    unittest.main()
