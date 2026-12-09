"""Synthetic DWORD reports: not a physical WinMM device qualification."""
import pytest
from carr_library.audio.playback import _PositionCounter

MOD = 2**32


def native_raw(kind, frames, rate, align):
    if kind == 2:
        return frames % MOD
    if kind == 4:
        return (frames * align) % MOD
    return (frames * 1000 // rate) % MOD


@pytest.mark.parametrize('rate,align', [(8000, 2), (44100, 4), (48000, 4), (192000, 4)])
def test_samples_to_wrapped_bytes(rate, align):
    counter = _PositionCounter(rate, align)
    frames = MOD // align + 100
    assert counter.update(2, frames) == frames
    assert counter.update(4, native_raw(4, frames + 200, rate, align)) == frames + 200
    assert counter.update(2, frames + 400) == frames + 400


@pytest.mark.parametrize('rate,align', [(8000, 2), (44100, 4), (48000, 4), (192000, 4)])
def test_wrapped_samples_after_bytes_and_back(rate, align):
    counter = _PositionCounter(rate, align)
    # Start near the first byte wrap and walk through each epoch, with
    # increments shorter than half the native counter period.
    frames = MOD // align - 100
    assert counter.update(4, native_raw(4, frames, rate, align)) == frames
    while frames <= MOD:
        frames += MOD // (align * 4)
        assert counter.update(4, native_raw(4, frames, rate, align)) == frames
    assert counter.update(2, native_raw(2, frames + 200, rate, align)) == frames + 200
    assert counter.update(4, native_raw(4, frames + 400, rate, align)) == frames + 400


@pytest.mark.parametrize('kind,align', [(2, 2), (4, 2), (4, 4)])
def test_delayed_pre_wrap_report_does_not_create_extra_epoch(kind, align):
    counter = _PositionCounter(48000, align)
    divisor = align if kind == 4 else 1
    assert counter.update(kind, MOD - 100) == (MOD - 100) // divisor
    assert counter.update(kind, 40) == (MOD + 40) // divisor
    assert counter.update(kind, MOD - 20) == (MOD + 40) // divisor
    assert counter.update(kind, 80) == (MOD + 80) // divisor


@pytest.mark.parametrize('rate,align', [(8000, 2), (48000, 4)])
def test_millisecond_epoch_after_samples(rate, align):
    counter = _PositionCounter(rate, align)
    # Establish a long-running position using periodic sample observations.
    frames = 0
    target = (MOD + 1000) * rate // 1000
    while frames < target:
        frames = min(target, frames + MOD // 4)
        assert counter.update(2, frames % MOD) == frames
    next_frames = frames + rate
    assert counter.update(1, native_raw(1, next_frames, rate, align)) == next_frames
    assert counter.update(2, native_raw(2, next_frames + rate, rate, align)) == next_frames + rate


def test_initial_high_native_value_is_not_mistaken_for_stale_report():
    counter = _PositionCounter(48000, 4)
    assert counter.update(2, MOD - 1) == MOD - 1
    assert counter.update(2, 0) == MOD


def test_ordinary_jitter_and_unknown_unit_preserve_position():
    counter = _PositionCounter(48000, 4)
    assert counter.update(2, 48001) == 48001
    assert counter.update(1, 1000) == 48001
    assert counter.update(8, 999999) is None
    assert counter.update(1, 1001) == 48048
    assert counter.update(1, 1000) == 48048
    assert counter.update(4, 192200) == 48050


def test_existing_standalone_byte_and_millisecond_reports():
    assert _PositionCounter(48000, 4).update(4, 192000) == 48000
    assert _PositionCounter(48000, 4).update(1, 1250) == 60000
