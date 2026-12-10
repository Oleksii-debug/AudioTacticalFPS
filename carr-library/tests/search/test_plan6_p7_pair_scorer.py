"""P7 source contracts with inert tokens/tensors; no downloaded model or quality claim."""
from contextlib import contextmanager
from hashlib import sha256
import math
from types import SimpleNamespace

import numpy as np
import pytest

from carr_library import semantic, semantic_p4, semantic_p5 as historical_p5, semantic_p6 as historical_p6, semantic_p7 as p7


class InertTokenizer:
    truncation = None
    padding = None

    def __init__(self):
        self.calls = []
        self.change = lambda value, pair: value

    def encode(self, text, pair=None, *, add_special_tokens=True):
        self.calls.append((text, pair, add_special_tokens))
        query = [10 + ord(character) % 200000 for character in text]
        source = [10 + ord(character) % 200000 for character in pair] if pair is not None else []
        ids = [0, *query, 2, 2, *source, 2] if pair is not None else query
        sequences = [None, *([0] * len(query)), None, None, *([1] * len(source)), None] if pair is not None else [0] * len(query)
        value = SimpleNamespace(ids=ids, type_ids=[0] * len(ids), attention_mask=[1] * len(ids),
                                sequence_ids=sequences, overflowing=[])
        return self.change(value, pair)


class InertSession:
    def __init__(self, outputs=None):
        self.calls = []
        self.inputs = [SimpleNamespace(name=name, type='tensor(int64)', shape=['batch', 'sequence'])
                       for name in ('input_ids', 'attention_mask')]
        self.outputs = [SimpleNamespace(name='logits', type='tensor(float)', shape=['batch', 1])]
        self.providers = ['CPUExecutionProvider']
        self.values = list(outputs or [np.asarray([[-3.25]], dtype=np.float32)] * 8)
        self.after = lambda: None

    def get_inputs(self):
        return self.inputs

    def get_outputs(self):
        return self.outputs

    def get_providers(self):
        return self.providers

    def run(self, names, values):
        self.calls.append((names, values))
        self.after()
        return [self.values.pop(0)]


def inert(outputs=None):
    obj = object.__new__(p7.P7PairScorer)
    obj.tokenizer, obj.session = InertTokenizer(), InertSession(outputs)
    obj.graph_contract = p7._graph_contract(obj.session)
    return obj


def test_import_and_descriptor_preserve_historical_default_profiles():
    assert semantic.admission_policy_catalog()['selected_edition']['identity'] == '8df1306917f51fdce61552e6f17503c068d7e9bf5ef151ff4eb556f0ae1a2e0a'
    assert semantic_p4.admission_policy_catalog()['selected_edition']['identity'] == '29dc82fea3fdf9e59bc657e30adf0b4cb235d2c2f4822a6a91145f6a0d94253b'
    assert historical_p5.registry.manifest_identity() == '7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9'
    assert historical_p5.VOCABULARY_SIZE == 250002
    assert p7.descriptor()['production_activation'] is False
    assert p7.descriptor()['native_batch'] == 1
    assert p7.descriptor()['maximum_pairs_per_admission'] == 4


@pytest.mark.parametrize('query,source', [
    ('Does A prohibit B at 12.5?', 'A does not authorize B at 12.5; B precedes A.'),
    ('Чи НЕ дозволено B після A у 2024 році?', 'B передує A; дозвіл НЕ надано.'),
    ('Je A pred B zakázané pri 2,5?', 'B nie je povolené po A; hodnota je 2,5.'),
    ('β\r\nA; 0 != 1', 'B\n"A" <s> </s> 42'),
])
def test_complete_pair_keeps_raw_order_negation_uppercase_numbers_and_boundaries(query, source):
    model = inert()
    observed = model.score_pairs([(query, source)])
    assert model.tokenizer.calls == [(query, None, False), (source, None, False), (query, source, True)]
    assert observed[0]['score'] == -3.25
    assert observed[0]['pair_tokens'] == len(query) + len(source) + 4
    names, feed = model.session.calls[0]
    assert names == ['logits']
    assert feed['input_ids'].shape == (1, len(query) + len(source) + 4)
    assert feed['input_ids'].dtype == np.int64
    assert feed['attention_mask'].tolist() == [[1] * observed[0]['pair_tokens']]


def test_512_boundary_is_inclusive_and_513_never_reaches_native_model():
    model = inert()
    assert model.score_pairs([('Q' * 254, 'S' * 254)])[0]['pair_tokens'] == 512
    with pytest.raises(ValueError, match='512'):
        model.score_pairs([('Q' * 254, 'S' * 255)])
    assert len(model.session.calls) == 1


