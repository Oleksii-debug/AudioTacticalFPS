"""Deterministic cancellation during DER event construction and application."""
import pytest

from carr_library import transcription_timing as timing


def _rows(label, count):
    return [dict(speaker=label, start_ms=0, end_ms=10) for _ in range(count)]


@pytest.mark.parametrize('phase', ['_events', '_update'])
@pytest.mark.parametrize('side', [0, 1])
def test_der_polls_inside_dense_event_phases(monkeypatch, phase, side):
    original = getattr(timing, phase)
    calls = 0
    stopped = False
    consumed = 0

    def monitored(items):
        nonlocal stopped, consumed
        for item in items:
            consumed += 1
            if consumed == 257:
                stopped = True
            if consumed > 513:
                pytest.fail('DER continued consuming events after cancellation')
            yield item

    def wrapped(*args, **kwargs):
        nonlocal calls
        current = calls
        calls += 1
        if current == side:
            args = list(args)
            index = 0 if phase == '_events' else 1
            args[index] = monitored(args[index])
        return original(*args, **kwargs)

    monkeypatch.setattr(timing, phase, wrapped)
    with pytest.raises(InterruptedError, match='cancelled'):
        timing.review_speaker_timing(_rows('A', 2048), _rows('x', 2048),
                                     duration_ms=10, cancelled=lambda: stopped)
    assert 257 <= consumed <= 513


def test_dense_duplicate_intervals_keep_exact_overlap_semantics():
    reference = _rows('A', 4096) + [dict(speaker='B', start_ms=5, end_ms=10)]
    hypothesis = _rows('x', 4096) + [dict(speaker='y', start_ms=5, end_ms=10)]
    result = timing.review_speaker_timing(reference, hypothesis, duration_ms=10)
    assert result['reference_speaker_ms'] == 15
    assert result['reference_overlap_ms'] == 5
    assert result['correct_speaker_ms'] == 15
    assert result['der'] == 0
    assert result['hypothesis_to_reference'] == {'x': 'A', 'y': 'B'}


def test_dense_half_open_boundaries_do_not_create_false_overlap():
    reference = _rows('A', 4096) + [dict(speaker='B', start_ms=10, end_ms=20)] * 4096
    hypothesis = _rows('x', 4096) + [dict(speaker='y', start_ms=10, end_ms=20)] * 4096
    result = timing.review_speaker_timing(reference, hypothesis, duration_ms=20)
    assert result['reference_speaker_ms'] == 20
    assert result['reference_overlap_ms'] == 0
    assert result['der'] == 0
