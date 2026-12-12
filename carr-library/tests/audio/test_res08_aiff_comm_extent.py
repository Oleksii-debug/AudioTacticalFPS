"""Validate declared uncompressed AIFF frame count independently of chunk sizes."""
import hashlib
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def chunk_start(raw, name):
    offset = 12
    while offset + 8 <= len(raw):
        size = int.from_bytes(raw[offset + 4:offset + 8], 'big')
        if raw[offset:offset + 4] == name:
            return offset
        offset += 8 + size + (size & 1)
    raise AssertionError('missing chunk')


def validate(path):
    digest = hashlib.sha256(path.read_bytes()).digest()
    with path.open('rb') as stream:
        stream.seek(7)
        try:
            worker.check_declared_extent(stream, 'aiff')
        finally:
            assert stream.tell() == 7
            assert hashlib.sha256(path.read_bytes()).digest() == digest


@pytest.fixture(scope='module', params=[22050, 44100, 48000])
def rate(request):
    return request.param


@pytest.fixture(scope='module', params=[1, 2])
def channels(request):
    return request.param


@pytest.fixture(scope='module', params=['pcm_s8', 'pcm_s16be', 'pcm_s24be', 'pcm_s32be', 'pcm_s16le'])
def codec(request):
    return request.param


@pytest.fixture(scope='module')
def encoded(tmp_path_factory, rate, channels, codec):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path_factory.mktemp('aiff-comm') / 'джерело.aiff'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=sample_rate={rate}', '-af', 'atrim=end_sample=32768', '-ac', str(channels),
        '-c:a', codec, str(path)], check=True, capture_output=True, timeout=30)
    raw = path.read_bytes()
    comm = chunk_start(raw, b'COMM')
    assert int.from_bytes(raw[comm + 10:comm + 14], 'big') == 32768
    return raw


@pytest.mark.parametrize('scenario', ['valid', 'shortened', 'offset'])
def test_aiff_comm_extent(tmp_path, encoded, scenario):
    raw = bytearray(encoded)
    sound = chunk_start(raw, b'SSND')
    size = int.from_bytes(raw[sound + 4:sound + 8], 'big')
    if scenario == 'shortened':
        assert sound + 8 + size == len(raw)
        del raw[-((size - 8) // 2):]
        raw[4:8] = (len(raw) - 8).to_bytes(4, 'big')
        raw[sound + 4:sound + 8] = (len(raw) - sound - 8).to_bytes(4, 'big')
    elif scenario == 'offset':
        raw[sound + 8:sound + 12] = (size - 8).to_bytes(4, 'big')
    path = tmp_path / 'record.aiff'
    path.write_bytes(raw)
    if scenario == 'valid':
        validate(path)
    else:
        with pytest.raises(AudioError, match='AIFF PCM payload is shorter than its declared frame count'):
            validate(path)


@pytest.mark.parametrize('codec', ['pcm_alaw', 'pcm_mulaw'])
@pytest.mark.parametrize('channels', [1, 2])
def test_compressed_aifc_not_treated_as_linear_pcm(tmp_path, codec, channels):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path / 'compressed.aiff'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'sine=sample_rate=48000',
        '-af', 'atrim=end_sample=32768', '-ac', str(channels), '-c:a', codec, str(path)],
        check=True, capture_output=True, timeout=30)
    assert path.read_bytes()[8:12] == b'AIFC'
    validate(path)
