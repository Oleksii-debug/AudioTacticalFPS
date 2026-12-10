"""Evaluate production thematic vs MiniLM hybrid retrieval on independently supplied gold.

From the checkout's carr-library directory:
  PYTHONPATH=src python scripts/evaluate_retrieval.py --fixture gold.json --model-dir MODEL --k 5
  PYTHONPATH=src python scripts/evaluate_retrieval.py --fixture gold.json --thematic-only --k 5
Windows: set PYTHONPATH=src in the shell or use the installed application.
The fixture input is immutable bytes and has schema carr-retrieval-gold/1, documents [{id,text}], queries
[{language,text,relevant:[document IDs]}]. Empty relevant means a negative query.
Schema carr-retrieval-gold/2 adds an explicit work and edition label to every
document: {id,text,work,edition}. Equal work identifiers share a real catalog
work; edition IDs and source bytes remain independent. Work is also the title
in this synthetic fixture. Equal edition labels and explicit null (unknown)
labels are allowed; neither defines the edition identity.
Use short, lawful, single-line documents and gold labels fixed before model use.
Exact query text must be unique across all languages; language tags are grouped
case-insensitively. Use actual search concepts, not punctuation-only queries.
Only aggregate metrics and ordinal case evidence are printed, not source/query text.
Returned document ordinals refer to the fixture document order (1-based);
include duplicates so source-hit counts and exact order can be audited.
Precision@k uses k as denominator, with missing ranks treated as misses.
Binary nDCG@k uses all gold-relevant editions for the ideal ranking.
Positive metrics exclude negative queries; source verification is counted separately.
No downloads, no engine substitution, no production model tuning, no release verdict.
An explicit --minimum-similarity is a diagnostic override only; keep calibration
separate from held-out qualification and do not infer a production default.
The explicit thematic-only mode requires no model and never reports semantic
execution or qualification. Combined source_checks remains NOT_RUN;
executed_source_checks reports only the requested/executed modes.
Python socket blocking is not native/OS firewall evidence. Run behind the existing
runtime firewall for offline qualification. Independent gold provenance is external.
"""
import argparse
from contextlib import nullcontext
from hashlib import sha256
import importlib.metadata
import json
import math
import os
import platform
from pathlib import Path
import re
import statistics
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate fixture JSON key.')
        obj[key] = value
    return obj


def valid_text(value, maximum):
    return (type(value) is str and 0 < len(value) <= maximum and
            value == value.strip() and all(c.isprintable() for c in value))


def load_gold(raw, *, with_works=False):
    if type(raw) is not bytes:
        raise ValueError('Fixture must be immutable bytes.')
    if not 0 < len(raw) <= 1024 * 1024:
        raise ValueError('Fixture must fit in 1 MiB.')
    data = json.loads(raw, object_pairs_hook=unique_object)
    if (type(data) is not dict or set(data) != {'schema', 'documents', 'queries'}
            or data['schema'] not in ('carr-retrieval-gold/1', 'carr-retrieval-gold/2')
            or type(data['documents']) is not list or not 2 <= len(data['documents']) <= 100
            or type(data['queries']) is not list or not 1 <= len(data['queries']) <= 100):
        raise ValueError('Invalid bounded gold fixture schema.')
    grouped = data['schema'] == 'carr-retrieval-gold/2'
    fields = {'id', 'text', 'work', 'edition'} if grouped else {'id', 'text'}
    docs, works = {}, {}
    for item in data['documents']:
        if (type(item) is not dict or set(item) != fields
                or type(item['id']) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', item['id'])
                or item['id'] in docs or not valid_text(item['text'], 1000)
                or item['text'] in docs.values()):
            raise ValueError('Invalid or duplicate gold document.')
        if grouped:
            if (type(item['work']) is not str
                    or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', item['work'])
                    or (item['edition'] is not None and not valid_text(item['edition'], 128))):
                raise ValueError('Invalid gold work identity or edition label.')
            works[item['id']] = (item['work'], item['edition'])
        docs[item['id']] = item['text']
    queries = []
    seen_text = set()
    for item in data['queries']:
        if (type(item) is not dict or set(item) != {'language', 'text', 'relevant'}
                or type(item['language']) is not str or not re.fullmatch(r'[A-Za-z0-9-]{2,24}', item['language'])
                or not valid_text(item['text'], 256) or type(item['relevant']) is not list
                or any(type(i) is not str or i not in docs for i in item['relevant'])
                or len(set(item['relevant'])) != len(item['relevant'])):
            raise ValueError('Invalid gold query or relevance identity.')
        # Language is reporting metadata, not an input to app.search.
        # Count each exact retrieval input once, even across language labels.
        if item['text'] in seen_text:
            raise ValueError('Duplicate gold query text.')
        seen_text.add(item['text'])
        queries.append((item['language'].lower(), item['text'], set(item['relevant'])))
    if not any(q[2] for q in queries) or not any(not q[2] for q in queries):
        raise ValueError('Include positive and negative queries.')
    return (docs, queries, works) if with_works else (docs, queries)


