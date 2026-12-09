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
    base = ROOT / 'docs/acceptance/res11-selected-development-20261209'
    return (replay.development.FIXTURE.read_bytes(), (base / 'first87-features.json').read_bytes(),
            (base / 'first87-selection.json').read_bytes())


def test_original_first_observations_and_frozen_choice_bind_without_a_model(monkeypatch):
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker',
                        lambda *a, **k: pytest.fail('input audit cannot construct a model'))
    projected, features, policies = replay.frozen_inputs(*originals())
    assert len(projected['scopes']) == len(features['scopes']) == 384
    assert policies == semantic.admission_policy_catalog()
    assert features['source_commit'] == '87db720a2f28e6bc245813608f9ad3bb3e1a7cec'


@pytest.mark.parametrize('which', [0, 1, 2])
def test_any_changed_first_input_is_refused_before_execution(monkeypatch, which):
    monkeypatch.setattr(semantic, 'OfflineSemanticRanker',
                        lambda *a, **k: pytest.fail('refuse before a model'))
    raw = list(originals())
    raw[which] += b'\n'
    with pytest.raises(ValueError):
        replay.frozen_inputs(*raw)


def test_complete_frozen_prediction_reports_real_negative_denominators():
    projected, features, _ = replay.frozen_inputs(*originals())
    rows = []
    for scope, feature in zip(projected['scopes'], features['scopes']):
        admitted = replay.development.predict(feature, .30, .20)[0]
        rows.append(dict(scope, status='COMPLETE', admitted=admitted, predicted_admission=admitted))
    result = replay.decision_summary(rows)
    assert result['complete_scopes'] == 384 and result['prediction_mismatches'] == []
    assert result['counts']['overall'] == {
        'positive': 36, 'retained_positive': 36, 'negative': 348, 'admitted_negative': 46,
        'negative_false_positive_rate': 46 / 348}
    assert result['negative_subgroups'] == {
        'original-negative': {'negative': 192, 'admitted_negative': 24},
        'wrong-edition': {'negative': 156, 'admitted_negative': 22}}
    assert [result['counts'][lang]['admitted_negative'] for lang in ('uk', 'en', 'sk')] == [17, 14, 15]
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
    assert rows[1]['status'] == 'INCOMPLETE' and 'admitted' not in rows[1]


def test_changed_runtime_policy_cannot_relabel_the_frozen_prediction(monkeypatch):
    changed = deepcopy(semantic.admission_policy_catalog())
    changed['selected_edition']['profile']['minimum_query_similarity'] = .435
    monkeypatch.setattr(semantic, 'admission_policy_catalog', lambda: changed)
    with pytest.raises(ValueError, match='Committed selected runtime differs'):
        replay.frozen_inputs(*originals())


@pytest.mark.parametrize('first_error', [False, True])
def test_final_verification_deadline_preserves_results_cleanup_and_first_failure(monkeypatch, first_error):
    """A controlled clock/runtime exercises orchestration, never model quality."""
    from carr_library import application
    projected, features, _ = replay.frozen_inputs(*originals())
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
            return [expected] if replay.development.predict(features['scopes'][index], .30, .20)[0] else []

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
    report = replay.replay(*originals(), Path('no-model'), expected_source='f' * 40,
        input_paths=(), checkpoint=lambda value: checkpoints.append((value['status'], len(value['scopes']))))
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
