from itertools import permutations
import random

import pytest

from carr_library.transcription_timing import review_cue_timing, review_speaker_timing


def cue(label, start, end):
    return dict(id=label, start_ms=start, end_ms=end)


def speaker(label, start, end):
    return dict(speaker=label, start_ms=start, end_ms=end)


def test_cues_align_by_id_not_position():
    result = review_cue_timing([cue('a', 0, 100), cue('b', 200, 400), cue('missing', 450, 500)],
        [cue('b', 190, 430), cue('extra', 700, 800), cue('a', 10, 90)], duration_ms=1000)
    assert result['differences'] == [dict(id='a', start_error_ms=10, end_error_ms=-10),
                                    dict(id='b', start_error_ms=-10, end_error_ms=30)]
    assert result['missing_ids'] == ['missing'] and result['extra_ids'] == ['extra']
    assert result['matched_cues'] == 2
    assert result['mean_absolute_boundary_error_ms'] == 15
    assert result['max_absolute_boundary_error_ms'] == 30


def test_cues_no_pairs_have_no_numeric_error():
    result = review_cue_timing([cue('a', 0, 1)], [cue('b', 0, 1)], duration_ms=1)
    assert result['matched_cues'] == 0
    assert result['mean_absolute_boundary_error_ms'] is None
    assert result['max_absolute_boundary_error_ms'] is None


def test_duplicate_cue_ids_are_rejected():
    with pytest.raises(ValueError, match='unique'):
        review_cue_timing([cue('a', 0, 1), cue('a', 1, 2)], [], duration_ms=2)


@pytest.mark.parametrize('start,end', [(True, 2), (0, False), (-1, 1), (1, 1), (2, 1), (0, 3), (0.0, 1)])
def test_bad_interval_boundaries(start, end):
    with pytest.raises(ValueError, match='interval'):
        review_speaker_timing([speaker('a', start, end)], [], duration_ms=2)


def test_overlap_and_arbitrary_speaker_names():
    result = review_speaker_timing([speaker('A', 0, 100), speaker('B', 50, 150)],
        [speaker('z', 50, 150), speaker('x', 0, 100)], duration_ms=200)
    assert result['der'] == 0 and result['reference_speaker_ms'] == 200
    assert result['reference_overlap_ms'] == 50
    assert result['hypothesis_to_reference'] == {'x': 'A', 'z': 'B'}


def test_miss_false_alarm_confusion_are_separate():
    result = review_speaker_timing([speaker('A', 0, 100), speaker('B', 100, 200)],
        [speaker('x', 0, 80), speaker('x', 100, 120), speaker('y', 120, 200), speaker('y', 220, 250)],
        duration_ms=300)
    assert (result['missed_speaker_ms'], result['false_alarm_speaker_ms'], result['confusion_speaker_ms']) == (20, 30, 20)
    assert result['der'] == 0.35


def test_missing_overlapping_speaker_is_not_ignored():
    result = review_speaker_timing([speaker('A', 0, 100), speaker('B', 50, 100)],
        [speaker('x', 0, 100)], duration_ms=100)
    assert result['missed_speaker_ms'] == 50 and result['der'] == pytest.approx(1 / 3)


def test_same_speaker_overlaps_and_adjacency_count_once():
    result = review_speaker_timing([speaker('A', 0, 80), speaker('A', 20, 100), speaker('A', 100, 120)],
        [speaker('x', 0, 120)], duration_ms=120)
    assert result['reference_speaker_ms'] == 120 and result['reference_overlap_ms'] == 0 and result['der'] == 0


def test_global_label_mapping_beats_greedy_choice():
    ref = [speaker('A', 0, 19), speaker('B', 19, 28)]
    hyp = [speaker('x', 0, 10), speaker('y', 10, 19), speaker('x', 19, 28)]
    result = review_speaker_timing(ref, hyp, duration_ms=28)
    assert result['hypothesis_to_reference'] == {'x': 'B', 'y': 'A'}
    assert result['correct_speaker_ms'] == 18 and result['confusion_speaker_ms'] == 10


def test_empty_reference_does_not_claim_zero_der():
    result = review_speaker_timing([], [speaker('x', 10, 90)], duration_ms=100)
    assert result['der'] is None and result['false_alarm_speaker_ms'] == 80
    assert review_speaker_timing([], [], duration_ms=100)['der'] is None


def test_der_may_exceed_one():
    result = review_speaker_timing([speaker('A', 0, 10)], [speaker('x', 10, 100)], duration_ms=100)
    assert result['der'] == 10


def test_speaker_bound_and_cancellation():
    with pytest.raises(ValueError, match='12 speakers'):
        review_speaker_timing([speaker(str(i), 0, 1) for i in range(13)], [], duration_ms=1)
    with pytest.raises(InterruptedError):
        review_speaker_timing([], [], duration_ms=1, cancelled=lambda: True)
    with pytest.raises(InterruptedError):
        review_cue_timing([], [], duration_ms=1, cancelled=lambda: True)


def test_random_small_intervals_match_independent_per_millisecond_oracle():
    rng = random.Random(75)
    for _ in range(100):
        def rows(labels):
            result = []
            for _ in range(rng.randrange(1, 10)):
                start = rng.randrange(9)
                result.append(speaker(rng.choice(labels), start, rng.randrange(start + 1, 11)))
            return result
        ref, hyp = rows('ABC'), rows('xyz')
        def active(rows, t):
            return {row['speaker'] for row in rows if row['start_ms'] <= t < row['end_ms']}
        pairs = [(active(ref, t), active(hyp, t)) for t in range(10)]
        correct = max(sum(len(r & {mapping[h] for h in hs}) for r, hs in pairs)
                      for p in permutations('ABC') for mapping in [dict(zip('xyz', p))])
        result = review_speaker_timing(ref, hyp, duration_ms=10)
        miss = sum(max(len(r)-len(h), 0) for r, h in pairs)
        false = sum(max(len(h)-len(r), 0) for r, h in pairs)
        confusion = sum(min(len(r), len(h)) for r, h in pairs) - correct
        assert result['correct_speaker_ms'] == correct
        assert result['error_speaker_ms'] == miss + false + confusion
        assert result['reference_overlap_ms'] == sum(len(r) > 1 for r, _ in pairs)



@pytest.mark.parametrize('review,interval', [(review_cue_timing, cue), (review_speaker_timing, speaker)])
@pytest.mark.parametrize('side', ['reference', 'hypothesis'])
@pytest.mark.parametrize('label', ['\ud800', 'speaker\udfff', '\ud83d\ude00'])
def test_non_utf8_interval_labels_are_rejected(review, interval, side, label):
    rows = {'reference': [interval('мовець', 0, 10)],
            'hypothesis': [interval('мовець', 0, 10)]}
    rows[side] = [interval(label, 0, 10)]
    with pytest.raises(ValueError, match='invalid label'):
        review(**rows, duration_ms=10)


@pytest.mark.parametrize('review,interval', [(review_cue_timing, cue), (review_speaker_timing, speaker)])
def test_multilingual_interval_labels_roundtrip_utf8_json(review, interval):
    import json
    label = 'Мовець English \U0001f600'
    result = review([interval(label, 0, 10)], [interval(label, 0, 10)], duration_ms=10)
    serialized = json.dumps(result, ensure_ascii=False).encode('utf-8')
    assert json.loads(serialized) == result
    assert label.encode('utf-8') in serialized
    if review is review_speaker_timing:
        assert result['der'] == 0
        assert result['hypothesis_to_reference'] == {label: label}
    else:
        assert result['matched_cues'] == 1
        assert result['mean_absolute_boundary_error_ms'] == 0
