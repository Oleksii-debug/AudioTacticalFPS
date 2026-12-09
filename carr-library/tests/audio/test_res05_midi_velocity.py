"""MIDI velocity zero denotes Note Off, not an inaudible Note On."""
from collections import Counter
import struct

import pytest
from carr_library.audio.models import MusicDirection
from carr_library.audio.music import _notes_for_bars, _write_midi


def _events(path):
    data = path.read_bytes()
    assert data[:14] == b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480)
    assert data[14:18] == b'MTrk'
    assert int.from_bytes(data[18:22], 'big') == len(data) - 22
    offset, tick = 22, 0
    while offset < len(data):
        delta = 0
        for _ in range(4):
            value = data[offset]
            offset += 1
            delta = (delta << 7) | (value & 127)
            if value < 128:
                break
        else:
            raise AssertionError('Invalid MIDI delta')
        tick += delta
        status = data[offset]
        offset += 1
        if status == 255:
            kind, length = data[offset:offset+2]
            offset += 2
            payload = data[offset:offset+length]
            offset += length
            if kind == 47:
                assert not payload and offset == len(data)
                yield tick, 'end', None
                return
        elif status in (192, 193):
            offset += 1
        else:
            assert status in (128, 129, 144, 145)
            pitch, velocity = data[offset:offset+2]
            offset += 2
            yield tick, status, (pitch, velocity)
    raise AssertionError('Missing end-of-track')


@pytest.mark.parametrize('meter', ['3/4', '4/4', '6/8'])
@pytest.mark.parametrize('mood', ['calm', 'bright'])
@pytest.mark.parametrize('intensity', [0, .005, .008, .01, .012, .5, 1])
@pytest.mark.parametrize('first_bar', [0, 4])
def test_midi_omits_zero_velocity_but_preserves_positive_events_and_time(
        tmp_path, meter, mood, intensity, first_bar):
    rate, tempo, seed = 8000, 120, 13
    direction = MusicDirection(meter=meter, intensity=intensity, genre='electronic')
    bar_frames = round(rate * direction.quarter_beats * 60 / tempo)
    start = first_bar * bar_frames
    frames = 2 * bar_frames + rate // 2
    notes = _notes_for_bars(first_bar, 3, sample_rate=rate, tempo=tempo,
                            mood=mood, seed=seed, total_frames=start+frames,
                            direction=direction)
    expected = Counter((n.channel, n.pitch, n.velocity) for n in notes if n.velocity > 0)
    path = tmp_path / 'score.mid'
    _write_midi(path, frames=frames, sample_rate=rate, tempo=tempo, mood=mood,
                seed=seed, cancelled=lambda: False, first_bar=first_bar,
                start_frame=start, direction=direction)
    actual, active = Counter(), set()
    events = list(_events(path))
    assert events[-1] == (round(frames/rate*tempo/60*480), 'end', None)
    for tick, status, data in events[:-1]:
        pitch, velocity = data
        key = status & 15, pitch
        if status & 240 == 144:
            assert velocity > 0, 'MIDI Note On with velocity 0 actually denotes Note Off'
            assert key not in active
            active.add(key)
            actual[(*key, velocity)] += 1
        else:
            assert key in active, 'Unmatched Note Off'
            active.remove(key)
    assert not active and actual == expected


@pytest.mark.parametrize('mood', ['calm', 'bright'])
@pytest.mark.parametrize('intensity,changed', [(0, True), (.01, True), (.012, False), (.5, False)])
def test_legacy_checkpoint_identity_changes_only_for_affected_midi(
        tmp_path, monkeypatch, mood, intensity, changed):
    import hashlib
    import json
    from carr_library.audio import music

    binary = tmp_path / 'fixture-executable'
    binary.write_bytes(b'local test only')
    target = tmp_path / 'cue.wav'
    direction = MusicDirection(intensity=intensity)
    monkeypatch.setattr(music, '_run', lambda *args, **kwargs: b'fixture version')

    def stop_after_admission(*args, **kwargs):
        raise InterruptedError('fixture: stop before rendering')

    # Current integration checks disk capacity before creating state.json.
    # Stop at renderer dispatch, after durable score identity admission.
    from types import SimpleNamespace
    monkeypatch.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=2**50))
    for renderer in ('_render_procedural_chunk', '_render_fluidsynth_chunk',
                     '_render_musicgen_chunk', '_render_acestep_chunk'):
        monkeypatch.setattr(music, renderer, stop_after_admission)
    options = dict(duration=1, ffmpeg=binary, mood=mood, direction=direction)
    with pytest.raises(InterruptedError, match='stop before rendering'):
        music._render_music(target, **options)
    state_path = tmp_path / 'cue.music-work' / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    assert ('midi_velocity_revision' in state['settings']) is changed
    if changed:
        assert state['settings'].pop('midi_velocity_revision') == 1
    state['settings_sha256'] = hashlib.sha256(json.dumps(
        state['settings'], sort_keys=True, separators=(',', ':'),
        allow_nan=False).encode('utf-8')).hexdigest()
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
