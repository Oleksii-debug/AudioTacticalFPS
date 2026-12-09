"""Review and measurement must admit the same complete PCM as Studio/FFmpeg."""
from hashlib import sha256
from struct import pack, pack_into
import wave

import pytest
from carr_library.audio import voiceworkshop_review as workshop


def wav(path, *, channels=1, width=2, rate=8000, frames=None):
    frames = rate if frames is None else frames
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes([129] * width * channels) * frames)
    return path


def riff_size(data):
    pack_into('<I', data, 4, len(data) - 8)
    return data


def mutate(path, fault):
    data = bytearray(path.read_bytes())
    if fault == 'duplicate-data':
        data += b'data' + pack('<I', 32000) + pack('<h', 456) * 16000
        riff_size(data)
    elif fault == 'duplicate-fmt':
        data += data[12:36]
        riff_size(data)
    elif fault == 'riff-size-short':
        pack_into('<I', data, 4, len(data) - 10)
    elif fault == 'riff-size-long':
        pack_into('<I', data, 4, len(data) + 10)
    elif fault == 'partial-data-frame':
        pack_into('<I', data, 40, 16001)
        data += b'\x11\x00'
        riff_size(data)
    elif fault == 'trailing-partial-header':
        data += b'JUN'
        riff_size(data)
    elif fault == 'trailing-truncated-payload':
        data += b'JUNK' + pack('<I', 16) + b'xx'
        riff_size(data)
    elif fault == 'wrong-byte-rate':
        pack_into('<I', data, 28, 1)
    elif fault == 'wrong-block-align':
        pack_into('<H', data, 32, 4)
    elif fault == 'unclaimed-trailing-bytes':
        data += b'extra'
    elif fault == 'truncated-final-frame':
        del data[-1:]
    path.write_bytes(data)
    return path


def admit(path, route):
    if route == 'review':
        return workshop._review_pcm(path, path.stat(), 'Test WAV')
    return workshop._comparison_inputs(path, None, lambda: False)


@pytest.mark.parametrize('route', ['review', 'measurement'])
@pytest.mark.parametrize('fault', ['duplicate-data', 'duplicate-fmt', 'riff-size-short',
    'riff-size-long', 'partial-data-frame', 'trailing-partial-header',
    'trailing-truncated-payload', 'wrong-byte-rate', 'wrong-block-align',
    'unclaimed-trailing-bytes', 'truncated-final-frame'])
def test_ambiguous_or_incomplete_wav_refused(tmp_path, route, fault):
    path = mutate(wav(tmp_path / 'recording.wav'), fault)
    original = path.read_bytes()
    with pytest.raises(ValueError):
        admit(path, route)
    assert path.read_bytes() == original


@pytest.mark.parametrize('route', ['review', 'measurement'])
@pytest.mark.parametrize('channels,width,rate', [(3, 2, 8000), (1, 2, 7999), (1, 2, 192001)])
def test_unsupported_pcm_geometry_refused(tmp_path, route, channels, width, rate):
    path = wav(tmp_path / 'recording.wav', channels=channels, width=width, rate=rate)
    original = path.read_bytes()
    with pytest.raises(ValueError):
        admit(path, route)
    assert path.read_bytes() == original


@pytest.mark.parametrize('route', ['review', 'measurement'])
@pytest.mark.parametrize('channels,width,rate', [(1,1,8000), (1,2,16000), (1,3,8000),
    (1,4,192000), (2,1,8000), (2,2,44100), (2,3,16000), (2,4,48000)])
def test_valid_supported_wav_retains_exact_geometry(tmp_path, route, channels, width, rate):
    path = wav(tmp_path / 'recording.wav', channels=channels, width=width, rate=rate)
    original = path.read_bytes()
    observed = admit(path, route)
    assert observed == ((rate, rate) if route == 'review' else
                        (path, 1.0, sha256(original).hexdigest(), None, None))
    assert path.read_bytes() == original


@pytest.mark.parametrize('route', ['review', 'measurement'])
@pytest.mark.parametrize('width', [1, 3])
def test_legacy_terminal_odd_pcm_without_padding_retained(tmp_path, route, width):
    path = wav(tmp_path / 'recording.wav', width=width, frames=8001)
    data = path.read_bytes()
    assert len(data) % 2 == 1
    observed = admit(path, route)
    assert observed == ((8000, 8001) if route == 'review' else
                        (path, 8001/8000, sha256(data).hexdigest(), None, None))
    assert path.read_bytes() == data


@pytest.mark.parametrize('route', ['review', 'measurement'])
def test_valid_trailing_metadata_retained(tmp_path, route):
    path = wav(tmp_path / 'recording.wav')
    data = riff_size(bytearray(path.read_bytes()) + b'JUNK' + pack('<I', 3) + b'abc\x00')
    path.write_bytes(data)
    observed = admit(path, route)
    assert observed == ((8000, 8000) if route == 'review' else
                        (path, 1.0, sha256(data).hexdigest(), None, None))
    assert path.read_bytes() == data
