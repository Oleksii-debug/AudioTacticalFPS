"""Sound cue admission must bind PCM geometry and receipt to the same bytes."""
import json
import wave

import pytest
from carr_library.audio import music, ffmpeg


def _wav(path, rate=24000, channels=1, frames=240):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * frames * channels)


@pytest.mark.parametrize('point', ['geometry', 'receipt_audio', 'receipt_binary'])
def test_cue_rejects_late_replacement(tmp_path, monkeypatch, point):
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'local executable fixture')
    target = tmp_path / 'cue.wav'
    def run(command, **kwargs):
        _wav(kwargs['output'])
    monkeypatch.setattr(music, '_run', run)
    if point == 'geometry':
        original = ffmpeg.wav_info
        def changed(path):
            info = original(path)
            replacement = path.with_name('replacement.wav')
            _wav(replacement, rate=16000)
            replacement.replace(path)
            return info
        monkeypatch.setattr(ffmpeg, 'wav_info', changed)
    else:
        original = music._atomic_json
        def changed(path, data):
            original(path, data)
            if point == 'receipt_binary':
                binary.write_bytes(b'changed executable bytes')
            else:
                _wav(path.with_name('cue.wav'), rate=16000)
        monkeypatch.setattr(music, '_atomic_json', changed)
    with pytest.raises(RuntimeError):
        music.render_sound_cue(target, cue='noise', duration=.01, seed=2, ffmpeg=binary)
    assert not target.exists() and not target.with_suffix('.sfx.json').exists()
    assert not list(tmp_path.glob('.carr-sound-cue-*'))


def test_cue_unchanged_receipt(tmp_path, monkeypatch):
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'local executable fixture')
    target = tmp_path / 'cue.wav'
    monkeypatch.setattr(music, '_run', lambda command, **kw: _wav(kw['output']))
    result = music.render_sound_cue(target, cue='click', duration=.01, seed=2, ffmpeg=binary)
    assert json.loads(result['manifest'].read_text()) == result['provenance']
    assert result['provenance']['sha256'] == music.digest_file(target)
    assert result['provenance']['ffmpeg_sha256'] == music.digest_file(binary)
    assert ffmpeg.wav_info(target).rate == 24000
