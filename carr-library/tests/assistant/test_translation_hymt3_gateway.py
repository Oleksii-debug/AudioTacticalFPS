"""Actual ledger and private-journal contracts; no model, socket or native runtime."""
from copy import deepcopy
from hashlib import sha256
import json
import socket

import pytest

from carr_library.assistant import translation_hymt3 as hy
from carr_library.assistant import translation_hymt3_protocol as wire
from carr_library.providers import (
    BudgetLedger, DirectTransport, HYMT3_TRANSLATION_PROVIDER,
    HyMT3TranslationRequest, JobApproval, ProviderError, ProviderGateway,
    ProviderProfile, decode_translation_response, translation_request)

TEXT = 'Keep A-17.\r\nДругий рядок.'
OUTPUT = 'Збережіть A-17.\r\nДругий рядок.'
IDS = [127958, 90, 91, 127962]
META = {
    'vocabulary_size': 128167, 'control_ids': dict(wire.CONTROL_IDS),
    'raw_special_token_ids': list(range(127957, 128166)),
    'named_runtime_tokens': {**wire.CONTROL_IDS, '<|endoftext|>': 127957,
                             '<|extra_5|>': 127967},
}


def completion(text=TEXT, output=OUTPUT, ids=IDS):
    return dict(index=0, content=output, model=wire.FAMILY,
        prompt=wire.prompt(text, 'en', 'uk'), stop=True, stop_type='eos',
        stopping_word='', truncated=False, tokens_evaluated=len(ids),
        tokens_predicted=7,
        generation_settings=dict(wire.SAMPLING, max_tokens=768,
                                 ignore_eos=False, stream=False, stop=[]),
        timings=dict(prompt_n=len(ids), prompt_ms=40.0,
            prompt_per_token_ms=40.0 / len(ids),
            prompt_per_second=1000.0 / 40 * len(ids),
            predicted_n=7, predicted_ms=100.0,
            predicted_per_token_ms=100.0 / 7, predicted_per_second=70.0))


class Transport:
    def __init__(self):
        self.calls = []
        self.token_raw = wire.encode({'tokens': IDS})
        self.completion_raw = wire.encode(completion())
        self.before = lambda *args: None

    def post(self, profile, route, payload, headers, **options):
        assert profile.endpoint == wire.ORIGIN and headers == {}
        assert set(options) == {'cancelled', 'observe_body'}
        raw = self.token_raw if route == '/tokenize' else self.completion_raw
        expected = (wire.tokenize_request(TEXT, 'en', 'uk') if route == '/tokenize'
                    else wire.request(IDS, META))
        assert payload == wire.encode(expected)
        self.calls.append((route, payload))
        self.before(route, payload, options)
        options['observe_body'](raw, True)
        return raw


@pytest.fixture
def scene(tmp_path, monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo',
        lambda *args, **kwargs: pytest.fail('No socket in these inert gateway contracts.'))
    binding = dict(id='a' * 32, name='Локальна машинна чернетка',
        engine=hy.ENGINE, manifest_path=str(tmp_path / 'модель' / 'hymt3.json'),
        manifest_sha256='1' * 64, enabled=True)
    profile = ProviderProfile(binding['id'], 'Explicit review-only Hy3',
        HYMT3_TRANSLATION_PROVIDER, hy.ORIGIN, hy.MODEL, ('translation',), local=True)
    request = translation_request(profile, TEXT, 'en', 'uk', runtime_binding=binding)
    approval = JobApproval('b' * 32, profile.fingerprint, (request.fingerprint(profile),),
        budget_micros=0, max_calls=1, mode='LOCAL_ONLY', allow_loopback=True)
    transport = Transport()
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    gateway = ProviderGateway(ledger, transport=transport)
    snapshots, checks = [], []
    context = hy.GatewayContext(binding, META, lambda: checks.append('owned-checkpoint'))

    def retain(value):
        snapshots.append(value)

    return dict(binding=binding, profile=profile, request=request, approval=approval,
        transport=transport, ledger=ledger, gateway=gateway, context=context,
        snapshots=snapshots, checks=checks, retain=retain, operation=approval.job_id + '_0')


