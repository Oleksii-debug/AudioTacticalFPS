"""A trailing ID3v1 tag cannot satisfy a declared MPEG audio extent."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import pytest
from carr_library.audio.media_worker import check_mp3_extent
from carr_library.audio.capture_types import AudioError

PROFILES = [(rate, ch, str(kbps))
            for rate in (8000, 16000, 22050, 24000, 32000, 44100, 48000)
            for ch in (1, 2) for kbps in (32, 40, 48, 64)]
PROFILES += [(rate, ch, 'vbr') for rate in (8000, 16000, 22050, 24000, 32000, 44100, 48000)
             for ch in (1, 2)]


def validate(path, *, cancelled=lambda: False):
    with path.open('rb') as stream:
        stream.seek(7)
        try:
            check_mp3_extent(stream, cancelled=cancelled)
        finally:
            assert stream.tell() == 7


@pytest.fixture(scope='module', params=PROFILES, ids=lambda p: f'{p[0]}-{p[1]}-{p[2]}')
def encoded(request, tmp_path_factory):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('local FFmpeg and FFprobe required')
    rate, channels, bitrate = request.param
    path = tmp_path_factory.mktemp('mp3-tag') / 'джерело.mp3'
    options = ['-q:a', '6'] if bitrate == 'vbr' else ['-b:a', bitrate + 'k']
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=2', '-ac', str(channels),
        '-c:a', 'libmp3lame', *options, '-metadata', 'title=Тест',
        '-write_id3v1', '1', str(path)], check=True, capture_output=True, timeout=30)
    raw = path.read_bytes()
    assert raw[-128:-125] == b'TAG'
    packets = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)], timeout=30))['packets']
    pos, size = int(packets[-1]['pos']), int(packets[-1]['size'])
    assert pos + size == len(raw) - 128
    return raw, pos, size


@pytest.mark.parametrize('scenario', ['valid_tag', 'tag_removed', 'truncated_with_tag',
                                    'truncated_without_tag', 'unknown_extent_with_tag'])
def test_real_mp3_id3v1_extent(tmp_path, encoded, scenario):
    raw, pos, _ = encoded
    if scenario == 'tag_removed':
        raw = raw[:-128]
    elif scenario == 'truncated_with_tag':
        raw = raw[:pos] + raw[-128:]
    elif scenario == 'truncated_without_tag':
        raw = raw[:pos]
    elif scenario == 'unknown_extent_with_tag':
        # Xing flags: remove only byte-extent authority; the original MP3
        # worker does not claim whole-file completeness without it.
        start = 10 + sum((raw[6+i] & 127) << (7*(3-i)) for i in range(4))
        value = int.from_bytes(raw[start:start+4], 'big')
        version, mode = (value >> 19) & 3, (value >> 6) & 3
        offset = start + 4 + ((17 if mode == 3 else 32) if version == 3 else (9 if mode == 3 else 17))
        assert raw[offset:offset+4] in (b'Xing', b'Info')
        unknown = bytearray(raw[:pos] + raw[-128:])
        unknown[offset+4:offset+8] = bytes(4)
        raw = bytes(unknown)
    path = tmp_path / 'результат.mp3'
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).digest()
    if scenario in ('truncated_with_tag', 'truncated_without_tag'):
        with pytest.raises(AudioError, match='declared MP3 byte extent is truncated'):
            validate(path)
    else:
        validate(path)
    assert hashlib.sha256(path.read_bytes()).digest() == digest


def synthetic_mp3(frame_count=6, *, declared_count=None, marker_inside=False, tag=False):
    # MPEG-1, 48 kHz, 128 kbit/s, stereo, no CRC: 384 bytes/frame.
    head = bytes.fromhex('fffb9400')
    frame_size = 384
    frames = bytearray((head + bytes(frame_size - 4)) * frame_count)
    frames[36:48] = b'Info' + (2).to_bytes(4, 'big') + ((declared_count or frame_count)*frame_size).to_bytes(4, 'big')
    if marker_inside:
        frames[-128:-125] = b'TAG'
    if tag:
        frames.extend(b'TAG' + bytes(125))
    return bytes(frames)


@pytest.mark.parametrize('count', [1, 2, 6, 20, 200])
def test_tag_like_bytes_inside_audio_are_not_a_trailer(tmp_path, count):
    path = tmp_path / 'payload-tag.mp3'; path.write_bytes(synthetic_mp3(count, marker_inside=True))
    validate(path)


@pytest.mark.parametrize('at', [2, 3, 5, 10, 30])
def test_cancel_during_ambiguous_tail_scan(tmp_path, at):
    # MPEG-2, 24 kHz, 32 kbit/s, stereo, no CRC: 96 bytes/frame.
    head = bytes.fromhex('fff34400')
    frame_size = 96
    raw = bytearray((head + bytes(frame_size-4)) * 100)
    raw[21:33] = b'Info' + (2).to_bytes(4, 'big') + (101 * frame_size).to_bytes(4, 'big')
    path = tmp_path / 'cancel.mp3'; path.write_bytes(raw + b'TAG' + bytes(125))
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= at
    with pytest.raises(InterruptedError):
        validate(path, cancelled=cancelled)
    assert calls == at
