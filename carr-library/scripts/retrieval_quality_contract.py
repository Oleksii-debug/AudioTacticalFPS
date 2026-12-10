"""Audit displayed retrieval quality without changing historical edition metrics.

The display cutoff is the first k raw result rows, including repeated windows.
Edition and work grouping happen AFTER that cutoff; no deeper result is promoted
into the visible page. A relevant work is discovered when one of those rows
belongs to it. Its reciprocal rank uses the actual displayed row, not a new
compressed list. Returned-hit precision uses the unique editions within those
rows, while historical edition metrics and their attainable ceiling stay visible.
An empty positive result scores zero; an empty negative has no precision value.

This verifies receipt arithmetic and explicit scope, not engine execution or
source bytes. Topic discovery and answer evidence are separate label contracts.
No numerical acceptance threshold or PASS is selected from these observations.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import statistics

from evaluate_retrieval import load_gold, load_selections, unique_object
from verify_retrieval_receipt import verify


def metrics(order, relevant, works, k):
    raw_order = tuple(order)
    raw_displayed = raw_order[:k]
    all_editions = tuple(dict.fromkeys(raw_order))
    displayed = tuple(dict.fromkeys(raw_displayed))
    relevant_works = {works[key] for key in relevant}
    displayed_works = {works[key] for key in displayed}
    hit_count = len(set(displayed) & relevant)
    work_count = len(displayed_works & relevant_works)
    return {
        'displayed_row_count': len(raw_displayed),
        'displayed_edition_count': len(displayed),
        'relevant_edition_count': len(relevant),
        'displayed_relevant_editions': hit_count,
        'returned_edition_count': len(all_editions),
        'returned_relevant_editions': len(set(all_editions) & relevant),
        'displayed_work_count': len(displayed_works),
        'relevant_work_count': len(relevant_works),
        'displayed_relevant_works': work_count,
        'edition_precision_ceiling_at_k': min(k, len(relevant)) / k if relevant else None,
        'returned_hit_precision_at_k': hit_count / len(displayed) if displayed else 0.0 if relevant else None,
        'returned_hit_precision_all': (len(set(all_editions) & relevant) / len(all_editions)
                                       if all_editions else 0.0 if relevant else None),
        'returned_work_precision_at_k': (work_count / len(displayed_works) if displayed_works
                                          else 0.0 if relevant else None),
        'work_recall_at_k': work_count / len(relevant_works) if relevant_works else None,
        'work_mrr_at_k': (next((1 / i for i, key in enumerate(raw_displayed, 1)
                                 if works[key] in relevant_works), 0.0)
                           if relevant_works else None),
        'first_row_relevant_work': bool(raw_displayed and works[raw_displayed[0]] in relevant_works),
        'negative_with_any_results': bool(all_editions) if not relevant else None,
    }


def aggregate(rows):
    positives = [row for row in rows if row['relevant_edition_count']]
    negatives = [row for row in rows if not row['relevant_edition_count']]
    returned = sum(row['displayed_edition_count'] for row in rows)
    relevant = sum(row['displayed_relevant_editions'] for row in rows)
    positive_returned = sum(row['displayed_edition_count'] for row in positives)
    all_returned = sum(row['returned_edition_count'] for row in rows)
    all_relevant = sum(row['returned_relevant_editions'] for row in rows)
    negative_hits = sum(row['negative_with_any_results'] for row in negatives)
    return {
        'queries': len(rows), 'positive_queries': len(positives), 'negative_queries': len(negatives),
        'displayed_edition_count': returned, 'displayed_relevant_editions': relevant,
        'returned_edition_count': all_returned, 'returned_relevant_editions': all_relevant,
        'negative_queries_with_results': negative_hits,
        'work_recall_at_k': (statistics.mean(row['work_recall_at_k'] for row in positives)
                              if positives else None),
        'work_mrr_at_k': (statistics.mean(row['work_mrr_at_k'] for row in positives)
                           if positives else None),
        'positive_first_row_relevant_work_rate': (
            sum(row['first_row_relevant_work'] for row in positives) / len(positives)
            if positives else None),
        'edition_precision_ceiling_at_k': (
            statistics.mean(row['edition_precision_ceiling_at_k'] for row in positives)
            if positives else None),
        'returned_hit_precision_at_k': relevant / returned if returned else 0.0 if positives else None,
        'positive_returned_hit_precision_at_k': relevant / positive_returned if positive_returned else 0.0 if positives else None,
        'returned_hit_precision_all': all_relevant / all_returned if all_returned else 0.0 if positives else None,
        'negative_false_positive_rate': negative_hits / len(negatives) if negatives else None,
    }


def audit(raw, report, *, label_intent, selection_raw=None):
    if label_intent not in ('topic', 'answer-evidence'):
        raise ValueError('Declare topic or answer-evidence labels explicitly.')
    ranks = verify(raw, report, selection_raw=selection_raw)
    docs, queries, metadata = load_gold(raw, with_works=True)
    identities = tuple(docs)
    work_by_id = {key: metadata.get(key, (key, None))[0] for key in identities}
    selections = load_selections(selection_raw, raw, docs, queries)
    modes = {}
    for mode, orders in ranks.items():
        rows = [dict(ordinal=i, language=language,
                     selected_edition=(selections[i - 1] if selections is not None else None),
                     **metrics([identities[n - 1] for n in order], relevant,
                               work_by_id, report['k']))
                for i, (order, (language, _, relevant)) in enumerate(zip(orders, queries), 1)]
        scoped = [row for row in rows if row['selected_edition'] is not None]
        modes[mode] = {
            'overall': aggregate(rows),
            'by_language': {language: aggregate([row for row in rows if row['language'] == language])
                            for language in sorted({q[0] for q in queries})},
            'selected_edition': {'status': 'SCOPE_MATCH' if scoped else 'NOT_EXERCISED',
                                 'scope_violations': 0, 'metrics': aggregate(scoped)},
            'cases': rows,
        }
    return {
        'schema': 'carr-retrieval-quality-contract/1',
        'fixture_sha256': sha256(raw).hexdigest(),
        'receipt_canonical_sha256': sha256(json.dumps(report, sort_keys=True, ensure_ascii=False,
                                                     allow_nan=False).encode('utf-8')).hexdigest(),
        'selection_sha256': None if selection_raw is None else sha256(selection_raw).hexdigest(),
        'label_intent': label_intent, 'k': report['k'],
        'work_scope': 'first k raw displayed result rows, before edition or work grouping; preserve actual row ranks',
        'returned_precision_denominator': 'actual returned unique edition rows; empty positive is zero, empty negative is null',
        'legacy_edition_metrics': {mode: report['modes'][mode]['overall'] for mode in ranks},
        'legacy_receipt_arithmetic': 'MATCH',
        'source_integrity': 'NOT_REVERIFIED', 'model_execution': 'NOT_REVERIFIED',
        'factual_answer_support': 'NOT_ASSESSED', 'qualification': 'NOT_DECIDED',
        'modes': modes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--label-intent', required=True, choices=('topic', 'answer-evidence'))
    parser.add_argument('--selections', type=Path)
    args = parser.parse_args()

    def read(path, maximum):
        with path.open('rb') as stream:
            raw = stream.read(maximum + 1)
        if not 0 < len(raw) <= maximum:
            raise ValueError('Input size outside bound.')
        return raw

    result = audit(read(args.fixture, 1024 * 1024),
                   json.loads(read(args.report, 4 * 1024 * 1024), object_pairs_hook=unique_object),
                   label_intent=args.label_intent,
                   selection_raw=read(args.selections, 1024 * 1024) if args.selections else None)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
