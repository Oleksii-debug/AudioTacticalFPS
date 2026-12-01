"""Direct OpenVoice must reject digital silence before model work/publication."""
from hashlib import sha256
import wave
import pytest
from carr_library.audio import kx47_voice_profile as adapter


def wav(path, width, channels, rate, signal, seconds=2):
    n = rate * seconds * channels
    zero = 128 if width == 1 else 0
    sample = zero.to_bytes(width, 'little')
    data = bytearray(sample * n)
    if signal != 'silent':
        at = {'first': 0, 'middle': n // 2, 'last': n - 1}[signal]
        data[at * width: (at + 1) * width] = (zero + 1).to_bytes(width, 'little')
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(data)
    return path


@pytest.mark.parametrize('rate', [8000, 48000, 192000])
@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('signal', ['silent', 'first', 'middle', 'last'])
def test_integer_pcm_signal(tmp_path, rate, width, channels, signal):
    path = wav(tmp_path / 'reference.wav', width, channels, rate, signal)
    digest = sha256(path.read_bytes()).hexdigest()
    if signal == 'silent':
        with pytest.raises(ValueError, match='silent'):
            adapter._read_wav(path, minimum=1.5, maximum=60)
    else:
        adapter._read_wav(path, minimum=1.5, maximum=60)
    assert sha256(path.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_cancel_during_long_silent_scan(tmp_path, monkeypatch, width, channels):
    path = wav(tmp_path / 'reference.wav', width, channels, 192000, 'last', seconds=4)
    original = wave.Wave_read.readframes
    scans = []
    def counted(self, n):
        if n > 2:
            scans.append(n)
        return original(self, n)
    monkeypatch.setattr(wave.Wave_read, 'readframes', counted)
    with pytest.raises(InterruptedError):
        adapter._read_wav(path, cancelled=lambda: len(scans) >= 2)
    assert len(scans) == 2
