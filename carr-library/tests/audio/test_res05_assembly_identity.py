"""An accepted score chunk must remain the one consumed by assembly/continuation."""
import hashlib
import json
from pathlib import Path
import wave

import pytest

from carr_library.audio import music
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def ffmpeg():
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Actual local music tests require FFmpeg.')
    return Path(binary).resolve()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mutate(path):
    # Change PCM bytes without changing the container or sample geometry.
    with path.open('r+b') as stream:
        stream.seek(-2, 2)
        data = stream.read(2)
        stream.seek(-2, 2)
        stream.write(bytes([data[0] ^ 1, data[1]]))


def options(ffmpeg):
    return dict(duration=5, tempo=240, seed=13, sample_rate=8000, ffmpeg=ffmpeg)


def workdir(target):
    return target.with_name(target.stem + '.music-work')


@pytest.mark.parametrize('which', ['first', 'last', 'missing', 'linked'])
def test_changed_accepted_chunk_after_status_never_publishes(tmp_path, ffmpeg, which):
    target = tmp_path / 'Музика.wav'
    work = workdir(target)
    calls = []
    def status(message):
        calls.append(message)
        if len(calls) != 2:
            return
        chunk = work / ('part-00000001.wav' if which == 'last' else 'part-00000000.wav')
        if which == 'missing':
            chunk.unlink()
        elif which == 'linked':
            other = tmp_path / 'unrelated.wav'
            other.write_bytes(chunk.read_bytes())
            chunk.unlink()
            try:
                chunk.symlink_to(other)
            except OSError:
                pytest.skip('Symlink creation unavailable in this profile.')
        else:
            mutate(chunk)
    with pytest.raises(ValueError, match='Accepted music chunk'):
        music.render_music(target, **options(ffmpeg), on_status=status)
    assert len(calls) == 2
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert len(json.loads((work / 'state.json').read_text())['chunks']) == 2


def test_changed_chunk_during_concat_never_publishes(tmp_path, ffmpeg, monkeypatch):
    target = tmp_path / 'during.wav'
    original = music._run
    calls = []
    def run(command, **kwargs):
        result = original(command, **kwargs)
        if 'concat' in command:
            calls.append(True)
            mutate(workdir(target) / 'part-00000000.wav')
        return result
    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(ValueError, match='Accepted music chunk'):
        music.render_music(target, **options(ffmpeg))
    assert calls == [True]
    assert not target.exists()
    assert not target.with_suffix('.music.json').exists()
    assert not (workdir(target) / 'assembled.partial.wav').exists()


def test_resume_regenerates_only_corrupt_independent_chunk(tmp_path, ffmpeg):
    target = tmp_path / 'resume.wav'
    work = workdir(target)
    calls = []
    def status(message):
        calls.append(message)
        if len(calls) == 2:
            mutate(work / 'part-00000000.wav')
    with pytest.raises(ValueError, match='Accepted music chunk'):
        music.render_music(target, **options(ffmpeg), on_status=status)
    keep = work / 'part-00000001.wav'
    before = digest(keep), keep.stat().st_mtime_ns
    result = music.render_music(target, **options(ffmpeg))
    assert result['provenance']['reused_chunks'] == 1
    assert before == (digest(keep), keep.stat().st_mtime_ns)
    assert result['provenance']['sha256'] == digest(target)
    assert result['frames'] == 40000


def test_unchanged_assembly_and_exact_length(tmp_path, ffmpeg):
    target = tmp_path / 'normal.wav'
    result = music.render_music(target, **options(ffmpeg))
    assert result['frames'] == 40000
    assert result['provenance']['chunks'] == 2
    assert result['provenance']['sha256'] == digest(target)
    with wave.open(str(target), 'rb') as stream:
        assert stream.getnframes() == 40000
        assert stream.getframerate() == 8000
        assert stream.getnchannels() == 1


