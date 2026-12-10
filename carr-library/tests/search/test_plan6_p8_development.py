"""Independent algebra/provenance failures for P8; all new scores are inert."""
import copy
import math
import struct
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import plan6_p8_development as dev

SOURCE = 'e719f0881823f39e42c2c3159e0aa59564d800ad'


def baseline():
    _, _, rows = dev.original_inputs()
    return dict(schema='plan6-p8-preflight/1', status='PASS_PRE_MODEL', source_commit=SOURCE,
        source_sha256={'inert-committed-file': 'a' * 64}, protocol_sha256='b' * 64,
        fixture_sha256=dev.FIXTURE_SHA256, old_features_sha256=dev.OLD_FEATURES_SHA256,
        old_selection_sha256=dev.OLD_SELECTION_SHA256,
        prior_p5_features_sha256=dev.PRIOR_P5_FEATURES_SHA256,
        prior_p5_selection_sha256=dev.PRIOR_P5_SELECTION_SHA256,
        prior_p5_model_identity=dev.PRIOR_P5_MODEL_IDENTITY,
        prior_p6_features_sha256=dev.PRIOR_P6_FEATURES_SHA256,
        prior_p6_selection_sha256=dev.PRIOR_P6_SELECTION_SHA256,
        prior_p6_model_identity=dev.PRIOR_P6_MODEL_IDENTITY,
        prior_p7_features_sha256=dev.PRIOR_P7_FEATURES_SHA256,
        prior_p7_selection_sha256=dev.PRIOR_P7_SELECTION_SHA256,
        prior_p7_model_identity=dev.PRIOR_P7_MODEL_IDENTITY,
        projection_sha256=dev.sha256(dev.canonical(rows)).hexdigest(),
        candidate=dev.candidate.descriptor(), model_manifest=dev.registry.manifest(),
        model_identity=dev.registry.manifest_identity(), model_initializations_attempted=0,
        model_instances=0, production_activation=False, quality_acceptance='NOT_ASSESSED',
        **{key: digest for key, _, digest in dev.FROZEN_PREREQUISITES})


def inert_report():
    docs, _, original = dev.original_inputs()
    report = baseline()
    report.update(schema='plan6-p8-development-features/1', status='COMPLETE',
        model_initializations_attempted=1, model_instances=1, scorer_calls_started=384,
        complete_prevalidated_pairs=384, source_after_sha256=report['source_sha256'], source_unchanged=True,
        model_after_verified=True, runtime_released=True, automatic_retry=False,
        versions=dict(dev.candidate.RUNTIME_VERSIONS), python_socket_policy='BLOCKED',
        native_egress='NOT_MEASURED', timing_scope='DEVELOPMENT_NOT_PRODUCT_LATENCY',
        elapsed_seconds=60., load_seconds=1., scopes=[],
        graph_contract=copy.deepcopy(dev.registry.graph_contract()),
        resource_sizes={row['local']: row['bytes'] or 1 for row in dev.registry.manifest()['files']},
        host={'system': 'Windows', 'machine': 'AMD64', 'logical_cpu_count': 4})
    for old in original:
        score = -2. if old['positive'] else -5.
        anchor = {**dev.anchor_identity(old, docs[old['document_ordinal'] - 1]['text']),
                  'score': score, 'query_tokens': 11, 'source_tokens': 21,
                  'prefix_tokens': 3, 'body_tokens': 32, 'suffix_tokens': 5,
                  'pair_tokens': 40, 'input_ids_sha256': 'a' * 64,
                  'no_logit': 0., 'yes_logit': score,
                  'no_logit_f32_hex': struct.pack('<f', 0.).hex(),
                  'yes_logit_f32_hex': struct.pack('<f', score).hex(),
                  'elapsed_milliseconds': 1.}
        report['scopes'].append({**old, 'status': 'COMPLETE', 'anchors': [anchor],
                                'eligible_max_score': score if anchor['selected_eligible'] else None})
    return report


@pytest.fixture
def valid(monkeypatch):
    monkeypatch.setattr(dev, 'preflight', lambda source: copy.deepcopy(baseline()))
    return inert_report()


def mathematics_rows():
    rows = inert_report()['scopes']
    for row in rows:
        row['lexical'] = False
        row['whole_cosine'] = .5
    return rows


