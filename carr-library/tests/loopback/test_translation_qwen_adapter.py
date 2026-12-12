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
            'temperature': body['temperature'], 'top_k': body['top_k'], 'top_p': body['top_p'],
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
    assert initial['schema'] == 'carr-translation-job/8'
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
        assert body['temperature'] == 0 and body['seed'] == 42 and not body['stream']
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


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
def test_versioned_qwen_checkpoint_keeps_legacy_receipts_and_new_identifier_boundary(
        local, tmp_path, monkeypatch, source, target):
    from carr_library.assistant import translation as service_module
    from carr_library.assistant import translation_state as state_module

    capacity = len(qwen.legacy_split_text('.' * 4000)[0])
    original = '.' * (capacity - 2) + 'QX-17' + '.' * 100
    document = capture_text(original, markdown=False)
    assert qwen.legacy_split_text(original) != qwen.split_text(original)

    def create_job():
        permit = translation_approval(local.profile, original, source, target, 0,
                                      structure=document)
        return local.service.submit(local.profile, original, source, target,
                                    approval=permit, structure=document)

    # Model the pre-upgrade writer using the exact historical segmentation and
    # schema. Restore current code before reopening or exporting its checkpoint.
    with monkeypatch.context() as legacy:
        legacy.setattr(service_module, 'QWEN_SCHEMA', state_module.QWEN_LEGACY_SCHEMA)
        legacy.setattr(service_module, 'profile_splitter',
                       lambda provider, model=None, **kwargs: state_module.profile_splitter(
                           provider, model, schema=state_module.QWEN_LEGACY_SCHEMA))
        old_identity = create_job()

    initial = local.service.jobs.load(old_identity)
    assert initial['schema'] == 'carr-translation-job/5'
    old_parts, old_mask = job_parts(initial)
    assert old_parts == qwen.legacy_split_text(original)
    assert not any('QX-17' in part for part in old_parts)
    assert initial['approval']['max_calls'] == sum(old_mask) == 2

    stopped = Event()
    assert local.service.resume(old_identity, cancelled=stopped.is_set,
        progress=lambda *args: stopped.set() if any(
            row[0] == 'POST' for row in local.state.calls) else None)['status'] == 'paused'
    saved = local.service.jobs.load(old_identity)
    accepted = deepcopy(saved['receipts'])
    assert len(accepted) == 1
    assert saved['approval'] == initial['approval']
    calls_before = len([row for row in local.state.calls if row[0] == 'POST'])

    reopened = TranslationService(local.app.root)
    assert reopened.resume(old_identity)['status'] == 'complete'
    complete = reopened.jobs.load(old_identity)
    assert complete['schema'] == initial['schema']
    assert complete['approval'] == initial['approval']
    assert complete['receipts'][:len(accepted)] == accepted
    assert len([row for row in local.state.calls if row[0] == 'POST']) == calls_before + 1
    calls_before = len(local.state.calls)
    assert reopened.resume(old_identity)['status'] == 'complete'
    reopened.export(old_identity, tmp_path / 'legacy-export')
    assert len(local.state.calls) == calls_before
    assert (tmp_path / 'legacy-export/original.txt').read_bytes() == original.encode()
    assert (tmp_path / 'legacy-export/translated.txt').read_bytes() == original.encode()

    new_identity = create_job()
    new = local.service.jobs.load(new_identity)
    assert new['schema'] == 'carr-translation-job/8'
    new_parts, new_mask = job_parts(new)
    assert new_parts == qwen.split_text(original)
    assert any('QX-17' in part for part in new_parts)
    assert new['approval']['request_hashes'] != initial['approval']['request_hashes']
    assert new['approval']['max_calls'] == sum(new_mask) == 2
    assert local.service.resume(new_identity)['status'] == 'complete'
    reopened.export(new_identity, tmp_path / 'current-export')
    assert (tmp_path / 'current-export/original.txt').read_bytes() == original.encode()
    assert (tmp_path / 'current-export/translated.txt').read_bytes() == original.encode()


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('checkpoint_schema', [
    'carr-translation-job/8', 'carr-translation-job/6', 'carr-translation-job/7',
], ids=['current-v8', 'historical-v6', 'historical-v7'])
def test_qwen_url_boundaries_keep_approved_receipts_on_resume(
        local, tmp_path, monkeypatch, source, target, checkpoint_schema):
    from carr_library.assistant import translation as service_module
    from carr_library.assistant import translation_state as state_module

    historical = checkpoint_schema != state_module.QWEN_SCHEMA

    capacity = len(qwen.legacy_split_text('!' * 4000)[0])
    url = 'https://example.test/path?item=QX-17#frag'
    original = '!' * (capacity - 5) + url + ' end'
    document = capture_text(original, markdown=False)
    assert qwen.identifier_split_text(original) != qwen.split_text(original)

    def create_job():
        permit = translation_approval(local.profile, original, source, target, 0,
                                      structure=document)
        return local.service.submit(local.profile, original, source, target,
                                    approval=permit, structure=document)

    if historical:
        with monkeypatch.context() as legacy:
            legacy.setattr(service_module, 'QWEN_SCHEMA', checkpoint_schema)
            legacy.setattr(service_module, 'profile_splitter',
                           lambda provider, model=None, **kwargs: state_module.profile_splitter(
                               provider, model, schema=checkpoint_schema))
            identity = create_job()
    else:
        identity = create_job()

    initial = local.service.jobs.load(identity)
    assert initial['schema'] == checkpoint_schema
    parts, mask = job_parts(initial)
    assert parts == (qwen.identifier_split_text(original) if historical else qwen.split_text(original))
    assert ''.join(parts) == original
    assert (sum(part.count(url) for part in parts) == 1) is not historical
    assert initial['approval']['max_calls'] == sum(mask)
    assert initial['approval']['budget_micros'] == 0
    stopped = Event()
    assert local.service.resume(identity, cancelled=stopped.is_set,
        progress=lambda *args: stopped.set() if any(
            row[0] == 'POST' for row in local.state.calls) else None)['status'] == 'paused'
    saved = local.service.jobs.load(identity)
    accepted = deepcopy(saved['receipts'])
    assert len(accepted) == 1
    calls_before = len([row for row in local.state.calls if row[0] == 'POST'])
    reopened = TranslationService(local.app.root)
    assert reopened.resume(identity)['status'] == 'complete'
    complete = reopened.jobs.load(identity)
    assert complete['schema'] == initial['schema']
    assert complete['approval'] == initial['approval']
    assert complete['receipts'][:len(accepted)] == accepted
    assert len([row for row in local.state.calls if row[0] == 'POST']) == sum(mask)
    assert calls_before == 1
    calls_before = len(local.state.calls)
    assert reopened.resume(identity)['status'] == 'complete'
    reopened.export(identity, tmp_path / 'url-export')
    assert len(local.state.calls) == calls_before
    assert (tmp_path / 'url-export/original.txt').read_bytes() == original.encode()
    assert (tmp_path / 'url-export/translated.txt').read_bytes() == original.encode()
    assert all(row['estimate_micros'] == 0 for row in reopened.gateway.ledger.report(identity))



