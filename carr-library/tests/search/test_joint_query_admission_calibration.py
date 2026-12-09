"""Independent arithmetic cases for the fixed whole-query selection contract."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import calibrate_joint_query_admission as candidate


def examples():
    """Two complementary positive groups; neither channel alone separates them."""
    rows = []
    for language in candidate.LANGUAGES:
        for positive, mini, bge in (
                (True, .46, 4.), (True, .46, 4.),
                (True, .66, -10.), (True, .66, -10.),
                (False, .50, 3.), (False, .55, 2.),
                (False, .60, 1.), (False, .64, 0.)):
            rows.append({'ordinal': len(rows) + 1, 'language': language,
                         'positive': positive, 'eligible_windows': 1,
                         'minilm_top': mini, 'bge_top': bge})
    return rows


def test_joint_rule_retains_both_positive_groups_without_admitting_negatives():
    result = candidate.select(examples())
    chosen = result['selected']
    assert chosen['bge_floor'] == 4. and chosen['minilm_floor'] == .65
    assert chosen['counts']['overall'] == {
        'positives': 12, 'retained_positives': 12, 'negatives': 12, 'admitted_negatives': 0}
    singles = [r for r in result['candidates'] if r['feasible']
               and (r['bge_floor'] is None or r['minilm_floor'] is None)]
    assert singles and all(r['counts']['overall']['admitted_negatives'] > 0 for r in singles)
    assert result['qualification'] == 'NOT_DECIDED'
    assert result['independent_cohort'] == 'NOT_RUN'


def test_threshold_equality_is_admitted_for_both_channels():
    rows = examples()
    for row in rows:
        if row['positive'] and row['minilm_top'] > .65:
            row['minilm_top'] = .65
    result = candidate.select(rows)
    assert result['selected']['counts']['overall']['retained_positives'] == 12
    assert candidate.admits(rows[0], 4., None)
    assert candidate.admits(rows[2], None, .65)
    assert not candidate.admits(rows[0], None, .65)


def test_disabled_fallback_wins_a_tie_without_serializing_infinity():
    rows = examples()
    for row in rows:
        row['bge_top'] = 2. if row['positive'] else 1.
        row['minilm_top'] = .80
    result = candidate.select(rows)
    assert result['selected']['bge_floor'] == 2.
    assert result['selected']['minilm_floor'] is None
    import json
    json.dumps(result, allow_nan=False)


def test_permuting_query_order_cannot_choose_a_different_threshold_pair():
    rows = examples()
    assert candidate.select(rows) == candidate.select(list(reversed(rows)))


def test_one_missing_positive_in_one_language_is_never_waived():
    rows = examples()
    rows[0].update(eligible_windows=0, minilm_top=None, bge_top=None)
    result = candidate.select(rows)
    assert result['selected'] is None
    assert result['selection_status'] == 'NO_FEASIBLE_CANDIDATE'
    assert result['candidates'] and not any(r['feasible'] for r in result['candidates'])


def test_empty_negative_scope_cannot_be_rescued_by_either_channel():
    row = examples()[4]
    row.update(eligible_windows=0, minilm_top=None, bge_top=None)
    assert not candidate.admits(row, -100., .45)


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -float('inf'), True, '0.8'])
@pytest.mark.parametrize('field', ['minilm_top', 'bge_top'])
def test_missing_or_nonfinite_features_invalidate_selection(bad, field):
    rows = examples()
    rows[0][field] = bad
    with pytest.raises(ValueError):
        candidate.select(rows)


@pytest.mark.parametrize('mutation', ['duplicate', 'drop', 'language', 'label', 'empty-score'])
def test_count_identity_and_language_guards_cannot_silently_exclude_rows(mutation):
    rows = examples()
    if mutation == 'duplicate':
        rows[1]['ordinal'] = rows[0]['ordinal']
    elif mutation == 'drop':
        rows.pop()
    elif mutation == 'language':
        rows[0]['language'] = 'en'
    elif mutation == 'label':
        rows[0]['positive'] = False
    else:
        rows[0]['eligible_windows'] = 0
    with pytest.raises(ValueError):
        candidate.select(rows)


def test_other_corpus_rejected_before_any_model_or_version_access(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('No model-related operation is permitted for other inputs')
    monkeypatch.setattr(candidate.importlib.metadata, 'version', forbidden)
    with pytest.raises(ValueError, match='24-query development'):
        candidate.collect(b'{}', Path('unused-mini'), Path('unused-bge'))


class Tokenizer:
    truncation = padding = None

    def encode(self, query, document, add_special_tokens=True):
        ids = [0, *map(ord, query), 2, 2, *map(ord, document), 2]
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids), overflowing=[])


def collector(monkeypatch, logits):
    obj = object.__new__(candidate.DevelopmentCollector)
    obj.minimum_similarity = .25
    obj.coverage = Tokenizer()
    obj.reranker_cases = []
    obj.calls = []
    def original(self, query, supplied, **kwargs):
        scores = [candidate.semantic.math.fsum((value,)) for _, value in ((None, .8), (None, .3))]
        return [key for (key, _), _score in zip(supplied, scores)]
    monkeypatch.setattr(candidate.MINILM_CLASS, 'rank', original)
    def rerank(query, documents, *, batch_size):
        assert batch_size == 1 and len(documents) == 1
        obj.calls.append(documents[0])
        yield from logits[documents[0]]
    obj.reranker = SimpleNamespace(model=SimpleNamespace(tokenizer=Tokenizer()), rerank=rerank)
    return obj


def test_collection_scores_every_eligible_pair_once_and_keeps_original_order(monkeypatch):
    obj = collector(monkeypatch, {'one': [100.], 'two': [-100.]})
    keys = [('ws', 'edition-a', 'rev-a', 'window-a'), ('ws', 'edition-b', 'rev-b', 'window-b')]
    assert obj.rank('ask', list(zip(keys, ('one', 'two')))) == keys
    assert obj.calls == ['one', 'two']
    assert [r['logit'] for r in obj.reranker_cases[0]['pairs']] == [100., -100.]
    assert [r['cosine'] for r in obj.reranker_cases[0]['candidate_scores']] == [.8, .3]


def test_cancellation_after_a_completed_pair_does_not_publish_partial_features(monkeypatch):
    obj = collector(monkeypatch, {'one': [100.], 'two': [-100.]})
    keys = [('ws', 'a', 'r', 'w1'), ('ws', 'b', 'r', 'w2')]
    with pytest.raises(TimeoutError):
        obj.rank('ask', list(zip(keys, ('one', 'two'))), cancelled=lambda: bool(obj.calls))
    assert obj.reranker_cases == []


@pytest.mark.parametrize('values', [[], [1., 2.], [float('nan')], [True]])
def test_incomplete_pair_invalidates_the_whole_collection(monkeypatch, values):
    obj = collector(monkeypatch, {'one': values, 'two': [0.]})
    keys = [('ws', 'a', 'r', 'w1'), ('ws', 'b', 'r', 'w2')]
    with pytest.raises(ValueError):
        obj.rank('ask', list(zip(keys, ('one', 'two'))))
    assert obj.reranker_cases == []


def test_original_source_and_fixed_fixture_identities_are_available_without_inference():
    raw = (candidate.ROOT / 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json').read_bytes()
    docs, queries = candidate.fixed_fixture(raw)
    assert len(docs) == 16 and len(queries) == 24
    assert candidate.source_identity()['protocol']
