"""Immutable plan reuse must never reuse checkpoint or receipt admission."""
from copy import deepcopy
from dataclasses import asdict
import json
import re

import pytest

from carr_library import providers
from carr_library.assistant import translation_qwen, translation_qwen3
from carr_library.assistant import translation_state as state
from carr_library.assistant.translation import translation_approval
from carr_library.assistant.translation_structure import capture_text
from carr_library.providers import ProviderProfile, translation_request


@pytest.fixture(params=[translation_qwen, translation_qwen3], ids=['qwen', 'qwen3'])
def adapter(request):
    return request.param


@pytest.fixture(autouse=True)
def empty_plan_cache():
    with state._QWEN_PLANS_LOCK:
        state._QWEN_PLANS.clear()
        state._QWEN_PLANS_BYTES = 0
    yield
    with state._QWEN_PLANS_LOCK:
        state._QWEN_PLANS.clear()
        state._QWEN_PLANS_BYTES = 0


def make_job(tmp_path, adapter, source=None):
    source = source or '# Heading\r\n\r\nA first paragraph.\r\n\r\nKeep QX-17 and A_B-09 exactly.\r\n'
    profile = ProviderProfile('cache-test', 'Explicit synthetic protocol',
        adapter.ADAPTER, 'http://127.0.0.1:18090', adapter.MODEL,
        ('translation',), local=True)
    document = capture_text(source, markdown=True)
    approval = translation_approval(profile, source, 'en', 'uk', 0, structure=document)
    parts, mask = state.job_parts(dict(source_text=source, structure=document,
                                      profile=asdict(profile)))
    value = dict(
        schema=state.QWEN3_SCHEMA if adapter is translation_qwen3 else state.QWEN_SCHEMA,
        id=approval.job_id, library_root=str(tmp_path), ledger_identity=[1, 2],
        created='2026-12-03T00:00:00+00:00', updated='2026-12-03T00:00:00+00:00',
        status='queued', profile=asdict(profile), title='Synthetic cache boundary',
        source_text=source, source_sha256=state.text_hash(source),
        source_language='en', target_language='uk', language_catalog_sha256='1' * 64,
        approval=asdict(approval), allocations=state.allocations(parts, 0, mask=mask),
        receipts=[], pending=None, glossary='', structure=document)
    return json.loads(json.dumps(value))


def complete(value):
    profile = ProviderProfile.from_dict(value['profile'])
    parts, mask = state.job_parts(value)
    rows = []
    for index, (part, remote) in enumerate(zip(parts, mask)):
        rows.append(dict(
            index=index, source_sha256=state.text_hash(part), text=part,
            translation_sha256=state.text_hash(part), detected_source=None,
            operation_id=value['id'] + '_' + str(index) if remote else None,
            request_hash=translation_request(profile, part, 'en', 'uk').fingerprint(profile)
                         if remote else None,
            response_sha256='2' * 64 if remote else None))
    value.update(status='complete', receipts=rows)
    return value


def spy_build(monkeypatch):
    original = state._build_qwen_plan
    calls = []
    def build(*args):
        calls.append(args[0]['source_text'])
        return original(*args)
    monkeypatch.setattr(state, '_build_qwen_plan', build)
    return calls


def test_unchanged_validation_reuses_only_the_immutable_plan(tmp_path, adapter, monkeypatch):
    calls = spy_build(monkeypatch)
    value = make_job(tmp_path, adapter)
    assert state.validate_translation_job(value) is value
    copy = deepcopy(value)
    copy['title'] = 'Another valid presentation title'
    assert state.validate_translation_job(copy) is copy
    assert len(calls) == 1
    assert len(state._QWEN_PLANS) == 1
    plan = next(iter(state._QWEN_PLANS.values()))[0]
    assert type(plan) is tuple and all(type(row) is tuple for row in plan)
    assert all(type(part) is str for part in plan[0])
    assert all(type(remote) is bool for remote in plan[1])
    assert all(item is None or type(item) is str for item in plan[2])
    assert 'receipts' not in repr(plan) and value['id'] not in repr(plan)


@pytest.mark.parametrize('change', ['source', 'structure-mask', 'structure-title'])
def test_exact_source_and_structure_changes_rederive(tmp_path, adapter, monkeypatch, change):
    calls = spy_build(monkeypatch)
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    if change == 'source':
        value['source_text'] = value['source_text'].replace('A first', 'A changed')
        value['source_sha256'] = state.text_hash(value['source_text'])
        value['structure'] = capture_text(value['source_text'], markdown=True)
    elif change == 'structure-mask':
        heading = next(row for row in value['structure']['documents'][0]['sections']
                       if row['kind'] == 'heading')
        heading.update(kind='literal', level=0)
    else:
        value['structure']['documents'][0]['title'] = 'Changed valid title'
    if change == 'structure-title':
        state.validate_translation_job(value)
    else:
        with pytest.raises(ValueError, match='approval'):
            state.validate_translation_job(value)
    assert len(calls) == 2


