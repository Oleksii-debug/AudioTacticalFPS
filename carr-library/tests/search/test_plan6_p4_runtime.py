"""P4 integration contracts with controlled vectors; no model-quality claims."""
from dataclasses import FrozenInstanceError
import inspect
import math
from types import SimpleNamespace

import pytest

from carr_library import semantic, semantic_p4
from carr_library.application import LibraryApp
from carr_library.search import semantic_atomic_coverage as atomic
from carr_library.search import semantic_coverage
from carr_library.semantic_cache import EmbeddingCache, model_identity

QUERY = 'alpha beta gamma'
WORDS = ('one two three', 'four five six', 'seven eight nine',
         'ten eleven twelve', 'thirteen fourteen fifteen')


def unit(axis, value=1., remainder=90):
    values = [0.] * 384
    values[axis] = value
    if value != 1.:
        values[remainder] = math.sqrt(1. - value * value)
    return tuple(values)


def inert(values):
    """An exact P4 instance with only the native engine replaced for a source test."""
    obj = object.__new__(semantic_p4.P4OfflineSemanticRanker)
    obj.minimum_similarity, obj.minimum_query_similarity, obj.minimum_concept_coverage = .25, .435, .30
    def encode(text, **kwargs):
        return SimpleNamespace(ids=[0, 1, 2], attention_mask=[1, 1, 1], overflowing=[],
                               offsets=[(0, 0), (0, len(text)), (0, 0)],
                               special_tokens_mask=[1, 0, 1])

    tokenizer = SimpleNamespace(truncation=None, padding=None, encode=encode)
    obj.tokenizer = tokenizer
    calls = []

    def embed(texts, batch_size):
        calls.append((tuple(texts), batch_size))
        for text in texts:
            yield values[text]

    obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=tokenizer), embed=embed)
    return obj, calls


def controlled(atomic_scores=(.6,), context_scores=(.4,), scores=None, *,
               query=QUERY, atoms=('alpha', 'beta', 'gamma'),
               contexts=('alpha beta', 'beta gamma')):
    scores = scores or [.8 - i * .05 for i in range(len(atomic_scores))]
    values = {query: unit(0)}
    values.update({word: unit(10 + i) for i, word in enumerate(atoms)})
    values.update({phrase: unit(20 + i) for i, phrase in enumerate(contexts)})
    candidates = []
    for i, (a, c, score) in enumerate(zip(atomic_scores, context_scores, scores)):
        text = WORDS[i]
        words = text.split()
        values[text] = unit(0, score, 1)
        a = (a,) * 3 if isinstance(a, (int, float)) else a
        c = (c,) * 2 if isinstance(c, (int, float)) else c
        for j, word in enumerate(words):
            values[word] = unit(10 + j, a[j])
        for j in range(2):
            values[' '.join(words[j:j + 2])] = unit(20 + j, c[j], 91)
        candidates.append((('workspace', 'chosen', 'revision', 'window-' + str(i)), text))
    obj, calls = inert(values)
    return obj, tuple(candidates), calls


def flattened(calls):
    return [text for texts, _ in calls for text in texts]


