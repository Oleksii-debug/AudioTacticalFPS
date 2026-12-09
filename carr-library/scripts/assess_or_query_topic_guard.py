"""Apply immutable #3606 numeric topic guards to the three diagnostic receipts.

This is not the existing five-axis ordinary-profile qualification. Answer axes,
fresh acceptance and product activation remain outside this prerequisite check.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

from evaluate_or_query_cascade import QUERY_PROFILE, PROVENANCE
from verify_retrieval_receipt import verify


REFERENCE_SHA256 = '444468db431c8654cf95dbf482860ead676c89bc883426f6c725c94954af9ece'
AXES = ('gold', 'holdout-topic', 'frozen-topic')
LIMITS = {'maximum_recall_mrr_loss': .05, 'maximum_individual_topic_fpr': .25,
          'maximum_pooled_topic_fpr': .10}


def assess(reference, reports):
    if (reference['reference_source_commit'] != '1b47041eba2482b74e3c1b48f88f49530ecb97cc'
            or reference['limits'] != LIMITS or set(reports) != set(AXES)):
        raise ValueError('The immutable reference, numeric limits or three-topic receipt set differs.')
    violations, rows = [], {}
    pooled_fp = pooled_negatives = 0
    for axis in AXES:
        report, baseline = reports[axis], reference['axes'][axis]
        if (report['fixture_sha256'] != baseline['fixture_sha256']
                or report['source_checks'] != 'PASS'
                or report['semantic_status'] != 'EXECUTED'
                or report['executed_modes'] != ['thematic', 'semantic']
                or report['qualification'] != 'NOT_DECIDED'
                or report['diagnostic_or_query_cascade']['profile'] != QUERY_PROFILE
                or report['diagnostic_or_query_cascade']['calibration_provenance'] != PROVENANCE):
            raise ValueError('Diagnostic fixture, source or execution identity differs: ' + axis)
        actual = report['modes']['semantic']
        if set(actual['by_language']) != set(baseline['by_language']):
            raise ValueError('Diagnostic language inventory differs: ' + axis)
        losses = {}
        buckets = [('overall', actual['overall'], baseline['overall'])]
        buckets += [(lang, actual['by_language'][lang], baseline['by_language'][lang])
                    for lang in sorted(baseline['by_language'])]
        for label, metrics, original in buckets:
            if any(type(metrics[key]) is not int or metrics[key] != original[key]
                   for key in ('positive_queries', 'negative_queries')):
                raise ValueError('Diagnostic positive/negative counts differ: ' + axis + '/' + label)
            losses[label] = {}
            for name in ('recall', 'mrr'):
                value = metrics[name]
                if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
                    raise ValueError('Invalid diagnostic metric.')
                loss = original[name] - value
                losses[label][name] = loss
                if loss > LIMITS['maximum_recall_mrr_loss'] + 1e-12:
                    violations.append(axis + '/' + label + '/' + name + '_loss')
        negative_rows = [r for r in actual['cases'] if r['false_positive'] is not None]
        if (len(negative_rows) != baseline['overall']['negative_queries']
                or any(type(r['false_positive']) is not bool for r in negative_rows)):
            raise ValueError('Diagnostic negative case inventory differs.')
        false_positives = sum(r['false_positive'] for r in negative_rows)
        fpr = false_positives / len(negative_rows)
        if not math.isclose(fpr, actual['overall']['negative_false_positive_rate'], rel_tol=0, abs_tol=1e-12):
            raise ValueError('Diagnostic negative aggregate differs from cases.')
        if fpr > LIMITS['maximum_individual_topic_fpr'] + 1e-12:
            violations.append(axis + '/negative_false_positive_rate')
        pooled_fp += false_positives
        pooled_negatives += len(negative_rows)
        rows[axis] = {'loss_from_immutable_reference': losses,
                      'false_positives': false_positives, 'negative_queries': len(negative_rows),
                      'negative_false_positive_rate': fpr, 'metrics': actual['overall']}
    if pooled_negatives != 18:
        raise ValueError('Original pooled negative count changed.')
    if pooled_fp / pooled_negatives > LIMITS['maximum_pooled_topic_fpr'] + 1e-12:
        violations.append('pooled/negative_false_positive_rate')
    return {
        'schema': 'carr-or-query-topic-prerequisite/1',
        'reference_source_commit': reference['reference_source_commit'],
        'reference_workflow_run': reference['reference_workflow_run'],
        'reference_sha256': REFERENCE_SHA256, 'limits': LIMITS,
        'three_topic_prerequisite': 'FAIL' if violations else 'PASS',
        'violations': violations, 'axes': rows,
        'pooled': {'false_positives': pooled_fp, 'negative_queries': pooled_negatives,
                   'negative_false_positive_rate': pooled_fp / pooled_negatives},
        'ordinary_five_axis_qualification': 'NOT_RUN', 'answer_axes': 'NOT_RUN',
        'fresh_acceptance': 'NOT_RUN', 'production_activation': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results-directory', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    reference_raw = (root / 'docs/evidence/res11-or-query-20261209/immutable-3606-reference.json').read_bytes()
    if sha256(reference_raw).hexdigest() != REFERENCE_SHA256:
        raise ValueError('The immutable #3606 reference bytes changed.')
    fixtures = {
        'gold': root / 'tests/search/fixtures/res11_retrieval_gold_v1.json',
        'holdout-topic': args.results_directory / 'holdout-topic.json',
        'frozen-topic': root / 'tests/search/fixtures/retrieval_edition_unseen_topic_uk_en_sk.json',
    }
    reports = {}
    hashes = {}
    for axis, fixture in fixtures.items():
        raw = (args.results_directory / ('retrieval-' + axis + '.json')).read_bytes()
        reports[axis] = json.loads(raw)
        verify(fixture.read_bytes(), reports[axis])
        hashes[axis] = sha256(raw).hexdigest()
    result = assess(json.loads(reference_raw), reports)
    result['report_sha256'] = hashes
    result['assessor_sha256'] = sha256(Path(__file__).read_bytes()).hexdigest()
    with args.output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    if result['three_topic_prerequisite'] != 'PASS':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