@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
def test_oversized_qwen_url_is_refused_before_any_new_request_or_checkpoint(local, source, target):
    original = 'https://example.test/' + 'a' * 4000
    before = list(local.state.calls)
    identities = local.service.jobs.identities()
    with pytest.raises(ValueError, match='exact source URL'):
        translation_approval(local.profile, original, source, target, 0)
    with pytest.raises(ValueError, match='exact source URL'):
        local.service.preview(local.profile, original, source, target)
    assert local.state.calls == before
    assert local.service.jobs.identities() == identities


@pytest.mark.parametrize('source,target,left,right', [
    ('en', 'uk', 'Olena 17.', 'Check QX-17.'),
    ('uk', 'en', 'Олена 17.', 'Перевірте QX-17.'),
])
@pytest.mark.parametrize('gap_length', [200000, 200001])
@pytest.mark.parametrize('pause_after', [1, 2])
@pytest.mark.parametrize('historical_suffix', [False, True])
def test_long_exact_whitespace_receipt_survives_reopen_and_export(
        local, tmp_path, source, target, left, right, gap_length, pause_after, historical_suffix):
    from carr_library.assistant.translation_state import text_hash
    from carr_library.assistant.translation_structure import section_results

    gap = ' ' * (gap_length - 1) + '\t'
    original = left + gap + right
    document = capture_text(original, markdown=False)
    # Preserve the canonical retained two-literal suffix as well as today's
    # single protected suffix. Existing section inventories own their receipt
    # indexes; a newer capture policy must never repartition a saved document.
    suffix = (' QX-17', '.') if historical_suffix else (' QX-17.',)
    if historical_suffix:
        sections = document['documents'][0]['sections']
        last_section = sections[-1]
        assert last_section['kind'] == 'literal' and last_section['text'] == ' QX-17.'
        sections[-1:] = [dict(last_section, text=part) for part in suffix]
    permit = translation_approval(local.profile, original, source, target, 0,
                                  structure=document)
    identity = local.service.submit(local.profile, original, source, target,
                                    approval=permit, structure=document)
    queued = local.service.jobs.load(identity)
    right_text, identifier = right.split(' ', 1)
    assert identifier == 'QX-17.'
    # Plain capture also protects the exact identifier and adjacent punctuation;
    # only the two prose chunks may admit provider requests.
    assert job_parts(queued) == (
        (left, gap, right.removesuffix(' QX-17.'), *suffix),
        (True, False, True, *(False for _ in suffix)))
    assert queued['approval']['max_calls'] == 2
    assert queued['allocations'] == [0, None, 0, *(None for _ in suffix)]

    stopped = Event()
    assert local.service.resume(identity, cancelled=stopped.is_set,
        progress=lambda done, *args: stopped.set() if done == pause_after else None
        )['status'] == 'paused'
    saved = local.service.jobs.load(identity)
    accepted = deepcopy(saved['receipts'])
    assert len(accepted) == pause_after
    assert sum(c[0] == 'POST' for c in local.state.calls) == 1

    reopened = TranslationService(local.app.root)
    assert reopened.resume(identity)['status'] == 'complete'
    complete = reopened.jobs.load(identity)
    assert complete['receipts'][:pause_after] == accepted
    assert complete['receipts'][1]['text'] == gap
    assert complete['receipts'][1]['operation_id'] is None
    assert complete['receipts'][1]['request_hash'] is None
    assert [row['text'] for row in complete['receipts'][3:]] == list(suffix)
    assert all(row['operation_id'] is row['request_hash'] is row['response_sha256'] is None
               for row in complete['receipts'][3:])
    transmitted = [json.loads(body['prompt'].split('<|im_start|>user\n', 1)[1]
                    .split('<|im_end|>\n', 1)[0])['source_text']
                   for method, _, body in local.state.calls if method == 'POST']
    assert transmitted == [left, right_text]
    assert sum(c[0] == 'POST' for c in local.state.calls) == 2
    assert reopened.resume(identity)['status'] == 'complete'
    assert sum(c[0] == 'POST' for c in local.state.calls) == 2

    output = tmp_path / 'long-literal-export'
    reopened.export(identity, output)
    assert (output / 'original.txt').read_bytes() == original.encode('utf-8')
    assert (output / 'translated.txt').read_bytes() == original.encode('utf-8')
    structured = json.loads((output / 'structured-translation.json').read_text(encoding='utf-8'))
    assert ''.join(s['translated'] for d in structured['documents'] for s in d['sections']) == original

    # Rehashed edits must not gain literal authority, and the provider output
    # cap is unchanged even when a neighboring literal exceeds that cap.
    for index, replacement in [(1, gap[:-1] + ' '), (1, gap + ' '),
                               (0, 'x' * 200001)]:
        tampered = deepcopy(complete)
        row = tampered['receipts'][index]
        row.update(text=replacement, translation_sha256=text_hash(replacement))
        with pytest.raises(ValueError):
            validate_translation_job(tampered)
        with pytest.raises(ValueError):
            section_results(document, tampered['receipts'], splitter=qwen.split_text)
    assert reopened.jobs.load(identity) == complete
    assert sum(c[0] == 'POST' for c in local.state.calls) == 2


