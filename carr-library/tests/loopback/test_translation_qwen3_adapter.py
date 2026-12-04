"""Qwen3 synthetic protocol controls through the real gateway; no model quality claim."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import struct
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import translation_qwen3 as qwen
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_state import job_parts, validate_translation_job
from carr_library.assistant.translation_structure import capture_text
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile,
                                    ProviderError, translation_request)


def profile(**changes):
    return ProviderProfile(**(dict(id='qwen3-translator', name='Synthetic Qwen3 protocol',
        provider=qwen.ADAPTER, endpoint='http://127.0.0.1:18090', model=qwen.MODEL,
        capabilities=('translation',), local=True) | changes))


def discovery():
    # Shape captured from the actual pinned b6000 /v1/models endpoint. Its
    # empty digest does not attest GGUF bytes; those are verified separately.
    return {'models': [{'name': qwen.MODEL, 'model': qwen.MODEL,
        'modified_at': '', 'size': '', 'digest': '', 'type': 'model',
        'description': '', 'tags': [''], 'capabilities': ['completion'], 'parameters': '',
        'details': {'parent_model': '', 'format': 'gguf', 'family': '',
            'families': [''], 'parameter_size': '', 'quantization_level': ''}}],
        'object': 'list', 'data': [{'id': qwen.MODEL, 'object': 'model',
            'created': 1796265091, 'owned_by': 'llamacpp',
            'meta': {'vocab_type': 2, 'n_vocab': 152064, 'n_ctx_train': 131072,
                'n_embd': 3584, 'n_params': 7615616512, 'size': 4677120000}}]}


def reply(body):
    # This echo is deliberately synthetic. It checks retention and protocol only.
    source_json = body['prompt'].split('<|im_start|>user\n', 1)[1].split('<|im_end|>\n', 1)[0]
    source = json.loads(source_json)['source_text']
    content = json.dumps({'translation': source}, ensure_ascii=False)
    return {'index': 0, 'content': content, 'model': qwen.MODEL, 'prompt': body['prompt'],
        'stop': True, 'stop_type': 'eos', 'stopping_word': '', 'truncated': False,
        'tokens_evaluated': 100, 'tokens_predicted': 80,
        'generation_settings': {'max_tokens': body['n_predict'], 'seed': body['seed'],
            'temperature': struct.unpack('!f', struct.pack('!f', body['temperature']))[0],
            'top_k': body['top_k'],
            'top_p': struct.unpack('!f', struct.pack('!f', body['top_p']))[0],
            'min_p': body['min_p'], 'repeat_penalty': body['repeat_penalty'],
            'ignore_eos': body['ignore_eos'], 'stream': body['stream'], 'stop': body['stop']}}


@pytest.fixture
def local(tmp_path):
    state = SimpleNamespace(calls=[], mutate=lambda value: value, entered=Event(), release=Event(), quiet=False)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def send(self, value):
            raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass
        def do_GET(self):
            state.calls.append(('GET', self.path, None))
            assert self.path == '/v1/models'
            self.send(discovery())
        def do_POST(self):
            assert self.path == '/completion'
            assert not self.headers.get('Authorization')
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            state.calls.append(('POST', self.path, body))
            state.entered.set()
            if state.quiet:
                assert state.release.wait(5)
            self.send(state.mutate(reply(body)))
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    app = LibraryApp(tmp_path / 'library')
    profiles = ProfileStore(app.root / 'api-connections.json')
    selected = profiles.save(profile(endpoint=f'http://127.0.0.1:{server.server_port}'))
    service = TranslationService(app.root, profiles=profiles,
        gateway=ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite')))
    assert not state.calls
    service.refresh_languages(selected, approval=language_approval(selected))
    try:
        yield SimpleNamespace(app=app, service=service, profile=selected, state=state)
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()
        thread.join(3)
        assert not thread.is_alive()


def submit(local, text, *, structure=None):
    permit = translation_approval(local.profile, text, 'en', 'uk', 0, structure=structure)
    return local.service.submit(local.profile, text, 'en', 'uk', approval=permit, structure=structure)


def test_real_gateway_checkpoint_reopen_and_structured_export_keep_all_source(local, tmp_path):
    original = '# Title\r\n\r\n' + ('A sentence about QX-17 and A_B-09. ' * 160) + '\r\n\r\n```text\n<|im_start|> literal\n```\n'
    document = capture_text(original, markdown=True)
    identity = submit(local, original, structure=document)
    initial = local.service.jobs.load(identity)
    assert initial['schema'] == 'carr-translation-job/7'
    parts, mask = job_parts(initial)
    assert ''.join(parts) == original and sum(mask) > 2
    assert initial['approval']['mode'] == 'LOCAL_ONLY' and initial['approval']['budget_micros'] == 0
    for part, remote in zip(parts, mask):
        if remote:
            wire = qwen.wire(part, 'en', 'uk')
            assert len(wire['prompt'].encode('utf-8')) + 64 <= qwen.MAX_PROMPT_TOKENS
    stopped = Event()
    result = local.service.resume(identity, cancelled=stopped.is_set,
        progress=lambda *args: stopped.set() if len(local.state.calls) > 1 else None)
    assert result['status'] == 'paused'
    saved = local.service.jobs.load(identity)
    assert saved['receipts'] and len(saved['receipts']) < len(parts)
    accepted = deepcopy(saved['receipts'])
    reopened = TranslationService(local.app.root)
    assert reopened.resume(identity)['status'] == 'complete'
    complete = reopened.jobs.load(identity)
    assert complete['receipts'][:len(accepted)] == accepted
    assert ''.join(row['text'] for row in complete['receipts']) == original
    calls = len(local.state.calls)
    assert reopened.resume(identity)['status'] == 'complete' and len(local.state.calls) == calls
    output = tmp_path / 'export'
    reopened.export(identity, output)
    assert (output / 'original.txt').read_bytes() == original.encode()
    assert (output / 'translated.txt').read_bytes() == original.encode()
    structured = json.loads((output / 'structured-translation.json').read_text())
    assert ''.join(s['translated'] for d in structured['documents'] for s in d['sections']) == original
    report = json.loads((output / 'translation-provenance.json').read_text())
    assert report['automated_translation_quality'] == 'not independently qualified'
    assert report['local_runtime_identity'] == 'not attested by the local API'
    assert not report['quotation_authority'] and 'Qwen' in report['local_protocol']
    assert len([c for c in local.state.calls if c[0] == 'POST']) == sum(mask)
    for _, _, body in local.state.calls[1:]:
        assert body['temperature'] == 0.7 and body['seed'] == 42 and not body['stream']
        assert body['top_p'] == 0.8 and body['top_k'] == 20 and body['min_p'] == 0
        assert body['n_predict'] == qwen.MAX_OUTPUT_TOKENS


def test_quiet_native_http_cancellation_keeps_uncertain_intent_and_never_retries(local):
    identity = submit(local, 'One exact original QX-17.')
    local.state.quiet = True
    stopped, errors = Event(), []
    def run():
        try:
            local.service.resume(identity, cancelled=stopped.is_set)
        except Exception as exc:
            errors.append(exc)
    worker = Thread(target=run)
    worker.start()
    assert local.state.entered.wait(3)
    start = monotonic()
    stopped.set()
    worker.join(2)
    assert not worker.is_alive() and monotonic() - start < 2
    assert errors and isinstance(errors[0], ProviderError)
    saved = local.service.jobs.load(identity)
    assert saved['pending'] is not None and not saved['receipts']
    count = len(local.state.calls)
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    assert len(local.state.calls) == count


@pytest.mark.parametrize('damage', [
    lambda r: r.update(stop_type='limit'),
    lambda r: r.update(truncated=True),
    lambda r: r.update(stop_type='word'),
    lambda r: r.update(prompt='omitted source'),
    lambda r: r.update(tokens_evaluated=2049),
    lambda r: r.update(tool_calls=[]),
    lambda r: r.update(refusal='No'),
    lambda r: r.update(model='another-model'),
])
def test_incomplete_or_unbound_response_cannot_become_accepted_receipt(local, damage):
    def mutate(value):
        damage(value)
        return value
    local.state.mutate = mutate
    identity = submit(local, 'Exact QX-17 source.')
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    saved = local.service.jobs.load(identity)
    assert saved['pending'] is not None and not saved['receipts']
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    assert len(local.state.calls) == 2


def test_protocol_and_prompt_bytes_are_part_of_fresh_approval(local, monkeypatch):
    identity = submit(local, 'Original.')
    saved = local.service.jobs.load(identity)
    monkeypatch.setattr(qwen, '_SYSTEM', qwen._SYSTEM + ' Added instruction.')
    with pytest.raises(ValueError, match='approval'):
        validate_translation_job(saved)
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('changes', [
    {'endpoint': 'https://example.org'}, {'endpoint': 'http://localhost:18090'},
    {'endpoint': 'http://127.0.0.1:18090/v1'}, {'local': False},
    {'model': 'different'}, {'capabilities': ('llm',)}, {'credential_ref': 'url-api-' + 'a' * 32},
])
def test_profile_scope_is_explicit_local_and_model_bound(changes):
    with pytest.raises(ValueError):
        profile(**changes)


def test_detection_glossary_credentials_price_and_old_schema_are_not_reused(local):
    for source, target in [('auto', 'uk'), ('uk', 'uk'), ('de', 'en')]:
        with pytest.raises(ValueError):
            translation_request(local.profile, 'Text', source, target)
    with pytest.raises(ValueError):
        translation_request(local.profile, 'Text', 'en', 'uk', glossary='not-supported')
    with pytest.raises(ValueError):
        local.service.profiles.save(local.profile, secret='must-not-be-saved')
    with pytest.raises(ValueError):
        translation_approval(local.profile, 'Text', 'en', 'uk', 1)
    identity = submit(local, 'Text')
    saved = local.service.jobs.load(identity)
    saved['schema'] = 'carr-translation-job/4'
    with pytest.raises(ValueError):
        validate_translation_job(saved)
    assert len(local.state.calls) == 1


def test_identifier_change_is_refused_without_postediting():
    body = qwen.wire('Keep QX-17 and A_B-09.', 'en', 'uk')
    value = reply(body)
    content = json.dumps({'translation': 'Keep QX- 17 and A_B-09.'})
    value['content'] = content
    with pytest.raises(ValueError, match='identifier'):
        qwen.response(json.dumps(value).encode(), operation='text', text='Keep QX-17 and A_B-09.', source='en', target='uk')


@pytest.mark.parametrize('text', ['🙂' * 2000, 'Ґ' * 4000, 'a' * 5000, 'a\t\r\nb ' * 1000])
def test_context_chunking_preserves_unicode_and_control_whitespace(text):
    parts = qwen.split_text(text)
    assert ''.join(parts) == text
    for part in parts:
        if part.strip():
            assert len(qwen.wire(part, 'uk', 'en')['prompt'].encode()) + 64 <= qwen.MAX_PROMPT_TOKENS


@pytest.mark.parametrize('raw', [b'{"object":"list","object":"list","data":[]}', b'{"object":NaN}', b'\xff'])
def test_malformed_model_discovery_is_refused(raw):
    with pytest.raises((ValueError, UnicodeError)):
        qwen.response(raw, operation='languages')


@pytest.mark.parametrize('damage', [
    lambda r: r.pop('models'),
    lambda r: r['models'].append(deepcopy(r['models'][0])),
    lambda r: r['models'][0].update(model='another-model'),
    lambda r: r['models'][0].update(name='another-model'),
    lambda r: r['models'][0].update(capabilities=['embedding']),
    lambda r: r['data'][0].update(id='another-model'),
    lambda r: r['data'][0].update(meta=None),
    lambda r: r['data'][0]['meta'].update(n_ctx_train=2048),
])
def test_native_model_declarations_must_agree_before_languages_are_cached(damage):
    value = discovery()
    damage(value)
    with pytest.raises(ValueError):
        qwen.response(json.dumps(value).encode(), operation='languages')


@pytest.mark.parametrize('change', ['metadata', 'workspace'])
def test_qwen_backup_rejects_rehashed_history_that_disagrees_with_database(local, tmp_path, change):
    from carr_library.assistant.state import atomic_json
    from carr_library.assistant.translation_structure import source_text
    from carr_library.library_backup import create_backup
    from tests.storage.test_translation_structure_backup import selection
    app, workspace, book, document = selection(local.service)
    identity = submit(local, source_text(document), structure=document)
    job = deepcopy(local.service.jobs.load(identity))
    context = job['structure']['documents'][0]['context']
    if change == 'metadata':
        context['source_metadata']['author'] = 'Invented source author'
    else:
        context['source_anchor']['workspace'] = 'missing-workspace'
        for section in job['structure']['documents'][0]['sections']:
            if section['origin'] is not None:
                section['origin']['location']['workspace'] = 'missing-workspace'
    validate_translation_job(job)
    atomic_json(local.service.jobs.path(identity), job)
    target = tmp_path / 'refused-backup'
    with pytest.raises(ValueError, match='source|metadata'):
        create_backup(app, target)
    assert not target.exists() and len(local.state.calls) == 1


def test_qwen_complete_backup_retains_history_and_exports_without_model(local, tmp_path):
    from carr_library.assistant.translation_structure import source_text
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from tests.storage.test_translation_structure_backup import selection
    app, workspace, book, document = selection(local.service)
    identity = submit(local, source_text(document), structure=document)
    assert local.service.resume(identity)['status'] == 'complete'
    app.update_metadata(workspace, book['edition'], title='New title after translation')
    app.archive_workspace(workspace)
    backup, restored_root = tmp_path / 'backup', tmp_path / 'restored'
    checksum = create_backup(app, backup)
    verify_backup(backup, checksum)
    restore_backup(backup, restored_root, checksum)
    assert not (restored_root / 'api-connections.json').exists()
    assert not (restored_root / 'api-operations.sqlite').exists()
    calls = len(local.state.calls)
    restored = TranslationService(restored_root)
    restored.export(identity, tmp_path / 'restored-export')
    assert (tmp_path / 'restored-export/original.txt').read_bytes() == source_text(document).encode()
    assert (tmp_path / 'restored-export/translated.txt').read_bytes() == source_text(document).encode()
    assert restored.gateway.ledger.report(identity) == []
    assert len(local.state.calls) == calls


def test_qwen3_profile_cannot_claim_the_original_model_alias(local):
    from carr_library.assistant import translation_qwen as original
    with pytest.raises(ValueError, match='model alias'):
        profile(model=original.MODEL)
    with pytest.raises(ValueError, match='model alias'):
        ProviderProfile('old-model', 'Original Qwen2.5', original.ADAPTER,
            'http://127.0.0.1:18089', qwen.MODEL, ('translation',), local=True)
    assert len(local.state.calls) == 1


def test_qwen3_cache_and_job_cannot_be_relabelled_as_original_qwen(local):
    from carr_library.assistant.translation_state import validate_language_cache
    cache_path = local.service.jobs.cache_path(local.profile)
    original_bytes = cache_path.read_bytes()
    cache = json.loads(original_bytes)
    assert cache['schema'] == 'carr-translation-languages/6'
    cache['schema'] = 'carr-translation-languages/4'
    with pytest.raises(ValueError):
        validate_language_cache(cache)
    identity = submit(local, 'Exact new model source QX-17.')
    job = deepcopy(local.service.jobs.load(identity))
    assert job['schema'] == 'carr-translation-job/7'
    job['schema'] = 'carr-translation-job/5'
    with pytest.raises(ValueError):
        validate_translation_job(job)
    assert cache_path.read_bytes() == original_bytes and len(local.state.calls) == 1


@pytest.mark.parametrize('selected_new', [False, True])
def test_old_and_new_typed_requests_never_cross_an_approval_or_dispatch(tmp_path, selected_new):
    from carr_library.assistant import translation_qwen as original
    from carr_library.assistant.translation import language_approval
    original_profile = ProviderProfile('old-model', 'Original Qwen2.5', original.ADAPTER,
        'http://127.0.0.1:18089', original.MODEL, ('translation',), local=True)
    selected, other = (profile(), original_profile) if selected_new else (original_profile, profile())
    expected = translation_request(selected, operation='languages')
    wrong = translation_request(other, operation='languages')
    assert type(expected) is not type(wrong)
    assert expected.fingerprint(selected) != wrong.fingerprint(other)
    permit = language_approval(selected)
    class NoTransport:
        def get(self, *args, **kwargs):
            pytest.fail('A cross-model request must not reach the transport.')
        post = get
    gateway = ProviderGateway(BudgetLedger(tmp_path / 'ledger.sqlite'), transport=NoTransport())
    with pytest.raises(ValueError):
        gateway.perform(selected, wrong, approval=permit, operation_id=permit.job_id, estimated_micros=0)
    assert gateway.ledger.report(permit.job_id) == []


def test_an_original_model_reply_is_not_accepted_for_qwen3(local):
    from carr_library.assistant import translation_qwen as original
    local.state.mutate = lambda value: dict(value, model=original.MODEL)
    identity = submit(local, 'Exact new model source QX-17.')
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    job = local.service.jobs.load(identity)
    assert job['pending'] is not None and not job['receipts']
    assert len(local.state.calls) == 2
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    assert len(local.state.calls) == 2


def test_qwen3_protocol_changes_cannot_mutate_the_original_adapter(monkeypatch):
    from carr_library.assistant import translation_qwen as original
    old = original.wire('Original source QX-17.', 'en', 'uk')
    new = qwen.wire('Original source QX-17.', 'en', 'uk')
    assert new['model'] != old['model'] and qwen.PROTOCOL != original.PROTOCOL
    assert (new['temperature'], new['top_p'], new['top_k'], new['min_p'], new['seed']) == (0.7, 0.8, 20, 0, 42)
    assert dict(new, model=old['model'], temperature=old['temperature'],
                top_p=old['top_p'], top_k=old['top_k']) == old
    monkeypatch.setattr(qwen, '_SYSTEM', qwen._SYSTEM + ' New-model-only instruction.')
    assert original.wire('Original source QX-17.', 'en', 'uk') == old
    assert qwen.wire('Original source QX-17.', 'en', 'uk')['prompt'] != old['prompt']


# These protocol/1 vectors bind the frozen four-field request and full native
# body to the original d8d6 adapter. The source gate rederives both using that
# exact original module before testing this sampler revision.
LEGACY_QWEN3_VECTORS = (
    ('Keep the original wording.', 'en', 'uk',
     '793289f6f14b484377b650d4778525f1047c2c958b5c5dda94a3a7fa7929f952'),
    ('Збережіть початковий текст.', 'uk', 'en',
     '597d8f009e8fef5ff6ac839c556fc12f7356d199bea8d547eb0fc54880c33d39'),
)


def _original_wire(text, source, target):
    # Independent frozen fixture recipe: no production historical-hash helper.
    prompt = qwen.rendered_prompt(qwen.messages(text, source, target))
    return {'model': 'qwen3-4b-instruct-2507-q8_0', 'prompt': prompt, 'stream': False,
        'temperature': 0, 'seed': 42, 'top_k': 1, 'top_p': 1, 'min_p': 0,
        'repeat_penalty': 1, 'n_predict': 1536, 'cache_prompt': False,
        'ignore_eos': False, 'stop': [],
        'response_fields': ['index', 'content', 'model', 'prompt', 'stop', 'stop_type',
            'stopping_word', 'truncated', 'tokens_evaluated', 'tokens_predicted',
            'generation_settings'],
        'json_schema': {'type': 'object',
            'properties': {'translation': {'type': 'string', 'minLength': 1}},
            'required': ['translation'], 'additionalProperties': False}}


def _original_fingerprint(selected, text='', source='auto', target='en', operation='text'):
    from hashlib import sha256
    value = {'profile': selected.fingerprint,
        'request': {'text': text, 'source': source, 'target': target, 'operation': operation},
        'protocol': 'qwen3-2507-translation-native-chatml/1',
        'route': '/v1/models' if operation == 'languages' else '/completion',
        'body': {} if operation == 'languages' else _original_wire(text, source, target)}
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                            separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def _historical_job(local, *, completed=False, text='Keep the original wording.',
                    structure=None, source='en', target='uk'):
    from hashlib import sha256
    from carr_library.assistant.state import atomic_json
    from carr_library.assistant.translation_state import text_hash
    permit = translation_approval(local.profile, text, source, target, 0, structure=structure)
    identity = local.service.submit(local.profile, text, source, target,
                                    approval=permit, structure=structure)
    value = deepcopy(local.service.jobs.load(identity))
    value['schema'] = 'carr-translation-job/6'
    parts, mask = job_parts(value)
    fingerprints = [
        _original_fingerprint(local.profile, part, source, target) if remote else None
        for part, remote in zip(parts, mask)]
    value['approval']['request_hashes'] = [item for item in fingerprints if item is not None]
    if completed:
        value['status'] = 'complete'
        value['receipts'] = []
        for index, (part, remote) in enumerate(zip(parts, mask)):
            response = (json.dumps(reply(_original_wire(part, source, target)),
                ensure_ascii=False, sort_keys=True).encode('utf-8') if remote else None)
            value['receipts'].append({
                'index': index, 'source_sha256': text_hash(part), 'text': part,
                'translation_sha256': text_hash(part), 'detected_source': None,
                'operation_id': identity + '_' + str(index) if remote else None,
                'request_hash': fingerprints[index],
                'response_sha256': sha256(response).hexdigest() if remote else None})
    # Historical bytes arrive through disk/restore, never through current save.
    validate_translation_job(value)
    atomic_json(local.service.jobs.path(identity), value)
    return identity, value


@pytest.mark.parametrize('text,source,target,expected', LEGACY_QWEN3_VECTORS)
def test_frozen_previous_recipe_fingerprints_are_readable_but_not_current(
        text, source, target, expected, monkeypatch):
    from dataclasses import asdict
    from carr_library.assistant import translation_state as state
    selected = profile()
    assert _original_fingerprint(selected, text, source, target) == expected
    value = dict(source_text=text, structure=capture_text(text), profile=asdict(selected),
                 source_language=source, target_language=target)
    assert state._legacy_qwen3_plan(value, selected)[2] == (expected,)
    assert translation_request(selected, text, source, target).fingerprint(selected) != expected
    original = qwen.wire
    def changed(*args):
        return dict(original(*args), temperature=0.9, top_p=0.6, top_k=7,
                    future_field='must not enter historical hashes')
    monkeypatch.setattr(qwen, 'wire', changed)
    monkeypatch.setattr(qwen, 'PROTOCOL', qwen.PROTOCOL + '-changed')
    assert state._legacy_qwen3_plan(value, selected)[2] == (expected,)


@pytest.mark.parametrize('source,target,text', [
    ('en', 'uk', 'Keep the original wording.'),
    ('uk', 'en', 'Збережіть початковий текст.'),
])
def test_official_decimal_wire_requires_exact_native_binary32_receipt(source, target, text):
    body = qwen.wire(text, source, target)
    assert qwen.PROTOCOL == 'qwen3-2507-translation-native-chatml/2'
    assert body['temperature'] == 0.7 and type(body['temperature']) is float
    assert body['top_p'] == 0.8 and type(body['top_p']) is float
    assert body['top_k'] == 20 and type(body['top_k']) is int
    assert body['min_p'] == 0 and body['seed'] == 42
    value = reply(body)
    assert value['generation_settings']['temperature'] == 0.699999988079071
    assert value['generation_settings']['top_p'] == 0.800000011920929
    assert qwen.response(json.dumps(value).encode(), operation='text',
                         text=text, source=source, target=target)['text'] == text


@pytest.mark.parametrize('field', ['temperature', 'top_p'])
@pytest.mark.parametrize('damage', ['decimal', 'binary64-neighbor', 'binary32-neighbor',
                                    'bool', 'nonfinite', 'old-recipe'])
def test_sampler_receipt_refuses_rounding_tolerance_or_wrong_recipe(field, damage):
    body = qwen.wire('Original source.', 'en', 'uk')
    value = reply(body)
    actual = value['generation_settings'][field]
    if damage == 'decimal':
        wrong = body[field]
    elif damage == 'binary64-neighbor':
        wrong = math.nextafter(actual, math.inf)
    elif damage == 'binary32-neighbor':
        bits = struct.unpack('!I', struct.pack('!f', actual))[0]
        wrong = struct.unpack('!f', struct.pack('!I', bits + 1))[0]
    elif damage == 'bool':
        wrong = True
    elif damage == 'nonfinite':
        wrong = float('nan')
    else:
        wrong = 0 if field == 'temperature' else 1
    value['generation_settings'][field] = wrong
    with pytest.raises(ValueError):
        qwen.response(json.dumps(value).encode(), operation='text',
                      text='Original source.', source='en', target='uk')


@pytest.mark.parametrize('state', ['queued', 'paused', 'running', 'attention', 'pending'])
def test_previous_incomplete_job_is_read_only_before_any_live_admission(local, monkeypatch, state):
    from carr_library.assistant.state import atomic_json
    identity, value = _historical_job(local)
    value['status'] = 'attention' if state == 'pending' else state
    if state == 'pending':
        value['pending'] = {'index': 0, 'operation_id': identity + '_0'}
    atomic_json(local.service.jobs.path(identity), value)
    before = local.service.jobs.path(identity).read_bytes()
    calls = len(local.state.calls)
    ledger = local.service.gateway.ledger.report(identity)
    def forbidden(*args, **kwargs):
        pytest.fail('Historical recipe continuation must fail before live binding or ledger admission.')
    monkeypatch.setattr(local.service, '_binding', forbidden)
    monkeypatch.setattr(local.service, '_operations', forbidden)
    with pytest.raises(ValueError, match='read-only.*new translation job'):
        local.service.resume(identity)
    copy = deepcopy(value)
    with pytest.raises(ValueError, match='read-only'):
        local.service.jobs.save(copy)
    assert copy == value
    assert local.service.jobs.load(identity) == value
    assert local.service.jobs.path(identity).read_bytes() == before
    assert local.service.gateway.ledger.report(identity) == ledger
    assert len(local.state.calls) == calls


@pytest.mark.parametrize('source,target,text', [
    ('en', 'uk', 'First original line.\r\nSecond original line.\n'),
    ('uk', 'en', 'Перший початковий рядок.\r\nДругий початковий рядок.\n'),
])
def test_previous_completed_job_exports_original_bytes_without_a_model(
        local, tmp_path, monkeypatch, source, target, text):
    identity, value = _historical_job(local, completed=True, text=text,
                                      source=source, target=target)
    before = local.service.jobs.path(identity).read_bytes()
    calls = len(local.state.calls)
    original = qwen.wire
    def changed(*args):
        return dict(original(*args), temperature=0.9, top_p=0.6, top_k=7, future_field=True)
    monkeypatch.setattr(qwen, 'wire', changed)
    monkeypatch.setattr(qwen, 'PROTOCOL', qwen.PROTOCOL + '-future')
    assert local.service.jobs.load(identity) == value
    assert local.service.resume(identity)['status'] == 'complete'
    assert any(row['id'] == identity for row in local.service.list())
    output = tmp_path / 'previous-export'
    local.service.export(identity, output)
    assert (output / 'original.txt').read_bytes() == text.encode('utf-8')
    assert (output / 'translated.txt').read_bytes() == text.encode('utf-8')
    provenance = json.loads((output / 'translation-provenance.json').read_text(encoding='utf-8'))
    assert 'translation v1;' in provenance['local_protocol']
    assert provenance['chunks'][0]['request_hash'] == value['receipts'][0]['request_hash']
    assert local.service.jobs.path(identity).read_bytes() == before
    assert len(local.state.calls) == calls


def test_previous_complete_backup_retains_exact_history_without_rebinding_permission(local, tmp_path):
    from carr_library.assistant.translation_structure import source_text
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from tests.storage.test_translation_structure_backup import selection
    app, workspace, book, document = selection(local.service)
    identity, value = _historical_job(local, completed=True, text=source_text(document),
                                      structure=document)
    before = local.service.jobs.path(identity).read_bytes()
    calls = len(local.state.calls)
    backup, restored_root = tmp_path / 'previous-backup', tmp_path / 'previous-restored'
    checksum = create_backup(app, backup)
    verify_backup(backup, checksum)
    restore_backup(backup, restored_root, checksum)
    restored = TranslationService(restored_root)
    assert restored.jobs.path(identity).read_bytes() == before
    assert restored.jobs.load(identity) == value
    assert not (restored_root / 'api-connections.json').exists()
    assert restored.gateway.ledger.report(identity) == []
    restored.export(identity, tmp_path / 'previous-restored-export')
    assert (tmp_path / 'previous-restored-export/original.txt').read_bytes() == source_text(document).encode()
    assert restored.jobs.path(identity).read_bytes() == before and len(local.state.calls) == calls


@pytest.mark.parametrize('damage', ['source', 'approval', 'request', 'output', 'order'])
def test_previous_receipts_are_freshly_validated_after_current_plan_cache_hit(local, damage):
    current = submit(local, 'Keep the original wording.')
    validate_translation_job(local.service.jobs.load(current))
    identity, value = _historical_job(local, completed=True)
    validate_translation_job(value)
    damaged = deepcopy(value)
    if damage == 'source':
        damaged['source_sha256'] = '0' * 64
    elif damage == 'approval':
        damaged['approval']['request_hashes'][0] = '0' * 64
    elif damage == 'request':
        damaged['receipts'][0]['request_hash'] = '0' * 64
    elif damage == 'output':
        damaged['receipts'][0]['translation_sha256'] = '0' * 64
    else:
        damaged['receipts'][0]['index'] = 1
    with pytest.raises(ValueError):
        validate_translation_job(damaged)
    assert local.service.jobs.load(identity) == value and len(local.state.calls) == 1


@pytest.mark.parametrize('historical', [False, True])
def test_recipe_schema_relabel_cannot_reuse_approval_or_receipts(local, historical):
    if historical:
        identity, value = _historical_job(local, completed=True)
        value['schema'] = 'carr-translation-job/7'
    else:
        identity = submit(local, 'Keep the original wording.')
        value = deepcopy(local.service.jobs.load(identity))
        value['schema'] = 'carr-translation-job/6'
    with pytest.raises(ValueError, match='approval'):
        validate_translation_job(value)
    assert len(local.state.calls) == 1


def test_previous_cache_and_discovery_approval_require_explicit_fresh_review(local):
    from dataclasses import replace
    from carr_library.assistant.state import atomic_json
    from carr_library.assistant.translation_state import validate_language_cache
    path = local.service.jobs.cache_path(local.profile)
    value = json.loads(path.read_text(encoding='utf-8'))
    value['schema'] = 'carr-translation-languages/5'
    value['request_hash'] = _original_fingerprint(local.profile, operation='languages')
    validate_language_cache(value)
    atomic_json(path, value)
    before = path.read_bytes()
    calls = len(local.state.calls)
    with pytest.raises(ValueError, match='refresh languages'):
        local.service.languages(local.profile)
    fresh = language_approval(local.profile)
    old = replace(fresh, request_hashes=(value['request_hash'],))
    assert old.request_hashes != fresh.request_hashes
    with pytest.raises(PermissionError, match='Approve'):
        local.service.refresh_languages(local.profile, approval=old)
    with pytest.raises(ValueError, match='exact selected profile'):
        local.service.jobs.save_cache(local.profile, value)
    assert path.read_bytes() == before and len(local.state.calls) == calls
    assert local.service.refresh_languages(local.profile, approval=fresh) == tuple(qwen.languages())
    assert json.loads(path.read_text(encoding='utf-8'))['schema'] == 'carr-translation-languages/6'
    assert len(local.state.calls) == calls + 1


def test_previous_text_approval_cannot_publish_or_execute_a_current_job(local):
    from dataclasses import replace
    from carr_library.assistant.translation_state import job_parts
    original = 'Keep the original wording.'
    fresh = translation_approval(local.profile, original, 'en', 'uk', 0)
    old = replace(fresh, request_hashes=(
        _original_fingerprint(local.profile, original, 'en', 'uk'),))
    before = local.service.jobs.identities()
    with pytest.raises(ValueError, match='approval'):
        local.service.submit(local.profile, original, 'en', 'uk', approval=old)
    assert local.service.jobs.identities() == before and len(local.state.calls) == 1
