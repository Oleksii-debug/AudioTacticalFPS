"""Do not adopt a live sound-cue receipt while another producer holds the stem."""
import hashlib
from pathlib import Path

import pytest
from carr_library.audio import music
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture(scope='module')
def binary():
    value = resolve_ffmpeg()
    if not value:
        pytest.skip('Installed FFmpeg required')
    return Path(value).resolve()


def cue(path, binary, kind='click', **kw):
    return music.render_sound_cue(path, cue=kind, duration=.05, seed=17, ffmpeg=binary, **kw)


@pytest.mark.parametrize('kind', ['door', 'click', 'chime', 'noise'])
@pytest.mark.parametrize('extension', ['.wav', '.WAV'])
def test_competing_cue_cannot_adopt_live_receipt(tmp_path, monkeypatch, binary, kind, extension):
    target = tmp_path / 'effect.wav'
    competitor = target.with_suffix(extension)
    original = music.publish_noreplace
    blocked = []

    def publish(source, destination, **kwargs):
        original(source, destination, **kwargs)
        if Path(destination) == target.with_suffix('.sfx.json'):
            with pytest.raises(RuntimeError, match='already rendering'):
                cue(competitor, binary, kind)
            blocked.append(True)

    monkeypatch.setattr(music, 'publish_noreplace', publish)
    result = cue(target, binary, kind)
    assert blocked == [True]
    assert result['manifest'].is_file()
    assert hashlib.sha256(target.read_bytes()).hexdigest() == result['provenance']['sha256']
    if competitor.exists():
        assert competitor.samefile(target)
