"""P8 ordinary-search contracts with inert engines, never model-quality evidence."""
from dataclasses import FrozenInstanceError, replace
import inspect
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import semantic, semantic_p7_runtime, semantic_p8
from carr_library import semantic_p8_registry, semantic_p8_runtime as runtime
from carr_library.application import LibraryApp
from carr_library.semantic_cache import EmbeddingCache, model_identity
from tests.search.test_plan6_p4_runtime import inert as old_inert, unit, flattened

QUERY = 'alpha beta gamma'
WORDS = ('one two three', 'four five six', 'seven eight nine',
         'ten eleven twelve', 'thirteen fourteen fifteen')


def inert(values, pair_scores=None):
    old, calls = old_inert(values)
    obj = object.__new__(runtime.P8OfflineSemanticRanker)
    obj.__dict__.update(old.__dict__)
    obj.minimum_concept_coverage = None
    obj.directory = Path('/inert/whole-query')
    pair_calls = []

    def score_pairs(pairs, *, check=lambda: None):
        pair_calls.append(tuple(pairs))
        check()
        result = [{'score': (pair_scores or {}).get(source, runtime.PAIR_SCORE_CUTOFF)}
                  for query, source in pairs]
        check()
        return result

    obj.pair_scorer = SimpleNamespace(
        directory=Path('/inert/joint-pair'), graph_contract=runtime.pair_graph_contract(),
        score_pairs=score_pairs, close=lambda: None,
    )
    return obj, calls, pair_calls


def controlled(scores=(.8,), pair_scores=None):
    values = {QUERY: unit(0)}
    candidates = []
    for i, score in enumerate(scores):
        values[WORDS[i]] = unit(0, score, 1)
        candidates.append((('workspace', 'chosen', 'revision', 'window-' + str(i)), WORDS[i]))
    obj, calls, pair_calls = inert(values, pair_scores)
    return obj, tuple(candidates), calls, pair_calls


def test_pure_profile_binds_original_receipts_and_keeps_unqualified_status(monkeypatch):
    monkeypatch.setattr(semantic_p8.P8PairScorer, '__init__',
                        lambda *a, **k: pytest.fail('Profile metadata constructed a model'))
    catalog = runtime.admission_policy_catalog()
    old = semantic_p7_runtime.admission_policy_catalog()
    assert old['catalog']['identity'] == '74bed6259ffaa778c1eeadb092a9185c64f44bee073cd53e3a704060de451a8a'
    assert old['selected_edition']['identity'] == '42e5e66bcb69bf102a8183ac2f405efc7cc423e524020f1e2a6bb5bd853d4696'
    assert semantic.admission_policy_catalog()['catalog']['identity'] == '96006caba2b503414ddc3ca728aa1eb008628e355e721dd5a56ec01cfed2777d'
    assert runtime.DEVELOPMENT_SOURCE == 'f4e0052574ac093ae83183fc533265a815c8dcd2'
    assert runtime.DEVELOPMENT_CUTOFF_WITNESS_ORDINALS == (70,)
    for scope, row in catalog.items():
        profile = row['profile']
        assert row['identity'] != old[scope]['identity']
        assert profile['admission_generation'] == 'p8-joint-qwen3-no-yes'
        assert profile['minimum_pair_score_hex'] == '-0x1.d2ecd30000000p+2'
        assert profile['selection_sha256'] == '937ea56b85cdf4923287693a80fe390ac94ffb7da2392ebebddce1668d04af57'
        assert profile['features_sha256'] == 'dd3065b0db669f2c8d8080bb870cd188c9229f0c32e7b2be97fbca06ec758b0b'
        assert profile['pair_model_identity'] == '08820d5a0ee83b4c1680d193e5f519db7666beaae76f671f9c965971fd625d14'
        protocol = profile['joint_pair_protocol']
        assert protocol['development_protocol_sha256'] == '1380744b23421c0574b5847643674128dd041145aaf5cf14397ed0a3db4b7330'
        assert protocol['development_only'] is True
        assert protocol['production_activation'] is False
        assert protocol['quality_acceptance'] == 'NOT_ASSESSED'
        assert protocol['atomic_and_context_coverage_used'] is False
        assert protocol['score'] == 'float64(yes_logit)-float64(no_logit); no sigmoid or generated token'
        assert not {'minimum_concept_coverage', 'minimum_atomic_coverage'}.intersection(profile)
    assert catalog['catalog']['identity'] != catalog['selected_edition']['identity']
    with pytest.raises(FrozenInstanceError):
        runtime.P8_SELECTED_EDITION_ADMISSION_PROFILE.minimum_pair_score = 0.
    catalog['selected_edition']['profile']['joint_pair_protocol']['production_activation'] = True
    assert runtime.joint_runtime_protocol()['production_activation'] is False
    assert tuple(inspect.signature(runtime.P8OfflineSemanticRanker).parameters) == ('directory', 'pair_model_dir')
    with pytest.raises(TypeError):
        runtime.P8OfflineSemanticRanker('unused', pair_model_dir='other', minimum_pair_score=0.)


