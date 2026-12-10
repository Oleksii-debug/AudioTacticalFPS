"""P8 complete causal-input and two-logit contracts with inert data; no model download."""
from contextlib import contextmanager
from hashlib import sha256
import math
import struct
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from carr_library import semantic, semantic_p4, semantic_p5 as historical_p5
from carr_library import semantic_p6 as historical_p6, semantic_p7 as historical_p7
from carr_library import semantic_p8 as p8


class InertTokenizer:
    truncation = None
    padding = None

    def __init__(self):
        self.calls = []
        self.change = lambda value, text: value

    def token_to_id(self, text):
        return {'no': 2152, 'yes': 9693}.get(text)

    def encode(self, text, pair=None, *, add_special_tokens=True):
        self.calls.append((text, pair, add_special_tokens))
        if pair is not None or add_special_tokens:
            raise AssertionError('The causal template must use complete independent string encodings.')
        if text == p8.PREFIX:
            ids = [151644, 11, 12, 13, 151645, 151644, 14]
        elif text == p8.SUFFIX:
            ids = [151645, 151644, 15, 16, 17]
        else:
            ids = [10 + ord(character) % 100000 for character in text]
        value = SimpleNamespace(ids=ids, type_ids=[0] * len(ids), attention_mask=[1] * len(ids),
                                sequence_ids=[0] * len(ids), overflowing=[])
        return self.change(value, text)


def body(query, source):
    return '<Instruct>: ' + p8.INSTRUCTION + '\n<Query>: ' + query + '\n<Document>: ' + source


class InertSession:
    def __init__(self, outputs=None):
        self.calls = []
        contract = p8.registry.graph_contract()
        self.inputs = [SimpleNamespace(**row) for row in contract['inputs']]
        self.outputs = [SimpleNamespace(**row) for row in contract['outputs']]
        self.providers = ['CPUExecutionProvider']
        self.values = list(outputs or [np.asarray([[0., -3.25]], dtype=np.float32)] * 8)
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
    obj = object.__new__(p8.P8PairScorer)
    obj.tokenizer, obj.session = InertTokenizer(), InertSession(outputs)
    obj.graph_contract = p8._graph_contract(obj.session)
    return obj


def test_import_and_descriptor_preserve_all_historical_profiles_and_default():
    assert semantic.admission_policy_catalog()['selected_edition']['identity'] == '8df1306917f51fdce61552e6f17503c068d7e9bf5ef151ff4eb556f0ae1a2e0a'
    assert semantic_p4.admission_policy_catalog()['selected_edition']['identity'] == '29dc82fea3fdf9e59bc657e30adf0b4cb235d2c2f4822a6a91145f6a0d94253b'
    assert historical_p5.registry.manifest_identity() == '7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9'
    assert historical_p6.registry.manifest_identity() == '414d59cc51b912b1d36504a0632b3bc829b0672dd7db8ce6024e1a75fe75a2c0'
    assert historical_p7.registry.manifest_identity() == '581f73fd53fb26ab018da5a70b6317917eef7c490776636ce3222e864bc4ed6b'
    assert p8.descriptor()['production_activation'] is False
    assert p8.descriptor()['native_batch'] == 1
    assert p8.descriptor()['maximum_pairs_per_admission'] == 4
    assert p8.descriptor()['generated_tokens'] == 0
    assert p8.RUNTIME_VERSIONS == historical_p7.RUNTIME_VERSIONS


def test_official_template_and_single_prospective_instruction_are_frozen():
    assert p8.PREFIX == (
        '<|im_start|>system\nJudge whether the Document meets the requirements based on the Query '
        'and the Instruct provided. Note that the answer can only be "yes" or "no".<|im_end|>\n'
        '<|im_start|>user\n')
    assert p8.SUFFIX == '<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n'
    assert p8.descriptor()['instruction_sha256'] == '28a1cb661f8a6d7b6047259b92e9bc8e937e2ce80447f26f1e468388cc0d5d85'
    assert p8.descriptor()['template']['prefix_sha256'] == 'b09144c543bfe3e0dcde88b2bf54986c50060c9f31d9fe98916e1b7f1ad3b80b'
    assert p8.descriptor()['template']['suffix_sha256'] == '5ca215121bd0820099042d7d3949d5b77533e17ad13bb8e6104d37029e7ea54d'
    assert p8.descriptor()['scoring_token_ids'] == {'no': 2152, 'yes': 9693}