def test_late_invalid_pair_prevents_all_native_calls_in_the_group():
    model = inert()
    with pytest.raises(ValueError, match='512'):
        model.score_pairs([('A', 'B'), ('C', 'D'), ('E', 'F'), ('Q' * 300, 'S' * 300)])
    assert model.session.calls == []


@pytest.mark.parametrize('mutate', [
    lambda e: setattr(e, 'ids', e.ids[:-1]),
    lambda e: setattr(e, 'sequence_ids', [0] * len(e.ids)),
    lambda e: setattr(e, 'overflowing', [object()]),
    lambda e: setattr(e, 'attention_mask', [True] * len(e.ids)),
    lambda e: setattr(e, 'attention_mask', [0] + e.attention_mask[1:]),
    lambda e: setattr(e, 'type_ids', [False] * len(e.ids)),
    lambda e: e.ids.__setitem__(1, 250048),
    lambda e: e.ids.__setitem__(1, -1),
    lambda e: e.ids.__setitem__(1, True),
])
def test_changed_truncated_or_malformed_pair_encoding_is_rejected(mutate):
    model = inert()
    def change(value, pair):
        if pair is not None:
            mutate(value)
        return value
    model.tokenizer.change = change
    with pytest.raises(ValueError):
        model.score_pairs([('AB', 'CD')])
    assert model.session.calls == []


def test_policy_race_and_invalid_raw_unicode_are_not_cached_or_hidden():
    model = inert()
    def change(value, pair):
        model.tokenizer.truncation = {'max_length': 2}
        return value
    model.tokenizer.change = change
    with pytest.raises(ValueError, match='policy changed'):
        model.score_pairs([('AB', 'CD')])
    assert not model.session.calls
    for bad in ['', 'X\0Y', '\ud800', 1, True, 'X' * 200001]:
        with pytest.raises((ValueError, UnicodeError)):
            inert().score_pairs([(bad, 'S')])


def test_four_pairs_are_four_separate_single_pair_native_calls():
    model = inert()
    values = model.score_pairs([('Q', 'S' * number) for number in range(1, 5)])
    assert len(values) == len(model.session.calls) == 4
    assert [feed['input_ids'].shape for _, feed in model.session.calls] == [(1, length) for length in (6, 7, 8, 9)]
    with pytest.raises(ValueError):
        model.score_pairs([('Q', 'S')] * 5)
    assert len(model.session.calls) == 4


def test_joint_scores_never_reuse_a_source_only_or_cross_query_cache():
    model = inert([np.asarray([[number]], dtype=np.float32) for number in (1., 2., 3.)])
    assert model.score_pairs([('A', 'S')])[0]['score'] == 1.
    assert model.score_pairs([('B', 'S')])[0]['score'] == 2.
    assert model.score_pairs([('A', 'S')])[0]['score'] == 3.
    assert len(model.session.calls) == 3


@pytest.mark.parametrize('bad', [np.array([[math.nan]], dtype=np.float32), np.array([[math.inf]], dtype=np.float32),
    np.array([[2.]], dtype=np.float64), np.array([2.], dtype=np.float32),
    np.array([[1., 2.]], dtype=np.float32), np.array([[True]], dtype=np.bool_)])
def test_nonfinite_or_wrong_tensor_result_never_becomes_a_logit(bad):
    with pytest.raises(ValueError):
        inert([bad]).score_pairs([('Q', 'S')])


def test_cancellation_after_the_last_native_call_refuses_the_complete_result():
    model = inert()
    cancelled = [False]
    model.session.after = lambda: cancelled.__setitem__(0, True)
    def check():
        if cancelled[0]:
            raise TimeoutError('cancelled after native call')
    with pytest.raises(TimeoutError, match='after native'):
        model.score_pairs([('Q', 'S')], check=check)
    assert len(model.session.calls) == 1
    model.close()
    with pytest.raises(ValueError, match='closed'):
        model.score_pairs([('Q', 'S')])


