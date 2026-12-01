"""FFmpeg music scratch ownership; synthetic runner and optional actual PCM."""
import os
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import music
from carr_library.audio.runtime import resolve_ffmpeg


def invoke(kind, root, monkeypatch, runner, ffmpeg='ffmpeg', legacy_filter_script=False):
    monkeypatch.setattr(music, '_run', runner)
    monkeypatch.setattr(music, '_notes_for_bars', lambda *args, **kwargs: [
        SimpleNamespace(start=0, end=8000, pitch=69, velocity=60)])
    target = root / 'part-00000000.partial.wav'
    if kind == 'filters':
        music._render_procedural_chunk(target, first_bar=0, start_frame=0, frame_count=8000,
            total_frames=8000, sample_rate=8000, tempo=90, mood='calm', seed=1, gain=.2,
            ffmpeg=ffmpeg, cancelled=lambda: False, legacy_filter_script=legacy_filter_script)
    else:
        music._assemble_music_chunks(ffmpeg, root, 2, target, 16000, 8000, lambda: False)


@pytest.mark.parametrize('kind', ['filters', 'concat'])
@pytest.mark.parametrize('existing', ['absent', 'regular', 'hardlink', 'symlink'])
@pytest.mark.parametrize('outcome', ['success', 'cancel'])
def test_scratch_ownership(tmp_path, monkeypatch, kind, existing, outcome):
    root = tmp_path / 'Музика з пробілами'
    root.mkdir()
    legacy = root / ('part-00000000.partial.filters' if kind == 'filters' else 'segments.txt')
    original = tmp_path / 'owner.txt'
    original.write_bytes(b'owner source')
    if existing == 'regular':
        legacy.write_bytes(b'owner source')
    elif existing in ('hardlink', 'symlink'):
        try:
            if existing == 'hardlink':
                os.link(original, legacy)
            else:
                legacy.symlink_to(original)
        except OSError:
            pytest.skip('This test filesystem does not permit the requested link.')
    seen = []
    def runner(command, **kwargs):
        option = '-/filter_complex' if kind == 'filters' else '-i'
        path = Path(command[command.index(option)+1])
        seen.append(path)
        assert path.parent == root
        if kind == 'concat':
            assert path.read_text() == "file 'part-00000000.wav'\nfile 'part-00000001.wav'\n"
        else:
            assert '[music]' in path.read_text()
        if outcome == 'cancel':
            raise InterruptedError('test stop')
    if outcome == 'cancel':
        with pytest.raises(InterruptedError):
            invoke(kind, root, monkeypatch, runner)
    else:
        invoke(kind, root, monkeypatch, runner)
    assert original.read_bytes() == b'owner source'
    if existing != 'absent':
        assert legacy.read_bytes() == b'owner source'
        assert legacy.is_symlink() == (existing == 'symlink')
        if existing == 'hardlink':
            assert os.path.samefile(original, legacy)
    else:
        assert not legacy.exists()
    assert seen and not seen[0].exists()
    assert set(root.iterdir()) == ({legacy} if existing != 'absent' else set())


@pytest.mark.parametrize('kind', ['filters', 'concat'])
def test_actual_music_scratch_pcm(tmp_path, monkeypatch, kind):
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        pytest.skip('Actual local PCM test requires FFmpeg.')
    if kind == 'concat':
        for i in range(2):
            with wave.open(str(tmp_path / f'part-{i:08d}.wav'), 'wb') as stream:
                stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(b'\x20\x01' * 8000)
    build = music._run([ffmpeg, '-version'], timeout=15)
    invoke(kind, tmp_path, monkeypatch, music._run, ffmpeg=ffmpeg,
           legacy_filter_script=music._legacy_filter_script(build))
    with wave.open(str(tmp_path / 'part-00000000.partial.wav')) as stream:
        assert stream.getnframes() == (8000 if kind == 'filters' else 16000)
        assert stream.getframerate() == 8000 and stream.getnchannels() == 1
        assert any(stream.readframes(1000))
    assert not list(tmp_path.glob('.music-*'))


def test_render_preserves_preexisting_scratch_names(tmp_path):
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        pytest.skip('Actual local music test requires FFmpeg.')
    work = tmp_path / 'cue.music-work'
    work.mkdir()
    legacy = (work / 'segments.txt', work / 'part-00000000.partial.filters')
    for path in legacy:
        path.write_bytes(b'independent file')
    result = music.render_music(tmp_path / 'cue.wav', duration=1, sample_rate=8000, ffmpeg=ffmpeg)
    assert result['frames'] == 8000
    assert all(path.read_bytes() == b'independent file' for path in legacy)
    assert not list(work.glob('.music-*'))


# RES-15: exercise composition with the shared RIFF validator and distinguish
# two actual input signals (not merely a nonzero output).
@pytest.mark.parametrize('name', ['ASCII', 'Українська папка'])
def test_composed_concat_exact_pcm(tmp_path, name):
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        pytest.skip('Actual local PCM test requires FFmpeg.')
    work = tmp_path / name
    work.mkdir()
    legacy = work / 'segments.txt'
    legacy.write_bytes(b'unrelated')
    samples = [(123, 800), (-456, 400)]
    expected = b''
    for index, (value, frames) in enumerate(samples):
        data = value.to_bytes(2, 'little', signed=True) * frames
        expected += data
        with wave.open(str(work / f'part-{index:08d}.wav'), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(data)
    output = work / 'result.wav'
    music._assemble_music_chunks(ffmpeg, work, 2, output, 1200, 8000, lambda: False)
    assert music._wave_frames(output) == dict(
        frames=1200, sample_rate=8000, channels=1, sample_width=2)
    with wave.open(str(output), 'rb') as stream:
        assert stream.readframes(1200) == expected
    assert legacy.read_bytes() == b'unrelated'
    assert not list(work.glob('.music-*'))


def test_nested_scratch_contexts_own_distinct_files(tmp_path):
    with music._temporary_music_text(tmp_path, suffix='.concat', text='one') as first:
        with music._temporary_music_text(tmp_path, suffix='.concat', text='two') as second:
            assert first != second
            assert first.read_text() == 'one'
            assert second.read_text() == 'two'
        assert not second.exists()
        assert first.exists()
    assert not first.exists()


def test_scratch_ascii_failure_cleans_up(tmp_path):
    with pytest.raises(UnicodeEncodeError):
        with music._temporary_music_text(tmp_path, suffix='.filters', text='українська'):
            pytest.fail('Invalid ASCII must not be yielded.')
    assert not list(tmp_path.iterdir())
