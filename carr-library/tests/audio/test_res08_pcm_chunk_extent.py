"""Exercise real PCM headers independently of the outer size field."""
import hashlib
from pathlib import Path
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def chunk_start(raw, kind):
    endian = 'big' if kind == 'aiff' else 'little'
    name = b'SSND' if kind == 'aiff' else b'data'
    offset = 12
    while offset + 8 <= len(raw):
        size = int.from_bytes(raw[offset + 4:offset + 8], endian)
        if raw[offset:offset + 4] == name:
            return offset
        offset += 8 + size + (size & 1)
    raise AssertionError('missing audio chunk')


def shorten(raw, kind, cut, outer):
    result = bytearray(raw[:-cut])
    if kind == 'rf64':
        assert raw[:4] == b'RF64' and raw[12:16] == b'ds64'
        result[20:28] = (len(result) - 8 if outer == 'shortened' else 0).to_bytes(8, 'little')
    else:
        endian = 'big' if kind == 'aiff' else 'little'
        result[4:8] = (len(result) - 8 if outer == 'shortened' else 0).to_bytes(4, endian)
    return bytes(result)


def validate(path, kind, *, cancelled=None):
    with path.open('rb') as stream:
        stream.seek(7)
        try:
            kwargs = {} if cancelled is None else {'cancelled': cancelled}
            worker.check_declared_extent(stream, 'wav' if kind == 'rf64' else kind, **kwargs)
        finally:
            assert stream.tell() == 7


@pytest.fixture(scope='module', params=['wav', 'rf64', 'aiff'])
def kind(request):
    return request.param


@pytest.fixture(scope='module', params=[22050, 44100, 48000])
def rate(request):
    return request.param


@pytest.fixture(scope='module', params=[1, 2])
def channels(request):
    return request.param


@pytest.fixture(scope='module', params=[16, 24])
def bits(request):
    return request.param


@pytest.fixture(scope='module', params=[16384, 32768])
def frames(request):
    return request.param


@pytest.fixture(scope='module')
def encoded(tmp_path_factory, kind, rate, channels, bits, frames):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path_factory.mktemp('pcm-chunk') / ('джерело.' + ('wav' if kind == 'rf64' else kind))
    codec = f'pcm_s{bits}' + ('be' if kind == 'aiff' else 'le')
    rf64 = ['-rf64', 'always'] if kind == 'rf64' else []
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}', '-af', f'atrim=end_sample={frames}',
        '-ac', str(channels), '-c:a', codec, *rf64, str(path)],
        check=True, capture_output=True, timeout=30)
    raw = path.read_bytes()
    offset = chunk_start(raw, kind)
    if kind == 'rf64':
        assert int.from_bytes(raw[28:36], 'little') == frames * channels * (bits // 8)
    else:
        endian = 'big' if kind == 'aiff' else 'little'
        assert int.from_bytes(raw[offset + 4:offset + 8], endian) == frames * channels * (bits // 8) + (8 if kind == 'aiff' else 0)
    return raw


@pytest.mark.parametrize('outer', ['valid', 'shortened', 'unknown'])
def test_real_pcm_chunk_extent(tmp_path, encoded, kind, channels, bits, frames, outer):
    raw = encoded if outer == 'valid' else shorten(encoded, kind, frames // 2 * channels * (bits // 8), outer)
    path = tmp_path / 'record.media'; path.write_bytes(raw)
    digest = hashlib.sha256(raw).digest()
    if outer == 'valid':
        validate(path, kind)
    else:
        with pytest.raises(AudioError, match='declared media audio chunk is truncated'):
            validate(path, kind)
    assert hashlib.sha256(path.read_bytes()).digest() == digest


def make_chunk(name, payload, endian, *, declared=None):
    size = len(payload) if declared is None else declared
    return name + size.to_bytes(4, endian) + payload + (b'\0' if len(payload) & 1 else b'')


@pytest.mark.parametrize('kind,outer_magic,form,endian,audio_id', [
    ('wav', b'RIFF', b'WAVE', 'little', b'data'),
    ('wav', b'RIFX', b'WAVE', 'big', b'data'),
    ('aiff', b'FORM', b'AIFF', 'big', b'SSND'),
    ('aiff', b'FORM', b'AIFC', 'big', b'SSND')])
@pytest.mark.parametrize('size', [0, 0xffffffff, 16, 128])
def test_padded_metadata_and_unknown_data_size(tmp_path, kind, outer_magic, form, endian, audio_id, size):
    payload = (form + make_chunk(b'JUNK', b'abc', endian) + make_chunk(b'NAME', b'dataSSND', endian)
               + make_chunk(audio_id, bytes(16), endian, declared=size))
    path = tmp_path / 'padded.media'; path.write_bytes(outer_magic + len(payload).to_bytes(4, endian) + payload)
    if size == 128:
        with pytest.raises(AudioError, match='declared media audio chunk is truncated'):
            validate(path, kind)
    else:
        validate(path, kind)


@pytest.mark.parametrize('at', [1, 2, 5, 16, 64])
def test_cancellation_inside_chunk_scan(tmp_path, at):
    payload = b'WAVE' + make_chunk(b'JUNK', b'abc', 'little') * 100 + make_chunk(b'data', bytes(16), 'little')
    path = tmp_path / 'cancel.wav'; path.write_bytes(b'RIFF' + len(payload).to_bytes(4, 'little') + payload)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        if calls == at:
            raise InterruptedError('cancelled')
        return False
    with pytest.raises(InterruptedError, match='cancelled'):
        validate(path, 'wav', cancelled=cancelled)
    assert calls == at