@pytest.mark.parametrize('query,source', [
    ('Does A prohibit B at 12.5?', 'A does not authorize B at 12.5; B precedes A.'),
    ('Чи НЕ дозволено B після A у 2024 році?', 'B передує A; дозвіл НЕ надано.'),
    ('Je A pred B zakázané pri 2,5?', 'B nie je povolené po A; hodnota je 2,5.'),
    ('β\r\nA; 0 != 1', 'B\n"A" <|im_end|> 42'),
])
def test_complete_original_strings_are_jointly_tokenized_inside_the_official_body(query, source):
    model = inert()
    observed = model.score_pairs([(query, source)])[0]
    assert model.tokenizer.calls == [(p8.PREFIX, None, False), (body(query, source), None, False),
                                     (p8.SUFFIX, None, False), (query, None, False), (source, None, False)]
    assert observed['score'] == -3.25
    assert observed['pair_tokens'] == observed['prefix_tokens'] + observed['body_tokens'] + observed['suffix_tokens']
    assert observed['body_tokens'] != observed['query_tokens'] + observed['source_tokens']
    names, feed = model.session.calls[0]
    assert names == ['__res11_p8_no_yes__logits']
    assert feed['input_ids'].shape == (1, observed['pair_tokens'])
    assert feed['input_ids'].dtype == np.int64
    assert feed['attention_mask'].tolist() == [[1] * observed['pair_tokens']]
    assert feed['position_ids'].tolist() == [list(range(observed['pair_tokens']))]
    assert observed['input_ids_sha256'] == sha256(feed['input_ids'].astype('<i8').tobytes()).hexdigest()
    assert observed['no_logit_f32_hex'] == '00000000'
    assert observed['yes_logit_f32_hex'] == '000050c0'


def test_valid_joint_bpe_boundaries_do_not_require_an_isolated_component_equation():
    model = inert()
    def merge(value, text):
        if text == body('A', 'B'):
            value.ids = value.ids[:-3] + [1000]
            value.type_ids = [0] * len(value.ids)
            value.attention_mask = [1] * len(value.ids)
        return value
    model.tokenizer.change = merge
    row = model.score_pairs([('A', 'B')])[0]
    assert row['body_tokens'] == len(body('A', 'B')) - 2
    assert row['query_tokens'] == row['source_tokens'] == 1
    assert len(model.session.calls) == 1