def perform(scene, **changes):
    options = dict(approval=scene['approval'], operation_id=scene['operation'],
        estimated_micros=0, local_context=scene['context'],
        retain_original=scene['retain'])
    options.update(changes)
    return scene['gateway'].perform(scene['profile'], scene['request'], **options)


def test_two_real_ledger_wires_are_one_approved_operation_and_exact_originals(scene):
    raw = perform(scene)
    result = decode_translation_response(scene['request'], raw, profile=scene['profile'])
    assert result['text'] == OUTPUT and result['detected_source'] is None
    assert [route for route, _ in scene['transport'].calls] == ['/tokenize', '/completion']
    rows = scene['ledger'].report(scene['approval'].job_id)
    assert len(rows) == 1 and rows[0]['state'] == 'complete'
    assert rows[0]['request_hash'] == scene['request'].fingerprint(scene['profile'])
    assert rows[0]['output_sha256'] == sha256(raw).hexdigest()
    assert rows[0]['estimate_micros'] == 0
    journal = result['originals']
    assert journal == json.loads(raw) == scene['snapshots'][-1]
    assert hy.unpack(journal['tokenize_response'], maximum=wire.MAX_RESPONSE) == scene['transport'].token_raw
    assert hy.unpack(journal['completion_response'], maximum=wire.MAX_RESPONSE) == scene['transport'].completion_raw
    assert journal['failure'] is None and journal['phase'] == 'complete'
    assert scene['checks']
    assert [item['phase'] for item in scene['snapshots']] == [
        'intent', 'tokenize-observed', 'completion-intent',
        'completion-observed', 'complete']
    second = scene['snapshots'][2]
    assert second['completion_response'] is None
    assert hy.unpack(second['completion_request'], maximum=hy.MAX_REQUEST_BYTES) == scene['transport'].calls[1][1]


def test_original_journal_is_durable_before_second_send_and_not_mutable_by_retainer(scene, tmp_path):
    path = tmp_path / 'private.json'
    saved = []

    def retain(value):
        path.write_bytes(hy.canonical(hy.padded_journal(value)))
        saved.append(path.read_bytes())
        value['runtime']['name'] = 'Changed observer-owned copy'
        value['metadata']['raw_special_token_ids'].clear()

    def before(route, payload, options):
        current = json.loads(path.read_bytes())
        journal = hy.validate_padding(current)
        assert journal['runtime'] == scene['binding']
        if route == '/completion':
            assert journal['phase'] == 'completion-intent'
            assert hy.unpack(journal['tokenize_response'], maximum=wire.MAX_RESPONSE) == scene['transport'].token_raw
            assert hy.unpack(journal['completion_request'], maximum=hy.MAX_REQUEST_BYTES) == payload

    scene['transport'].before = before
    raw = perform(scene, retain_original=retain)
    assert json.loads(raw)['runtime'] == scene['binding']
    assert {len(item) for item in saved} == {hy.MAX_JOURNAL_BYTES + 22}
    assert b'"padding":"0' in saved[0]
    assert all(b'padding' not in payload for _, payload in scene['transport'].calls)


@pytest.mark.parametrize('raw', [b'\xff\x00original', b'{"tokens":[127958,true,127962]}',
                                b'{"tokens":[127958,127967,127962]}'])
def test_bad_tokenizer_body_remains_exact_private_bytes_and_prevents_completion(scene, raw):
    scene['transport'].token_raw = raw
    with pytest.raises(ValueError):
        perform(scene)
    assert [route for route, _ in scene['transport'].calls] == ['/tokenize']
    saved = scene['snapshots'][-1]
    assert hy.unpack(saved['tokenize_response'], maximum=wire.MAX_RESPONSE) == raw
    assert saved['completion_request'] is None and saved['completion_response'] is None
    assert saved['failure'] is not None
    assert scene['ledger'].report(scene['approval'].job_id)[0]['state'] == 'uncertain'
    count = len(scene['transport'].calls)
    with pytest.raises(ProviderError):
        perform(scene)
    assert len(scene['transport'].calls) == count


