"""Frozen P8 ordinary-replay arithmetic and failure handling; no neural inference."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

from carr_library import application, semantic, semantic_p8, semantic_p8_runtime
from types import SimpleNamespace
from tests.search.test_plan6_p8_candidate_receipts import resources
from carr_library.semantic_cache import model_identity

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import replay_p8_selected_development as replay


def originals():
    return {name: path.read_bytes() for name, path in replay.input_paths().items()}


def test_exact_original_selection_keeps_all384_bits_and_historical_differences(monkeypatch):
    monkeypatch.setattr(semantic_p8_runtime.P8OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Pure binding constructed a model'))
    projected, expected, policies, delta = replay.frozen_inputs(originals())
    assert len(projected['scopes']) == len(expected) == 384
    assert policies == semantic_p8_runtime.admission_policy_catalog()
    assert {key:value for key,value in delta.items() if key!='changed_ordinals'} == {
        'old_admitted':89,'new_admitted':75,'old_rejected':295,'new_rejected':309}
    assert delta['changed_ordinals'] == [13, 56, 57, 72, 97, 113, 115, 127, 132, 199, 209, 266, 268, 272, 292, 302, 339, 367]
    summary = replay.decision_summary(expected)
    assert summary['counts']['overall'] == {
        'positive': 36, 'retained_positive': 36, 'negative': 348,
        'admitted_negative': 39, 'negative_false_positive_rate': 39 / 348}
    assert [summary['counts'][lang]['admitted_negative'] for lang in ('uk','en','sk')] == [15, 9, 15]
    assert summary['fully_evaluated_queries'] == 24
    assert summary['negative_subgroups'] == {
        'original-negative': {'negative':192,'admitted_negative':22},
        'wrong-edition': {'negative':156,'admitted_negative':17}}
    assert sum(row['old_p4_predicted_admission'] for row in expected) == 88
    assert sum(row['old_p5_predicted_admission'] for row in expected) == 65
    assert sum(row['old_p6_predicted_admission'] for row in expected) == 75
    assert sum(row['old_p7_predicted_admission'] for row in expected) == 88
    assert replay.comparison(expected, prior='p4')['old_rejected'] == 296
    assert replay.comparison(expected, prior='p5')['old_rejected'] == 319



@pytest.mark.parametrize('which', [
    'fixture', 'p3_predictions', 'p3_selection', 'p3_protocol', 'p4_selection', 'p5_selection', 'p6_selection', 'p7_selection', 'p8_selection', 'p8_protocol'])
def test_each_frozen_original_is_verified_before_any_model(which, monkeypatch):
    monkeypatch.setattr(semantic_p8_runtime.P8OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Changed original reached a model'))
    raw = originals()
    raw[which] += b'\n'
    with pytest.raises(ValueError):
        replay.frozen_inputs(raw)


def test_changed_runtime_declaration_cannot_relabel_selected_predictions():
    raw = originals()
    declaration = json.loads(raw['integration'])
    declaration['admission_profiles']['selected_edition']['profile']['minimum_pair_score'] += 1.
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
        'schema': 'res11-p8-selected-product-replay/1', 'status': 'MATCH',
        'source_commit': 'a' * 40, 'candidate_class': replay.CANDIDATE_CLASS,
        'admission_generation': 'p8',
        'master_fixture_sha256': replay.development.FIXTURE_SHA256,
        'selection_sha256': semantic_p8_runtime.DEVELOPMENT_SELECTION_SHA256,
        'features_sha256': semantic_p8_runtime.DEVELOPMENT_FEATURES_SHA256,
        'protocol_sha256': semantic_p8_runtime.DEVELOPMENT_PROTOCOL_SHA256,
        'p3_prediction_sha256': replay.historical.PREDICTION_SHA256,
        **resources(),
        'model_identity': model_identity(semantic.APPROVED_MANIFEST),
        'model_after_verified': True, 'source_unchanged': True,
        'automatic_retry': False, 'model_instances': 2, 'model_initialization_state':'COMPLETE_TWO_RESOURCES', 'ranker_instances':1, 'ranker_constructor_attempts':1,
        'pair_runtime_released':True, 'quality_acceptance':'NOT_ASSESSED',
        'production_activation':False, 'python_socket_policy':'BLOCKED','native_egress':'NOT_MEASURED',
        'rank_observers': 0, 'score_observers': 0, 'extra_rank_calls': 0,
        'diagnostic_overrides': False, 'total_deadline_exceeded': False,
        'elapsed_seconds': 1.0, 'admission_policy_catalog': policies,
        'input_sha256': {name: sha256(raw).hexdigest() for name, raw in raws.items()},
        'source_sha256': inventory, 'source_after_sha256': dict(inventory),
        'scopes': rows, 'decision': replay.decision_summary(rows), 'p3_comparison': delta,
        'p4_comparison': replay.comparison(rows, prior='p4'),
        'p5_comparison': replay.comparison(rows, prior='p5'),
        'p6_comparison': replay.comparison(rows, prior='p6'),
        'p7_comparison': replay.comparison(rows, prior='p7'),
        **{'expected_' + prior + '_comparison': replay.comparison(rows, prior=prior)
           for prior in ('p3', 'p4', 'p5', 'p6', 'p7')}}


def test_complete_arithmetic_never_claims_independent_quality(monkeypatch):
    monkeypatch.setattr(semantic_p8_runtime.P8OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Receipt validation constructed a model'))
    result = replay.bind_product_replay(arithmetic_only_receipt(), ROOT, 'a' * 40)
    assert result['status'] == 'MATCH'
    assert result['scope'] == 'DEVELOPMENT_REPLAY_NOT_INDEPENDENT_QUALITY'
    assert result['decision']['counts']['overall']['admitted_negative'] == 39
    assert result['p3_comparison']['changed_ordinals'] == [13, 56, 57, 72, 97, 113, 115, 127, 132, 199, 209, 266, 268, 272, 292, 302, 339, 367]


@pytest.mark.parametrize('change', [
    'missing', 'duplicate', 'incomplete', 'foreign-result', 'false-positive-bit',
    'fake-prediction', 'old-p3-bit', 'query-denominator', 'profile', 'candidate-class',
    'generation', 'different-source', 'source-after', 'observer', 'score-observer',
    'retry', 'constructor-count', 'boolean-count', 'nan-time', 'late',
    'prediction-hash', 'selection-hash', 'protocol', 'p3-comparison', 'versions',
    'quality-claim','activation','network-policy','native-claim','pair-released','old-p4-bit',
    'old-p5-bit','old-p7-bit','p4-comparison','p5-comparison','p7-comparison','expected-history'])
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
        changed = not row['admitted']
        row.update(admitted=changed, returned_document_ids=[row['document_id']] if changed else [], source_verified_hits=int(changed))
        if change == 'fake-prediction': row['predicted_admission'] = changed
        report['decision'] = replay.decision_summary(report['scopes'])
        report['p3_comparison'] = replay.comparison(report['scopes'])
    elif change == 'old-p3-bit': report['scopes'][271]['old_p3_predicted_admission'] = not report['scopes'][271]['old_p3_predicted_admission']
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
    elif change == 'constructor-count': report['ranker_constructor_attempts'] = 2
    elif change == 'boolean-count': report['model_instances'] = True
    elif change == 'nan-time': report['elapsed_seconds'] = float('nan')
    elif change == 'late': report['elapsed_seconds'] = replay.TOTAL_SECONDS
    elif change == 'prediction-hash': report['p3_prediction_sha256'] = '0' * 64
    elif change == 'selection-hash': report['selection_sha256'] = '0' * 64
    elif change == 'protocol': report['protocol_sha256'] = '0' * 64
    elif change == 'p3-comparison': report['p3_comparison']['old_admitted'] += 1
    elif change=='quality-claim':report['quality_acceptance']='PASS'
    elif change=='activation':report['production_activation']=True
    elif change=='network-policy':report['python_socket_policy']='ALLOWED'
    elif change=='native-claim':report['native_egress']='PASS'
    elif change=='pair-released':report['pair_runtime_released']=False
    elif change=='old-p4-bit':report['scopes'][0]['old_p4_predicted_admission']=not report['scopes'][0]['old_p4_predicted_admission']
    elif change=='old-p5-bit':report['scopes'][0]['old_p5_predicted_admission']=not report['scopes'][0]['old_p5_predicted_admission']
    elif change=='old-p7-bit':report['scopes'][0]['old_p7_predicted_admission']=not report['scopes'][0]['old_p7_predicted_admission']
    elif change in ('p4-comparison', 'p5-comparison', 'p7-comparison'):report[change.replace('-', '_')]['old_admitted'] += 1
    elif change=='expected-history':report['expected_p5_comparison']['old_admitted'] += 1
    else: del report['versions']['numpy']
    with pytest.raises(ValueError):
        replay.bind_product_replay(report, ROOT, 'a' * 40)


def test_incomplete_scope_never_becomes_a_synthetic_true_negative():
    report = arithmetic_only_receipt()
    report['scopes'][-1] = {**report['scopes'][-1], 'status': 'INCOMPLETE'}
    assert all(replay.comparison(report['scopes'], prior=prior) is None for prior in ('p3', 'p4', 'p5', 'p6', 'p7'))
    summary = replay.decision_summary(report['scopes'])
    assert summary['complete_scopes'] == 383
    assert summary['fully_evaluated_queries'] == 23


@pytest.mark.parametrize('late_phase,first_error', [
    ('model-verification', False), ('final-binding', False), ('final-checkpoint', False),
    ('model-verification', True)])
def test_first_failure_and_late_cleanup_never_become_match_or_trigger_retry(monkeypatch, tmp_path, late_phase, first_error):
    """Controlled app orchestration only; no real embedding or quality result."""
    raws = originals()
    projected, expected, policies, delta = replay.frozen_inputs(raws)
    clock, constructors, searches, verified, checkpoints = [0.], [], [], [], []
    inventory = {'src/carr_library/semantic_p8_runtime.py': 'c' * 64}
    fake_preflight = {'source_sha256': inventory,
                     'input_sha256': {name: sha256(raw).hexdigest() for name, raw in raws.items()}}
    monkeypatch.setattr(replay, 'preflight', lambda source: fake_preflight)
    monkeypatch.setattr(replay, 'source_inventory', lambda *args: dict(inventory))
    monkeypatch.setattr(replay, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(replay.importlib.metadata, 'version',
                        lambda package: resources()['versions'][package])

    def initialize(self, directory, *, pair_model_dir):
        constructors.append(directory)
        self.minimum_similarity, self.minimum_query_similarity, self.minimum_concept_coverage = .25, .435, None
        self.directory=tmp_path / 'whole-query'
        self.pair_scorer=SimpleNamespace(directory=tmp_path / 'joint-pair',graph_contract=semantic_p8_runtime.pair_graph_contract(),close=lambda:None)

    monkeypatch.setattr(semantic_p8_runtime.P8OfflineSemanticRanker, '__init__', initialize)

    class Application:
        def __init__(self, path, *, semantic_ranker):
            assert type(semantic_ranker) is semantic_p8_runtime.P8OfflineSemanticRanker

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
    monkeypatch.setattr(semantic_p8, 'verify_bundle', lambda path: None)
    monkeypatch.setattr(replay, 'bind_product_replay', bind)
    report = replay.replay(Path('no-model'), pair_model_dir=Path('no-pair'), expected_source='a' * 40, checkpoint=checkpoint)
    assert constructors == verified == [Path('no-model')]
    assert report['ranker_constructor_attempts'] == report['ranker_instances'] == 1
    assert report['model_instances']==2 and report['pair_runtime_released'] is True
    assert report['pair_model_after_verified'] is True
    assert report['status'] == 'FAIL' and report['total_deadline_exceeded'] is True
    assert report['elapsed_seconds'] == replay.TOTAL_SECONDS + 1
    assert report['model_after_verified'] is True and report['source_unchanged'] is True
    assert checkpoints[0] == ('INCOMPLETE', 384) and checkpoints[-1][0] == 'FAIL'
    if first_error:
        assert report['error'] == {'type': 'ValueError', 'message': 'original first scope failure'}
        assert len(searches) == 1 and len(report['scopes'])==384 and report['scopes'][0]['status'] == 'INCOMPLETE'
        assert all(row['status']=='NOT_RUN' for row in report['scopes'][1:])
        assert report['p3_comparison'] is None
    else:
        assert len(searches) == report['decision']['complete_scopes'] == 384
        assert report['decision']['prediction_mismatches'] == []
        assert report['p3_comparison'] == delta


def test_partial_constructor_failure_records_unknown_resource_count_and_all384_unrun_slots(monkeypatch):
    raws=originals()
    inventory={'src/carr_library/semantic_p8_runtime.py':'c'*64}
    monkeypatch.setattr(replay,'preflight',lambda source:{
        'source_sha256':inventory,'input_sha256':{name:sha256(raw).hexdigest() for name,raw in raws.items()}})
    monkeypatch.setattr(replay,'source_inventory',lambda *a:dict(inventory))
    attempts=[]
    def partial_constructor(self,directory,*,pair_model_dir):
        attempts.append('first inert resource completed')
        raise ValueError('second resource constructor failed')
    monkeypatch.setattr(semantic_p8_runtime.P8OfflineSemanticRanker,'__init__',partial_constructor)
    monkeypatch.setattr(application,'LibraryApp',lambda *a,**k:pytest.fail('Partial constructor reached product'))
    result=replay.replay(Path('no-model'),pair_model_dir=Path('no-pair'),expected_source='a'*40)
    assert attempts==['first inert resource completed']
    assert result['status']=='FAIL' and result['model_instances'] is None
    assert result['model_initialization_state']=='UNKNOWN_PARTIAL'
    assert result['ranker_instances']==0 and result['ranker_constructor_attempts']==1
    assert len(result['scopes'])==384 and all(row['status']=='NOT_RUN' for row in result['scopes'])
    assert result['decision']['complete_scopes']==0 and result['p3_comparison'] is None
    assert result['error']=={'type':'ValueError','message':'second resource constructor failed'}
    assert result['source_unchanged'] is True


def complete_parity_failure():
    report = arithmetic_only_receipt()
    row = report['scopes'][154]
    assert row['positive'] is True and row['predicted_admission'] is True
    row.update(admitted=False, returned_document_ids=[], source_verified_hits=0)
    report['decision'] = replay.decision_summary(report['scopes'])
    for prior in ('p3', 'p4', 'p5', 'p6', 'p7'):
        report[prior + '_comparison'] = replay.comparison(report['scopes'], prior=prior)
    report['status'] = 'FAIL'
    return report


def test_complete_parity_only_failure_permits_diagnostics_but_never_acceptance(monkeypatch):
    monkeypatch.setattr(semantic_p8_runtime.P8OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Continuation constructed a model'))
    report = complete_parity_failure()
    before = deepcopy(report)
    bound = replay.bind_completed_replay(report, ROOT, 'a' * 40)
    assert bound['status'] == 'FAIL_PREDICTION_PARITY_ONLY'
    assert bound['decision']['prediction_mismatches'] == [155]
    decision = replay.continuation_decision(report, ROOT, 'a' * 40, 2)
    assert decision['status'] == 'DIAGNOSTIC_CONTINUATION_PARITY_FAIL'
    assert decision['replay_status'] == 'FAIL' and decision['original_process_exit_code'] == 2
    assert decision['qualification_must_fail'] is True
    assert decision['required_primary_reports'] == 21 and decision['required_quality_scopes'] == 15
    assert decision['production_activation'] is False
    with pytest.raises(ValueError, match='disagrees'):
        replay.bind_product_replay(report, ROOT, 'a' * 40)
    assert report == before


def test_complete_match_continuation_preserves_exact_zero_exit():
    report = arithmetic_only_receipt()
    result = replay.continuation_decision(report, ROOT, 'a' * 40, 0)
    assert result['status'] == 'COMPLETE_REPLAY_MATCH'
    assert result['qualification_must_fail'] is False and result['replay_status'] == 'MATCH'
    with pytest.raises(ValueError, match='exit code'):
        replay.continuation_decision(report, ROOT, 'a' * 40, 2)


@pytest.mark.parametrize('mutation', [
    'missing-scope', 'incomplete-scope', 'foreign-result', 'forged-prediction',
    'changed-selection', 'changed-source', 'changed-source-after',
    'changed-resource', 'unsealed-resource', 'changed-runtime', 'unreleased-runtime',
    'first-error', 'cleanup-error', 'deadline-error', 'too-late', 'nonfinite-time',
    'forged-summary', 'forged-history', 'status-match', 'no-real-mismatch',
    'wrong-exit', 'boolean-exit', 'other-exit'])
def test_continuation_refuses_every_non_parity_failure(mutation):
    report = complete_parity_failure()
    exit_code = 2
    if mutation == 'missing-scope': report['scopes'].pop()
    elif mutation == 'incomplete-scope': report['scopes'][0]['status'] = 'INCOMPLETE'
    elif mutation == 'foreign-result': report['scopes'][0]['returned_document_ids'] = ['foreign']
    elif mutation == 'forged-prediction': report['scopes'][154]['predicted_admission'] = False
    elif mutation == 'changed-selection': report['selection_sha256'] = '0' * 64
    elif mutation == 'changed-source': report['source_commit'] = 'b' * 40
    elif mutation == 'changed-source-after': report['source_after_sha256'] = {}
    elif mutation == 'changed-resource': report['pair_model_identity'] = '0' * 64
    elif mutation == 'unsealed-resource': report['pair_model_after_verified'] = False
    elif mutation == 'changed-runtime': report['versions']['onnxruntime'] = 'different'
    elif mutation == 'unreleased-runtime': report['pair_runtime_released'] = False
    elif mutation == 'first-error': report['error'] = {'type': 'ValueError', 'message': 'first'}
    elif mutation == 'cleanup-error': report['pair_cleanup_error'] = {'type': 'ValueError', 'message': 'cleanup'}
    elif mutation == 'deadline-error': report['deadline_error'] = {'type': 'TimeoutError', 'message': 'late'}
    elif mutation == 'too-late': report['elapsed_seconds'] = replay.TOTAL_SECONDS
    elif mutation == 'nonfinite-time': report['elapsed_seconds'] = float('nan')
    elif mutation == 'forged-summary': report['decision']['prediction_mismatches'] = [156]
    elif mutation == 'forged-history': report['p6_comparison']['old_admitted'] += 1
    elif mutation == 'status-match': report['status'] = 'MATCH'
    elif mutation == 'no-real-mismatch':
        report = arithmetic_only_receipt()
        report['status'] = 'FAIL'
    elif mutation == 'wrong-exit': exit_code = 0
    elif mutation == 'boolean-exit': exit_code = True
    else: exit_code = 1
    with pytest.raises(ValueError):
        replay.continuation_decision(report, ROOT, 'a' * 40, exit_code)


@pytest.mark.parametrize('mutation', [
    'interval', 'lower-witness', 'raw-mask', 'product-mask', 'equality', 'exposed', 'epsilon'])
def test_first_midpoint_declaration_cannot_relabel_any_frozen_mask(monkeypatch, mutation):
    raws = originals()
    selected = json.loads(raws['p8_selection'])
    if mutation == 'interval': selected['interval']['midpoint'] += 1.0
    elif mutation == 'lower-witness': selected['lower_witness_ordinals'] = []
    elif mutation == 'raw-mask': selected['midpoint_raw_predictions'][0] = not selected['midpoint_raw_predictions'][0]
    elif mutation == 'product-mask': selected['midpoint_predictions'][0] = not selected['midpoint_predictions'][0]
    elif mutation == 'equality': selected['exact_mask_equality'] = False
    elif mutation == 'exposed': selected['exposed_scores_used'] = True
    else: selected['epsilon'] = 0.000001
    changed = json.dumps(selected).encode()
    raws['p8_selection'] = changed
    monkeypatch.setattr(semantic_p8_runtime, 'DEVELOPMENT_SELECTION_SHA256', sha256(changed).hexdigest())
    monkeypatch.setattr(semantic_p8_runtime.P8OfflineSemanticRanker, '__init__',
                        lambda *a, **k: pytest.fail('Metadata mutation constructed a model'))
    with pytest.raises(ValueError, match='first development selection|first midpoint'):
        replay.frozen_inputs(raws)
