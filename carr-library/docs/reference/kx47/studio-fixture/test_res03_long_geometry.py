import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from res03_long_geometry import decoded_geometry


class LongGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ffmpeg = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
        if not cls.ffmpeg:
            raise unittest.SkipTest('Native FFmpeg is unavailable')
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.path = Path(cls.directory.name) / 'stereo.mp3'
        subprocess.run([cls.ffmpeg, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                        'aevalsrc=0.07*sin(2*PI*440*t)|0.04*sin(2*PI*659*t):s=32000:d=1',
                        '-c:a', 'libmp3lame', '-b:a', '64k', str(cls.path)],
                       check=True, timeout=30)

    def decode(self, **changes):
        expected = dict(rate=32000, channels=2, frames=32000)
        expected.update(changes)
        return decoded_geometry(self.ffmpeg, self.path, **expected)

    def test_exact_native_geometry(self):
        self.assertEqual(self.decode(), dict(rate=32000, channels=2, frames=32000, pcm_bytes=128000))

    def test_wrong_rate(self):
        with self.assertRaisesRegex(ValueError, 'geometry'):
            self.decode(rate=16000)

    def test_equal_byte_count_wrong_channels_and_frames(self):
        with self.assertRaisesRegex(ValueError, 'geometry'):
            self.decode(channels=1, frames=64000)

    def test_one_extra_frame(self):
        with self.assertRaisesRegex(ValueError, 'geometry'):
            self.decode(frames=32001)

    def test_invalid_expected_geometry(self):
        for changes in (dict(rate=True), dict(channels=3), dict(frames=0), dict(frames=32000.0)):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, 'Invalid expected'):
                self.decode(**changes)

    def test_invalid_media(self):
        bad = Path(self.directory.name) / 'bad.mp3'
        bad.write_bytes(b'not an MP3')
        with self.assertRaises(subprocess.CalledProcessError):
            decoded_geometry(self.ffmpeg, bad, rate=32000, channels=2, frames=32000)


if __name__ == '__main__':
    unittest.main()