def test_frozen_projection_has_exact_original_denominators_and_historical_bits():
    docs, queries, rows = dev.original_inputs()
    assert (len(docs), len(queries), len(rows)) == (16, 24, 384)
    assert sum(row['positive'] for row in rows) == 36
    assert sum(row['p3_admitted'] for row in rows) == 89
    assert sum(row['p4_admitted'] for row in rows) == 88
    assert sum(row['p5_admitted'] for row in rows) == 65
    assert sum(row['positive'] and row['p5_admitted'] for row in rows) == 36
    assert sum(row['p6_admitted'] for row in rows) == 75
    assert sum(row['positive'] and row['p6_admitted'] for row in rows) == 36
    assert sum(not row['positive'] and row['p6_admitted'] for row in rows) == 39
    assert sum(row['p7_admitted'] for row in rows) == 88
    assert sum(row['positive'] and row['p7_admitted'] for row in rows) == 36
    assert sum(not row['positive'] and row['p7_admitted'] for row in rows) == 52
    assert [row['ordinal'] for row in rows if row['p3_admitted'] != row['p4_admitted']] == [272]


def test_original_input_bytes_are_rejected_before_any_label_projection(monkeypatch):
    original = dev.read_bytes
    monkeypatch.setattr(dev, 'read_bytes', lambda path, *args: original(path, *args) + b' ' if path.name == 'features.json' else original(path, *args))
    with pytest.raises(ValueError, match='frozen original'):
        dev.original_inputs()


def test_midpoint_preserves_the_exact_inclusive_minimum_mask_and_ties():
    rows = mathematics_rows()
    positive = next(row for row in rows if row['positive'])
    positive['anchors'][0]['score'] = -2.75
    negative = next(row for row in rows if not row['positive'])
    negative['anchors'][0]['score'] = -2.75
    result = dev.select_rows(rows)
    assert result['interval']['high'] == -2.75 and result['interval']['low'] == -5.
    assert result['cutoff'] == -3.875 == float.fromhex(result['cutoff_hex'])
    assert result['interval']['low'] < result['cutoff'] < result['interval']['high']
    assert result['cutoff_witness_ordinals'] == [positive['ordinal']]
    assert result['counts']['overall']['retained_positive'] == 36
    assert result['counts']['overall']['admitted_negative'] == 1
    assert result['exact_mask_equality'] is True
    assert result['reference_raw_predictions'] == result['midpoint_raw_predictions']
    assert result['predictions'] == result['midpoint_predictions']
    assert result['epsilon'] is None and result['exposed_scores_used'] is False

def test_adjacent_development_score_positions_midpoint_without_mask_optimization():
    rows = mathematics_rows()
    first = dev.select_rows(rows)
    assert first['cutoff'] == -3.5
    for row in rows:
        if not row['positive']:
            row['anchors'][0]['score'] = -4.
    second = dev.select_rows(rows)
    assert second['cutoff'] == -3. and second['predictions'] == first['predictions']
    assert second['reference_raw_predictions'] == first['reference_raw_predictions']
    assert second['negative_labels_choose_numeric_midpoint'] is True
    for row in rows:
        if not row['positive']:
            row['anchors'][0]['score'] = 100.
    result = dev.select_rows(rows)
    assert result['cutoff'] is None and result['interval']['high'] == -2.
    assert result['status'] == 'NO_FEASIBLE_CANDIDATE'
    assert result['counts']['overall'] == dict(positive=36, retained_positive=36, negative=348, admitted_negative=348)
    assert result['admitted'] == 384 and result['rejected'] == 0
    assert result['production_activation'] is False and result['quality_acceptance'] == 'NOT_ASSESSED'
    assert result['automatic_retry'] is False

def test_strict_lexical_or_and_whole_query_floor_have_their_original_roles():
    rows = mathematics_rows()
    negatives = [row for row in rows if not row['positive']]
    negatives[0].update(lexical=True, whole_cosine=-.2)
    negatives[0]['anchors'][0]['score'] = -100.
    negatives[1].update(whole_cosine=math.nextafter(.25, -math.inf))
    negatives[1]['anchors'][0]['score'] = 100.
    negatives[2].update(whole_cosine=.25)
    negatives[2]['anchors'][0]['score'] = -2.
    result = dev.select_rows(rows)
    assert [result['predictions'][row['ordinal'] - 1] for row in negatives[:3]] == [True, False, True]
    assert result['counts']['overall']['admitted_negative'] == 2