@pytest.mark.parametrize('mutate', [
    lambda s: s.inputs.append(SimpleNamespace(name='unapproved', type='tensor(int64)', shape=['b', 's'])),
    lambda s: s.inputs.append(s.inputs[0]),
    lambda s: setattr(s.inputs[0], 'type', 'tensor(float)'),
    lambda s: setattr(s.inputs[0], 'shape', [4, 'sequence']),
    lambda s: setattr(s.inputs[0], 'shape', ['batch', 512]),
    lambda s: setattr(s.outputs[0], 'shape', ['batch', 2]),
    lambda s: setattr(s.outputs[0], 'name', 'probabilities'),
    lambda s: setattr(s, 'providers', ['CPUExecutionProvider', 'CUDAExecutionProvider']),
])
def test_unexpected_graph_contract_fails_closed(mutate):
    model = InertSession()
    mutate(model)
    with pytest.raises(ValueError):
        p7._graph_contract(model)


def test_optional_publisher_type_ids_are_exact_zeros_and_no_other_inputs_are_ignored():
    model = inert()
    model.session.inputs.append(SimpleNamespace(name='token_type_ids', type='tensor(int64)', shape=['batch', 'sequence']))
    model.graph_contract = p7._graph_contract(model.session)
    model.score_pairs([('Q', 'S')])
    assert model.session.calls[0][1]['token_type_ids'].tolist() == [[0] * 6]


class BySource:
    def __init__(self, scores):
        self.scores, self.calls = scores, []

    def score_pairs(self, pairs, *, check):
        self.calls.append(pairs)
        return [{'score': self.scores[source]} for _, source in pairs]


def test_same_anchor_uses_only_first_four_whole_query_eligible_windows_in_original_order():
    scorer = BySource({str(i): -5. for i in range(6)} | {'4': 100., '5': 100.})
    scored = [(str(i), .9 - i * .1) for i in range(6)]
    assert p7.admit_same_anchor('Q', scored, {str(i): str(i) for i in range(6)}, scorer,
                              0., selected_edition=True) is False
    assert scorer.calls == [[('Q', str(i)) for i in range(4)]]


def test_catalog_and_selected_whole_query_boundaries_remain_distinct_and_inclusive():
    scorer = BySource({'S': -3.})
    assert p7.admit_same_anchor('Q', [('a', .25)], {'a': 'S'}, scorer, -3., selected_edition=True)
    assert not p7.admit_same_anchor('Q', [('a', .25)], {'a': 'S'}, scorer, -3., selected_edition=False)
    assert p7.admit_same_anchor('Q', [('a', .435)], {'a': 'S'}, scorer, -3., selected_edition=False)
    assert not p7.admit_same_anchor('Q', [('a', .435)], {'a': 'S'}, scorer,
                                    math.nextafter(-3., math.inf), selected_edition=False)
    assert len(scorer.calls) == 3


def test_foreign_duplicate_anchor_or_nonfinite_cutoff_is_rejected_before_scoring():
    for scored, by_key, cutoff in [([('a', .5), ('a', .6)], {'a': 'S'}, 0.),
                                  ([('a', .5)], {'a': 'S', 'b': 'T'}, 0.),
                                  ([('a', math.nan)], {'a': 'S'}, 0.),
                                  ([('a', .5)], {'a': 'S'}, True)]:
        scorer = BySource({'S': 1.})
        with pytest.raises(ValueError):
            p7.admit_same_anchor('Q', scored, by_key, scorer, cutoff, selected_edition=True)
        assert not scorer.calls


def test_failed_resource_authentication_precedes_any_native_import(monkeypatch, tmp_path):
    from carr_library import offline_policy
    monkeypatch.setattr(p7.importlib.metadata, 'version', lambda name: p7.RUNTIME_VERSIONS[name])
    @contextmanager
    def reject(directory):
        raise ValueError('wrong original digest')
        yield
    monkeypatch.setattr(p7, 'verified_bundle', reject)
    monkeypatch.setattr(offline_policy, 'disable_native_telemetry', lambda: pytest.fail('native import before digest validation'))
    with pytest.raises(ValueError, match='original digest'):
        p7.P7PairScorer(tmp_path)


def tiny_bundle(monkeypatch, tmp_path):
    root = tmp_path / 'resources'
    root.mkdir()
    data = b'authentic inert file\n'
    (root / 'one').write_bytes(data)
    row = dict(local='one', bytes=len(data), maximum_bytes=len(data), sha256=sha256(data).hexdigest())
    monkeypatch.setattr(p7.registry, 'assert_sealed', lambda: None)
    monkeypatch.setattr(p7.registry, 'manifest', lambda: {'files': [row]})
    return root