@pytest.mark.parametrize('setting', [
    '_SYSTEM', 'PROTOCOL', 'MAX_PROMPT_TOKENS', 'MAX_OUTPUT_TOKENS',
    '_NAMES', '_RESPONSE_FIELDS', '_CONTROL', 'CONTEXT_TOKENS', 'MAX_RESPONSE',
])
def test_effective_protocol_changes_cannot_reuse_an_old_plan(
        tmp_path, adapter, monkeypatch, setting):
    calls = spy_build(monkeypatch)
    value = make_job(tmp_path, adapter, 'A first paragraph. ' + 'Long source prose. ' * 100)
    state.validate_translation_job(value)
    if setting == '_NAMES':
        monkeypatch.setitem(adapter._NAMES, 'uk', 'Ukrainian language')
    elif setting == '_CONTROL':
        monkeypatch.setattr(adapter, setting, re.compile('A first'))
    elif setting in ('_SYSTEM', 'PROTOCOL'):
        monkeypatch.setattr(adapter, setting, getattr(adapter, setting) + ' changed')
    elif setting == '_RESPONSE_FIELDS':
        monkeypatch.setattr(adapter, setting, adapter._RESPONSE_FIELDS + ('extra',))
    elif setting == 'MAX_PROMPT_TOKENS':
        monkeypatch.setattr(adapter, setting, 1250)
    else:
        monkeypatch.setattr(adapter, setting, getattr(adapter, setting) - 1)
    if setting in ('CONTEXT_TOKENS', 'MAX_RESPONSE'):
        state.validate_translation_job(value)
    else:
        with pytest.raises(ValueError):
            state.validate_translation_job(value)
    assert len(calls) == 2


def test_mutable_callable_closure_is_not_hidden_by_an_existing_hit(
        tmp_path, adapter, monkeypatch):
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    original = adapter.wire
    settings = {'seed': 42}
    def changed(*args):
        body = original(*args)
        body['seed'] = settings['seed']
        return body
    monkeypatch.setattr(adapter, 'wire', changed)
    calls = spy_build(monkeypatch)
    state.validate_translation_job(value)
    state.validate_translation_job(value)
    assert len(calls) == 2
    settings['seed'] = 43
    with pytest.raises(ValueError, match='approval'):
        state.validate_translation_job(value)
    assert len(calls) == 3


def test_replaced_request_fingerprint_cannot_reuse_old_hashes(tmp_path, adapter, monkeypatch):
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    request_type = (providers.Qwen3TranslationRequest if adapter is translation_qwen3
                    else providers.QwenTranslationRequest)
    monkeypatch.setattr(request_type, 'fingerprint', lambda self, profile: '0' * 64)
    with pytest.raises(ValueError, match='approval'):
        state.validate_translation_job(value)


@pytest.mark.parametrize('field,new_value', [
    ('name', 'Changed profile'), ('id', 'changed-profile'),
    ('endpoint', 'http://127.0.0.1:18091'),
])
def test_profile_identity_changes_are_not_hidden(tmp_path, adapter, field, new_value):
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    value['profile'][field] = new_value
    with pytest.raises(ValueError, match='approval'):
        state.validate_translation_job(value)


@pytest.mark.parametrize('change', ['reverse-languages', 'auto', 'glossary'])
def test_languages_and_glossary_are_current_inputs(tmp_path, adapter, change):
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    if change == 'reverse-languages':
        value.update(source_language='uk', target_language='en')
    elif change == 'auto':
        value['source_language'] = 'auto'
    else:
        value['glossary'] = 'not-supported'
    with pytest.raises(ValueError):
        state.validate_translation_job(value)


@pytest.mark.parametrize('damage', [
    'source-hash', 'output-hash', 'index', 'operation', 'request-hash',
    'response-hash', 'detection', 'literal', 'extra-field', 'missing-tail',
])
def test_every_accepted_receipt_is_rechecked_after_a_hit(tmp_path, adapter, damage):
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    complete(value)
    state.validate_translation_job(value)
    parts, mask = state.job_parts(value)
    row = value['receipts'][next(index for index, remote in enumerate(mask) if remote)]
    if damage == 'source-hash':
        row['source_sha256'] = '0' * 64
    elif damage == 'output-hash':
        row['translation_sha256'] = '0' * 64
    elif damage == 'index':
        row['index'] += 1
    elif damage == 'operation':
        row['operation_id'] = 'f' * 32 + '_0'
    elif damage == 'request-hash':
        row['request_hash'] = '0' * 64
    elif damage == 'response-hash':
        row['response_sha256'] = 'not-a-hash'
    elif damage == 'detection':
        row['detected_source'] = 'en'
    elif damage == 'literal':
        row = value['receipts'][next(index for index, remote in enumerate(mask) if not remote)]
        row['text'] += 'changed'
        row['translation_sha256'] = state.text_hash(row['text'])
    elif damage == 'extra-field':
        row['extra'] = 'not admitted'
    else:
        value['receipts'].pop()
    with pytest.raises(ValueError):
        state.validate_translation_job(value)


