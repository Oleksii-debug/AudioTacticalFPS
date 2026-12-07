"""Synthetic repeat-run label stability, not native diarization quality evidence."""
from itertools import product
import random

import pytest

from carr_library.transcription_timing import review_speaker_timing


def row(label, start, end):
    return dict(speaker=label, start_ms=start, end_ms=end)


def evaluate(first, second, duration):
    return review_speaker_timing(first, second, duration_ms=duration,
                                 include_diagnostics=True)


@pytest.mark.parametrize('count', [1, 2, 4, 8, 12])
def test_repeat_global_permutation_and_fragmentation(count):
    first = [row(f'old-{i}', 3*i, 3*i+5) for i in range(count)]
    # Independently renamed, reversed, split and duplicated intervals.
    second = [part for i in reversed(range(count)) for part in (
        row(f'new-{count-i}', 3*i+2, 3*i+5),
        row(f'new-{count-i}', 3*i, 3*i+2),
        row(f'new-{count-i}', 3*i+1, 3*i+3))]
    result = evaluate(first, second, 3*count+4)
    assert result['der'] == 0
    assert result['reference_speaker_ms'] == 5*count
    assert result['hypothesis_to_reference'] == {
        f'new-{count-i}': f'old-{i}' for i in range(count)}
    assert all(v['recall'] == 1 for v in
               result['diagnostics']['per_reference_speaker'].values())


@pytest.mark.parametrize('count', [2, 4, 8, 12])
@pytest.mark.parametrize('reverse', [False, True])
def test_repeat_split_or_merge_labels_is_not_stable(count, reverse):
    first = [row('one', 0, 10*count)]
    second = [row(f'fragment-{i}', 10*i, 10*(i+1)) for i in range(count)]
    if reverse:
        first, second = second, first
    result = evaluate(first, second, 10*count)
    assert result['missed_speaker_ms'] == result['false_alarm_speaker_ms'] == 0
    assert result['correct_speaker_ms'] == 10
    assert result['confusion_speaker_ms'] == 10*(count-1)
    assert result['der'] == (count-1)/count
    assert len(result['hypothesis_to_reference']) == 1
    # Equal-weight mappings may have different labels, but scores are invariant.
    assert evaluate(list(reversed(first)), list(reversed(second)), 10*count) == result


def test_repeat_label_switch_during_recording_cannot_be_remapped_per_turn():
    first = [row('a', 0, 20), row('b', 10, 30)]
    second = [row('x', 0, 15), row('y', 10, 15),
              row('y', 15, 20), row('x', 15, 30)]
    result = evaluate(first, second, 30)
    assert result['reference_overlap_ms'] == 10
    assert result['missed_speaker_ms'] == result['false_alarm_speaker_ms'] == 0
    assert result['correct_speaker_ms'] == 30
    assert result['confusion_speaker_ms'] == 10
    assert result['der'] == .25


@pytest.mark.parametrize('n,m', [(1, 4), (4, 1), (2, 3), (3, 2), (4, 4)])
def test_unequal_label_cardinality_against_independent_partial_assignment(n, m):
    rng = random.Random(100*n+m)
    ref_labels = [f'r{i}' for i in range(n)]
    hyp_labels = [f'h{i}' for i in range(m)]
    for _ in range(20):
        def generate(labels):
            return [row(label, a, rng.randrange(a+1, 11)) for label in labels
                    for a in (rng.randrange(10), rng.randrange(10))]
        ref, hyp = generate(ref_labels), generate(hyp_labels)
        def active(rows, t):
            return {r['speaker'] for r in rows if r['start_ms'] <= t < r['end_ms']}
        frames = [(active(ref, t), active(hyp, t)) for t in range(10)]
        # Exhaustive partial injections, including unmatched hypothesis labels.
        scores = []
        for assignment in product([None, *ref_labels], repeat=m):
            assigned = [a for a in assignment if a is not None]
            if len(set(assigned)) != len(assigned):
                continue
            mapping = dict(zip(hyp_labels, assignment))
            scores.append(sum(len(r & {mapping[h] for h in hs}) for r, hs in frames))
        result = evaluate(ref, hyp, 10)
        correct = max(scores)
        miss = sum(max(len(r)-len(h), 0) for r, h in frames)
        false = sum(max(len(h)-len(r), 0) for r, h in frames)
        confusion = sum(min(len(r), len(h)) for r, h in frames)-correct
        assert (result['correct_speaker_ms'], result['missed_speaker_ms'],
                result['false_alarm_speaker_ms'], result['confusion_speaker_ms']) == (
                    correct, miss, false, confusion)
        assert result['der'] == (miss+false+confusion)/sum(len(r) for r, _ in frames)
        assert evaluate(hyp, ref, 10)['error_speaker_ms'] == result['error_speaker_ms']