@pytest.mark.parametrize('source,target,left,right', [
    ('en', 'uk', 'Olena 17.', 'Check QX-17.'),
    ('uk', 'en', 'Олена 17.', 'Перевірте QX-17.'),
])
@pytest.mark.parametrize('gap_length', [200000, 200001])
def test_long_historical_plain_structure_keeps_three_receipt_layout(
        local, tmp_path, monkeypatch, source, target, left, right, gap_length):
    from carr_library.assistant import translation as service_module
    from carr_library.assistant import translation_state as state_module
    gap = ' ' * (gap_length - 1) + '\t'
    original = left + gap + right
    # Persisted pre-identifier structures must never be recaptured with the new
    # plain-text policy, which would invalidate existing receipt indexes.
    document = {'schema': 'carr-translation-structure/1', 'documents': [
        {'title': 'Selected text', 'kind': 'selected-text', 'context': None,
         'sections': [{'kind': 'paragraph', 'level': 0, 'origin': None, 'text': original}]}]}
    # Keep these four retained-structure cases bound to the already-published
    # /7 writer, then reopen them through the current /8 implementation.
    with monkeypatch.context() as legacy:
        legacy.setattr(service_module, 'QWEN_SCHEMA', 'carr-translation-job/7')
        legacy.setattr(service_module, 'profile_splitter',
                       lambda provider, model=None, **kwargs: state_module.profile_splitter(
                           provider, model, schema='carr-translation-job/7'))
        permit = translation_approval(local.profile, original, source, target, 0,
                                      structure=document)
        identity = local.service.submit(local.profile, original, source, target,
                                        approval=permit, structure=document)
    queued = local.service.jobs.load(identity)
    assert queued['schema'] == 'carr-translation-job/7'
    assert job_parts(queued) == ((left, gap, right), (True, False, True))
    assert queued['approval']['max_calls'] == 2
    assert queued['allocations'] == [0, None, 0]
    stopped = Event()
    assert local.service.resume(identity, cancelled=stopped.is_set,
        progress=lambda done, *args: stopped.set() if done == 2 else None)['status'] == 'paused'
    accepted = deepcopy(local.service.jobs.load(identity)['receipts'])
    assert len(accepted) == 2 and accepted[1]['text'] == gap
    assert accepted[1]['operation_id'] is accepted[1]['request_hash'] is None
    reopened = TranslationService(local.app.root)
    assert reopened.resume(identity)['status'] == 'complete'
    complete = reopened.jobs.load(identity)
    assert complete['structure'] == document and len(complete['receipts']) == 3
    assert complete['receipts'][:2] == accepted
    assert job_parts(complete) == ((left, gap, right), (True, False, True))
    assert sum(c[0] == 'POST' for c in local.state.calls) == 2
    output = tmp_path / 'historical-long-literal-export'
    reopened.export(identity, output)
    assert (output / 'original.txt').read_bytes() == original.encode('utf-8')
    assert (output / 'translated.txt').read_bytes() == original.encode('utf-8')
    assert reopened.resume(identity)['status'] == 'complete'
    assert sum(c[0] == 'POST' for c in local.state.calls) == 2