def _validate_k(k):
    if type(k) is not int or not 1 <= k <= 20:
        raise ValueError('Retrieval cutoff must be an integer from 1 to 20.')


def score(ranked, relevant, k):
    # Preserve the first occurrence of each edition; duplicate windows never
    # count as additional relevant documents. Missing ranks count as misses.
    _validate_k(k)
    ranked = list(dict.fromkeys(ranked))[:k]
    if not relevant:
        return {'recall': None, 'mrr': None, 'precision': None, 'ndcg': None,
                'false_positive': bool(ranked)}
    matches = len(set(ranked) & relevant)
    dcg = math.fsum(1 / math.log2(i + 1) for i, key in enumerate(ranked, 1)
                    if key in relevant)
    ideal = math.fsum(1 / math.log2(i + 1) for i in range(1, min(k, len(relevant)) + 1))
    return {'recall': matches / len(relevant),
            'mrr': next((1 / i for i, key in enumerate(ranked, 1) if key in relevant), 0.0),
            'precision': matches / k, 'ndcg': dcg / ideal,
            'false_positive': None}


def aggregate(rows):
    positives = [r for r in rows if r['recall'] is not None]
    negatives = [r for r in rows if r['false_positive'] is not None]
    times = sorted(r['milliseconds'] for r in rows)
    return {'positive_queries': len(positives), 'negative_queries': len(negatives),
            'recall': statistics.mean(r['recall'] for r in positives) if positives else None,
            'mrr': statistics.mean(r['mrr'] for r in positives) if positives else None,
            'precision': statistics.mean(r['precision'] for r in positives) if positives else None,
            'ndcg': statistics.mean(r['ndcg'] for r in positives) if positives else None,
            'negative_false_positive_rate': statistics.mean(r['false_positive'] for r in negatives) if negatives else None,
            'p50_ms': statistics.median(times), 'p95_ms': times[math.ceil(.95 * len(times)) - 1]}


def verify_hit_sources(app, workspace, docs, by_edition, hits, *, works=None):
    # Gold documents are single, unpaginated UTF-8 originals, not just strings
    # that happen to contain the returned quote. Reopen the exact reference and
    # independently bind its source, offsets, display locator and citation.
    from carr_library.citations.anchors import Identity, Locator, Metadata, format_citation, resolve

    ranked = []
    for hit in hits:
        identity = by_edition.get(hit.edition_id)
        if (identity is None or hit.workspace != workspace or hit.verified is not True
                or type(hit.quote) is not str or not hit.quote or hit.quote not in docs[identity]):
            raise RuntimeError('Returned result failed original-source verification.')
        raw = docs[identity]
        title, edition_label = (works or {}).get(identity, (identity, None))
        try:
            expected = Identity(workspace, hit.edition_id,
                                sha256(raw.encode('utf-8')).hexdigest(), hit.revision)
            locator = Locator('logical_segment', 1)
            context = app.context(workspace, hit.ref, hit.revision)
            if len(context.pages) != 1:
                raise ValueError('Expected a single gold source anchor.')
            page = context.pages[0]
            anchor = page.anchor
            resolve(anchor, expected, locator, raw)
            if (page.raw_text != raw or anchor.quote != hit.quote
                    or anchor.metadata != Metadata(None, title, edition=edition_label) or hit.title != title
                    or hit.author != 'Unknown author' or hit.edition != (edition_label or '')
                    or hit.page != locator.display()
                    or page.citation != format_citation(anchor) or hit.citation != page.citation):
                raise ValueError('Reopened gold source or citation differs.')
        except (ValueError, TypeError, AttributeError, IndexError) as exc:
            raise RuntimeError('Returned result failed original-source verification.') from exc
        if app.copy(workspace, hit.ref, hit.revision, 'quote') != hit.quote:
            raise RuntimeError('Returned result failed original-source verification.')
        ranked.append(identity)
    return ranked


def source_summary(rows):
    verified = sum(r['source_verified_hits'] for r in rows)
    return {'status': 'PASS' if verified else 'NOT_EXERCISED',
            'verified_hits': verified,
            'cases_with_hits': sum(r['source_verified_hits'] > 0 for r in rows)}


def load_selections(raw, fixture, docs, queries):
    """Explicit UI-equivalent edition choices; never infer a choice from gold labels.

    The separate sidecar binds the exact immutable fixture and contains one
    document ID or null for each query. A null selects the complete fixture
    library. Metadata labels such as a year are never identities or filters.
    """
    if raw is None:
        return None
    if type(raw) is not bytes or not 0 < len(raw) <= 1024 * 1024:
        raise ValueError('Selection sidecar must be bounded immutable bytes.')
    data = json.loads(raw, object_pairs_hook=unique_object)
    if (type(data) is not dict
            or set(data) != {'schema', 'fixture_sha256', 'selected_editions'}
            or data['schema'] != 'carr-retrieval-selection/1'
            or data['fixture_sha256'] != sha256(fixture).hexdigest()
            or type(data['selected_editions']) is not list
            or len(data['selected_editions']) != len(queries)):
        raise ValueError('Selection sidecar identity or query count mismatch.')
    selected = data['selected_editions']
    for identity, (_, _, relevant) in zip(selected, queries):
        if identity is not None and (type(identity) is not str or identity not in docs):
            raise ValueError('Selection sidecar contains an unknown edition identity.')
        if identity is not None and not relevant <= {identity}:
            raise ValueError('Scoped gold labels include an unselected edition.')
    return tuple(selected)


