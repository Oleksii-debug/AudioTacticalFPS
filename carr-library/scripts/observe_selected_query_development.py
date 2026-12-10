"""Frozen selected-edition DEVELOPMENT projection and passive MiniLM observations.

This program accepts only the existing development fixture. It changes no
production default, creates no acceptance corpus and never qualifies a product.
Collection requires an already sealed approved local model; it cannot download.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import sha1, sha256
import importlib.metadata
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic, perf_counter
from unittest.mock import patch

import evaluate_retrieval as evaluation

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
FIXTURE_SHA256 = '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'
PROTOCOL_PATH = ROOT / 'docs/acceptance/res11-selected-development-20261209/PROTOCOL.json'
QUERY_GRID = tuple(i / 1000 for i in (250, 300, 350, 400, 435, 450, 500, 550, 600, 650))
COVERAGE_GRID = tuple(i / 100 for i in range(0, 66, 5))
HIT_FLOOR = .25
MAX_WINDOWS = 500
MAX_ANCHORS = 4
SCOPE_SECONDS = 60.0
COLLECTION_SECONDS = 1200.0
SOURCE_PATHS = (
    'scripts/observe_selected_query_development.py', 'scripts/evaluate_retrieval.py',
    'src/carr_library/application.py', 'src/carr_library/semantic.py',
    'src/carr_library/semantic_cache.py', 'src/carr_library/search/semantic_windows.py',
    'src/carr_library/search/semantic_coverage.py', 'src/carr_library/search/thematic.py',
    'src/carr_library/search/question_terms.py', 'src/carr_library/search/ranking.py')


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def protocol():
    return {
        'schema': 'res11-selected-development-protocol/1',
        'master_fixture_sha256': FIXTURE_SHA256,
        'scope': 'DEVELOPMENT_ONLY; no held-out input or production activation',
        'projection': 'query-major Cartesian product of 24 original queries and 16 original editions',
        'projection_loader': 'own explicit scoped development record; unchanged load_gold validates the master only, retaining its query uniqueness,100-query and mixed-label guards',
        'labels': 'original relevance intersect explicit selected edition; master bytes unchanged',
        'counts': {'scopes': 384, 'positive': 36, 'negative': 348,
                   'original-negative': 192, 'wrong-edition': 156},
        'private_observation_profile': {'minimum_similarity': HIT_FLOOR,
            'minimum_query_similarity': None, 'minimum_concept_coverage': 0.0},
        'observation': 'ordinary LibraryApp.search with explicit stable edition_id; passive wrappers return original results',
        'complete_features': 'inside that same read snapshot, replay the unchanged bound rank method on each original .25-eligible window; require exact cosine parity; retain every original window',
        'phrase_statistic': 'minimum query-phrase maximum source-phrase cosine within one window; original covers reduction and phrase protocol',
        'source_guards': 'ordinary sealed model, current source keys, full tokens, per-library cache, cancellation and original budgets',
        'multiwindow': 'keep all windows; each candidate uses only its four strongest eligible same-window anchors',
        'maximum_extra_rank_calls_per_scope': MAX_WINDOWS,
        'maximum_total_rank_calls': 384 * (1 + MAX_WINDOWS),
        'maximum_additional_native_text_inputs_per_window': 2 + 24 + 384,
        'additional_model_instances': 0,
        'query_grid': list(QUERY_GRID), 'coverage_grid': list(COVERAGE_GRID),
        'candidate_count': len(QUERY_GRID) * len(COVERAGE_GRID),
        'candidate_decision': 'ordinary thematic result OR (query max meets query floor AND one of first four qualifying windows meets coverage floor)',
        'positive_constraint': '100% positive selected scopes overall and separately uk/en/sk',
        'objective': ['fewest admitted negative scopes', 'fewest predicted coverage-window evaluations',
                      'smallest query floor', 'smallest coverage floor'],
        'complexity_note': 'predicted sequential covers calls, not measured latency; one existing model/channel family only',
        'negative_reporting': ['original-negative', 'wrong-edition', 'overall', 'per-language',
                               'original negative queries with any admitted selected scope'],
        'empty_candidate_set': 'NO_ADMISSIBLE_PROFILE; no fallback or relaxed retention',
        'scope_timeout_seconds': SCOPE_SECONDS,
        'collection_timeout_seconds_including_model_load': COLLECTION_SECONDS,
        'global_profile': {'query': .435, 'coverage': .30, 'hit': HIT_FLOOR, 'changed': False},
        'required_next_step': 'freeze selected diagnostic pair, replay all384 actual explicit scopes without observers, preserve global original/exposed regressions, then fresh independent qualification',
        'acceptance_unchanged': {'selected_recall_at_5': 1.0, 'false_positive_rate_limit': .10,
                                 'p95_milliseconds': 2000},
        'timing': 'instrumented collection is not product latency qualification',
        'model_execution_before_freeze': 'FORBIDDEN',
    }


def checked_protocol():
    raw = PROTOCOL_PATH.read_bytes()
    if json.loads(raw, object_pairs_hook=evaluation.unique_object) != protocol():
        raise ValueError('Frozen selected-development protocol mismatch.')
    from carr_library import semantic
    from carr_library.search import semantic_coverage, semantic_windows
    if (semantic.DEFAULT_QUERY_SIMILARITY != .435 or semantic_coverage.DEFAULT_CONCEPT_COVERAGE != .30
            or semantic_coverage.MAX_CANDIDATE_WINDOWS != MAX_ANCHORS
            or semantic_coverage.MAX_QUERY_PHRASES != 24 or semantic_coverage.MAX_SOURCE_PHRASES != 384
            or semantic_coverage.PHRASE_BATCH_SIZE != 8 or semantic_windows.MAX_WINDOWS != MAX_WINDOWS):
        raise ValueError('Original source profile or observation bounds changed.')
    return sha256(raw).hexdigest()


def projection(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 1024 * 1024 or sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError('Only the unchanged DEVELOPMENT fixture is permitted.')
    docs, queries = evaluation.load_gold(raw)
    if len(docs) != 16 or len(queries) != 24:
        raise ValueError('Development fixture shape changed.')
    scopes = []
    for qi, (language, text, relevant) in enumerate(queries, 1):
        for di, (identity, original) in enumerate(docs.items(), 1):
            positive = identity in relevant
            scopes.append({'ordinal': len(scopes) + 1, 'query_ordinal': qi,
                'language': language, 'document_ordinal': di, 'document_id': identity,
                'query_sha256': sha256(text.encode()).hexdigest(),
                'source_sha256': sha256(original.encode()).hexdigest(),
                'positive': positive,
                'scoped_relevant': [identity] if positive else [],
                'subgroup': 'positive' if positive else ('wrong-edition' if relevant else 'original-negative')})
    master = json.loads(raw, object_pairs_hook=evaluation.unique_object)
    counts = Counter(x['subgroup'] for x in scopes)
    if counts != {'positive': 36, 'original-negative': 192, 'wrong-edition': 156}:
        raise ValueError('Development scope denominators changed.')
    return {'schema': 'res11-selected-development-projection/1',
            'master_fixture_sha256': FIXTURE_SHA256, 'master': master, 'scopes': scopes}


def _finite(value, *, minimum=-1.000001, maximum=1.000001):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError('Invalid observed numeric feature.')
    return float(value)


def _key(value, expected):
    if (type(value) not in (tuple, list) or len(value) != 4
            or any(type(x) is not str or not x or len(x) > 256 for x in value)
            or tuple(value[:3]) != expected):
        raise ValueError('Observed window escaped the exact selected source.')
    return tuple(value)


def capture_rank(bound_rank, query, candidates, options, *, check):
    """Observe original functions and preserve every numeric/admission return."""
    from carr_library import semantic
    from carr_library.search import semantic_coverage
    import numpy as np
    original_scores, original_covers = semantic.cosine_scores, semantic_coverage.covers
    scores, coverage = [], []

    def observe_scores(*args):
        check()
        result = original_scores(*args)
        scores.append(list(result))
        check()
        return result

    def observe_covers(q, s, floor, *, check):
        result = original_covers(q, s, floor, check=check)
        check()
        matrix = np.einsum('ij,kj->ik', np.asarray(q, dtype=np.float64),
                           np.asarray(s, dtype=np.float64), optimize=False)
        value = _finite(float(np.min(np.max(matrix, axis=1))))
        if result is not bool(value >= floor):
            raise ValueError('Passive coverage observation changed the original decision.')
        coverage.append({'value': value, 'query_phrases': len(q), 'source_phrases': len(s)})
        check()
        return result

    started = perf_counter()
    with patch.object(semantic, 'cosine_scores', observe_scores), \
            patch.object(semantic_coverage, 'covers', observe_covers):
        returned = bound_rank(query, candidates, **options)
    check()
    if len(scores) != 1 or len(scores[0]) != len(candidates):
        raise ValueError('Expected exactly one complete original cosine observation.')
    if [k for k, _ in scores[0]] != [k for k, _ in candidates]:
        raise ValueError('Cosine observation changed source order.')
    return {'scores': scores[0], 'coverage': coverage, 'returned': returned,
            'milliseconds': (perf_counter() - started) * 1000}


def observe_search(app, workspace, edition, revision, query, *, deadline, cancelled=lambda: False):
    """All per-window observations finish before the original read snapshot closes."""
    from carr_library.search.semantic_coverage import phrases
    ranker = app.semantic_ranker
    if (ranker.minimum_similarity != HIT_FLOOR or ranker.minimum_query_similarity is not None
            or ranker.minimum_concept_coverage != 0.0):
        raise ValueError('The private development observation profile is required.')
    expected = (workspace, edition, revision)
    bound_rank = ranker.rank
    calls, windows, main = [], [], None
    extra_calls, extra_texts = 0, 0

    def check():
        if cancelled() or monotonic() >= deadline:
            raise TimeoutError('Selected development scope cancelled or timed out.')

    def observe(query_seen, candidates, **options):
        nonlocal main, extra_calls, extra_texts
        check()
        if calls or query_seen != query or type(candidates) is not tuple or not 0 < len(candidates) <= MAX_WINDOWS:
            raise ValueError('Expected one bounded ordinary selected-source rank call.')
        calls.append(True)
        keys = [_key(k, expected) for k, _ in candidates]
        if len(set(keys)) != len(keys):
            raise ValueError('Duplicate selected window.')
        main = capture_rank(bound_rank, query, candidates, options, check=check)
        main['cache'] = dict(ranker.cache_statistics)
        initial = dict(main['scores'])
        for key, text in candidates:
            check()
            score = _finite(initial[key])
            row = {'key': list(key), 'text': text, 'source_sha256': sha256(text.encode()).hexdigest(),
                   'cosine': score, 'coverage': None, 'coverage_state': 'below-hit-floor',
                   'query_phrases': 0, 'source_phrases': 0}
            windows.append(row)
            if score < HIT_FLOOR:
                continue
            qparts, sparts = phrases(query, check=check), phrases(text, source=True, check=check)
            row.update(query_phrases=len(qparts), source_phrases=len(sparts))
            if not qparts or not sparts:
                row['coverage_state'] = 'empty-phrases'
                continue
            # The exact original source tuple remains authorized inside the
            # caller's active read snapshot. Only the candidate list is narrowed.
            remaining = min(options['timeout'], SCOPE_SECONDS, deadline - monotonic())
            if remaining <= 0:
                check()
                raise TimeoutError('Selected development observation budget expired.')
            per_window = capture_rank(bound_rank, query, ((key, text),),
                                      {**options, 'timeout': remaining}, check=check)
            extra_calls += 1
            extra_texts += ranker.cache_statistics['embedded_texts']
            if per_window['scores'] != [(key, initial[key])] or len(per_window['coverage']) != 1:
                raise ValueError('Incomplete selected feature or changed cached cosine.')
            cov = per_window['coverage'][0]
            if cov['query_phrases'] != len(qparts) or cov['source_phrases'] != len(sparts):
                raise ValueError('Observed phrase counts changed.')
            row.update(coverage=cov['value'], coverage_state='observed', paired_cosine_exact=True)
        check()
        return main['returned']

    statuses = []
    started = perf_counter()
    check()
    with patch.object(ranker, 'rank', observe):
        hits = app.search(workspace, query, mode='semantic', edition_id=edition, limit=100,
                          timeout=min(SCOPE_SECONDS, deadline - monotonic()), cancelled=cancelled,
                          on_status=statuses.append, ranking='diverse')
    check()
    if statuses or len(calls) != 1 or main is None:
        raise ValueError('Selected semantic route degraded or was not observed.')
    return hits, {'windows': windows, 'ordinary_rank_ms': main['milliseconds'],
                  'instrumented_scope_ms': (perf_counter() - started) * 1000,
                  'extra_rank_calls': extra_calls, 'extra_embedded_texts': extra_texts,
                  'ordinary_inputs': [{'key': list(k), 'source_sha256': w['source_sha256']}
                                      for (k, _), w in zip(main['scores'], windows)],
                  'ordinary_cache': main['cache'], 'ordinary_returned_keys': [list(k) for k in main['returned']]}


def source_hashes():
    paths = set(SOURCE_PATHS)
    paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT / 'src/carr_library').rglob('*.py'))
    paths.add(PROTOCOL_PATH.relative_to(ROOT).as_posix())
    paths.add(FIXTURE.relative_to(ROOT).as_posix())
    return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in sorted(paths)}


def revision():
    return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()


def require_committed_inputs(hashes):
    """No inference from an uncommitted protocol, observer or production input."""
    tree = subprocess.check_output(['git', 'ls-tree', '-r', '-z', 'HEAD', '--',
        'src/carr_library', 'scripts/observe_selected_query_development.py', 'scripts/evaluate_retrieval.py',
        PROTOCOL_PATH.relative_to(ROOT).as_posix(), FIXTURE.relative_to(ROOT).as_posix()], cwd=ROOT)
    blobs = {}
    for entry in tree.split(b'\0'):
        if not entry:
            continue
        metadata, name = entry.split(b'\t', 1)
        blobs[name.decode()] = metadata.split()[2].decode()
    for name, expected in hashes.items():
        raw = (ROOT / name).read_bytes()
        blob = sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if sha256(raw).hexdigest() != expected or blobs.get(name) != blob:
            raise ValueError('Commit exact protocol/source bytes before development inference: ' + name)


def _hits(app, workspace, docs, by_edition, revisions, selected, hits):
    if any(h.edition_id != selected or h.revision != revisions[selected] for h in hits):
        raise ValueError('Returned hit escaped the selected original revision.')
    identities = evaluation.verify_hit_sources(app, workspace, docs, by_edition, hits)
    return {'returned_document_ids': identities, 'source_verified_hits': len(identities)}


def collect(raw, model_dir, *, checkpoint=lambda report: None):
    projected = projection(raw)  # Reject any other corpus before model construction.
    protocol_sha = checked_protocol()
    docs, queries = evaluation.load_gold(raw)
    report = {'schema': 'res11-selected-development-features/1', 'status': 'INCOMPLETE',
        'fixture_sha256': FIXTURE_SHA256, 'projection_sha256': sha256(encoded(projected)).hexdigest(),
        'protocol': protocol(), 'protocol_sha256': protocol_sha, 'source_sha256': source_hashes(),
        'source_commit': revision(),
        'scopes': [], 'qualification': 'NOT_DECIDED', 'production_activation': False,
        'independent_cohort': 'NOT_READ_NOT_RUN', 'native_egress': 'NOT_MEASURED',
        'python_socket_policy': 'BLOCKED', 'timing_scope': 'INSTRUMENTED_DEVELOPMENT_NOT_PRODUCT_LATENCY'}
    began = monotonic()
    ranker = None
    try:
        checkpoint(report)
        require_committed_inputs(report['source_sha256'])
        from carr_library.application import LibraryApp
        from carr_library import semantic
        from carr_library.semantic_cache import model_identity
        from carr_library.search.semantic_coverage import protocol as phrase_protocol

        def check():
            if monotonic() - began >= COLLECTION_SECONDS:
                raise TimeoutError('Selected development collection deadline exceeded.')

        def no_network(*args, **kwargs):
            raise AssertionError('Network is forbidden during development observation.')

        with ExitStack() as stack:
            for name in ('socket.connect', 'socket.connect_ex', 'create_connection', 'getaddrinfo'):
                stack.enter_context(patch('socket.' + name, no_network))
            tmp = Path(stack.enter_context(TemporaryDirectory(prefix='res11-selected-dev-')))
            check()
            ranker = semantic.OfflineSemanticRanker(model_dir, minimum_similarity=HIT_FLOOR,
                minimum_query_similarity=None, minimum_concept_coverage=0.0)
            report.update(model_identity=model_identity(semantic.APPROVED_MANIFEST),
                          model_manifest=semantic.APPROVED_MANIFEST, phrase_protocol=phrase_protocol())
            check()
            app = LibraryApp(tmp / 'library', semantic_ranker=ranker)
            workspace = app.create_workspace('Immutable selected-scope development')
            editions, revisions, by_edition = {}, {}, {}
            for identity, original in docs.items():
                check()
                eid = sha256(('res11-gold-edition\0' + identity).encode()).hexdigest()[:32]
                wid = sha256(('res11-gold-work\0' + identity).encode()).hexdigest()[:32]
                imported = app.add_text(workspace, identity, original, work_id=wid, edition_id=eid)
                if imported['edition'] != eid or imported['asset'] != sha256(original.encode()).hexdigest():
                    raise ValueError('Development import changed exact source identity.')
                editions[identity], revisions[eid], by_edition[eid] = eid, imported['id'], identity
            for scope in projected['scopes']:
                check()
                row = {**scope, 'status': 'INCOMPLETE'}
                report['scopes'].append(row)
                checkpoint(report)
                query = queries[scope['query_ordinal'] - 1][1]
                edition = editions[scope['document_id']]
                deadline = min(began + COLLECTION_SECONDS, monotonic() + SCOPE_SECONDS)
                started = perf_counter()
                thematic = app.search(workspace, query, mode='thematic', edition_id=edition,
                                     limit=100, timeout=min(SCOPE_SECONDS, deadline - monotonic()))
                row['thematic'] = {**_hits(app, workspace, docs, by_edition, revisions, edition, thematic),
                                   'milliseconds': (perf_counter() - started) * 1000}
                hits, observed = observe_search(app, workspace, edition, revisions[edition], query,
                                                 deadline=deadline)
                row.update(observed)
                row.update(workspace_id=workspace, edition_id=edition, revision_id=revisions[edition],
                           semantic=_hits(app, workspace, docs, by_edition, revisions, edition, hits),
                           status='COMPLETE')
                if bool(row['semantic']['returned_document_ids']) != predict(row, HIT_FLOOR, 0.0)[0]:
                    raise ValueError('Feature replay disagrees with actual diagnostic hybrid result.')
                checkpoint(report)
            report['versions'] = {p: importlib.metadata.version(p) for p in
                                  ('fastembed', 'onnxruntime', 'tokenizers', 'numpy')}
            report['status'] = 'COMPLETE'
    except (Exception, KeyboardInterrupt) as exc:
        report['status'] = 'FAIL'
        report['error'] = {'type': type(exc).__name__, 'message': str(exc)}
    finally:
        if ranker is not None:
            try:
                semantic.verify_model_bundle(model_dir)
                report['model_after_verified'] = True
            except Exception as exc:
                report['model_after_verified'] = False
                report['status'] = 'FAIL'
                report['model_after_error'] = {'type': type(exc).__name__, 'message': str(exc)}
        report['source_after_sha256'] = source_hashes()
        if report['source_after_sha256'] != report['source_sha256']:
            report['status'] = 'FAIL'
            report['source_unchanged'] = False
        else:
            report['source_unchanged'] = True
        report['elapsed_seconds'] = monotonic() - began
        checkpoint(report)
    return report


def predict_semantic(row, query_floor, coverage_floor):
    """Finite original-anchor arithmetic, independent of the lexical channel."""
    windows = sorted(row['windows'], key=lambda w: (-w['cosine'], tuple(w['key'])))
    anchors = [w for w in windows if w['cosine'] >= query_floor][:MAX_ANCHORS]
    semantic = False
    evaluations = 0
    for window in anchors:
        if window['coverage_state'] == 'empty-phrases':
            continue
        if window['coverage_state'] != 'observed':
            raise ValueError('Selected-window coverage is missing; cannot select.')
        evaluations += 1
        if window['coverage'] >= coverage_floor:
            semantic = True
            break
    return semantic, evaluations


def predict(row, query_floor, coverage_floor):
    """Finite arithmetic only; an admission is not a native quality PASS."""
    semantic, evaluations = predict_semantic(row, query_floor, coverage_floor)
    return bool(row['thematic']['returned_document_ids']) or semantic, evaluations


def validate_features(report, raw):
    projected = projection(raw)
    from carr_library import semantic
    from carr_library.semantic_cache import model_identity
    from carr_library.search.semantic_coverage import protocol as phrase_protocol
    if (report.get('schema') != 'res11-selected-development-features/1'
            or report.get('status') != 'COMPLETE' or report.get('fixture_sha256') != FIXTURE_SHA256
            or report.get('source_commit') != revision()
            or report.get('projection_sha256') != sha256(encoded(projected)).hexdigest()
            or report.get('protocol') != protocol() or report.get('protocol_sha256') != checked_protocol()
            or report.get('model_identity') != model_identity(semantic.APPROVED_MANIFEST)
            or report.get('model_manifest') != semantic.APPROVED_MANIFEST
            or report.get('phrase_protocol') != phrase_protocol()
            or report.get('source_sha256') != source_hashes()
            or report.get('source_after_sha256') != report.get('source_sha256')
            or report.get('source_unchanged') is not True
            or report.get('model_after_verified') is not True
            or report.get('production_activation') is not False
            or report.get('independent_cohort') != 'NOT_READ_NOT_RUN'
            or type(report.get('scopes')) is not list or len(report['scopes']) != 384):
        raise ValueError('Incomplete, foreign or changed development feature receipt.')
    originals = {d['id']: d['text'] for d in projected['master']['documents']}
    bindings = {}
    workspace_seen = None
    for row, expected in zip(report['scopes'], projected['scopes']):
        if any(row.get(k) != v or type(row.get(k)) is not type(v) for k, v in expected.items()):
            raise ValueError('Development projection identity or label changed.')
        if row.get('status') != 'COMPLETE' or type(row.get('windows')) is not list or not 0 < len(row['windows']) <= MAX_WINDOWS:
            raise ValueError('Incomplete selected window observations.')
        scope = tuple(row.get(k) for k in ('workspace_id', 'edition_id', 'revision_id'))
        canonical_edition = sha256(('res11-gold-edition\0' + expected['document_id']).encode()).hexdigest()[:32]
        if scope[1] != canonical_edition:
            raise ValueError('Selected stable edition identity changed.')
        if workspace_seen is None:
            workspace_seen = scope[0]
        if workspace_seen != scope[0] or bindings.setdefault(expected['document_id'], scope) != scope:
            raise ValueError('Selected development source binding changed between scopes.')
        keys = []
        for window in row['windows']:
            keys.append(_key(window.get('key'), scope))
            score = _finite(window.get('cosine'))
            digest = window.get('source_sha256')
            text = window.get('text')
            if (type(text) is not str or not text or len(text) > 200000
                    or text not in originals[expected['document_id']]
                    or digest != sha256(text.encode()).hexdigest()):
                raise ValueError('Missing exact window text identity.')
            state = window.get('coverage_state')
            if score < HIT_FLOOR:
                if state != 'below-hit-floor' or window.get('coverage') is not None:
                    raise ValueError('Ineligible window feature mismatch.')
            elif state == 'observed':
                _finite(window.get('coverage'))
                if window.get('paired_cosine_exact') is not True:
                    raise ValueError('Selected-window cosine parity was not established.')
                if (type(window.get('query_phrases')) is not int or not 1 <= window['query_phrases'] <= 24
                        or type(window.get('source_phrases')) is not int or not 1 <= window['source_phrases'] <= 384):
                    raise ValueError('Invalid observed phrase bounds.')
            elif (state != 'empty-phrases' or window.get('coverage') is not None
                  or type(window.get('query_phrases')) is not int
                  or type(window.get('source_phrases')) is not int
                  or not 0 <= window['query_phrases'] <= 24
                  or not 0 <= window['source_phrases'] <= 384
                  or (window['query_phrases'] != 0 and window['source_phrases'] != 0)):
                raise ValueError('Eligible selected coverage was not observed.')
        if len(keys) != len(set(keys)):
            raise ValueError('Duplicate selected source window.')
        if row.get('ordinary_inputs') != [{'key': w['key'], 'source_sha256': w['source_sha256']}
                                         for w in row['windows']]:
            raise ValueError('Full ordinary source-window observation was not preserved.')
        if (type(row.get('extra_rank_calls')) is not int
                or row['extra_rank_calls'] != sum(w['coverage_state'] == 'observed' for w in row['windows'])
                or type(row.get('extra_embedded_texts')) is not int
                or not 0 <= row['extra_embedded_texts'] <= row['extra_rank_calls'] * (2 + 24 + 384)):
            raise ValueError('Additional observation bound or coverage count changed.')
        admitted, _ = predict_semantic(row, HIT_FLOOR, 0.0)
        ordinary_keys = [w['key'] for w in sorted(row['windows'], key=lambda w: (-w['cosine'], tuple(w['key'])))
                         if w['cosine'] >= HIT_FLOOR] if admitted else []
        if row.get('ordinary_returned_keys') != ordinary_keys:
            raise ValueError('Original diagnostic rank result was changed.')
        for mode in ('thematic', 'semantic'):
            observed = row.get(mode, {})
            ids = observed.get('returned_document_ids')
            if (type(ids) is not list or any(x != expected['document_id'] for x in ids)
                    or type(observed.get('source_verified_hits')) is not int
                    or observed['source_verified_hits'] != len(ids)):
                raise ValueError('Actual selected result identity is invalid.')
        if bool(row['semantic']['returned_document_ids']) != predict(row, HIT_FLOOR, 0.0)[0]:
            raise ValueError('Actual diagnostic result disagrees with observed features.')
    return report['scopes']


def select(report, raw):
    rows = validate_features(report, raw)
    grid = []
    for qfloor in QUERY_GRID:
        for cfloor in COVERAGE_GRID:
            counts = {name: {'positive': 0, 'retained_positive': 0, 'negative': 0,
                             'admitted_negative': 0} for name in ('overall', 'uk', 'en', 'sk')}
            subgroups = {name: {'negative': 0, 'admitted_negative': 0}
                         for name in ('original-negative', 'wrong-edition')}
            evaluations, negative_queries = 0, set()
            for row in rows:
                admitted, calls = predict(row, qfloor, cfloor)
                evaluations += calls
                for name in ('overall', row['language']):
                    c = counts[name]
                    if row['positive']:
                        c['positive'] += 1
                        c['retained_positive'] += int(admitted)
                    else:
                        c['negative'] += 1
                        c['admitted_negative'] += int(admitted)
                if not row['positive']:
                    c = subgroups[row['subgroup']]
                    c['negative'] += 1
                    c['admitted_negative'] += int(admitted)
                    if admitted and row['subgroup'] == 'original-negative':
                        negative_queries.add(row['query_ordinal'])
            eligible = all(c['positive'] > 0 and c['retained_positive'] == c['positive'] for c in counts.values())
            grid.append({'query_floor': qfloor, 'coverage_floor': cfloor, 'eligible': eligible,
                         'counts': counts, 'negative_subgroups': subgroups,
                         'original_negative_queries_admitted_any_scope': len(negative_queries),
                         'original_negative_query_denominator': 12,
                         'predicted_coverage_window_evaluations': evaluations})
    eligible = [r for r in grid if r['eligible']]
    selected = min(eligible, key=lambda r: (r['counts']['overall']['admitted_negative'],
        r['predicted_coverage_window_evaluations'], r['query_floor'], r['coverage_floor'])) if eligible else None
    return {'schema': 'res11-selected-development-selection/1',
            'status': 'CANDIDATE_REQUIRES_ACTUAL_REPLAY' if selected else 'NO_ADMISSIBLE_PROFILE',
            'feature_receipt_sha256': sha256(encoded(report)).hexdigest(),
            'protocol_sha256': checked_protocol(), 'selected': selected, 'grid': grid,
            'qualification': 'NOT_DECIDED', 'production_activation': False,
            'model_inference_performed_by_selector': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('project', 'collect', 'select'))
    parser.add_argument('--fixture', type=Path, default=FIXTURE)
    parser.add_argument('--model-dir', type=Path)
    parser.add_argument('--features', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output file; preserve earlier development results.')
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    projection(raw)
    checked_protocol()
    if args.action == 'collect':
        if args.model_dir is None or args.features is not None:
            parser.error('Collection requires only an already approved --model-dir.')
        # Claim only this new output. Atomic checkpoints preserve incomplete
        # first observations if the external owned process budget terminates us.
        with args.output.open('xb') as stream:
            stream.write(b'{"status":"INCOMPLETE"}\n')

        def checkpoint(value):
            temporary = None
            try:
                with NamedTemporaryFile(dir=args.output.parent, prefix=args.output.name + '.', delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(encoded(value) + b'\n')
                os.replace(temporary, args.output)
            finally:
                if temporary is not None and temporary.exists():
                    temporary.unlink()

        value = collect(raw, args.model_dir, checkpoint=checkpoint)
    elif args.action == 'select':
        if args.features is None or args.model_dir is not None:
            parser.error('Selection requires only the complete --features receipt; no model.')
        with args.features.open('rb') as stream:
            data = stream.read(32 * 1024 * 1024 + 1)
        if len(data) > 32 * 1024 * 1024:
            raise ValueError('Development receipt exceeds its bound.')
        value = select(json.loads(data, object_pairs_hook=evaluation.unique_object), raw)
    else:
        if args.model_dir is not None or args.features is not None:
            parser.error('Projection requires no model or feature receipt.')
        value = projection(raw)
    if args.action != 'collect':
        with args.output.open('xb') as stream:
            stream.write(encoded(value) + b'\n')
    return 1 if value.get('status') in ('FAIL', 'NO_ADMISSIBLE_PROFILE') else 0


if __name__ == '__main__':
    raise SystemExit(main())