def test_profiles_are_distinct_frozen_and_do_not_activate_the_historical_default(monkeypatch):
    monkeypatch.setattr(semantic, '_verified_model_bundle',
                        lambda *a: pytest.fail('Profile metadata loaded a model'))
    old = semantic.admission_policy_catalog()
    new = semantic_p4.admission_policy_catalog()
    assert old['catalog']['identity'] == '96006caba2b503414ddc3ca728aa1eb008628e355e721dd5a56ec01cfed2777d'
    assert old['selected_edition']['identity'] == '8df1306917f51fdce61552e6f17503c068d7e9bf5ef151ff4eb556f0ae1a2e0a'
    assert new['catalog']['identity'] == '0dbf2eb756ca068fd28bafc04c3156535b9fdd8d28a61c6e9af163b01565f8a9'
    assert new['selected_edition']['identity'] == '29dc82fea3fdf9e59bc657e30adf0b4cb235d2c2f4822a6a91145f6a0d94253b'
    for scope in old:
        profile = new[scope]['profile']
        assert profile['parent_profile_identity'] == old[scope]['identity']
        assert profile['minimum_atomic_coverage'] == .335
        assert profile['selection_sha256'] == semantic_p4.DEVELOPMENT_SELECTION_SHA256
        assert 'production_activation' not in profile['atomic_coverage_protocol']
        assert profile['atomic_coverage_protocol']['source_supports_max'] == 259
    with pytest.raises(FrozenInstanceError):
        semantic_p4.P4_SELECTED_EDITION_ADMISSION_PROFILE.minimum_atomic_coverage = .34
    new['selected_edition']['profile']['minimum_atomic_coverage'] = .1
    assert semantic_p4.admission_policy_catalog()['selected_edition']['profile']['minimum_atomic_coverage'] == .335
    assert inspect.signature(semantic.OfflineSemanticRanker).parameters['minimum_query_similarity'].default == .435
    assert tuple(inspect.signature(semantic_p4.P4OfflineSemanticRanker).parameters) == ('directory', 'manifest')
    with pytest.raises(TypeError):
        semantic_p4.P4OfflineSemanticRanker('unused', minimum_atomic_coverage=.2)


@pytest.mark.parametrize('attribute,value', [
    ('minimum_similarity', .2), ('minimum_query_similarity', None),
    ('minimum_concept_coverage', .21), ('minimum_similarity', True),
    ('minimum_prominence', .1), ('diagnostic_numeric_cutoff', 5)])
def test_candidate_configuration_cannot_silently_downgrade_to_p3(attribute, value):
    obj, candidates, calls = controlled()
    setattr(obj, attribute, value)
    with pytest.raises(ValueError):
        obj.rank(QUERY, candidates, selected_edition_id='chosen')
    assert calls == []


@pytest.mark.parametrize('score,expected', [(.3349, False), (.335, True), (.3351, True)])
def test_atomic_floor_is_inclusive_after_unit_normalization(score, expected):
    obj, candidates, _ = controlled((score,), (.4,))
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == (
        [candidates[0][0]] if expected else [])


@pytest.mark.parametrize('coverage,expected', [(.2099, False), (.21, True), (.2101, True)])
def test_selected_context_floor_remains_inclusive_after_atomic_pass(coverage, expected):
    obj, candidates, _ = controlled((.6,), (coverage,))
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == (
        [candidates[0][0]] if expected else [])


def test_atomic_failure_stops_before_query_context_embedding():
    obj, candidates, calls = controlled((.1,), (1.,))
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == []
    embedded = flattened(calls)
    assert all(word in embedded for word in ('alpha', 'beta', 'gamma', 'one', 'two', 'three'))
    assert 'alpha beta' not in embedded and 'beta gamma' not in embedded


def test_two_incomplete_anchors_cannot_combine_atomic_and_contextual_support():
    obj, candidates, _ = controlled((.7, .1), (.1, .7))
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == []


def test_one_complete_anchor_preserves_all_original_scores_cutoffs_and_order():
    obj, candidates, _ = controlled((.1, .6, .1, .1), (.1, .3, .1, .1),
                                   scores=(.70, .50, .25, .2499))
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == [
        candidates[i][0] for i in (0, 1, 2)]


def test_fifth_anchor_never_rescues_the_same_first_four_incomplete_windows():
    obj, candidates, calls = controlled((.1, .1, .1, .1, .9), (.9,) * 5)
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen') == []
    embedded = flattened(calls[1:])
    assert 'thirteen' not in embedded and 'thirteen fourteen' not in embedded


