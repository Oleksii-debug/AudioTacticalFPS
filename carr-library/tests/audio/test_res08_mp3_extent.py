import json
import shutil
import subprocess

import pytest
from carr_library.audio.media_worker import check_mp3_extent
from carr_library.audio.capture_types import AudioError


def validate(path, *, cancelled=lambda: False):
    with path.open('rb') as stream:
        stream.seek(2)
        try:
            check_mp3_extent(stream, cancelled=cancelled)
        finally:
            assert stream.tell() == 2


@pytest.mark.parametrize('rate', [8000, 22050, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('vbr', [False, True])
@pytest.mark.parametrize('xing', [False, True])
def test_real_mp3_byte_extent(tmp_path, rate, channels, vbr, xing):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('local FFmpeg and FFprobe unavailable')
    path = tmp_path / 'джерело.mp3'
    options = ['-q:a', '4'] if vbr else ['-b:a', '32k' if rate < 32000 else '64k']
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=3', '-ac', str(channels),
        '-c:a', 'libmp3lame', *options, '-write_xing', str(int(xing)), str(path)],
        check=True, capture_output=True)
    original = path.read_bytes()
    validate(path)
    if xing:
        path.write_bytes(original[:len(original)//2])
        with pytest.raises(AudioError, match='declared MP3'):
            validate(path)
    else:
        # Only a complete-frame prefix is indistinguishable from a shorter
        # unindexed recording. An arbitrary midpoint can cut through a frame.
        packets = json.loads(subprocess.check_output([ffprobe, '-v', 'error',
            '-select_streams', 'a:0', '-show_packets', '-show_entries', 'packet=pos',
            '-of', 'json', str(path)], timeout=30))['packets']
        path.write_bytes(original[:int(packets[len(packets)//2]['pos'])])
        validate(path)  # No declared total: unknown, not certified complete.


@pytest.mark.parametrize('raw', [b'ID3\x03\x00\x00\x00\x00\x01\x00',
    b'ID3\x04\x00\x10\x00\x00\x00\x01'])
def test_truncated_id3_extent(tmp_path, raw):
    path = tmp_path / 'tag.mp3'
    path.write_bytes(raw)
    with pytest.raises(AudioError, match='declared MP3'):
        validate(path)


def test_cancellation_restores_position(tmp_path):
    path = tmp_path / 'cancel.mp3'
    path.write_bytes(b'unknown')
    def cancelled():
        raise TimeoutError('cancelled')
    with pytest.raises(TimeoutError):
        validate(path, cancelled=cancelled)