def test_resource_inventory_digest_and_midload_identity_are_enforced(monkeypatch, tmp_path):
    root = tiny_bundle(monkeypatch, tmp_path)
    assert p7.verify_bundle(root) == root
    (root / 'extra').write_text('unexpected')
    with pytest.raises(ValueError, match='Unexpected'):
        p7.verify_bundle(root)
    (root / 'extra').unlink()
    with pytest.raises((ValueError, OSError)):
        with p7.verified_bundle(root):
            (root / 'one').write_bytes(b'changed during native loading')


def test_hardlinked_resource_and_linked_ancestor_are_refused(monkeypatch, tmp_path):
    root = tiny_bundle(monkeypatch, tmp_path)
    (tmp_path / 'alias').hardlink_to(root / 'one')
    with pytest.raises(ValueError, match='unlinked'):
        p7.verify_bundle(root)
    (tmp_path / 'alias').unlink()
    link = tmp_path / 'linked'
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        return  # The hard-link assertion above remains active on Windows.
    with pytest.raises(ValueError, match='unlinked'):
        p7.verify_bundle(link)



def test_historical_p6_resource_and_default_remain_unchanged():
    assert historical_p6.registry.manifest_identity() == '414d59cc51b912b1d36504a0632b3bc829b0672dd7db8ce6024e1a75fe75a2c0'
    assert historical_p6.registry.GRAPH_LOCAL == 'model_quantized.onnx'
    assert historical_p6.descriptor()['production_activation'] is False
    assert p7.VOCABULARY_SIZE == historical_p6.VOCABULARY_SIZE == 250048
    assert p7.RUNTIME_VERSIONS == historical_p6.RUNTIME_VERSIONS


def test_unsigned_graph_selection_changes_only_one_resource_and_binds_original_evidence():
    p7.registry.assert_sealed()
    old = historical_p6.registry.manifest()
    new = p7.registry.manifest()
    assert new['files'][1:] == old['files'][1:]
    assert new['metadata_provenance'] == old['metadata_provenance']
    assert new['license_evidence'] == old['license_evidence']
    assert p7.registry.BUNDLE_BYTES == historical_p6.registry.BUNDLE_BYTES == 357945603
    assert new['files'][0] == {
        'path': 'onnx/model_uint8.onnx', 'local': 'model_uint8.onnx',
        'bytes': 340858200, 'maximum_bytes': 340858200,
        'sha256': '42593339249e2d0c3e3e0a28fe12c0b099d78ebc594e6d710db00d941580063f'}
    proof = new['graph_inspection_provenance']
    assert proof['receipt_sha256'] == '18fc2d7caef82ffbeba3acebd85c911023ea7903739fdfd02aa4575a5f69039b'
    assert proof['execution_status'] == 'COMPLETE'
    assert proof['selected_graph']['operand_type_counts'] == {'UINT8/UINT8': 50}
    assert proof['selected_graph']['unresolved_tensors'] == 0
    assert proof['model_calls'] == proof['operator_executions'] == 0
    assert proof['numeric_or_hardware_cause'] == 'NOT_ESTABLISHED_BY_STRUCTURAL_INSPECTION'
    assert new['prospective_selection']['sha256'] == '8a8dbc09a55a8b6ac846d8411d25c9c057103832bcf3f669808c00abb6847e90'
    assert new['prospective_selection']['selection_before_candidate_inference'] is True
    assert p7.registry.manifest_identity() == '581f73fd53fb26ab018da5a70b6317917eef7c490776636ce3222e864bc4ed6b'


@pytest.mark.parametrize('target,key,value', [
    ('GRAPH_INSPECTION_PROVENANCE', 'receipt_sha256', '0' * 64),
    ('GRAPH_INSPECTION_PROVENANCE', 'execution_status', 'INCOMPLETE'),
    ('GRAPH_INSPECTION_PROVENANCE', 'model_calls', 1),
    ('PROSPECTIVE_SELECTION', 'sha256', '0' * 64),
    ('PROSPECTIVE_SELECTION', 'selection_before_candidate_inference', False),
])
def test_changed_graph_or_selection_provenance_cannot_load_resources(monkeypatch, tmp_path, target, key, value):
    from carr_library import offline_policy
    monkeypatch.setattr(p7.importlib.metadata, 'version', lambda name: p7.RUNTIME_VERSIONS[name])
    changed = dict(getattr(p7.registry, target))
    changed[key] = value
    monkeypatch.setattr(p7.registry, target, changed)
    monkeypatch.setattr(offline_policy, 'disable_native_telemetry',
                        lambda: pytest.fail('native import before provenance authentication'))
    with pytest.raises(ValueError, match='provenance identities'):
        p7.P7PairScorer(tmp_path)
