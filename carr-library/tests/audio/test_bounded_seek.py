"""Facade-only seek admission: no native audio device is opened."""
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio.player import WavePlayer


@pytest.fixture
def selected(monkeypatch, tmp_path):
    player = WavePlayer.__new__(WavePlayer)
    # The repeat geometry is derived from real PCM metadata, not a fictional path.
    player._path = tmp_path / 'synthetic.wav'
    with wave.open(str(player._path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0' * 8000)
    player._duration = 1.0
    player._end_seconds = .6
    player._explicit_endpoint = False
    player._selection_cleared = False
    player._ab = None
    player.native = object()
    player._ended = False
    calls = []
    mode = {'state': 'playing'}
    monkeypatch.setattr(player, 'status', lambda: SimpleNamespace(state=mode['state'], position_seconds=.3))
    monkeypatch.setattr(player, '_check_current_recording', lambda: calls.append(('check',)))
    monkeypatch.setattr(player, '_start', lambda path, **kw: calls.append(('start', path, kw)))
    monkeypatch.setattr(player, 'pause', lambda: calls.append(('pause',)))
    return player, calls, mode


@pytest.mark.parametrize('position', [0, .3, .6])
def test_one_shot_seek_preserves_end(selected, position):
    player, calls, _ = selected
    player.seek(position)
    assert calls == [('check',), ('start', player.path, {'start_seconds': position, 'end_seconds': .6})]


@pytest.mark.parametrize('position', [.60001, .8, 1])
def test_one_shot_seek_past_end_does_not_interrupt(selected, position):
    player, calls, _ = selected
    with pytest.raises(ValueError):
        player.seek(position)
    assert calls == []


@pytest.mark.parametrize('position', [0, 1599 / 8000, 5601 / 8000, 1])
def test_repeat_seek_outside_range_requires_explicit_clear(selected, position):
    player, calls, _ = selected
    player._ab = (.2, .7)
    with pytest.raises(ValueError):
        player.seek(position)
    assert calls == [] and player._ab == (.2, .7)


@pytest.mark.parametrize('position', [.2, .4, .7])
def test_repeat_seek_preserves_end_and_pause(selected, position):
    player, calls, mode = selected
    player._ab = (.2, .7)
    mode['state'] = 'paused'
    player.seek(position)
    assert calls == [('check',), ('start', player.path, {'start_seconds': position, 'end_seconds': .7, 'start_paused': True})]


@pytest.mark.parametrize(('position', 'expected'), [(.19999, .2), (.70001, .7)])
def test_repeat_seek_subframe_rounds_to_same_boundary(selected, position, expected):
    player, calls, mode = selected
    player._ab = (.2, .7)
    mode['state'] = 'paused'
    player.seek(position)
    assert calls == [('check',), ('start', player.path, {'start_seconds': expected, 'end_seconds': .7, 'start_paused': True})]
    assert player._ab == (.2, .7)


def test_restored_selection_does_not_inherit_borrowed_endpoint(selected):
    player, calls, _ = selected
    player._selection_cleared = True
    player.seek(.9)
    assert calls[-1] == ('start', player.path, {'start_seconds': .9, 'end_seconds': None})


@pytest.mark.parametrize('position', [True, float('nan'), float('inf'), -1, 10**1000], ids=['bool', 'nan', 'inf', 'negative', 'huge-int'])
def test_invalid_position_does_not_touch_device(selected, position):
    player, calls, _ = selected
    with pytest.raises(ValueError):
        player.seek(position)
    assert calls == []


def test_full_recording_seek_preserves_existing_behavior(selected):
    player, calls, _ = selected
    player._end_seconds = player.duration_seconds
    player.seek(.9)
    assert calls[-1] == ('start', player.path, {'start_seconds': .9, 'end_seconds': None})


def test_clearing_stopped_loop_releases_obsolete_endpoint(selected):
    player, calls, mode = selected
    player._ab = (.2, .6)
    mode['state'] = 'stopped'
    player.clear_ab_loop()
    assert player._ab is None and player._end_seconds == player.duration_seconds
    assert calls == [('check',)]
    player.seek(.9)
    assert calls[-1] == ('start', player.path, {'start_seconds': .9, 'end_seconds': None})


def test_clear_without_loop_does_not_restart_bounded_playback(selected):
    player, calls, _ = selected
    player.clear_ab_loop()
    assert player._end_seconds == .6 and calls == []
