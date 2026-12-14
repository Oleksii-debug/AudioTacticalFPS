"""Playback configuration cancellation and A–B admission, without a device."""
from hashlib import sha256
import importlib
import os
import wave
import pytest

mode = os.environ.get('RES08_TEST_SOURCE')
if mode:
    player = importlib.import_module(mode)
    Cancelled = getattr(player, 'RenderCancelled', RuntimeError)
else:
    from carr_library.audio import player
    from carr_library.audio.jobs import RenderCancelled as Cancelled

class Probe(player.WavePlayer):
    def __init__(self):
        self._queue, self.playlist_index = (), None
        self._path, self._duration, self._device_id = None, 0, None
        self._ab, self.segments = None, ()
        self._repeat_armed = False
        self._sleep_deadline = 50
        self._clock = lambda: 10
        self._auto_advance, self._ended, self._selection_cleared = True, False, False
        self.probe_state, self.probe_position = 'playing', .3
        self.stops, self.starts, self.pauses = 0, [], 0
        self.fail_start = False
    path = property(lambda self: self._path)
    duration_seconds = property(lambda self: self._duration)
    state = property(lambda self: self.probe_state)
    position_seconds = property(lambda self: self.probe_position)
    def stop(self):
        self.stops += 1
        self._sleep_deadline = None
        self._repeat_armed = False
        self.probe_state = 'stopped'
    def _start(self, path, *, start_seconds=0, end_seconds=None, start_paused=False):
        self.starts.append((path, start_seconds, end_seconds, start_paused))
        if self.fail_start:
            raise RuntimeError('output unavailable')
        self.probe_state = 'paused' if start_paused else 'playing'
    def pause(self):
        self.pauses += 1
        self.probe_state = 'paused'
    def _check_current_recording(self):
        assert self.path is not None

@pytest.fixture
def recording(tmp_path):
    path = tmp_path / 'Аудіо – č.wav'
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        out.writeframes(b'\0\0' * 8000)
    return path

def loaded(recording):
    p = Probe()
    p._path, p._duration = recording, 1
    p._queue = (player._QueueItem(recording, 1, (1,)),)
    p.playlist_index, p._ab = 0, (.1, .6)
    return p

def snapshot(path, cancelled):
    return (player._QueueItem(path, 1, (1,)), (1,), 1, sha256(path.read_bytes()).hexdigest())

def saved(p, recording=None):
    row = None if recording is None else snapshot(recording, lambda: False)
    return player.PlaybackConfiguration(p, () if row is None else (row,), row,
        None if row is None else 0, None, (), None, 30)

@pytest.mark.parametrize('action', ['capture', 'restore'])
@pytest.mark.parametrize('has_file', [False, True])
def test_precancel_never_stops_or_reads(monkeypatch, recording, action, has_file):
    p = loaded(recording) if has_file else Probe()
    target = saved(p, recording if has_file else None)
    reads = []
    def read(path, *, cancelled):
        reads.append(path)
        return snapshot(path, cancelled)
    monkeypatch.setattr(player, '_snapshot_item', read, raising=False)
    with pytest.raises(Cancelled):
        if action == 'capture':
            p.capture_configuration(cancelled=lambda: True)
        else:
            p.restore_configuration(target, cancelled=lambda: True)
    assert p.stops == 0 and not reads and p._sleep_deadline == 50

@pytest.mark.parametrize('action', ['capture', 'restore'])
def test_cancel_after_final_snapshot(monkeypatch, recording, action):
    p = loaded(recording)
    target = saved(p, recording)
    reads = []
    def read(path, *, cancelled):
        reads.append(path)
        return snapshot(path, cancelled)
    monkeypatch.setattr(player, '_snapshot_item', read, raising=False)
    # Last hash has completed; cancellation arrives before success/commit.
    with pytest.raises(Cancelled):
        if action == 'capture':
            p.capture_configuration(cancelled=lambda: len(reads) >= 2)
        else:
            p.restore_configuration(target, cancelled=lambda: len(reads) >= 2)
    assert len(reads) == 2
    assert p.stops == (1 if action == 'capture' else 0)
    assert p._ab == (.1, .6)