def test_lexical_positive_does_not_hide_a_low_positive_scalar_from_cutoff():
    rows = mathematics_rows()
    for row in rows:
        if not row['positive']:
            row['anchors'][0]['score'] = -30.
    positive = next(row for row in rows if row['positive'])
    positive.update(lexical=True, whole_cosine=-.1)
    positive['anchors'][0]['score'] = -20.
    result = dev.select_rows(rows)
    assert result['interval']['high'] == -20. and result['cutoff'] == -25.
    assert result['status'] == 'CANDIDATE_REQUIRES_ACTUAL_REPLAY'
    positive['lexical'] = False
    assert dev.select_rows(rows)['status'] == 'NO_FEASIBLE_CANDIDATE'

def test_complete_receipt_binds_raw_scores_and_exact_original_anchor(valid):
    rows = dev.validate_features(valid, SOURCE)
    assert rows == valid['scopes']
    assert len(dev.select_rows(rows)['predictions']) == 384


@pytest.mark.parametrize('mutate', [
    lambda r: r.update(schema='foreign'),
    lambda r: r.update(status='FAIL'),
    lambda r: r.update(elapsed_seconds=math.nan),
    lambda r: r.update(elapsed_seconds=True),
    lambda r: r.update(elapsed_seconds=dev.DEADLINE),
    lambda r: r.update(load_seconds=61.),
    lambda r: r.update(model_instances=True),
    lambda r: r.update(model_initializations_attempted=2),
    lambda r: r.update(complete_prevalidated_pairs=383),
    lambda r: r.update(scorer_calls_started=385),
    lambda r: r.update(model_after_verified=False),
    lambda r: r.update(runtime_released=False),
    lambda r: r.update(native_egress='PASS'),
    lambda r: r.update(production_activation=True),
    lambda r: r.update(error={'type': 'FirstFailure', 'message': 'must be retained'}),
    lambda r: r['versions'].update(tokenizers='unqualified'),
    lambda r: r['resource_sizes'].update(model_quantized_onnx=340858200),
    lambda r: r['resource_sizes'].update(tokenizer_json=0),
    lambda r: r['graph_contract']['outputs'][0].update(shape=['batch', True]),
    lambda r: r['host'].update(system='Linux'),
    lambda r: r['scopes'].pop(),
    lambda r: r['scopes'][0].update(positive=False),
    lambda r: r['scopes'][0].update(language='other'),
    lambda r: r['scopes'][0].update(whole_cosine=.999),
    lambda r: r['scopes'][0].update(lexical=True),
    lambda r: r['scopes'][0].update(p4_admitted=False),
    lambda r: r['scopes'][0].update(p5_admitted=False),
    lambda r: r.update(prior_p5_features_sha256='0' * 64),
    lambda r: r.update(prior_p5_selection_sha256='0' * 64),
    lambda r: r.update(prior_p5_model_identity='0' * 64),
    lambda r: r['scopes'][0].update(status='NOT_RUN'),
    lambda r: r['scopes'][0].update(eligible_max_score=None),
    lambda r: r['scopes'][0]['anchors'][0].update(start=1),
    lambda r: r['scopes'][0]['anchors'][0].update(window_sha256='c' * 64),
    lambda r: r['scopes'][0]['anchors'][0].update(query_sha256='d' * 64),
    lambda r: r['scopes'][0]['anchors'][0].update(score=None),
    lambda r: r['scopes'][0]['anchors'][0].update(score=math.inf),
    lambda r: r['scopes'][0]['anchors'][0].update(query_tokens=True),
    lambda r: r['scopes'][0]['anchors'][0].update(pair_tokens=513),
    lambda r: r['scopes'][0]['anchors'][0].update(pair_tokens=35),
    lambda r: r['scopes'][0]['anchors'][0].update(elapsed_milliseconds=-1),
    lambda r: r['scopes'][-1]['anchors'][0].update(score=None),
    lambda r: r['scopes'][0].update(p6_admitted=not r['scopes'][0]['p6_admitted']),
    lambda r: r.update(prior_p6_features_sha256='0' * 64),
    lambda r: r.update(prior_p6_selection_sha256='0' * 64),
    lambda r: r.update(prior_p6_model_identity='0' * 64),
    lambda r: r.update(graph_inspection_receipt_sha256='0' * 64),
    lambda r: r.update(prospective_selection_sha256='0' * 64),
    lambda r: r.update(prior_p6_replay_sha256='0' * 64),
    lambda r: r.update(prior_p6_qualification_sha256='0' * 64),
    lambda r: r.update(prior_p6_native_diagnostic_sha256='0' * 64),
    lambda r: r.update(prior_p7_features_sha256='0' * 64),
    lambda r: r.update(prior_p7_selection_sha256='0' * 64),
    lambda r: r.update(prior_p7_model_identity='0' * 64),
    lambda r: r.update(prior_p7_intake_sha256='0' * 64),
    lambda r: r.update(preparation_index_sha256='0' * 64),
    lambda r: r.update(preparation_intake_sha256='0' * 64),
    lambda r: r['scopes'][0].update(p7_admitted=not r['scopes'][0]['p7_admitted']),
    lambda r: r['scopes'][0]['anchors'][0].update(prefix_tokens=4),
    lambda r: r['scopes'][0]['anchors'][0].update(body_tokens=31),
    lambda r: r['scopes'][0]['anchors'][0].update(suffix_tokens=0),
    lambda r: r['scopes'][0]['anchors'][0].update(input_ids_sha256='A' * 64),
    lambda r: r['scopes'][0]['anchors'][0].update(no_logit=1e300),
    lambda r: r['scopes'][0]['anchors'][0].update(yes_logit=0.),
    lambda r: r['scopes'][0]['anchors'][0].update(no_logit_f32_hex='00000080'),
    lambda r: r['scopes'][0]['anchors'][0].update(yes_logit_f32_hex='00000000'),
    lambda r: r['graph_contract']['inputs'].pop(),
    lambda r: r['graph_contract']['inputs'][3].update(shape=[1, 8, 1, 128]),
])
def test_first_receipt_mutations_cannot_be_promoted_to_selectable_success(valid, mutate):
    mutate(valid)
    with pytest.raises((ValueError, TypeError, KeyError)):
        dev.validate_features(valid, SOURCE)


