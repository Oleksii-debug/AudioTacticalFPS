"""Replay the fixed384 DEVELOPMENT scopes through ordinary production search.

No rank/model/coverage observer, diagnostic override, extra embedding call or
threshold selection is used. Original frozen P3 predictions bind every Boolean
admission; exact ordinary results must match them. No scores are recomputed.
This replay is not the independent quality qualification.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha1, sha256
import importlib.metadata
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter
from unittest.mock import patch

import evaluate_retrieval as evaluation
import observe_selected_query_development as development

ROOT = Path(__file__).resolve().parents[1]
P3_BASE = ROOT / ('docs/acceptance/evidence/res11-selected-scope-calibration-20261209/'
                  'selected-scope-coverage-calibration-v3')
PREDICTION_SHA256 = '1bc92266df47ca5d301866ba9676f0570a4ee31401d7995908ee61a174260c5e'
SELECTION_SHA256 = 'ac72d67b4532d0af289e13c8d4df74f7ba04c1fef27f27bf381382bf979aae6b'
PROTOCOL_SHA256 = 'fe0cda91ed4770dca10691ac2839adabb6c2fcb32cd50a0470ba8ab068a0eda2'
CANONICAL_SOURCE = 'cfd7ec2d64abf63e508727089af7eb311382205b'
SCOPE_SECONDS = 60.0
TOTAL_SECONDS = 1200.0


def frozen_inputs(raw, predictions_raw, selection_raw, protocol_raw):
    projected = development.projection(raw)
    if (sha256(predictions_raw).hexdigest() != PREDICTION_SHA256
            or sha256(selection_raw).hexdigest() != SELECTION_SHA256
            or sha256(protocol_raw).hexdigest() != PROTOCOL_SHA256):
        raise ValueError('Replay requires the exact complete original P3 development bytes.')
    predictions = json.loads(predictions_raw, object_pairs_hook=evaluation.unique_object)
    selection = json.loads(selection_raw, object_pairs_hook=evaluation.unique_object)
    chosen = selection['selected']
    if (predictions['schema'] != 'carr-selected-calibration-predictions/3'
            or selection['schema'] != 'carr-selected-coverage-calibration-selection/3'
            or selection['status'] != 'CALIBRATION_SELECTED'
            or predictions['calibration_sha256'] != development.FIXTURE_SHA256
            or selection['calibration_sha256'] != development.FIXTURE_SHA256
            or predictions['selection_sha256'] != SELECTION_SHA256
            or predictions['protocol_sha256'] != PROTOCOL_SHA256
            or selection['protocol_sha256'] != PROTOCOL_SHA256
            or predictions['selected'] != chosen or len(predictions['cases']) != 384
            or chosen['family'] != 'selected_source_coverage'
            or chosen['query_gate'] is not None or chosen['coverage_floor'] != .21
            or chosen['hit_floor'] != .25 or chosen['calibration_equivalent_query_floor'] != .25
            or chosen['feasible'] is not True):
        raise ValueError('The original frozen P3 evidence is inconsistent.')
    from carr_library.semantic import admission_policy_catalog
    policies = admission_policy_catalog()
    selected = policies['selected_edition']['profile']
    if (selected['minimum_similarity'] != .25 or selected['minimum_query_similarity'] != .25
            or selected['minimum_concept_coverage'] != .21
            or selected['selection_sha256'] != SELECTION_SHA256
            or selected['protocol_sha256'] != PROTOCOL_SHA256):
        raise ValueError('Committed selected runtime differs from its frozen P3 representation.')
    for row, expected in zip(predictions['cases'], projected['scopes']):
        if (set(row) != {'query_ordinal', 'document_ordinal', 'admitted'}
                or type(row['admitted']) is not bool
                or any(type(row[key]) is not int or row[key] != expected[key]
                       for key in ('query_ordinal', 'document_ordinal'))):
            raise ValueError('Original P3 prediction and replay scope identities differ.')
    admissions = [row['admitted'] for row in predictions['cases']]
    if (predictions['cases'] != selection['selected_pair_admissions']
            or sum(admissions) != 89):
        raise ValueError('Original P3 decisions changed.')
    return projected, predictions, policies


def source_inventory(extra_paths):
    paths = {p for p in (ROOT / 'src/carr_library').rglob('*.py')}
    paths.update(ROOT / 'scripts' / name for name in (
        'replay_selected_query_development.py', 'observe_selected_query_development.py',
        'evaluate_retrieval.py', 'retrieval_successor_protocol.py'))
    paths.update(Path(p).resolve() for p in extra_paths)
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths)}


def require_committed(inventory, expected_source):
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if actual != expected_source:
        raise ValueError('Replay checkout differs from the frozen source.')
    entries = subprocess.check_output(['git', 'ls-tree', '-r', '-z', 'HEAD', '--', '.'], cwd=ROOT)
    blobs = {}
    for entry in entries.split(b'\0'):
        if entry:
            metadata, name = entry.split(b'\t', 1)
            blobs[name.decode()] = metadata.split()[2].decode()
    for name, digest in inventory.items():
        raw = (ROOT / name).read_bytes()
        blob = sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if sha256(raw).hexdigest() != digest or blobs.get(name) != blob:
            raise ValueError('Replay input/source is not the exact committed blob: ' + name)


def decision_summary(rows):
    complete = [row for row in rows if row['status'] == 'COMPLETE']
    groups = {'overall': complete}
    groups.update({language: [r for r in complete if r['language'] == language]
                   for language in ('uk', 'en', 'sk')})
    counts = {}
    for name, selected in groups.items():
        positive = sum(row['positive'] for row in selected)
        negative = len(selected) - positive
        retained = sum(row['positive'] and row['admitted'] for row in selected)
        admitted_negative = sum(not row['positive'] and row['admitted'] for row in selected)
        counts[name] = dict(positive=positive, retained_positive=retained, negative=negative,
                            admitted_negative=admitted_negative,
                            negative_false_positive_rate=admitted_negative / negative if negative else None)
    # A partial query cannot be counted as an abstention across all editions.
    # Query-level denominators include only completed canonical16-edition rows.
    by_query = {}
    for row in complete:
        if type(row.get('query_ordinal')) is int:
            by_query.setdefault((row['language'], row['query_ordinal']), []).append(row)
    complete_queries = {key: values for key, values in by_query.items()
                        if len(values) == 16
                        and {row.get('document_ordinal') for row in values} == set(range(1, 17))}
    query_counts = {}
    for language in ('overall', 'uk', 'en', 'sk'):
        query_counts[language] = {}
        for subgroup in ('original-negative', 'wrong-edition'):
            eligible = [[row for row in values if row['subgroup'] == subgroup]
                        for (lang, _), values in complete_queries.items()
                        if language == 'overall' or lang == language]
            eligible = [values for values in eligible if values]
            admitted = sum(any(row['admitted'] for row in values) for values in eligible)
            query_counts[language][subgroup] = {
                'queries': len(eligible), 'queries_with_any_admission': admitted,
                'false_positive_rate': admitted / len(eligible) if eligible else None}
    return {'complete_scopes': len(complete), 'counts': counts,
            'fully_evaluated_queries': len(complete_queries),
            'query_negative_subgroups': query_counts,
            'prediction_mismatches': [row['ordinal'] for row in complete
                                      if row['admitted'] != row['predicted_admission']],
            'negative_subgroups': {kind: {
                'negative': sum(row['subgroup'] == kind for row in complete),
                'admitted_negative': sum(row['subgroup'] == kind and row['admitted'] for row in complete)}
                for kind in ('original-negative', 'wrong-edition')}}


def replay(raw, predictions_raw, selection_raw, protocol_raw, model_dir, *, expected_source,
           input_paths, checkpoint=lambda report: None, successor_protocol=None):
    projected, predictions, policies = frozen_inputs(raw, predictions_raw, selection_raw, protocol_raw)
    if successor_protocol is not None:
        import retrieval_successor_protocol as successor
        runtime_binding = successor.bind_runtime(ROOT, expected_source, successor_protocol)
    docs, queries = evaluation.load_gold(raw)
    inventory = source_inventory(input_paths)
    require_committed(inventory, expected_source)
    report = {'schema': 'res11-selected-product-replay/2', 'status': 'INCOMPLETE',
        'source_commit': expected_source, 'source_sha256': inventory,
        'master_fixture_sha256': development.FIXTURE_SHA256,
        'prediction_sha256': PREDICTION_SHA256, 'selection_sha256': SELECTION_SHA256,
        'protocol_sha256': PROTOCOL_SHA256, 'canonical_source_commit': CANONICAL_SOURCE,
        'admission_policy_catalog': policies,
        'scopes': [], 'automatic_retry': False, 'model_instances': 0,
        'rank_observers': 0, 'extra_rank_calls': 0, 'diagnostic_overrides': False,
        'profile_binding': 'EXACT_COMMITTED_SOURCE_AND_EXPLICIT_PUBLIC_EDITION_ARGUMENT',
        'python_socket_policy': 'BLOCKED', 'native_egress': 'NOT_MEASURED',
        'timing_scope': 'ordinary app.search only; sequential scopes; cache may warm; source verification excluded',
        'independent_quality': 'NOT_ASSESSED', 'qualification': 'NOT_DECIDED'}
    if successor_protocol is not None:
        report.update(schema='res11-selected-product-comparison/1',
                      successor_protocol_sha256=successor.PROTOCOL_SHA256,
                      runtime_freeze_binding=runtime_binding)
    start = monotonic()
    ranker = None

    def check():
        if monotonic() - start >= TOTAL_SECONDS:
            raise TimeoutError('Ordinary selected replay total deadline exceeded.')

    def no_network(*args, **kwargs):
        raise AssertionError('Network is forbidden during ordinary selected replay.')

    try:
        checkpoint(report)
        from carr_library.application import LibraryApp
        from carr_library import semantic
        from carr_library.semantic_cache import model_identity
        with ExitStack() as stack:
            for name in ('socket.connect', 'socket.connect_ex', 'create_connection', 'getaddrinfo'):
                stack.enter_context(patch('socket.' + name, no_network))
            tmp = Path(stack.enter_context(TemporaryDirectory(prefix='res11-selected-replay-')))
            check()
            loading = perf_counter()
            ranker = semantic.OfflineSemanticRanker(model_dir)
            report.update(model_instances=1, model_load_ms=(perf_counter() - loading) * 1000,
                          model_manifest=semantic.APPROVED_MANIFEST,
                          model_identity=model_identity(semantic.APPROVED_MANIFEST))
            if evaluation.admission_catalog(ranker) != policies:
                raise ValueError('The actual ordinary ranker configuration changed.')
            app = LibraryApp(tmp / 'library', semantic_ranker=ranker)
            workspace = app.create_workspace('Frozen selected product replay')
            editions, revisions, by_edition = {}, {}, {}
            for identity, original in docs.items():
                check()
                eid = sha256(('res11-gold-edition\0' + identity).encode()).hexdigest()[:32]
                wid = sha256(('res11-gold-work\0' + identity).encode()).hexdigest()[:32]
                imported = app.add_text(workspace, identity, original, work_id=wid, edition_id=eid)
                if imported['edition'] != eid or imported['asset'] != sha256(original.encode()).hexdigest():
                    raise ValueError('Replay import changed the original identity.')
                editions[identity], revisions[eid], by_edition[eid] = eid, imported['id'], identity
            for scope, prediction in zip(projected['scopes'], predictions['cases']):
                check()
                row = {**scope, 'status': 'INCOMPLETE',
                       'predicted_admission': prediction['admitted']}
                report['scopes'].append(row)
                checkpoint(report)
                edition = editions[scope['document_id']]
                statuses = []
                began = perf_counter()
                hits = app.search(workspace, queries[scope['query_ordinal'] - 1][1],
                    mode='semantic', edition_id=edition, limit=100, on_status=statuses.append,
                    timeout=min(SCOPE_SECONDS, TOTAL_SECONDS - (monotonic() - start)))
                elapsed = (perf_counter() - began) * 1000
                if statuses:
                    raise ValueError('Ordinary selected replay degraded instead of running the model.')
                results = development._hits(app, workspace, docs, by_edition, revisions, edition, hits)
                row.update(results, status='COMPLETE', admitted=bool(results['returned_document_ids']),
                           search_milliseconds=elapsed,
                           selected_profile_identity=policies['selected_edition']['identity'],
                           edition_id=edition, revision_id=revisions[edition])
                checkpoint(report)
                check()
            report['versions'] = {p: importlib.metadata.version(p) for p in
                                  ('fastembed', 'onnxruntime', 'tokenizers', 'numpy')}
            report['decision'] = decision_summary(report['scopes'])
            check()
            if successor_protocol is not None:
                report['historical_comparison'] = successor.historical_comparison(report['scopes'])
                report['status'] = successor.COMPARISON_COMPLETE
            else:
                report['status'] = ('MATCH' if report['decision']['complete_scopes'] == 384
                                    and not report['decision']['prediction_mismatches'] else 'FAIL')
    except (Exception, KeyboardInterrupt) as exc:
        report.update(status='FAIL', error={'type': type(exc).__name__, 'message': str(exc)})
    finally:
        report['decision'] = decision_summary(report['scopes'])
        if ranker is not None:
            try:
                semantic.verify_model_bundle(model_dir)
                report['model_after_verified'] = True
            except Exception as exc:
                report.update(status='FAIL', model_after_verified=False,
                    model_after_error={'type': type(exc).__name__, 'message': str(exc)})
        report['source_after_sha256'] = source_inventory(input_paths)
        report['source_unchanged'] = report['source_after_sha256'] == inventory
        if not report['source_unchanged']:
            report['status'] = 'FAIL'
        report['elapsed_seconds'] = monotonic() - start
        report['total_deadline_exceeded'] = report['elapsed_seconds'] >= TOTAL_SECONDS
        if report['total_deadline_exceeded']:
            previous_status = report['status']
            report['status'] = 'FAIL'
            if previous_status in ('MATCH', 'COMPARISON_COMPLETE') and 'error' not in report:
                report['error'] = {'type': 'TimeoutError',
                    'message': 'Ordinary selected replay total deadline exceeded.'}
        checkpoint(report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', type=Path, default=development.FIXTURE)
    parser.add_argument('--predictions', type=Path, required=True)
    parser.add_argument('--selection', type=Path, required=True)
    parser.add_argument('--protocol', type=Path, required=True)
    parser.add_argument('--model-dir', type=Path, required=True)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--successor-protocol', type=Path,
                        help='Explicit frozen successor comparison; default keeps exact historical equality.')
    args = parser.parse_args()
    def read(path, maximum):
        with path.open('rb') as stream:
            raw = stream.read(maximum + 1)
        if not 0 < len(raw) <= maximum:
            raise ValueError('Replay input size exceeds its declared bound.')
        return raw
    raw = read(args.fixture, 1024 * 1024)
    predictions = read(args.predictions, 1024 * 1024)
    selection = read(args.selection, 1024 * 1024)
    protocol = read(args.protocol, 1024 * 1024)
    frozen_inputs(raw, predictions, selection, protocol)
    successor_protocol = None
    input_paths = (args.fixture, args.predictions, args.selection, args.protocol)
    if args.successor_protocol is not None:
        import retrieval_successor_protocol as successor
        successor_protocol = successor.canonical_protocol(ROOT, args.successor_protocol)
        successor.bind_runtime(ROOT, args.expected_source, successor_protocol)
        input_paths += (args.successor_protocol, ROOT / successor_protocol['independent_label_review']['file'])
    # Reserve once; every checkpoint belongs to this one original execution.
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write('{}\n')
    def checkpoint(report):
        staging = args.output.with_name(args.output.name + '.partial')
        with staging.open('w', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, sort_keys=True, allow_nan=False)
            stream.write('\n')
        staging.replace(args.output)
    report = replay(raw, predictions, selection, protocol, args.model_dir,
        expected_source=args.expected_source,
        input_paths=input_paths, checkpoint=checkpoint, successor_protocol=successor_protocol)
    summary = {key: report[key] for key in ('schema', 'status', 'source_commit', 'decision',
                                           'elapsed_seconds', 'qualification')}
    if successor_protocol is not None:
        summary['historical_comparison'] = report.get('historical_comparison')
    print(json.dumps(summary, sort_keys=True))
    expected_status = 'COMPARISON_COMPLETE' if successor_protocol is not None else 'MATCH'
    raise SystemExit(0 if report['status'] == expected_status else 2)


if __name__ == '__main__':
    main()
