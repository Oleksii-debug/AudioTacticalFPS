"""Frozen selected-edition policy with controlled vectors, not model quality."""
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
import math
from types import SimpleNamespace

import pytest

from carr_library import semantic
from carr_library.application import LibraryApp
from carr_library.search import pagination
from carr_library.search.federated import FederatedSearch
from carr_library.semantic_cache import EmbeddingCache, model_identity
from tests.search.test_res11_selected_scope_intent import TokenizerDouble, RecordingRanker, library


QUERY = 'alpha beta gamma'
WORDS = ('one two three', 'four five six', 'seven eight nine',
         'ten eleven twelve', 'thirteen fourteen fifteen')


def unit(index, value=1., remainder=4):
    vector = [0.] * 384
    vector[index] = value
    vector[remainder] = math.sqrt(1 - value * value)
    return tuple(vector)


def controlled(scores=(.35,), coverages=(.25,)):
    ranker = object.__new__(semantic.OfflineSemanticRanker)
    ranker.minimum_similarity = .25
    ranker.minimum_query_similarity = .435
    ranker.minimum_concept_coverage = .30
    ranker.tokenizer = TokenizerDouble()
    values = {QUERY: unit(0), 'alpha beta': unit(2), 'beta gamma': unit(3)}
    candidates = []
    for i, (score, coverage) in enumerate(zip(scores, coverages)):
        text = WORDS[i]
        first, second = (coverage, coverage) if isinstance(coverage, (int, float)) else coverage
        values[text] = unit(0, score, 1)
        words = text.split()
        values[' '.join(words[:2])] = unit(2, first)
        values[' '.join(words[1:])] = unit(3, second)
        candidates.append((('workspace', 'chosen', 'revision', 'window-' + str(i)), text))
    calls = []

    def embed(texts, batch_size):
        calls.append((tuple(texts), batch_size))
        return iter(values[text] for text in texts)

    ranker.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=ranker.tokenizer), embed=embed)
    return ranker, tuple(candidates), calls


def test_committed_catalog_is_pure_immutable_and_binds_the_frozen_selection(monkeypatch):
    monkeypatch.setattr(semantic, '_verified_model_bundle',
                        lambda *a: pytest.fail('A policy description loaded a model'))
    catalog = semantic.admission_policy_catalog()
    assert set(catalog) == {'catalog', 'selected_edition'}
    normal, selected = (catalog[key]['profile'] for key in ('catalog', 'selected_edition'))
    assert (normal['minimum_query_similarity'], normal['minimum_concept_coverage'],
            normal['minimum_similarity']) == (.435, .30, .25)
    assert (selected['minimum_query_similarity'], selected['minimum_concept_coverage'],
            selected['minimum_similarity']) == (.25, .21, .25)
    assert selected['selection_sha256'] == 'ac72d67b4532d0af289e13c8d4df74f7ba04c1fef27f27bf381382bf979aae6b'
    assert selected['protocol_sha256'] == 'fe0cda91ed4770dca10691ac2839adabb6c2fcb32cd50a0470ba8ab068a0eda2'
    assert normal['selection_sha256'] is normal['protocol_sha256'] is None
    for record in catalog.values():
        raw = json.dumps(record['profile'], sort_keys=True, ensure_ascii=False,
                         separators=(',', ':'), allow_nan=False).encode()
        assert record['identity'] == sha256(raw).hexdigest()
    with pytest.raises(FrozenInstanceError):
        semantic.SELECTED_EDITION_ADMISSION_PROFILE.minimum_query_similarity = .1
    selected['minimum_query_similarity'] = .9
    assert semantic.admission_policy_catalog()['selected_edition']['profile']['minimum_query_similarity'] == .25


def test_effective_global_descriptor_preserves_direct_diagnostic_configuration():
    ranker, _, _ = controlled()
    ranker.minimum_similarity = .4
    ranker.minimum_query_similarity = None
    ranker.minimum_concept_coverage = None
    profile = ranker.admission_profile()
    assert (profile.minimum_similarity, profile.minimum_query_similarity,
            profile.minimum_concept_coverage) == (.4, None, None)
    assert profile.identity != semantic.CATALOG_ADMISSION_PROFILE.identity
    first = ranker.admission_profile(selected_edition_id='chosen')
    second = ranker.admission_profile(selected_edition_id='another-valid-edition')
    assert first == second == semantic.SELECTED_EDITION_ADMISSION_PROFILE
    assert 'chosen' not in json.dumps(first.as_dict())
    assert ranker.minimum_query_similarity is None and ranker.minimum_similarity == .4


