"""Speech admission and downstream Studio PCM admission must agree."""
import os
import struct
import wave

import pytest
from carr_library.audio import engines, ffmpeg


def chunk(name, payload):
    return struct.pack('<4sI', name, len(payload)) + payload + (b'\0' if len(payload) % 2 else b'')


def riff(*chunks):
    payload = b'WAVE' + b''.join(chunks)
    return b'RIFF' + struct.pack('<I', len(payload)) + payload


def fmt(rate, channels, *, align=None, byte_rate=None):
    return chunk(b'fmt ', struct.pack('<HHIIHH', 1, channels, rate,
        rate * channels * 2 if byte_rate is None else byte_rate,
        channels * 2 if align is None else align, 16))


def make_pcm(rate, channels, shape):
    frames = rate * 3
    audio = b'\x11\x12' * frames * channels
    data = chunk(b'data', audio)
    header = fmt(rate, channels)
    if shape == 'duplicate-data':
        return riff(header, data, chunk(b'data', b'\x33\x44' * rate * channels))
    if shape == 'duplicate-format':
        return riff(header, data, fmt(rate // 2, channels))
    if shape == 'partial-frame':
        return riff(header, chunk(b'data', audio + b'\x99'))
    if shape == 'bad-align':
        return riff(fmt(rate, channels, align=channels * 2 + 1), data)
    if shape == 'bad-byte-rate':
        return riff(fmt(rate, channels, byte_rate=rate * channels * 2 + 1), data)
    if shape == 'tail-outside-riff':
        return riff(header, data) + b'unclaimed'
    if shape == 'truncated-tail-chunk':
        return riff(header, data, b'JUNK' + struct.pack('<I', 20) + b'xx')
    if shape == 'oversized-riff':
        raw = riff(header, data)
        return raw[:4] + struct.pack('<I', len(raw) + 32) + raw[8:]
    if shape == 'valid-metadata':
        return riff(chunk(b'JUNK', b'abc'), header, data, chunk(b'LIST', b'INFO'))
    if shape == 'valid':
        return riff(header, data)
    raise AssertionError(shape)


@pytest.mark.parametrize('rate', [8000, 16000, 24000, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('shape', ['duplicate-data', 'duplicate-format', 'partial-frame',
    'bad-align', 'bad-byte-rate', 'tail-outside-riff', 'truncated-tail-chunk', 'oversized-riff'])
def test_ambiguous_speech_container_is_rejected(tmp_path, rate, channels, shape):
    path = tmp_path / 'speech.wav'
    path.write_bytes(make_pcm(rate, channels, shape))
    # This is the existing downstream admission, not a second implementation.
    with pytest.raises(ValueError):
        ffmpeg.wav_info(path)
    with pytest.raises(ValueError):
        engines._wave_info(path)


@pytest.mark.parametrize('rate', [8000, 16000, 24000, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('shape', ['valid', 'valid-metadata'])
def test_unambiguous_pcm_retains_identical_geometry(tmp_path, rate, channels, shape):
    path = tmp_path / 'speech.wav'
    path.write_bytes(make_pcm(rate, channels, shape))
    before = path.read_bytes()
    info = engines._wave_info(path)
    shared = ffmpeg.wav_info(path)
    assert info == dict(frames=rate*3, sample_rate=rate, channels=channels, sample_width=2)
    assert (shared.frames, shared.rate, shared.channels) == (info['frames'], rate, channels)
    assert path.read_bytes() == before


@pytest.mark.parametrize('limit', [0, 1, 100, 1000])
def test_pcm_budget_is_preserved(tmp_path, monkeypatch, limit):
    path = tmp_path / 'speech.wav'
    path.write_bytes(make_pcm(8000, 1, 'valid'))
    monkeypatch.setattr(engines, 'MAX_PCM_BYTES', limit)
    with pytest.raises(ValueError, match='PCM budget'):
        engines._wave_info(path)


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4])
def test_cooperative_cancel(tmp_path, stop_at):
    path = tmp_path / 'speech.wav'
    path.write_bytes(make_pcm(192000, 2, 'valid'))
    polls = 0
    def cancelled():
        nonlocal polls
        polls += 1
        return polls >= stop_at
    with pytest.raises(InterruptedError):
        engines._wave_info(path, cancelled=cancelled)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX replacement diagnostic; Windows denies writers.')
def test_file_identity_survives_the_entire_pcm_read(tmp_path):
    path = tmp_path / 'speech.wav'
    path.write_bytes(make_pcm(96000, 1, 'valid'))
    replacement = tmp_path / 'replacement.wav'
    replacement.write_bytes(make_pcm(96000, 1, 'valid'))
    polls = 0
    def cancelled():
        nonlocal polls
        polls += 1
        if polls == 3:
            os.replace(replacement, path)
        return False
    with pytest.raises(RuntimeError, match='changed'):
        engines._wave_info(path, cancelled=cancelled)
