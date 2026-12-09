"""Gold schema and metric invariants; no inference or quality claim."""
import importlib.util
import json
from pathlib import Path

import pytest


script = Path(__file__).resolve().parents[2] / 'scripts/evaluate_retrieval.py'
spec = importlib.util.spec_from_file_location('evaluate_retrieval', script)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


def fixture():
    return {'schema': 'carr-retrieval-gold/1',
            'documents': [{'id': 'a', 'text': 'One'}, {'id': 'b', 'text': 'Two'}],
            'queries': [{'language': 'uk', 'text': 'Питання', 'relevant': ['a']},
                        {'language': 'en', 'text': 'No match', 'relevant': []}]}


def load(data):
    return evaluation.load_gold(json.dumps(data).encode())


def test_valid_fixture():
    assert load(fixture())[1][0] == ('uk', 'Питання', {'a'})


@pytest.mark.parametrize('mutation', ['duplicate_id', 'duplicate_text', 'unknown_relevance',
                                      'duplicate_relevance', 'no_negative', 'no_positive', 'multiline'])
def test_invalid_gold(mutation):
    data = fixture()
    if mutation == 'duplicate_id':
        data['documents'][1]['id'] = 'a'
    elif mutation == 'duplicate_text':
        data['documents'][1]['text'] = 'One'
    elif mutation == 'unknown_relevance':
        data['queries'][0]['relevant'] = ['unknown']
    elif mutation == 'duplicate_relevance':
        data['queries'][0]['relevant'] = ['a', 'a']
    elif mutation == 'no_negative':
        data['queries'].pop()
    elif mutation == 'no_positive':
        data['queries'].pop(0)
    else:
        data['documents'][0]['text'] = 'One\nTwo'
    with pytest.raises(ValueError):
        load(data)


@pytest.mark.parametrize('raw', [
    pytest.param(b'{"schema":1,"schema":2}', id='duplicate-json-key'),
    pytest.param(b'x' * (1024 * 1024 + 1), id='oversized-fixture'),
])
def test_fixture_bound_and_duplicate_keys(raw):
    with pytest.raises(ValueError):
        evaluation.load_gold(raw)


def test_duplicate_windows_do_not_inflate_score():
    row = evaluation.score(['x', 'x', 'a', 'b'], {'a', 'b'}, 2)
    assert row['recall'] == .5 and row['mrr'] == .5
    assert row['false_positive'] is None
    assert row['precision'] == .5


def test_miss_and_negative_queries():
    assert evaluation.score(['x'], {'a'}, 5)['mrr'] == 0
    assert evaluation.score(['x'], set(), 5)['false_positive'] is True
    assert evaluation.score([], set(), 5)['false_positive'] is False


def test_aggregation_separates_negatives():
    rows = [dict(evaluation.score(['a'], {'a'}, 5), milliseconds=1),
            dict(evaluation.score([], set(), 5), milliseconds=2)]
    assert evaluation.aggregate(rows) == {'positive_queries': 1, 'negative_queries': 1,
        'recall': 1, 'mrr': 1, 'precision': .2, 'ndcg': 1,
        'negative_false_positive_rate': 0, 'p50_ms': 1.5, 'p95_ms': 2}
    only_negative = evaluation.aggregate(rows[1:])
    assert only_negative['recall'] is None and only_negative['mrr'] is None

@pytest.mark.parametrize('language,relevant', [('uk', ['a']), ('uk', []),
                                               ('en', []), ('en', ['a']), ('UK', ['a'])])
def test_exact_query_cannot_repeat(language, relevant):
    data = fixture()
    data['queries'].append({'language': language, 'text': data['queries'][0]['text'],
                            'relevant': relevant})
    with pytest.raises(ValueError, match='Duplicate gold query text'):
        load(data)


def test_distinct_multilingual_queries_keep_labels():
    data = fixture()
    data['queries'].append({'language': 'SK', 'text': 'Otázka', 'relevant': ['a']})
    assert load(data)[1] == [
        ('uk', 'Питання', {'a'}), ('en', 'No match', set()), ('sk', 'Otázka', {'a'})]


