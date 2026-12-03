"""Synthetic protocol controls through the real gateway; no model quality claim."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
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
                                    ProviderError, DirectTransport, translation_request)


def profile(**changes):
    return ProviderProfile(**(dict(id='qwen3-translator', name='Synthetic Qwen3 protocol',
        provider=qwen.ADAPTER, endpoint='http://127.0.0.1:18091', model=qwen.MODEL,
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
            'meta': {'vocab_type': 2, 'n_ctx_train': 32768}}]}


def reply(body):
    # This echo is deliberately synthetic. It checks retention and protocol only.
    source_json = body['prompt'].split('<|im_start|>user\n', 1)[1].split('<|im_end|>\n', 1)[0]
    source = json.loads(source_json)['source_text']
    content = json.dumps({'translation': source}, ensure_ascii=False)
    return {'index': 0, 'content': content, 'model': qwen.MODEL, 'prompt': body['prompt'],
        'stop': True, 'stop_type': 'eos', 'stopping_word': '', 'truncated': False,
        'tokens_evaluated': 100, 'tokens_predicted': 80,
        'generation_settings': {'max_tokens': body['n_predict'], 'seed': body['seed'],
            'temperature': body['temperature'], 'top_k': body['top_k'], 'top_p': body['top_p'],
            'min_p': body['min_p'], 'repeat_penalty': body['repeat_penalty'],
            'presence_penalty': body['presence_penalty'], 'frequency_penalty': body['frequency_penalty'],
            'repeat_last_n': body['repeat_last_n'],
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
    try:
        app = LibraryApp(tmp_path / 'library')
        profiles = ProfileStore(app.root / 'api-connections.json')
        selected = profiles.save(profile(endpoint=f'http://127.0.0.1:{server.server_port}'))
        service = TranslationService(app.root, profiles=profiles,
            gateway=ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite')))
        assert not state.calls
        service.refresh_languages(selected, approval=language_approval(selected))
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
    assert not report['quotation_authority'] and 'Qwen3 8B Q6_K' in report['local_protocol']
    assert 'quality not accepted' in report['local_protocol']
    assert len([c for c in local.state.calls if c[0] == 'POST']) == sum(mask)
    for _, _, body in local.state.calls[1:]:
        assert body['temperature'] == .7 and body['seed'] == 42 and not body['stream']
        assert body['presence_penalty'] == 1.5
        assert body['prompt'].endswith('<|im_start|>assistant\n<think>\n\n</think>\n\n')
        assert body['n_predict'] == qwen.MAX_OUTPUT_TOKENS


def test_protocol_and_prompt_bytes_are_part_of_fresh_approval(local, monkeypatch):
    identity = submit(local, 'Original.')
    saved = local.service.jobs.load(identity)
    monkeypatch.setattr(qwen, '_SYSTEM', qwen._SYSTEM + ' Added instruction.')
    with pytest.raises(ValueError, match='approval'):
        validate_translation_job(saved)
    assert len(local.state.calls) == 1


def test_detection_glossary_credentials_price_and_old_schema_are_not_reused(local):
    direct = DirectTransport()
    for route in ('/languages', '/translate'):
        with pytest.raises(ProviderError, match='route'):
            direct.get(local.profile, route, {})
        with pytest.raises(ProviderError, match='route'):
            direct.post(local.profile, route, b'{}', {})
    with pytest.raises(ProviderError, match='credential'):
        direct.get(local.profile, '/v1/models', {'Authorization': 'forbidden'})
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
    for schema in ('carr-translation-job/4', 'carr-translation-job/5', 'carr-translation-job/6'):
        saved['schema'] = schema
        with pytest.raises(ValueError):
            validate_translation_job(saved)
    assert len(local.state.calls) == 1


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


def test_qwen3_cache_cannot_reuse_an_old_model_or_persist_live_permission(local):
    from carr_library.assistant.translation_state import DIRECTORY, validate_language_cache
    path = local.app.root / DIRECTORY / ('languages-' + local.profile.id + '.json')
    original = json.loads(path.read_bytes())
    assert original['schema'] == 'carr-translation-languages/6'
    assert validate_language_cache(original) is original
    for schema in ('carr-translation-languages/1', 'carr-translation-languages/4',
                   'carr-translation-languages/5'):
        changed = deepcopy(original)
        changed['schema'] = schema
        with pytest.raises(ValueError):
            validate_language_cache(changed)
    for model in ('qwen2.5-7b-instruct-q4_k_m', 'hplt-v2-opus-en-uk-ct2-float32-1'):
        changed = deepcopy(original)
        changed['model'] = model
        with pytest.raises(ValueError):
            validate_language_cache(changed)
    assert len(local.state.calls) == 1
