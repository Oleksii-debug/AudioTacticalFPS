"""Explicit selection transport; controlled backends, no model qualification."""
from hashlib import sha256
import inspect
import math
import re
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library import semantic
from carr_library.search import pagination, thematic
from carr_library.search.semantic_windows import SemanticCapacityExceeded, search_windowed


class TokenizerDouble:
    truncation = padding = None

    def encode(self, text, add_special_tokens=True):
        spans = [match.span() for match in re.finditer(r'\S+', text)]
        ids = list(range(len(spans) + 2))
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids),
            offsets=[(0, 0), *spans, (0, 0)],
            special_tokens_mask=[1, *([0] * len(spans)), 1], overflowing=[])


class RecordingRanker(semantic.OfflineSemanticRanker):
    def __init__(self, *, capacity=False):
        self.tokenizer = TokenizerDouble()
        self.calls = []
        self.capacity = capacity
        self.minimum_similarity = .25
        self.minimum_query_similarity = .435
        self.minimum_concept_coverage = .30

    def rank(self, query, candidates, **options):
        self.calls.append((query, candidates, dict(options)))
        if self.capacity:
            raise SemanticCapacityExceeded('Controlled source-contract fallback')
        return [key for key, _ in candidates]


def library(tmp_path, ranker):
    app = LibraryApp(tmp_path / 'library', semantic_ranker=ranker)
    workspace = app.create_workspace('Source contract')
    source = app.add_text(workspace, 'One edition',
        'The cobalt ledger is on the desk.\fThe cobalt ledger has an index.')
    return app, workspace, source


def results(app, workspace, *, paged, **options):
    if paged:
        return app.search_page(workspace, 'cobalt ledger', **options).results
    return app.search(workspace, 'cobalt ledger', **options)


@pytest.mark.parametrize('paged', [False, True])
@pytest.mark.parametrize('ranking', ['diverse', 'relevance'])
def test_public_api_distinguishes_explicit_selection_from_one_book_scope(tmp_path, paged, ranking):
    ranker = RecordingRanker()
    app, workspace, source = library(tmp_path, ranker)
    for selected in (None, source['edition'], None):
        ranker.calls.clear()
        options = {} if selected is None else {'edition_id': selected}
        hits = results(app, workspace, paged=paged, mode='semantic', ranking=ranking,
                       timeout=7.0, **options)
        assert hits and all(hit.edition_id == source['edition'] and hit.verified for hit in hits)
        assert len(ranker.calls) == 1
        _, candidates, runtime = ranker.calls[0]
        assert all(key[0] == workspace and key[1] == source['edition'] for key, _ in candidates)
        assert runtime.get('selected_edition_id') == selected
        assert ('selected_edition_id' in runtime) is (selected is not None)
        assert 0 < runtime['timeout'] <= 7.0 and callable(runtime['cancelled'])
        assert runtime['cache'] is app.semantic_cache
        assert (ranker.minimum_query_similarity, ranker.minimum_concept_coverage,
                ranker.minimum_similarity) == (.435, .30, .25)
        assert not hasattr(ranker, 'selected_edition_id')