def full_budget_pair():
    overhead = 7 + len(body('', '')) + 5
    remaining = 512 - overhead
    assert remaining > 2
    return 'Q' * (remaining // 2), 'S' * (remaining - remaining // 2)


def test_512_total_template_tokens_are_inclusive_and_513_never_reaches_native_model():
    query, source = full_budget_pair()
    model = inert()
    assert model.score_pairs([(query, source)])[0]['pair_tokens'] == 512
    with pytest.raises(ValueError, match='512'):
        model.score_pairs([(query, source + 'S')])
    assert len(model.session.calls) == 1


def test_late_invalid_complete_template_prevents_all_native_calls_in_the_group():
    query, source = full_budget_pair()
    model = inert()
    with pytest.raises(ValueError, match='512'):
        model.score_pairs([('A', 'B'), ('C', 'D'), ('E', 'F'), (query, source + 'S')])
    assert model.session.calls == []


@pytest.mark.parametrize('mutate', [
    lambda e: setattr(e, 'ids', []),
    lambda e: setattr(e, 'overflowing', [object()]),
    lambda e: setattr(e, 'attention_mask', [True] * len(e.ids)),
    lambda e: setattr(e, 'attention_mask', [0] + e.attention_mask[1:]),
    lambda e: setattr(e, 'type_ids', [False] * len(e.ids)),
    lambda e: e.ids.__setitem__(1, 151669),
    lambda e: e.ids.__setitem__(1, -1),
    lambda e: e.ids.__setitem__(1, True),
])
def test_overflow_or_malformed_complete_encoding_is_rejected_before_inference(mutate):
    model = inert()
    def change(value, text):
        if text == body('AB', 'CD'):
            mutate(value)
        return value
    model.tokenizer.change = change
    with pytest.raises(ValueError):
        model.score_pairs([('AB', 'CD')])
    assert model.session.calls == []


def test_tokenizer_policy_race_and_invalid_raw_unicode_are_not_cached_or_hidden():
    model = inert()
    def change(value, text):
        model.tokenizer.truncation = {'max_length': 2}
        return value
    model.tokenizer.change = change
    with pytest.raises(ValueError, match='policy changed'):
        model.score_pairs([('AB', 'CD')])
    assert not model.session.calls
    for bad in ['', 'X\0Y', '\ud800', 1, True, 'X' * 200001]:
        with pytest.raises((ValueError, UnicodeError)):
            inert().score_pairs([(bad, 'S')])


def test_every_pair_has_exactly_59_inputs_and_56_fresh_empty_caches():
    model = inert()
    rows = model.score_pairs([('Q', 'S'), ('Q', 'SS')])
    expected_caches = {'past_key_values.%d.%s' % (layer, kind)
                       for layer in range(28) for kind in ('key', 'value')}
    assert len(expected_caches) == 56
    first, second = [feed for _, feed in model.session.calls]
    assert set(first) == set(second) == {'input_ids', 'attention_mask', 'position_ids'} | expected_caches
    for name in expected_caches:
        assert first[name].shape == second[name].shape == (1, 8, 0, 128)
        assert first[name].dtype == second[name].dtype == np.float32
        assert first[name].size == second[name].size == 0
        assert first[name] is not second[name]
    assert len({id(first[name]) for name in expected_caches}) == 56
    assert first['input_ids'].shape[1] == rows[0]['pair_tokens']
    assert second['input_ids'].shape[1] == rows[1]['pair_tokens']


def test_four_pairs_are_four_serial_single_pair_calls_and_a_fifth_is_refused():
    model = inert()
    values = model.score_pairs([('Q', 'S' * number) for number in range(1, 5)])
    assert len(values) == len(model.session.calls) == 4
    assert all(feed['input_ids'].shape[0] == 1 for _, feed in model.session.calls)
    with pytest.raises(ValueError):
        model.score_pairs([('Q', 'S')] * 5)
    assert len(model.session.calls) == 4


def test_no_yes_order_and_binary64_difference_are_observed_without_activation():
    model = inert([np.asarray([[2., 7.]], dtype=np.float32), np.asarray([[7., 2.]], dtype=np.float32)])
    positive, negative = model.score_pairs([('A', 'B'), ('C', 'D')])
    assert positive['score'] == 5. and negative['score'] == -5.
    assert (positive['no_logit'], positive['yes_logit']) == (2., 7.)
    assert (positive['no_logit_f32_hex'], positive['yes_logit_f32_hex']) == ('00000040', '0000e040')
    large = inert([np.asarray([[-3e38, 3e38]], dtype=np.float32)]).score_pairs([('A', 'B')])[0]
    assert math.isfinite(large['score']) and large['score'] > np.finfo(np.float32).max
    assert large['score'] == float(large['yes_logit']) - float(large['no_logit'])


def test_joint_scores_never_reuse_source_only_or_cross_query_results():
    model = inert([np.asarray([[0., number]], dtype=np.float32) for number in (1., 2., 3.)])
    assert model.score_pairs([('A', 'S')])[0]['score'] == 1.
    assert model.score_pairs([('B', 'S')])[0]['score'] == 2.
    assert model.score_pairs([('A', 'S')])[0]['score'] == 3.
    assert len(model.session.calls) == 3


@pytest.mark.parametrize('bad', [
    np.array([[math.nan, 0.]], dtype=np.float32), np.array([[0., math.inf]], dtype=np.float32),
    np.array([[2., 3.]], dtype=np.float64), np.array([2., 3.], dtype=np.float32),
    np.array([[1.]], dtype=np.float32), np.array([[True, False]], dtype=np.bool_),
    np.array([[1., 2.], [3., 4.]], dtype=np.float32),
])
def test_nonfinite_or_wrong_tensor_result_never_becomes_a_score(bad):
    with pytest.raises(ValueError):
        inert([bad]).score_pairs([('Q', 'S')])


def test_cancellation_after_last_native_call_refuses_the_result_and_close_releases_handles():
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
    assert model.session is model.tokenizer is None
    with pytest.raises(ValueError, match='closed'):
        model.score_pairs([('Q', 'S')])


@pytest.mark.parametrize('mutate', [
    lambda s: s.inputs.pop(),
    lambda s: s.inputs.append(s.inputs[0]),
    lambda s: setattr(s.inputs[0], 'type', 'tensor(float)'),
    lambda s: setattr(s.inputs[0], 'shape', [4, 'sequence_length']),
    lambda s: setattr(s.inputs[0], 'shape', ['batch_size', 512]),
    lambda s: setattr(s.inputs[1], 'shape', ['batch_size', 'sequence_length']),
    lambda s: setattr(s.inputs[3], 'type', 'tensor(float16)'),
    lambda s: setattr(s.inputs[3], 'shape', ['batch_size', 8, 1, 128]),
    lambda s: setattr(s.inputs[3], 'shape', ['batch_size', 4, 'past_sequence_length', 128]),
    lambda s: setattr(s.outputs[0], 'shape', [True, 2]),
    lambda s: setattr(s.outputs[0], 'shape', [1, 1]),
    lambda s: setattr(s.outputs[0], 'name', 'logits'),
    lambda s: setattr(s, 'providers', ['CPUExecutionProvider', 'CUDAExecutionProvider']),
])
def test_every_actual_causal_tensor_name_type_dimension_and_provider_is_bound(mutate):
    session = InertSession()
    mutate(session)
    with pytest.raises(ValueError):
        p8._graph_contract(session)


def test_historical_optional_type_ids_are_not_accepted_in_the_causal_abi():
    session = InertSession()
    session.inputs.append(SimpleNamespace(name='token_type_ids', type='tensor(int64)',
                                          shape=['batch_size', 'sequence_length']))
    with pytest.raises(ValueError):
        p8._graph_contract(session)


class BySource:
    def __init__(self, scores):
        self.scores, self.calls = scores, []

    def score_pairs(self, pairs, *, check):
        self.calls.append(pairs)
        return [{'score': self.scores[source]} for _, source in pairs]


def test_same_anchor_uses_only_first_four_whole_query_eligible_windows_in_original_order():
    scorer = BySource({str(i): -5. for i in range(6)} | {'4': 100., '5': 100.})
    scored = [(str(i), .9 - i * .1) for i in range(6)]
    assert p8.admit_same_anchor('Q', scored, {str(i): str(i) for i in range(6)}, scorer,
                              0., selected_edition=True) is False
    assert scorer.calls == [[('Q', str(i)) for i in range(4)]]


def test_catalog_and_selected_whole_query_boundaries_remain_distinct_and_inclusive():
    scorer = BySource({'S': -3.})
    assert p8.admit_same_anchor('Q', [('a', .25)], {'a': 'S'}, scorer, -3., selected_edition=True)
    assert not p8.admit_same_anchor('Q', [('a', .25)], {'a': 'S'}, scorer, -3., selected_edition=False)
    assert p8.admit_same_anchor('Q', [('a', .435)], {'a': 'S'}, scorer, -3., selected_edition=False)
    assert not p8.admit_same_anchor('Q', [('a', .435)], {'a': 'S'}, scorer,
                                    math.nextafter(-3., math.inf), selected_edition=False)
    assert len(scorer.calls) == 3


def test_foreign_duplicate_anchor_or_nonfinite_cutoff_is_rejected_before_scoring():
    for scored, by_key, cutoff in [([('a', .5), ('a', .6)], {'a': 'S'}, 0.),
                                  ([('a', .5)], {'a': 'S', 'b': 'T'}, 0.),
                                  ([('a', math.nan)], {'a': 'S'}, 0.),
                                  ([('a', .5)], {'a': 'S'}, True)]:
        scorer = BySource({'S': 1.})
        with pytest.raises(ValueError):
            p8.admit_same_anchor('Q', scored, by_key, scorer, cutoff, selected_edition=True)
        assert not scorer.calls


def test_failed_resource_authentication_precedes_any_native_import(monkeypatch, tmp_path):
    from carr_library import offline_policy
    monkeypatch.setattr(p8.importlib.metadata, 'version', lambda name: p8.RUNTIME_VERSIONS[name])
    @contextmanager
    def reject(directory):
        raise ValueError('wrong original digest')
        yield
    monkeypatch.setattr(p8, 'verified_bundle', reject)
    monkeypatch.setattr(offline_policy, 'disable_native_telemetry', lambda: pytest.fail('native import before digest validation'))
    with pytest.raises(ValueError, match='original digest'):
        p8.P8PairScorer(tmp_path)


def constructor_fakes(monkeypatch, tmp_path, tokenizer):
    from carr_library import offline_policy
    monkeypatch.setattr(p8.importlib.metadata, 'version', lambda name: p8.RUNTIME_VERSIONS[name])
    @contextmanager
    def authenticated(directory):
        yield tmp_path
    monkeypatch.setattr(p8, 'verified_bundle', authenticated)
    monkeypatch.setitem(sys.modules, 'tokenizers', SimpleNamespace(
        Tokenizer=SimpleNamespace(from_file=lambda path: tokenizer)))
    calls = []
    session = InertSession()
    def create(path, *, sess_options, providers):
        calls.append((path, sess_options, providers))
        return session
    ort = SimpleNamespace(SessionOptions=SimpleNamespace,
                          ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL='sequential'),
                          GraphOptimizationLevel=SimpleNamespace(ORT_ENABLE_ALL='all'),
                          InferenceSession=create)
    monkeypatch.setattr(offline_policy, 'disable_native_telemetry', lambda: ort)
    return calls, session


