"""Synthetic CLI contract checks, not actual FluidSynth CLI inference."""
from pathlib import Path
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio import music

RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)


def fixture_wave(path, rate, frames, channels=2):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b'\x11\x00' * frames * channels)


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('first_bar', (0, 4))
@pytest.mark.parametrize('case', ('exact', 'long_tail', 'short_one', 'short_20ms', 'wrong_rate', 'bad_header'))
def test_fluidsynth_cli_requires_full_requested_pcm(tmp_path, monkeypatch, rate, first_bar, case):
    # At tempo 120, one 4/4 bar spans two seconds. Include actual preroll in the contract.
    start = first_bar * rate * 2
    preroll = rate * 2 if first_bar else 0
    frames = rate // 8
    needed = frames + preroll
    target = tmp_path / 'output.wav'
    manifest = SimpleNamespace(settings={'backend':'cli','runtime_version':'2.4.4',
        'executable':'fluidsynth','soundfont':'fixture.sf2'}, asset=lambda name: tmp_path / name)
    conversions = []
    def run(command, **kwargs):
        if '--version' in command:
            return b'FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4\n'
        if '-F' in command:
            raw = Path(command[command.index('-F')+1])
            if case == 'bad_header':
                raw.write_bytes(b'not a wave')
                return b''
            out_rate = (16000 if rate == 8000 else 8000) if case == 'wrong_rate' else rate
            # Wrong rate still has sufficient wall-clock duration, so the former converter accepts it.
            out_frames = {'exact':needed, 'long_tail':needed+rate, 'short_one':needed-1,
                'short_20ms':needed-max(1,rate//50), 'wrong_rate':round(needed*out_rate/rate)+out_rate}[case]
            fixture_wave(raw, out_rate, out_frames)
            return b''
        conversions.append(command)
        Path(command[-1]).write_bytes(b'converted fixture')
        return b''
    def fake_score(path, **kwargs):
        assert kwargs['frames'] == needed
        Path(path).write_bytes(b'synthetic midi')
    monkeypatch.setattr(music, '_binary', str)
    monkeypatch.setattr(music, '_run', run)
    monkeypatch.setattr(music, '_write_midi', fake_score)
    kwargs = dict(first_bar=first_bar,start_frame=start,frame_count=frames,sample_rate=rate,
        tempo=120,mood='calm',seed=42,gain=.2,ffmpeg='synthetic-ffmpeg',manifest=manifest,cancelled=lambda:False)
    if case in ('exact','long_tail'):
        music._render_fluidsynth_chunk(target, **kwargs)
        assert len(conversions)==1 and target.read_bytes()==b'converted fixture'
        filters=conversions[0][conversions[0].index('-af')+1]
        assert f'atrim=start_sample={preroll}' in filters
        assert f'atrim=end_sample={frames}' in filters
    else:
        with pytest.raises(ValueError):
            music._render_fluidsynth_chunk(target, **kwargs)
        assert not conversions and not target.exists()
    assert list(tmp_path.glob('.fluidsynth-*')) == []


@pytest.mark.parametrize('rate', RATES)
def test_cli_cancelled_after_worker_returns_does_not_convert(tmp_path, monkeypatch, rate):
    target = tmp_path / 'output.wav'
    manifest = SimpleNamespace(settings={'backend':'cli','runtime_version':'2.4.4',
        'executable':'fluidsynth','soundfont':'fixture.sf2'}, asset=lambda name: tmp_path / name)
    cancelled = False
    def run(command, **kwargs):
        nonlocal cancelled
        if '--version' in command:
            return b'FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4\n'
        if '-F' in command:
            fixture_wave(Path(command[command.index('-F')+1]), rate, rate)
            cancelled = True
            return b''
        pytest.fail('A cancelled CLI result must not reach conversion')
    monkeypatch.setattr(music, '_binary', str)
    monkeypatch.setattr(music, '_run', run)
    monkeypatch.setattr(music, '_write_midi', lambda path, **kwargs: Path(path).write_bytes(b'fixture'))
    with pytest.raises(InterruptedError):
        music._render_fluidsynth_chunk(target, first_bar=0, start_frame=0, frame_count=rate,
            sample_rate=rate, tempo=120, mood='calm', seed=0, gain=.2, ffmpeg='fixture',
            manifest=manifest, cancelled=lambda:cancelled)
    assert not target.exists() and not list(tmp_path.glob('.fluidsynth-*'))


@pytest.mark.parametrize('backend', ['cli', 'default', 'library', 'procedural'])
def test_cli_geometry_revision_prevents_legacy_chunk_reuse(tmp_path, monkeypatch, backend):
    import hashlib
    import json

    class Model:
        engine = 'fluidsynth'
        settings = {} if backend == 'default' else {'backend': backend}
        def verify(self, **kwargs):
            pass
        def cache_identity(self):
            return {'synthetic': 'checkpoint-identity'}

    monkeypatch.setattr(music, 'LocalModelManifest', Model)
    monkeypatch.setattr(music, '_music_profile', lambda *args: None)
    binary = tmp_path / 'fixture-ffmpeg'
    binary.write_bytes(b'fixture executable identity')
    monkeypatch.setattr(music, '_run', lambda *args, **kwargs: b'synthetic version')
    calls = []
    def stop(*args, **kwargs):
        calls.append(True)
        raise InterruptedError('Stop after checkpoint creation')
    monkeypatch.setattr(music, '_render_fluidsynth_chunk', stop)
    monkeypatch.setattr(music, '_render_procedural_chunk', stop)
    target = tmp_path / 'target.wav'
    kwargs = dict(duration=1, sample_rate=8000, tempo=120, seed=2, ffmpeg=binary,
                  engine='procedural' if backend == 'procedural' else 'fluidsynth',
                  manifest=None if backend == 'procedural' else Model())
    with pytest.raises(InterruptedError, match='Stop after checkpoint'):
        music.render_music(target, **kwargs)
    state_path = tmp_path/'target.music-work/state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    cli = backend in ('cli', 'default')
    assert state['settings'].get('fluidsynth_cli_pcm_revision') == (1 if cli else None)
    state['settings'].pop('fluidsynth_cli_pcm_revision', None)
    state['settings_sha256'] = hashlib.sha256(json.dumps(
        state['settings'], sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    state_path.write_text(json.dumps(state), encoding='utf-8')
    prior = state_path.read_bytes()
    if cli:
        with pytest.raises(ValueError, match='another score'):
            music.render_music(target, **kwargs)
        assert calls == [True] and state_path.read_bytes() == prior
    else:
        with pytest.raises(InterruptedError, match='Stop after checkpoint'):
            music.render_music(target, **kwargs)
        assert calls == [True, True]
    assert not target.exists()


@pytest.mark.parametrize('backend', ['cli', 'default', 'library', 'procedural'])
def test_cli_version_revision_prevents_legacy_chunk_reuse(tmp_path, monkeypatch, backend):
    import hashlib
    import json

    class Model:
        engine = 'fluidsynth'
        settings = {} if backend == 'default' else {'backend': backend}
        def verify(self, **kwargs):
            pass
        def cache_identity(self):
            return {'synthetic': 'checkpoint-identity'}

    monkeypatch.setattr(music, 'LocalModelManifest', Model)
    monkeypatch.setattr(music, '_music_profile', lambda *args: None)
    binary = tmp_path / 'fixture-ffmpeg'
    binary.write_bytes(b'fixture executable identity')
    monkeypatch.setattr(music, '_run', lambda *args, **kwargs: b'synthetic version')
    calls = []
    def stop(*args, **kwargs):
        calls.append(True)
        raise InterruptedError('Stop after checkpoint creation')
    monkeypatch.setattr(music, '_render_fluidsynth_chunk', stop)
    monkeypatch.setattr(music, '_render_procedural_chunk', stop)
    target = tmp_path / 'target.wav'
    kwargs = dict(duration=1, sample_rate=8000, tempo=120, seed=2, ffmpeg=binary,
                  engine='procedural' if backend == 'procedural' else 'fluidsynth',
                  manifest=None if backend == 'procedural' else Model())
    with pytest.raises(InterruptedError, match='Stop after checkpoint'):
        music.render_music(target, **kwargs)
    state_path = tmp_path/'target.music-work/state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    cli = backend in ('cli', 'default')
    assert state['settings'].get('fluidsynth_cli_version_revision') == (1 if cli else None)
    state['settings'].pop('fluidsynth_cli_version_revision', None)
    state['settings_sha256'] = hashlib.sha256(json.dumps(
        state['settings'], sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    state_path.write_text(json.dumps(state), encoding='utf-8')
    prior = state_path.read_bytes()
    if cli:
        with pytest.raises(ValueError, match='another score'):
            music.render_music(target, **kwargs)
        assert calls == [True] and state_path.read_bytes() == prior
    else:
        with pytest.raises(InterruptedError, match='Stop after checkpoint'):
            music.render_music(target, **kwargs)
        assert calls == [True, True]
    assert not target.exists()