@pytest.mark.parametrize('bad', [True, '', '\x00', '\ud800', 'x' * 257])
def test_profile_resolver_requires_a_valid_explicit_identity(bad):
    ranker, _, calls = controlled()
    with pytest.raises(ValueError, match='selected edition'):
        ranker.admission_profile(selected_edition_id=bad)
    assert calls == []


@pytest.mark.parametrize('score,accepted', [(.2499, False), (.25, True), (.26, True)])
def test_selected_query_floor_is_inclusive_and_precedes_phrase_work(score, accepted):
    ranker, candidates, calls = controlled((score,), (.21,))
    result = ranker.rank(QUERY, candidates, selected_edition_id='chosen')
    assert result == ([candidates[0][0]] if accepted else [])
    if not accepted:
        assert calls == [((QUERY, WORDS[0]), 16)]


@pytest.mark.parametrize('coverage,accepted', [(.2099, False), (.21, True), (.22, True)])
def test_selected_coverage_floor_is_inclusive(coverage, accepted):
    ranker, candidates, _ = controlled((.30,), (coverage,))
    assert ranker.rank(QUERY, candidates, selected_edition_id='chosen') == (
        [candidates[0][0]] if accepted else [])


def test_one_complete_selected_window_keeps_original_hit_floor_and_cosine_order():
    ranker, candidates, _ = controlled((.25, .2499, .30, .28), (.1, .1, .21, .1))
    assert ranker.rank(QUERY, candidates, selected_edition_id='chosen') == [
        candidates[i][0] for i in (2, 3, 0)]


def test_selected_coverage_still_cannot_join_different_windows():
    ranker, candidates, _ = controlled((.40, .35), ((.21, .20), (.20, .21)))
    assert ranker.rank(QUERY, candidates, selected_edition_id='chosen') == []


def test_selected_policy_still_checks_only_four_strongest_eligible_windows():
    ranker, candidates, calls = controlled((.8, .7, .6, .5, .4), (.1, .1, .1, .1, .21))
    assert ranker.rank(QUERY, candidates, selected_edition_id='chosen') == []
    phrases = [text for texts, _ in calls[1:] for text in texts]
    assert 'thirteen fourteen' not in phrases and 'fourteen fifteen' not in phrases


def test_selected_fixed_hit_policy_preserves_independent_global_configuration():
    ranker, candidates, _ = controlled((.28,), (.22,))
    ranker.minimum_similarity = .4
    ranker.minimum_query_similarity = None
    ranker.minimum_concept_coverage = None
    # The current API deliberately keeps a selected policy independent of the
    # global diagnostic settings; this is not old P3's configurable-hit path.
    assert ranker.rank(QUERY, candidates) == []
    assert ranker.rank(QUERY, candidates, selected_edition_id='chosen') == [candidates[0][0]]
    assert (ranker.minimum_similarity, ranker.minimum_query_similarity,
            ranker.minimum_concept_coverage) == (.4, None, None)


def test_selected_and_unscoped_calls_share_vectors_without_sharing_admission(tmp_path):
    ranker, candidates, calls = controlled()
    cache = EmbeddingCache(tmp_path / 'cache', model_identity(semantic.APPROVED_MANIFEST))
    snapshots = []
    for selected in (None, 'chosen', None, 'chosen'):
        snapshots.append(ranker.admission_profile(selected_edition_id=selected))
        actual = ranker.rank(QUERY, candidates, selected_edition_id=selected, cache=cache)
        assert actual == ([candidates[0][0]] if selected else [])
    assert snapshots[0] == snapshots[2] == semantic.CATALOG_ADMISSION_PROFILE
    assert snapshots[1] == snapshots[3] == semantic.SELECTED_EDITION_ADMISSION_PROFILE
    assert ranker.cache_statistics['embedded_texts'] == 0
    assert (ranker.minimum_similarity, ranker.minimum_query_similarity,
            ranker.minimum_concept_coverage) == (.25, .435, .30)
    assert not hasattr(ranker, 'selected_edition_id')
    assert calls
    assert ranker(QUERY, candidates) == []
    assert ranker(QUERY, candidates, selected_edition_id='chosen') == [candidates[0][0]]


def test_selected_phrase_work_honors_cancellation_and_does_not_change_next_call():
    ranker, candidates, calls = controlled()
    original = ranker.engine.embed
    stopped = False

    def embed(texts, batch_size):
        nonlocal stopped
        if calls:
            stopped = True
        yield from original(texts, batch_size)

    ranker.engine.embed = embed
    with pytest.raises(TimeoutError):
        ranker.rank(QUERY, candidates, selected_edition_id='chosen', cancelled=lambda: stopped)
    ranker.engine.embed = original
    assert ranker(QUERY, candidates) == []
    assert ranker.admission_profile() == semantic.CATALOG_ADMISSION_PROFILE


