"""Gold intent breakdown; pure ranking tests and real receipt-check integration."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from analyze_retrieval_intents import analyze, analyze_pair, classify, summarize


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


def paired_fixtures(*, grouped=True):
    documents = [{'id': key, 'text': 'Synthetic edition ' + key + ' discusses evidence and methods.'}
                 for key in 'abcdefgh']
    if grouped:
        # Two editions of each work remain distinct retrieval relevance units.
        for i, document in enumerate(documents):
            document.update(work='work-' + str(i // 2), edition='Edition ' + str(i % 2 + 1))
    queries = [
        ('uk', 'Evidence for the first fact', ['a', 'b'], ['a']),
        ('en', 'Evidence across several editions', list('abcdefg'), list('abcdefg')),
        ('en', 'A topical question with no supplied answer', ['a', 'b'], []),
        ('sk', 'Unrelated gardening instructions', [], []),
        ('uk', 'Unreturned source methods', ['b'], ['b']),
    ]
    return tuple(json.dumps({
        'schema': 'carr-retrieval-gold/2' if grouped else 'carr-retrieval-gold/1',
        'documents': documents,
        'queries': [{'language': lang, 'text': text, 'relevant': labels[axis]}
                    for lang, text, *labels in queries],
    }, ensure_ascii=False).encode() for axis in (0, 1))


ORDERS = ((1,), (1, 1, 2, 3, 4, 5, 7), (2,), (), ())


def receipt_for(raw, orders=ORDERS, *, k=5, modes=('thematic',)):
    """Use canonical score, aggregate and source accounting for exact ranks."""
    from evaluate_retrieval import aggregate, load_gold, score, source_summary
    docs, queries, works = load_gold(raw, with_works=True)
    identities = tuple(docs)
    groups, work_ordinals = {}, []
    for identity in identities:
        work = works.get(identity, (identity, None))[0]
        groups.setdefault(work, len(groups) + 1)
        work_ordinals.append(groups[work])
    rows = [dict(ordinal=i, language=lang, milliseconds=i,
                 returned_document_ordinals=list(order), source_verified_hits=len(order),
                 **score([identities[n - 1] for n in order], relevant, k))
            for i, ((lang, _, relevant), order) in enumerate(zip(queries, orders, strict=True), 1)]
    evidence = source_summary(rows)
    return dict(schema='carr-retrieval-evaluation/1', ranking_evidence='FIXTURE_DOCUMENT_ORDINALS_V1',
        fixture_sha256=sha256(raw).hexdigest(), documents=len(docs), k=k,
        fixture_schema='carr-retrieval-gold/2' if works else 'carr-retrieval-gold/1',
        fixture_work_count=len(groups), document_work_ordinals=work_ordinals,
        executed_modes=list(modes), semantic_status='EXECUTED' if 'semantic' in modes else 'NOT_RUN',
        model=None, model_identity=None, harness_sha256='synthetic', module_sha256={},
        versions={}, runtime_profile={}, source_checks=evidence['status'] if 'semantic' in modes else 'NOT_RUN',
        executed_source_checks=evidence['status'],
        source_evidence={mode: evidence if mode in modes else dict(
            status='NOT_RUN', verified_hits=0, cases_with_hits=0) for mode in ('thematic', 'semantic')},
        modes={mode: dict(cases=rows, overall=aggregate(rows),
                         by_language={lang: aggregate([row for row in rows if row['language'] == lang])
                                      for lang in sorted({q[0] for q in queries})})
               for mode in modes})


@pytest.mark.parametrize('grouped', [False, True])
def test_paired_gold_capacity_respects_cutoff_and_distinct_editions(grouped):
    topic_raw, answer_raw = paired_fixtures(grouped=grouped)
    topic, answer = (receipt_for(raw, modes=('thematic', 'semantic'))
                     for raw in (topic_raw, answer_raw))
    before = json.dumps((topic, answer), sort_keys=True)
    result = analyze_pair(topic_raw, topic, answer_raw, answer)
    assert result['fixture_schema'] == ('carr-retrieval-gold/2' if grouped else 'carr-retrieval-gold/1')
    assert result['qrel_unit'] == 'FIXTURE_EDITION'
    assert result['qualification'] == 'NOT_DECIDED'
    assert result['engine_execution'] == result['source_integrity'] == 'NOT_REVERIFIED'
    assert result['topic_fixture_sha256'] == sha256(topic_raw).hexdigest()
    assert result['answer_fixture_sha256'] == sha256(answer_raw).hexdigest()
    for mode in ('thematic', 'semantic'):
        rows = result['modes'][mode]['cases']
        first = rows[0]['qrels']['answer']
        assert first == dict(relevant_editions=1, relevant_in_top_k=1,
                             relevant_below_cutoff_in_receipt=0, relevant_not_in_receipt=0,
                             precision_ceiling_at_k=.2, recall_ceiling_at_k=1)
        # Raw P@5=.2 is unchanged, and already reaches the one-qrel ceiling.
        assert answer['modes'][mode]['cases'][0]['precision'] == .2
        broad = rows[1]['qrels']['answer']
        assert broad['relevant_editions'] == 7
        assert broad['relevant_in_top_k'] == 5
        assert broad['relevant_below_cutoff_in_receipt'] == broad['relevant_not_in_receipt'] == 1
        assert broad['precision_ceiling_at_k'] == 1
        assert broad['recall_ceiling_at_k'] == 5 / 7
        # The two editions of work-0 are both relevant, not one collapsed work.
        assert rows[0]['qrels']['topic']['relevant_editions'] == 2
        summary = result['modes'][mode]['qrel_summary']['answer']
        assert summary['positive_queries'] == 3 and summary['negative_queries'] == 2
        assert summary['mean_positive_precision_ceiling_at_k'] == pytest.approx((.2 + 1 + .2) / 3)
        assert summary['mean_positive_recall_ceiling_at_k'] == pytest.approx((1 + 5 / 7 + 1) / 3)
    assert json.dumps((topic, answer), sort_keys=True) == before
    assert 'Synthetic edition' not in json.dumps(result)
    assert 'Evidence for the first fact' not in json.dumps(result)


def test_paired_negatives_and_measured_zero_have_separate_denominators():
    topic_raw, answer_raw = paired_fixtures()
    result = analyze_pair(topic_raw, receipt_for(topic_raw), answer_raw, receipt_for(answer_raw))
    data = result['modes']['thematic']
    background, off_topic, missed = data['cases'][2:]
    assert background['category'] == 'topic_only'
    assert off_topic['category'] == 'off_topic'
    for row in (background, off_topic):
        assert row['qrels']['answer']['precision_ceiling_at_k'] == 0
        assert row['qrels']['answer']['recall_ceiling_at_k'] is None
    assert data['overall']['topic_only']['result_rate'] == 1
    assert data['overall']['off_topic']['result_rate'] == 0
    assert missed['answer_recall'] == 0
    assert missed['qrels']['answer']['relevant_not_in_receipt'] == 1
    assert missed['qrels']['answer']['precision_ceiling_at_k'] == .2
    # This language has no positive qrels; its macro-positive ceilings are undefined.
    assert data['qrels_by_language']['sk']['answer']['positive_queries'] == 0
    assert data['qrels_by_language']['sk']['answer']['mean_positive_precision_ceiling_at_k'] is None
    assert data['by_language']['sk']['answer']['result_rate'] is None


def test_paired_diagnostics_locate_relevant_editions_below_cutoff():
    topic_raw, answer_raw = paired_fixtures()
    orders = ((3, 3, 2, 4, 5, 6, 1, 7), *ORDERS[1:])
    result = analyze_pair(topic_raw, receipt_for(topic_raw, orders),
                          answer_raw, receipt_for(answer_raw, orders))
    row = result['modes']['thematic']['cases'][0]
    assert row['answer_hits'] == 0 and row['answer_recall'] == 0
    assert row['qrels']['answer']['relevant_below_cutoff_in_receipt'] == 1
    assert row['qrels']['answer']['relevant_not_in_receipt'] == 0
    assert result['ranking_scope'] == 'STORED_RECEIPT_ORDINALS'


@pytest.mark.parametrize('corruption', ['schema', 'schema_mismatch', 'work', 'edition', 'document_order',
                                       'query', 'language', 'group_receipt', 'execution', 'metric', 'rank'])
def test_paired_analysis_refuses_mismatched_gold_and_receipts(corruption):
    topic_raw, answer_raw = paired_fixtures()
    topic = receipt_for(topic_raw)
    changed = json.loads(answer_raw)
    if corruption == 'schema':
        changed['schema'] = 'carr-retrieval-gold/3'
    elif corruption == 'schema_mismatch':
        changed['schema'] = 'carr-retrieval-gold/1'
        for document in changed['documents']:
            del document['work'], document['edition']
    elif corruption in ('work', 'edition'):
        changed['documents'][0][corruption] = 'different'
    elif corruption == 'document_order':
        changed['documents'].reverse()
    elif corruption == 'query':
        changed['queries'][0]['text'] += ' changed'
    elif corruption == 'language':
        changed['queries'][0]['language'] = 'en'
    answer_raw = json.dumps(changed, ensure_ascii=False).encode()
    answer = receipt_for(answer_raw) if corruption != 'schema' else receipt_for(paired_fixtures()[1])
    if corruption == 'group_receipt':
        answer['document_work_ordinals'][1] = 2
    elif corruption == 'execution':
        answer['runtime_profile'] = {'different': True}
    elif corruption == 'metric':
        answer['modes']['thematic']['cases'][0]['precision'] = .9
    elif corruption == 'rank':
        answer = receipt_for(answer_raw, ((2, 1), *ORDERS[1:]))
    with pytest.raises(ValueError):
        analyze_pair(topic_raw, topic, answer_raw, answer)


def test_paired_analysis_refuses_answer_qrel_outside_topic_after_receipt_verification():
    topic_raw, answer_raw = paired_fixtures()
    changed = json.loads(answer_raw)
    changed['queries'][0]['relevant'] = ['h']
    answer_raw = json.dumps(changed).encode()
    with pytest.raises(ValueError, match='Answer evidence must also be topical'):
        analyze_pair(topic_raw, receipt_for(topic_raw), answer_raw, receipt_for(answer_raw))


def test_paired_analysis_uses_real_grouped_thematic_receipts():
    from evaluate_retrieval import evaluate
    topic_raw, answer_raw = paired_fixtures()
    # Exercise an actual source-returning query instead of counting a valid
    # empty ranking as source-verification coverage.
    def actual_query(raw):
        value = json.loads(raw)
        value['queries'][0]['text'] = 'evidence methods'
        return json.dumps(value).encode()
    topic_raw, answer_raw = actual_query(topic_raw), actual_query(answer_raw)
    topic = evaluate(topic_raw, None, 5, thematic_only=True)
    answer = evaluate(answer_raw, None, 5, thematic_only=True)
    result = analyze_pair(topic_raw, topic, answer_raw, answer)
    assert result['axis_rank_identity'] == 'MATCH'
    assert result['modes']['thematic']['qrel_summary']['topic']['positive_queries'] == 4
    assert topic['source_evidence']['thematic']['status'] == 'PASS'
    assert answer['source_evidence']['thematic']['status'] == 'PASS'
    assert result['qualification'] == 'NOT_DECIDED'


def run_analysis_cli(tmp_path, fixtures, topic, answer, *extra):
    root = Path(__file__).resolve().parents[2]
    arguments = []
    for name, raw in fixtures.items():
        path = tmp_path / (name + '.json')
        path.write_bytes(raw)
        arguments.extend(('--' + name, str(path)))
    for name, value in (('topic-report', topic), ('answer-report', answer)):
        path = tmp_path / (name + '.json')
        path.write_text(json.dumps(value), encoding='utf-8')
        arguments.extend(('--' + name, str(path)))
    return subprocess.run([sys.executable, str(root / 'scripts/analyze_retrieval_intents.py'),
                           *arguments, *extra], capture_output=True, text=True, encoding='utf-8',
                          timeout=30, check=False)


def test_original_intents_cli_output_keys_and_values_are_unchanged(tmp_path):
    topic, answer = reports()
    process = run_analysis_cli(tmp_path, {'fixture': RAW}, topic, answer)
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    assert set(result) == {'schema', 'fixture_sha256', 'topic_fixture_sha256', 'answer_fixture_sha256',
                          'k', 'axis_rank_identity', 'engine_execution', 'source_integrity',
                          'qualification', 'modes'}
    assert result == analyze(RAW, topic, answer)
    assert set(result['modes']['thematic']) == {'overall', 'cases', 'by_language'}
    assert 'qrels' not in result['modes']['thematic']['cases'][0]


def test_explicit_paired_gold_cli(tmp_path):
    topic_raw, answer_raw = paired_fixtures()
    topic, answer = receipt_for(topic_raw), receipt_for(answer_raw)
    process = run_analysis_cli(tmp_path, {'topic-fixture': topic_raw, 'answer-fixture': answer_raw},
                               topic, answer)
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout) == analyze_pair(topic_raw, topic, answer_raw, answer)


@pytest.mark.parametrize('fixtures', [('topic-fixture',), ('answer-fixture',),
                                     ('fixture', 'answer-fixture'), ('fixture', 'topic-fixture', 'answer-fixture')])
def test_cli_refuses_incomplete_or_ambiguous_fixture_modes(tmp_path, fixtures):
    topic_raw, answer_raw = paired_fixtures()
    all_fixtures = {'fixture': RAW, 'topic-fixture': topic_raw, 'answer-fixture': answer_raw}
    process = run_analysis_cli(tmp_path, {name: all_fixtures[name] for name in fixtures},
                               receipt_for(topic_raw), receipt_for(answer_raw))
    assert process.returncode == 2
    assert process.stdout == ''
