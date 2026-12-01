"""Navigation must not cross a recording identity or create an unbound selection."""
from dataclasses import replace
from pathlib import Path
import os
import wave

import pytest
from carr_library.audio import player as mod


def write_wav(path, rate, channels, frames, value):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes([value, 0]) * frames * channels)


def selected(path, monkeypatch):
    player = mod.WavePlayer.__new__(mod.WavePlayer)
    item = mod._queue_item(path)
    player._queue, player.playlist_index = (item,), 0
    player._path, player._duration = item.path, item.duration
    player._ab, player.segments = (.2, .8), ((.3, 'Chapter'),)
    player._device_id, player._sleep_deadline = None, None
    player._clock = lambda: 10.0
    player._auto_advance, player._ended, player._selection_cleared = False, False, False
    starts = []

    def start(path, *, start_seconds, end_seconds, device_id):
        info = mod.wav_info(path)
        if not 0 <= start_seconds <= info.seconds or end_seconds is not None and not start_seconds <= end_seconds <= info.seconds:
            raise ValueError('invalid playback range')
        starts.append((start_seconds, end_seconds))
        player._path, player._duration = Path(path), info.seconds

    monkeypatch.setattr(player, '_start', start)
    return player, starts


@pytest.mark.parametrize('rate', [8000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('length', ['shorter', 'same', 'longer'])
def test_replacement_at_same_path_clears_old_navigation(tmp_path, monkeypatch, rate, channels, length):
    path, replacement = tmp_path / 'Розділ.wav', tmp_path / 'replacement.wav'
    write_wav(path, rate, channels, rate, 1)
    player, starts = selected(path, monkeypatch)
    frames = {'shorter': rate // 2, 'same': rate, 'longer': rate * 2}[length]
    write_wav(replacement, rate, channels, frames, 2)
    os.replace(replacement, path)
    player.enqueue([path])
    assert player._queue[0] != player._queue[1]
    assert player.play_index(1)
    assert starts == [(0, None)]
    assert player._ab is None and player.segments == ()
    assert player.playlist_index == 1 and player.duration_seconds == frames / rate


@pytest.mark.parametrize('explicit', [None, 0, .4])
def test_unchanged_duplicate_preserves_navigation_only_for_implicit_start(tmp_path, monkeypatch, explicit):
    path = tmp_path / 'same.wav'
    write_wav(path, 8000, 1, 8000, 1)
    player, starts = selected(path, monkeypatch)
    player.enqueue([path])
    assert player._queue[0] == player._queue[1]
    player.play_index(1, start_seconds=explicit)
    if explicit is None:
        assert starts == [(.2, .8)] and player._ab == (.2, .8)
        assert player.segments == ((.3, 'Chapter'),)
    else:
        assert starts == [(explicit, None)] and player._ab is None and player.segments == ()


def test_replaced_old_queue_item_remains_rejected(tmp_path, monkeypatch):
    path, replacement = tmp_path / 'same.wav', tmp_path / 'new.wav'
    write_wav(path, 8000, 1, 8000, 1)
    player, starts = selected(path, monkeypatch)
    write_wav(replacement, 8000, 1, 8000, 2)
    os.replace(replacement, path)
    with pytest.raises(ValueError, match='queued recording changed'):
        player.play_index(0)
    assert starts == [] and player._ab == (.2, .8) and player.playlist_index == 0


def test_failed_start_does_not_replace_navigation(tmp_path, monkeypatch):
    path, second = tmp_path / 'one.wav', tmp_path / 'two.wav'
    write_wav(path, 8000, 1, 8000, 1)
    write_wav(second, 8000, 1, 8000, 2)
    player, starts = selected(path, monkeypatch)
    player.enqueue([second])
    def fail(*args, **kwargs):
        raise RuntimeError('device refused')
    monkeypatch.setattr(player, '_start', fail)
    with pytest.raises(RuntimeError, match='device refused'):
        player.play_index(1)
    assert starts == [] and player.playlist_index == 0 and player._ab == (.2, .8)
    assert player.segments == ((.3, 'Chapter'),)


@pytest.fixture
def captured(tmp_path, monkeypatch):
    path = tmp_path / 'saved.wav'
    write_wav(path, 8000, 1, 8000, 1)
    player, _ = selected(path, monkeypatch)
    snapshot = (player._queue[0], (1, 2), 3, 'a' * 64)
    stops = []
    monkeypatch.setattr(mod, '_snapshot_item', lambda *args, **kwargs: snapshot)
    monkeypatch.setattr(player, 'stop', lambda: stops.append(True))
    saved = mod.PlaybackConfiguration(player, (snapshot,), snapshot, 0, player._ab,
                                     (), None, None)
    return player, saved, stops


@pytest.mark.parametrize('empty_queue', [False, True])
def test_restore_rejects_current_without_index(captured, empty_queue):
    player, saved, stops = captured
    invalid = replace(saved, index=None, queue=() if empty_queue else saved.queue)
    with pytest.raises(ValueError, match='Invalid saved playback selection'):
        player.restore_configuration(invalid)
    assert not stops and player.playlist_index == 0 and player._ab == (.2, .8)


def test_capture_rejects_current_without_index(captured):
    player, _, stops = captured
    player.playlist_index = None
    with pytest.raises(ValueError, match='current playback selection changed'):
        player.capture_configuration()
    assert stops == [True]


@pytest.mark.parametrize('keep_queue', [False, True])
def test_unselected_configuration_is_valid(captured, keep_queue):
    player, saved, stops = captured
    value = replace(saved, queue=saved.queue if keep_queue else (), current=None, index=None, loop=None)
    player.restore_configuration(value)
    assert player.path is None and player.playlist_index is None and player._ab is None
    assert len(player._queue) == int(keep_queue) and stops == [True]
