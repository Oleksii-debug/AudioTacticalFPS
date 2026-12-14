"""Separate DEVELOPMENT_ONLY P8 trace; never an ordinary qualification receipt.

Requires the original terminal FAIL receipt and pre-acquired exact local models.
Run only in an authorized isolated native job. No network acquisition, retry,
extra inference, production activation, new calibration, or quality decision.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import platform
import socket
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from observe_p8_ordinary_stages import trace_search, compare_first_pair

ORIGINAL_SOURCE = '2e855b2d8e508af237b3d2542f870d8b8510292a'
ORIGINAL_REPORT_BYTES = 518183
ORIGINAL_REPORT_SHA256 = 'c51ca5b6c017109f6215b89525c4c2b3942217f361b304fbd43db5eadd55579c'


def verify_original_report(raw):
    """Require the actual first ordinary FAIL bytes, not a reconstructed report."""
    if (type(raw) is not bytes or len(raw) != ORIGINAL_REPORT_BYTES
            or sha256(raw).hexdigest() != ORIGINAL_REPORT_SHA256):
        raise ValueError('Original ordinary FAIL receipt byte identity differs.')
    return raw


def reproduction_summary(scopes, original_mismatches):
    """Keep the new instrumented trace distinct from the original ordinary FAIL."""
    if len(scopes) != 384:
        raise ValueError('Diagnostic reproduction requires all 384 completed scopes.')
    archived, current, changed = [], [], []
    for ordinal, row in enumerate(scopes, 1):
        if (row.get('status') != 'COMPLETE' or type(row.get('ordinal')) is not int
                or row['ordinal'] != ordinal or any(type(row.get(key)) is not bool for key in (
                    'development_admitted', 'original_ordinary_admitted', 'admitted'))):
            raise ValueError('Diagnostic reproduction scope identity differs.')
        predicted, original, live = (row[key] for key in (
            'development_admitted', 'original_ordinary_admitted', 'admitted'))
        if original != predicted:
            archived.append(ordinal)
        if live != predicted:
            current.append(ordinal)
        if live != original:
            changed.append(ordinal)
    if len(archived) != 23 or archived != original_mismatches:
        raise ValueError('Archived diagnostic mismatch inventory differs.')
    old, new = set(archived), set(current)
    return {'status': 'EXACT_ORIGINAL_ADMISSION_REPRODUCED' if not changed else 'ORIGINAL_ADMISSION_DRIFT',
            'original_mismatch_ordinals': archived,
            'instrumented_mismatch_ordinals': current,
            'reproduced_mismatch_ordinals': sorted(old & new),
            'no_longer_reproduced_ordinals': sorted(old - new),
            'new_mismatch_ordinals': sorted(new - old),
            'changed_ordinary_admission_ordinals': changed,
            'quality_acceptance': 'NOT_ASSESSED'}


def inventory(replay):
    values = replay.source_inventory()
    for name in ('run_p8_stage_trace.py', 'observe_p8_ordinary_stages.py',
                 'test_p8_stage_trace.py'):
        path = replay.ROOT / 'scripts' / name
        values[path.relative_to(replay.ROOT).as_posix()] = sha256(path.read_bytes()).hexdigest()
    feature_path = replay.ROOT / Path(replay.SELECTION_PATH).with_name('features.json')
    values[feature_path.relative_to(replay.ROOT).as_posix()] = sha256(feature_path.read_bytes()).hexdigest()
    return values


@contextmanager
def block_python_connection_paths():
    """Block common Python connection entrypoints; not native egress isolation."""
    def no_network(*args, **kwargs):
        raise AssertionError('Network forbidden during P8 diagnostic execution.')
    with ExitStack() as stack:
        for name in ('connect', 'connect_ex'):
            stack.enter_context(patch.object(socket.socket, name, no_network))
        for name in ('create_connection', 'getaddrinfo'):
            stack.enter_context(patch.object(socket, name, no_network))
        yield


def run(args, checkpoint):
    import replay_p8_selected_development as replay
    from carr_library import semantic, semantic_p8 as joint, semantic_p8_runtime
    from carr_library.application import LibraryApp
    from carr_library.search import thematic

    start = monotonic()
    report = {'schema': 'res11-p8-passive-stage-trace/1', 'status': 'INCOMPLETE',
              'source_commit': args.expected_source, 'original_source': ORIGINAL_SOURCE,
              'scope': 'DEVELOPMENT_ONLY_NOT_QUALITY', 'quality_acceptance': 'NOT_ASSESSED',
              'production_activation': False, 'automatic_retry': False,
              'extra_pair_calls': 0, 'extra_rank_calls': 0,
              'python_socket_policy': 'COMMON_CONNECTION_PATHS_BLOCKED_DURING_EXECUTION',
              'native_egress': 'NOT_MEASURED', 'scopes': []}
    ranker = None
    before = None

    def remaining():
        value = replay.TOTAL_SECONDS - (monotonic() - start)
        if value <= 0:
            raise TimeoutError('P8 diagnostic deadline exceeded.')
        return min(replay.SCOPE_SECONDS, value)

    def verify(condition, message):
        if not condition:
            raise ValueError(message)

    try:
        # The previous source inventory and all384 fixed input identities must
        # validate before any model initialization. Original FAIL stays FAIL.
        replay.preflight(args.expected_source)
        before = inventory(replay)
        replay.historical.require_committed(before, args.expected_source)
        raw = verify_original_report(replay.read(args.original_report, 4 * 1024 * 1024))
        original = json.loads(raw, object_pairs_hook=replay.evaluation.unique_object)
        bound = replay.bind_completed_replay(original, replay.ROOT, ORIGINAL_SOURCE)
        verify(bound['status'] == 'FAIL_PREDICTION_PARITY_ONLY',
               'Requires the preserved original ordinary parity FAIL.')
        mismatches = [r['ordinal'] for r in original['scopes']
                      if r['admitted'] != r['predicted_admission']]
        verify(len(mismatches) == 23, 'Original mismatch inventory differs.')
        raws = {name: replay.read(path) for name, path in replay.input_paths().items()}
        projected, expected, policies, _ = replay.frozen_inputs(raws)
        from carr_library.semantic_p8_runtime import DEVELOPMENT_FEATURES_SHA256, PAIR_SCORE_CUTOFF
        feature_path = replay.ROOT / Path(replay.SELECTION_PATH).with_name('features.json')
        feature_raw = replay.read(feature_path)
        verify(sha256(feature_raw).hexdigest() == DEVELOPMENT_FEATURES_SHA256,
               'First direct feature identity differs.')
        first = json.loads(feature_raw, object_pairs_hook=replay.evaluation.unique_object)
        verify(len(first['scopes']) == 384 and all(
            a['ordinal'] == b['ordinal'] and a['query_ordinal'] == b['query_ordinal']
            and a['document_id'] == b['document_id']
            for a, b in zip(first['scopes'], projected['scopes'])),
            'First direct feature scope differs.')
        report['first_direct_features_sha256'] = DEVELOPMENT_FEATURES_SHA256
        docs, queries = replay.evaluation.load_gold(raws['fixture'])
        report.update(original_report_sha256=sha256(raw).hexdigest(),
                      original_mismatches=mismatches, source_sha256=before,
                      host={'system': platform.system(), 'release': platform.release(),
                            'version': platform.version(), 'machine': platform.machine(),
                            'processor': platform.processor(), 'python': platform.python_version()},
                      versions={p: importlib.metadata.version(p) for p in
                                ('fastembed', 'onnxruntime', 'tokenizers', 'numpy')})
        checkpoint(report)
        with ExitStack() as stack:
            stack.enter_context(block_python_connection_paths())
            tmp = Path(stack.enter_context(TemporaryDirectory(prefix='res11-p8-stage-trace-')))
            remaining()
            semantic.verify_model_bundle(args.model_dir)
            joint.verify_bundle(args.pair_model_dir)
            ranker = semantic_p8_runtime.P8OfflineSemanticRanker(
                args.model_dir, pair_model_dir=args.pair_model_dir)
            verify(replay.same(replay.evaluation.admission_catalog(ranker), policies),
                   'Frozen ordinary admission policy differs.')
            report['pair_graph_contract'] = ranker.pair_scorer.graph_contract
            report['native_providers'] = ranker.pair_scorer.session.get_providers()
            app = LibraryApp(tmp / 'library', semantic_ranker=ranker)
            workspace = app.create_workspace('Sealed P8 diagnostic')
            editions, revisions, by_edition = {}, {}, {}
            for identity, source in docs.items():
                remaining()
                edition = sha256(('res11-gold-edition\0' + identity).encode()).hexdigest()[:32]
                work = sha256(('res11-gold-work\0' + identity).encode()).hexdigest()[:32]
                imported = app.add_text(workspace, identity, source, work_id=work, edition_id=edition)
                verify(imported['edition'] == edition and imported['asset'] == sha256(source.encode()).hexdigest(),
                       'Original source identity differs.')
                editions[identity], revisions[edition], by_edition[edition] = edition, imported['id'], identity
            # Keep all384 original scope calls and cache order; no extra direct
            # model comparison. This receipt is explicitly instrumented.
            for scope, prediction, prior, direct in zip(projected['scopes'], expected, original['scopes'], first['scopes']):
                remaining()
                edition = editions[scope['document_id']]
                query = queries[scope['query_ordinal'] - 1][1]
                row = {'ordinal': scope['ordinal'], 'status': 'INCOMPLETE',
                       'development_admitted': prediction['predicted_admission'],
                       'original_ordinary_admitted': prior['admitted']}
                report['scopes'].append(row)
                checkpoint(report)
                hits, stages = trace_search(app, workspace, edition, query, timeout=remaining(),
                                             semantic=semantic, joint=joint, thematic=thematic)
                result = replay.development._hits(app, workspace, docs, by_edition, revisions, edition, hits)
                row.update(status='COMPLETE', admitted=bool(result['returned_document_ids']),
                           source_verified_hits=result['source_verified_hits'], stages=stages,
                           first_direct_comparison=compare_first_pair(stages, direct, PAIR_SCORE_CUTOFF))
                checkpoint(report)
            verify(len(report['scopes']) == 384, 'Incomplete diagnostic scope.')
            report['original_admission_reproduction'] = reproduction_summary(report['scopes'], mismatches)
            report['status'] = 'COMPLETE_DEVELOPMENT_TRACE'
    except (Exception, KeyboardInterrupt) as exc:
        # Exception strings can contain source text or local paths.
        report.update(status='FAIL', error_type=type(exc).__name__)
    finally:
        if ranker is not None:
            try:
                semantic.verify_model_bundle(args.model_dir)
                joint.verify_bundle(args.pair_model_dir)
                report['model_after_verified'] = True
            except Exception:
                report.update(status='FAIL', model_after_verified=False)
            try:
                ranker.pair_scorer.close()
                report['pair_runtime_released'] = True
            except Exception:
                report.update(status='FAIL', pair_runtime_released=False)
        if before is not None:
            try:
                after = inventory(replay)
                replay.historical.require_committed(after, args.expected_source)
                verify(after == before, 'Diagnostic source changed.')
                report['source_unchanged'] = True
            except Exception:
                report.update(status='FAIL', source_unchanged=False)
        report['elapsed_seconds'] = monotonic() - start
        if report['elapsed_seconds'] >= replay.TOTAL_SECONDS:
            report.update(status='FAIL', deadline_exceeded=True)
        checkpoint(report)
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--original-report', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--pair-model-dir', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write('{}\n')

    def checkpoint(report):
        staging = args.output.with_name(args.output.name + '.partial')
        with staging.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, sort_keys=True, ensure_ascii=False, allow_nan=False)
            stream.write('\n')
        staging.replace(args.output)

    report = run(args, checkpoint)
    print(json.dumps({key: report[key] for key in ('schema', 'status', 'source_commit')}, sort_keys=True))
    raise SystemExit(0 if report['status'] == 'COMPLETE_DEVELOPMENT_TRACE' else 2)


if __name__ == '__main__':
    main()