def test_bad_completion_body_is_not_accepted_and_both_wires_survive(scene):
    original = b'not UTF8: \xff\xfe\x80'
    scene['transport'].completion_raw = original
    with pytest.raises(ValueError):
        perform(scene)
    last = scene['snapshots'][-1]
    assert last['phase'] == 'completion-observed'
    assert hy.unpack(last['completion_response'], maximum=wire.MAX_RESPONSE) == original
    assert hy.unpack(last['tokenize_response'], maximum=wire.MAX_RESPONSE) == scene['transport'].token_raw
    assert scene['ledger'].report(scene['approval'].job_id)[0]['state'] == 'uncertain'
    with pytest.raises(ValueError):
        hy.decode_journal(hy.canonical(last), text=TEXT, source='en', target='uk',
            profile_sha256=scene['profile'].fingerprint,
            request_sha256=scene['request'].fingerprint(scene['profile']))


@pytest.mark.parametrize('phase', ['intent', 'tokenize-observed', 'completion-intent'])
def test_failed_original_checkpoint_never_allows_the_next_wire(scene, phase):
    failure = OSError('original private checkpoint failure')

    def retain(value):
        if value['phase'] == phase and value['failure'] is None:
            raise failure
        scene['snapshots'].append(value)

    with pytest.raises(OSError) as caught:
        perform(scene, retain_original=retain)
    assert caught.value is failure
    expected = [] if phase == 'intent' else ['/tokenize']
    assert [route for route, _ in scene['transport'].calls] == expected
    state = scene['ledger'].report(scene['approval'].job_id)[0]['state']
    assert state == ('cancelled_before_send' if phase == 'intent' else 'uncertain')


def test_original_storage_failure_survives_secondary_retention_and_ledger_error(scene, monkeypatch):
    original = OSError('first private write')
    finish = scene['ledger']._finish_locked

    def retain(value):
        if value['failure'] is not None:
            raise RuntimeError('later private write')
        if value['phase'] == 'tokenize-observed':
            raise original

    def failing_finish(identity, *, output_sha256=None):
        finish(identity, output_sha256=output_sha256)
        raise RuntimeError('later ledger close')

    monkeypatch.setattr(scene['ledger'], '_finish_locked', failing_finish)
    with pytest.raises(OSError) as caught:
        perform(scene, retain_original=retain)
    assert caught.value is original
    assert len(caught.value.__notes__) == 2
    assert [route for route, _ in scene['transport'].calls] == ['/tokenize']
    assert scene['ledger'].report(scene['approval'].job_id)[0]['state'] == 'uncertain'


def test_partial_returned_body_is_retained_without_a_complete_response_claim(scene, monkeypatch):
    partial = b'{"tokens":[127958,\xff'
    original = OSError('finite synthetic transport interrupted')

    def post(profile, route, payload, headers, **options):
        scene['transport'].calls.append((route, payload))
        options['observe_body'](partial, False)
        raise original

    monkeypatch.setattr(scene['transport'], 'post', post)
    with pytest.raises(OSError) as caught:
        perform(scene)
    assert caught.value is original
    last = scene['snapshots'][-1]
    assert last['tokenize_complete'] is False
    assert hy.unpack(last['tokenize_response'], maximum=wire.MAX_RESPONSE) == partial
    assert last['completion_request'] is None
    assert scene['ledger'].report(scene['approval'].job_id)[0]['state'] == 'uncertain'


@pytest.mark.parametrize('kind', ['missing', 'duplicate', 'different', 'not-complete'])
def test_exchange_cannot_bypass_or_rewrite_the_original_body_observation(scene, monkeypatch, kind):
    def post(profile, route, payload, headers, **options):
        scene['transport'].calls.append((route, payload))
        raw = scene['transport'].token_raw
        if kind != 'missing':
            options['observe_body'](raw, kind != 'not-complete')
        if kind == 'duplicate':
            options['observe_body'](raw, True)
        return raw + b' ' if kind == 'different' else raw

    monkeypatch.setattr(scene['transport'], 'post', post)
    with pytest.raises(ValueError):
        perform(scene)
    assert len(scene['transport'].calls) == 1
    assert scene['ledger'].report(scene['approval'].job_id)[0]['state'] == 'uncertain'


