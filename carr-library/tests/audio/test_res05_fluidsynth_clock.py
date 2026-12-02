"""Bound the FluidSynth sample-clock preroll without changing other engines."""
import hashlib
from fractions import Fraction
from math import gcd, lcm
import json
from types import SimpleNamespace

import pytest

from carr_library.audio import music


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('tempo', [90, 123.5, 173.5, 123.51])
@pytest.mark.parametrize('backend', ['library', 'cli'])
@pytest.mark.parametrize('first_bar', [0, 4, 8])
def test_preroll_keeps_bar_and_output_span(tmp_path, monkeypatch, rate, tempo, backend, first_bar):
    direction = music.MusicDirection(meter='6/8')
    start = round(first_bar * rate * direction.quarter_beats * 60 / tempo)
    original = round(max(0, first_bar - 1) * rate * direction.quarter_beats * 60 / tempo)
    expected = original
    period = lcm(64 // gcd(rate, 64), Fraction(480_000_000, round(60_000_000 / tempo)).denominator)
    if backend == 'library' and period <= 32:
        expected -= expected % (rate * period)
    captured = {}

    def stop_after_midi_plan(path, **kwargs):
        captured.update(kwargs)
        raise InterruptedError('fixture: stop at MIDI plan')

    monkeypatch.setattr(music, '_write_midi', stop_after_midi_plan)
    with pytest.raises(InterruptedError, match='MIDI plan'):
        music._render_fluidsynth_chunk(
            tmp_path / 'cue.wav', first_bar=first_bar, start_frame=start, frame_count=rate,
            sample_rate=rate, tempo=tempo, mood='calm', seed=13, gain=.18,
            ffmpeg='fixture', manifest=SimpleNamespace(settings={'backend': backend}),
            cancelled=lambda: False, direction=direction)
    assert captured['first_bar'] == max(0, first_bar - 1)
    if backend == 'library' and (period is None or period > 32):
        actual = captured['start_frame']
        assert actual % 64 == 0
        assert actual * 1000 % rate == 0
        assert 0 <= original - actual < 32 * rate
        phase = Fraction(480_000_000, round(60_000_000 / tempo)) * actual / rate
        error = abs(phase - round(phase))
        step = 64
        # Independent oracle: every integer millisecond / block aligned origin.
        for other in range(original - original % step, max(-1, original - 32 * rate), -step):
            if other * 1000 % rate == 0:
                tick = Fraction(480_000_000, round(60_000_000 / tempo)) * other / rate
                other_error = abs(tick - round(tick))
                assert (error, -actual) <= (other_error, -other)
    else:
        assert captured['start_frame'] == expected
    assert captured['start_frame'] + captured['frames'] == start + rate
    assert 0 <= original - captured['start_frame'] < 32 * rate
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('engine,backend,rate,tempo,duration,changed', [
    ('fluidsynth', 'library', 24000, 123.5, 12, True),
    ('fluidsynth', 'library', 8000, 240, 12, True),
    ('fluidsynth', 'library', 48000, 173.5, 12, True),
    ('fluidsynth', 'library', 96000, 90, 20, True),
    ('fluidsynth', 'library', 24000, 123.5, 1, False),
    ('fluidsynth', 'library', 44100, 123.5, 12, True),
    ('fluidsynth', 'library', 24000, 123.51, 12, True),
    ('fluidsynth', 'library', 44100, 123.51, 12, True),
    ('fluidsynth', 'library', 24000, 123.456789, 12, True),
    ('fluidsynth', 'library', 44100, 123.51, 1, False),
    ('fluidsynth', 'cli', 44100, 123.51, 12, False),
    ('fluidsynth', 'cli', 24000, 123.5, 12, False),
    ('procedural', 'library', 24000, 123.5, 12, False),
    ('ace-step', 'library', 24000, 123.5, 12, False),
    ('musicgen', 'library', 24000, 123.5, 12, False),
])
def test_checkpoint_revision_is_scoped(tmp_path, monkeypatch, engine, backend, rate, tempo, duration, changed):
    class FixtureManifest:
        def __init__(self):
            self.engine = engine
            self.settings = {'backend': backend}
        def verify(self, **kwargs):
            pass
        def cache_identity(self):
            return {'fixture': engine, 'backend': backend}

    monkeypatch.setattr(music, 'LocalModelManifest', FixtureManifest)
    monkeypatch.setattr(music, '_music_profile', lambda *args: None)
    monkeypatch.setattr(music, '_run', lambda *args, **kwargs: b'fixture version')
    binary = tmp_path / 'fixture-executable'
    binary.write_bytes(b'local test only')
    monkeypatch.setattr(music, '_binary', lambda path: binary)

    def stop_before_render(*args, **kwargs):
        raise InterruptedError('fixture: stop before rendering')

    # Current integration checks disk capacity before creating state.json.
    # Stop at renderer dispatch, after durable score identity admission.
    from types import SimpleNamespace
    monkeypatch.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=2**50))
    for renderer in ('_render_procedural_chunk', '_render_fluidsynth_chunk',
                     '_render_musicgen_chunk', '_render_acestep_chunk'):
        monkeypatch.setattr(music, renderer, stop_before_render)
    target = tmp_path / 'cue.wav'
    options = dict(duration=duration, sample_rate=rate, tempo=tempo, engine=engine,
                   manifest=None if engine == 'procedural' else FixtureManifest(), ffmpeg=binary)
    with pytest.raises(InterruptedError, match='stop before rendering'):
        music._render_music(target, **options)
    state_path = tmp_path / 'cue.music-work' / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    assert state['settings']['version'] == ('procedural-score-2' if engine in ('procedural', 'fluidsynth') else 'procedural-score-1')
    assert ('fluidsynth_preroll_revision' in state['settings']) is changed
    if changed:
        nominal = lcm(64 // gcd(rate, 64), (Fraction(str(tempo)) * 8).denominator)
        wire = lcm(64 // gcd(rate, 64), Fraction(480_000_000, round(60_000_000 / tempo)).denominator)
        nominal = nominal if nominal <= 32 else None
        wire = wire if wire <= 32 else None
        expected = 5 if wire != nominal else (4 if wire is None else (1 if wire == 1 else 2))
        assert state['settings'].pop('fluidsynth_preroll_revision') == expected
    state['settings_sha256'] = hashlib.sha256(json.dumps(
        state['settings'], sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
    state_path.write_text(json.dumps(state), encoding='utf-8')
    old_bytes = state_path.read_bytes()
    if changed:
        with pytest.raises(ValueError, match='another score'):
            music._render_music(target, **options)
    else:
        with pytest.raises(InterruptedError, match='stop before rendering'):
            music._render_music(target, **options)
    assert state_path.read_bytes() == old_bytes
    assert not target.exists()
