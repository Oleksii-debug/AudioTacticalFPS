"""Ordering and exact-source regressions; semantic ranks are controlled, not inference."""
from hashlib import sha256
import re
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.search.federated import FederatedSearch
from carr_library.search.semantic_windows import SemanticCapacityExceeded, search_windowed
from carr_library.search.thematic import Passage, fuse_scoped_rankings, search, search_hybrid
from carr_library.semantic import OfflineSemanticRanker


TEXTS = ('railway railway railway', 'railway railway', 'railway ' + 'catalog ' * 20)


class TokenizerDouble:
    truncation = padding = None

    def encode(self, text, add_special_tokens=True):
        offsets = [match.span() for match in re.finditer(r'\S+', text)]
        return SimpleNamespace(ids=list(range(len(offsets) + 2)),
            offsets=[(0, 0), *offsets, (0, 0)],
            special_tokens_mask=[1, *([0] * len(offsets)), 1], overflowing=[])


class RankerDouble(OfflineSemanticRanker):
    def __init__(self, *, capacity=False):
        self.tokenizer = TokenizerDouble()
        self.capacity = capacity

    def rank(self, query, candidates, **options):
        if self.capacity:
            raise SemanticCapacityExceeded('Controlled capacity fallback')
        return [key for key, _ in sorted(candidates)]


def passages():
    return [Passage('w', 'shared' if key != 'c' else 'other', key, 'revision-' + key,
                    'page-' + key, 1, 0, len(raw), raw, sha256(raw.encode()).hexdigest())
            for key, raw in zip('abc', TEXTS)]


@pytest.mark.parametrize('engine', ['thematic', 'hybrid', 'windows', 'keyword-fallback'])
def test_relevance_keeps_higher_ranked_editions_before_other_works(engine):
    rows = passages()

    def run(**options):
        if engine == 'thematic':
            return search('w', rows, 'railway', **options)
        if engine == 'hybrid':
            return search_hybrid('w', rows, 'railway',
                semantic_ranker=lambda query, candidates: [key for key, _ in candidates], **options)
        return search_windowed('w', rows, 'railway', tokenizer=TokenizerDouble(),
            semantic_ranker=(None if engine == 'keyword-fallback' else
                             lambda query, candidates: [key for key, _ in candidates]), **options)

    default = run()
    assert default == run(ranking='diverse')
    assert [hit['edition_id'] for hit in default] == ['a', 'c', 'b']
    relevance = run(ranking='relevance')
    assert [hit['edition_id'] for hit in relevance] == ['a', 'b', 'c']
    assert [hit['edition_id'] for hit in run(ranking='relevance', limit=2)] == ['a', 'b']
    assert [hit['edition_id'] for hit in run(limit=2)] == ['a', 'c']
    # Ordering does not invent an edition, merge quotations or change a locator.
    for ordering in (default, relevance):
        for hit in ordering:
            source = next(row for row in rows if row.edition_id == hit['edition_id'])
            assert hit['raw_quote'] == source.raw_page[hit['start']:hit['end']]
            assert hit['revision_id'] == source.revision_id
            assert hit['page_sha256'] == source.page_sha256
            assert hit['work_id'] == source.work_id
            assert hit['physical_index'] == source.physical_index


@pytest.mark.parametrize('ranking', [None, True, 1, [], '', 'Relevance'])
def test_invalid_choice_rejected_before_backend_or_empty_result(ranking):
    def backend(*args):
        raise AssertionError('An invalid choice reached the backend')
    with pytest.raises(ValueError, match='ranking'):
        search_windowed('w', [], 'railway', tokenizer=TokenizerDouble(),
                        semantic_ranker=backend, ranking=ranking)
    with pytest.raises(ValueError, match='ranking'):
        search('w', [], 'railway', ranking=ranking)