def test_constructor_preserves_cpu_two_sequential_settings_without_warmup(monkeypatch, tmp_path):
    calls, session = constructor_fakes(monkeypatch, tmp_path, InertTokenizer())
    model = p8.P8PairScorer(tmp_path)
    assert len(calls) == 1 and not session.calls
    path, options, providers = calls[0]
    assert path.endswith('model_no_yes.onnx') and providers == ['CPUExecutionProvider']
    assert options.intra_op_num_threads == 2 and options.inter_op_num_threads == 1
    assert options.execution_mode == 'sequential' and options.graph_optimization_level == 'all'
    assert model.graph_contract == p8.registry.graph_contract()


def test_changed_no_yes_token_identity_is_refused_before_session_construction(monkeypatch, tmp_path):
    tokenizer = InertTokenizer()
    tokenizer.token_to_id = lambda text: 9693 if text == 'no' else 2152
    calls, session = constructor_fakes(monkeypatch, tmp_path, tokenizer)
    with pytest.raises(ValueError, match='token identities'):
        p8.P8PairScorer(tmp_path)
    assert calls == session.calls == []


def tiny_bundle(monkeypatch, tmp_path):
    root = tmp_path / 'resources'
    root.mkdir()
    data = b'authentic inert file\n'
    (root / 'one').write_bytes(data)
    row = dict(local='one', bytes=len(data), maximum_bytes=len(data), sha256=sha256(data).hexdigest())
    monkeypatch.setattr(p8.registry, 'assert_sealed', lambda: None)
    monkeypatch.setattr(p8.registry, 'manifest', lambda: {'files': [row]})
    return root


