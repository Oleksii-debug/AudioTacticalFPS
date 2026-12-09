"""Finite diagnostic contracts with controlled vectors; no model-quality claim."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from time import monotonic
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import observe_selected_query_development as development
from carr_library import semantic
from carr_library.application import LibraryApp
from carr_library.search import semantic_coverage
from carr_library.semantic_cache import model_identity
from tests.search.test_res11_concept_coverage import make_ranker, unit
from tests.search.test_res11_ranking_choice import TokenizerDouble


@pytest.fixture
def raw():
    return development.FIXTURE.read_bytes()


def test_projection_preserves_master_and_all_explicit_scope_denominators(raw):
    projected = development.projection(raw)
    assert development.encoded(projected) == development.encoded(development.projection(raw))
    assert len(projected['scopes']) == 384
    assert sum(r['positive'] for r in projected['scopes']) == 36
    assert sum(r['subgroup'] == 'original-negative' for r in projected['scopes']) == 192
    assert sum(r['subgroup'] == 'wrong-edition' for r in projected['scopes']) == 156
    assert all(sum(r['positive'] and r['language'] == lang for r in projected['scopes']) == 12
               for lang in ('uk', 'en', 'sk'))
    for r in projected['scopes']:
        q = projected['master']['queries'][r['query_ordinal'] - 1]
        d = projected['master']['documents'][r['document_ordinal'] - 1]
        assert r['document_id'] == d['id']
        assert r['scoped_relevant'] == ([d['id']] if d['id'] in q['relevant'] else [])
        assert r['query_sha256'] == sha256(q['text'].encode()).hexdigest()
        assert r['source_sha256'] == sha256(d['text'].encode()).hexdigest()
    assert development.checked_protocol()
    assert len(development.QUERY_GRID) * len(development.COVERAGE_GRID) == 140


@pytest.mark.parametrize('bad', [b'{}', b'', b'held-out', None])
def test_foreign_fixture_rejected_before_any_model_constructor(monkeypatch, bad):
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker', lambda *a, **k: pytest.fail('Model reached'))
    with pytest.raises(ValueError, match='DEVELOPMENT'):
        development.collect(bad, Path('unused'))


def test_passive_observation_preserves_original_returns_and_restores_functions():
    obj, candidates, _ = make_ranker([{2}, {2, 3}])
    query = 'alpha beta gamma'
    expected = obj.rank(query, candidates)
    scores, covers = semantic.cosine_scores, semantic_coverage.covers
    observed = development.capture_rank(obj.rank, query, candidates, {}, check=lambda: None)
    assert observed['returned'] == expected
    assert [c['value'] for c in observed['coverage']] == [0.0, 1.0]
    assert semantic.cosine_scores is scores and semantic_coverage.covers is covers


def test_cancelled_observation_restores_both_original_functions():
    obj, candidates, _ = make_ranker([{2, 3}])
    scores, covers = semantic.cosine_scores, semantic_coverage.covers
    def cancelled():
        raise TimeoutError('controlled cancellation')
    with pytest.raises(TimeoutError):
        development.capture_rank(obj.rank, 'alpha beta gamma', candidates, {}, check=cancelled)
    assert semantic.cosine_scores is scores and semantic_coverage.covers is covers


def controlled_ranker():
    class Tokenizer(TokenizerDouble):
        def encode(self, *args, **kwargs):
            result = super().encode(*args, **kwargs)
            result.attention_mask = [1] * len(result.ids)
            return result
    tokenizer = Tokenizer()
    obj = object.__new__(semantic.OfflineSemanticRanker)
    obj.tokenizer = tokenizer
    obj.minimum_similarity = .25
    obj.minimum_query_similarity = None
    obj.minimum_concept_coverage = 0.0
    obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=tokenizer),
        embed=lambda texts, batch_size: (unit(0) for _ in texts))
    return obj


def test_actual_library_scope_observes_every_multiwindow_after_first_anchor_pass(tmp_path):
    ranker = controlled_ranker()
    app = LibraryApp(tmp_path, semantic_ranker=ranker)
    ws = app.create_workspace('controlled development')
    source = ' '.join('word' + str(i) for i in range(600))
    selected = app.add_text(ws, 'selected', source)
    app.add_text(ws, 'unselected', 'alpha beta gamma foreign source')
    hits, observation = development.observe_search(app, ws, selected['edition'], selected['id'],
        'alpha beta gamma', deadline=monotonic() + 60)
    assert hits and all(h.edition_id == selected['edition'] for h in hits)
    assert len(observation['windows']) > 4
    assert observation['extra_rank_calls'] == len(observation['windows'])
    assert all(w['coverage_state'] == 'observed' and w['coverage'] == 1.0
               and w['paired_cosine_exact'] for w in observation['windows'])
    assert all(w['key'][1] == selected['edition'] for w in observation['windows'])
    assert len(observation['ordinary_inputs']) == len(observation['windows'])
    assert ranker.minimum_query_similarity is None and ranker.minimum_concept_coverage == 0.0
    assert semantic.DEFAULT_QUERY_SIMILARITY == .435


def test_existing_deadline_refuses_before_any_extra_observation(tmp_path):
    app = LibraryApp(tmp_path, semantic_ranker=controlled_ranker())
    ws = app.create_workspace('cancelled')
    selected = app.add_text(ws, 'selected', 'original source text')
    with pytest.raises(TimeoutError):
        development.observe_search(app, ws, selected['edition'], selected['id'], 'query',
                                   deadline=monotonic() - 1)


@pytest.fixture
def synthetic_features(raw):
    """Schema fixture only. It is never executed or stored as real model data."""
    projected = development.projection(raw)
    rows = []
    for scope in projected['scopes']:
        did = scope['document_id']
        edition = sha256(('res11-gold-edition\0' + did).encode()).hexdigest()[:32]
        key = ['workspace', edition, 'revision-' + did, 'window']
        original = projected['master']['documents'][scope['document_ordinal'] - 1]['text']
        positive = scope['positive']
        window = {'key': key, 'text': original, 'source_sha256': sha256(original.encode()).hexdigest(),
            'cosine': .8 if positive else .1, 'coverage': .8 if positive else None,
            'coverage_state': 'observed' if positive else 'below-hit-floor',
            'query_phrases': 1 if positive else 0, 'source_phrases': 1 if positive else 0}
        if positive:
            window['paired_cosine_exact'] = True
        rows.append({**scope, 'status': 'COMPLETE', 'workspace_id': 'workspace',
            'edition_id': edition, 'revision_id': 'revision-' + did,
            'windows': [window], 'ordinary_inputs': [{'key': key, 'source_sha256': window['source_sha256']}],
            'ordinary_returned_keys': [key] if positive else [],
            'extra_rank_calls': int(positive), 'extra_embedded_texts': 0,
            'thematic': {'returned_document_ids': [], 'source_verified_hits': 0},
            'semantic': {'returned_document_ids': [did] if positive else [], 'source_verified_hits': int(positive)}})
    hashes = development.source_hashes()
    return {'schema': 'res11-selected-development-features/1', 'status': 'COMPLETE',
        'source_commit': development.revision(),
        'fixture_sha256': development.FIXTURE_SHA256,
        'projection_sha256': sha256(development.encoded(projected)).hexdigest(),
        'protocol': development.protocol(), 'protocol_sha256': development.checked_protocol(),
        'model_identity': model_identity(semantic.APPROVED_MANIFEST),
        'model_manifest': semantic.APPROVED_MANIFEST, 'phrase_protocol': semantic_coverage.protocol(),
        'source_sha256': hashes, 'source_after_sha256': hashes, 'source_unchanged': True,
        'model_after_verified': True, 'production_activation': False,
        'independent_cohort': 'NOT_READ_NOT_RUN', 'scopes': rows}


def test_finite_selector_has_exact_retention_denominators_and_no_product_claim(raw, synthetic_features):
    result = development.select(synthetic_features, raw)
    assert len(result['grid']) == 140 and result['selected'] is not None
    assert all(row['counts']['overall']['positive'] == 36 for row in result['grid'])
    assert all(row['counts']['overall']['negative'] == 348 for row in result['grid'])
    assert result['selected']['counts']['overall']['retained_positive'] == 36
    assert result['selected']['negative_subgroups']['original-negative']['negative'] == 192
    assert result['selected']['negative_subgroups']['wrong-edition']['negative'] == 156
    assert result['status'] == 'CANDIDATE_REQUIRES_ACTUAL_REPLAY'
    assert result['qualification'] == 'NOT_DECIDED' and result['production_activation'] is False


def test_one_missing_positive_prevents_any_admissible_profile(raw, synthetic_features):
    row = synthetic_features['scopes'][0]
    row['windows'][0].update(cosine=.1, coverage=None, coverage_state='below-hit-floor',
                             query_phrases=0, source_phrases=0)
    row['ordinary_returned_keys'] = []
    row['extra_rank_calls'] = 0
    row['semantic'] = {'returned_document_ids': [], 'source_verified_hits': 0}
    result = development.select(synthetic_features, raw)
    assert result['selected'] is None and result['status'] == 'NO_ADMISSIBLE_PROFILE'


@pytest.mark.parametrize('change', ['missing-scope', 'duplicate-scope', 'wrong-label', 'foreign-key',
    'missing-window', 'missing-coverage', 'nan-cosine', 'nan-coverage', 'source-hash',
    'source-text', 'foreign-result', 'changed-source', 'changed-model', 'changed-protocol',
    'partial', 'no-post-model-check', 'wrong-calls', 'empty-phrase-forgery'])
def test_incomplete_or_changed_features_cannot_enter_selector(raw, synthetic_features, change):
    data = deepcopy(synthetic_features)
    row = data['scopes'][0]
    window = row['windows'][0]
    if change == 'missing-scope': data['scopes'].pop()
    elif change == 'duplicate-scope': data['scopes'][1] = deepcopy(row)
    elif change == 'wrong-label': row['positive'] = False
    elif change == 'foreign-key': window['key'][1] = 'another-edition'
    elif change == 'missing-window': row['windows'] = []
    elif change == 'missing-coverage': window['coverage_state'] = 'missing'
    elif change == 'nan-cosine': window['cosine'] = float('nan')
    elif change == 'nan-coverage': window['coverage'] = float('nan')
    elif change == 'source-hash': window['source_sha256'] = '0' * 64
    elif change == 'source-text': window['text'] = 'unselected invented text'
    elif change == 'foreign-result': row['semantic']['returned_document_ids'] = ['other']
    elif change == 'changed-source': data['source_after_sha256'] = {}
    elif change == 'changed-model': data['model_identity'] = '0' * 64
    elif change == 'changed-protocol': data['protocol']['query_grid'] = [.25]
    elif change == 'partial': data['status'] = 'FAIL'
    elif change == 'no-post-model-check': data['model_after_verified'] = False
    elif change == 'wrong-calls': row['extra_rank_calls'] = 0
    elif change == 'empty-phrase-forgery': window.update(coverage_state='empty-phrases', coverage=None)
    with pytest.raises(ValueError):
        development.select(data, raw)


def test_four_anchor_bound_does_not_promote_a_fifth_supporting_window():
    windows = [{'key': ['w', 'e', 'r', str(i)], 'cosine': .9 - i * .05,
                'coverage_state': 'observed', 'coverage': 1.0 if i == 4 else .1}
               for i in range(5)]
    row = {'windows': windows, 'thematic': {'returned_document_ids': []}}
    assert development.predict(row, .25, .3) == (False, 4)


def test_lexical_admission_remains_visible_in_negative_objective():
    row = {'windows': [{'key': ['w', 'e', 'r', 'window'], 'cosine': .1,
                        'coverage_state': 'below-hit-floor', 'coverage': None}],
           'thematic': {'returned_document_ids': ['selected']}}
    assert development.predict(row, .65, .65) == (True, 0)