def test_relevance_still_validates_scope_and_work_identity_before_fusion():
    keys = [('w', row.edition_id, row.revision_id, row.passage_id) for row in passages()]
    work_ids = {key: ('shared' if key[1] != 'c' else 'other') for key in keys}
    raw = fuse_scoped_rankings('w', keys, keys, [], ranking='relevance', work_ids=work_ids)
    assert raw == fuse_scoped_rankings('w', keys, keys, [])
    with pytest.raises(ValueError, match='unauthorized'):
        fuse_scoped_rankings('w', keys, keys, [('w', 'hidden', 'r', 'p')],
                             ranking='relevance', work_ids=work_ids)
    with pytest.raises(ValueError, match='work identities'):
        fuse_scoped_rankings('w', keys, keys, [], ranking='relevance', work_ids={keys[0]: 'shared'})


def library(tmp_path, ranker=None):
    app = LibraryApp(tmp_path / 'library', semantic_ranker=ranker)
    workspace = app.create_workspace('Selected source library')
    for key, raw in zip('abc', TEXTS):
        app.add_text(workspace, 'Shared work' if key != 'c' else 'Other work', raw,
                     work_id='shared' if key != 'c' else 'other', edition_id=key, edition=key.upper())
    foreign = app.create_workspace('Excluded library')
    app.add_text(foreign, 'Hidden source', 'railway railway railway railway')
    return app, workspace


@pytest.mark.parametrize('paged', [False, True])
@pytest.mark.parametrize('mode,backend', [('thematic', None), ('semantic', None),
                                        ('semantic', 'model'), ('semantic', 'capacity')])
def test_application_federation_and_fallback_honor_choice_with_exact_citations(tmp_path, paged, mode, backend):
    ranker = None if backend is None else RankerDouble(capacity=backend == 'capacity')
    app, workspace = library(tmp_path, ranker)
    service = FederatedSearch(app)
    method = service.search_page if paged else service.search

    def run(ranking):
        notices = []
        value = method((workspace,), 'railway', mode=mode, ranking=ranking,
                       limit_per_library=3, on_status=notices.append)
        session = value.session if paged else value
        assert session.ranking == ranking
        assert session.workspaces == (workspace,)
        assert bool(notices) == (mode == 'semantic' and backend != 'model')
        for hit in session.hits:
            assert hit.result.verified
            assert hit.result.quote == TEXTS['abc'.index(hit.result.edition_id)]
            assert service.copy(hit, 'quote') == hit.result.quote
            assert service.copy(hit, 'citation') == hit.result.citation
        return [hit.result.edition_id for hit in session.hits]

    assert run('diverse') == ['a', 'c', 'b']
    assert run('relevance') == ['a', 'b', 'c']


@pytest.mark.parametrize('federated', [False, True])
@pytest.mark.parametrize('ranking,changed', [('diverse', 'relevance'), ('relevance', 'diverse')])
def test_continuation_is_bound_to_ranking_and_failed_change_preserves_source_handles(
        tmp_path, federated, ranking, changed):
    app, workspace = library(tmp_path)
    service = FederatedSearch(app) if federated else app
    scope = (workspace,) if federated else workspace
    options = dict(mode='thematic', ranking=ranking,
                   **({'limit_per_library': 1} if federated else {'limit': 1}))
    page = service.search_page(scope, 'railway', **options)
    assert page.next_cursor
    selections = dict(app._selections)
    current = service.current if federated else None
    with pytest.raises(ValueError, match='[Ss]tart a new search'):
        service.search_page(scope, 'railway', cursor=page.next_cursor,
                            **dict(options, ranking=changed))
    assert app._selections == selections
    if federated:
        assert service.current is current
        assert service.copy(current.hits[0], 'quote') == TEXTS[0]
    resumed = service.search_page(scope, 'railway', cursor=page.next_cursor, **options)
    hits = resumed.session.hits if federated else resumed.results
    assert len(hits) == 1
    assert (hits[0].result if federated else hits[0]).edition_id == 'b'


@pytest.mark.parametrize('paged', [False, True])
def test_literal_modes_reject_an_inapplicable_relevance_choice(tmp_path, paged):
    app, workspace = library(tmp_path)
    service = FederatedSearch(app)
    for owner, scope in ((app, workspace), (service, (workspace,))):
        method = owner.search_page if paged else owner.search
        with pytest.raises(ValueError, match='requires thematic or semantic'):
            method(scope, 'railway', mode='phrase', ranking='relevance')