def test_stop_after_complete_body_keeps_originals_but_not_a_complete_ledger_claim(scene):
    stop = [False]

    def retain(value):
        scene['snapshots'].append(value)
        if value['phase'] == 'complete':
            stop[0] = True

    with pytest.raises(InterruptedError):
        perform(scene, retain_original=retain, cancelled=lambda: stop[0])
    last = scene['snapshots'][-1]
    assert last['phase'] == 'completion-observed' and last['failure']['type'] == 'InterruptedError'
    assert hy.unpack(last['completion_response'], maximum=wire.MAX_RESPONSE) == scene['transport'].completion_raw
    assert scene['ledger'].report(scene['approval'].job_id)[0]['state'] == 'uncertain'


def test_declared_languages_are_static_local_data_without_runtime_or_network(scene):
    request = translation_request(scene['profile'], operation='languages')
    approval = JobApproval('c' * 32, scene['profile'].fingerprint,
        (request.fingerprint(scene['profile']),), max_calls=1,
        mode='LOCAL_ONLY', allow_loopback=True)
    raw = scene['gateway'].perform(scene['profile'], request, approval=approval,
        operation_id=approval.job_id, estimated_micros=0)
    assert raw == hy.language_response()
    decoded = decode_translation_response(request, raw, profile=scene['profile'])
    assert decoded == {'languages': hy.languages()}
    # The actual translation service consumes this exact directional schema.
    from carr_library.assistant.translation_local import require_pair
    rows = decoded['languages']
    assert require_pair(rows, 'en', 'uk') is rows
    assert require_pair(rows, 'uk', 'en') is rows
    for source, target in (('en', 'en'), ('uk', 'uk'), ('en', 'fr')):
        with pytest.raises(ValueError):
            require_pair(rows, source, target)
    assert scene['transport'].calls == [] and scene['checks'] == []
    assert scene['ledger'].report(approval.job_id)[0]['state'] == 'complete'
    with pytest.raises(ProviderError):
        scene['gateway'].perform(scene['profile'], request, approval=approval,
            operation_id='d' * 32, estimated_micros=0, local_context=scene['context'])


def test_typed_intent_binds_runtime_source_pair_and_refuses_foreign_approval(scene):
    changes = [
        dict(text='A different A-17.'),
        dict(text=TEXT, source='uk', target='en'),
        dict(text=TEXT, runtime_binding={**scene['binding'], 'manifest_sha256': '2' * 64}),
    ]
    original = scene['request'].fingerprint(scene['profile'])
    for change in changes:
        options = dict(text=TEXT, source='en', target='uk', runtime_binding=scene['binding'])
        options.update(change)
        request = translation_request(scene['profile'], **options)
        assert request.fingerprint(scene['profile']) != original
        with pytest.raises(ProviderError):
            scene['gateway'].perform(scene['profile'], request, approval=scene['approval'],
                operation_id=scene['operation'], estimated_micros=0,
                local_context=scene['context'], retain_original=scene['retain'])
    assert scene['transport'].calls == []
    assert scene['ledger'].report(scene['approval'].job_id) == []


def test_owner_context_is_required_deep_copied_and_revocable(scene):
    for options in (dict(local_context=None), dict(retain_original=None)):
        with pytest.raises(ProviderError):
            perform(scene, **options)
    assert scene['ledger'].report(scene['approval'].job_id) == []
    binding = scene['context'].binding
    binding['manifest_sha256'] = '3' * 64
    metadata = scene['context'].metadata
    metadata['control_ids']['<|eos|>'] = 3
    assert scene['context'].binding == scene['binding']
    assert scene['context'].metadata == META
    scene['context'].invalidate()
    with pytest.raises(PermissionError):
        perform(scene)
    assert scene['ledger'].report(scene['approval'].job_id) == []
    assert scene['transport'].calls == []


