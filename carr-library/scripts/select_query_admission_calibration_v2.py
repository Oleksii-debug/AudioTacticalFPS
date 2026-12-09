"""Fixed OR selector over exact cached BGE and actual MiniLM calibration scores."""
import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path

FIXTURE = '78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e'
BGE_SCORES = '5bc734f54c6f24a867986ec2902d21c171ac88ac76240749a3ba99b8695d5a4f'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def admitted(pair, b, m):
    return (b is not None and pair['logit'] >= b) or (m is not None and pair['cosine'] >= m)


def metrics(pairs, b, m):
    positive = [p for p in pairs if p['relevant']]
    negative = [p for p in pairs if not p['relevant']]
    tp = sum(admitted(p, b, m) for p in positive)
    fp = sum(admitted(p, b, m) for p in negative)
    return {'positives': len(positive), 'negatives': len(negative), 'true_positives': tp,
            'false_positives': fp, 'recall': tp / len(positive),
            'false_positive_rate': fp / len(negative), 'returned_precision': tp / (tp + fp) if tp + fp else None}


def summary(pairs, b, m):
    return {'bge_threshold': b, 'minilm_threshold': m, 'disabled_branch_value': None,
        'overall': metrics(pairs, b, m),
        'per_query_language': {q: metrics([p for p in pairs if p['query_language'] == q], b, m)
                              for q in ('uk', 'en')},
        'per_language_direction': {f'{q}->{d}': metrics([p for p in pairs
            if p['query_language'] == q and p['document_language'] == d], b, m)
            for q in ('uk', 'en') for d in ('uk', 'en')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--bge-scores', required=True, type=Path)
    parser.add_argument('--minilm-scores', required=True, type=Path)
    parser.add_argument('--protocol', required=True, type=Path)
    parser.add_argument('--output-directory', required=True, type=Path)
    args = parser.parse_args()
    assert digest(args.fixture) == FIXTURE and digest(args.bge_scores) == BGE_SCORES
    fixture = json.loads(args.fixture.read_bytes())
    bge = json.loads(args.bge_scores.read_bytes())
    mini = json.loads(args.minilm_scores.read_bytes())
    assert bge['fixture_sha256'] == mini['fixture_sha256'] == FIXTURE
    assert mini['schema'] == 'carr-query-admission-calibration-minilm/2'
    assert mini['versions'] == {'fastembed': '0.9.1', 'onnxruntime': '1.32.0',
                               'tokenizers': '0.23.3', 'numpy': '2.3.5'}
    assert mini['profile'] == {'provider': 'CPUExecutionProvider', 'threads': 2,
        'embedding_batch_size': 16, 'texts_per_rank_call': 2, 'cache': 'cold_disabled',
        'token_limit': 128, 'original_window_cutoff': 0.25,
        'full_pair_span': 'one complete unchanged source window',
        'score': 'production _unit and math.fsum cosine', 'overall_timeout_seconds': 180}
    assert mini['module_sha256'] == {
        'semantic': '10e42f2f2a41e7365d0109f830a130225178b4b6fae60b7fdeb51200f1c6967a',
        'semantic_windows': '6c82c8b729cf762f2bdffa6c7486e9b724e7461bdb3fa4b94e7eedc164ce868d'}
    scorer = Path(__file__).with_name('score_query_admission_calibration_v2.py')
    assert mini['scorer_sha256'] == digest(scorer)
    bs, ms = ({r['id']: r for r in data['pairs']} for data in (bge, mini))
    ids = {p['id'] for p in fixture['pairs']}
    assert len(bs) == len(ms) == len(ids) == len(fixture['pairs']) == 80 and set(bs) == set(ms) == ids
    pairs = []
    for p in fixture['pairs']:
        b, m = bs[p['id']], ms[p['id']]
        for field in ('query_language', 'document_language', 'relevant'):
            assert b[field] == m[field] == p[field]
        assert type(p['relevant']) is bool
        for score in (b['logit'], m['cosine']):
            assert type(score) in (int, float) and math.isfinite(score)
        assert m['source_start'] == 0 and m['source_end'] == len(p['document'])
        assert m['query_tokens'] <= 128 and m['document_tokens'] <= 128
        assert m['original_minilm_admitted'] is (m['cosine'] >= .25)
        pairs.append({key: p[key] for key in ('id', 'query_language', 'document_language', 'relevant')}
                     | {'logit': b['logit'], 'cosine': m['cosine']})
    for q in ('uk', 'en'):
        for d in ('uk', 'en'):
            for label in (True, False):
                assert sum(p['query_language'] == q and p['document_language'] == d
                           and p['relevant'] is label for p in pairs) == 10
    bt = sorted({p['logit'] for p in pairs}) + [None]
    mt = sorted({p['cosine'] for p in pairs}) + [None]
    candidates, feasible = [], []
    for bi, b in enumerate(bt):
        for mi, m in enumerate(mt):
            counts = {q: metrics([p for p in pairs if p['query_language'] == q], b, m)
                      for q in ('uk', 'en')}
            ok = all(c['true_positives'] == c['positives'] for c in counts.values())
            fp = sum(c['false_positives'] for c in counts.values())
            candidates.append((bi, mi, counts['uk']['true_positives'], counts['en']['true_positives'],
                               counts['uk']['false_positives'], counts['en']['false_positives'], int(ok)))
            if ok:
                key = (fp, int(b is not None) + int(m is not None), int(b is not None),
                       -m if m is not None else -math.inf, -b if b is not None else -math.inf)
                feasible.append((key, bi, mi))
    assert feasible
    _, bi, mi = min(feasible)
    b, m = bt[bi], mt[mi]
    endpoints = {}
    for name, predicate in (('bge_only', lambda row: mt[row[2]] is None),
                            ('minilm_only', lambda row: bt[row[1]] is None)):
        _, ei, ej = min(row for row in feasible if predicate(row))
        endpoints[name] = summary(pairs, bt[ei], mt[ej])
    args.output_directory.mkdir(parents=True, exist_ok=True)
    table = args.output_directory / 'candidates.csv'
    with table.open('w', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(('bge_index', 'minilm_index', 'tp_uk', 'tp_en', 'fp_uk', 'fp_en', 'feasible'))
        writer.writerows(candidates)
    errors = [{**p, 'admitted': admitted(p, b, m)} for p in pairs if admitted(p, b, m) != p['relevant']]
    result = {'schema': 'carr-query-admission-calibration-selection/2',
        'scope': 'separate development calibration; original acceptance guards unchanged',
        'fixture_sha256': FIXTURE, 'bge_scores_sha256': BGE_SCORES,
        'minilm_scores_sha256': digest(args.minilm_scores), 'scorer_sha256': digest(scorer),
        'selector_sha256': digest(Path(__file__)), 'protocol_sha256': digest(args.protocol),
        'rule': 'bge>=b OR minilm>=m; 100% positive recall per language; min FP; fewer engines; prefer MiniLM-only; higher m; higher b',
        'selected': summary(pairs, b, m), 'selected_indices': {'bge': bi, 'minilm': mi},
        'single_model_endpoints': endpoints, 'threshold_sets': {'bge': bt, 'minilm': mt},
        'null_threshold_semantics': 'this branch always rejects; not a missing value',
        'candidate_count': len(candidates), 'feasible_candidate_count': len(feasible),
        'candidate_table_sha256': digest(table), 'errors': errors,
        'positive_pairs_below_original_minilm_cutoff': [p for p in pairs if p['relevant'] and p['cosine'] < .25],
        'minilm_branch_degenerates_at_original_cutoff': m is not None and m <= .25,
        'whole_query_negative_examples': 0, 'old_regression_execution': 'NOT_RUN',
        'fresh_acceptance': 'NOT_RUN', 'production_activation': False, 'quality_qualification': 'NOT_DECIDED'}
    output = args.output_directory / 'selection.json'
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'output': str(output), 'sha256': digest(output), 'selected': result['selected'],
                     'single_model_endpoints': endpoints, 'candidate_count': len(candidates),
                     'positive_pairs_below_original_minilm_cutoff': result['positive_pairs_below_original_minilm_cutoff'],
                     'minilm_branch_degenerates_at_original_cutoff': result['minilm_branch_degenerates_at_original_cutoff']}))


if __name__ == '__main__':
    main()
