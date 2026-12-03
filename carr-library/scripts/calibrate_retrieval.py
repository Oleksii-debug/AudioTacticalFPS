"""Diagnostic MiniLM threshold selection; never modifies production settings.

Select using calibration only, then evaluate the fixed choice and baseline on
separate held-out material. Synthetic splits are not independent expert gold.
Run from carr-library with PYTHONPATH=src;. and the verified local model pack.
"""
import argparse
from copy import deepcopy
import json
from hashlib import sha256
from pathlib import Path
import unicodedata

from evaluate_retrieval import evaluate, load_gold
from verify_retrieval_receipt import same_execution_identity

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
        query_texts = [canonical(q) for _, q, _ in queries]
        if len(set(query_texts)) != len(query_texts):
            raise ValueError('Duplicate normalized query within a diagnostic split.')
        return {canonical(t) for t in docs.values()} | set(query_texts), langs
    a, la = texts(calibration)
    b, lb = texts(holdout)
    if a & b or la != lb:
        raise ValueError('Splits overlap in normalized text or have different languages.')
    return la


def quality(result, *, languages=None):
    # Invalid metrics must not pass a quality-loss check through NaN comparisons
    # or win a threshold selection with negative or out-of-range values.
    try:
        metrics = result['modes']['semantic']
        overall, by_language = metrics['overall'], metrics['by_language']
    except (KeyError, TypeError) as exc:
        raise ValueError('Invalid diagnostic metric structure.') from exc
    if (type(by_language) is not dict or not by_language
            or any(type(lang) is not str or not lang for lang in by_language)
            or (languages is not None and set(by_language) != languages)):
        raise ValueError('Language metrics do not match the diagnostic scope.')
    for row in (overall, *by_language.values()):
        if type(row) is not dict:
            raise ValueError('Invalid diagnostic metric structure.')
        for name in ('recall', 'mrr', 'precision', 'negative_false_positive_rate'):
            value = row.get(name)
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise ValueError('Invalid diagnostic metric: ' + name)
    return metrics


def verify_source_evidence(result, raw, metrics):
    """Admit only feasible counts and source-consistent diagnostic metrics."""
    try:
        evidence = result['source_evidence']['semantic']
        hits = evidence['verified_hits']
        status = evidence['status']
    except (KeyError, TypeError) as exc:
        raise RuntimeError('Source verification receipt is missing or malformed.') from exc
    # evaluate() requests at most 100 results per query, including repeated windows.
    _, queries = load_gold(raw)
    if (type(hits) is not int or not 0 <= hits <= 100 * len(queries)
            or status != ('PASS' if hits else 'NOT_EXERCISED')):
        raise RuntimeError('Source verification receipt has an impossible hit count or status.')
    if not hits and any(row[name] != 0
                        for row in (metrics['overall'], *metrics['by_language'].values())
                        for name in ('recall', 'mrr', 'precision', 'negative_false_positive_rate')):
        raise RuntimeError('Source verification receipt contradicts retrieval metrics.')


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


def measurement_identity(result, raw, k, similarity, *, prominence=None, previous=None):
    """Freeze exact execution identity across diagnostic measurements.

    Only the explicitly swept parameters may vary. Reject Python numeric/type
    aliases (including bool), nonfinite metadata and mutable receipt aliasing.
    This is consistency evidence, not proof of actual model execution.
    """
    try:
        profile = result['runtime_profile']
        current = [result[key] for key in ('model_identity', 'harness_sha256',
                                          'module_sha256', 'versions')]
        if (type(profile) is not dict or type(k) is not int or not 1 <= k <= 20
                or not same_execution_identity(result['k'], k)
                or result['fixture_sha256'] != sha256(raw).hexdigest()
                or result['semantic_status'] != 'EXECUTED'
                or not same_execution_identity(profile['minimum_similarity'], similarity)
                or not same_execution_identity(profile.get('minimum_prominence'), prominence)
                or any(type(v) is not str or not v for v in current[:2])
                or any(type(v) is not dict for v in current[2:])):
            raise ValueError('Invalid diagnostic measurement identity.')
        current.append({key: value for key, value in profile.items()
                        if key not in ('minimum_similarity', 'minimum_prominence')})
        if (not same_execution_identity(current, current)
                or (previous is not None and not same_execution_identity(previous, current))):
            raise ValueError('Diagnostic execution identity changed.')
        return deepcopy(current)
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise RuntimeError('Evaluation identity or source verification mismatch.') from exc


def run(calibration, holdout, model_dir, k):
    languages = check_split(calibration, holdout)
    identity = None

    def measure(raw, threshold):
        nonlocal identity
        r = evaluate(raw, model_dir, k, minimum_similarity=threshold)
        current = measurement_identity(r, raw, k, threshold, previous=identity)
        verify_source_evidence(r, raw, quality(r, languages=languages))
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
