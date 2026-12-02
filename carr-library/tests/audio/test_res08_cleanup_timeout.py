"""Reject invalid cleanup timeouts before touching playback resources."""
from dataclasses import replace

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
    # Use the actual controller, including its admission lock/generation.
    # A duck-typed fake calling the old unbound stop() lacks _stop().
    updates = []
    p = PCMPlayer(_backend_factory=lambda *_: pytest.fail('unexpected backend'),
                  on_status=updates.append)
    p._thread = thread
    p._snapshot = replace(p.status(), state=state)
    p._cleanup_error = cleanup_error
    return p, updates


@pytest.mark.parametrize('timeout', [10**1000, -(10**1000), float('nan'),
    float('inf'), -float('inf'), True, False, None, '3', 0, -1, 31, 30.0001],
    ids=['huge-positive', 'huge-negative', 'nan', 'inf', 'negative-inf',
         'true', 'false', 'none', 'string', 'zero', 'negative', 'too-large', 'over-boundary'])
def test_invalid_timeout_is_side_effect_free(timeout):
    thread = ThreadProbe()
    p, updates = _player(thread)
    initial = p.status()
    generation = p._stop_generation
    with pytest.raises(ValueError, match='cleanup timeout'):
        p.stop(timeout=timeout)
    assert thread.inspections == 0
    assert thread.joined == []
    assert not p._cancel.is_set() and not p._wake.is_set()
    assert p._stop_generation == generation
    assert p.status() == initial and not updates


@pytest.mark.parametrize('timeout', [1e-300, 0.125, 3, 30, 30.0])
def test_valid_timeout_joins_exactly_once(timeout):
    thread = ThreadProbe()
    p, updates = _player(thread)
    p.stop(timeout=timeout)
    assert thread.joined == [timeout]
    assert p._cancel.is_set() and p._wake.is_set()
    assert p._stop_generation == 1
    assert updates == [p.status()]
    assert (p.status().state, p.status().position_frames, p.status().buffered_bytes) == ('stopped', 0, 0)


def test_unreleased_thread_does_not_report_stopped():
    thread = ThreadProbe(remains_alive=True)
    p, updates = _player(thread)
    with pytest.raises(PlaybackError, match='has not released'):
        p.stop(timeout=0.25)
    assert thread.joined == [0.25]
    assert p._cancel.is_set() and p._wake.is_set()
    assert p.status().state == 'playing' and not updates


def test_backend_cleanup_error_is_preserved():
    p, updates = _player(cleanup_error='synthetic failure')
    with pytest.raises(PlaybackError, match='synthetic failure'):
        p.stop()
    assert p.status().state == 'playing' and not updates


@pytest.mark.parametrize('state', ['error', 'unavailable', 'closed'])
def test_terminal_state_is_not_overwritten(state):
    p, updates = _player(state=state)
    p.stop()
    assert p.status().state == state and not updates
