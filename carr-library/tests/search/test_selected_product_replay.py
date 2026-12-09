"""Frozen replay inputs and independent arithmetic; no neural inference."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

import pytest
from carr_library import semantic

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import replay_selected_query_development as replay


def originals():
    base = replay.P3_BASE
    return (replay.development.FIXTURE.read_bytes(), (base / 'predictions.json').read_bytes(),
            (base / 'selection.json').read_bytes(), (base / 'protocol-before-selection.json').read_bytes())


def test_original_p3_predictions_and_frozen_choice_bind_without_a_model(monkeypatch):
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker',
                        lambda *a, **k: pytest.fail('input audit cannot construct a model'))
    projected, predictions, policies = replay.frozen_inputs(*originals())
    assert len(projected['scopes']) == len(predictions['cases']) == 384
    assert policies == semantic.admission_policy_catalog()
    assert replay.CANONICAL_SOURCE == 'cfd7ec2d64abf63e508727089af7eb311382205b'
    assert sum(row['admitted'] for row in predictions['cases']) == 89


@pytest.mark.parametrize('which', [0, 1, 2, 3])
def test_any_changed_first_input_is_refused_before_execution(monkeypatch, which):
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker',
                        lambda *a, **k: pytest.fail('refuse before a model'))
    raw = list(originals())
    raw[which] += b'\n'
    with pytest.raises(ValueError):
        replay.frozen_inputs(*raw)


def test_complete_frozen_prediction_reports_real_negative_denominators():
    projected, predictions, _ = replay.frozen_inputs(*originals())
    rows = []
    for scope, prediction in zip(projected['scopes'], predictions['cases']):
        admitted = prediction['admitted']
        rows.append(dict(scope, status='COMPLETE', admitted=admitted, predicted_admission=admitted))
    result = replay.decision_summary(rows)
    assert result['complete_scopes'] == 384 and result['prediction_mismatches'] == []
    assert result['counts']['overall'] == {
        'positive': 36, 'retained_positive': 36, 'negative': 348, 'admitted_negative': 53,
        'negative_false_positive_rate': 53 / 348}
    assert result['negative_subgroups'] == {
        'original-negative': {'negative': 192, 'admitted_negative': 29},
        'wrong-edition': {'negative': 156, 'admitted_negative': 24}}
    assert [result['counts'][lang]['admitted_negative'] for lang in ('uk', 'en', 'sk')] == [21, 14, 18]
    assert result['fully_evaluated_queries'] == 24
    assert result['query_negative_subgroups']['overall'] == {
        'original-negative': {'queries': 12, 'queries_with_any_admission': 9, 'false_positive_rate': 9 / 12},
        'wrong-edition': {'queries': 12, 'queries_with_any_admission': 11, 'false_positive_rate': 11 / 12}}
    assert not {'status', 'qualification', 'independent_quality'}.intersection(result)


def test_partial_results_never_become_complete_or_synthetic_true_negatives():
    rows = [dict(ordinal=1, status='COMPLETE', positive=True, admitted=False,
                 predicted_admission=True, subgroup='positive', language='uk'),
            dict(ordinal=2, status='INCOMPLETE', positive=False,
                 predicted_admission=False, subgroup='original-negative', language='en')]
    result = replay.decision_summary(rows)
    assert result['complete_scopes'] == 1 and result['prediction_mismatches'] == [1]
    assert result['counts']['overall']['negative'] == 0
    assert result['counts']['overall']['negative_false_positive_rate'] is None
    assert result['fully_evaluated_queries'] == 0
    assert result['query_negative_subgroups']['overall']['original-negative'] == {
        'queries': 0, 'queries_with_any_admission': 0, 'false_positive_rate': None}
    assert rows[1]['status'] == 'INCOMPLETE' and 'admitted' not in rows[1]


def test_changed_runtime_policy_cannot_relabel_the_frozen_prediction(monkeypatch):
    changed = deepcopy(semantic.admission_policy_catalog())
    changed['selected_edition']['profile']['minimum_query_similarity'] = .435
    monkeypatch.setattr(semantic, 'admission_policy_catalog', lambda: changed)
    with pytest.raises(ValueError, match='Committed selected runtime differs'):
        replay.frozen_inputs(*originals())


@pytest.mark.parametrize('first_error', [False, True])
@pytest.mark.parametrize('successor_mode', [False, True])
def test_final_verification_deadline_preserves_results_cleanup_and_first_failure(monkeypatch, first_error, successor_mode):
    """A controlled clock/runtime exercises orchestration, never model quality."""
    from carr_library import application
    projected, predictions, _ = replay.frozen_inputs(*originals())
    clock = [0.]
    calls, verified, inventories, checkpoints = [], [], [], []
    ranker = object.__new__(semantic.OfflineSemanticRanker)
    ranker.minimum_similarity, ranker.minimum_query_similarity = .25, .435
    ranker.minimum_concept_coverage = .30
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker', lambda *args: ranker)
    monkeypatch.setattr(replay, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(replay.importlib.metadata, 'version', lambda package: 'controlled-source-test')

    def inventory(paths):
        inventories.append(tuple(paths))
        return {'src/carr_library/semantic.py': 'a' * 64}

    monkeypatch.setattr(replay, 'source_inventory', inventory)
    monkeypatch.setattr(replay, 'require_committed', lambda inventory, source: None)

    class Application:
        def __init__(self, path, *, semantic_ranker):
            assert semantic_ranker is ranker

        def create_workspace(self, name):
            return 'controlled-workspace'

        def add_text(self, workspace, identity, original, *, work_id, edition_id):
            return {'edition': edition_id, 'id': 'revision-' + edition_id,
                    'asset': sha256(original.encode()).hexdigest()}

        def search(self, workspace, query, **options):
            index = len(calls)
            scope = projected['scopes'][index]
            expected = sha256(('res11-gold-edition\0' + scope['document_id']).encode()).hexdigest()[:32]
            assert options['edition_id'] == expected and options['mode'] == 'semantic'
            assert 0 < options['timeout'] <= replay.SCOPE_SECONDS
            calls.append(expected)
            if first_error:
                raise ValueError('the original scope failure')
            return [expected] if predictions['cases'][index]['admitted'] else []

    def original_source_check(app, workspace, docs, by_edition, revisions, selected, hits):
        assert selected == calls[-1] and selected in revisions
        return {'returned_document_ids': [by_edition[selected]] if hits else []}

    def verify_model(path):
        verified.append(path)
        # All search/source work has finished; final mandatory verification
        # alone crosses the total deadline. It must not leave a MATCH receipt.
        clock[0] = replay.TOTAL_SECONDS + 1

    monkeypatch.setattr(application, 'LibraryApp', Application)
    monkeypatch.setattr(replay.development, '_hits', original_source_check)
    monkeypatch.setattr(semantic, 'verify_model_bundle', verify_model)
    options = {}
    if successor_mode:
        import retrieval_successor_protocol as successor
        record = successor.load_protocol((ROOT / successor.PROTOCOL_PATH).read_bytes())
        monkeypatch.setattr(successor, 'bind_runtime', lambda *args: {'synthetic_binding': True})
        options['successor_protocol'] = record
    report = replay.replay(*originals(), Path('no-model'), expected_source='f' * 40,
        input_paths=(), checkpoint=lambda value: checkpoints.append((value['status'], len(value['scopes']))),
        **options)
    assert report['status'] == 'FAIL' and report['elapsed_seconds'] == replay.TOTAL_SECONDS + 1
    assert report['total_deadline_exceeded'] is True
    assert verified == [Path('no-model')] and len(inventories) == 2
    assert report['model_after_verified'] is True and report['source_unchanged'] is True
    assert checkpoints[0] == ('INCOMPLETE', 0) and checkpoints[-1][0] == 'FAIL'
    if first_error:
        assert report['error'] == {'type': 'ValueError', 'message': 'the original scope failure'}
        assert len(report['scopes']) == 1 and report['scopes'][0]['status'] == 'INCOMPLETE'
    else:
        assert len(calls) == report['decision']['complete_scopes'] == len(report['scopes']) == 384
        assert all(row['status'] == 'COMPLETE' for row in report['scopes'])
        assert report['decision']['prediction_mismatches'] == []
        assert report['error']['type'] == 'TimeoutError'