def test_padding_and_base64_have_exact_bounds_and_do_not_normalize_bad_bytes(scene):
    journal = hy.new_journal(profile_sha256=scene['profile'].fingerprint,
        request_sha256=scene['request'].fingerprint(scene['profile']),
        binding=scene['binding'], metadata=META, text=TEXT, source='en', target='uk')
    wrapped = hy.padded_journal(journal)
    assert len(hy.canonical(wrapped)) == hy.MAX_JOURNAL_BYTES + 22
    assert hy.validate_padding(wrapped) == journal
    for changed in ({**wrapped, 'padding': wrapped['padding'] + '0'},
                    {**wrapped, 'padding': wrapped['padding'][:-1]},
                    {**wrapped, 'padding': 'x' + wrapped['padding'][1:]}):
        with pytest.raises(ValueError):
            hy.validate_padding(changed)
    raw = b'\x00\xff\xfe original \r\n'
    packed = hy.pack(raw, maximum=len(raw))
    assert hy.unpack(packed, maximum=len(raw)) == raw
    for changed in ({**packed, 'bytes': True}, {**packed, 'sha256': '0' * 64},
                    {**packed, 'body': packed['body'] + '\n'}):
        with pytest.raises(ValueError):
            hy.unpack(changed, maximum=len(raw))
    with pytest.raises(ValueError):
        hy.pack(raw, maximum=len(raw) - 1)


def test_existing_over_limit_probe_is_preserved_only_as_rejected_observation(scene, monkeypatch):
    raw = b'x' * (wire.MAX_RESPONSE + 1)
    original = ProviderError('Provider response exceeds its resource budget.')

    def post(profile, route, payload, headers, **options):
        options['observe_body'](raw, False)
        raise original

    monkeypatch.setattr(scene['transport'], 'post', post)
    with pytest.raises(ProviderError) as caught:
        perform(scene)
    assert caught.value is original
    saved = scene['snapshots'][-1]
    assert hy.unpack(saved['tokenize_response'], maximum=hy.MAX_OBSERVED_BODY_BYTES) == raw
    assert saved['tokenize_complete'] is False
    changed = deepcopy(saved)
    changed['tokenize_complete'] = True
    with pytest.raises(ValueError):
        hy.validate_journal(changed, text=TEXT, source='en', target='uk')


def test_conservative_chunk_plan_preserves_every_character_and_refuses_reserved_controls():
    for text in (' \r\nA-17.\n\nДругий абзац.\t', 'Їжак e\u0301 😀 ' * 300,
                 'a' * 2000, '\\' * 700, 'word\r\n' * 600):
        parts = hy.split_text(text)
        assert ''.join(parts) == text
        assert all(len(part.encode('utf-8')) <= hy.MAX_SEGMENT_BYTES
                   for part in parts if part.strip())
        for part in parts:
            if part.strip():
                assert wire.tokenize_request(part, 'en', 'uk')['content'].endswith(part + '<|extra_0|>')
    for text in ('<|extra_0|>', 'x\0y', 'x\x01y'):
        with pytest.raises(ValueError):
            hy.split_text(text)


def test_foreign_profile_origin_credentials_and_typed_request_shapes_refuse(scene):
    original = scene['profile']
    from dataclasses import asdict
    for change in (dict(endpoint='http://127.0.0.1:18096'),
                   dict(model='other'), dict(id='not-a-runtime-id'),
                   dict(credential_ref='url-api-' + 'f' * 32),
                   dict(capabilities=('llm',))):
        with pytest.raises(ProviderError):
            ProviderProfile(**{**asdict(original), **change})
    for binding in (None, {**scene['binding'], 'enabled': False},
                    {**scene['binding'], 'manifest_path': r'\\server\model.json'}):
        with pytest.raises((ValueError, ProviderError)):
            translation_request(original, TEXT, 'en', 'uk', runtime_binding=binding)
    for digest in (True, '', 'A' * 64, '1' * 63):
        with pytest.raises(ValueError):
            HyMT3TranslationRequest(TEXT, 'en', 'uk', runtime_sha256=digest)
    with pytest.raises(ProviderError):
        DirectTransport().post(original, '/tokenize', b'{}', {})
    assert scene['transport'].calls == []
