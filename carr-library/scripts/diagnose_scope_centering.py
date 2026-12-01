"""Opt-in scope-centering experiment on real, already-approved MiniLM vectors.

Fit on the previously observed topic corpus, freeze the selected weight, and
only then measure both relevance axes on the new synthetic holdout. Never
change the production threshold, model, cached vectors, or default ranking.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from calibrate_retrieval import BASELINE, check_split, quality, select
from evaluate_retrieval import evaluate
from project_retrieval_intents import project
from verify_retrieval_receipt import compare_axes, same_execution_identity, verify

GRID = (0., .25, .50, .75, 1.)
HOLDOUT_SHA256 = '6d04f7070fde0c881e776fbc2edd5a228b1c0f744d0c81049d89ef90f4dd9953'


def no_recall_mrr_loss(candidate, baseline):
    a, b = quality(candidate), quality(baseline)
    if a['by_language'].keys() != b['by_language'].keys():
        raise ValueError('Language metrics differ.')
    return all(x[m] + 1e-12 >= y[m] for x, y in
               [(a['overall'], b['overall']), *[(a['by_language'][l], b['by_language'][l])
                                              for l in b['by_language']]]
               for m in ('recall', 'mrr'))


def run(calibration, holdout, model_dir, k):
    if sha256(holdout).hexdigest() != HOLDOUT_SHA256:
        raise ValueError('Unexpected frozen scope-centering holdout.')
    a, b = {}, {}
    for axis in ('topic', 'answer'):
        a[axis] = project(calibration, axis)[0]
        b[axis] = project(holdout, axis)[0]
        check_split(a[axis], b[axis])
    identity = None

    def measure(raw, weight):
        nonlocal identity
        r = evaluate(raw, model_dir, k, scope_centering=weight)
        verify(raw, r)
        profile = dict(r['runtime_profile'])
        if (not same_execution_identity(profile.pop('diagnostic_scope_centering', None), weight)
                or profile.get('minimum_similarity') != BASELINE
                or profile.get('diagnostic_threshold_override') is not False
                or profile.get('minimum_prominence') is not None
                or r['k'] != k or r['semantic_status'] != 'EXECUTED'
                or not r['model_identity']):
            raise RuntimeError('Unexpected scope-centering execution profile.')
        current = {key: r[key] for key in ('model', 'model_identity', 'harness_sha256',
                                           'module_sha256', 'versions', 'k', 'executed_modes')}
        current['runtime_profile'] = profile
        if identity is not None and not same_execution_identity(current, identity):
            raise RuntimeError('Evaluation execution identity changed.')
        identity = current
        return r

    results = {weight: measure(a['topic'], weight) for weight in GRID}
    chosen = select(results, baseline_threshold=0.)
    baseline = {axis: measure(b[axis], 0.) for axis in b}
    selected = baseline if chosen == 0. else {axis: measure(b[axis], chosen) for axis in b}
    for group in (baseline, selected):
        drift = compare_axes(b['topic'], group['topic'], b['answer'], group['answer'])
        if any(drift.values()):
            raise RuntimeError('Ranking drift between identical query axes.')
    loss_free = all(no_recall_mrr_loss(selected[axis], baseline[axis]) for axis in b)
    fp_change = (quality(selected['topic'])['overall']['negative_false_positive_rate']
                 - quality(baseline['topic'])['overall']['negative_false_positive_rate'])
    return {'schema': 'carr-retrieval-scope-centering/1',
            'grid': list(GRID), 'selected_weight': chosen,
            'calibration_fixture_sha256': sha256(calibration).hexdigest(),
            'holdout_fixture_sha256': HOLDOUT_SHA256,
            'selection_scope': 'PREVIOUSLY_OBSERVED_CALIBRATION_ONLY',
            'holdout_expert_review': 'NOT_ESTABLISHED',
            'production_change': False,
            'calibration': [{'weight': weight, 'evaluation': result} for weight, result in results.items()],
            'holdout': {'baseline': baseline, 'selected': selected,
                        'off_topic_false_positive_rate_change': fp_change,
                        'no_recall_mrr_loss': loss_free,
                        'diagnostic_gate': 'PASS' if chosen and loss_free and fp_change < 0 else 'FAIL'},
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
