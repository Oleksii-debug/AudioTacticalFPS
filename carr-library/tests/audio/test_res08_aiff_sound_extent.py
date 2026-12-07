"""Finite SSND length and PCM frame declarations are independent of FORM size."""
import hashlib
import os
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def be(value, size=4):
    return value.to_bytes(size, 'big')


def chunk(name, body, *, size=None):
    return name + be(len(body) if size is None else size) + body + bytes(len(body) % 2)


def form(body, *, kind=b'AIFF', outer=None):
    return b'FORM' + be(len(body) + 4 if outer is None else outer) + kind + body


def common(frames=4, channels=1, bits=16, encoding=b''):
    return chunk(b'COMM', be(channels, 2) + be(frames) + be(bits, 2)
                 + bytes.fromhex('400cfa00000000000000') + encoding)


def sound(samples=bytes(8), *, offset=0, size=None):
    return chunk(b'SSND', be(offset) + bytes(4) + samples, size=size)


def validate(path, *, cancelled=lambda: False):
    before = hashlib.sha256(path.read_bytes()).digest()
    with path.open('rb') as stream:
        stream.seek(7)
        try:
            worker.check_declared_extent(stream, 'aiff', cancelled=cancelled)
        finally:
            assert stream.tell() == 7
            assert hashlib.sha256(path.read_bytes()).digest() == before


def find_chunk(data, name):
    pos = 12
    while pos + 8 <= len(data):
        if data[pos:pos + 4] == name:
            return pos
        size = int.from_bytes(data[pos + 4:pos + 8], 'big')
        pos += 8 + size + size % 2
    raise AssertionError('missing chunk')


@pytest.fixture(scope='module', params=['pcm_s16be', 'pcm_s16le'])
def encoded(request, tmp_path_factory):
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path_factory.mktemp('aiff-ssnd') / 'джерело Ω.aiff'
    subprocess.run([binary, '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
        'sine=frequency=523:sample_rate=16000:duration=1', '-c:a', request.param,
        str(path)], check=True, capture_output=True, timeout=30)
    return path.read_bytes()


@pytest.mark.parametrize('outer', ['finite', 'zero', 'unknown'])
@pytest.mark.parametrize('scenario', ['valid', 'shortened', 'oversized'])
def test_finite_sound_extent_survives_unknown_outer(tmp_path, encoded, outer, scenario):
    raw = bytearray(encoded)
    comm = find_chunk(raw, b'COMM')
    ssnd = find_chunk(raw, b'SSND')
    declared = int.from_bytes(raw[ssnd + 4:ssnd + 8], 'big')
    assert ssnd + 8 + declared == len(raw)
    if scenario == 'shortened':
        # COMM and FORM describe the shorter prefix, but SSND still describes
        # the original payload. A decoder may accept the complete-frame prefix.
        assert int.from_bytes(raw[comm + 10:comm + 14], 'big') == 16000
        del raw[-8000:]
        raw[comm + 10:comm + 14] = be(12000)
    elif scenario == 'oversized':
        raw[ssnd + 4:ssnd + 8] = be(declared + 8000)
    raw[4:8] = be({'finite': len(raw) - 8, 'zero': 0, 'unknown': 0xffffffff}[outer])
    path = tmp_path / 'запис.aiff'
    path.write_bytes(raw)
    if scenario == 'valid':
        validate(path)
    else:
        with pytest.raises(AudioError, match='declared media audio chunk is truncated'):
            validate(path)


@pytest.mark.parametrize('body,outer,error', [
    (common() + chunk(b'ANNO', b'x') + sound(), None, None),
    (common() + sound(bytes(11), offset=3), None, None),
    (common() + sound(bytes(8), offset=9), None, 'invalid AIFF sound offset'),
    (common() + sound(bytes(8), offset=1), None, 'shorter than its declared frame count'),
    (common() + chunk(b'SSND', bytes(7)), None, 'incomplete AIFF sound header'),
    (common() + sound(), 4 + len(common()) + 8 + 8, 'declared media audio chunk is truncated'),
    (common() + sound(size=0), None, None),
    (common() + sound(size=0xffffffff), None, None),
])
def test_sound_header_geometry(tmp_path, body, outer, error):
    path = tmp_path / 'geometry.aiff'
    path.write_bytes(form(body, outer=outer))
    if error is None:
        validate(path)
    else:
        with pytest.raises(AudioError, match=error):
            validate(path)


@pytest.mark.parametrize('encoding', [b'NONE', b'sowt', b'alaw', b'ulaw'])
def test_compressed_aifc_is_not_linear_pcm(tmp_path, encoding):
    path = tmp_path / 'compressed.aiff'
    path.write_bytes(form(common(frames=8, encoding=encoding) + sound(), kind=b'AIFC'))
    if encoding in (b'NONE', b'sowt'):
        with pytest.raises(AudioError, match='shorter than its declared frame count'):
            validate(path)
    else:
        validate(path)


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4])
def test_cancellation_restores_retained_reader_position(tmp_path, stop_at):
    path = tmp_path / 'cancel.aiff'
    path.write_bytes(form(common() + chunk(b'ANNO', b'x') + sound()))
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(InterruptedError):
        validate(path, cancelled=cancelled)
    assert calls == stop_at


def test_chunk_count_bound(tmp_path):
    path = tmp_path / 'many.aiff'
    path.write_bytes(form(chunk(b'ANNO', b'') * 1024 + common() + sound()))
    with pytest.raises(AudioError, match='too many AIFF chunks'):
        validate(path)
