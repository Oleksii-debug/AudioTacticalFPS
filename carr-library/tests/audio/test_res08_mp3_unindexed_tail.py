"""Conventional unindexed MP3 frames: physical extent, not original duration."""
from hashlib import sha256
from itertools import product
import shutil
import subprocess

import pytest

from carr_library.audio.media_worker import AudioError, check_mp3_extent


def _frame_size(header):
    value = int.from_bytes(header, 'big')
    version, bitrate, frequency = (value >> 19) & 3, (value >> 12) & 15, (value >> 10) & 3
    assert value >> 21 == 0x7ff and (value >> 17) & 3 == 1
    assert version in (0, 2, 3) and 0 < bitrate < 15 and frequency < 3
    rate = (44100, 48000, 32000)[frequency] // {0: 4, 2: 2, 3: 1}[version]
    table = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
             if version == 3 else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
    return (144000 if version == 3 else 72000) * table[bitrate] // rate + ((value >> 9) & 1)


@pytest.fixture(scope='module', params=list(product(
    (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000), (1, 2), ('cbr', 'vbr'))))
def unindexed(request, tmp_path_factory):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg with libmp3lame is required.')
    rate, channels, mode = request.param
    path = tmp_path_factory.mktemp('mp3-unindexed') / 'Синтетичний запис.mp3'
    options = ['-b:a', '32k' if rate < 32000 else '128k'] if mode == 'cbr' else ['-q:a', '5']
    subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-n', '-f', 'lavfi',
        '-i', f'sine=frequency=523:sample_rate={rate}:duration=0.6', '-ac', str(channels),
        '-c:a', 'libmp3lame', '-write_xing', '0', *options, str(path)], check=True, timeout=30)
    data = path.read_bytes()
    offset = 0
    if data[:3] == b'ID3':
        for byte in data[6:10]:
            offset = (offset << 7) | byte
        offset += 10
    start = offset
    frames = []
    while offset < len(data):
        size = _frame_size(data[offset:offset + 4])
        assert offset + size <= len(data)
        frames.append((offset, size))
        offset += size
    assert len(frames) >= 3
    assert b'Xing' not in data[start:start + frames[0][1]]
    assert b'Info' not in data[start:start + frames[0][1]]
    return path, data, frames


@pytest.mark.parametrize('kind', ('header', 'half', 'one-byte', 'complete', 'whole-frame-prefix', 'id3v1', 'unknown-tail'))
def test_unindexed_extent(unindexed, tmp_path, kind):
    original, data, frames = unindexed
    start, size = frames[-1]
    cuts = {'header': 4, 'half': size // 2, 'one-byte': size - 1,
            'complete': size, 'whole-frame-prefix': 0}
    target = tmp_path / 'Перевірка.mp3'
    if kind in cuts:
        changed = data[:start + cuts[kind]]
    elif kind == 'id3v1':
        changed = data + b'TAG' + bytes(125)
    else:
        changed = data + b'APETAGEX' + bytes(24)
    target.write_bytes(changed)
    with target.open('rb') as stream:
        stream.seek(3)
        if kind in ('header', 'half', 'one-byte'):
            with pytest.raises(AudioError, match='incomplete MP3 audio frame'):
                check_mp3_extent(stream, cancelled=lambda: False)
        else:
            check_mp3_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 3
    assert sha256(target.read_bytes()).digest() == sha256(changed).digest()
    assert original.read_bytes() == data


def test_unindexed_scan_cancellation(unindexed):
    original, data, _ = unindexed
    ticks = 0
    def cancelled():
        nonlocal ticks
        ticks += 1
        return ticks >= 4
    with original.open('rb') as stream:
        stream.seek(7)
        with pytest.raises(InterruptedError):
            check_mp3_extent(stream, cancelled=cancelled)
        assert stream.tell() == 7
    assert original.read_bytes() == data