@pytest.mark.parametrize('damage', [
    'source-hash', 'approval', 'job-id', 'budget', 'pending', 'status', 'structure',
])
def test_checkpoint_admission_remains_fresh_after_a_hit(tmp_path, adapter, damage):
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    complete(value)
    state.validate_translation_job(value)
    if damage == 'source-hash':
        value['source_sha256'] = '0' * 64
    elif damage == 'approval':
        value['approval']['request_hashes'][0] = '0' * 64
    elif damage == 'job-id':
        value['id'] = 'f' * 32
    elif damage == 'budget':
        value['approval']['budget_micros'] = 1
    elif damage == 'pending':
        value['pending'] = {'index': 0, 'operation_id': value['id'] + '_0'}
    elif damage == 'status':
        value['status'] = 'queued'
    else:
        value['structure']['documents'][0]['sections'][0]['origin'] = {'bad': 'shape'}
    with pytest.raises(ValueError):
        state.validate_translation_job(value)


def test_entry_limit_evicts_without_changing_validation(tmp_path, adapter, monkeypatch):
    monkeypatch.setattr(state, '_QWEN_PLAN_ENTRIES', 2)
    calls = spy_build(monkeypatch)
    values = [make_job(tmp_path, adapter, 'Distinct source ' + str(index) + '.')
              for index in range(3)]
    for value in values:
        state.validate_translation_job(value)
    assert len(state._QWEN_PLANS) == 2 and len(calls) == 3
    state.validate_translation_job(values[0])
    assert len(calls) == 4 and len(state._QWEN_PLANS) == 2


def test_total_byte_budget_evicts_and_is_accounted(tmp_path, adapter, monkeypatch):
    first = make_job(tmp_path, adapter, 'Distinct source one.')
    second = make_job(tmp_path, adapter, 'Distinct source two.')
    state.validate_translation_job(first)
    weight = state._QWEN_PLANS_BYTES
    assert weight > 0
    monkeypatch.setattr(state, '_QWEN_PLAN_BYTES', 2 * weight - 1)
    state.validate_translation_job(second)
    assert len(state._QWEN_PLANS) == 1
    assert state._QWEN_PLANS_BYTES == sum(row[1] for row in state._QWEN_PLANS.values())
    assert state._QWEN_PLANS_BYTES <= state._QWEN_PLAN_BYTES


def test_oversized_derivation_uses_the_unchanged_uncached_path(tmp_path, adapter, monkeypatch):
    monkeypatch.setattr(state, '_QWEN_PLAN_BYTES', 1)
    calls = spy_build(monkeypatch)
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    state.validate_translation_job(value)
    assert len(calls) == 2 and not state._QWEN_PLANS and state._QWEN_PLANS_BYTES == 0


def test_custom_string_input_is_not_retained_in_the_cache(tmp_path, adapter, monkeypatch):
    class CustomText(str):
        pass
    calls = spy_build(monkeypatch)
    value = make_job(tmp_path, adapter)
    value['source_text'] = CustomText(value['source_text'])
    state.validate_translation_job(value)
    state.validate_translation_job(value)
    assert len(calls) == 2 and not state._QWEN_PLANS


def test_old_and_new_protocols_never_share_a_plan(tmp_path):
    values = [make_job(tmp_path, adapter) for adapter in (translation_qwen, translation_qwen3)]
    for value in values:
        state.validate_translation_job(value)
    assert len(state._QWEN_PLANS) == 2
    plans = [row[0] for row in state._QWEN_PLANS.values()]
    assert plans[0][:2] == plans[1][:2] and plans[0][2] != plans[1][2]


def test_cached_plan_does_not_accept_modified_checkpoint_file(tmp_path, adapter):
    value = complete(make_job(tmp_path, adapter))
    store = state.TranslationStore(tmp_path)
    store.save(value, new=True)
    assert store.load(value['id'])['receipts'] == value['receipts']
    path = store.path(value['id'])
    changed = json.loads(path.read_text(encoding='utf-8'))
    changed['receipts'][0]['source_sha256'] = '0' * 64
    path.write_text(json.dumps(changed), encoding='utf-8')
    with pytest.raises(ValueError, match='content'):
        store.load(value['id'])


def test_replaced_provider_class_cannot_hide_a_fresh_factory_refusal(
        tmp_path, adapter, monkeypatch):
    value = make_job(tmp_path, adapter)
    state.validate_translation_job(value)
    monkeypatch.setattr(providers, 'ProviderProfile', type('DifferentProfile', (), {}))
    with pytest.raises(ValueError, match='typed Google Translation profile'):
        state.validate_translation_job(value)
