"""Audit retrieval receipts against their exact gold fixture without model access.

Document ordinals refer to fixture insertion order. They are not source text,
quotation offsets or proof of engine execution. This verifies reported ranking
metrics and counts, not the authenticity of the underlying retrieval or citations.
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

from evaluate_retrieval import aggregate, load_gold, load_selections, score, source_summary, unique_object


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def same(actual, expected):
    # Python equates bool with int, so validate the JSON type separately.
    if expected is None or type(expected) is bool or type(expected) is int:
        return type(actual) is type(expected) and actual == expected
    if type(expected) is float:
        return (finite(actual)
                and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12))
    if type(expected) is dict:
        return (type(actual) is dict and actual.keys() == expected.keys()
                and all(same(actual[k], v) for k, v in expected.items()))
    return type(actual) is type(expected) and actual == expected


_UNIT_METRICS = {'recall', 'mrr', 'precision', 'ndcg', 'negative_false_positive_rate'}
_DURATION_METRICS = {'p50_ms', 'p95_ms'}


def same_metric(actual, expected, key):
    # Numerical tolerance accommodates representation differences, not impossible
    # probabilities or negative durations. Keep None/bool/count semantics in same().
    if expected is not None and key in _UNIT_METRICS:
        if not finite(actual) or not 0 <= actual <= 1:
            return False
    if key in _DURATION_METRICS and (not finite(actual) or actual < 0):
        return False
    return same(actual, expected)


def same_metrics(actual, expected):
    return (type(actual) is dict and actual.keys() == expected.keys()
            and all(same_metric(actual[k], v, k) for k, v in expected.items()))


def verify_coverage_profile(report):
    """Bind optional concept evidence without upgrading historical receipts."""
    profile = report.get('runtime_profile')
    fields = {'minimum_concept_coverage', 'concept_coverage_protocol',
              'diagnostic_concept_coverage_override'}
    if type(profile) is not dict or not fields.intersection(profile):
        return False
    require(fields <= profile.keys() and report.get('semantic_status') == 'EXECUTED',
            'Incomplete semantic concept coverage profile.')
    floor = profile['minimum_concept_coverage']
    require(type(profile['diagnostic_concept_coverage_override']) is bool,
            'Invalid semantic concept coverage override.')
    from carr_library.search import semantic_coverage
    semantic_coverage.validate_coverage(floor)
    if floor is None:
        require(profile['concept_coverage_protocol'] is None
                and profile['diagnostic_concept_coverage_override'] is True,
                'Disabled concept coverage is not an explicit diagnostic profile.')
    else:
        require(same_execution_identity(profile['concept_coverage_protocol'], semantic_coverage.protocol()),
                'Semantic concept phrase protocol mismatch.')
    hashes = report.get('module_sha256')
    required = ('carr_library.search.semantic_coverage', 'carr_library.search.question_terms')
    require(type(hashes) is dict and all(type(hashes.get(name)) is str
            and len(hashes[name]) == 64 and all(c in '0123456789abcdef' for c in hashes[name])
            for name in required), 'Semantic concept module identity is missing.')
    return floor is not None


def verify(raw, report, *, selection_raw=None):
    require(type(report) is dict, 'Invalid receipt object.')
    # Historical receipts were produced before ordering became selectable.
    # Missing means the original work-diversity order, never relevance order.
    ranking = report.get('ranking', 'diverse')
    require(type(ranking) is str and ranking in ('diverse', 'relevance'),
            'Invalid ranking identity.')
    verify_coverage_profile(report)
    docs, queries, works = load_gold(raw, with_works=True)
    identities = tuple(docs)
    selections = load_selections(selection_raw, raw, docs, queries)
    scoped_fields = {'selection_sha256', 'selected_edition_ordinals'}
    if selections is None:
        require(not scoped_fields.intersection(report),
                'Scoped receipt requires its exact selection sidecar.')
    else:
        ordinals = {identity: i for i, identity in enumerate(identities, 1)}
        expected = [ordinals[key] if key is not None else None for key in selections]
        require(report.get('selection_sha256') == sha256(selection_raw).hexdigest()
                and same_execution_identity(report.get('selected_edition_ordinals'), expected),
                'Selection receipt identity mismatch.')
    require(report.get('schema') == 'carr-retrieval-evaluation/1'
            and report.get('ranking_evidence') == 'FIXTURE_DOCUMENT_ORDINALS_V1',
            'Ranking evidence missing or unsupported.')
    require(report.get('fixture_sha256') == sha256(raw).hexdigest()
            and same(report.get('documents'), len(docs)), 'Fixture identity mismatch.')
    # Historical V1 receipts predate grouping evidence. New receipts and all
    # V2 receipts must bind the complete explicit group layout, not merely
    # the number of documents or their texts.
    grouping_fields = {'fixture_schema', 'fixture_work_count', 'document_work_ordinals'}
    if works or grouping_fields.intersection(report):
        groups, ordinals = {}, []
        for identity in identities:
            title = works.get(identity, (identity, None))[0]
            groups.setdefault(title, len(groups) + 1)
            ordinals.append(groups[title])
        expected_schema = 'carr-retrieval-gold/2' if works else 'carr-retrieval-gold/1'
        require(report.get('fixture_schema') == expected_schema
                and same(report.get('fixture_work_count'), len(groups))
                and same_execution_identity(report.get('document_work_ordinals'), ordinals),
                'Fixture work grouping mismatch.')
    k = report.get('k')
    require(type(k) is int and 1 <= k <= 20, 'Invalid cutoff.')
    modes = report.get('executed_modes')
    require(modes in (['thematic'], ['thematic', 'semantic'])
            and type(report.get('modes')) is dict and set(report['modes']) == set(modes)
            and report.get('semantic_status') == ('EXECUTED' if 'semantic' in modes else 'NOT_RUN'),
            'Mode evidence mismatch.')
    evidence = {}
    rankings = {}
    for mode in modes:
        data = report['modes'][mode]
        require(type(data) is dict, 'Invalid mode object.')
        rows = data.get('cases')
        require(type(rows) is list and len(rows) == len(queries), 'Case count mismatch.')
        rankings[mode] = []
        canonical_rows = []
        for i, (row, (lang, _, relevant)) in enumerate(zip(rows, queries), 1):
            require(type(row) is dict, 'Invalid case object.')
            require(same(row.get('ordinal'), i) and row.get('language') == lang,
                    'Case identity mismatch.')
            order = row.get('returned_document_ordinals')
            require(type(order) is list and len(order) <= 100
                    and all(type(n) is int and 1 <= n <= len(docs) for n in order),
                    'Invalid returned document ordinals.')
            if selections is not None and selections[i - 1] is not None:
                require(all(identities[n - 1] == selections[i - 1] for n in order),
                        'Reported ranking escaped the selected edition.')
            require(same(row.get('source_verified_hits'), len(order)), 'Source hit count mismatch.')
            ms = row.get('milliseconds')
            require(finite(ms) and ms >= 0,
                    'Invalid case duration.')
            expected = score([identities[n - 1] for n in order], relevant, k)
            require(all(key in row and same_metric(row[key], value, key)
                        for key, value in expected.items()), 'Case ranking metric mismatch.')
            rankings[mode].append(tuple(order))
            # Never aggregate tolerance-admitted reported scores. Recompute from
            # fixture ranks so the comparison tolerance cannot compound twice.
            canonical_rows.append(dict(language=lang, milliseconds=ms,
                                       source_verified_hits=len(order), **expected))
        require(same_metrics(data.get('overall'), aggregate(canonical_rows)),
                'Overall metrics mismatch.')
        grouped = {lang: aggregate([r for r in canonical_rows if r['language'] == lang])
                   for lang in sorted({q[0] for q in queries})}
        by_language = data.get('by_language')
        require(type(by_language) is dict and by_language.keys() == grouped.keys()
                and all(same_metrics(by_language[lang], metrics)
                        for lang, metrics in grouped.items()), 'Language metrics mismatch.')
        evidence[mode] = source_summary(canonical_rows)
    executed = 'PASS' if all(v['status'] == 'PASS' for v in evidence.values()) else 'NOT_EXERCISED'
    if 'semantic' not in modes:
        evidence['semantic'] = {'status': 'NOT_RUN', 'verified_hits': 0, 'cases_with_hits': 0}
    require(same(report.get('source_evidence'), evidence)
            and report.get('executed_source_checks') == executed
            and report.get('source_checks') == (executed if 'semantic' in modes else 'NOT_RUN'),
            'Source summary mismatch.')
    return rankings


def same_execution_identity(a, b):
    """Exact JSON identity, not tolerant numeric metric comparison."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return (a.keys() == b.keys() and all(type(k) is str for k in a)
                and all(same_execution_identity(v, b[k]) for k, v in a.items()))
    if type(a) is list:
        return len(a) == len(b) and all(same_execution_identity(x, y) for x, y in zip(a, b))
    if type(a) is float:
        return math.isfinite(a) and math.isfinite(b) and a == b
    return (a is None or type(a) in (str, bool, int)) and a == b


