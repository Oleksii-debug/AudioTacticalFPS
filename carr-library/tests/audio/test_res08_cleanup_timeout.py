"""Reject invalid cleanup timeouts before touching playback resources."""
from types import SimpleNamespace
import threading

import pytest

from carr_library.audio.playback import PCMPlayer, PlaybackError


class ThreadProbe:
    def __init__(self, *, remains_alive=False):
        self.remains_alive = remains_alive
        self.joined = []
        self.inspections = 0

    def is_alive(self):
        self.inspections += 1
        return not self.joined or self.remains_alive

    def join(self, timeout):
        self.joined.append(timeout)


def _player(thread=None, *, state='playing', cleanup_error=None):
    p = SimpleNamespace(_thread=thread, _cancel=threading.Event(),
                        _wake=threading.Event(), _lock=threading.Lock(),
                        _cleanup_error=cleanup_error, updates=[])
    p.status = lambda: SimpleNamespace(state=state)
    p._update = lambda **values: p.updates.append(values)
    return p


@pytest.mark.parametrize('timeout', [10**1000, -(10**1000), float('nan'),
    float('inf'), -float('inf'), True, False, None, '3', 0, -1, 31, 30.0001],
    ids=['huge-positive', 'huge-negative', 'nan', 'inf', 'negative-inf',
         'true', 'false', 'none', 'string', 'zero', 'negative', 'too-large', 'over-boundary'])
def test_invalid_timeout_is_side_effect_free(timeout):
    thread = ThreadProbe()
    p = _player(thread)
    with pytest.raises(ValueError, match='cleanup timeout'):
        PCMPlayer.stop(p, timeout=timeout)
    assert thread.inspections == 0
    assert thread.joined == []
    assert not p._cancel.is_set() and not p._wake.is_set()
    assert not p.updates


@pytest.mark.parametrize('timeout', [1e-300, 0.125, 3, 30, 30.0])
def test_valid_timeout_joins_exactly_once(timeout):
    thread = ThreadProbe()
    p = _player(thread)
    PCMPlayer.stop(p, timeout=timeout)
    assert thread.joined == [timeout]
    assert p._cancel.is_set() and p._wake.is_set()
    assert p.updates == [dict(state='stopped', position_frames=0, buffered_bytes=0)]


def test_unreleased_thread_does_not_report_stopped():
    thread = ThreadProbe(remains_alive=True)
    p = _player(thread)
    with pytest.raises(PlaybackError, match='has not released'):
        PCMPlayer.stop(p, timeout=0.25)
    assert thread.joined == [0.25]
    assert p._cancel.is_set() and p._wake.is_set()
    assert p.updates == []


def test_backend_cleanup_error_is_preserved():
    p = _player(cleanup_error='synthetic failure')
    with pytest.raises(PlaybackError, match='synthetic failure'):
        PCMPlayer.stop(p)
    assert p.updates == []


@pytest.mark.parametrize('state', ['error', 'unavailable', 'closed'])
def test_terminal_state_is_not_overwritten(state):
    p = _player(state=state)
    PCMPlayer.stop(p)
    assert p.updates == []
