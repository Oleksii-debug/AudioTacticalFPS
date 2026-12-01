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


def run(calibration, comparison, model_dir, k):
    check_split(calibration, comparison)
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
        identity = current
        return r

    results = {p: measure(calibration, p) for p in GRID}
    chosen = select(results, baseline_threshold=0.)
    baseline = measure(comparison, 0.)
    candidate = baseline if chosen == 0. else measure(comparison, chosen)
    return {'schema': 'carr-retrieval-prominence-diagnostic/1',
            'absolute_similarity': BASELINE, 'grid': list(GRID), 'selected_prominence': chosen,
            'selection_scope': 'CALIBRATION_ONLY', 'comparison_independence': 'PREVIOUSLY_OBSERVED',
            'production_change': False, 'qualification': 'NOT_DECIDED',
            'calibration': [{'prominence': p, 'evaluation': r} for p, r in results.items()],
            'comparison': {'baseline': baseline, 'selected': candidate,
                           'retains_quality': retains_quality(candidate, baseline),
                           'negative_false_positive_rate_change': quality(candidate)['overall']['negative_false_positive_rate'] - quality(baseline)['overall']['negative_false_positive_rate']}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--calibration', required=True, type=Path)
    parser.add_argument('--comparison', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--k', type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    def read(path):
        with path.open('rb') as stream:
            return stream.read(1024 * 1024 + 1)
    print(json.dumps(run(read(args.calibration), read(args.comparison), args.model_dir, args.k),
                     ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
