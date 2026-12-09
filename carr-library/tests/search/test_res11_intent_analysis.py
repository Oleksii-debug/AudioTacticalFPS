"""Gold intent breakdown; pure ranking tests and real receipt-check integration."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from analyze_retrieval_intents import analyze, classify, summarize


@pytest.mark.parametrize('order,topic,answer,k,expected', [
    ([2, 1, 3], {1, 2}, {1}, 3, ('answer', 3, 1, 1, 1, 2, 1, 1.0)),
    ([2, 2, 1, 3], {1, 2}, {1}, 2, ('answer', 2, 1, 1, 0, 2, 1, 1.0)),
    ([2, 3, 1], {1, 2}, {1}, 2, ('answer', 2, 0, 1, 1, None, 1, 0.0)),
    ([1], {1, 2}, {1, 2}, 5, ('answer', 1, 1, 0, 0, 1, 1, 0.5)),
    ([], {1}, {1}, 5, ('answer', 0, 0, 0, 0, None, None, 0.0)),
    ([2], {2}, set(), 5, ('topic_only', 1, 0, 1, 0, None, 1, None)),
    ([3], {2}, set(), 5, ('topic_only', 1, 0, 0, 1, None, None, None)),
    ([], {2}, set(), 5, ('topic_only', 0, 0, 0, 0, None, None, None)),
    ([3, 3], set(), set(), 5, ('off_topic', 1, 0, 0, 1, None, None, None)),
    ([], set(), set(), 5, ('off_topic', 0, 0, 0, 0, None, None, None)),
])
def test_classify(order, topic, answer, k, expected):
    keys = ('category', 'returned', 'answer_hits', 'topic_only_hits', 'off_topic_hits',
            'first_answer_rank', 'first_topic_rank', 'answer_recall')
    assert classify(order, topic, answer, k) == dict(zip(keys, expected))


def test_separate_denominators_and_background():
    rows = [classify([2], {1, 2}, {1}, 5), classify([1, 3], {1, 2}, {1}, 5),
            classify([2], {2}, set(), 5), classify([], set(), set(), 5)]
    report = summarize(rows)
    assert report['answer']['answer_coverage'] == 0.5
    assert report['answer']['mean_answer_recall'] == 0.5
    assert report['answer']['queries_with_background_without_answer'] == 1
    assert report['answer']['off_topic_hit_rate'] == 0.5
    assert report['topic_only']['topic_coverage'] == 1.0
    assert report['topic_only']['answer_coverage'] is None
    assert report['off_topic']['result_rate'] == 0.0


def test_absent_category_is_not_zero_rate():
    for group in summarize([]).values():
        assert group['queries'] == 0
        assert group['result_rate'] is None
        assert group['answer_coverage'] is None
        assert group['off_topic_hit_rate'] is None


RAW = json.dumps({'schema': 'carr-retrieval-intents/1',
                  'documents': [{'id': i, 'text': 'Synthetic material ' + i} for i in 'abc'],
                  'queries': [{'language': 'en', 'text': 'First', 'topic': ['a', 'b'], 'answer': ['a']},
                              {'language': 'en', 'text': 'Second', 'topic': ['b'], 'answer': []},
                              {'language': 'en', 'text': 'Third', 'topic': [], 'answer': []}]}).encode()


def reports():
    from evaluate_retrieval import aggregate, load_gold, score, source_summary
    from project_retrieval_intents import project
    result = []
    for axis in ('topic', 'answer'):
        raw, _ = project(RAW, axis)
        docs, queries = load_gold(raw)
        rows = [dict(ordinal=i, language=lang, milliseconds=i,
                     returned_document_ordinals=list(order), source_verified_hits=len(order),
                     **score([tuple(docs)[n-1] for n in order], relevant, 2))
                for i, ((lang, _, relevant), order) in enumerate(zip(queries, ((2, 1), (2,), ())), 1)]
        evidence = source_summary(rows)
        result.append(dict(schema='carr-retrieval-evaluation/1', ranking_evidence='FIXTURE_DOCUMENT_ORDINALS_V1',
            fixture_sha256=sha256(raw).hexdigest(), documents=3, k=2, executed_modes=['thematic'],
            semantic_status='NOT_RUN', model=None, model_identity=None, harness_sha256='synthetic',
            module_sha256={}, versions={}, runtime_profile={}, source_checks='NOT_RUN',
            executed_source_checks=evidence['status'],
            source_evidence={'thematic': evidence, 'semantic': dict(status='NOT_RUN', verified_hits=0, cases_with_hits=0)},
            modes={'thematic': dict(cases=rows, overall=aggregate(rows), by_language={'en': aggregate(rows)})}))
    return result


def test_verified_receipts_separate_intents_without_source_text():
    topic, answer = reports()
    result = analyze(RAW, topic, answer)
    groups = result['modes']['thematic']['overall']
    assert groups['answer']['answer_coverage'] == 1
    assert groups['topic_only']['result_rate'] == 1
    assert groups['off_topic']['result_rate'] == 0
    assert result['modes']['thematic']['cases'][0]['first_answer_rank'] == 2
    assert result['engine_execution'] == result['source_integrity'] == 'NOT_REVERIFIED'
    assert 'Synthetic material' not in json.dumps(result)
    assert 'semantic' not in result['modes']


@pytest.mark.parametrize('corruption', ['fixture', 'execution', 'metric', 'rank'])
def test_refuses_invalid_or_drifting_receipts(corruption):
    from evaluate_retrieval import aggregate, score, source_summary
    topic, answer = reports()
    if corruption == 'fixture':
        answer['fixture_sha256'] = 'wrong'
    elif corruption == 'execution':
        answer['harness_sha256'] = 'other'
    elif corruption == 'metric':
        answer['modes']['thematic']['cases'][0]['recall'] = 0
    else:
        data = answer['modes']['thematic']
        rows = data['cases']
        rows[0].update(returned_document_ordinals=[1, 2], **score(['a', 'b'], {'a'}, 2))
        data['overall'] = aggregate(rows)
        data['by_language']['en'] = aggregate(rows)
        assert source_summary(rows) == answer['source_evidence']['thematic']
    with pytest.raises(ValueError):
        analyze(RAW, topic, answer)
