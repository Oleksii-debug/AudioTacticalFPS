"""The worker's checked PCM must remain identical until cache admission."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

import pytest
from carr_library.audio import music, music_binary
from carr_library.audio.runtime import resolve_ffmpeg


def change_sample(path):
    with path.open('r+b') as stream:
        stream.seek(-2, 2)
        sample = stream.read(2)
        stream.seek(-2, 2)
        stream.write(bytes([sample[0] ^ 1, sample[1]]))


@pytest.mark.parametrize('boundary', ['geometry', 'binary'])
@pytest.mark.parametrize('chunk_index', [0, 1])
def test_mutated_partial_never_becomes_checkpoint(tmp_path, monkeypatch, boundary, chunk_index):
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Installed FFmpeg required')
    target = tmp_path / 'music.wav'
    work = tmp_path / 'music.music-work'
    partial = work / f'part-{chunk_index:08d}.partial.wav'
    original_wave_frames = music._wave_frames
    original_guard = music_binary.music_binary_guard
    changed = []

    def mutate(path):
        if Path(path) == partial and partial.is_file() and not changed:
            change_sample(partial)
            changed.append(True)

    def wave_frames(path):
        result = original_wave_frames(path)
        if boundary == 'geometry':
            mutate(path)
        return result

    @contextmanager
    def guard(*args, **kwargs):
        with original_guard(*args, **kwargs) as (digest, check, finish):
            def check_and_change():
                check()
                if boundary == 'binary':
                    mutate(partial)
            yield digest, check_and_change, finish

    opts = dict(duration=5, sample_rate=8000, tempo=240, seed=941, ffmpeg=Path(binary).resolve())
    monkeypatch.setattr(music, '_wave_frames', wave_frames)
    monkeypatch.setattr(music_binary, 'music_binary_guard', guard)
    with pytest.raises((ValueError, RuntimeError), match='changed|Changed'):
        music.render_music(target, **opts)
    assert changed
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert not partial.exists()
    assert not (work / f'part-{chunk_index:08d}.wav').exists()
    state = json.loads((work / 'state.json').read_text())
    assert set(state['chunks']) == {str(i) for i in range(chunk_index)}
    previous = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in work.glob('part-*.wav')}
    monkeypatch.setattr(music, '_wave_frames', original_wave_frames)
    monkeypatch.setattr(music_binary, 'music_binary_guard', original_guard)
    result = music.render_music(target, **opts)
    assert result['provenance']['reused_chunks'] == chunk_index
    assert result['provenance']['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert all(hashlib.sha256((work / name).read_bytes()).hexdigest() == digest
               for name, digest in previous.items())


@pytest.mark.parametrize('chunk_index', [0, 1])
def test_cancel_after_binary_check_does_not_admit_chunk(tmp_path, monkeypatch, chunk_index):
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Installed FFmpeg required')
    target = tmp_path / 'music.wav'
    work = tmp_path / 'music.music-work'
    partial = work / f'part-{chunk_index:08d}.partial.wav'
    original_guard = music_binary.music_binary_guard
    stopped = []

    @contextmanager
    def guard(*args, **kwargs):
        with original_guard(*args, **kwargs) as (digest, check, finish):
            def check_and_stop():
                check()
                if partial.is_file():
                    stopped.append(True)
            yield digest, check_and_stop, finish

    monkeypatch.setattr(music_binary, 'music_binary_guard', guard)
    opts = dict(duration=5, sample_rate=8000, tempo=240, seed=942, ffmpeg=Path(binary).resolve())
    with pytest.raises(InterruptedError, match='cancelled'):
        music.render_music(target, cancelled=lambda: bool(stopped), **opts)
    assert stopped and not target.exists() and not partial.exists()
    assert not (work / f'part-{chunk_index:08d}.wav').exists()
    state = json.loads((work / 'state.json').read_text())
    assert set(state['chunks']) == {str(i) for i in range(chunk_index)}
    monkeypatch.setattr(music_binary, 'music_binary_guard', original_guard)
    result = music.render_music(target, **opts)
    assert result['provenance']['reused_chunks'] == chunk_index
