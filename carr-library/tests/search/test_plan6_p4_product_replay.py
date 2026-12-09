"""Frozen P4 ordinary-replay arithmetic and failure handling; no neural inference."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

from carr_library import application, semantic, semantic_p4
from carr_library.semantic_cache import model_identity

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import replay_p4_selected_development as replay


def originals():
    return {name: path.read_bytes() for name, path in replay.input_paths().items()}


def test_exact_original_selection_keeps_one_bit_difference_and_all_denominators(monkeypatch):
    monkeypatch.setattr(semantic_p4.P4OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Pure binding constructed a model'))
    projected, expected, policies, delta = replay.frozen_inputs(originals())
    assert len(projected['scopes']) == len(expected) == 384
    assert policies == semantic_p4.admission_policy_catalog()
    assert delta == {'old_admitted': 89, 'new_admitted': 88, 'old_rejected': 295,
                     'new_rejected': 296, 'changed_ordinals': [272]}
    summary = replay.decision_summary(expected)
    assert summary['counts']['overall'] == {
        'positive': 36, 'retained_positive': 36, 'negative': 348,
        'admitted_negative': 52, 'negative_false_positive_rate': 52 / 348}
    assert [summary['counts'][lang]['admitted_negative'] for lang in ('uk', 'en', 'sk')] == [21, 13, 18]
    assert summary['fully_evaluated_queries'] == 24
    assert summary['negative_subgroups'] == {
        'original-negative': {'negative': 192, 'admitted_negative': 28},
        'wrong-edition': {'negative': 156, 'admitted_negative': 24}}
    assert expected[271]['old_p3_predicted_admission'] is True and expected[271]['admitted'] is False
    assert expected[271]['positive'] is False


@pytest.mark.parametrize('which', [
    'fixture', 'p3_predictions', 'p3_selection', 'p3_protocol', 'p4_selection', 'p4_protocol'])
def test_each_frozen_original_is_verified_before_any_model(which, monkeypatch):
    monkeypatch.setattr(semantic_p4.P4OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Changed original reached a model'))
    raw = originals()
    raw[which] += b'\n'
    with pytest.raises(ValueError):
        replay.frozen_inputs(raw)


def test_changed_runtime_declaration_cannot_relabel_selected_predictions():
    raw = originals()
    declaration = json.loads(raw['integration'])
    declaration['admission_profiles']['selected_edition']['profile']['minimum_atomic_coverage'] = .34
    raw['integration'] = json.dumps(declaration).encode()
    with pytest.raises(ValueError, match='integration declaration'):
        replay.frozen_inputs(raw)


def arithmetic_only_receipt():
    """A synthetic receipt tests validation only; it is never execution evidence."""
    raws = originals()
    _, expected, policies, delta = replay.frozen_inputs(raws)
    inventory = replay.source_inventory()
    rows = []
    for prediction in expected:
        admitted = prediction['predicted_admission']
        rows.append(dict(prediction,
            returned_document_ids=[prediction['document_id']] if admitted else [],
            source_verified_hits=int(admitted), search_milliseconds=1.0,
            selected_profile_identity=policies['selected_edition']['identity'],
            edition_id=sha256(('res11-gold-edition\0' + prediction['document_id']).encode()).hexdigest()[:32],
            revision_id='synthetic-arithmetic-only'))
    return {
        'schema': 'res11-p4-selected-product-replay/1', 'status': 'MATCH',
        'source_commit': 'a' * 40, 'candidate_class': replay.CANDIDATE_CLASS,
        'admission_generation': 'p4',
        'master_fixture_sha256': replay.development.FIXTURE_SHA256,
        'selection_sha256': semantic_p4.DEVELOPMENT_SELECTION_SHA256,
        'features_sha256': semantic_p4.DEVELOPMENT_FEATURES_SHA256,
        'protocol_sha256': semantic_p4.DEVELOPMENT_PROTOCOL_SHA256,
        'p3_prediction_sha256': replay.historical.PREDICTION_SHA256,
        'model_manifest': semantic.APPROVED_MANIFEST,
        'model_identity': model_identity(semantic.APPROVED_MANIFEST),
        'model_after_verified': True, 'source_unchanged': True,
        'automatic_retry': False, 'model_instances': 1, 'model_constructor_attempts': 1,
        'rank_observers': 0, 'score_observers': 0, 'extra_rank_calls': 0,
        'diagnostic_overrides': False, 'total_deadline_exceeded': False,
        'elapsed_seconds': 1.0, 'admission_policy_catalog': policies,
        'input_sha256': {name: sha256(raw).hexdigest() for name, raw in raws.items()},
        'source_sha256': inventory, 'source_after_sha256': dict(inventory),
        'versions': {'fastembed': '0.9.1', 'onnxruntime': 'synthetic-only',
                     'tokenizers': 'synthetic-only', 'numpy': 'synthetic-only'},
        'scopes': rows, 'decision': replay.decision_summary(rows), 'p3_comparison': delta}


def test_complete_arithmetic_never_claims_independent_quality(monkeypatch):
    monkeypatch.setattr(semantic_p4.P4OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Receipt validation constructed a model'))
    result = replay.bind_product_replay(arithmetic_only_receipt(), ROOT, 'a' * 40)
    assert result['status'] == 'MATCH'
    assert result['scope'] == 'DEVELOPMENT_REPLAY_NOT_INDEPENDENT_QUALITY'
    assert result['decision']['counts']['overall']['admitted_negative'] == 52
    assert result['p3_comparison']['changed_ordinals'] == [272]


@pytest.mark.parametrize('change', [
    'missing', 'duplicate', 'incomplete', 'foreign-result', 'false-positive-bit',
    'fake-prediction', 'old-p3-bit', 'query-denominator', 'profile', 'candidate-class',
    'generation', 'different-source', 'source-after', 'observer', 'score-observer',
    'retry', 'constructor-count', 'boolean-count', 'nan-time', 'late',
    'prediction-hash', 'selection-hash', 'protocol', 'p3-comparison', 'versions'])
def test_incomplete_or_relabelled_replay_is_refused(change):
    report = arithmetic_only_receipt()
    if change == 'missing': report['scopes'].pop()
    elif change == 'duplicate': report['scopes'][1] = deepcopy(report['scopes'][0])
    elif change == 'incomplete': report['scopes'][0]['status'] = 'INCOMPLETE'
    elif change == 'foreign-result':
        row = next(row for row in report['scopes'] if row['admitted'])
        row['returned_document_ids'] = ['another-edition']
    elif change in ('false-positive-bit', 'fake-prediction'):
        row = report['scopes'][271]
        row.update(admitted=True, returned_document_ids=[row['document_id']], source_verified_hits=1)
        if change == 'fake-prediction': row['predicted_admission'] = True
        report['decision'] = replay.decision_summary(report['scopes'])
        report['p3_comparison'] = replay.comparison(report['scopes'])
    elif change == 'old-p3-bit': report['scopes'][271]['old_p3_predicted_admission'] = False
    elif change == 'query-denominator':
        report['decision']['query_negative_subgroups']['overall']['original-negative']['queries'] = 13
    elif change == 'profile': report['scopes'][0]['selected_profile_identity'] = '0' * 64
    elif change == 'candidate-class': report['candidate_class'] = 'carr_library.semantic.OfflineSemanticRanker'
    elif change == 'generation': report['admission_generation'] = 'p3'
    elif change == 'different-source': report['source_commit'] = 'b' * 40
    elif change == 'source-after': report['source_after_sha256'] = {}
    elif change == 'observer': report['rank_observers'] = 1
    elif change == 'score-observer': report['score_observers'] = 1
    elif change == 'retry': report['automatic_retry'] = True
    elif change == 'constructor-count': report['model_constructor_attempts'] = 2
    elif change == 'boolean-count': report['model_instances'] = True
    elif change == 'nan-time': report['elapsed_seconds'] = float('nan')
    elif change == 'late': report['elapsed_seconds'] = replay.TOTAL_SECONDS
    elif change == 'prediction-hash': report['p3_prediction_sha256'] = '0' * 64
    elif change == 'selection-hash': report['selection_sha256'] = '0' * 64
    elif change == 'protocol': report['protocol_sha256'] = '0' * 64
    elif change == 'p3-comparison': report['p3_comparison']['changed_ordinals'] = []
    else: del report['versions']['numpy']
    with pytest.raises(ValueError):
        replay.bind_product_replay(report, ROOT, 'a' * 40)


def test_incomplete_scope_never_becomes_a_synthetic_true_negative():
    report = arithmetic_only_receipt()
    report['scopes'][-1] = {**report['scopes'][-1], 'status': 'INCOMPLETE'}
    assert replay.comparison(report['scopes']) is None
    summary = replay.decision_summary(report['scopes'])
    assert summary['complete_scopes'] == 383
    assert summary['fully_evaluated_queries'] == 23


@pytest.mark.parametrize('late_phase,first_error', [
    ('model-verification', False), ('final-binding', False), ('final-checkpoint', False),
    ('model-verification', True)])
def test_first_failure_and_late_cleanup_never_become_match_or_trigger_retry(monkeypatch, late_phase, first_error):
    """Controlled app orchestration only; no real embedding or quality result."""
    raws = originals()
    projected, expected, policies, delta = replay.frozen_inputs(raws)
    clock, constructors, searches, verified, checkpoints = [0.], [], [], [], []
    inventory = {'src/carr_library/semantic_p4.py': 'c' * 64}
    fake_preflight = {'source_sha256': inventory,
                     'input_sha256': {name: sha256(raw).hexdigest() for name, raw in raws.items()}}
    monkeypatch.setattr(replay, 'preflight', lambda source: fake_preflight)
    monkeypatch.setattr(replay, 'source_inventory', lambda *args: dict(inventory))
    monkeypatch.setattr(replay, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(replay.importlib.metadata, 'version',
                        lambda package: '0.9.1' if package == 'fastembed' else 'controlled-source-test')

    def initialize(self, directory, manifest=None):
        constructors.append(directory)
        self.minimum_similarity, self.minimum_query_similarity, self.minimum_concept_coverage = .25, .435, .30

    monkeypatch.setattr(semantic_p4.P4OfflineSemanticRanker, '__init__', initialize)

    class Application:
        def __init__(self, path, *, semantic_ranker):
            assert type(semantic_ranker) is semantic_p4.P4OfflineSemanticRanker

        def create_workspace(self, name):
            return 'controlled-workspace'

        def add_text(self, workspace, identity, original, *, work_id, edition_id):
            return {'edition': edition_id, 'id': 'revision-' + edition_id,
                    'asset': sha256(original.encode()).hexdigest()}

        def search(self, workspace, query, **options):
            index = len(searches)
            scope = projected['scopes'][index]
            edition = sha256(('res11-gold-edition\0' + scope['document_id']).encode()).hexdigest()[:32]
            assert options['edition_id'] == edition and options['mode'] == 'semantic'
            assert 0 < options['timeout'] <= replay.SCOPE_SECONDS
            searches.append(edition)
            if first_error:
                raise ValueError('original first scope failure')
            return [edition] if expected[index]['predicted_admission'] else []

    def source_check(app, workspace, docs, by_edition, revisions, selected, hits):
        assert selected == searches[-1] and selected in revisions
        return {'returned_document_ids': [by_edition[selected]] if hits else [],
                'source_verified_hits': int(bool(hits))}

    def verify_model(path):
        verified.append(path)
        if late_phase == 'model-verification':
            clock[0] = replay.TOTAL_SECONDS + 1

    original_binding = replay.bind_product_replay

    def bind(*args):
        result = original_binding(*args)
        if late_phase == 'final-binding':
            clock[0] = replay.TOTAL_SECONDS + 1
        return result

    def checkpoint(report):
        checkpoints.append((report['status'], len(report['scopes'])))
        if late_phase == 'final-checkpoint' and report['status'] == 'MATCH':
            clock[0] = replay.TOTAL_SECONDS + 1

    monkeypatch.setattr(application, 'LibraryApp', Application)
    monkeypatch.setattr(replay.development, '_hits', source_check)
    monkeypatch.setattr(semantic, 'verify_model_bundle', verify_model)
    monkeypatch.setattr(replay, 'bind_product_replay', bind)
    report = replay.replay(Path('no-model'), expected_source='a' * 40, checkpoint=checkpoint)
    assert constructors == verified == [Path('no-model')]
    assert report['model_constructor_attempts'] == report['model_instances'] == 1
    assert report['status'] == 'FAIL' and report['total_deadline_exceeded'] is True
    assert report['elapsed_seconds'] == replay.TOTAL_SECONDS + 1
    assert report['model_after_verified'] is True and report['source_unchanged'] is True
    assert checkpoints[0] == ('INCOMPLETE', 0) and checkpoints[-1][0] == 'FAIL'
    if first_error:
        assert report['error'] == {'type': 'ValueError', 'message': 'original first scope failure'}
        assert len(searches) == 1 and report['scopes'][0]['status'] == 'INCOMPLETE'
        assert report['p3_comparison'] is None
    else:
        assert len(searches) == report['decision']['complete_scopes'] == 384
        assert report['decision']['prediction_mismatches'] == []
        assert report['p3_comparison'] == delta