@pytest.mark.parametrize('query,atoms,contexts', [
    ('alpha not 42', ('alpha', 'not', '42'), ('alpha not', 'not 42')),
    ('alpha не 42', ('alpha', 'не', '42'), ('alpha не', 'не 42')),
    ('alpha nie 42', ('alpha', 'nie', '42'), ('alpha nie', 'nie 42')),
    ('alpha MAY 42', ('alpha', 'MAY', '42'), ('alpha MAY', 'MAY 42')),
])
@pytest.mark.parametrize('missing', [1, 2])
def test_numeric_negation_and_uppercase_atoms_cannot_hide_inside_matching_phrases(query, atoms, contexts, missing):
    assert atomic.query_terms(query) == atoms
    coverage = [.8, .8, .8]
    coverage[missing] = .1
    obj, candidates, _ = controlled((tuple(coverage),), (1.,),
                                   query=query, atoms=atoms, contexts=contexts)
    assert obj.rank(query, candidates, selected_edition_id='chosen') == []


@pytest.mark.parametrize('query,source,query_atoms,source_atoms', [
    ('маршрут не 42', 'рух не 42. Межа 8', ('маршрут', 'не', '42'),
     ('рух', 'не', '42', 'Межа', '8', 'рух не', 'не 42', 'Межа 8')),
    ('route not 42', 'motion not 42. Limit 8', ('route', 'not', '42'),
     ('motion', 'not', '42', 'Limit', '8', 'motion not', 'not 42', 'Limit 8')),
    ('trasa nie 42', 'pohyb nie 42. Limit 8', ('trasa', 'nie', '42'),
     ('pohyb', 'nie', '42', 'Limit', '8', 'pohyb nie', 'nie 42', 'Limit 8')),
])
def test_existing_multilingual_tokens_and_exact_clause_spans_are_preserved(query, source, query_atoms, source_atoms):
    assert atomic.query_terms(query) == query_atoms
    assert atomic.source_supports(source) == source_atoms
    assert '42. Limit' not in atomic.source_supports(source)
    assert all(part in source for part in atomic.source_supports(source))


def test_twenty_fifth_content_atom_is_required_in_the_ordinary_rank_loop():
    query_words = tuple('q' + str(i) for i in range(25))
    source_words = tuple('s' + str(i) for i in range(25))
    query, source = ' '.join(query_words), ' '.join(source_words)
    values = {query: unit(0), source: unit(0, .8, 1)}
    values.update({word: unit(10 + i) for i, word in enumerate(query_words)})
    values.update({word: unit(10 + i) if i < 24 else unit(90)
                   for i, word in enumerate(source_words)})
    for words in (query_words, source_words):
        for width in (2, 3, 4):
            for offset in range(len(words) - width + 1):
                values[' '.join(words[offset:offset + width])] = unit(70)
    obj, calls = inert(values)
    candidates = [(('workspace', 'chosen', 'revision', 'window'), source)]
    assert len(atomic.query_terms(query)) == 25
    assert obj.rank(query, candidates, selected_edition_id='chosen') == []
    assert 'q24' in flattened(calls)
    assert 'q0 q1' not in flattened(calls)


def test_cancellation_after_atomic_matrix_returns_no_ranking_or_context(monkeypatch):
    obj, candidates, calls = controlled()
    original = atomic.minimum_coverage
    stopped = False

    def minimum(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        stopped = True
        return result

    monkeypatch.setattr(atomic, 'minimum_coverage', minimum)
    with pytest.raises(TimeoutError):
        obj.rank(QUERY, candidates, selected_edition_id='chosen', cancelled=lambda: stopped)
    assert 'alpha beta' not in flattened(calls)


def test_warm_atom_cache_still_requires_exact_runtime_token_parity(tmp_path):
    obj, candidates, calls = controlled()
    cache = EmbeddingCache(tmp_path / 'cache', model_identity(semantic.APPROVED_MANIFEST))
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache)
    old_calls = len(calls)

    def encoding(text, **kwargs):
        return SimpleNamespace(ids=[0, 2, 2] if text == 'alpha' else [0, 1, 2],
                               attention_mask=[1, 1, 1], overflowing=[])

    obj.engine.model.tokenizer = SimpleNamespace(encode=encoding)
    with pytest.raises(ValueError, match='changed or truncated'):
        obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache)
    assert len(calls) == old_calls


