"""Validate the independently declared RF64/BW64 PCM sample count."""
import hashlib
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def data_start(raw):
    offset = 12
    while offset + 8 <= len(raw):
        if raw[offset:offset + 4] == b'data':
            return offset
        size = int.from_bytes(raw[offset + 4:offset + 8], 'little')
        offset += 8 + size + (size & 1)
    raise AssertionError('missing data chunk')


def validate(path):
    digest = hashlib.sha256(path.read_bytes()).digest()
    with path.open('rb') as stream:
        stream.seek(7)
        try:
            worker.check_declared_extent(stream, 'wav')
        finally:
            assert stream.tell() == 7
            assert hashlib.sha256(path.read_bytes()).digest() == digest


@pytest.fixture(scope='module', params=[22050, 44100, 48000])
def rate(request):
    return request.param


@pytest.fixture(scope='module', params=[1, 2])
def channels(request):
    return request.param


@pytest.fixture(scope='module', params=['pcm_u8', 'pcm_s16le', 'pcm_s24le', 'pcm_s32le'])
def codec(request):
    return request.param


@pytest.fixture(scope='module')
def encoded(tmp_path_factory, rate, channels, codec):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path_factory.mktemp('rf64-samples') / 'джерело.wav'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=sample_rate={rate}', '-af', 'atrim=end_sample=32768', '-ac', str(channels),
        '-c:a', codec, '-rf64', 'always', str(path)], check=True, capture_output=True, timeout=30)
    raw = path.read_bytes()
    assert raw[:4] == b'RF64' and raw[12:16] == b'ds64'
    assert int.from_bytes(raw[36:44], 'little') == 32768
    return raw


@pytest.mark.parametrize('magic', [b'RF64', b'BW64'])
@pytest.mark.parametrize('scenario', ['valid', 'shortened', 'unknown'])
def test_rf64_sample_extent(tmp_path, encoded, magic, scenario):
    raw = bytearray(encoded)
    raw[:4] = magic
    if scenario != 'valid':
        offset = data_start(raw)
        data_size = int.from_bytes(raw[28:36], 'little')
        assert offset + 8 + data_size == len(raw)
        del raw[-(data_size // 2):]
        raw[20:28] = (len(raw) - 8).to_bytes(8, 'little')
        raw[28:36] = (data_size // 2).to_bytes(8, 'little')
        if scenario == 'unknown':
            raw[36:44] = bytes(8)
    path = tmp_path / 'record.wav'
    path.write_bytes(raw)
    if scenario == 'shortened':
        with pytest.raises(AudioError, match='RF64 PCM payload is shorter than its declared frame count'):
            validate(path)
    else:
        validate(path)
