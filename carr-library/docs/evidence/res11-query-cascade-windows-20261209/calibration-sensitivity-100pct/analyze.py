"""One fixed sensitivity calculation over retained calibration scores; no inference."""
import argparse
import hashlib
import json
import math
from pathlib import Path

EXPECTED = {
    'calibration.json': '78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e',
    'calibration-bge-scores.json': '5bc734f54c6f24a867986ec2902d21c171ac88ac76240749a3ba99b8695d5a4f',
    'PROTOCOL.md': '9cf02a6a0f85643035d8c0c45b1ca617663cbedc4b029eaa91ee883b81302a02',
    'select_threshold.py': '261fdb4251fb1cd9e6db2cc1a9f7e5a079aaee35d4eec300bf029fbf62222014',
    'calibration-bge-selection.json': 'ebd11db879e8f90876cfd87bf47da3fecbc04cb3fc1d77882b0d77ed97242702',
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metrics(pairs, threshold):
    positive = [p for p in pairs if p['relevant']]
    negative = [p for p in pairs if not p['relevant']]
    tp = sum(p['logit'] >= threshold for p in positive)
    fp = sum(p['logit'] >= threshold for p in negative)
    return {'positives': len(positive), 'negatives': len(negative),
            'true_positives': tp, 'false_positives': fp,
            'recall': tp / len(positive), 'false_positive_rate': fp / len(negative),
            'returned_precision': tp / (tp + fp) if tp + fp else None}


def summary(pairs, threshold):
    return {'threshold': threshold, 'overall': metrics(pairs, threshold),
        'per_query_language': {q: metrics([p for p in pairs if p['query_language'] == q], threshold)
                               for q in ('uk', 'en')},
        'per_language_direction': {f'{q}->{d}': metrics([p for p in pairs
            if p['query_language'] == q and p['document_language'] == d], threshold)
            for q in ('uk', 'en') for d in ('uk', 'en')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-directory', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    for name, expected in EXPECTED.items():
        assert digest(args.input_directory / name) == expected, name
    fixture = json.loads((args.input_directory / 'calibration.json').read_bytes())
    scores = json.loads((args.input_directory / 'calibration-bge-scores.json').read_bytes())
    prior = json.loads((args.input_directory / 'calibration-bge-selection.json').read_bytes())
    assert scores['fixture_sha256'] == EXPECTED['calibration.json']
    by_id = {p['id']: p for p in scores['pairs']}
    assert len(by_id) == len(scores['pairs']) == len(fixture['pairs']) == 80
    assert set(by_id) == {p['id'] for p in fixture['pairs']}
    pairs = []
    for pair in fixture['pairs']:
        row = by_id[pair['id']]
        assert type(row['relevant']) is bool and type(pair['relevant']) is bool
        for key in ('query_language', 'document_language', 'relevant'):
            assert row[key] == pair[key]
        assert type(row['logit']) in (int, float) and math.isfinite(row['logit'])
        pairs.append({key: row[key] for key in
            ('id', 'query_language', 'document_language', 'relevant', 'logit')})
    for q in ('uk', 'en'):
        for d in ('uk', 'en'):
            for label in (True, False):
                assert sum(p['query_language'] == q and p['document_language'] == d
                           and p['relevant'] is label for p in pairs) == 10
    candidates = []
    for threshold in sorted({p['logit'] for p in pairs}):
        row = summary(pairs, threshold)
        recall = row['per_query_language'].values()
        row['feasible_95'] = all(m['true_positives'] * 100 >= 95 * m['positives'] for m in recall)
        row['feasible_100'] = all(m['true_positives'] == m['positives'] for m in recall)
        candidates.append(row)
    order = lambda r: (r['overall']['false_positives'], -r['threshold'])
    old = min((r for r in candidates if r['feasible_95']), key=order)
    new = min((r for r in candidates if r['feasible_100']), key=order)
    assert old['threshold'] == prior['selected']['threshold'] == -4.850573539733887
    assert old['overall'] == prior['selected']['overall']
    assert new['threshold'] == min(p['logit'] for p in pairs if p['relevant'])
    changed = [{**p, 'admitted_95': p['logit'] >= old['threshold'],
                'admitted_100': p['logit'] >= new['threshold']} for p in pairs
               if (p['logit'] >= old['threshold']) != (p['logit'] >= new['threshold'])]
    compact = [{'threshold': r['threshold'], 'feasible_100': r['feasible_100'],
                'positive_counts': {q: r['per_query_language'][q]['true_positives'] for q in ('uk', 'en')},
                'false_positives': r['overall']['false_positives']} for r in candidates]
    result = {'schema': 'carr-calibration-policy-sensitivity/1',
        'analysis_scope': 'post-results calibration-only policy comparison',
        'input_sha256': EXPECTED, 'protocol_sha256': digest(Path(__file__).with_name('PROTOCOL.md')),
        'analysis_script_sha256': digest(Path(__file__)), 'original_95_policy': old,
        'declared_100_policy': new, 'changed_pairs': changed, 'candidates': compact,
        'model_inference': 'NOT_RUN', 'original_regression_rescoring': 'NOT_RUN',
        'fresh_acceptance': 'NOT_RUN', 'production_change': False,
        'quality_qualification': 'NOT_DECIDED',
        'limits': ['original protocol and selected threshold remain unchanged',
                   'pair-level calibration does not certify any-witness query admission',
                   '100% sample recall does not imply 100% generalization recall',
                   'no conclusion about the observed Ukrainian gold miss']}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'output': str(args.output), 'sha256': digest(args.output),
                     'old': old, 'new': new, 'changed_pairs': changed}, ensure_ascii=False))


if __name__ == '__main__':
    main()
