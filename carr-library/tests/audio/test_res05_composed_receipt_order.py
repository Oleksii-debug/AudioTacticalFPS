"""Final binary verification must precede retained companion admission."""
from contextlib import contextmanager
import json
from pathlib import Path

import pytest
from carr_library.audio import music, music_binary
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('companion', ['midi', 'manifest'])
def test_final_binary_verification_cannot_hide_receipt_change(tmp_path, monkeypatch, companion):
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        pytest.skip('Requires installed local FFmpeg.')
    target = tmp_path / 'music.wav'
    options = dict(duration=.2, sample_rate=8000, tempo=120, seed=3,
                   ffmpeg=Path(ffmpeg).resolve())
    result = music.render_music(target, **options)
    target.unlink()
    path = result[companion]
    original_guard = music_binary.music_binary_guard
    changed = []

    @contextmanager
    def guard(*args, **kwargs):
        with original_guard(*args, **kwargs) as (digest, check, finish):
            def finish_and_change():
                finish()
                if companion == 'midi':
                    raw = path.read_bytes()
                    path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
                else:
                    value = json.loads(path.read_text())
                    value['seed'] = 99
                    path.write_text(json.dumps(value))
                changed.append(path.read_bytes())
            yield digest, check, finish_and_change

    monkeypatch.setattr(music_binary, 'music_binary_guard', guard)
    with pytest.raises(FileExistsError):
        music.render_music(target, **options)
    assert changed and not target.exists()
    assert path.read_bytes() == changed[0]