@pytest.mark.parametrize('paged', [False, True])
@pytest.mark.parametrize('federated', [False, True])
def test_actual_search_routes_apply_only_explicit_numeric_policy(tmp_path, paged, federated):
    ranker, _, _ = controlled()
    app = LibraryApp(tmp_path / 'library', semantic_ranker=ranker)
    workspace = app.create_workspace('Source contract')
    source = app.add_text(workspace, 'Only book', WORDS[0], edition='same label')
    service = FederatedSearch(app) if federated else app
    search = service.search_page if paged else service.search
    scope = [workspace] if federated else workspace
    for selected in (None, source['edition'], None):
        options = {} if selected is None else {'edition_id': selected}
        result = search(scope, QUERY, mode='semantic', edition='same label', **options)
        if federated:
            session = result.session if paged else result
            hits = tuple(hit.result for hit in session.hits)
        else:
            hits = result.results if paged else result
        assert bool(hits) is (selected is not None)
        for hit in hits:
            assert hit.verified and hit.edition_id == source['edition']
            assert hit.revision == source['id'] and hit.quote in WORDS[0]
    assert ranker.admission_profile() == semantic.CATALOG_ADMISSION_PROFILE


def raw_binding(app, workspace, mode, edition_id):
    filters = dict(collection=None, title=None, author=None, language=None, edition=None)
    if edition_id is not None:
        filters['edition_id'] = edition_id
    return pagination.query_binding(app.root, app.database, workspace, 'cobalt',
        dict(mode=mode, filters=filters, result_mode=None, topic=None))


@pytest.mark.parametrize('mode', ['phrase', 'thematic', 'semantic'])
@pytest.mark.parametrize('selected', [False, True])
def test_only_selected_semantic_continuations_bind_numeric_profile(tmp_path, mode, selected):
    ranker = RecordingRanker()
    app, workspace, source = library(tmp_path, ranker)
    edition_id = source['edition'] if selected else None
    page = app.search_page(workspace, 'cobalt', mode=mode, edition_id=edition_id, limit=1)
    assert page.next_cursor
    binding = pagination.decode_cursor(page.next_cursor)['binding']
    original = raw_binding(app, workspace, mode, edition_id)
    if selected and mode == 'semantic':
        profile = ranker.admission_profile(selected_edition_id=edition_id)
        expected = sha256(pagination._canonical(
            [original, 'selected-semantic-admission', profile.identity])).hexdigest()
        assert binding == expected and binding != original
    else:
        assert binding == original


@pytest.mark.parametrize('change', ['profile', 'legacy_cursor', 'model_unavailable'])
def test_selected_semantic_page_refuses_changed_or_unbound_policy(tmp_path, monkeypatch, change):
    ranker = RecordingRanker()
    app, workspace, source = library(tmp_path, ranker)
    options = dict(mode='semantic', edition_id=source['edition'], limit=1)
    page = app.search_page(workspace, 'cobalt', **options)
    assert page.next_cursor
    cursor = page.next_cursor
    if change == 'profile':
        monkeypatch.setattr(semantic, 'SELECTED_EDITION_ADMISSION_PROFILE', replace(
            semantic.SELECTED_EDITION_ADMISSION_PROFILE, protocol_sha256='0' * 64))
    elif change == 'legacy_cursor':
        decoded = pagination.decode_cursor(cursor)
        decoded['binding'] = raw_binding(app, workspace, 'semantic', source['edition'])
        cursor = pagination.encode_cursor(decoded)
    else:
        app.semantic_ranker = None
    before = dict(app._selections)
    ranker.calls.clear()
    with pytest.raises(ValueError, match='Start a new search'):
        app.search_page(workspace, 'cobalt', cursor=cursor, **options)
    assert ranker.calls == [] and app._selections == before


def test_unscoped_continuation_does_not_depend_on_selected_policy(tmp_path, monkeypatch):
    ranker = RecordingRanker()
    app, workspace, _ = library(tmp_path, ranker)
    first = app.search_page(workspace, 'cobalt', mode='semantic', limit=1)
    monkeypatch.setattr(semantic, 'SELECTED_EDITION_ADMISSION_PROFILE', replace(
        semantic.SELECTED_EDITION_ADMISSION_PROFILE, protocol_sha256='0' * 64))
    second = app.search_page(workspace, 'cobalt', mode='semantic', limit=1, cursor=first.next_cursor)
    assert second.results
    assert all('selected_edition_id' not in row[2] for row in ranker.calls)