def test_atomic_and_context_groups_reuse_exact_cache_keys_and_authority(tmp_path):
    obj, candidates, calls = controlled()
    cache = EmbeddingCache(tmp_path / 'cache', model_identity(semantic.APPROVED_MANIFEST))
    result = obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache)
    assert result == [candidates[0][0]]
    count = len(calls)
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache) == result
    assert len(calls) == count and obj.cache_statistics['embedded_texts'] == 0
    changed = [(('workspace', 'chosen', 'new-revision', 'window-0'), WORDS[0])]
    assert obj.rank(QUERY, changed, selected_edition_id='chosen', cache=cache) == [changed[0][0]]
    assert len(calls) > count
    count = len(calls)
    with pytest.raises(ValueError, match='selected edition scope'):
        obj.rank(QUERY, changed, selected_edition_id='foreign', cache=cache)
    assert len(calls) == count


def test_maximum_source_pool_uses_separate_bounded_cache_groups(tmp_path):
    source_words = tuple('s' + str(i) for i in range(130))
    source = ' '.join(source_words)
    values = {QUERY: unit(0), source: unit(0, .8, 1),
              'alpha': unit(10), 'beta': unit(11), 'gamma': unit(12),
              'alpha beta': unit(20), 'beta gamma': unit(21)}
    values.update({word: unit(10 + i % 3) for i, word in enumerate(source_words)})
    for width in (2, 3, 4):
        for offset in range(len(source_words) - width + 1):
            values[' '.join(source_words[offset:offset + width])] = unit(20 + offset % 2)
    obj, calls = inert(values)
    cache = EmbeddingCache(tmp_path / 'cache', model_identity(semantic.APPROVED_MANIFEST))
    written, read_counts = [], []
    put, get = cache.put_many, cache.get_many

    def put_many(group):
        written.append(len(group))
        assert len(group) <= 512
        return put(group)

    def get_many(group):
        read_counts.append(len(group))
        assert len(group) <= 512
        return get(group)

    cache.put_many, cache.get_many = put_many, get_many
    candidates = [(('workspace', 'chosen', 'revision', 'window'), source)]
    assert len(atomic.source_supports(source)) == 259
    assert len(semantic_coverage.phrases(source, source=True)) == 384
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache) == [candidates[0][0]]
    assert 259 in read_counts and 384 in read_counts and 259 in written
    assert all(batch_size == 8 and len(texts) <= 8 for texts, batch_size in calls[1:])
    before = len(calls)
    assert obj.rank(QUERY, candidates, selected_edition_id='chosen', cache=cache)
    assert len(calls) == before and obj.cache_statistics['embedded_texts'] == 0


@pytest.mark.parametrize('selected', [False, True])
def test_real_application_uses_candidate_policy_and_keeps_exact_source_authority(tmp_path, selected):
    obj, _, _ = controlled()
    app = LibraryApp(tmp_path, semantic_ranker=obj)
    workspace = app.create_workspace('P4 controlled source integration')
    imported = app.add_text(workspace, 'Original', WORDS[0])
    options = {'edition_id': imported['edition']} if selected else {}
    hits = app.search(workspace, QUERY, mode='semantic', **options)
    assert hits and all(hit.edition_id == imported['edition'] and hit.revision == imported['id']
                        and hit.verified and hit.quote in WORDS[0] for hit in hits)
    for hit in hits:
        assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote
    assert obj.admission_profile(selected_edition_id=imported['edition'] if selected else None).minimum_atomic_coverage == .335
