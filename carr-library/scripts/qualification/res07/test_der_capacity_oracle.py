"""Independent sample-grid/Hungarian oracle for the 12-speaker DER limit.

No speech, models, or private input. Requires already installed scipy/numpy.
Run with the verified product transcription_timing module on PYTHONPATH.
"""
import random

import pytest

np = pytest.importorskip("numpy")
linear_sum_assignment = pytest.importorskip("scipy.optimize").linear_sum_assignment

from carr_library.transcription_timing import review_speaker_timing

DURATION = 127


def _rows(seed, count, prefix):
    rng = random.Random(seed)
    rows = []
    for i in range(count):
        for _ in range(rng.randrange(1, 6)):
            start = rng.randrange(DURATION)
            end = rng.randrange(start + 1, DURATION + 1)
            rows.append(dict(speaker=f'{prefix}{i}', start_ms=start, end_ms=end))
        # Force duplicate coverage and exercise interval union.
        rows.append(dict(rows[-1]))
    rng.shuffle(rows)
    return rows


def _grid(rows):
    labels = sorted({row['speaker'] for row in rows})
    grid = np.zeros((len(labels), DURATION), dtype=np.int64)
    index = {label: n for n, label in enumerate(labels)}
    for row in rows:
        grid[index[row['speaker']], row['start_ms']:row['end_ms']] = 1
    return grid


def _oracle(ref, hyp):
    r, h = _grid(ref), _grid(hyp)
    nr, nh = r.sum(axis=0), h.sum(axis=0)
    matrix = r @ h.T
    x, y = linear_sum_assignment(matrix, maximize=True)
    correct = int(matrix[x, y].sum())
    missed = int(np.maximum(nr - nh, 0).sum())
    false_alarm = int(np.maximum(nh - nr, 0).sum())
    confusion = int(np.minimum(nr, nh).sum()) - correct
    total = missed + false_alarm + confusion
    return dict(reference_speaker_ms=int(nr.sum()), hypothesis_speaker_ms=int(nh.sum()),
                reference_overlap_ms=int((nr > 1).sum()), missed_speaker_ms=missed,
                false_alarm_speaker_ms=false_alarm, confusion_speaker_ms=confusion,
                correct_speaker_ms=correct, error_speaker_ms=total,
                der=total / int(nr.sum()) if nr.sum() else None)


@pytest.mark.parametrize('seed', range(32))
def test_maximum_speaker_count_against_independent_oracle(seed):
    ref = _rows(seed, 12, 'Мовець-')
    hyp = _rows(seed + 1000, 12, 'speaker-')
    expected = _oracle(ref, hyp)
    actual = review_speaker_timing(ref, hyp, duration_ms=DURATION)
    assert actual['reference_speakers'] == actual['hypothesis_speakers'] == 12
    assert {key: actual[key] for key in expected} == expected
    # Anonymous relabeling/reordering may alter the chosen mapping, not scores.
    renamed = [dict(row, speaker='anonymous-' + row['speaker']) for row in reversed(hyp)]
    repeat = review_speaker_timing(ref, renamed, duration_ms=DURATION)
    assert {key: repeat[key] for key in expected} == expected


@pytest.mark.parametrize('counts', [(0, 0), (0, 12), (12, 0), (1, 12), (12, 1)])
def test_unbalanced_speaker_count_against_independent_oracle(counts):
    ref = _rows(83, counts[0], 'R')
    hyp = _rows(84, counts[1], 'H')
    expected = _oracle(ref, hyp)
    actual = review_speaker_timing(ref, hyp, duration_ms=DURATION)
    assert {key: actual[key] for key in expected} == expected


@pytest.mark.parametrize('ref_count,hyp_count', [(13, 12), (12, 13)])
def test_speaker_capacity_excess_rejected(ref_count, hyp_count):
    with pytest.raises(ValueError, match='at most 12'):
        review_speaker_timing(_rows(91, ref_count, 'R'), _rows(92, hyp_count, 'H'),
                              duration_ms=DURATION)


MAX_DURATION = 7 * 24 * 60 * 60 * 1000


def _boundary_row(label, start, end):
    return dict(speaker=label, start_ms=start, end_ms=end)


def test_max_duration_full_concurrent_speaker_time():
    r = [_boundary_row(f'R{i}', 0, MAX_DURATION) for i in range(12)]
    h = [_boundary_row(f'H{i}', 0, MAX_DURATION) for i in range(12)]
    x = review_speaker_timing(r, h, duration_ms=MAX_DURATION)
    assert x['reference_speaker_ms'] == x['hypothesis_speaker_ms'] == 12 * MAX_DURATION
    assert x['reference_overlap_ms'] == MAX_DURATION
    assert x['correct_speaker_ms'] == 12 * MAX_DURATION > 2**32
    assert x['error_speaker_ms'] == 0 and x['der'] == 0


def test_max_duration_asymmetric_overlap_arithmetic():
    r = [_boundary_row('R1', 0, MAX_DURATION), _boundary_row('R2', MAX_DURATION-1, MAX_DURATION)]
    h = [_boundary_row('H1', 1, MAX_DURATION), _boundary_row('H2', 0, 1)]
    x = review_speaker_timing(r, h, duration_ms=MAX_DURATION)
    assert x['reference_speaker_ms'] == MAX_DURATION + 1
    assert x['hypothesis_speaker_ms'] == MAX_DURATION
    assert x['reference_overlap_ms'] == 1
    assert x['missed_speaker_ms'] == 1
    assert x['false_alarm_speaker_ms'] == 0
    assert x['confusion_speaker_ms'] == 1
    assert x['error_speaker_ms'] == 2
    assert x['der'] == 2 / (MAX_DURATION + 1)


def test_exact_row_limit_duplicate_coverage():
    r = [_boundary_row('R', 0, 100)] * 100_000
    h = [_boundary_row('H', 0, 100)] * 100_000
    x = review_speaker_timing(r, h, duration_ms=100)
    assert x['reference_speaker_ms'] == x['hypothesis_speaker_ms'] == 100
    assert x['correct_speaker_ms'] == 100 and x['der'] == 0


@pytest.mark.parametrize('reverse', [False, True])
def test_row_limit_excess_rejected(reverse):
    r, h = [_boundary_row('R', 0, 1)] * 100_001, []
    if reverse:
        r, h = h, r
    with pytest.raises(ValueError, match='100,000'):
        review_speaker_timing(r, h, duration_ms=1)


@pytest.mark.parametrize('duration', [0, MAX_DURATION + 1])
def test_duration_limit_rejected(duration):
    with pytest.raises(ValueError, match='duration'):
        review_speaker_timing([], [], duration_ms=duration)


def test_cancel_after_admission_during_assignment():
    # Count callbacks with a small deterministic fixture. The cancellation
    # occurs near the end of assignment, not during initial row admission.
    r = [_boundary_row(f'R{i}', 0, 1) for i in range(12)]
    h = [_boundary_row(f'H{i}', 0, 1) for i in range(12)]
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls == 1000
    with pytest.raises(InterruptedError, match='cancelled'):
        review_speaker_timing(r, h, duration_ms=1, cancelled=cancelled)
    assert calls == 1000
