"""Optional offline DER cross-check against installed pyannote.metrics; no models."""
import argparse
import importlib.metadata
import json
import random
from collections import defaultdict
from math import isclose

from carr_library.transcription_timing import review_speaker_timing


def _annotation(rows):
    from pyannote.core import Annotation, Segment
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['speaker']].append((row['start_ms'], row['end_ms']))
    annotation = Annotation()
    for label, intervals in sorted(grouped.items()):
        merged = []
        for start, end in sorted(intervals):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        for i, (start, end) in enumerate(merged):
            annotation[Segment(start / 1000, end / 1000), (label, i)] = label
    return annotation


def _row(speaker, start, end):
    return dict(speaker=speaker, start_ms=start, end_ms=end)


def _compare(ref, hyp, duration):
    from pyannote.core import Segment, Timeline
    from pyannote.metrics.diarization import DiarizationErrorRate
    actual = review_speaker_timing(ref, hyp, duration_ms=duration)
    expected = DiarizationErrorRate(collar=0, skip_overlap=False)(
        _annotation(ref), _annotation(hyp),
        uem=Timeline([Segment(0, duration / 1000)]), detailed=True)
    keys = {'reference_speaker_ms': 'total', 'missed_speaker_ms': 'missed detection',
            'false_alarm_speaker_ms': 'false alarm', 'confusion_speaker_ms': 'confusion',
            'correct_speaker_ms': 'correct'}
    for key, oracle in keys.items():
        if not isclose(actual[key], expected[oracle] * 1000, abs_tol=1e-6):
            raise AssertionError((key, actual, expected, ref, hyp))
    if actual['reference_speaker_ms']:
        if not isclose(actual['der'], expected['diarization error rate'], abs_tol=1e-10):
            raise AssertionError((actual, expected, ref, hyp))
    elif actual['der'] is not None:
        raise AssertionError('The project defines zero-reference DER as undefined.')
    return actual


def run(seed=7007, cases=200):
    rng = random.Random(seed)
    duration = 1000
    rows = [
        ([], []), ([], [_row('X', 0, 1000)]), ([_row('A', 0, 1000)], []),
        ([_row('A', 0, 1000), _row('B', 0, 1000)], [_row('X', 0, 1000)]),
        ([_row('A', 0, 1000)], [_row('X', 0, 1000), _row('Y', 0, 1000), _row('Z', 0, 1000)]),
        ([_row('A', 0, 800), _row('A', 100, 1000)], [_row('X', 0, 1000)]),
        ([_row('A', 200, 400)], [_row('X', 200, 400), _row('X', 800, 900)]),
        ([_row('A', 0, 500), _row('B', 500, 1000)], [_row('X', 0, 500), _row('X', 500, 1000)]),
    ]
    for _ in range(cases):
        pair = []
        for prefix in ('R', 'H'):
            count = rng.randint(1, 5)
            annotation = []
            for i in range(rng.randint(0, 30)):
                start = rng.randrange(0, duration)
                end = rng.randrange(start + 1, duration + 1)
                annotation.append(_row(prefix + str(rng.randrange(count)), start, end))
            pair.append(annotation)
        rows.append(tuple(pair))
    stats = dict(cases=len(rows), zero_reference=0, overlap_reference=0, der_above_one=0,
                 permutation_checks=0, fragmentation_checks=0)
    for ref, hyp in rows:
        a = _compare(ref, hyp, duration)
        stats['zero_reference'] += a['der'] is None
        stats['overlap_reference'] += a['reference_overlap_ms'] > 0
        stats['der_above_one'] += a['der'] is not None and a['der'] > 1
        relabeled = [dict(x, speaker='anonymous-' + x['speaker']) for x in reversed(hyp)]
        fragmented = []
        for x in hyp:
            start, end = x['start_ms'], x['end_ms']
            if end - start >= 2:
                mid = (start + end) // 2
                fragmented.extend([dict(x, end_ms=mid), dict(x, start_ms=mid)])
            else:
                fragmented.append(x)
        for name, transformed in [('permutation_checks', relabeled), ('fragmentation_checks', fragmented)]:
            b = review_speaker_timing(ref, transformed, duration_ms=duration)
            if any(a[k] != b[k] for k in a if k != 'hypothesis_to_reference'):
                raise AssertionError((name, a, b))
            stats[name] += 1
    return dict(seed=seed, versions={p: importlib.metadata.version(p) for p in
                ('pyannote.metrics', 'pyannote.core', 'scipy')}, **stats)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=7007)
    parser.add_argument('--cases', type=int, default=200)
    args = parser.parse_args()
    if not 0 <= args.cases <= 10000:
        parser.error('cases must be between 0 and 10000')
    print(json.dumps(run(args.seed, args.cases), indent=2))
