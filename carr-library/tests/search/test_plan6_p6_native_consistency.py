"""Diagnostic observers and finite schedule only; no neural inference or network."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import diagnose_p6_native_consistency as diagnostic


class Dtype:
    def __init__(self, name):
        self.name = name
        self.str = '<i8' if name == 'int64' else '<f4'

    def __str__(self):
        return self.name


class Tensor:
    def __init__(self, values, dtype='int64'):
        self.values = deepcopy(values)
        self.shape = (len(values), len(values[0]))
        self.dtype = Dtype(dtype)

    def tobytes(self, order='C'):
        assert order == 'C'
        flat = [value for row in self.values for value in row]
        return struct.pack('<' + ('q' if str(self.dtype) == 'int64' else 'f') * len(flat), *flat)

    def tolist(self):
        return deepcopy(self.values)


def feed():
    return {'input_ids': Tensor([[0, 7, 2, 2, 8, 2]]),
            'attention_mask': Tensor([[1, 1, 1, 1, 1, 1]]),
            'token_type_ids': Tensor([[0, 0, 0, 0, 0, 0]])}


def cases():
    return [
        {'ordinal': 155, 'query': 'Чи допомагають орієнтири?', 'source': 'Original rail text.',
         'document_id': 'rail-en', 'first_development_score': -2.643500566482544,
         'first_development_cosine': .44791081832943785,
         'first_development_admitted': True, 'first_ordinary_admitted': False},
        {'ordinal': 267, 'query': 'Fare discounts', 'source': 'Original rail text.',
         'document_id': 'rail-en', 'first_development_score': -3.0360913276672363,
         'first_development_cosine': .3791879514238785,
         'first_development_admitted': False, 'first_ordinary_admitted': True},
    ]


def recorder(*, checkpoint=lambda value: None, clock=lambda: 0.0):
    result = {}
    return diagnostic.Recorder(result, cases(), checkpoint, clock=clock)


class Native:
    def __init__(self, result=None, error=None):
        self.result = result if result is not None else [Tensor([[-2.5]], 'float32')]
        self.error = error
        self.calls = []

    def run(self, names, inputs, *args, **kwargs):
        self.calls.append((names, inputs, args, kwargs))
        if self.error:
            raise self.error
        return self.result


class Scorer:
    def __init__(self, *, error=None):
        self.session = Native(error=error)
        self.tokenizer = object()
        self.graph_contract = {'providers': ['CPUExecutionProvider']}
        self.inputs = feed()
        self.values = [{'score': -2.5, 'pair_tokens': 6, 'query_tokens': 1, 'source_tokens': 1}]
        self.calls = []
        self.closed = 0

    def score_pairs(self, pairs, *args, **kwargs):
        self.calls.append((pairs, args, kwargs))
        if 'check' in kwargs:
            kwargs['check']()
        self.session.run(['logits'], self.inputs)
        return self.values

    def close(self):
        self.closed += 1
        self.session = self.tokenizer = None


def open_slot(rec, mode='direct', ordinal=155):
    if mode == 'ordinary':
        rec.next_index = 2 if ordinal == 155 else 3
        rec.report['releases']['direct_pair'] = True
    elif ordinal == 267:
        rec.next_index = 1
    return rec.begin(mode, next(case for case in rec.cases if case['ordinal'] == ordinal))


def test_real_originals_remain_failed_and_select_only_two_exposed_rows():
    original, fixed = diagnostic.frozen_originals()
    assert original['replay']['status'] == 'FAIL'
    assert original['qualification']['status'] == 'INVALID'
    assert [row['ordinal'] for row in fixed] == [155, 267]
    assert fixed[0]['first_development_admitted'] is True
    assert fixed[0]['first_ordinary_admitted'] is False
    assert fixed[1]['first_development_admitted'] is False
    assert fixed[1]['first_ordinary_admitted'] is True
    assert original['selection']['cutoff_hex'] == '-0x1.525e3a0000000p+1'
    assert fixed[0]['source'] == fixed[1]['source']
    assert len(fixed[0]['source']) == 145
    assert '\r' not in fixed[0]['source'] and '\n' not in fixed[0]['source']


@pytest.mark.parametrize('name', tuple(diagnostic.FROZEN))
def test_changed_original_bytes_are_rejected_before_any_model(name, monkeypatch):
    original_read = diagnostic.read
    wanted = diagnostic.ROOT / diagnostic.FROZEN[name][0]

    def altered(path, *args, **kwargs):
        result = original_read(path, *args, **kwargs)
        return result + b'\n' if Path(path) == wanted else result

    monkeypatch.setattr(diagnostic, 'read', altered)
    with pytest.raises(ValueError, match='Frozen original changed'):
        diagnostic.frozen_originals()


def test_text_capture_preserves_unicode_case_punctuation_and_crlf():
    text = 'Чи Є Route?\r\nНе змінювати.'
    value = diagnostic.text_snapshot(text)
    assert value['text'] == text
    assert value['utf8_sha256'] == sha256(text.encode('utf-8')).hexdigest()
    assert value['utf8_bytes'] == len(text.encode('utf-8'))
    assert value['characters'] == len(text)


def test_large_text_keeps_exact_hash_without_unbounded_preview():
    text = 'A' * 4097
    value = diagnostic.text_snapshot(text)
    assert value['text'] is None
    assert value['utf8_sha256'] == sha256(text.encode()).hexdigest()
    with pytest.raises(ValueError):
        diagnostic.text_snapshot('a' * (diagnostic.MAX_TEXT_CHARACTERS + 1))


def test_complete_int64_tensor_capture_preserves_raw_values_and_bytes():
    value = Tensor([[0, 250047, 2, 2, 19, 2]])
    before = deepcopy(value.values)
    result = diagnostic.tensor_snapshot(value)
    raw = struct.pack('<6q', 0, 250047, 2, 2, 19, 2)
    assert result['capture'] == 'COMPLETE'
    assert result['values'] == before
    assert result['shape'] == [1, 6] and result['dtype'] == 'int64'
    assert result['raw_bytes_hex'] == raw.hex()
    assert result['raw_bytes_sha256'] == sha256(raw).hexdigest()
    assert value.values == before


def test_float32_tensor_capture_retains_exact_raw_logit_bits():
    value = Tensor([[-2.643500566482544]], 'float32')
    result = diagnostic.tensor_snapshot(value)
    assert result['values'] == [[-2.643500566482544]]
    assert result['raw_bytes_hex'] == struct.pack('<f', -2.643500566482544).hex()


def test_nonfinite_native_output_is_preserved_for_original_validation():
    result = diagnostic.tensor_snapshot(Tensor([[float('nan')]], 'float32'))
    assert result['capture'] == 'COMPLETE'
    assert result['values'][0][0] == {'nonfinite': 'nan'}
    diagnostic.canonical(result)


@pytest.mark.parametrize('shape,dtype', [((1, 513), 'int64'), ((2, 1), 'int64'),
                                        ((1, 1), 'float64'), ((1,), 'int64')])
def test_unsupported_tensor_is_marked_unavailable_without_reading_arrays(shape, dtype):
    def forbidden(*args, **kwargs):
        pytest.fail('Unbounded tensor was copied')
    value = SimpleNamespace(shape=shape, dtype=dtype, tobytes=forbidden, tolist=forbidden)
    assert diagnostic.tensor_snapshot(value)['capture'] == 'UNAVAILABLE_UNSUPPORTED_TENSOR'


def test_native_observer_forwards_identical_arguments_and_result_once():
    rec = recorder()
    slot = open_slot(rec)
    slot['pair_calls'] = rec.report['pair_calls'] = 1
    native = Native()
    observer = diagnostic.NativeObserver(native, rec)
    names, inputs, option = ['logits'], feed(), object()
    result = observer.run(names, inputs, option, run_options=option)
    assert result is native.result
    assert len(native.calls) == 1
    recorded = native.calls[0]
    assert recorded[0] is names and recorded[1] is inputs
    assert recorded[2][0] is option and recorded[3]['run_options'] is option
    assert slot['native']['feed']['input_ids']['values'] == [[0, 7, 2, 2, 8, 2]]
    assert slot['native']['outputs'][0]['values'] == [[-2.5]]
    assert rec.report['native_pair_calls'] == 1


def test_second_native_call_is_blocked_before_backend_execution():
    rec = recorder()
    slot = open_slot(rec)
    slot['pair_calls'] = rec.report['pair_calls'] = 1
    native = Native()
    observer = diagnostic.NativeObserver(native, rec)
    observer.run(['logits'], feed())
    with pytest.raises(ValueError, match='extra native pair'):
        observer.run(['logits'], feed())
    assert len(native.calls) == rec.report['native_pair_calls'] == 1


def test_native_error_keeps_input_and_first_failure_across_cleanup_error():
    saved = []
    rec = recorder(checkpoint=lambda report: saved.append(deepcopy(report)))
    slot = open_slot(rec)
    slot['pair_calls'] = rec.report['pair_calls'] = 1
    failure = RuntimeError('first native error')
    observer = diagnostic.NativeObserver(Native(error=failure), rec)
    with pytest.raises(RuntimeError) as caught:
        observer.run(['logits'], feed())
    assert caught.value is failure
    assert slot['native']['feed']['input_ids']['capture'] == 'COMPLETE'
    assert rec.report['first_error']['message'] == 'first native error'
    rec.error('cleanup', ValueError('later cleanup error'))
    assert rec.report['first_error']['message'] == 'first native error'
    assert rec.report['secondary_errors'][0]['message'] == 'later cleanup error'
    assert any(row['slots'][0].get('native', {}).get('execution_status') == 'STARTED' for row in saved)


def test_pair_observer_forwards_original_pair_and_result_objects():
    rec = recorder()
    slot = open_slot(rec)
    raw = Scorer()
    observer = diagnostic.PairObserver(raw, rec)
    pairs = [(rec.cases[0]['query'], rec.cases[0]['source'])]
    callback = lambda: None
    result = observer.score_pairs(pairs, check=callback)
    assert result is raw.values
    assert raw.calls[0][0] is pairs
    assert raw.calls[0][2]['check'] is callback
    assert slot['pair_input']['query']['text'] == pairs[0][0]
    assert slot['pair_calls'] == slot['native_calls'] == 1
    rec.finish()
    assert rec.report['slots'][0]['execution_status'] == 'COMPLETE'


def test_duplicate_pair_call_is_blocked_before_any_extra_native_call():
    rec = recorder()
    open_slot(rec)
    raw = Scorer()
    native = raw.session
    observer = diagnostic.PairObserver(raw, rec)
    pair = [('q', 's')]
    observer.score_pairs(pair)
    with pytest.raises(ValueError, match='extra scorer'):
        observer.score_pairs(pair)
    assert len(raw.calls) == len(native.calls) == 1


def test_batch_two_is_rejected_before_scoring():
    rec = recorder()
    open_slot(rec)
    raw = Scorer()
    observer = diagnostic.PairObserver(raw, rec)
    with pytest.raises(ValueError, match='exactly one complete pair'):
        observer.score_pairs([('q', 's'), ('q2', 's')])
    assert raw.calls == [] and rec.report['native_pair_calls'] == 0


def test_pair_close_drops_observer_native_reference():
    rec = recorder()
    raw = Scorer()
    native = raw.session
    observer = diagnostic.PairObserver(raw, rec)
    observer.close()
    assert raw.closed == 1
    assert observer.scorer is None and observer.native_observer.native is None
    assert raw.session is None and raw.tokenizer is None
    assert native.calls == []


def test_rank_observer_preserves_raw_strings_candidates_and_return_identity():
    rec = recorder()
    slot = open_slot(rec, 'ordinary')
    query = 'Case-Sensitive Q?'
    candidates = ((('workspace', 'edition', 'revision', 'window'), 'Original\r\nSOURCE.'),)
    result, received = [], []
    marker = object()

    def rank(*args, **kwargs):
        received.append((args, kwargs))
        return result

    observed = diagnostic.rank_observer(rank, rec)
    assert observed(query, candidates, marker, selected_edition_id='edition') is result
    assert received[0][0][0] is query and received[0][0][1] is candidates
    assert received[0][0][2] is marker
    assert received[0][1] == {'selected_edition_id': 'edition'}
    assert slot['rank_input']['candidates'][0]['window']['text'] == 'Original\r\nSOURCE.'
    assert slot['rank_calls'] == 1


def test_cosine_observer_forwards_vector_and_result_objects_unchanged():
    rec = recorder()
    slot = open_slot(rec, 'ordinary')
    query_vector, documents, keys = [1., 0.], [[.4, .6]], [('ws', 'ed', 'rev', 'win')]
    result, received = [(keys[0], .3791879514238785)], []

    def cosine(*args, **kwargs):
        received.append((args, kwargs))
        return result

    observed = diagnostic.cosine_observer(cosine, rec)
    assert observed(query_vector, keys, documents) is result
    assert received[0][0][0] is query_vector
    assert received[0][0][1] is keys and received[0][0][2] is documents
    assert slot['whole_query_cosines'][0]['cosine'] == .3791879514238785
    assert slot['cosine_calls'] == 1


@pytest.mark.parametrize('kind', ['rank', 'cosine'])
def test_extra_rank_or_cosine_call_is_blocked(kind):
    rec = recorder()
    open_slot(rec, 'ordinary')
    calls = []
    if kind == 'rank':
        def original(*args, **kwargs):
            calls.append(1)
            return []
        observed = diagnostic.rank_observer(original, rec)
        invoke = lambda: observed('q', ())
    else:
        def original(*args, **kwargs):
            calls.append(1)
            return []
        observed = diagnostic.cosine_observer(original, rec)
        invoke = lambda: observed([], [], [])
    invoke()
    with pytest.raises(ValueError):
        invoke()
    assert calls == [1]


class ScheduleContext:
    def __init__(self, mode, rec, events, *, fail_ordinal=None, close_error=False):
        self.mode, self.rec, self.events = mode, rec, events
        self.fail_ordinal, self.close_error = fail_ordinal, close_error
        if mode == 'ordinary':
            assert rec.report['releases']['direct_pair'] is True
        events.append(('construct', mode))

    def observe(self, case):
        self.events.append(('observe', self.mode, case['ordinal']))
        if case['ordinal'] == self.fail_ordinal:
            raise RuntimeError('original observation failed')
        if self.mode == 'direct':
            self.rec.current['pair_calls'] = self.rec.current['native_calls'] = 1
            self.rec.report['pair_calls'] += 1
            self.rec.report['native_pair_calls'] += 1
        else:
            self.rec.report['ordinary_searches_started'] += 1

    def close(self):
        self.events.append(('release', self.mode))
        if self.close_error:
            raise ValueError('release failed')


def test_fixed_schedule_releases_direct_scorer_before_two_ordinary_searches():
    rec, events = recorder(), []
    diagnostic.run_schedule(
        rec, lambda: ScheduleContext('direct', rec, events),
        lambda: ScheduleContext('ordinary', rec, events))
    assert events == [
        ('construct', 'direct'), ('observe', 'direct', 155), ('observe', 'direct', 267),
        ('release', 'direct'), ('construct', 'ordinary'),
        ('observe', 'ordinary', 155), ('observe', 'ordinary', 267), ('release', 'ordinary')]
    assert all(row['execution_status'] == 'COMPLETE' for row in rec.report['slots'])
    assert rec.report['releases'] == {'direct_pair': True, 'ordinary_references': True}
    assert rec.report['status'] == 'DIAGNOSTIC_ONLY'
    assert rec.report['original_replay_status'] == 'FAIL'
    assert rec.report['original_qualification_status'] == 'INVALID'


def test_first_failed_slot_aborts_remaining_slots_without_retry():
    rec, events = recorder(), []
    with pytest.raises(RuntimeError, match='original observation'):
        diagnostic.run_schedule(
            rec, lambda: ScheduleContext('direct', rec, events, fail_ordinal=155),
            lambda: pytest.fail('Ordinary constructor ran after the direct failure'))
    assert events == [('construct', 'direct'), ('observe', 'direct', 155), ('release', 'direct')]
    assert rec.report['slots'][0]['execution_status'] == 'ERROR'
    assert all(row['execution_status'] == 'NOT_RUN' for row in rec.report['slots'][1:])
    assert rec.report['automatic_retry'] is False


def test_release_error_does_not_replace_first_observation_error():
    rec, events = recorder(), []
    with pytest.raises(ValueError, match='release failed'):
        diagnostic.run_schedule(
            rec, lambda: ScheduleContext('direct', rec, events, fail_ordinal=155, close_error=True),
            lambda: pytest.fail('Unexpected later execution'))
    assert rec.report['first_error']['message'] == 'original observation failed'
    assert rec.report['secondary_errors'][0]['message'] == 'release failed'
    assert rec.report['releases']['direct_pair'] is False


def test_exact_cooperative_deadline_prevents_first_call():
    clock = [0.]
    rec = recorder(clock=lambda: clock[0])
    clock[0] = diagnostic.TOTAL_SECONDS
    with pytest.raises(TimeoutError):
        open_slot(rec)
    assert rec.report['pair_calls'] == rec.report['native_pair_calls'] == 0


def test_wrong_slot_order_and_ordinary_before_release_are_rejected():
    rec = recorder()
    with pytest.raises(ValueError, match='slot order'):
        rec.begin('direct', rec.cases[1])
    rec.next_index = 2
    with pytest.raises(ValueError, match='released'):
        rec.begin('ordinary', rec.cases[0])


def test_no_fifth_slot_can_be_added():
    rec, events = recorder(), []
    diagnostic.run_schedule(rec, lambda: ScheduleContext('direct', rec, events),
                            lambda: ScheduleContext('ordinary', rec, events))
    with pytest.raises(ValueError, match='slot budget'):
        rec.begin('ordinary', rec.cases[0])


def test_new_agreement_is_only_diagnostic_and_never_promotes_original():
    rec = recorder()
    for row in rec.report['slots']:
        row['pair_result'] = [{'score': -2.5}]
        row['native'] = {'feed': {name: {'capture': 'COMPLETE', 'raw_bytes_sha256': 'a' * 64}
                                 for name in ('input_ids', 'attention_mask', 'token_type_ids')}}
        row['search_result'] = {'admitted': row['ordinal'] == 155}
    result = diagnostic.comparisons(rec.report, rec.cases)
    assert result[0]['ordinary_diagnostic_admitted'] is True
    assert result[0]['first_ordinary_admitted'] is False
    assert result[1]['ordinary_diagnostic_admitted'] is False
    assert result[1]['first_ordinary_admitted'] is True
    assert all(row['scope'] == 'DIAGNOSTIC_ONLY' and row['first_results_replaced'] is False
               and row['quality_assessed'] is False for row in result)
    brief = diagnostic.summary(rec.report)
    assert brief['original_replay_status'] == 'FAIL'
    assert brief['original_qualification_status'] == 'INVALID'
    assert brief['quality_assessment'] == 'NOT_PERFORMED'
    assert brief['whole_plan_acceptance'] == 'NOT_DECIDED'


def test_unobserved_native_values_remain_null():
    rec = recorder()
    result = diagnostic.comparisons(rec.report, rec.cases)
    assert all(row['direct_diagnostic_logit'] is None
               and row['ordinary_diagnostic_logit'] is None
               and row['native_tensor_bytes_equal_direct_to_ordinary'] is None for row in result)


def test_report_size_bound_preserves_last_complete_checkpoint(tmp_path):
    path = tmp_path / 'diagnostic.json'
    first = {'status': 'DIAGNOSTIC_ONLY', 'first_error': {'message': 'preserved'}}
    diagnostic.write_output(path, first)
    raw = path.read_bytes()
    with pytest.raises(ValueError, match='1MiB'):
        diagnostic.write_output(path, {'status': 'DIAGNOSTIC_ONLY',
                                       'oversize': 'x' * diagnostic.MAX_REPORT_BYTES})
    assert path.read_bytes() == raw


def test_output_refuses_existing_and_original_source_paths(tmp_path):
    existing = tmp_path / 'existing.json'
    existing.write_text('original', encoding='utf-8')
    with pytest.raises(ValueError):
        diagnostic.prepare_output(existing)
    with pytest.raises(ValueError, match='original evidence'):
        diagnostic.prepare_output(ROOT / 'docs' / 'never-create-diagnostic.json')
    assert existing.read_text() == 'original'


def test_main_keeps_partial_first_error_if_final_checkpoint_raises(tmp_path, monkeypatch, capsys):
    path = tmp_path / 'diagnostic.json'

    def interrupted(expected, whole, pair, checkpoint, *, report):
        report.update(execution_status='ERROR', pair_calls=1, native_pair_calls=1,
                      first_error={'phase': 'native_pair', 'message': 'original native failure'},
                      slots=[{'mode': 'direct', 'ordinal': 155, 'native': {'partial': True}}])
        checkpoint(report)
        raise OSError('later persistence error')

    monkeypatch.setattr(diagnostic, 'diagnose', interrupted)
    result = diagnostic.main(['run', '--expected-source', 'a' * 40,
                              '--model-dir', 'whole', '--pair-model-dir', 'pair',
                              '--output', str(path)])
    saved = json.loads(path.read_text(encoding='utf-8'))
    assert result == 2
    assert saved['first_error']['message'] == 'original native failure'
    assert saved['slots'][0]['native'] == {'partial': True}
    assert json.loads(capsys.readouterr().out)['scope'] == 'DIAGNOSTIC_ONLY'


def test_source_inventory_rejects_changed_original_before_capture(monkeypatch, tmp_path):
    root = tmp_path / 'carr-library'
    root.mkdir()
    path = root / 'original.py'
    path.write_bytes(b'original')
    original = {'source_sha256': {'original.py': sha256(b'original').hexdigest()}}
    path.write_bytes(b'changed')
    with pytest.raises(ValueError, match='original ordinary source file changed'):
        diagnostic.source_inventory(original, root=root)


def test_preflight_requires_own_first_attempt_before_git_or_models(monkeypatch):
    monkeypatch.setenv('GITHUB_RUN_ATTEMPT', '2')
    monkeypatch.setattr(diagnostic.subprocess, 'check_output',
                        lambda *a, **k: pytest.fail('Second attempt reached git/model work'))
    with pytest.raises(ValueError, match='own first workflow attempt'):
        diagnostic.preflight('a' * 40)


def test_session_metadata_marks_unavailable_kernel_details_explicitly():
    class Session:
        def get_providers(self):
            return ['CPUExecutionProvider']

        def get_provider_options(self):
            return {'CPUExecutionProvider': {}}

        def get_session_options(self):
            raise AttributeError('not available')

    result = diagnostic.session_facts(Session())
    assert result['get_providers']['value'] == ['CPUExecutionProvider']
    assert result['session_options']['availability'] == 'UNAVAILABLE'
    assert result['selected_native_kernel_isa']['availability'] == 'UNAVAILABLE'


def test_error_text_is_bounded_without_replacing_first_error():
    rec = recorder()
    rec.error('first', ValueError('x' * 10000))
    for number in range(20):
        rec.error('cleanup', RuntimeError('later-' + str(number)))
    assert len(rec.report['first_error']['message']) == diagnostic.MAX_ERROR_CHARACTERS
    assert len(rec.report['secondary_errors']) == 8
    assert rec.report['status'] == 'DIAGNOSTIC_ONLY'


def test_runtime_build_facts_are_passive_and_unavailable_is_explicit():
    calls = []
    class Runtime:
        def get_build_info(self):
            calls.append('build')
            return 'original build metadata'
        def get_available_providers(self):
            calls.append('providers')
            return ['CPUExecutionProvider']
    result = diagnostic.runtime_facts(Runtime())
    assert calls == ['build', 'providers']
    assert result['get_build_info']['value'] == 'original build metadata'
    assert result['get_available_providers']['value'] == ['CPUExecutionProvider']
    assert result['get_device']['availability'] == 'UNAVAILABLE'
    assert result['scope'] == 'DIAGNOSTIC_ONLY'


def test_real_source_inventory_accepts_both_hash_pinned_zero_byte_modules():
    records, _ = diagnostic.frozen_originals()
    inventory = diagnostic.source_inventory(records['replay'])
    empty_digest = sha256(b'').hexdigest()
    for relative in ('src/carr_library/ui/__init__.py',
                     'src/carr_library/ui/_vendor/wx_grid/__init__.py'):
        assert (ROOT / relative).read_bytes() == b''
        assert records['replay']['source_sha256'][relative] == empty_digest
        assert inventory['carr-library/' + relative] == empty_digest
    assert all(inventory['carr-library/' + path] == expected
               for path, expected in records['replay']['source_sha256'].items())


def test_empty_evidence_remains_rejected_while_source_read_is_explicit(tmp_path):
    path = tmp_path / 'empty.json'
    path.write_bytes(b'')
    with pytest.raises(ValueError, match='fixed byte bound'):
        diagnostic.read(path)
    assert diagnostic.read(path, allow_empty=True) == b''
    with pytest.raises(ValueError):
        diagnostic.decode(b'')


def test_unavailable_or_malformed_tensor_hashes_never_become_equal_evidence():
    rec = recorder()
    for row in rec.report['slots']:
        row['native'] = {'feed': {name: {'capture': 'UNAVAILABLE_UNSUPPORTED_TENSOR'}
                                 for name in ('input_ids', 'attention_mask', 'token_type_ids')}}
    compared = diagnostic.comparisons(rec.report, rec.cases)
    assert all(all(value is None for value in row['native_tensor_bytes_equal_direct_to_ordinary'].values())
               for row in compared)
    complete = {'capture': 'COMPLETE', 'raw_bytes_sha256': 'a' * 64}
    assert diagnostic.tensor_bytes_equal(complete, {'capture': 'COMPLETE'}) is None
    assert diagnostic.tensor_bytes_equal(complete, {'capture': 'COMPLETE', 'raw_bytes_sha256': 'bad'}) is None
    assert diagnostic.tensor_bytes_equal(complete, {'capture': 'UNAVAILABLE', 'raw_bytes_sha256': 'a' * 64}) is None
    assert diagnostic.tensor_bytes_equal(complete, dict(complete)) is True
    assert diagnostic.tensor_bytes_equal(complete, {'capture': 'COMPLETE', 'raw_bytes_sha256': 'b' * 64}) is False
