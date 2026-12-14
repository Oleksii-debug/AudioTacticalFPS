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


@pytest.mark.parametrize('phase', ['missing', 'extra', 'sum', 'max'])
def test_cue_report_stop_during_final_reduction(monkeypatch, phase):
    import builtins
    reference = [dict(id='Спільний', start_ms=0, end_ms=10),
                 dict(id='Відсутній', start_ms=10, end_ms=20)]
    hypothesis = [dict(id='Спільний', start_ms=1, end_ms=12),
                  dict(id='Navyše', start_ms=12, end_ms=20)]
    baseline = timing.review_cue_timing(reference, hypothesis, duration_ms=20)
    assert baseline['mean_absolute_boundary_error_ms'] == 1.5
    assert baseline['max_absolute_boundary_error_ms'] == 2
    assert baseline['missing_ids'] == ['Відсутній'] and baseline['extra_ids'] == ['Navyše']
    stopped = False
    target = 'sorted' if phase in ('missing', 'extra') else phase
    original = getattr(builtins, target)

    def observe(values):
        nonlocal stopped
        result = original(values)
        if (phase not in ('missing', 'extra')
                or result == (['Відсутній'] if phase == 'missing' else ['Navyše'])):
            stopped = True
        return result

    with monkeypatch.context() as patch:
        patch.setattr(timing, target, observe, raising=False)
        with pytest.raises(InterruptedError, match='cancelled'):
            timing.review_cue_timing(reference, hypothesis, duration_ms=20,
                                     cancelled=lambda: stopped)
    assert stopped
    assert timing.review_cue_timing(reference, hypothesis, duration_ms=20) == baseline
    with pytest.raises(ValueError, match='unique'):
        timing.review_cue_timing(reference + reference[:1], hypothesis, duration_ms=20)


@pytest.mark.parametrize('phase', ['missing', 'extra'])
def test_cue_report_stop_with_no_matched_ids(monkeypatch, phase):
    import builtins
    reference = [dict(id='Відсутній', start_ms=0, end_ms=1)]
    hypothesis = [dict(id='Navyše', start_ms=0, end_ms=1)]
    stopped = False

    def observe(values):
        nonlocal stopped
        result = builtins.sorted(values)
        if result == (['Відсутній'] if phase == 'missing' else ['Navyše']):
            stopped = True
        return result

    with monkeypatch.context() as patch:
        patch.setattr(timing, 'sorted', observe, raising=False)
        with pytest.raises(InterruptedError, match='cancelled'):
            timing.review_cue_timing(reference, hypothesis, duration_ms=1,
                                     cancelled=lambda: stopped)
    assert stopped
    result = timing.review_cue_timing(reference, hypothesis, duration_ms=1)
    assert result['matched_cues'] == 0
    assert result['mean_absolute_boundary_error_ms'] is None
    assert result['max_absolute_boundary_error_ms'] is None