@pytest.mark.parametrize('paged', [False, True])
@pytest.mark.parametrize('route', ['thematic', 'missing-model', 'capacity'])
def test_fallback_keeps_identity_ranking_and_budget(tmp_path, monkeypatch, paged, route):
    ranker = RecordingRanker(capacity=True) if route == 'capacity' else None
    app, workspace, source = library(tmp_path, ranker)
    observed = []
    original = thematic.search

    def record(*args, **kwargs):
        observed.append(dict(kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(thematic, 'search', record)
    for selected in (None, source['edition']):
        observed.clear()
        options = {} if selected is None else {'edition_id': selected}
        hits = results(app, workspace, paged=paged,
            mode='thematic' if route == 'thematic' else 'semantic',
            ranking='relevance', timeout=7.0, **options)
        assert hits and all(hit.edition_id == source['edition'] for hit in hits)
        assert observed
        assert all(row.get('selected_edition_id') == selected for row in observed)
        assert all(('selected_edition_id' in row) is (selected is not None) for row in observed)
        assert all(row['ranking'] == 'relevance' and 0 < row['timeout'] <= 7.0 for row in observed)


@pytest.mark.parametrize('paged', [False, True])
def test_invalid_or_foreign_explicit_id_never_reaches_ranker(tmp_path, paged):
    ranker = RecordingRanker()
    app, workspace, source = library(tmp_path, ranker)
    foreign = app.create_workspace('Separate source')
    outside = app.add_text(foreign, 'Outside', 'The cobalt ledger is outside.')
    old = results(app, workspace, paged=paged, mode='semantic', edition_id=source['edition'])
    before = dict(app._selections)
    ranker.calls.clear()
    for identity in (True, '', '\x00', '\ud800', 'absent-source', outside['edition']):
        with pytest.raises((ValueError, UnicodeError)):
            results(app, workspace, paged=paged, mode='semantic', edition_id=identity)
        assert not ranker.calls and app._selections == before
    assert app.copy(workspace, old[0].ref, old[0].revision, 'quote') == old[0].quote


def passage(edition='chosen', workspace='workspace'):
    text = 'The cobalt ledger is on the desk.'
    return thematic.Passage(workspace, 'work', edition, 'revision', 'page-' + edition,
        1, 0, len(text), text, sha256(text.encode()).hexdigest())


def forbidden(*args, **kwargs):
    pytest.fail('Invalid selected scope reached model/tokenizer/cache work')


def adapter(route, rows, selected, backend=forbidden, query='cobalt ledger'):
    options = dict(selected_edition_id=selected)
    if route == 'thematic':
        return thematic.search('workspace', rows, query, **options)
    if route == 'hybrid':
        return thematic.search_hybrid('workspace', rows, query, semantic_ranker=backend, **options)
    return search_windowed('workspace', rows, query,
        tokenizer=TokenizerDouble(), semantic_ranker=backend, **options)


@pytest.mark.parametrize('route', ['thematic', 'hybrid', 'windowed'])
@pytest.mark.parametrize('identity', [True, '', '\x00', '\ud800', 'x' * 257])
def test_invalid_selected_identity_fails_before_empty_result_or_backend(route, identity):
    with pytest.raises(ValueError, match='selected edition'):
        adapter(route, [], identity, query=' ')


@pytest.mark.parametrize('route', ['thematic', 'hybrid', 'windowed'])
def test_selected_adapters_refuse_other_editions_in_source_scope(route):
    with pytest.raises(ValueError, match='selected edition'):
        adapter(route, [passage(), passage('other')], 'chosen')


@pytest.mark.parametrize('route', ['hybrid', 'windowed'])
def test_selected_backend_receives_exact_identity_and_legacy_unscoped_protocol_survives(route):
    calls = []

    def selected(query, candidates, *, selected_edition_id):
        calls.append(selected_edition_id)
        assert all(key[1] == selected_edition_id for key, _ in candidates)
        return [key for key, _ in candidates]

    assert adapter(route, [passage()], 'chosen', selected)
    assert calls == ['chosen']

    def legacy(query, candidates):
        return [key for key, _ in candidates]

    assert adapter(route, [passage()], None, legacy)
    with pytest.raises(TypeError):
        adapter(route, [passage()], 'chosen', legacy)


@pytest.mark.parametrize('route', ['hybrid', 'windowed'])
def test_actual_ranker_callable_forwards_explicit_identity_per_call(route, monkeypatch):
    ranker = object.__new__(semantic.OfflineSemanticRanker)
    ranker.tokenizer = TokenizerDouble()
    ranker.minimum_similarity = .25
    ranker.minimum_query_similarity = .435
    ranker.minimum_concept_coverage = .30
    embedded = []

    def embed(texts, batch_size):
        # Fixed source-contract vectors; no model, calibration or quality claim.
        embedded.extend(texts)
        return iter([(1.,) * 384 for _ in texts])

    ranker.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=ranker.tokenizer), embed=embed)
    original = semantic.OfflineSemanticRanker.rank
    calls = []

    def record(self, query, candidates, **options):
        calls.append(dict(options))
        return original(self, query, candidates, **options)

    monkeypatch.setattr(semantic.OfflineSemanticRanker, 'rank', record)
    for selected in (None, 'chosen', None):
        hits = adapter(route, [passage()], selected, ranker)
        assert hits and all(hit['edition_id'] == 'chosen' for hit in hits)
        assert calls[-1].get('selected_edition_id') == selected
        assert ('selected_edition_id' in calls[-1]) is (selected is not None)
        assert not hasattr(ranker, 'selected_edition_id')
    assert embedded and len(calls) == 3