def admission_catalog(ranker):
    """Describe both available policies without inferring which one executed."""
    actual = ranker.admission_profile()
    selected = ranker.admission_profile(selected_edition_id='policy-description')
    return {profile.scope: {'identity': profile.identity, 'profile': profile.as_dict()}
            for profile in (actual, selected)}


def admission_observation(ranker, call, *, expected_edition_id, selected_ordinal):
    """Bind the actual production rank call, never just the requested sidecar."""
    observed = call.kwargs.get('selected_edition_id')
    if type(observed) is not type(expected_edition_id) or observed != expected_edition_id:
        raise RuntimeError('Actual semantic rank call lost or changed explicit edition intent.')
    profile = ranker.admission_profile(selected_edition_id=observed)
    return {'identity': profile.identity, 'profile': profile.as_dict(),
            'selected_edition_ordinal': selected_ordinal}


def evaluate(raw, model_dir, k, *, thematic_only=False, minimum_similarity=None, minimum_prominence=None,
             diagnostic_numeric_evidence=False, minimum_query_similarity=None, selection_raw=None,
             diagnostic_scores=False, minimum_concept_coverage=None, disable_concept_coverage=False,
             ranking='diverse', admission_generation='p3', pair_model_dir=None):
    _validate_k(k)
    from carr_library.search.ranking import validate_ranking
    validate_ranking(ranking)
    if type(thematic_only) is not bool or thematic_only != (model_dir is None):
        raise ValueError('Choose exactly one evaluation mode: local model or thematic only.')
    if type(diagnostic_numeric_evidence) is not bool or (diagnostic_numeric_evidence and thematic_only):
        raise ValueError('Diagnostic numeric evidence requires a local model.')
    if type(diagnostic_scores) is not bool or (diagnostic_scores and thematic_only):
        raise ValueError('Diagnostic score observation requires a local model.')
    from carr_library.search.semantic_coverage import validate_coverage
    validate_coverage(minimum_concept_coverage)
    if (type(disable_concept_coverage) is not bool
            or (disable_concept_coverage and minimum_concept_coverage is not None)
            or (thematic_only and (disable_concept_coverage or minimum_concept_coverage is not None))):
        raise ValueError('Diagnostic concept coverage requires one explicit model profile.')
    if minimum_similarity is not None and (thematic_only
            or type(minimum_similarity) not in (int, float)
            or not 0 <= minimum_similarity <= 1):
        raise ValueError('Diagnostic minimum similarity requires a model and a finite number from 0 to 1.')
    if minimum_prominence is not None:
        from carr_library.search.semantic_prominence import validate_prominence
        validate_prominence(minimum_prominence)
        if thematic_only:
            raise ValueError('Diagnostic prominence requires a model.')
    if minimum_query_similarity is not None:
        from carr_library.semantic import validate_query_similarity
        validate_query_similarity(minimum_query_similarity)
        if thematic_only:
            raise ValueError('Diagnostic query similarity requires a model.')
    if type(admission_generation) is not str or admission_generation not in ('p3', 'p4', 'p5', 'p6', 'p7', 'p8'):
        raise ValueError('Unknown committed semantic admission generation.')
    if (admission_generation in ('p5', 'p6', 'p7', 'p8')) != (pair_model_dir is not None):
        raise ValueError('P5, P6, P7 and P8 require their explicit second local model resource directory.')
    if admission_generation in ('p4', 'p5', 'p6', 'p7', 'p8') and (
            thematic_only or minimum_similarity is not None or minimum_prominence is not None
            or minimum_query_similarity is not None or minimum_concept_coverage is not None
            or disable_concept_coverage or diagnostic_numeric_evidence or diagnostic_scores):
        raise ValueError(admission_generation.upper() + ' evaluation requires its exact model profile without diagnostic overrides.')
    docs, queries, works = load_gold(raw, with_works=True)
    selections = load_selections(selection_raw, raw, docs, queries)
    if (selections is not None and any(choice is not None for choice in selections)
            and (minimum_similarity is not None or minimum_prominence is not None
                 or minimum_query_similarity is not None or minimum_concept_coverage is not None
                 or disable_concept_coverage or diagnostic_numeric_evidence or diagnostic_scores)):
        raise ValueError('Explicit selected-edition evaluation cannot mix diagnostic overrides.')
    document_ordinals = {identity: i for i, identity in enumerate(docs, 1)}
    work_ordinals = {}
    document_work_ordinals = []
    for identity in docs:
        title = works.get(identity, (identity, None))[0]
        work_ordinals.setdefault(title, len(work_ordinals) + 1)
        document_work_ordinals.append(work_ordinals[title])
    from carr_library.search import thematic, ranking as ranking_options
    # Reuse the production concept parser; a punctuation-only or otherwise
    # empty query is not an inference case and must not enter gold metrics.
    for _, query, _ in queries:
        if not thematic._groups(query):
            raise ValueError('Gold query must contain a production search concept.')
    from carr_library import application
    cases = {'thematic': []}
    modules = [application, thematic, ranking_options]
    if not thematic_only:
        from carr_library import semantic, semantic_cache
        from carr_library.search import semantic_windows
        cases['semantic'] = []
        from carr_library.search import semantic_prominence, semantic_numeric, semantic_coverage, question_terms
        modules.extend((semantic, semantic_cache, semantic_windows, semantic_prominence, semantic_numeric,
                        semantic_coverage, question_terms))
        if admission_generation == 'p4':
            from carr_library import semantic_p4
            from carr_library.search import semantic_atomic_coverage
            modules.extend((semantic_p4, semantic_atomic_coverage))
        elif admission_generation == 'p5':
            from carr_library import semantic_p5_runtime, semantic_p5, semantic_p5_registry, semantic_p4
            from carr_library.search import semantic_atomic_coverage
            modules.extend((semantic_p5_runtime, semantic_p5, semantic_p5_registry,
                            semantic_p4, semantic_atomic_coverage))
        elif admission_generation == 'p6':
            from carr_library import semantic_p6_runtime, semantic_p6, semantic_p6_registry
            from carr_library import semantic_p5_runtime, semantic_p5, semantic_p5_registry, semantic_p4
            from carr_library.search import semantic_atomic_coverage
            modules.extend((semantic_p6_runtime, semantic_p6, semantic_p6_registry,
                            semantic_p5_runtime, semantic_p5, semantic_p5_registry,
                            semantic_p4, semantic_atomic_coverage))
        elif admission_generation == 'p7':
            from carr_library import semantic_p7_runtime, semantic_p7, semantic_p7_registry
            from carr_library import semantic_p5_runtime, semantic_p5, semantic_p5_registry, semantic_p4
            from carr_library.search import semantic_atomic_coverage
            modules.extend((semantic_p7_runtime, semantic_p7, semantic_p7_registry,
                            semantic_p5_runtime, semantic_p5, semantic_p5_registry,
                            semantic_p4, semantic_atomic_coverage))
        elif admission_generation == 'p8':
            from carr_library import semantic_p8_runtime, semantic_p8, semantic_p8_registry
            from carr_library import semantic_p5_runtime, semantic_p5, semantic_p5_registry, semantic_p4
            from carr_library.search import semantic_atomic_coverage
            modules.extend((semantic_p8_runtime, semantic_p8, semantic_p8_registry,
                            semantic_p5_runtime, semantic_p5, semantic_p5_registry,
                            semantic_p4, semantic_atomic_coverage))
    # Actual production app; no synthetic ranker or alternate BM25.
    # An explicit thematic-only run never imports or constructs a model here.
    blocked = AssertionError('Network is forbidden during evaluation.')
    with patch('socket.socket.connect', side_effect=blocked), \
            patch('socket.socket.connect_ex', side_effect=blocked), \
            patch('socket.create_connection', side_effect=blocked), \
            patch('socket.getaddrinfo', side_effect=blocked), TemporaryDirectory() as tmp:
        ranker = None
        load_ms = None
        if not thematic_only:
            started = perf_counter()
            if admission_generation == 'p4':
                ranker = semantic_p4.P4OfflineSemanticRanker(model_dir)
                if type(ranker) is not semantic_p4.P4OfflineSemanticRanker:
                    raise RuntimeError('P4 evaluation requires the exact ordinary candidate implementation.')
            elif admission_generation == 'p5':
                ranker = semantic_p5_runtime.P5OfflineSemanticRanker(model_dir, pair_model_dir=pair_model_dir)
                if type(ranker) is not semantic_p5_runtime.P5OfflineSemanticRanker:
                    raise RuntimeError('P5 evaluation requires the exact ordinary two-resource candidate.')
            elif admission_generation == 'p6':
                ranker = semantic_p6_runtime.P6OfflineSemanticRanker(model_dir, pair_model_dir=pair_model_dir)
                if type(ranker) is not semantic_p6_runtime.P6OfflineSemanticRanker:
                    raise RuntimeError('P6 evaluation requires the exact ordinary two-resource candidate.')
            elif admission_generation == 'p7':
                ranker = semantic_p7_runtime.P7OfflineSemanticRanker(model_dir, pair_model_dir=pair_model_dir)
                if type(ranker) is not semantic_p7_runtime.P7OfflineSemanticRanker:
                    raise RuntimeError('P7 evaluation requires the exact ordinary two-resource candidate.')
            elif admission_generation == 'p8':
                ranker = semantic_p8_runtime.P8OfflineSemanticRanker(model_dir, pair_model_dir=pair_model_dir)
                if type(ranker) is not semantic_p8_runtime.P8OfflineSemanticRanker:
                    raise RuntimeError('P8 evaluation requires the exact ordinary two-resource candidate.')
            else:
                ranker = (semantic.OfflineSemanticRanker(model_dir) if minimum_similarity is None
                          else semantic.OfflineSemanticRanker(model_dir, minimum_similarity=minimum_similarity))
            if minimum_prominence is not None:
                ranker.minimum_prominence = minimum_prominence
            if minimum_query_similarity is not None:
                ranker.minimum_query_similarity = minimum_query_similarity
            if disable_concept_coverage:
                ranker.minimum_concept_coverage = None
            elif minimum_concept_coverage is not None:
                ranker.minimum_concept_coverage = minimum_concept_coverage
            if diagnostic_numeric_evidence:
                ranker.diagnostic_numeric_cutoff = k
            load_ms = (perf_counter() - started) * 1000
        app = application.LibraryApp(Path(tmp) / 'library', semantic_ranker=ranker)
        workspace = app.create_workspace('Retrieval evaluation')
        by_edition = {}
        edition_by_identity = {}
        revisions = {}
        for identity, original in docs.items():
            # Independent projections must use identical tie-break identities.
            # Domain-separated fixture IDs are stable without leaking relevance labels
            # or imposing order by the fixture's title/edition numbering. Only the
            # disposable evaluation workspace uses these explicit catalog IDs.
            title, edition_label = works.get(identity, (identity, None))
            work_namespace = 'res11-gold-group\0' if works else 'res11-gold-work\0'
            work_id = sha256((work_namespace + title).encode('utf-8')).hexdigest()[:32]
            edition_id = sha256(('res11-gold-edition\0' + identity).encode('utf-8')).hexdigest()[:32]
            imported = app.add_text(workspace, title, original, edition=edition_label,
                                    work_id=work_id, edition_id=edition_id)
            edition = imported['edition']
            if edition != edition_id:
                raise RuntimeError('Gold import did not preserve explicit edition identity.')
            if works:
                with app.read(workspace) as db:
                    stored = db.execute('SELECT work,edition FROM catalog_edition '
                                        'WHERE workspace=? AND id=?', (workspace, edition)).fetchone()
                if stored is None or tuple(stored) != (work_id, edition_label):
                    raise RuntimeError('Gold import did not preserve explicit work and edition metadata.')
            if edition in by_edition:
                raise ValueError('Gold documents collapsed into the same edition.')
            if (type(imported.get('id')) is not str or not imported['id'].strip()
                    or imported.get('asset') != sha256(original.encode('utf-8')).hexdigest()):
                raise RuntimeError('Gold import did not preserve original source identity.')
            by_edition[edition] = identity
            edition_by_identity[identity] = edition
            revisions[edition] = imported['id']
        for index, (language, query, relevant) in enumerate(queries):
            for mode in cases:
                statuses = []
                observe_rank = (patch.object(ranker, 'rank', wraps=ranker.rank)
                                if ranker is not None else nullcontext(None))
                observed_scores = []
                observe_scores = nullcontext()
                if diagnostic_scores and mode == 'semantic':
                    score_sources = semantic.cosine_scores

                    def capture_scores(*args):
                        scored = score_sources(*args)
                        observed_scores.extend(scored)
                        return scored

                    observe_scores = patch.object(semantic, 'cosine_scores', side_effect=capture_scores)
                with observe_rank as real_rank, observe_scores:
                    started = perf_counter()
                    selected = selections[index] if selections is not None else None
                    selection = {} if selected is None else {'edition_id': edition_by_identity[selected]}
                    hits = app.search(workspace, query, mode=mode, limit=100,
                                      on_status=statuses.append, ranking=ranking, **selection)
                    elapsed = (perf_counter() - started) * 1000
                if statuses or (real_rank is not None and
                                real_rank.call_count != (1 if mode == 'semantic' else 0)):
                    raise RuntimeError('Requested retrieval mode did not complete as declared.')
                if any(hit.revision != revisions.get(hit.edition_id) for hit in hits):
                    raise RuntimeError('Returned result failed original-source verification: wrong imported revision.')
                if selected is not None and any(hit.edition_id != edition_by_identity[selected] for hit in hits):
                    raise RuntimeError('Returned result escaped the explicitly selected edition.')
                ranked = verify_hit_sources(app, workspace, docs, by_edition, hits, works=works)
                row = {'ordinal': index + 1, 'language': language,
                       'milliseconds': elapsed, 'source_verified_hits': len(ranked),
                       'returned_document_ordinals': [document_ordinals[key] for key in ranked],
                       **score(ranked, relevant, k)}
                if mode == 'semantic':
                    row['cache'] = dict(ranker.cache_statistics)
                    row['admission_policy'] = admission_observation(ranker, real_rank.call_args,
                        expected_edition_id=None if selected is None else edition_by_identity[selected],
                        selected_ordinal=None if selected is None else document_ordinals[selected])
                    if diagnostic_scores:
                        if not 0 < len(observed_scores) <= 500:
                            raise RuntimeError('Actual semantic score observation missing or unbounded.')
                        row['diagnostic_window_cosines'] = [
                            {'document_ordinal': document_ordinals[by_edition[key[1]]],
                             'cosine': value} for key, value in observed_scores]
                cases[mode].append(row)
        # Recheck the actual approved bundle after the final query, only if used.
        model_id = None
        model_manifest = None
        versions = {}
        pair_resources = {}
        if ranker is not None:
            semantic.verify_model_bundle(model_dir)
            model_manifest = semantic.APPROVED_MANIFEST
            model_id = semantic_cache.model_identity(model_manifest)
            versions = {p: importlib.metadata.version(p) for p in
                        ('fastembed', 'onnxruntime', 'tokenizers', 'numpy')}
            if admission_generation == 'p5':
                semantic_p5.verify_bundle(ranker.pair_scorer.directory)
                pair_resources = {
                    'model_after_verified': True,
                    'pair_model': semantic_p5_registry.manifest(),
                    'pair_model_identity': semantic_p5_registry.manifest_identity(),
                    'pair_model_after_verified': True,
                    'pair_graph_contract': ranker.pair_scorer.graph_contract,
                    'model_resource_paths': {'whole_query': str(ranker.directory),
                                             'joint_pair': str(ranker.pair_scorer.directory)},
                }
            elif admission_generation == 'p6':
                semantic_p6.verify_bundle(ranker.pair_scorer.directory)
                pair_resources = {
                    'model_after_verified': True,
                    'pair_model': semantic_p6_registry.manifest(),
                    'pair_model_identity': semantic_p6_registry.manifest_identity(),
                    'pair_model_after_verified': True,
                    'pair_graph_contract': ranker.pair_scorer.graph_contract,
                    'model_resource_paths': {'whole_query': str(ranker.directory),
                                             'joint_pair': str(ranker.pair_scorer.directory)},
                }
            elif admission_generation == 'p7':
                semantic_p7.verify_bundle(ranker.pair_scorer.directory)
                pair_resources = {
                    'model_after_verified': True,
                    'pair_model': semantic_p7_registry.manifest(),
                    'pair_model_identity': semantic_p7_registry.manifest_identity(),
                    'pair_model_after_verified': True,
                    'pair_graph_contract': ranker.pair_scorer.graph_contract,
                    'model_resource_paths': {'whole_query': str(ranker.directory),
                                             'joint_pair': str(ranker.pair_scorer.directory)},
                }
            elif admission_generation == 'p8':
                semantic_p8.verify_bundle(ranker.pair_scorer.directory)
                pair_resources = {
                    'model_after_verified': True,
                    'pair_model': semantic_p8_registry.manifest(),
                    'pair_model_identity': semantic_p8_registry.manifest_identity(),
                    'pair_model_after_verified': True,
                    'pair_graph_contract': ranker.pair_scorer.graph_contract,
                    'model_resource_paths': {'whole_query': str(ranker.directory),
                                             'joint_pair': str(ranker.pair_scorer.directory)},
                }
    languages = sorted({q[0] for q in queries})
    source_evidence = {mode: source_summary(rows) for mode, rows in cases.items()}
    source_status = ('PASS' if all(v['status'] == 'PASS' for v in source_evidence.values())
                     else 'NOT_EXERCISED')
    if thematic_only:
        source_evidence['semantic'] = {'status': 'NOT_RUN', 'verified_hits': 0, 'cases_with_hits': 0}
    report = {'schema': 'carr-retrieval-evaluation/1', 'fixture_sha256': sha256(raw).hexdigest(),
            'ranking': ranking,
            'model': model_manifest, 'model_identity': model_id,
            'executed_modes': list(cases), 'semantic_status': 'NOT_RUN' if thematic_only else 'EXECUTED',
            'harness_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
            'module_sha256': {m.__name__: sha256(Path(m.__file__).read_bytes()).hexdigest()
                              for m in modules},
            'versions': versions,
            'k': k, 'documents': len(docs), 'model_load_ms': load_ms,
            'fixture_schema': 'carr-retrieval-gold/2' if works else 'carr-retrieval-gold/1',
            'fixture_work_count': len(work_ordinals),
            'document_work_ordinals': document_work_ordinals,
            'host_profile': {'os': platform.system(), 'machine': platform.machine(),
                             'logical_cpus': os.cpu_count()},
            'runtime_profile': {'requested_provider': None if thematic_only else 'CPUExecutionProvider',
                                'gpu_qualification': 'NOT_RUN', 'threads': None if thematic_only else 2,
                                'minimum_similarity': None if ranker is None else ranker.minimum_similarity,
                                'diagnostic_threshold_override': minimum_similarity is not None,
                                'diagnostic_numeric_evidence': diagnostic_numeric_evidence,
                                'diagnostic_numeric_cutoff': k if diagnostic_numeric_evidence else None,
                                'minimum_prominence': None if ranker is None else getattr(ranker, 'minimum_prominence', None)},
            'source_checks': 'NOT_RUN' if thematic_only else source_status,
            'executed_source_checks': source_status, 'source_evidence': source_evidence,
            'python_socket_policy': 'BLOCKED', 'native_egress': 'NOT_MEASURED',
            'gold_independence': 'NOT_ESTABLISHED_BY_HARNESS', 'qualification': 'NOT_DECIDED',
            'timing_scope': 'search of up to 100 hits; sequential queries, cache may warm; excludes reopened context and copy verification',
            'ranking_scope': 'first k unique editions among up to 100 returned hits; missing ranks count as misses',
            'ranking_evidence': 'FIXTURE_DOCUMENT_ORDINALS_V1',
            'modes': {mode: {'overall': aggregate(rows), 'cases': rows,
                             'by_language': {lang: aggregate([r for r in rows if r['language'] == lang])
                                             for lang in languages}}
                      for mode, rows in cases.items()}}
    # Older receipts keep their exact shape unless one of the explicit new
    # qualification inputs is selected. No legacy metric or fixture is changed.
    if ranker is not None and getattr(ranker, 'minimum_query_similarity', None) is not None:
        report['runtime_profile']['minimum_query_similarity'] = ranker.minimum_query_similarity
        report['runtime_profile']['diagnostic_query_similarity_override'] = minimum_query_similarity is not None
    if diagnostic_scores:
        report['runtime_profile']['diagnostic_score_observation'] = True
    coverage = getattr(ranker, 'minimum_concept_coverage', None) if ranker is not None else None
    if coverage is not None or disable_concept_coverage:
        report['runtime_profile']['minimum_concept_coverage'] = coverage
        report['runtime_profile']['concept_coverage_protocol'] = (
            semantic_coverage.protocol() if coverage is not None else None)
        report['runtime_profile']['diagnostic_concept_coverage_override'] = (
            disable_concept_coverage or minimum_concept_coverage is not None)
    if selections is not None:
        report['selection_sha256'] = sha256(selection_raw).hexdigest()
        report['selected_edition_ordinals'] = [document_ordinals[key] if key is not None else None
                                               for key in selections]
    if ranker is not None:
        report['runtime_profile']['admission_policy_catalog'] = admission_catalog(ranker)
    if admission_generation == 'p4':
        report['candidate_class'] = type(ranker).__module__ + '.' + type(ranker).__qualname__
        report['runtime_profile'].update(
            admission_generation='p4', minimum_atomic_coverage=semantic_p4.ATOMIC_FLOOR,
            atomic_coverage_protocol=semantic_p4.atomic_runtime_protocol())
        report['passive_rank_measurement'] = {
            'mechanism': 'existing-patch.object-wraps-rank',
            'purpose': 'call-count-and-explicit-edition-intent-only',
            'rank_calls_per_semantic_case': 1, 'score_observers': 0,
            'behavior_replacement': False, 'included_in_search_timing': True}
    elif admission_generation == 'p5':
        report.update(pair_resources)
        report['candidate_class'] = type(ranker).__module__ + '.' + type(ranker).__qualname__
        report['runtime_profile'].update(admission_generation='p5',
            minimum_pair_score=semantic_p5_runtime.PAIR_SCORE_CUTOFF,
            minimum_pair_score_hex=semantic_p5_runtime.PAIR_SCORE_CUTOFF_HEX,
            joint_pair_protocol=semantic_p5_runtime.joint_runtime_protocol())
        report['passive_rank_measurement'] = {
            'mechanism': 'existing-patch.object-wraps-rank',
            'purpose': 'call-count-and-explicit-edition-intent-only',
            'rank_calls_per_semantic_case': 1, 'score_observers': 0,
            'behavior_replacement': False, 'included_in_search_timing': True}
    elif admission_generation == 'p6':
        report.update(pair_resources)
        report['candidate_class'] = type(ranker).__module__ + '.' + type(ranker).__qualname__
        report['runtime_profile'].update(admission_generation='p6',
            minimum_pair_score=semantic_p6_runtime.PAIR_SCORE_CUTOFF,
            minimum_pair_score_hex=semantic_p6_runtime.PAIR_SCORE_CUTOFF_HEX,
            joint_pair_protocol=semantic_p6_runtime.joint_runtime_protocol())
        report['passive_rank_measurement'] = {
            'mechanism': 'existing-patch.object-wraps-rank',
            'purpose': 'call-count-and-explicit-edition-intent-only',
            'rank_calls_per_semantic_case': 1, 'score_observers': 0,
            'behavior_replacement': False, 'included_in_search_timing': True}
    elif admission_generation == 'p7':
        report.update(pair_resources)
        report['candidate_class'] = type(ranker).__module__ + '.' + type(ranker).__qualname__
        report['runtime_profile'].update(admission_generation='p7',
            minimum_pair_score=semantic_p7_runtime.PAIR_SCORE_CUTOFF,
            minimum_pair_score_hex=semantic_p7_runtime.PAIR_SCORE_CUTOFF_HEX,
            joint_pair_protocol=semantic_p7_runtime.joint_runtime_protocol())
        report['passive_rank_measurement'] = {
            'mechanism': 'existing-patch.object-wraps-rank',
            'purpose': 'call-count-and-explicit-edition-intent-only',
            'rank_calls_per_semantic_case': 1, 'score_observers': 0,
            'behavior_replacement': False, 'included_in_search_timing': True}
    elif admission_generation == 'p8':
        report.update(pair_resources)
        report['candidate_class'] = type(ranker).__module__ + '.' + type(ranker).__qualname__
        report['runtime_profile'].update(admission_generation='p8',
            minimum_pair_score=semantic_p8_runtime.PAIR_SCORE_CUTOFF,
            minimum_pair_score_hex=semantic_p8_runtime.PAIR_SCORE_CUTOFF_HEX,
            joint_pair_protocol=semantic_p8_runtime.joint_runtime_protocol())
        report['passive_rank_measurement'] = {
            'mechanism': 'existing-patch.object-wraps-rank',
            'purpose': 'call-count-and-explicit-edition-intent-only',
            'rank_calls_per_semantic_case': 1, 'score_observers': 0,
            'behavior_replacement': False, 'included_in_search_timing': True}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--model-dir', type=Path)
    mode.add_argument('--thematic-only', action='store_true')
    parser.add_argument('--k', type=int, default=5, choices=range(1, 21))
    parser.add_argument('--admission-generation', choices=('p3', 'p4', 'p5', 'p6', 'p7', 'p8'), default='p3',
                        help='Explicit frozen candidate class; P3 remains the application default')
    parser.add_argument('--pair-model-dir', type=Path,
                        help='P5/P6/P7/P8: separately sealed joint query/window resource bundle')
    parser.add_argument('--ranking', choices=('diverse', 'relevance'), default='diverse',
                        help='Production ordering: work diversity first (default) or relevance first')
    parser.add_argument('--minimum-similarity', type=float,
                        help='Diagnostic model threshold only; never changes the application default')
    parser.add_argument('--minimum-prominence', type=float,
                        help='Diagnostic query prominence only (0 to 2); never changes the application default')
    parser.add_argument('--minimum-query-similarity', type=float,
                        help='Diagnostic whole-query admission only (0 to 1); per-document cutoff unchanged')
    parser.add_argument('--selections', type=Path,
                        help='Explicit selected-edition sidecar bound to the exact fixture; no inferred scopes')
    parser.add_argument('--diagnostic-numeric-evidence', action='store_true',
                        help='Opt-in same-work promotion inside the first k editions; no change to default')
    parser.add_argument('--diagnostic-scores', action='store_true',
                        help='Observe actual model window cosines without changing ranking')
    coverage = parser.add_mutually_exclusive_group()
    coverage.add_argument('--minimum-concept-coverage', type=float,
                          help='Diagnostic same-window concept floor; source query floor is unchanged')
    coverage.add_argument('--disable-concept-coverage', action='store_true',
                          help='Diagnostic reproduction of the earlier query-floor-only profile')
    args = parser.parse_args()
    if args.diagnostic_numeric_evidence and args.thematic_only:
        parser.error('--diagnostic-numeric-evidence requires --model-dir')
    if args.minimum_similarity is not None and (args.thematic_only
            or not math.isfinite(args.minimum_similarity) or not 0 <= args.minimum_similarity <= 1):
        parser.error('--minimum-similarity requires --model-dir and a finite number from 0 to 1')
    if args.minimum_prominence is not None and (args.thematic_only
            or not 0 <= args.minimum_prominence <= 2):
        parser.error('--minimum-prominence requires --model-dir and a finite number from 0 to 2')
    diagnostic = {} if args.minimum_prominence is None else {'minimum_prominence': args.minimum_prominence}
    if args.diagnostic_scores:
        if args.thematic_only:
            parser.error('--diagnostic-scores requires --model-dir')
        diagnostic['diagnostic_scores'] = True
    if args.minimum_concept_coverage is not None:
        if args.thematic_only or not 0 <= args.minimum_concept_coverage <= 1:
            parser.error('--minimum-concept-coverage requires --model-dir and a finite number from 0 to 1')
        diagnostic['minimum_concept_coverage'] = args.minimum_concept_coverage
    if args.disable_concept_coverage:
        if args.thematic_only:
            parser.error('--disable-concept-coverage requires --model-dir')
        diagnostic['disable_concept_coverage'] = True
    if args.minimum_query_similarity is not None:
        if args.thematic_only or not 0 <= args.minimum_query_similarity <= 1:
            parser.error('--minimum-query-similarity requires --model-dir and a finite number from 0 to 1')
        diagnostic['minimum_query_similarity'] = args.minimum_query_similarity
    if args.admission_generation in ('p4', 'p5', 'p6', 'p7', 'p8'):
        diagnostic['admission_generation'] = args.admission_generation
    if args.pair_model_dir is not None:
        diagnostic['pair_model_dir'] = args.pair_model_dir
    if args.selections is not None:
        with args.selections.open('rb') as stream:
            diagnostic['selection_raw'] = stream.read(1024 * 1024 + 1)
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    print(json.dumps(evaluate(raw, args.model_dir, args.k, thematic_only=args.thematic_only,
                              minimum_similarity=args.minimum_similarity,
                              diagnostic_numeric_evidence=args.diagnostic_numeric_evidence,
                              ranking=args.ranking, **diagnostic),
                     ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