def test_graph_contract_uses_causal_empty_cache_abi_and_returns_independent_metadata():
    contract = runtime.pair_graph_contract()
    assert contract == semantic_p8_registry.graph_contract()
    assert len(contract['inputs']) == 59
    assert [row['name'] for row in contract['inputs'][:3]] == ['input_ids', 'attention_mask', 'position_ids']
    assert {row['name'] for row in contract['inputs'][3:]} == set(semantic_p8.PAST_NAMES)
    assert contract['outputs'] == [{'name': semantic_p8.OUTPUT_NAME, 'shape': [1, 2], 'type': 'tensor(float)'}]
    assert contract['providers'] == ['CPUExecutionProvider']
    contract['inputs'].clear()
    assert len(runtime.pair_graph_contract()['inputs']) == 59


@pytest.mark.parametrize('attribute,value', [
    ('minimum_similarity', .2), ('minimum_query_similarity', None),
    ('minimum_concept_coverage', .21), ('minimum_similarity', True),
    ('minimum_prominence', .1), ('diagnostic_numeric_cutoff', 5),
])
def test_configuration_cannot_downgrade_before_any_native_call(attribute, value):
    obj, candidates, calls, pairs = controlled()
    setattr(obj, attribute, value)
    with pytest.raises(ValueError):
        obj.rank(QUERY, candidates, selected_edition_id='chosen')
    assert calls == pairs == []


def test_altered_profile_is_rejected_by_joint_seam_before_model_call():
    obj, _, calls, pairs = controlled()
    profile = replace(runtime.P8_SELECTED_EDITION_ADMISSION_PROFILE, minimum_pair_score=-100.)
    with pytest.raises(ValueError, match='exact frozen joint admission profile'):
        obj._admit_coverage(profile, QUERY, [], {}, None, check=lambda: None)
    assert calls == pairs == []


@pytest.mark.parametrize('direction,accepted', [(-math.inf, False), (None, True), (math.inf, True)])
def test_frozen_binary64_midpoint_boundary_is_inclusive(direction, accepted):
    cutoff = float.fromhex('-0x1.d2ecd30000000p+2')
    # These are the adjacent distinct first-development scores, not a new fit.
    assert -7.295953750610352 / 2. + -7.295455455780029 / 2. == cutoff
    score = cutoff if direction is None else math.nextafter(cutoff, direction)
    obj, candidates, calls, pairs = controlled(pair_scores={WORDS[0]: score})
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == ([candidates[0][0]] if accepted else [])
    assert pairs == [((QUERY, WORDS[0]),)]
    assert flattened(calls) == [QUERY, WORDS[0]]


@pytest.mark.parametrize('selected,score,expected_calls', [
    (False, .4349, 0), (False, .435, 1), (True, .2499, 0), (True, .25, 1),
])
def test_whole_query_scope_floor_precedes_joint_admission(selected, score, expected_calls):
    obj, candidates, _, pairs = controlled(scores=(score,))
    options = {'selected_edition_id': 'chosen'} if selected else {}
    hits = obj.rank(QUERY, candidates, **options)
    assert len(pairs) == expected_calls
    assert bool(hits) is bool(expected_calls)


def test_one_complete_anchor_preserves_original_cosines_cutoffs_and_order():
    scores = {word: runtime.PAIR_SCORE_CUTOFF - 1 for word in WORDS}
    scores[WORDS[1]] = runtime.PAIR_SCORE_CUTOFF
    obj, candidates, calls, pairs = controlled((.70, .50, .25, .2499), scores)
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == [candidates[i][0] for i in (0, 1, 2)]
    assert pairs == [tuple((QUERY, WORDS[i]) for i in (0, 1, 2))]
    assert flattened(calls) == [QUERY, *WORDS[:4]]


