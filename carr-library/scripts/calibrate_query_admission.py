"""Select a whole-query floor using only the already separate calibration fixture.

This changes no application default. The fixed grid and selection rule precede
the new independent qualification cohort. Per-document similarity remains .25;
the floor can only abstain from a whole model query and cannot rerank its hits.
No holdout file is accepted by this program. Freeze the selected profile before
the independent reviewer exposes or executes the final acceptance corpus.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from calibrate_retrieval import BASELINE, GRID, MAX_LOSS, quality, select, verify_source_evidence
from evaluate_retrieval import evaluate, load_gold
from verify_retrieval_receipt import same_execution_identity, verify


CALIBRATION_SHA256 = '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'


def run(raw, model_dir, k=5):
    if type(raw) is not bytes or sha256(raw).hexdigest() != CALIBRATION_SHA256:
        raise ValueError('Use the exact pre-existing independent calibration fixture.')
    _, queries = load_gold(raw)
    languages = {language for language, _, _ in queries}
    if any(not any(l == language and relevant for l, _, relevant in queries)
           or not any(l == language and not relevant for l, _, relevant in queries)
           for language in languages):
        raise ValueError('Every calibration language needs positive and negative queries.')
    identity = None
    results = {}
    for floor in GRID:
        result = evaluate(raw, model_dir, k, minimum_query_similarity=floor,
                          diagnostic_scores=True, disable_concept_coverage=True)
        verify(raw, result)
        verify_source_evidence(result, raw, quality(result, languages=languages))
        profile = result['runtime_profile']
        if (result.get('semantic_status') != 'EXECUTED'
                or profile.get('minimum_similarity') != BASELINE
                or profile.get('diagnostic_threshold_override') is not False
                or profile.get('minimum_query_similarity') != floor
                or profile.get('diagnostic_query_similarity_override') is not True
                or profile.get('diagnostic_score_observation') is not True
                or profile.get('minimum_concept_coverage') is not None
                or profile.get('concept_coverage_protocol') is not None
                or profile.get('diagnostic_concept_coverage_override') is not True
                or profile.get('minimum_prominence') is not None
                or profile.get('diagnostic_numeric_evidence') is not False
                or profile.get('requested_provider') != 'CPUExecutionProvider'
                or type(profile.get('threads')) is not int or profile['threads'] != 2):
            raise RuntimeError('Calibration did not execute the declared query-only profile.')
        current = [result[key] for key in ('model', 'model_identity', 'harness_sha256',
                                           'module_sha256', 'versions', 'executed_modes')]
        current.append({key: value for key, value in profile.items()
                        if key != 'minimum_query_similarity'})
        if not same_execution_identity(current, current) or (
                identity is not None and not same_execution_identity(current, identity)):
            raise RuntimeError('Calibration execution identity changed during selection.')
        identity = deepcopy(current)
        results[floor] = result
    chosen = select(results, baseline_threshold=BASELINE)
    baseline = quality(results[BASELINE])['overall']
    selected = quality(results[chosen])['overall']
    return {
        'schema': 'carr-query-admission-calibration/1',
        'calibration_sha256': CALIBRATION_SHA256,
        'selection_scope': 'CALIBRATION_ONLY_NO_HOLDOUT_INPUT',
        'algorithm': 'require max admitted-scope cosine >= query floor; retain original .25 hit cutoff',
        'grid': list(GRID), 'minimum_document_similarity': BASELINE,
        'maximum_positive_recall_mrr_loss': MAX_LOSS,
        'loss_scope': 'overall and every calibration language',
        'tie_break': 'minimum negative FPR, maximum precision@k, smallest query floor',
        'selected_query_similarity': chosen,
        'baseline': baseline, 'selected': selected,
        'negative_false_positive_rate_change': (
            selected['negative_false_positive_rate'] - baseline['negative_false_positive_rate']),
        'calibration': [{'query_floor': floor, 'evaluation': result}
                        for floor, result in results.items()],
        'production_change': False, 'independent_acceptance': 'NOT_RUN',
        'qualification': 'NOT_DECIDED',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--calibration', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--k', type=int, default=5, choices=range(1, 21))
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with args.calibration.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    result = run(raw, args.model_dir, args.k)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n')
    print(json.dumps({key: result[key] for key in (
        'calibration_sha256', 'selection_scope', 'selected_query_similarity',
        'baseline', 'selected', 'negative_false_positive_rate_change',
        'production_change', 'independent_acceptance', 'qualification')},
        ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