def test_windowed_question_corroboration_keeps_selected_identity(monkeypatch):
    calls = []
    original = thematic.search

    def record(*args, **kwargs):
        calls.append(dict(kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(thematic, 'search', record)
    def selected(query, candidates, *, selected_edition_id):
        assert selected_edition_id == 'chosen'
        return [key for key, _ in candidates]

    hits = adapter('windowed', [passage()], 'chosen', selected,
                   query='Where is the cobalt ledger?')
    assert hits and any(row.get('question_fallback') is True for row in calls)
    assert all(row['selected_edition_id'] == 'chosen' for row in calls)


def test_selected_semantic_continuation_keeps_intent_and_refuses_scope_drop(tmp_path):
    ranker = RecordingRanker()
    app, workspace, source = library(tmp_path, ranker)
    page = app.search_page(workspace, 'cobalt', mode='semantic', limit=1,
                           edition_id=source['edition'])
    assert page.next_cursor and len(page.results) == 1
    before = dict(app._selections)
    ranker.calls.clear()
    with pytest.raises(ValueError, match='Start a new search'):
        app.search_page(workspace, 'cobalt', mode='semantic', limit=1, cursor=page.next_cursor)
    assert not ranker.calls and app._selections == before
    continued = app.search_page(workspace, 'cobalt', mode='semantic', limit=1,
        edition_id=source['edition'], cursor=page.next_cursor)
    assert continued.results and all(row[2]['selected_edition_id'] == source['edition']
                                     for row in ranker.calls)


def test_pagination_freezes_explicit_filter_before_callbacks(tmp_path, monkeypatch):
    ranker = RecordingRanker()
    app, workspace, source = library(tmp_path, ranker)
    filters = {'edition_id': source['edition']}
    original = pagination._scope_snapshot

    def change_caller_mapping(*args):
        filters.clear()
        return original(*args)

    monkeypatch.setattr(pagination, '_scope_snapshot', change_caller_mapping)
    with app._search_read(workspace, 7.0, lambda: False) as (db, budget):
        hits, _, _, _ = pagination.candidates(db, workspace, 'cobalt',
            binding='f' * 64, mode='semantic', filters=filters,
            budget=budget, ranker=ranker, cache=app.semantic_cache)
    assert hits and filters == {}
    assert all(row[2]['selected_edition_id'] == source['edition'] for row in ranker.calls)


@pytest.mark.parametrize('keys', [
    ['opaque-key'],
    [('workspace', 'other', 'revision', 'window')],
    [('workspace', 'chosen', 'revision', 'window'), ('foreign', 'chosen', 'revision', 'window')],
    [('workspace', 'chosen', 'revision')],
])
def test_ranker_checks_selected_locators_before_cache_or_embedding(keys):
    ranker = object.__new__(semantic.OfflineSemanticRanker)
    ranker.minimum_query_similarity = .435
    ranker.minimum_concept_coverage = .30
    ranker.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=SimpleNamespace(encode=forbidden)),
                                    embed=forbidden)
    with pytest.raises(ValueError, match='selected edition'):
        ranker.rank('cobalt', tuple((key, 'source text') for key in keys),
                    selected_edition_id='chosen', cache=SimpleNamespace(get_many=forbidden))


@pytest.mark.parametrize('selected', [None, 'chosen'])
def test_explicit_numeric_profile_preserves_global_admission_and_instance_defaults(selected):
    ranker = object.__new__(semantic.OfflineSemanticRanker)
    ranker.tokenizer = TokenizerDouble()
    ranker.minimum_similarity = .25
    ranker.minimum_query_similarity = .435
    ranker.minimum_concept_coverage = .30
    def embed(texts, batch_size):
        for text in texts:
            value = 1. if text == 'cobalt' else .434
            yield (value, math.sqrt(1 - value * value), *([0.] * 382))

    ranker.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=ranker.tokenizer), embed=embed)
    rows = ((('workspace', 'chosen', 'revision', 'window'), 'source text'),)
    expected = [rows[0][0]] if selected is not None else []
    assert ranker.rank('cobalt', rows, selected_edition_id=selected) == expected
    assert (ranker.minimum_query_similarity, ranker.minimum_concept_coverage,
            ranker.minimum_similarity) == (.435, .30, .25)
    defaults = inspect.signature(semantic.OfflineSemanticRanker).parameters
    assert defaults['minimum_query_similarity'].default == .435
    assert defaults['minimum_concept_coverage'].default == .30
    assert defaults['minimum_similarity'].default == .25