def test_musicgen_parent_changed_before_continuation(tmp_path, ffmpeg, monkeypatch):
    target = tmp_path / 'neural-contract.wav'
    work = workdir(target)
    calls = []
    class SyntheticManifest:
        engine = 'musicgen'
        settings = {}
        license = 'synthetic contract only'
        def verify(self, **kwargs):
            pass
        def cache_identity(self):
            return {'synthetic': True}
    def fake_worker(path, *, frame_count, sample_rate, **kwargs):
        calls.append(kwargs.get('previous'))
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, sample_rate, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x01\x00' * frame_count)
    monkeypatch.setattr(music, 'LocalModelManifest', SyntheticManifest)
    monkeypatch.setattr(music, '_music_profile', lambda *args: None)
    monkeypatch.setattr(music, '_render_musicgen_chunk', fake_worker)
    def status(message):
        if len(calls) == 1:
            mutate(work / 'part-00000000.wav')
    with pytest.raises(ValueError, match='Accepted music chunk'):
        music.render_music(target, duration=26, tempo=120, seed=13, sample_rate=8000,
                           ffmpeg=ffmpeg, engine='musicgen', manifest=SyntheticManifest(), on_status=status)
    assert calls == [None]  # No inference dispatch with an invalid parent.
    assert not target.exists()


def test_cancellation_after_final_status_preserves_checkpoints(tmp_path, ffmpeg):
    target = tmp_path / 'cancelled.wav'
    calls = []
    def status(message):
        calls.append(message)
    with pytest.raises(InterruptedError):
        music.render_music(target, **options(ffmpeg), on_status=status, cancelled=lambda: len(calls) == 2)
    assert not target.exists()
    assert len(json.loads((workdir(target) / 'state.json').read_text())['chunks']) == 2


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_concat_refusal_is_not_success(tmp_path, ffmpeg, rate):
    part = tmp_path / 'part-00000000.wav'
    target = tmp_path / 'assembled.partial.wav'
    for path, sample in ((part, 777), (target, -777)):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
            stream.writeframes(sample.to_bytes(2, 'little', signed=True) * 133)
    before = part.read_bytes(), target.read_bytes()
    with pytest.raises(music.EngineUnavailable):
        music._assemble_music_chunks(ffmpeg, tmp_path, 1, target, 133, rate, lambda: False)
    assert (part.read_bytes(), target.read_bytes()) == before
    assert not list(tmp_path.glob('.music-*.concat'))


def test_concat_same_geometry_collision_never_publishes(tmp_path, ffmpeg, monkeypatch):
    target = tmp_path / 'collision.wav'
    original = music._run
    fired = []
    def run(command, **kwargs):
        if 'concat' in command:
            fired.append(True)
            with wave.open(str(command[-1]), 'wb') as stream:
                stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(b'\x11\x00' * 40000)
        return original(command, **kwargs)
    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(music.EngineUnavailable):
        music.render_music(target, **options(ffmpeg))
    assert fired == [True]
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert len(json.loads((workdir(target) / 'state.json').read_text())['chunks']) == 2


def _collision_pcm(path, rate, frames, sample=-777):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(sample.to_bytes(2, 'little', signed=True) * frames)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_procedural_render_refusal_is_not_success(tmp_path, ffmpeg, rate):
    frames = rate
    target = tmp_path / 'stage.wav'
    _collision_pcm(target, rate, frames)
    before = target.read_bytes()
    with pytest.raises(music.EngineUnavailable):
        music._render_procedural_chunk(
            target, first_bar=0, start_frame=0, frame_count=frames,
            total_frames=frames, sample_rate=rate, tempo=120, mood='calm',
            seed=13, gain=.18, ffmpeg=ffmpeg, cancelled=lambda: False,
            legacy_filter_script=music._legacy_filter_script(
                music._run([ffmpeg, '-version'])))
    assert target.read_bytes() == before
    assert not list(tmp_path.glob('.music-*.filters'))


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_chunk_conversion_refusal_is_not_success(tmp_path, ffmpeg, rate):
    source, target = tmp_path / 'raw.wav', tmp_path / 'stage.wav'
    _collision_pcm(source, rate, rate, sample=777)
    _collision_pcm(target, rate, rate)
    before = source.read_bytes(), target.read_bytes()
    with pytest.raises(music.EngineUnavailable):
        music._convert_music_chunk(source, target, frame_count=rate, sample_rate=rate,
                                   gain=.18, ffmpeg=ffmpeg, cancelled=lambda: False)
    assert (source.read_bytes(), target.read_bytes()) == before


