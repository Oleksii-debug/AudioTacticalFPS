"""Synthetic protocol controls through the real gateway; no model quality claim."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import translation_qwen as qwen
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_state import job_parts, validate_translation_job
from carr_library.assistant.translation_structure import capture_text
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile,
                                    ProviderError, translation_request)


def profile(**changes):
    return ProviderProfile(**(dict(id='qwen-translator', name='Synthetic Qwen protocol',
        provider=qwen.ADAPTER, endpoint='http://127.0.0.1:18089', model=qwen.MODEL,
        capabilities=('translation',), local=True) | changes))


def reply(body):
    # This echo is deliberately synthetic. It checks retention and protocol only.
    source = json.loads(body['messages'][1]['content'])['source_text']
    content = json.dumps({'translation': source}, ensure_ascii=False)
    return {'id': 'synthetic-response', 'object': 'chat.completion', 'created': 1,
        'model': qwen.MODEL, 'system_fingerprint': 'b6000-synthetic',
        'choices': [{'index': 0, 'finish_reason': 'stop',
                     'message': {'role': 'assistant', 'content': content}}],
        'usage': {'prompt_tokens': 100, 'completion_tokens': 80, 'total_tokens': 180},
        '__verbose': {'truncated': False, 'stop': True, 'stop_type': 'eos', 'stopping_word': '',
                      'prompt': qwen.rendered_prompt(body['messages']), 'content': content,
                      'tokens_evaluated': 100, 'tokens_predicted': 80}}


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
            self.send({'object': 'list', 'data': [{'id': qwen.MODEL, 'object': 'model',
                'created': 1, 'owned_by': 'llamacpp', 'meta': {'vocab_type': 2, 'n_ctx_train': 32768}}]})
        def do_POST(self):
            assert self.path == '/v1/chat/completions'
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
    assert initial['schema'] == 'carr-translation-job/5'
    parts, mask = job_parts(initial)
    assert ''.join(parts) == original and sum(mask) > 2
    assert initial['approval']['mode'] == 'LOCAL_ONLY' and initial['approval']['budget_micros'] == 0
    for part, remote in zip(parts, mask):
        if remote:
            wire = qwen.wire(part, 'en', 'uk')
            assert len(qwen.rendered_prompt(wire['messages']).encode('utf-8')) + 64 <= qwen.MAX_PROMPT_TOKENS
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
        assert body['temperature'] == 0 and body['seed'] == 42 and not body['stream']
        assert body['max_tokens'] == qwen.MAX_OUTPUT_TOKENS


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
    lambda r: r['choices'][0].update(finish_reason='length'),
    lambda r: r['__verbose'].update(truncated=True),
    lambda r: r['__verbose'].update(stop_type='word'),
    lambda r: r['__verbose'].update(prompt='omitted source'),
    lambda r: r['usage'].update(prompt_tokens=2049),
    lambda r: r['choices'][0]['message'].update(tool_calls=[]),
    lambda r: r['choices'][0]['message'].update(refusal='No'),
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
    {'endpoint': 'https://example.org'}, {'endpoint': 'http://localhost:18089'},
    {'endpoint': 'http://127.0.0.1:18089/v1'}, {'local': False},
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
    value['choices'][0]['message']['content'] = value['__verbose']['content'] = content
    with pytest.raises(ValueError, match='identifier'):
        qwen.response(json.dumps(value).encode(), operation='text', text='Keep QX-17 and A_B-09.', source='en', target='uk')


@pytest.mark.parametrize('text', ['🙂' * 2000, 'Ґ' * 4000, 'a' * 5000, 'a\t\r\nb ' * 1000])
def test_context_chunking_preserves_unicode_and_control_whitespace(text):
    parts = qwen.split_text(text)
    assert ''.join(parts) == text
    for part in parts:
        if part.strip():
            assert len(qwen.rendered_prompt(qwen.wire(part, 'uk', 'en')['messages']).encode()) + 64 <= qwen.MAX_PROMPT_TOKENS


@pytest.mark.parametrize('raw', [b'{"object":"list","object":"list","data":[]}', b'{"object":NaN}', b'\xff'])
def test_malformed_model_discovery_is_refused(raw):
    with pytest.raises((ValueError, UnicodeError)):
        qwen.response(raw, operation='languages')
