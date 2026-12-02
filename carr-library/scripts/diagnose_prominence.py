"""Exploratory MiniLM query-prominence sweep on previously used synthetic splits.

Uses the existing evaluator and calibration policy. The comparison split was
already observed in a threshold experiment; this is NOT fresh holdout evidence.
"""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from calibrate_retrieval import BASELINE, check_split, quality, retains_quality, select
from evaluate_retrieval import evaluate

GRID = (0., .05, .10, .15, .20, .25)
# Frozen after CI 46598636507; the fresh fixture existed before its results were inspected.
FROZEN_PROMINENCE = .25
FRESH_SHA256 = '79eb12eb5586b17f1f57169609e74a2a35685afbad578073ece15996b33cb400'


def run(calibration, comparison, model_dir, k, *, fresh=None):
    languages = check_split(calibration, comparison)
    if fresh is not None:
        if sha256(fresh).hexdigest() != FRESH_SHA256:
            raise ValueError('Unexpected frozen fresh fixture identity.')
        check_split(calibration, fresh)
        check_split(comparison, fresh)
    identity = None

    def measure(raw, prominence):
        nonlocal identity
        r = evaluate(raw, model_dir, k, minimum_similarity=BASELINE,
                     minimum_prominence=prominence)
        current = (r['model_identity'], r['harness_sha256'], r['module_sha256'], r['versions'])
        evidence = r['source_evidence']['semantic']
        profile = r['runtime_profile']
        if (not current[0] or (identity is not None and current != identity)
                or r['fixture_sha256'] != sha256(raw).hexdigest() or r['k'] != k
                or r['semantic_status'] != 'EXECUTED'
                or profile['minimum_similarity'] != BASELINE
                or profile['minimum_prominence'] != prominence
                or evidence['status'] not in ('PASS', 'NOT_EXERCISED')
                or (evidence['status'] == 'PASS') != (evidence['verified_hits'] > 0)):
            raise RuntimeError('Prominence evaluation identity or source verification mismatch.')
        quality(r, languages=languages)
        identity = current
        return r

    results = {p: measure(calibration, p) for p in GRID}
    chosen = select(results, baseline_threshold=0.)
    if fresh is not None and chosen != FROZEN_PROMINENCE:
        raise RuntimeError('Calibration no longer reproduces the frozen prominence.')
    baseline = measure(comparison, 0.)
    candidate = baseline if chosen == 0. else measure(comparison, chosen)
    out = {'schema': 'carr-retrieval-prominence-diagnostic/1',
            'absolute_similarity': BASELINE, 'grid': list(GRID), 'selected_prominence': chosen,
            'selection_scope': 'CALIBRATION_ONLY', 'comparison_independence': 'PREVIOUSLY_OBSERVED',
            'production_change': False, 'qualification': 'NOT_DECIDED',
            'calibration': [{'prominence': p, 'evaluation': r} for p, r in results.items()],
            'comparison': {'baseline': baseline, 'selected': candidate,
                           'retains_quality': retains_quality(candidate, baseline),
                           'negative_false_positive_rate_change': quality(candidate)['overall']['negative_false_positive_rate'] - quality(baseline)['overall']['negative_false_positive_rate']}}

    if fresh is not None:
        fresh_baseline = measure(fresh, 0.)
        fresh_candidate = measure(fresh, FROZEN_PROMINENCE)
        out['fresh'] = {'fixture_sha256': FRESH_SHA256,
                        'frozen_prominence': FROZEN_PROMINENCE,
                        'selection_scope': 'NOT_USED_FOR_SELECTION',
                        'independent_expert_review': 'NOT_ESTABLISHED',
                        'negative_query_scope': 'NO_DIRECT_EVIDENCE_NOT_NECESSARILY_OFF_TOPIC',
                        'baseline': fresh_baseline, 'selected': fresh_candidate,
                        'retains_quality': retains_quality(fresh_candidate, fresh_baseline),
                        'negative_false_positive_rate_change': quality(fresh_candidate)['overall']['negative_false_positive_rate'] - quality(fresh_baseline)['overall']['negative_false_positive_rate']}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--calibration', required=True, type=Path)
    parser.add_argument('--comparison', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--fresh', type=Path, help='Exact frozen fresh fixture; never used to reselect')
    parser.add_argument('--k', type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    def read(path):
        with path.open('rb') as stream:
            return stream.read(1024 * 1024 + 1)
    print(json.dumps(run(read(args.calibration), read(args.comparison), args.model_dir, args.k,
                         fresh=read(args.fresh) if args.fresh is not None else None),
                     ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