@pytest.mark.parametrize('cue', music.SOUND_CUES)
def test_sound_cue_same_geometry_collision_never_publishes(tmp_path, ffmpeg, monkeypatch, cue):
    target = tmp_path / 'cue.wav'
    original = music._run
    fired = []

    def run(command, **kwargs):
        if 'lavfi' in command:
            fired.append(True)
            _collision_pcm(Path(command[-1]), 24000, 240)
        return original(command, **kwargs)

    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(music.EngineUnavailable):
        music.render_sound_cue(target, cue=cue, duration=.01, seed=2, ffmpeg=ffmpeg)
    assert fired == [True]
    assert not target.exists()
    assert not target.with_suffix('.sfx.json').exists()
    assert not list(tmp_path.glob('.carr-sound-cue-*'))


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_musicgen_conversion_refusal_is_not_success(tmp_path, ffmpeg, monkeypatch, rate):
    import sys
    from tests.audio.musicgen_float_fixture import float_wave
    from types import SimpleNamespace
    root = tmp_path / 'model'
    (root / 'hf-cache').mkdir(parents=True)
    manifest = SimpleNamespace(
        root=root, files=(), asset=lambda name: Path(sys.executable).resolve(),
        settings={'source_revision': music.MUSICGEN_SOURCE, 'python': 'python', 'device': 'cpu'})
    target = tmp_path / 'stage.wav'
    _collision_pcm(target, rate, rate)
    before = target.read_bytes()
    original = music._run
    fired = []

    def run(command, **kwargs):
        if 'data' in kwargs:
            request = json.loads(kwargs['data'])
            float_wave(Path(request['output']), [777 / 32768] * rate, 1, rate)
            return json.dumps(dict(engine='musicgen', frames=rate,
                                   sample_rate=rate, channels=1)).encode()
        # Let the mandatory true-peak measurement run; count only the
        # final conversion to the pre-existing destination.
        if Path(command[-1]) == target:
            fired.append(True)
        return original(command, **kwargs)

    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(music.EngineUnavailable):
        music._render_musicgen_chunk(
            target, frame_count=rate, sample_rate=rate, mood='calm', tempo=90,
            seed=1, gain=.5, ffmpeg=ffmpeg, manifest=manifest, previous=None,
            cancelled=lambda: False)
    assert fired == [True]
    assert target.read_bytes() == before
    assert not list(tmp_path.glob('.musicgen-*'))


@pytest.mark.parametrize('fade_in,fade_out', [(.1, 0), (0, .1), (.1, .1)])
def test_transition_collision_never_publishes_and_resume_reuses_chunks(
        tmp_path, ffmpeg, monkeypatch, fade_in, fade_out):
    from carr_library.audio.models import MusicDirection
    target = tmp_path / 'transition.wav'
    direction = MusicDirection(fade_in=fade_in, fade_out=fade_out)
    original = music._run
    fired = []

    def run(command, **kwargs):
        if Path(command[-1]).name == 'faded.partial.wav':
            fired.append(True)
            _collision_pcm(Path(command[-1]), 8000, 40000)
        return original(command, **kwargs)

    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(music.EngineUnavailable):
        music.render_music(target, direction=direction, **options(ffmpeg))
    assert fired == [True]
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    work = workdir(target)
    assert not (work / 'faded.partial.wav').exists()
    state = json.loads((work / 'state.json').read_text())
    assert len(state['chunks']) == 2
    chunks = sorted(work.glob('part-*.wav'))
    before = [(digest(p), p.stat().st_mtime_ns) for p in chunks]
    assert len(before) == 2
    monkeypatch.setattr(music, '_run', original)
    result = music.render_music(target, direction=direction, **options(ffmpeg))
    assert result['provenance']['reused_chunks'] == 2
    assert result['frames'] == 40000
    assert result['provenance']['sha256'] == digest(target)
    assert before == [(digest(p), p.stat().st_mtime_ns) for p in chunks]


