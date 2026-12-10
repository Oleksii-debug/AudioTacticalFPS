"""Ordinary P8 integration contracts with inert native engines, not quality evidence."""
from dataclasses import FrozenInstanceError
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import semantic, semantic_p4, semantic_p5_runtime, semantic_p8, semantic_p8_runtime as runtime
from carr_library.application import LibraryApp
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
        answer = [{'score': (pair_scores or {}).get(source, runtime.PAIR_SCORE_CUTOFF)}
                  for query, source in pairs]
        check()
        return answer

    obj.pair_scorer = SimpleNamespace(directory=Path('/inert/joint-pair'),
        graph_contract=runtime.pair_graph_contract(), score_pairs=score_pairs, close=lambda: None)
    return obj, calls, pair_calls


def controlled(scores=(.8,), pair_scores=None):
    values = {QUERY: unit(0)}
    candidates = []
    for i, score in enumerate(scores):
        values[WORDS[i]] = unit(0, score, 1)
        candidates.append((('workspace', 'chosen', 'revision', 'window-' + str(i)), WORDS[i]))
    obj, calls, pair_calls = inert(values, pair_scores)
    return obj, tuple(candidates), calls, pair_calls


def test_profiles_are_frozen_distinct_and_do_not_activate_historical_default(monkeypatch):
    monkeypatch.setattr(semantic_p8.P8PairScorer, '__init__',
                        lambda *a, **k: pytest.fail('Profile metadata constructed a model'))
    p3, p4, new = semantic.admission_policy_catalog(), semantic_p4.admission_policy_catalog(), runtime.admission_policy_catalog()
    assert p3['catalog']['identity'] == '96006caba2b503414ddc3ca728aa1eb008628e355e721dd5a56ec01cfed2777d'
    assert p4['catalog']['identity'] == '0dbf2eb756ca068fd28bafc04c3156535b9fdd8d28a61c6e9af163b01565f8a9'
    p5 = semantic_p5_runtime.admission_policy_catalog()
    assert p5['catalog']['identity'] == 'fbbc5b9f13e6dce47f8f4f17e5c29c7e91f06c9317d4bfb0160da0f871ea2aca'
    assert p5['selected_edition']['identity'] == '664571e3fe625fa32393f07b5c1f1f04fb933053c8adc97be7c1628200adf243'
    assert new['catalog']['identity'] == "42f18fa91f1771e45dda2f3e823d2d795b24e95bcb4f27f2d1ea9fed1768f1b7"
    assert new['selected_edition']['identity'] == "b46f962e024f3283639482acd5d0249e1c2395806ec57a7d96a8dded712d2a50"
    for scope in new:
        profile = new[scope]['profile']
        assert profile['parent_profile_identity'] == p5[scope]['identity']
        assert not {'minimum_concept_coverage', 'concept_coverage_protocol',
                    'minimum_atomic_coverage', 'atomic_coverage_protocol'}.intersection(profile)
        assert profile['admission_generation'] == 'p8-causal-qwen3-no-yes'
        assert profile['minimum_pair_score_hex'] == "-0x1.d2ecd30000000p+2"
        assert 'production_activation' not in profile['joint_pair_protocol']
        assert profile['joint_pair_protocol']['atomic_and_context_coverage_used'] is False
    with pytest.raises(FrozenInstanceError):
        runtime.P8_SELECTED_EDITION_ADMISSION_PROFILE.minimum_pair_score = 0.
    new['selected_edition']['profile']['minimum_pair_score'] = 0.
    assert runtime.admission_policy_catalog()['selected_edition']['profile']['minimum_pair_score'] == float.fromhex("-0x1.d2ecd30000000p+2")
    assert tuple(inspect.signature(runtime.P8OfflineSemanticRanker).parameters) == ('directory', 'pair_model_dir')
    with pytest.raises(TypeError):
        runtime.P8OfflineSemanticRanker('unused', pair_model_dir='other', minimum_pair_score=0.)
    assert inspect.signature(semantic.OfflineSemanticRanker).parameters['minimum_query_similarity'].default == .435


@pytest.mark.parametrize('attribute,value', [
    ('minimum_similarity', .2), ('minimum_query_similarity', None),
    ('minimum_concept_coverage', .21), ('minimum_similarity', True),
    ('minimum_prominence', .1), ('diagnostic_numeric_cutoff', 5)])
def test_candidate_configuration_cannot_downgrade_before_any_native_call(attribute, value):
    obj, candidates, calls, pairs = controlled()
    setattr(obj, attribute, value)
    with pytest.raises(ValueError):
        obj.rank(QUERY, candidates, selected_edition_id='chosen')
    assert calls == pairs == []


