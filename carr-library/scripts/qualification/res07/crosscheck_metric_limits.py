"""Independent numerical oracle for RES-07 limits; no acoustic inference."""
import importlib.metadata
import json
import random
import time

import numpy as np
from rapidfuzz.distance import Levenshtein
from scipy.optimize import linear_sum_assignment
from carr_library.transcription_quality import review_recognized_words
from carr_library.transcription_timing import review_speaker_timing

SEED = 180712


def check_words():
    rng = random.Random(SEED)
    vocab = ['привіт', 'світ', 'apple', 'green', 'voice', 'ніч', 'день', 'test']
    pairs = [([rng.choice(vocab) for _ in range(rng.randrange(1, 120))],
              [rng.choice(vocab) for _ in range(rng.randrange(0, 120))])
             for _ in range(250)]
    pairs.extend([([], []), ([], ['voice'] * 2000), (['voice'] * 2000, []),
                  (['voice'] * 2000, ['voice'] * 1999 + ['test']),
                  (['voice', 'test'] * 1000, ['test', 'voice'] * 1000),
                  (['voice'] * 2000, ['test'] * 2000)])
    for first, second in pairs:
        report = review_recognized_words(' '.join(first), ' '.join(second),
                                         allow_empty_reference=not first)
        distance = Levenshtein.distance(first, second)
        assert report['word_errors'] == distance
        assert sum(report[k] for k in ('insertions', 'deletions', 'substitutions')) == distance
        assert len(first) - report['deletions'] + report['insertions'] == len(second)
        assert report['matches'] == (distance == 0)
        assert report['word_error_rate'] == (distance / len(first) if first else None)
    return {'scenarios': len(pairs), 'max_words': 2000, 'distance_oracle': 'rapidfuzz Levenshtein'}


def row(label, start, end):
    return dict(speaker=label, start_ms=start, end_ms=end)


def oracle(first, second, duration):
    # Independent discrete occupancy matrix, not the product's event sweep.
    a_labels = sorted({r['speaker'] for r in first})
    b_labels = sorted({r['speaker'] for r in second})
    def mask(rows, labels):
        matrix = np.zeros((len(labels), duration), dtype=np.int64)
        for r in rows:
            matrix[labels.index(r['speaker']), r['start_ms']:r['end_ms']] = 1
        return matrix
    a, b = mask(first, a_labels), mask(second, b_labels)
    ac, bc = a.sum(axis=0), b.sum(axis=0)
    overlap = a @ b.T
    x, y = linear_sum_assignment(overlap, maximize=True)
    correct = int(overlap[x, y].sum())
    missed = int(np.maximum(ac - bc, 0).sum())
    false_alarm = int(np.maximum(bc - ac, 0).sum())
    confusion = int(np.minimum(ac, bc).sum()) - correct
    total = missed + false_alarm + confusion
    ref = int(ac.sum())
    return dict(reference_speaker_ms=ref, hypothesis_speaker_ms=int(bc.sum()),
                reference_overlap_ms=int((ac > 1).sum()), missed_speaker_ms=missed,
                false_alarm_speaker_ms=false_alarm, confusion_speaker_ms=confusion,
                correct_speaker_ms=correct, error_speaker_ms=total,
                der=total / ref if ref else None)


def check_speakers():
    rng = random.Random(SEED + 1)
    pairs = []
    duration = 240
    # Include speaker counts not reached by the original five-speaker oracle.
    for n in range(1, 13):
        for variant in range(10):
            annotations = []
            for prefix in ('R', 'H'):
                rows = []
                for speaker in range(n):
                    for _ in range(rng.randrange(1, 5)):
                        start = rng.randrange(duration)
                        rows.append(row(prefix + str(speaker), start, rng.randrange(start + 1, duration + 1)))
                if variant == 0 and prefix == 'H':
                    rows = []
                annotations.append(rows)
            pairs.append(tuple(annotations))
    pairs.extend([([], []), ([], [row('X', 0, duration)]),
                  ([row(str(i), 0, duration) for i in range(12)],
                   [row(str(i), 0, duration) for i in range(12)]),
                  ([row('A', 0, duration)] * 100000, [row('X', 0, duration)])])
    max_rows = 0
    for a, b in pairs:
        expected = oracle(a, b, duration)
        actual = review_speaker_timing(a, b, duration_ms=duration)
        assert all(actual[k] == v for k, v in expected.items()), (actual, expected)
        max_rows = max(max_rows, len(a), len(b))
    try:
        review_speaker_timing([row(str(i), 0, 1) for i in range(13)], [], duration_ms=duration)
    except ValueError:
        pass
    else:
        raise AssertionError('13 speakers unexpectedly admitted')
    try:
        review_speaker_timing([row('A', 0, 1)] * 100001, [], duration_ms=duration)
    except ValueError:
        pass
    else:
        raise AssertionError('100001 rows unexpectedly admitted')
    return {'scenarios': len(pairs) + 2, 'max_speakers': 12, 'max_rows': max_rows,
            'oracle': 'per-ms occupancy + scipy linear_sum_assignment'}


if __name__ == '__main__':
    start = time.monotonic()
    result = dict(seed=SEED, word_review=check_words(), speaker_review=check_speakers(),
                  versions={p: importlib.metadata.version(p) for p in ('rapidfuzz', 'numpy', 'scipy')},
                  actual_inference='NOT_RUN', acceptance='NOT_CERTIFIED')
    result['seconds'] = round(time.monotonic() - start, 3)
    print(json.dumps(result, indent=2, allow_nan=False))