@pytest.mark.parametrize('fade', [False, True])
def test_same_geometry_concat_output_tamper_rejected(tmp_path, ffmpeg, monkeypatch, fade):
    """Actual FFmpeg concat, with one PCM sample changed after child exit."""
    from carr_library.audio.models import MusicDirection
    target = tmp_path / 'changed.wav'
    work = workdir(target)
    run = music._run
    fired = []

    def intercept(command, **kwargs):
        result = run(command, **kwargs)
        if 'concat' in command:
            fired.append(True)
            mutate(Path(command[-1]))
        return result

    opts = options(ffmpeg)
    if fade:
        opts['direction'] = MusicDirection(fade_in=.1)
    monkeypatch.setattr(music, '_run', intercept)
    with pytest.raises(ValueError, match='Assembled music PCM differs from accepted chunks'):
        music.render_music(target, **opts)
    assert fired == [True]
    assert not target.exists() and not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert not (work / 'assembled.partial.wav').exists()
    parts = sorted(work.glob('part-*.wav'))
    assert len(parts) == 2
    before = [(digest(p), p.stat().st_mtime_ns) for p in parts]
    monkeypatch.setattr(music, '_run', run)
    result = music.render_music(target, **opts)
    assert result['provenance']['reused_chunks'] == 2
    assert before == [(digest(p), p.stat().st_mtime_ns) for p in parts]
    if not fade:
        with wave.open(str(target), 'rb') as stream:
            actual = stream.readframes(stream.getnframes())
        expected = bytearray()
        for part in parts:
            with wave.open(str(part), 'rb') as stream:
                expected.extend(stream.readframes(stream.getnframes()))
        assert actual == expected


def test_untransformed_assembly_digest_survives_late_observer(tmp_path, ffmpeg, monkeypatch):
    target = tmp_path / 'late.wav'
    assembled = workdir(target) / 'assembled.partial.wav'
    verify = music._verify_music_assembly
    ready = False
    fired = False

    def observed(*args, **kwargs):
        nonlocal ready
        result = verify(*args, **kwargs)
        ready = True
        return result

    def observer():
        nonlocal fired
        if ready and not fired and assembled.exists():
            mutate(assembled)
            fired = True
        return False

    monkeypatch.setattr(music, '_verify_music_assembly', observed)
    with pytest.raises(ValueError, match='Assembled music changed before publication'):
        music.render_music(target, cancelled=observer, **options(ffmpeg))
    assert fired and not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert len(json.loads((workdir(target) / 'state.json').read_text())['chunks']) == 2


@pytest.mark.parametrize('which', ['raw_before_fade', 'faded_after_native'])
def test_fade_cannot_adopt_late_observer_pcm(tmp_path, ffmpeg, monkeypatch, which):
    """Use actual FFmpeg; preserve the accepted chunks on either refusal."""
    from carr_library.audio.models import MusicDirection
    target = tmp_path / 'late-fade.wav'
    work = workdir(target)
    verify = music._verify_music_assembly
    native_run = music._run
    ready = False
    fired = False

    def observed(*args, **kwargs):
        nonlocal ready
        result = verify(*args, **kwargs)
        if which == 'raw_before_fade':
            ready = True
        return result

    def run(command, **kwargs):
        nonlocal ready
        result = native_run(command, **kwargs)
        if which == 'faded_after_native' and Path(command[-1]).name == 'faded.partial.wav':
            ready = True
        return result

    def observer():
        nonlocal fired
        candidate = work / ('assembled.partial.wav' if which == 'raw_before_fade' else 'faded.partial.wav')
        if ready and not fired and candidate.exists():
            mutate(candidate)
            fired = True
        return False

    monkeypatch.setattr(music, '_verify_music_assembly', observed)
    monkeypatch.setattr(music, '_run', run)
    opts = dict(options(ffmpeg), direction=MusicDirection(fade_in=.1, fade_out=.1))
    with pytest.raises(ValueError, match='Assembled music changed before or during transition processing|Faded music changed before publication'):
        music.render_music(target, cancelled=observer, **opts)
    assert fired
    assert not target.exists() and not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert not (work / 'faded.partial.wav').exists()
    parts = sorted(work.glob('part-*.wav'))
    assert len(parts) == 2
    before = [(digest(p), p.stat().st_mtime_ns) for p in parts]
    result = music.render_music(target, **opts)
    assert result['provenance']['reused_chunks'] == 2
    assert result['provenance']['sha256'] == digest(target)
    assert before == [(digest(p), p.stat().st_mtime_ns) for p in parts]
