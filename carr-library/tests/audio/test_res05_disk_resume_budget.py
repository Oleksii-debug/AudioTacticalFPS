"""The resume budget must charge new stages, not already accepted PCM."""
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest
from carr_library.audio import music


@pytest.mark.parametrize('rate', [8000, 16000, 24000, 48000])
@pytest.mark.parametrize('case', ['fresh-small', 'all-cached', 'one-cached', 'one-cached-small', 'assembly-drop'])
def test_music_resume_checks_remaining_disk(tmp_path, monkeypatch, rate, case):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is required')
    target = tmp_path / 'відновлення.wav'
    work = target.with_name(target.stem + '.music-work')
    state = work / 'state.json'
    frames = round(5.125 * rate)
    opts = dict(duration=5.125, tempo=240, seed=844, sample_rate=rate, ffmpeg=Path(binary).resolve())
    assembly = frames * 2 + 8 * 1024 * 1024
    remaining = (frames - 4 * rate) * 2
    accepted_count = {'fresh-small': 0, 'all-cached': 2, 'one-cached': 1,
                      'one-cached-small': 1, 'assembly-drop': 2}[case]
    if case != 'fresh-small':
        def stop(message):
            if message.startswith(f'Music chunk {accepted_count} '):
                raise InterruptedError('saved checkpoint')
        with pytest.raises(InterruptedError, match='saved checkpoint'):
            music.render_music(target, on_status=stop, **opts)
    before = state.read_bytes() if state.exists() else None
    retained = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in work.glob('part-*.wav')}
    assert len(retained) == accepted_count
    free = {'fresh-small': assembly, 'all-cached': assembly,
            'one-cached': assembly + remaining, 'one-cached-small': assembly + remaining - 1,
            'assembly-drop': assembly + frames * 2}[case]
    calls = []
    original = music._render_procedural_chunk
    def render(*args, **kwargs):
        calls.append(kwargs['frame_count'])
        return original(*args, **kwargs)
    def status(message):
        nonlocal free
        if case == 'assembly-drop' and message.startswith('Music chunk 2 '):
            free = assembly - 1
    with monkeypatch.context() as m:
        m.setattr(music, '_render_procedural_chunk', render)
        m.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=free))
        if case in ('all-cached', 'one-cached'):
            result = music.render_music(target, on_status=status, **opts)
            assert result['provenance']['reused_chunks'] == accepted_count
            assert calls == ([frames - 4 * rate] if case == 'one-cached' else [])
            assert target.exists()
        else:
            with pytest.raises(OSError, match='Insufficient free disk'):
                music.render_music(target, on_status=status, **opts)
            assert not calls and not target.exists()
            assert not target.with_suffix('.mid').exists() and not target.with_suffix('.music.json').exists()
            if case == 'fresh-small':
                assert not work.exists()
            else:
                assert state.read_bytes() == before
    for name, digest in retained.items():
        assert hashlib.sha256((work / name).read_bytes()).hexdigest() == digest
    if not target.exists():
        result = music.render_music(target, **opts)
        assert result['provenance']['reused_chunks'] == accepted_count
    reference = tmp_path / 'reference.wav'
    music.render_music(reference, **opts)
    assert reference.read_bytes() == target.read_bytes()
    assert reference.with_suffix('.mid').read_bytes() == target.with_suffix('.mid').read_bytes()
    assert json.loads(target.with_suffix('.music.json').read_text())['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