def test_independent_smoke_fixture_identity_and_schema():
    from hashlib import sha256
    raw = (Path(__file__).parent / 'fixtures/retrieval_smoke_uk_en_sk.json').read_bytes()
    assert sha256(raw).hexdigest() == 'fba3139eaf29a3cb70fa300f392ab8441579878eecd6399ec4bad9e6cae7ed71'
    documents, queries = evaluation.load_gold(raw)
    assert len(documents) == 12 and len(queries) == 18
    for language in ('uk', 'en', 'sk'):
        labels = [relevant for lang, _, relevant in queries if lang == language]
        assert len(labels) == 6 and sum(bool(label) for label in labels) == 5


@pytest.mark.parametrize('query', ['!!!', '…', '---'])
def test_evaluation_rejects_empty_production_concepts_before_inference(monkeypatch, query):
    from carr_library import semantic
    data = fixture()
    data['queries'][1]['text'] = query
    def forbidden(*args, **kwargs):
        pytest.fail('No model may load for a gold query without search concepts')
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker', forbidden)
    with pytest.raises(ValueError, match='production search concept'):
        evaluation.evaluate(json.dumps(data).encode(), 'unused', 5)


def grouped_fixture():
    return {'schema': 'carr-retrieval-gold/2',
            'documents': [
                {'id': 'a', 'text': 'Archive history alpha.', 'work': 'history', 'edition': '1901'},
                {'id': 'b', 'text': 'Archive history beta.', 'work': 'history', 'edition': '1921'},
                {'id': 'c', 'text': 'Archive catalog gamma.', 'work': 'catalog', 'edition': '1901'},
            ],
            'queries': [{'language': 'en', 'text': 'archive', 'relevant': ['a', 'b', 'c']},
                        {'language': 'uk', 'text': 'астрономія', 'relevant': []}]}


def test_grouped_gold_keeps_distinct_edition_ids_and_shared_work():
    data = grouped_fixture()
    raw = json.dumps(data).encode()
    docs, queries, works = evaluation.load_gold(raw, with_works=True)
    assert list(docs) == ['a', 'b', 'c']
    assert works == {'a': ('history', '1901'), 'b': ('history', '1921'),
                     'c': ('catalog', '1901')}
    assert evaluation.load_gold(raw) == (docs, queries)


@pytest.mark.parametrize('field,value', [
    ('work', ''), ('work', '../history'), ('work', 'x' * 65), ('work', True),
    ('work', ['history']), ('edition', ''), ('edition', ' 1901'),
    ('edition', '1901\n1921'), ('edition', 1901), ('edition', 'x' * 129),
])
def test_grouped_gold_rejects_malformed_metadata(field, value):
    data = grouped_fixture()
    data['documents'][0][field] = value
    with pytest.raises(ValueError, match='work identity or edition label'):
        load(data)


@pytest.mark.parametrize('field', ['work', 'edition'])
def test_grouped_gold_requires_explicit_metadata(field):
    data = grouped_fixture()
    del data['documents'][0][field]
    with pytest.raises(ValueError):
        load(data)


def test_grouped_gold_does_not_infer_work_from_title_or_edition_label():
    data = grouped_fixture()
    data['documents'][1]['edition'] = '1901'
    _, _, works = evaluation.load_gold(json.dumps(data).encode(), with_works=True)
    assert works['a'] == works['b']  # equal label is not an edition identity
    assert works['a'][0] != works['c'][0]


def test_legacy_gold_has_no_inferred_groups():
    docs, queries, works = evaluation.load_gold(json.dumps(fixture()).encode(), with_works=True)
    assert works == {}
    assert (docs, queries) == load(fixture())


@pytest.mark.parametrize('label', ['1921', '1901', None])
def test_grouped_gold_actual_thematic_import_and_citation_roundtrip(label):
    data = grouped_fixture()
    data['documents'][1]['edition'] = label
    raw = json.dumps(data).encode()
    report = evaluation.evaluate(raw, None, 2, thematic_only=True)
    assert report['fixture_schema'] == 'carr-retrieval-gold/2'
    assert report['fixture_work_count'] == 2 and report['documents'] == 3
    assert report['semantic_status'] == 'NOT_RUN'
    positive, negative = report['modes']['thematic']['cases']
    assert set(positive['returned_document_ordinals']) == {1, 2, 3}
    assert report['document_work_ordinals'] == [1, 1, 2]
    assert positive['source_verified_hits'] == 3 and positive['recall'] == pytest.approx(2 / 3)
    assert 3 in positive['returned_document_ordinals'][:2]
    assert negative['returned_document_ordinals'] == []
    assert negative['false_positive'] is False