def test_json_ambiguity_nonfinite_numbers_and_surrogate_text_are_rejected():
    for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e9999}', b'"\\ud800"'):
        with pytest.raises((ValueError, UnicodeError)):
            dev.decode(raw)


def test_partial_denominator_or_nonfinite_negative_never_enters_selection():
    rows = mathematics_rows()
    with pytest.raises(ValueError):
        dev.select_rows(rows[:-1])
    rows[-1]['anchors'][0]['score'] = math.nan
    with pytest.raises(ValueError):
        dev.select_rows(rows)


def test_failed_preflight_is_retained_and_cannot_construct_a_model(monkeypatch, tmp_path):
    def failed(source):
        raise ValueError('first source mismatch')
    monkeypatch.setattr(dev, 'preflight', failed)
    monkeypatch.setattr(dev, 'source_inventory', lambda: {})
    monkeypatch.setattr(dev.candidate, 'P8PairScorer', lambda *args: pytest.fail('model after failed preflight'))
    report = dev.collect(tmp_path, SOURCE, lambda value: None)
    assert report['status'] == 'FAIL' and report['error']['message'] == 'first source mismatch'
    assert report['scorer_calls_started'] == report['model_initializations_attempted'] == 0


def test_first_pair_failure_survives_cleanup_error_with_full384_planned_slots(monkeypatch, tmp_path):
    monkeypatch.setattr(dev, 'preflight', lambda source: copy.deepcopy(baseline()))
    monkeypatch.setattr(dev, 'source_inventory', lambda: baseline()['source_sha256'])
    monkeypatch.setattr(dev.importlib.metadata, 'version', lambda name: dev.candidate.RUNTIME_VERSIONS[name])
    monkeypatch.setattr(dev.candidate, 'encode_pair', lambda *args, **kwargs: {})
    for row in dev.registry.manifest()['files']:
        (tmp_path / row['local']).write_bytes(b'inert')
    class Failing:
        def __init__(self, directory):
            self.directory, self.graph_contract, self.tokenizer, self.calls = directory, {}, object(), 0
        def score_pairs(self, pairs, **kwargs):
            self.calls += 1
            if self.calls == 3:
                raise ValueError('first pair failure')
            return [dict(score=-2., query_tokens=1, source_tokens=1, pair_tokens=6)]
        def close(self):
            raise ValueError('later cleanup failure')
    monkeypatch.setattr(dev.candidate, 'P8PairScorer', Failing)
    report = dev.collect(tmp_path, SOURCE, lambda value: None)
    assert report['status'] == 'FAIL' and report['error']['message'] == 'first pair failure'
    assert report['resource_cleanup_error']['message'] == 'later cleanup failure'
    assert len(report['scopes']) == 384
    assert [row['status'] for row in report['scopes'][:4]] == ['COMPLETE', 'COMPLETE', 'STARTED', 'NOT_RUN']
    assert report['scorer_calls_started'] == 3


