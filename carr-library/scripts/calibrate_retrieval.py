"""Diagnostic MiniLM threshold selection; never modifies production settings.

Select using calibration only, then evaluate the fixed choice and baseline on
separate held-out material. Synthetic splits are not independent expert gold.
Run from carr-library with PYTHONPATH=src;. and the verified local model pack.
"""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import unicodedata

from evaluate_retrieval import evaluate, load_gold

BASELINE = 0.25
GRID = (BASELINE, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65)
# Diagnostic guard, not a product acceptance threshold.
MAX_LOSS = 0.05


def canonical(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def check_split(calibration, holdout):
    def texts(raw):
        docs, queries = load_gold(raw)
        langs = {lang for lang, _, _ in queries}
        if any(not any(l == lang and rel for l, _, rel in queries)
               or not any(l == lang and not rel for l, _, rel in queries)
               for lang in langs):
            raise ValueError('Every language needs positive and negative queries.')
        return {canonical(t) for t in docs.values()} | {canonical(q) for _, q, _ in queries}, langs
    a, la = texts(calibration)
    b, lb = texts(holdout)
    if a & b or la != lb:
        raise ValueError('Splits overlap in normalized text or have different languages.')


def quality(result):
    return result['modes']['semantic']


def retains_quality(candidate, baseline):
    a, b = quality(candidate), quality(baseline)
    if set(a['by_language']) != set(b['by_language']):
        raise ValueError('Language metrics differ.')
    for x, y in [(a['overall'], b['overall']), *[(a['by_language'][l], b['by_language'][l]) for l in b['by_language']]]:
        if any(x[m] + MAX_LOSS + 1e-12 < y[m] for m in ('recall', 'mrr')):
            return False
    return True


def select(results, baseline_threshold=BASELINE):
    baseline = results[baseline_threshold]
    if quality(baseline)['overall']['recall'] <= 0:
        raise ValueError('Baseline did not retrieve any gold-relevant documents.')
    eligible = [t for t, r in results.items() if retains_quality(r, baseline)]
    return min(eligible, key=lambda t: (quality(results[t])['overall']['negative_false_positive_rate'],
                                       -quality(results[t])['overall']['precision'], t))


def run(calibration, holdout, model_dir, k):
    check_split(calibration, holdout)
    identity = None

    def measure(raw, threshold):
        nonlocal identity
        r = evaluate(raw, model_dir, k, minimum_similarity=threshold)
        current = (r['model_identity'], r['harness_sha256'], r['module_sha256'], r['versions'])
        evidence = r['source_evidence']['semantic']
        if (r['fixture_sha256'] != sha256(raw).hexdigest() or r['k'] != k
                or r['semantic_status'] != 'EXECUTED' or not current[0]
                or r['runtime_profile']['minimum_similarity'] != threshold
                or evidence['status'] not in ('PASS', 'NOT_EXERCISED')
                or (evidence['status'] == 'PASS') != (evidence['verified_hits'] > 0)
                or (identity is not None and current != identity)):
            raise RuntimeError('Evaluation identity or source verification mismatch.')
        identity = current
        return r

    results = {t: measure(calibration, t) for t in GRID}
    chosen = select(results)
    # No holdout metrics are consumed by select(). Never reselect after this point.
    baseline = measure(holdout, BASELINE)
    candidate = baseline if chosen == BASELINE else measure(holdout, chosen)
    b, c = quality(baseline)['overall'], quality(candidate)['overall']
    return {'schema': 'carr-retrieval-threshold-diagnostic/1',
            'baseline_threshold': BASELINE, 'grid': list(GRID), 'selected_threshold': chosen,
            'max_recall_mrr_loss': MAX_LOSS, 'selection_scope': 'CALIBRATION_ONLY',
            'independent_gold_review': 'NOT_ESTABLISHED', 'production_change': False,
            'calibration': [{'threshold': t, 'evaluation': r} for t, r in results.items()],
            'holdout': {'baseline': baseline, 'selected': candidate,
                        'retains_quality': retains_quality(candidate, baseline),
                        'negative_false_positive_rate_change': c['negative_false_positive_rate'] - b['negative_false_positive_rate']},
            'qualification': 'NOT_DECIDED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--calibration', required=True, type=Path)
    parser.add_argument('--holdout', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--k', type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    def read(path):
        with path.open('rb') as stream:
            return stream.read(1024 * 1024 + 1)
    print(json.dumps(run(read(args.calibration), read(args.holdout), args.model_dir, args.k),
                     ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