@pytest.mark.parametrize('action', ['capture', 'restore'])
def test_empty_success_and_deadline(action):
    p = Probe()
    if action == 'capture':
        state = p.capture_configuration()
        assert state.queue == () and state.sleep_deadline == 50
    else:
        p.restore_configuration(saved(p))
        assert p._sleep_deadline == 30
    assert p.stops == 1 and not p.starts

@pytest.mark.parametrize('state', ['starting', 'playing', 'paused'])
@pytest.mark.parametrize('action', ['set', 'clear'])
def test_ab_failure_preserves_previous_configuration(recording, state, action):
    p = loaded(recording)
    p.probe_state, p.fail_start = state, True
    with pytest.raises(RuntimeError, match='output unavailable'):
        p.set_ab_loop(.2, .8) if action == 'set' else p.clear_ab_loop()
    assert p._ab == (.1, .6) and p.pauses == 0

@pytest.mark.parametrize('state', ['playing', 'paused', 'stopped'])
@pytest.mark.parametrize('action', ['set', 'clear'])
def test_ab_success_retains_pause_and_correct_bounds(recording, state, action):
    p = loaded(recording)
    p.probe_state = state
    p.set_ab_loop(.2, .8) if action == 'set' else p.clear_ab_loop()
    assert p._ab == ((.2, .8) if action == 'set' else None)
    assert p.pauses == 0  # Initial pause is atomic, not a second device command.
    assert p.probe_state == state
    assert p.starts == ([] if state == 'stopped' else [(recording, .3, .8 if action == 'set' else None, state == 'paused')])


@pytest.mark.parametrize('action', ['capture', 'restore'])
@pytest.mark.parametrize('has_file', [False, True])
def test_cancel_during_device_stop_never_reads_or_publishes(monkeypatch, recording, action, has_file):
    p = loaded(recording) if action == 'restore' or has_file else Probe()
    other = recording.with_name('saved.wav')
    other.write_bytes(recording.read_bytes())
    target = saved(p, other if has_file else None)
    before = (p._queue, p.path, p.playlist_index, p._ab, p.segments, p._device_id)
    reads = []
    def read(path, *, cancelled):
        reads.append(path)
        return snapshot(path, cancelled)
    monkeypatch.setattr(player, '_snapshot_item', read, raising=False)

    # The device stop itself completes, but the caller has revoked the
    # operation while waiting for it. Never restart audio to undo that stop.
    with pytest.raises(Cancelled):
        if action == 'capture':
            p.capture_configuration(cancelled=lambda: p.stops > 0)
        else:
            p.restore_configuration(target, cancelled=lambda: p.stops > 0)
    assert p.stops == 1 and p.probe_state == 'stopped' and not p.starts
    assert p._sleep_deadline is None
    assert (p._queue, p.path, p.playlist_index, p._ab, p.segments, p._device_id) == before
    assert reads == ([other, other] if action == 'restore' and has_file else [])

    # A new explicitly authorized attempt is not poisoned by the old Stop.
    reads.clear()
    if action == 'capture':
        result = p.capture_configuration()
        assert result.index == before[2]
        assert result.current == (snapshot(recording, lambda: False) if has_file else None)
        assert reads == ([recording, recording] if has_file else [])
    else:
        p.restore_configuration(target)
        assert p.path == (other if has_file else None)
        assert p.playlist_index == (0 if has_file else None)
        assert p._sleep_deadline == 30
        assert reads == ([other, other] if has_file else [])
    assert p.stops == 2 and not p.starts


@pytest.mark.parametrize('action', ['capture', 'restore'])
def test_device_stop_failure_remains_primary(monkeypatch, recording, action):
    p = loaded(recording)
    target = saved(p)
    failure = RuntimeError('Exact device stop failed.')
    def fail_stop():
        p.stops += 1
        raise failure
    monkeypatch.setattr(p, 'stop', fail_stop)
    monkeypatch.setattr(player, '_snapshot_item', lambda *a, **k: pytest.fail('Unexpected file work.'))
    with pytest.raises(RuntimeError) as error:
        if action == 'capture':
            p.capture_configuration(cancelled=lambda: p.stops > 0)
        else:
            p.restore_configuration(target, cancelled=lambda: p.stops > 0)
    assert error.value is failure
    assert p.path == recording and p.stops == 1 and not p.starts
