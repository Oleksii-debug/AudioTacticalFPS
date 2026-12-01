"""Borrowed playback configuration must fail closed without losing the live selection."""
from dataclasses import replace
from pathlib import Path
import math
import wave

import pytest
import carr_library.audio.player as mod


@pytest.fixture
def configuration(tmp_path, monkeypatch):
    path = tmp_path / 'Розділ.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0' * 8000)
    player = mod.WavePlayer(clock=lambda: 10.0)
    item = mod._QueueItem(path, 1.0, (1, 2, 3))
    snapshot = (item, (1, 2), 3, 'a' * 64)
    player._queue = (item,)
    player.playlist_index = 0
    player._path, player._duration, player._device_id = path, 1.0, 2
    player._ab, player.segments, player._sleep_deadline = (.1, .9), ((.2, 'Chapter'),), 30.0
    stops = []
    monkeypatch.setattr(player, 'stop', lambda: stops.append(True))
    monkeypatch.setattr(player, '_check_current_recording', lambda: item)
    monkeypatch.setattr(mod, '_snapshot_item', lambda *args, **kwargs: snapshot)
    saved = mod.PlaybackConfiguration(player, (snapshot,), snapshot, 0, player._ab,
                                      player.segments, 2, 30.0)
    return player, saved, stops


def live(player):
    return (player._queue, player.playlist_index, player.path, player.duration_seconds,
            player._ab, player.segments, player._device_id, player._sleep_deadline)


@pytest.mark.parametrize('bad', [10**400, -(10**400), math.inf, -math.inf, math.nan, True], ids=['huge','negative-huge','inf','negative-inf','nan','bool'])
@pytest.mark.parametrize('field', ['loop', 'segments', 'sleep_deadline'])
def test_invalid_saved_numeric_values_rejected_before_stop(configuration, bad, field):
    player, saved, stops = configuration
    value = {'loop': (0, bad), 'segments': ((bad, 'Invalid'),), 'sleep_deadline': bad}[field]
    before = live(player)
    with pytest.raises(ValueError):
        player.restore_configuration(replace(saved, **{field: value}))
    assert live(player) == before
    assert not stops


@pytest.mark.parametrize('bad', [10**400, -(10**400), math.inf, -math.inf, math.nan, True], ids=['huge','negative-huge','inf','negative-inf','nan','bool'])
def test_invalid_new_segment_rejected_without_replacing_existing(configuration, bad):
    player, _, stops = configuration
    before = live(player)
    with pytest.raises(ValueError):
        player.set_segments([(bad, 'Invalid')])
    assert live(player) == before
    assert not stops


@pytest.mark.parametrize('changed', [1, 2, 3], ids=['identity','change-time','digest'])
def test_capture_rejects_disagreement_between_selected_and_queued_snapshots(configuration, monkeypatch, changed):
    player, saved, stops = configuration
    alternate = list(saved.current)
    alternate[changed] = ('different',)
    reads = iter((saved.current, tuple(alternate)))
    monkeypatch.setattr(mod, '_snapshot_item', lambda *args, **kwargs: next(reads))
    with pytest.raises(ValueError, match='current playback selection changed'):
        player.capture_configuration()
    assert stops == [True]  # capture stops playback by documented contract


@pytest.mark.parametrize('changed', [1, 2, 3], ids=['identity','change-time','digest'])
def test_restore_rejects_disagreeing_selection_even_if_each_read_matches(configuration, monkeypatch, changed):
    player, saved, stops = configuration
    alternate = list(saved.current)
    alternate[changed] = ('different',)
    alternate = tuple(alternate)
    reads = iter((saved.current, alternate))
    monkeypatch.setattr(mod, '_snapshot_item', lambda *args, **kwargs: next(reads))
    before = live(player)
    with pytest.raises(ValueError, match='Invalid saved playback selection'):
        player.restore_configuration(replace(saved, current=alternate))
    assert live(player) == before
    assert not stops


def test_normal_capture_and_restore_preserve_controls(configuration):
    player, saved, stops = configuration
    assert player.capture_configuration() == saved
    player.restore_configuration(saved)
    assert player.segments == saved.segments
    assert player._ab == saved.loop and player._sleep_deadline == saved.sleep_deadline
    assert player._device_id == saved.device and player._selection_cleared
    assert stops == [True, True]


def test_expired_deadline_not_renewed(configuration):
    player, saved, _ = configuration
    player.restore_configuration(replace(saved, sleep_deadline=9.0))
    assert player._sleep_deadline is None


def test_valid_new_segments_preserve_expected_times(configuration):
    player, _, _ = configuration
    player.set_segments([(0, 'Start'), (.000125, 'Next frame'), (.5, 'Half')])
    assert player.segments == ((0.0, 'Start'), (.000125, 'Next frame'), (.5, 'Half'))
