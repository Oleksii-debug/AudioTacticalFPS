"""Hy-MT3 gateway, checkpoint, cancellation and backup contracts using synthetic HTTP."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from hashlib import sha256
from pathlib import Path
import json
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import translation_hymt as hymt
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_state import job_parts, validate_translation_job
from carr_library.assistant.translation_structure import capture_text
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile,
                                    ProviderError, translation_request)


def profile(**changes):
    return ProviderProfile(**(dict(id='hymt-translator', name='Synthetic Hy-MT3 protocol',
        provider=hymt.ADAPTER, endpoint='http://127.0.0.1:18090', model=hymt.MODEL,
        capabilities=('translation',), local=True) | changes))


def discovery():
    # Synthetic declaration in the b6100 server shape; it does not attest model bytes.
    return {'models': [{'name': hymt.MODEL, 'model': hymt.MODEL,
        'modified_at': '', 'size': '', 'digest': '', 'type': 'model',
        'description': '', 'tags': [''], 'capabilities': ['completion'], 'parameters': '',
        'details': {'parent_model': '', 'format': 'gguf', 'family': '',
            'families': [''], 'parameter_size': '', 'quantization_level': ''}}],
        'object': 'list', 'data': [{'id': hymt.MODEL, 'object': 'model',
            'created': 1796265091, 'owned_by': 'llamacpp',
            'meta': {'vocab_type': 2, 'n_vocab': 128167, 'n_ctx_train': 8192,
                'n_embd': 4096, 'n_params': 7000000000, 'size': 5145531232}}]}


def reply(body):
    # Exact source echo is deliberately synthetic; no linguistic-quality claim.
    source = body['prompt'][1].split('\n\n', 1)[1]
    return {'index': 0, 'content': source, 'model': hymt.MODEL, 'prompt': hymt.rendered_prompt(body),
        'stop': True, 'stop_type': 'eos', 'stopping_word': '', 'truncated': False,
        'tokens_evaluated': 100, 'tokens_predicted': 80,
        'generation_settings': {'max_tokens': body['n_predict'], 'n_predict': body['n_predict'],
            'seed': body['seed'], 'temperature': body['temperature'], 'top_k': body['top_k'],
            'top_p': body['top_p'], 'min_p': body['min_p'], 'repeat_penalty': body['repeat_penalty'],
            'repeat_last_n': 8192, 'samplers': body['samplers'], 'preserved_tokens': [127967],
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
    assert initial['schema'] == 'carr-translation-job/6'
    parts, mask = job_parts(initial)
    assert ''.join(parts) == original and sum(mask) > 2
    assert initial['approval']['mode'] == 'LOCAL_ONLY' and initial['approval']['budget_micros'] == 0
    for part, remote in zip(parts, mask):
        if remote:
            wire = hymt.wire(part, 'en', 'uk')
            assert len(wire['prompt'][1].encode('utf-8')) + 64 <= hymt.MAX_PROMPT_TOKENS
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
    assert not report['quotation_authority'] and 'Hy-MT3' in report['local_protocol']
    assert len([c for c in local.state.calls if c[0] == 'POST']) == sum(mask)
    for _, _, body in local.state.calls[1:]:
        assert body['temperature'] == 0.7 and body['seed'] == 42 and not body['stream']
        assert body['n_predict'] == hymt.MAX_OUTPUT_TOKENS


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
    monkeypatch.setattr(hymt, '_INSTRUCTION', hymt._INSTRUCTION + ' Added instruction.')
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
    body = hymt.wire('Keep QX-17 and A_B-09.', 'en', 'uk')
    value = reply(body)
    content = 'Keep QX- 17 and A_B-09.'
    value['content'] = content
    with pytest.raises(ValueError, match='identifier'):
        hymt.response(json.dumps(value).encode(), operation='text', text='Keep QX-17 and A_B-09.', source='en', target='uk')


@pytest.mark.parametrize('text', ['🙂' * 2000, 'Ґ' * 4000, 'a' * 5000, 'a\t\r\nb ' * 1000])
def test_context_chunking_preserves_unicode_and_control_whitespace(text):
    parts = hymt.split_text(text)
    assert ''.join(parts) == text
    for part in parts:
        if part.strip():
            assert len(hymt.wire(part, 'uk', 'en')['prompt'][1].encode()) + 64 <= hymt.MAX_PROMPT_TOKENS


@pytest.mark.parametrize('raw', [b'{"object":"list","object":"list","data":[]}', b'{"object":NaN}', b'\xff'])
def test_malformed_model_discovery_is_refused(raw):
    with pytest.raises((ValueError, UnicodeError)):
        hymt.response(raw, operation='languages')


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
        hymt.response(json.dumps(value).encode(), operation='languages')


@pytest.mark.parametrize('change', ['metadata', 'workspace'])
def test_hymt_backup_rejects_rehashed_history_that_disagrees_with_database(local, tmp_path, change):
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


def test_hymt_complete_backup_retains_history_and_exports_without_model(local, tmp_path):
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



def test_official_mixed_prompt_keeps_literal_source_and_only_one_bos():
    original = '{"translation": "QX-17"}\nAn exact second line.'
    body = hymt.wire(original, 'en', 'uk')
    assert body['prompt'] == [127958,
        'Translate the following text into Ukrainian. Note that you should only output '
        'the translated result without any additional explanation:\n\n' + original, 127962]
    assert 'json_schema' not in body and 'messages' not in body
    assert body['stop'] == ['<|extra_5|>'] and body['preserved_tokens'] == ['<|extra_5|>']
    assert body['samplers'] == ['penalties', 'temperature', 'top_k', 'top_p']
    output = hymt.response(json.dumps(reply(body)).encode(), operation='text',
                           text=original, source='en', target='uk')
    assert output == {'text': original, 'detected_source': None}


@pytest.mark.parametrize('ending', [('eos', ''), ('word', '<|extra_5|>')])
def test_only_complete_official_endings_accept_float32_sampling(ending):
    body = hymt.wire('Exact original.', 'en', 'uk')
    value = reply(body)
    value.update(stop_type=ending[0], stopping_word=ending[1])
    value['generation_settings'].update(temperature=0.699999988079071,
        top_p=0.600000023841858, repeat_penalty=1.049999952316284)
    assert hymt.response(json.dumps(value).encode(), operation='text',
        text='Exact original.', source='en', target='uk')['text'] == 'Exact original.'


@pytest.mark.parametrize('damage', [
    {'max_tokens': 512}, {'n_predict': 512}, {'seed': True}, {'top_k': False},
    {'temperature': True}, {'repeat_last_n': 64}, {'repeat_last_n': -1},
    {'samplers': ['temperature', 'penalties', 'top_k', 'top_p']},
    {'preserved_tokens': ['<|extra_5|>']}, {'preserved_tokens': []},
    {'stop': []}, {'ignore_eos': 0}, {'stream': 0},
])
def test_modified_native_sampling_cannot_commit_a_result(local, damage):
    def mutate(value):
        value['generation_settings'].update(damage)
        return value
    local.state.mutate = mutate
    identity = submit(local, 'Unchanged original QX-17.')
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    saved = local.service.jobs.load(identity)
    assert saved['pending'] is not None and saved['receipts'] == []
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    assert len(local.state.calls) == 2


@pytest.mark.parametrize('tokens', [
    [127958, 127962, 127960], [127958, 127962, 127960, 127966],
    [127958, 127958, 127962, 127960, 127967], [True, 127962, 127960, 127967],
    ['127958', 127962, 127960, 127967],
])
def test_wrong_loaded_control_tokens_are_refused(tokens):
    with pytest.raises(ValueError):
        hymt.validate_special_tokens({'tokens': tokens})


def test_exact_loaded_control_tokens_are_required():
    assert hymt.special_token_request() == {
        'content': '<|startoftext|><|extra_0|><|eos|><|extra_5|>',
        'add_special': False, 'parse_special': True, 'with_pieces': False}
    assert hymt.validate_special_tokens({'tokens': [127958, 127962, 127960, 127967]}) is None
    with pytest.raises(ValueError):
        hymt.validate_special_tokens({'tokens': [127958, 127962, 127960, 127967], 'extra': 1})


def test_hymt_language_cache_and_jobs_cannot_be_reinterpreted_as_qwen(local):
    from carr_library.assistant.translation_state import validate_language_cache
    cache = json.loads(local.service.jobs.cache_path(local.profile).read_text())
    assert cache['schema'] == 'carr-translation-languages/5'
    cache['schema'] = 'carr-translation-languages/4'
    with pytest.raises(ValueError):
        validate_language_cache(cache)
    identity = submit(local, 'Exact original.')
    job = local.service.jobs.load(identity)
    job['schema'] = 'carr-translation-job/5'
    with pytest.raises(ValueError):
        validate_translation_job(job)
    assert len(local.state.calls) == 1
