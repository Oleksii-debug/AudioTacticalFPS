"""Real source-search scope and metric denominators, with no neural quality claim."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_retrieval as evaluation
import retrieval_quality_contract as contract
from verify_retrieval_receipt import verify, verify_coverage_profile
from carr_library.search import semantic_coverage


def test_work_grouping_never_reaches_beyond_the_displayed_cutoff():
    works = {'a': 'one', 'b': 'one', 'c': 'two'}
    row = contract.metrics(['a', 'b', 'c'], {'c'}, works, 2)
    assert row['work_recall_at_k'] == 0
    assert row['work_mrr_at_k'] == 0
    assert row['returned_hit_precision_at_k'] == 0
    assert row['returned_hit_precision_all'] == pytest.approx(1 / 3)


def test_work_mrr_uses_actual_row_not_compressed_work_rank():
    row = contract.metrics(['a', 'b', 'c'], {'c'}, {'a': 'one', 'b': 'one', 'c': 'two'}, 3)
    assert row['work_mrr_at_k'] == pytest.approx(1 / 3)


def test_duplicate_windows_cannot_promote_the_sixth_row_into_top_five():
    row = contract.metrics(['a', 'a', 'a', 'a', 'a', 'b'], {'b'},
                           {'a': 'other', 'b': 'relevant'}, 5)
    assert row['displayed_row_count'] == 5
    assert row['displayed_edition_count'] == 1
    assert row['displayed_work_count'] == 1
    assert row['work_recall_at_k'] == 0
    assert row['work_mrr_at_k'] == 0
    assert row['returned_hit_precision_at_k'] == 0
    assert row['returned_hit_precision_all'] == .5
    # The historical edition scorer remains unchanged and is reported apart.
    assert evaluation.score(['a', 'a', 'a', 'a', 'a', 'b'], {'b'}, 5)['recall'] == 1


def test_duplicate_windows_keep_the_actual_visible_work_rank():
    row = contract.metrics(['a', 'a', 'b'], {'b'},
                           {'a': 'other', 'b': 'relevant'}, 5)
    assert row['displayed_row_count'] == 3
    assert row['displayed_edition_count'] == 2
    assert row['work_recall_at_k'] == 1
    assert row['work_mrr_at_k'] == pytest.approx(1 / 3)
    assert row['returned_hit_precision_at_k'] == .5
    assert row['first_row_relevant_work'] is False


def test_original_precision_ceiling_and_actual_returned_precision_are_distinct():
    row = contract.metrics(['a'], {'a'}, {'a': 'work'}, 5)
    assert row['edition_precision_ceiling_at_k'] == .2
    assert row['returned_hit_precision_at_k'] == 1
    assert evaluation.score(['a'], {'a'}, 5)['precision'] == .2


def test_duplicate_windows_do_not_inflate_any_denominator():
    row = contract.metrics(['a', 'a', 'b'], {'a'}, {'a': 'work', 'b': 'other'}, 5)
    assert row['returned_edition_count'] == 2
    assert row['displayed_edition_count'] == 2
    assert row['returned_hit_precision_at_k'] == .5
    assert row['returned_work_precision_at_k'] == .5


def test_empty_positive_and_true_negative_remain_distinct():
    works = {'a': 'work'}
    positive = contract.metrics([], {'a'}, works, 5)
    negative = contract.metrics([], set(), works, 5)
    assert positive['returned_hit_precision_at_k'] == 0
    assert positive['returned_work_precision_at_k'] == 0
    assert positive['work_recall_at_k'] == 0
    assert negative['returned_hit_precision_at_k'] is None
    assert negative['returned_work_precision_at_k'] is None
    assert negative['work_recall_at_k'] is None
    assert contract.aggregate([positive, negative])['returned_hit_precision_at_k'] == 0
    assert contract.aggregate([negative])['returned_hit_precision_at_k'] is None


def fixture_and_selections():
    raw = json.dumps({
        'schema': 'carr-retrieval-gold/2',
        'documents': [
            {'id': 'first', 'text': 'Archive notes for the earlier edition.', 'work': 'history', 'edition': '1901'},
            {'id': 'later', 'text': 'Archive notes for the later edition.', 'work': 'history', 'edition': '1901'},
            {'id': 'other', 'text': 'A botanical handbook describes ferns.', 'work': 'botany', 'edition': None},
        ],
        'queries': [
            {'language': 'en', 'text': 'archive', 'relevant': ['first']},
            {'language': 'en', 'text': 'galaxies', 'relevant': []},
            {'language': 'en', 'text': 'notes', 'relevant': ['later']},
        ],
    }).encode('utf-8')
    selections = json.dumps({'schema': 'carr-retrieval-selection/1',
                             'fixture_sha256': sha256(raw).hexdigest(),
                             'selected_editions': ['first', 'first', 'later']}).encode('utf-8')
    return raw, selections


def test_actual_scoped_search_keeps_equal_printed_edition_labels_separate():
    raw, selections = fixture_and_selections()
    report = evaluation.evaluate(raw, None, 5, thematic_only=True, selection_raw=selections)
    assert report['selected_edition_ordinals'] == [1, 1, 2]
    rows = report['modes']['thematic']['cases']
    assert [row['returned_document_ordinals'] for row in rows] == [[1], [], [2]]
    assert [row['precision'] for row in rows] == [.2, None, .2]
    before = deepcopy(report)
    result = contract.audit(raw, report, label_intent='topic', selection_raw=selections)
    assert report == before
    assert result['legacy_edition_metrics']['thematic'] == report['modes']['thematic']['overall']
    assert result['modes']['thematic']['selected_edition']['scope_violations'] == 0
    assert result['modes']['thematic']['overall']['work_recall_at_k'] == 1
    assert result['modes']['thematic']['overall']['returned_hit_precision_at_k'] == 1
    assert result['qualification'] == 'NOT_DECIDED'
    assert result['model_execution'] == 'NOT_REVERIFIED'


@pytest.mark.parametrize('change', ['foreign', 'bool', 'wrong_hash', 'wrong_count', 'gold_outside_scope'])
def test_bad_selection_rejected_before_runtime(monkeypatch, change):
    raw, selected = fixture_and_selections()
    data = json.loads(selected)
    if change == 'foreign':
        data['selected_editions'][0] = 'foreign'
    elif change == 'bool':
        data['selected_editions'][0] = True
    elif change == 'wrong_hash':
        data['fixture_sha256'] = '0' * 64
    elif change == 'wrong_count':
        data['selected_editions'].pop()
    else:
        data['selected_editions'][0] = 'later'
    from carr_library import semantic
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker', lambda *_: pytest.fail('must not load'))
    with pytest.raises(ValueError):
        evaluation.evaluate(raw, 'unused', 5, selection_raw=json.dumps(data).encode('utf-8'))


def test_scope_receipt_cannot_be_audited_without_its_bound_sidecar():
    raw, selections = fixture_and_selections()
    report = evaluation.evaluate(raw, None, 5, thematic_only=True, selection_raw=selections)
    with pytest.raises(ValueError, match='requires its exact selection'):
        verify(raw, report)
    with pytest.raises(ValueError, match='escaped the selected edition'):
        report['modes']['thematic']['cases'][0]['returned_document_ordinals'] = [2]
        verify(raw, report, selection_raw=selections)


def test_scoped_report_cannot_lie_about_selected_identity():
    raw, selections = fixture_and_selections()
    report = evaluation.evaluate(raw, None, 5, thematic_only=True, selection_raw=selections)
    report['selected_edition_ordinals'][0] = 2
    with pytest.raises(ValueError, match='Selection receipt identity'):
        verify(raw, report, selection_raw=selections)


def test_unscoped_legacy_report_shape_and_default_are_preserved():
    raw, _ = fixture_and_selections()
    report = evaluation.evaluate(raw, None, 5, thematic_only=True)
    assert not {'selection_sha256', 'selected_edition_ordinals'}.intersection(report)
    assert 'minimum_query_similarity' not in report['runtime_profile']
    verify(raw, report)
    assert len(report['modes']['thematic']['cases'][0]['returned_document_ordinals']) == 2


def test_coverage_receipt_binds_floor_protocol_and_both_module_hashes():
    report = {'semantic_status': 'EXECUTED', 'runtime_profile': {
        'minimum_concept_coverage': .3,
        'concept_coverage_protocol': semantic_coverage.protocol(),
        'diagnostic_concept_coverage_override': False},
        'module_sha256': {name: '0' * 64 for name in (
            'carr_library.search.semantic_coverage', 'carr_library.search.question_terms')}}
    assert verify_coverage_profile(report)
    report['runtime_profile']['concept_coverage_protocol']['max_candidate_windows'] = 5
    with pytest.raises(ValueError, match='protocol mismatch'):
        verify_coverage_profile(report)
    report['runtime_profile']['concept_coverage_protocol'] = semantic_coverage.protocol()
    del report['module_sha256']['carr_library.search.semantic_coverage']
    with pytest.raises(ValueError, match='module identity'):
        verify_coverage_profile(report)


def test_earlier_query_floor_receipt_is_not_a_coverage_receipt():
    report = {'runtime_profile': {'minimum_query_similarity': .4}, 'semantic_status': 'EXECUTED'}
    assert verify_coverage_profile(report) is False
    report['runtime_profile']['minimum_concept_coverage'] = .3
    with pytest.raises(ValueError, match='Incomplete'):
        verify_coverage_profile(report)