def test_full384_scores_are_still_fail_if_cleanup_crosses_the_deadline(monkeypatch, tmp_path):
    clock = [0.]
    monkeypatch.setattr(dev, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(dev, 'preflight', lambda source: copy.deepcopy(baseline()))
    monkeypatch.setattr(dev, 'source_inventory', lambda: baseline()['source_sha256'])
    monkeypatch.setattr(dev.importlib.metadata, 'version', lambda name: dev.candidate.RUNTIME_VERSIONS[name])
    monkeypatch.setattr(dev.candidate, 'encode_pair', lambda *args, **kwargs: {})
    monkeypatch.setattr(dev.candidate, 'verify_bundle', lambda *args: None)
    for row in dev.registry.manifest()['files']:
        (tmp_path / row['local']).write_bytes(b'inert')
    class Late:
        def __init__(self, directory):
            self.directory, self.graph_contract, self.tokenizer = directory, {}, object()
        def score_pairs(self, pairs, **kwargs):
            return [dict(score=-2., query_tokens=1, source_tokens=1, pair_tokens=6)]
        def close(self):
            clock[0] = dev.DEADLINE
    monkeypatch.setattr(dev.candidate, 'P8PairScorer', Late)
    result = dev.collect(tmp_path, SOURCE, lambda value: None)
    assert result['status'] == 'FAIL' and result['error']['type'] == 'TimeoutError'
    assert len(result['scopes']) == 384 and all(row['status'] == 'COMPLETE' for row in result['scopes'])
    assert result['scorer_calls_started'] == 384 and result['elapsed_seconds'] == dev.DEADLINE


def test_prior_p5_comparison_is_reporting_only_and_cannot_move_the_cutoff():
    rows = mathematics_rows()
    first = dev.select_rows(rows)
    for row in rows:
        row['p5_admitted'] = not row['p5_admitted']
    second = dev.select_rows(rows)
    assert second['cutoff'] == first['cutoff']
    assert second['predictions'] == first['predictions']
    assert second['p5_difference_ordinals'] != first['p5_difference_ordinals']


@pytest.mark.parametrize('relative', [dev.PRIOR_P5_FEATURES, dev.PRIOR_P5_SELECTION])
def test_prior_p5_original_bytes_are_bound_before_new_pair_collection(monkeypatch, relative):
    original = dev.read_bytes
    target = dev.ROOT / relative
    monkeypatch.setattr(dev, 'read_bytes',
        lambda path, *args: original(path, *args) + b' ' if path == target else original(path, *args))
    with pytest.raises(ValueError, match='frozen original'):
        dev.original_inputs()


def test_prior_p6_comparison_is_reporting_only_and_cannot_move_the_cutoff():
    rows = mathematics_rows()
    first = dev.select_rows(rows)
    for row in rows:
        row['p6_admitted'] = not row['p6_admitted']
    second = dev.select_rows(rows)
    assert second['cutoff'] == first['cutoff']
    assert second['predictions'] == first['predictions']
    assert second['counts'] == first['counts']
    assert second['p6_difference_ordinals'] != first['p6_difference_ordinals']
    assert second['negative_delta_vs_p6'] == first['negative_delta_vs_p6']


@pytest.mark.parametrize('relative', [dev.PRIOR_P6_FEATURES, dev.PRIOR_P6_SELECTION])
def test_prior_p6_original_bytes_are_bound_before_new_pair_collection(monkeypatch, relative):
    original = dev.read_bytes
    target = dev.ROOT / relative
    monkeypatch.setattr(dev, 'read_bytes',
        lambda path, *args: original(path, *args) + b' ' if path == target else original(path, *args))
    with pytest.raises(ValueError, match='frozen original'):
        dev.original_inputs()


@pytest.mark.parametrize('relative', [name for _, name, _ in dev.FROZEN_PREREQUISITES])
def test_graph_choice_and_original_failure_bytes_are_mandatory(monkeypatch, relative):
    original = dev.read_bytes
    target = dev.ROOT / relative
    monkeypatch.setattr(dev, 'read_bytes',
        lambda path, *args: original(path, *args) + b' ' if path == target else original(path, *args))
    with pytest.raises(ValueError, match='Frozen P8 prerequisite bytes'):
        dev.prerequisite_evidence()


def test_no_representable_interior_is_retained_without_epsilon_or_another_threshold():
    rows = mathematics_rows()
    positive_minimum = -2.
    lower = math.nextafter(positive_minimum, -math.inf)
    for row in rows:
        if not row['positive']:
            row['anchors'][0]['score'] = lower
    result = dev.select_rows(rows)
    assert result['status'] == 'NO_FEASIBLE_CANDIDATE'
    assert result['cutoff'] is None and result['cutoff_hex'] is None
    assert result['interval']['low'] == lower and result['interval']['high'] == positive_minimum
    assert result['exact_mask_equality'] is False
    assert len(result['predictions']) == 384 and sum(result['predictions']) == 36
    assert result['epsilon'] is None and result['automatic_retry'] is False


def test_diagnostic_component_counts_are_not_an_invented_body_token_sum(valid):
    anchor = valid['scopes'][0]['anchors'][0]
    anchor['query_tokens'] = 7
    anchor['source_tokens'] = 22
    assert anchor['body_tokens'] != anchor['query_tokens'] + anchor['source_tokens']
    assert dev.validate_features(valid, SOURCE) == valid['scopes']


def test_prior_p7_comparison_is_reporting_only_and_cannot_move_the_midpoint():
    rows = mathematics_rows()
    first = dev.select_rows(rows)
    for row in rows:
        row['p7_admitted'] = not row['p7_admitted']
    second = dev.select_rows(rows)
    assert second['cutoff'] == first['cutoff']
    assert second['predictions'] == first['predictions']
    assert second['counts'] == first['counts']
    assert second['p7_difference_ordinals'] != first['p7_difference_ordinals']


@pytest.mark.parametrize('relative', [dev.PRIOR_P7_FEATURES, dev.PRIOR_P7_SELECTION])
def test_prior_p7_original_bytes_are_bound_before_new_pair_collection(monkeypatch, relative):
    original = dev.read_bytes
    target = dev.ROOT / relative
    monkeypatch.setattr(dev, 'read_bytes',
        lambda path, *args, **kwargs: original(path, *args, **kwargs) + b' '
            if path == target else original(path, *args, **kwargs))
    with pytest.raises(ValueError, match='frozen original'):
        dev.original_inputs()


def test_complete_original_preparation_receipt_is_verified_without_a_model_call():
    value = dev.preparation_receipt()
    assert value['execution_status'] == 'COMPLETE'
    assert value['model_calls'] == value['native_model_operator_executions'] == 0
    assert value['derived_graph']['sha256'] == dev.registry.manifest()['files'][0]['sha256']


@pytest.mark.parametrize('ordinal', [1, 12, 23])
def test_any_original_receipt_part_mutation_blocks_resource_preflight(monkeypatch, ordinal):
    original = dev.read_bytes
    target = dev.ROOT / (dev.PREPARATION_DIRECTORY + 'receipt-parts/part-%03d.base64' % ordinal)
    monkeypatch.setattr(dev, 'read_bytes',
        lambda path, *args, **kwargs: original(path, *args, **kwargs) + b'\n'
            if path == target else original(path, *args, **kwargs))
    with pytest.raises(ValueError, match='part bytes changed'):
        dev.preparation_receipt()