def test_fifth_window_cannot_rescue_four_failed_joint_anchors():
    scores = {word: runtime.PAIR_SCORE_CUTOFF - 1 for word in WORDS}
    scores[WORDS[4]] = runtime.PAIR_SCORE_CUTOFF + 1
    obj, candidates, _, pairs = controlled((.8, .7, .6, .5, .4), scores)
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == []
    assert pairs == [tuple((QUERY, WORDS[i]) for i in range(4))]


def test_complete_multilingual_text_reaches_joint_scorer_without_rewriting():
    query = '  Українська otázka\nwithout 42? '
    source = 'Presná цитата\n  with original spacing. '
    obj, calls, pairs = inert({query: unit(0), source: unit(0, .8, 1)})
    key = ('workspace', 'chosen', 'revision', 'window')
    assert obj.rank(query, [(key, source)], selected_edition_id='chosen') == [key]
    assert pairs == [((query, source),)]
    assert flattened(calls) == [query, source]


def test_warm_embedding_cache_never_substitutes_for_joint_admission(tmp_path):
    scores = {WORDS[0]: runtime.PAIR_SCORE_CUTOFF}
    obj, candidates, calls, pairs = controlled(pair_scores=scores)
    cache = EmbeddingCache(tmp_path / 'cache', model_identity(semantic.APPROVED_MANIFEST))
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache)
    count = len(calls)
    scores[WORDS[0]] = math.nextafter(runtime.PAIR_SCORE_CUTOFF, -math.inf)
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache) == []
    assert len(calls) == count and len(pairs) == 2
    assert obj.cache_statistics['embedded_texts'] == 0
    assert obj.rank(QUERY, candidates, cache=cache) == []
    assert obj.admission_profile().scope == 'catalog'
    assert not hasattr(obj, 'selected_edition_id')


def test_selected_source_mismatch_fails_before_embeddings_or_pair_score():
    obj, candidates, calls, pairs = controlled()
    with pytest.raises(ValueError, match='selected edition scope'):
        obj.rank(QUERY, candidates, selected_edition_id='other')
    assert calls == pairs == []


def test_pair_cancellation_propagates_without_partial_ranking():
    obj, candidates, _, _ = controlled()

    def cancelled_pair(*args, **kwargs):
        raise TimeoutError('pair cancelled')

    obj.pair_scorer.score_pairs = cancelled_pair
    with pytest.raises(TimeoutError, match='pair cancelled'):
        obj.rank(QUERY, candidates, selected_edition_id='chosen')


@pytest.mark.parametrize('selected', [False, True])
@pytest.mark.parametrize('paged', [False, True])
def test_actual_library_search_keeps_source_authority_and_exact_copy(tmp_path, selected, paged):
    obj, _, _, pairs = controlled()
    app = LibraryApp(tmp_path, semantic_ranker=obj)
    workspace = app.create_workspace('P8 controlled source integration')
    imported = app.add_text(workspace, 'Original', WORDS[0])
    options = {'edition_id': imported['edition']} if selected else {}
    if paged:
        hits = app.search_page(workspace, QUERY, mode='semantic', **options).results
    else:
        hits = app.search(workspace, QUERY, mode='semantic', **options)
    assert hits and pairs == [((QUERY, WORDS[0]),)]
    assert all(hit.edition_id == imported['edition'] and hit.revision == imported['id']
               and hit.verified and hit.quote in WORDS[0] for hit in hits)
    for hit in hits:
        assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote


def test_selected_continuation_refuses_previous_joint_policy_before_model_work(tmp_path):
    from tests.search.test_plan6_p7_runtime import inert as p7_inert

    values = {QUERY: unit(0), WORDS[0]: unit(0, .8, 1), WORDS[1]: unit(0, .8, 1)}
    old, _, _ = p7_inert(values)
    app = LibraryApp(tmp_path, semantic_ranker=old)
    workspace = app.create_workspace('P8 selected continuation')
    source = app.add_text(workspace, 'Original', WORDS[0] + '\f' + WORDS[1])
    options = {'mode': 'semantic', 'edition_id': source['edition'], 'limit': 1}
    first = app.search_page(workspace, QUERY, **options)
    assert first.next_cursor and first.results
    obj, calls, pairs = inert(values)
    app.semantic_ranker = obj
    with pytest.raises(ValueError, match='Search options or library changed'):
        app.search_page(workspace, QUERY, cursor=first.next_cursor, **options)
    assert calls == pairs == []
