"""Preserve the accepted score and unrelated scratch names during composition."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import wave

import pytest
from carr_library.audio import music, music_binary
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def ffmpeg():
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Installed FFmpeg required')
    return Path(binary).resolve()


def test_assembled_pcm_change_during_final_binary_check_is_rejected(tmp_path, monkeypatch, ffmpeg):
    target = tmp_path / 'music.wav'
    work = tmp_path / 'music.music-work'
    original_guard = music_binary.music_binary_guard
    changed = []

    @contextmanager
    def guard(*args, **kwargs):
        with original_guard(*args, **kwargs) as (digest, check, finish):
            def finish_and_change():
                finish()
                path = work / 'assembled.partial.wav'
                with path.open('r+b') as stream:
                    stream.seek(-2, 2)
                    data = stream.read(2)
                    stream.seek(-2, 2)
                    stream.write(bytes([data[0] ^ 1, data[1]]))
                changed.append(True)
            yield digest, check, finish_and_change

    monkeypatch.setattr(music_binary, 'music_binary_guard', guard)
    opts = dict(duration=5, sample_rate=8000, tempo=240, seed=3, ffmpeg=ffmpeg)
    with pytest.raises(ValueError, match='Assembled music changed'):
        music.render_music(target, **opts)
    assert changed and not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert not (work / 'assembled.partial.wav').exists()
    parts = sorted(work.glob('part-*.wav'))
    assert len(parts) == 2
    before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in parts]
    monkeypatch.setattr(music_binary, 'music_binary_guard', original_guard)
    result = music.render_music(target, **opts)
    assert result['provenance']['reused_chunks'] == 2
    assert before == [hashlib.sha256(p.read_bytes()).hexdigest() for p in parts]
    assert result['provenance']['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()


def test_unrelated_playlist_is_never_overwritten(tmp_path, ffmpeg):
    target = tmp_path / 'music.wav'
    work = tmp_path / 'music.music-work'
    work.mkdir()
    playlist = work / 'segments.txt'
    playlist.write_bytes(b'unrelated local notes')
    music.render_music(target, duration=.2, sample_rate=8000, ffmpeg=ffmpeg)
    assert playlist.read_bytes() == b'unrelated local notes'
    assert not list(work.glob('.music-*.concat'))


def test_fractional_rounded_tail_does_not_dispatch_zero_frames(tmp_path, ffmpeg):
    target = tmp_path / 'music.wav'
    frames = round(8000 * 16 * 60 / 139)
    result = music.render_music(target, duration=frames / 8000, tempo=139,
                                sample_rate=8000, seed=3, ffmpeg=ffmpeg)
    assert result['provenance']['chunks'] == 1
    assert result['frames'] == frames
    with wave.open(str(target), 'rb') as stream:
        assert stream.getnframes() == frames


@pytest.mark.parametrize('suffix', ['.wav', '.WAV', '.WaV'])
def test_shared_work_uses_one_lock(tmp_path, monkeypatch, suffix):
    from filelock import FileLock
    def unexpected(*args, **kwargs):
        pytest.fail('A second worker must not reach rendering.')
    monkeypatch.setattr(music, '_render_music', unexpected)
    with FileLock(tmp_path / 'cue.wav.music.lock', timeout=0):
        with pytest.raises(RuntimeError, match='already rendering'):
            music.render_music(tmp_path / ('cue' + suffix), duration=1, ffmpeg='unused')


@pytest.mark.parametrize('failure', ['nan', 'fsync'])
@pytest.mark.parametrize('existing', [False, True])
def test_atomic_checkpoint_failure_leaves_no_temporary_file(tmp_path, monkeypatch, failure, existing):
    import os
    target = tmp_path / 'state.json'
    if existing:
        target.write_bytes(b'{"old": true}')
    def fail(*args):
        raise OSError('synthetic disk failure')
    if failure == 'fsync':
        monkeypatch.setattr(os, 'fsync', fail)
    with pytest.raises(ValueError if failure == 'nan' else OSError):
        music._atomic_json(target, {'new': float('nan') if failure == 'nan' else 1})
    assert sorted(p.name for p in tmp_path.iterdir()) == (['state.json'] if existing else [])
    if existing:
        assert target.read_bytes() == b'{"old": true}'
