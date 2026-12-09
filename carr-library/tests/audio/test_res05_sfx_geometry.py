"""Sound cue geometry is part of the published source receipt."""
import hashlib
import shutil
import wave
from pathlib import Path

import pytest

from carr_library.audio import music


@pytest.mark.parametrize('rate,channels,frames,accepted', [
    (24000, 1, 240, True), (24000, 1, 239, False),
    (24000, 1, 241, False), (48000, 1, 240, False),
    (16000, 1, 240, False), (24000, 2, 240, False),
    (48000, 2, 240, False),
])
def test_sound_cue_receipt_geometry(tmp_path, monkeypatch, rate, channels, frames, accepted):
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'synthetic test worker')
    monkeypatch.setattr(music, '_binary', lambda _: binary)

    def fake_run(command, *, output, **kwargs):
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
            stream.writeframes(b'\x01\x00' * channels * frames)

    monkeypatch.setattr(music, '_run', fake_run)
    target = tmp_path / 'cue.wav'
    receipt = target.with_suffix('.sfx.json')
    if accepted:
        result = music.render_sound_cue(target, cue='click', duration=.01, seed=0, ffmpeg=binary)
        assert result['provenance']['frames'] == frames
        assert result['provenance']['sample_rate'] == rate
        assert result['provenance']['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
        assert receipt.is_file()
    else:
        with pytest.raises(ValueError, match='expected.*PCM'):
            music.render_sound_cue(target, cue='click', duration=.01, seed=0, ffmpeg=binary)
        assert not target.exists()
        assert not receipt.exists()
    assert not list(tmp_path.glob('.carr-sound-cue-*'))


@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
@pytest.mark.parametrize('duration', [.01, .137, 1.25])
def test_real_sound_cue_geometry_and_repeatability(tmp_path, cue, duration):
    binary = shutil.which('ffmpeg')
    if binary is None:
        pytest.skip('Installed FFmpeg required')
    digests = []
    for name in ('перший', 'другий'):
        target = tmp_path / (name + '.wav')
        result = music.render_sound_cue(target, cue=cue, duration=duration, seed=2147483647,
                                        ffmpeg=Path(binary))
        with wave.open(str(target), 'rb') as stream:
            assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) == (1, 2, 24000)
            assert stream.getnframes() == round(duration * 24000)
            pcm = stream.readframes(stream.getnframes())
            assert any(pcm)
        digests.append(hashlib.sha256(pcm).hexdigest())
        assert result['provenance']['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert digests[0] == digests[1]
