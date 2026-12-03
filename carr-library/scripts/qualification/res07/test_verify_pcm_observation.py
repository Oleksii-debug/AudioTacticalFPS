import hashlib
import struct
import wave
import pytest
from verify_pcm_observation import verify_pcm_observation


def chunk(tag, data):
    return tag + struct.pack('<I', len(data)) + data + (b'\0' if len(data) % 2 else b'')


def container(*chunks):
    body = b'WAVE' + b''.join(chunks)
    return b'RIFF' + struct.pack('<I', len(body)) + body


def fmt(code=1, channels=1, rate=16000, byte_rate=32000, align=2, bits=16):
    return chunk(b'fmt ', struct.pack('<HHIIHH', code, channels, rate, byte_rate, align, bits))


def verify(path, ms):
    return verify_pcm_observation(path, hashlib.sha256(path.read_bytes()).hexdigest(), ms)


@pytest.mark.parametrize('rate,channels,width,frames,ms', [
    (16000, 1, 2, 16000, 1000), (44100, 2, 2, 4410, 100),
    (48000, 2, 3, 240, 5), (8000, 1, 1, 12, 2),
    (16000, 1, 4, 24, 2), (16000, 1, 2, 23, 1)])
def test_exact_duration(tmp_path, rate, channels, width, frames, ms):
    path = tmp_path / 'голос.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(frames * channels * width))
    result = verify(path, ms)
    assert result['frames'] == frames and result['duration_ms'] == ms
    assert result['sample_rate_hz'] == rate and result['bits_per_sample'] == width * 8
    assert result['acceptance'] == 'NOT_CERTIFIED'


def test_ancillary_and_odd_padding(tmp_path):
    p = tmp_path/'sample.wav'
    p.write_bytes(container(chunk(b'JUNK', b'a'), fmt(channels=1, rate=8000, byte_rate=8000, align=1, bits=8),
                            chunk(b'data', bytes(9)), chunk(b'LIST', b'INFO')))
    assert verify(p, 1)['frames'] == 9


@pytest.mark.parametrize('data', [
    b'not wave', container(fmt()), container(chunk(b'data', b'00')),
    container(fmt(), chunk(b'data', b'')), container(fmt(), chunk(b'data', b'0')),
    container(fmt(), fmt(), chunk(b'data', b'00')),
    container(fmt(), chunk(b'data', b'00'), chunk(b'data', b'00')),
    container(fmt(code=3), chunk(b'data', b'00')),
    container(fmt(byte_rate=42), chunk(b'data', b'00')),
    container(fmt(align=4), chunk(b'data', b'0000')),
    container(fmt(), chunk(b'data', b'00'))[:-1],
    container(fmt(), chunk(b'data', b'00'))+b'x',
    container(fmt(), b'data'+struct.pack('<I', 32000)+b'00'),
    container(fmt(), chunk(b'data', b'00'), b'x')])
def test_malformed_media(tmp_path, data):
    p = tmp_path/'sample.wav'
    p.write_bytes(data)
    with pytest.raises(ValueError, match='RIFF|PCM'):
        verify(p, 1)


def test_wrong_duration_and_hash(tmp_path):
    p = tmp_path/'sample.wav'
    p.write_bytes(container(fmt(), chunk(b'data', bytes(32000))))
    with pytest.raises(ValueError, match='duration'):
        verify(p, 999)
    with pytest.raises(ValueError, match='SHA-256'):
        verify_pcm_observation(p, '0'*64, 1000)


def test_cancel_and_symlink(tmp_path):
    p = tmp_path/'sample.wav'
    p.write_bytes(container(fmt(), chunk(b'data', bytes(32000))))
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 4
    with pytest.raises(InterruptedError):
        verify_pcm_observation(p, digest, 1000, cancelled=cancelled)
    link = tmp_path/'link.wav'
    try:
        link.symlink_to(p)
    except (OSError, NotImplementedError):
        pytest.skip('Symbolic links unavailable in test environment')
    with pytest.raises(ValueError):
        verify_pcm_observation(link, digest, 1000)


def test_replacement_during_read(tmp_path):
    p = tmp_path/'sample.wav'
    p.write_bytes(container(fmt(), chunk(b'data', bytes(32000))))
    data = p.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        if calls == 4:
            replacement = tmp_path/'replacement.wav'
            replacement.write_bytes(data)
            try:
                replacement.replace(p)
            except PermissionError:
                pytest.skip('Open-file replacement not available')
        return False
    with pytest.raises(ValueError, match='changed'):
        verify_pcm_observation(p, digest, 1000, cancelled=cancelled)


def test_cancel_during_hash(tmp_path):
    p = tmp_path/'sample.wav'
    p.write_bytes(container(fmt(), chunk(b'data', bytes(2 * 1024**2))))
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 5
    with pytest.raises(InterruptedError):
        verify_pcm_observation(p, digest, 65536, cancelled=cancelled)


def test_in_place_change_during_hash(tmp_path):
    p = tmp_path/'sample.wav'
    p.write_bytes(container(fmt(), chunk(b'data', bytes(2 * 1024**2))))
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        if calls == 5:
            with p.open('r+b') as stream:
                stream.seek(-1, 2)
                stream.write(b'x')
        return False
    with pytest.raises(ValueError, match='changed|SHA-256'):
        verify_pcm_observation(p, digest, 65536, cancelled=cancelled)