def compare_axes(first_raw, first, second_raw, second, *,
                 first_selection_raw=None, second_selection_raw=None):
    docs_a, queries_a, works_a = load_gold(first_raw, with_works=True)
    docs_b, queries_b, works_b = load_gold(second_raw, with_works=True)
    require(list(docs_a.items()) == list(docs_b.items())
            and works_a == works_b
            and [(l, q) for l, q, _ in queries_a] == [(l, q) for l, q, _ in queries_b],
            'Axes have different document or query order/content or work/edition metadata.')
    a = verify(first_raw, first, selection_raw=first_selection_raw)
    b = verify(second_raw, second, selection_raw=second_selection_raw)
    require(same_execution_identity(first.get('selected_edition_ordinals'),
                                    second.get('selected_edition_ordinals')),
            'Axes have different explicit edition selections.')
    require(first.get('ranking', 'diverse') == second.get('ranking', 'diverse'),
            'Axes have different execution identity: ranking')
    # Timing and cache observations are not identity or ranking invariants.
    for key in ('k', 'model_identity', 'model', 'harness_sha256', 'module_sha256',
                'versions', 'runtime_profile', 'executed_modes'):
        require(key in first and key in second and same_execution_identity(first[key], second[key]),
                'Axes have different execution identity: ' + key)
    return {mode: [i for i, (x, y) in enumerate(zip(a[mode], b[mode]), 1) if x != y]
            for mode in a}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--other-fixture', type=Path)
    parser.add_argument('--other-report', type=Path)
    parser.add_argument('--selections', type=Path)
    parser.add_argument('--other-selections', type=Path)
    args = parser.parse_args()
    if (args.other_fixture is None) != (args.other_report is None):
        parser.error('Supply both other fixture and other report.')
    if args.other_selections is not None and args.other_fixture is None:
        parser.error('--other-selections requires the other fixture and report.')

    def read(path, maximum):
        with path.open('rb') as stream:
            raw = stream.read(maximum + 1)
        require(0 < len(raw) <= maximum, 'Input size outside bound.')
        return raw

    def report(path):
        data = json.loads(read(path, 4 * 1024 * 1024), object_pairs_hook=unique_object)
        require(type(data) is dict, 'Invalid receipt object.')
        return data

    raw, receipt = read(args.fixture, 1024 * 1024), report(args.report)
    selections = read(args.selections, 1024 * 1024) if args.selections else None
    ranks = verify(raw, receipt, selection_raw=selections)
    result = {'ranking_metrics': 'MATCH', 'cases': {m: len(r) for m, r in ranks.items()},
              'ranking': receipt.get('ranking', 'diverse'),
              'engine_execution': 'NOT_REVERIFIED', 'source_integrity': 'NOT_REVERIFIED'}
    if args.other_fixture is not None:
        differences = compare_axes(raw, receipt, read(args.other_fixture, 1024 * 1024),
                                   report(args.other_report), first_selection_raw=selections,
                                   second_selection_raw=(read(args.other_selections, 1024 * 1024)
                                                         if args.other_selections else None))
        result['different_rank_ordinals'] = differences
        result['axis_rank_identity'] = 'DIFFERENT' if any(differences.values()) else 'MATCH'
    print(json.dumps(result, allow_nan=False))
    if result.get('axis_rank_identity') == 'DIFFERENT':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
