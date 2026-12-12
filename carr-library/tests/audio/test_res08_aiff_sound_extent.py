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


@pytest.mark.parametrize('encoding', [b'fl32', b'FL32', b'fl64', b'FL64',
                                      b'NONE', b'sowt', b'alaw', b'ulaw'])
@pytest.mark.parametrize('bits', [16, 32, 64])
@pytest.mark.parametrize('channels', [1, 2, 6])
@pytest.mark.parametrize('mode', ['valid', 'short', 'offset', 'unknown_zero',
                                  'unknown_max', 'unknown_count'])
def test_aifc_fixed_width_frame_authority(tmp_path, encoding, bits, channels, mode):
    align = channels * ((bits + 7) // 8)
    frames = 16
    offset = 3 if mode == 'offset' else 0
    payload = bytes(offset + frames * align)
    size = {'short': 8 + align, 'offset': 8 + len(payload) - 1,
            'unknown_zero': 0, 'unknown_max': 0xffffffff}.get(mode)
    header = common(frames=0 if mode == 'unknown_count' else frames,
                    channels=channels, bits=bits, encoding=encoding)
    path = tmp_path / 'Україна Ω.aiff'
    path.write_bytes(form(header + sound(payload, offset=offset, size=size), kind=b'AIFC'))
    fixed_width = ((encoding in (b'NONE', b'sowt') and bits <= 32)
                   or (encoding in (b'fl32', b'FL32') and bits == 32)
                   or (encoding in (b'fl64', b'FL64') and bits == 64))
    if fixed_width and mode in ('short', 'offset'):
        with pytest.raises(AudioError, match='shorter than its declared frame count'):
            validate(path)
    else:
        validate(path)


@pytest.mark.parametrize('bits', [32, 64])
@pytest.mark.parametrize('channels,layout', [(1, 'mono'), (2, 'stereo'), (6, '5.1')])
@pytest.mark.parametrize('upper', [False, True])
def test_real_aifc_float_declared_sound_prefix(tmp_path, bits, channels, layout, upper):
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path / 'Запис Ω.aiff'
    subprocess.run([binary, '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                    f'anullsrc=r=48000:cl={layout}', '-t', '0.1',
                    '-c:a', f'pcm_f{bits}be', '-f', 'aiff', str(path)],
                   check=True, capture_output=True, timeout=30)
    raw = bytearray(path.read_bytes())
    comm = find_chunk(raw, b'COMM')
    ssnd = find_chunk(raw, b'SSND')
    assert raw[8:12] == b'AIFC'
    assert int.from_bytes(raw[comm + 10:comm + 14], 'big') == 4800
    assert raw[comm + 26:comm + 30].lower() == f'fl{bits}'.encode()
    if upper:
        raw[comm + 26:comm + 30] = raw[comm + 26:comm + 30].upper()
    path.write_bytes(raw)
    validate(path)
    raw[ssnd + 4:ssnd + 8] = be(8 + channels * (bits // 8))
    path.write_bytes(raw)
    with pytest.raises(AudioError, match='shorter than its declared frame count'):
        validate(path)


TAGGED_PCM = [(b'raw ', 8), (b'twos', 16), (b'in24', 24), (b'in32', 32)]


@pytest.mark.parametrize('encoding', [tag for tag, _ in TAGGED_PCM])
@pytest.mark.parametrize('bits', [8, 16, 24, 32])
@pytest.mark.parametrize('channels', [1, 2, 6])
@pytest.mark.parametrize('mode', ['valid', 'short', 'offset', 'unknown_zero',
                                  'unknown_max', 'unknown_count'])
def test_aifc_tagged_integer_frame_authority(tmp_path, encoding, bits, channels, mode):
    align = channels * ((bits + 7) // 8)
    frames = 16
    offset = 3 if mode == 'offset' else 0
    payload = bytes(offset + frames * align)
    size = {'short': 8 + align, 'offset': 8 + len(payload) - 1,
            'unknown_zero': 0, 'unknown_max': 0xffffffff}.get(mode)
    header = common(frames=0 if mode == 'unknown_count' else frames,
                    channels=channels, bits=bits, encoding=encoding)
    path = tmp_path / 'Україна Ω.aiff'
    path.write_bytes(form(header + sound(payload, offset=offset, size=size), kind=b'AIFC'))
    if (encoding, bits) in TAGGED_PCM and mode in ('short', 'offset'):
        with pytest.raises(AudioError, match='shorter than its declared frame count'):
            validate(path)
    else:
        validate(path)


@pytest.mark.parametrize('encoding,bits', TAGGED_PCM)
@pytest.mark.parametrize('channels', [1, 2, 6])
def test_real_aifc_tagged_integer_declared_sound_prefix(tmp_path, encoding, bits, channels):
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path / 'Запис Ω.aiff'
    frames = 4800
    align = channels * (bits // 8)
    header = chunk(b'FVER', bytes.fromhex('a2805140')) + chunk(
        b'COMM', be(channels, 2) + be(frames) + be(bits, 2)
        + bytes.fromhex('400ebb80000000000000') + encoding + bytes(2))
    raw = bytearray(form(header + sound(bytes(frames * align)), kind=b'AIFC'))
    path.write_bytes(raw)
    decoded = subprocess.run([binary, '-v', 'error', '-nostdin', '-xerror', '-i',
                              str(path), '-f', 's32le', 'pipe:1'],
                             check=True, capture_output=True, timeout=30)
    assert len(decoded.stdout) == frames * channels * 4
    validate(path)
    ssnd = find_chunk(raw, b'SSND')
    raw[ssnd + 4:ssnd + 8] = be(8 + align)
    path.write_bytes(raw)
    with pytest.raises(AudioError, match='shorter than its declared frame count'):
        validate(path)