def test_evaluator_exercises_and_attests_selected_production_ranking(monkeypatch):
    monkeypatch.syspath_prepend(str(script.parent))
    from verify_retrieval_receipt import compare_axes, verify
    data = grouped_fixture()
    for doc, raw in zip(data['documents'],
                        ('archive archive archive', 'archive archive', 'archive ' + 'catalog ' * 20)):
        doc['text'] = raw.strip()
    raw = json.dumps(data).encode()
    default = evaluation.evaluate(raw, None, 2, thematic_only=True)
    relevance = evaluation.evaluate(raw, None, 2, thematic_only=True, ranking='relevance')
    assert default['ranking'] == 'diverse' and relevance['ranking'] == 'relevance'
    assert 'carr_library.search.ranking' in relevance['module_sha256']
    assert verify(raw, default)['thematic'][0] == (1, 3, 2)
    assert verify(raw, relevance)['thematic'][0] == (1, 2, 3)
    assert relevance['qualification'] == default['qualification'] == 'NOT_DECIDED'
    with pytest.raises(ValueError, match='execution identity: ranking'):
        compare_axes(raw, default, raw, relevance)


def test_grouped_holdout_labels_share_originals_but_distinguish_answer_support():
    fixtures = Path(__file__).parent / 'fixtures'
    answer_raw = (fixtures / 'retrieval_grouped_answer_uk_en_sk.json').read_bytes()
    topic_raw = (fixtures / 'retrieval_grouped_topic_uk_en_sk.json').read_bytes()
    answer_docs, answer, works = evaluation.load_gold(answer_raw, with_works=True)
    topic_docs, topic, topic_works = evaluation.load_gold(topic_raw, with_works=True)
    assert answer_docs == topic_docs and works == topic_works
    assert len(works) == 12 and len({group for group, _ in works.values()}) == 4
    assert sum(label is None for _, label in works.values()) == 1
    assert len(answer) == len(topic) == 18
    assert [row[:2] for row in answer] == [row[:2] for row in topic]
    assert sum(bool(row[2]) for row in answer) == 12
    assert sum(bool(row[2]) for row in topic) == 15
    for language in ('uk', 'en', 'sk'):
        pairs = [(a[2], t[2]) for a, t in zip(answer, topic) if a[0] == language]
        assert len(pairs) == 6
        assert sum(len(a) == 1 and len(t) == 3 and a < t for a, t in pairs) == 4
        assert sum(not a and len(t) == 3 for a, t in pairs) == 1
        assert sum(not a and not t for a, t in pairs) == 1
        for a, t in pairs:
            assert a <= t
            if t:
                assert len({works[identity][0] for identity in t}) == 1


def test_grouped_receipt_attests_work_layout_and_rejects_changed_axes(monkeypatch):
    monkeypatch.syspath_prepend(str(script.parent))
    from verify_retrieval_receipt import compare_axes, verify
    data = grouped_fixture()
    raw = json.dumps(data).encode()
    report = evaluation.evaluate(raw, None, 2, thematic_only=True)
    assert 'thematic' in verify(raw, report)
    for field, value in (
        ('fixture_schema', 'carr-retrieval-gold/1'),
        ('fixture_work_count', True),
        ('fixture_work_count', 3),
        ('document_work_ordinals', [1, 2, 3]),
        ('document_work_ordinals', [True, 1, 2]),
    ):
        with pytest.raises(ValueError, match='work grouping mismatch'):
            verify(raw, {**report, field: value})
    for field in ('fixture_schema', 'fixture_work_count', 'document_work_ordinals'):
        changed = dict(report)
        del changed[field]
        with pytest.raises(ValueError, match='work grouping mismatch'):
            verify(raw, changed)
    for field, value in (('work', 'other'), ('edition', 'unrelated'), ('edition', None)):
        changed = grouped_fixture()
        changed['documents'][1][field] = value
        with pytest.raises(ValueError, match='work/edition metadata'):
            compare_axes(raw, report, json.dumps(changed).encode(), report)