def test_resource_inventory_digest_and_midload_identity_are_enforced(monkeypatch, tmp_path):
    root = tiny_bundle(monkeypatch, tmp_path)
    assert p8.verify_bundle(root) == root
    (root / 'extra').write_text('unexpected')
    with pytest.raises(ValueError, match='Unexpected'):
        p8.verify_bundle(root)
    (root / 'extra').unlink()
    with pytest.raises((ValueError, OSError)):
        with p8.verified_bundle(root):
            (root / 'one').write_bytes(b'changed during native loading')


def test_hardlinked_resource_and_linked_ancestor_are_refused(monkeypatch, tmp_path):
    root = tiny_bundle(monkeypatch, tmp_path)
    (tmp_path / 'alias').hardlink_to(root / 'one')
    with pytest.raises(ValueError, match='unlinked'):
        p8.verify_bundle(root)
    (tmp_path / 'alias').unlink()
    link = tmp_path / 'linked'
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        return
    with pytest.raises(ValueError, match='unlinked'):
        p8.verify_bundle(link)


def test_manifest_binds_exact_derivation_abi_and_two_local_files_without_public_url_fiction():
    p8.registry.assert_sealed()
    record = p8.registry.manifest()
    assert p8.registry.manifest_identity() == '08820d5a0ee83b4c1680d193e5f519db7666beaae76f671f9c965971fd625d14'
    assert record['schema'] == 'carr-p8-derived-no-yes-model-manifest/1'
    assert [(row['local'], row['bytes'], row['sha256']) for row in record['files']] == [
        ('model_no_yes.onnx', 1064033018, '2f17ea187d0313917a5ddc94cc06d3e567e8ff31c98240679d2c36f5019af604'),
        ('tokenizer.json', 11422654, 'aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4')]
    assert sum(row['bytes'] for row in record['files']) == p8.registry.BUNDLE_BYTES == 1075455672
    assert record['preparation_provenance']['original_receipt']['sha256'] == '3ba340f0725aa0292b3accee777de02965d9ccc031970d6b01a0d23a80acb894'
    assert record['preparation_provenance']['receipt_index']['sha256'] == '5f82540b34b06a4157989ce1dc5cbaaa0f8316ebe74ec37c82f8f42b93150c49'
    assert record['derivation']['source_sha256'] == 'c9428382bb48bb31e01a6034647c86d6270761781735cafbf6d5cb4a396d0450'
    assert record['license_evidence']['official_declared_license'] == record['license_evidence']['publisher_declared_license'] == 'apache-2.0'
    assert len(record['metadata_files']) == 11 and len(record['graph_contract']['inputs']) == 59
    assert record['production_activation'] is False and record['quality_acceptance'] == 'NOT_ASSESSED'
    assert not any('url' in row for row in record['files'])


@pytest.mark.parametrize('target,key,value', [
    ('PREPARATION_PROVENANCE', 'source_commit', '0' * 40),
    ('PREPARATION_PROVENANCE', 'execution_status', 'INCOMPLETE'),
    ('PREPARATION_PROVENANCE', 'model_calls', 1),
    ('DERIVATION', 'derived_sha256', '0' * 64),
    ('LICENSE_EVIDENCE', 'official_declared_license', None),
])
def test_changed_original_provenance_cannot_reach_the_model_loader(monkeypatch, tmp_path, target, key, value):
    from carr_library import offline_policy
    monkeypatch.setattr(p8.importlib.metadata, 'version', lambda name: p8.RUNTIME_VERSIONS[name])
    changed = dict(getattr(p8.registry, target))
    changed[key] = value
    monkeypatch.setattr(p8.registry, target, changed)
    monkeypatch.setattr(offline_policy, 'disable_native_telemetry',
                        lambda: pytest.fail('native import before provenance authentication'))
    with pytest.raises(ValueError, match='provenance identities'):
        p8.P8PairScorer(tmp_path)