@pytest.mark.parametrize('delta,expected', [(-.0001, False), (0., True), (.0001, True)])
def test_exact_frozen_score_cutoff_is_inclusive(delta, expected):
    obj, candidates, calls, pairs = controlled(pair_scores={WORDS[0]: runtime.PAIR_SCORE_CUTOFF + delta})
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == ([candidates[0][0]] if expected else [])
    assert pairs == [((QUERY, WORDS[0]),)]
    assert flattened(calls) == [QUERY, WORDS[0]]


@pytest.mark.parametrize('selected,score,expected_calls', [
    (False,.4349,0),(False,.435,1),(True,.2499,0),(True,.25,1)])
def test_existing_whole_query_scope_floor_precedes_joint_admission(selected, score, expected_calls):
    obj, candidates, calls, pairs = controlled(scores=(score,))
    options = {'selected_edition_id':'chosen'} if selected else {}
    hits = obj.rank(QUERY, candidates, **options)
    assert len(pairs) == expected_calls
    assert bool(hits) is bool(expected_calls)


def test_one_joint_anchor_preserves_original_cosines_cutoffs_and_order():
    pair_scores = {word: runtime.PAIR_SCORE_CUTOFF - 1 for word in WORDS}
    pair_scores[WORDS[1]] = runtime.PAIR_SCORE_CUTOFF
    obj, candidates, calls, pairs = controlled((.70,.50,.25,.2499), pair_scores)
    assert obj.rank(QUERY,candidates,selected_edition_id='chosen') == [candidates[i][0] for i in (0,1,2)]
    assert pairs == [tuple((QUERY,WORDS[i]) for i in (0,1,2))]
    assert flattened(calls) == [QUERY, *WORDS[:4]]


def test_fifth_window_cannot_rescue_four_failed_joint_anchors():
    scores={word:runtime.PAIR_SCORE_CUTOFF-1 for word in WORDS}
    scores[WORDS[4]]=runtime.PAIR_SCORE_CUTOFF+1
    obj,candidates,calls,pairs=controlled((.8,.7,.6,.5,.4),scores)
    assert obj.rank(QUERY,candidates,selected_edition_id='chosen') == []
    assert pairs == [tuple((QUERY,WORDS[i]) for i in range(4))]


def test_pair_cancellation_propagates_without_partial_ranking():
    obj,candidates,calls,pairs=controlled()
    def cancelled_pair(*args,**kwargs):
        raise TimeoutError('pair cancelled')
    obj.pair_scorer.score_pairs=cancelled_pair
    with pytest.raises(TimeoutError,match='pair cancelled'):
        obj.rank(QUERY,candidates,selected_edition_id='chosen')


def test_historical_default_and_p4_require_coverage_predicate_only():
    old,_=old_inert({QUERY:unit(0)})
    assert old._requires_admission(semantic.CATALOG_ADMISSION_PROFILE) is True
    profile=semantic.SemanticAdmissionProfile('catalog',.25,.435,None)
    assert old._requires_admission(profile) is False


@pytest.mark.parametrize('selected',[False,True])
def test_actual_library_search_keeps_source_authority_and_copy(tmp_path,selected):
    obj,_,_,pairs=controlled()
    app=LibraryApp(tmp_path,semantic_ranker=obj)
    workspace=app.create_workspace('P8 controlled source integration')
    imported=app.add_text(workspace,'Original',WORDS[0])
    options={'edition_id':imported['edition']} if selected else {}
    hits=app.search(workspace,QUERY,mode='semantic',**options)
    assert hits and pairs
    assert all(hit.edition_id==imported['edition'] and hit.revision==imported['id'] and hit.verified and hit.quote in WORDS[0] for hit in hits)
    for hit in hits:
        assert app.copy(workspace,hit.ref,hit.revision,'quote')==hit.quote


def test_p6_historical_profiles_remain_exactly_frozen():
    from carr_library.semantic_p6_runtime import admission_policy_catalog
    old = admission_policy_catalog()
    assert old['catalog']['identity'] == 'fd4d6638ac29919a1930b8606bd780c1d20c5ee29f9cda7cb703ebbfc9f2fc65'
    assert old['selected_edition']['identity'] == 'a6cceea5baf97255c47dce8158f2f15df9e2e8d03f227eb11a5b80af27bfd6f6'
    assert old['selected_edition']['profile']['minimum_pair_score_hex'] == '-0x1.525e3a0000000p+1'


def test_p7_historical_profiles_remain_exactly_frozen():
    from carr_library.semantic_p7_runtime import admission_policy_catalog
    old = admission_policy_catalog()
    assert old['catalog']['identity'] == '74bed6259ffaa778c1eeadb092a9185c64f44bee073cd53e3a704060de451a8a'
    assert old['selected_edition']['identity'] == '42e5e66bcb69bf102a8183ac2f405efc7cc423e524020f1e2a6bb5bd853d4696'
    assert old['selected_edition']['profile']['minimum_pair_score_hex'] == '-0x1.8dc1cc0000000p+1'
