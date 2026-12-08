import json
from pathlib import Path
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
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    ffprobe = Path(ffmpeg).with_name('ffprobe' + Path(ffmpeg).suffix)
    assert ffprobe.is_file(), 'FFprobe must accompany the selected FFmpeg runtime'
    path = tmp_path / 'джерело.mp3'
    options = ['-q:a', '4'] if vbr else ['-b:a', '32k' if rate < 32000 else '64k']
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=3', '-ac', str(channels),
        '-c:a', 'libmp3lame', *options, '-write_xing', str(int(xing)), str(path)],
        check=True, capture_output=True)
    original = path.read_bytes()
    validate(path)
    # Use the independent demuxer on the intact source, not a byte midpoint
    # or the production frame-size helper. Test both sides of the contract.
    probe = subprocess.run([str(ffprobe), '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)],
        check=True, capture_output=True)
    packets = json.loads(probe.stdout)['packets']
    assert len(packets) >= 4
    middle = len(packets) // 2
    boundary = int(packets[middle]['pos'])
    size = int(packets[middle]['size'])
    assert int(packets[middle-1]['pos']) + int(packets[middle-1]['size']) == boundary
    assert boundary + size == int(packets[middle+1]['pos'])
    assert size > 4 and 0 < boundary < boundary + size < len(original)
    prefix = original[:boundary]
    path.write_bytes(prefix)
    if xing:
        with pytest.raises(AudioError, match='declared MP3'):
            validate(path)
    else:
        validate(path)  # No independent total; a complete frame prefix is ambiguous.
    assert path.read_bytes() == prefix
    for cut in (boundary + 4, boundary + size - 1):
        damaged = original[:cut]
        path.write_bytes(damaged)
        with pytest.raises(AudioError, match='declared MP3'):
            validate(path)
        assert path.read_bytes() == damaged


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
