"""Deterministic regression for render cancellation during expensive disk checks."""
import pytest
from carr_library.audio.production import _guard_render_budget


class Clock:
    def __init__(self):
        self.now = 10.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class Cache:
    def __init__(self, clock, duration):
        self.clock = clock
        self.duration = duration
        self.calls = 0

    def reserve(self, expected):
        assert expected == 0
        self.calls += 1
        self.clock.advance(self.duration)


@pytest.mark.parametrize('scan_seconds', [0.0, 0.125, 0.25, 1.0, 8.0])
@pytest.mark.parametrize('callbacks', [1, 16, 128])
def test_budget_scan_interval_starts_after_scan_completion(scan_seconds, callbacks):
    clock = Clock()
    cache = Cache(clock, scan_seconds)
    guard = _guard_render_budget(cache, lambda: False, clock=clock)
    assert guard() is False
    assert cache.calls == 1
    for _ in range(callbacks):
        assert guard() is False
    clock.advance(0.125)
    assert guard() is False
    assert cache.calls == 1
    clock.advance(0.125)
    assert guard() is False
    assert cache.calls == 2
    assert guard() is False
    assert cache.calls == 2


def test_cancelled_before_first_scan_and_inside_poll_interval():
    clock = Clock()
    cache = Cache(clock, 1.0)
    stopped = True
    guard = _guard_render_budget(cache, lambda: stopped, clock=clock)
    assert guard() is True
    assert cache.calls == 0
    stopped = False
    assert guard() is False
    stopped = True
    assert guard() is True
    assert cache.calls == 1


def test_cancellation_after_scan_is_not_delayed():
    clock = Clock()
    stopped = False
    cache = Cache(clock, 1.0)
    reserve = cache.reserve

    def stop_after_scan(expected):
        nonlocal stopped
        reserve(expected)
        stopped = True

    cache.reserve = stop_after_scan
    guard = _guard_render_budget(cache, lambda: stopped, clock=clock)
    assert guard() is True
    assert cache.calls == 1


@pytest.mark.parametrize('error', [OSError('disk full'), RuntimeError('budget exceeded'),
                                    InterruptedError('cancelled')])
def test_budget_failure_is_not_swallowed_or_marked_complete(error):
    clock = Clock()
    cache = Cache(clock, 1.0)
    reserve = cache.reserve

    def fail(expected):
        reserve(expected)
        raise error

    cache.reserve = fail
    guard = _guard_render_budget(cache, lambda: False, clock=clock)
    with pytest.raises(type(error), match=str(error)):
        guard()
    cache.reserve = reserve
    assert guard() is False
    assert cache.calls == 2
