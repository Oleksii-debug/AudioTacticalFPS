"""Current local adapter through real loopback HTTP; responses are synthetic fixtures."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant.models import canonical
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_local import request, response, require_pair, validate_languages
from carr_library.assistant.translation_state import validate_translation_job
from carr_library.assistant.translation_structure import capture_text, capture_library, source_text
from carr_library.providers import (
    BudgetLedger, DirectTransport, GoogleTranslationRequest, JobApproval,
    LocalTranslationRequest, ProfileStore, ProviderGateway, ProviderProfile, ProviderError)


def profile(**changes):
    values = dict(id='local-translator', name='Synthetic local translator',
        provider='libretranslate-local', endpoint='http://127.0.0.1:55123',
        model='declared-synthetic-models', capabilities=('translation',), local=True)
    values.update(changes)
    return ProviderProfile(**values)


@pytest.fixture
def local(tmp_path, monkeypatch, request):
    state = SimpleNamespace(calls=[], status=200, raw=None, after=None)
    languages = [
        {'code': 'en', 'name': 'English', 'targets': ['uk']},
        {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en'] if getattr(request, 'param', False) else []}]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def send(self, value):
            raw = state.raw if state.raw is not None else json.dumps(value, ensure_ascii=False).encode('utf-8')
            self.send_response(state.status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            state.calls.append(('GET', self.path, None, dict(self.headers)))
            assert self.path == '/languages'
            self.send(languages)
        def do_POST(self):
            count = int(self.headers['Content-Length'])
            assert 0 < count <= 512 * 1024 and self.path == '/translate'
            body = json.loads(self.rfile.read(count))
            state.calls.append(('POST', self.path, body, dict(self.headers)))
            result = {'translatedText': 'DERIVED: ' + body['q'] + ' &amp;'}
            if body['source'] == 'auto':
                result['detectedLanguage'] = {'language': 'en', 'confidence': 91.5}
            self.send(result)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    original = socket.getaddrinfo
    def explicit_loopback(host, port, *args, **kwargs):
        if host != '127.0.0.1' or port != server.server_port:
            raise AssertionError('Only the selected synthetic loopback server may be contacted.')
        return original(host, port, *args, **kwargs)
    monkeypatch.setattr(socket, 'getaddrinfo', explicit_loopback)
    class NoVault:
        def get(self, *args): raise AssertionError('Local translation cannot retrieve credentials.')
        def put(self, *args): raise AssertionError('Local translation cannot save credentials.')
        def delete(self, *args): raise AssertionError('Local translation cannot delete credentials.')
    app = LibraryApp(tmp_path / 'library')
    profiles = ProfileStore(app.root / 'api-connections.json', NoVault())
    selected = profiles.save(profile(endpoint=f'http://127.0.0.1:{server.server_port}'))
    service = TranslationService(app.root, profiles=profiles,
        gateway=ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), vault=NoVault()))
    assert not state.calls
    service.refresh_languages(selected, approval=language_approval(selected))
    yield SimpleNamespace(app=app, service=service, profile=selected, state=state)
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)
    assert not thread.is_alive()


def submit(local, text='First exact paragraph.\n\nSecond exact paragraph.', *, source='en', document=None):
    service, selected = local.service, local.profile
    permit = translation_approval(selected, text, source, 'uk', 0, structure=document)
    return service.submit(selected, text, source, 'uk', approval=permit, structure=document)


@pytest.mark.parametrize('changes', [
    {'endpoint': 'http://localhost:5000'}, {'endpoint': 'https://example.org'},
    {'endpoint': 'http://10.0.0.1:5000'}, {'endpoint': 'http://127.0.0.1:5000/api'},
    {'endpoint': 'http://user:secret@127.0.0.1:5000'}, {'endpoint': 'http://127.0.0.1:5000?key=x'},
    {'local': False}, {'credential_ref': 'url-api-' + 'a' * 32},
    {'capabilities': ('llm',)},
])
def test_local_profile_refuses_remote_destinations_and_credentials(changes):
    with pytest.raises(ValueError):
        profile(**changes)


def test_explicit_loopback_discovery_is_separate_and_local_jobs_keep_zero_remote_reservation(local, tmp_path):
    service, selected, state = local.service, local.profile, local.state
    assert len(state.calls) == 1 and state.calls[0][:3] == ('GET', '/languages', None)
    identity = submit(local, 'Exact original <literal> &amp; 🙂', source='auto')
    assert len(state.calls) == 1
    before = service.jobs.load(identity)
    assert before['schema'] == 'carr-translation-job/4'
    assert before['approval']['mode'] == 'LOCAL_ONLY'
    assert before['approval']['allow_loopback'] is True
    assert before['approval']['budget_micros'] == 0
    assert service.resume(identity)['status'] == 'complete'
    saved = service.jobs.load(identity)
    assert saved['receipts'][0]['text'].endswith('&amp;')
    assert saved['receipts'][0]['detected_source'] == 'en'
    _, route, body, headers = state.calls[-1]
    assert route == '/translate' and set(body) == {'q', 'source', 'target', 'format'}
    assert body['format'] == 'text'
    assert not {'authorization', 'x-goog-api-key', 'xi-api-key'}.intersection(k.lower() for k in headers)
    assert all(row['estimate_micros'] == 0 for row in service.gateway.ledger.report(identity))
    output = tmp_path / 'export'
    assert service.export(identity, output)['status'] == 'complete'
    provenance = json.loads((output / 'translation-provenance.json').read_text(encoding='utf-8'))
    assert provenance['schema'] == 'carr-translation-export/4'
    assert provenance['local_runtime_identity'] == 'not attested by the local API'
    assert not provenance['quotation_authority']
    assert service.resume(identity)['status'] == 'complete' and len(state.calls) == 2


def test_pair_direction_glossary_price_and_credentials_are_refused_before_local_execution(local):
    service, selected, state = local.service, local.profile, local.state
    with pytest.raises(ValueError, match='direction'):
        service.preview(selected, 'Text', 'uk', 'en')
    with pytest.raises(ValueError, match='price'):
        service.preview(selected, 'Text', 'en', 'uk', rate_per_million='2')
    with pytest.raises(ValueError):
        service.preview(selected, 'Text', 'en', 'uk', glossary='unsupported')
    with pytest.raises(ValueError, match='zero'):
        translation_approval(selected, 'Text', 'en', 'uk', 1)
    with pytest.raises(ValueError, match='credentials'):
        service.profiles.save(selected, secret='never-stored')
    assert len(state.calls) == 1 and service.list() == ()


def test_local_typed_request_cannot_be_sent_with_a_google_request_or_remote_permission(local):
    service, selected = local.service, local.profile
    request = LocalTranslationRequest('Text', 'en', 'uk')
    permit = translation_approval(selected, 'Text', 'en', 'uk', 0)
    with pytest.raises(ProviderError):
        service.gateway.perform(selected, GoogleTranslationRequest('Text', 'en', 'uk'),
            approval=permit, operation_id='wrong-type', estimated_micros=0)
    for changed in (replace(permit, allow_loopback=False), replace(permit, mode='APPROVED_REMOTE'),
                    replace(permit, budget_micros=1)):
        with pytest.raises(ProviderError):
            service.gateway.perform(selected, request, approval=changed,
                                    operation_id='unapproved', estimated_micros=0)
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('source', ['en', 'auto'])
@pytest.mark.parametrize('damage', ['missing', 'hash', 'direction'])
def test_resumed_local_job_checks_exact_direction_inventory_before_another_request(local, source, damage):
    service = local.service
    identity = submit(local, source=source)
    stop = Event()
    first = service.resume(identity, cancelled=stop.is_set, progress=lambda *args: stop.set())
    assert first['status'] == 'paused'
    accepted = deepcopy(service.jobs.load(identity)['receipts'])
    calls = len(local.state.calls)
    cache = service._languages_path(local.profile)
    raw = cache.read_bytes()
    if damage == 'missing':
        cache.unlink()
    else:
        changed = json.loads(raw)
        if damage == 'hash':
            changed['languages_sha256'] = '0' * 64
        else:
            changed['languages'][0]['targets'] = []
            changed['languages_sha256'] = sha256(canonical(changed['languages']).encode('utf-8')).hexdigest()
        cache.write_text(json.dumps(changed), encoding='utf-8')
    with pytest.raises(ValueError):
        service.resume(identity)
    assert len(local.state.calls) == calls
    assert service.jobs.load(identity)['receipts'][:len(accepted)] == accepted
    cache.write_bytes(raw)
    assert service.resume(identity)['status'] == 'complete'
    assert len(local.state.calls) == calls + 1


def test_accepted_local_response_keeps_pre_request_inventory_even_if_cache_disappears(local, monkeypatch):
    service, selected = local.service, local.profile
    identity = submit(local, 'Exact source.', source='auto')
    perform = service.gateway.perform
    def accepted(*args, **kwargs):
        raw = perform(*args, **kwargs)
        service._languages_path(selected).unlink()
        return raw
    monkeypatch.setattr(service.gateway, 'perform', accepted)
    assert service.resume(identity)['status'] == 'complete'
    assert service.jobs.load(identity)['receipts'][0]['detected_source'] == 'en'
    assert len(local.state.calls) == 2


@pytest.mark.parametrize('status', [302, 401, 500])
def test_actual_loopback_errors_never_redirect_fall_back_or_repeat_an_uncertain_attempt(local, status):
    identity = submit(local, 'Exact source.')
    local.state.status = status
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    count = len(local.state.calls)
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    assert len(local.state.calls) == count == 2


@pytest.mark.parametrize('raw', [
    b'{"translatedText":"one","translatedText":"two"}',
    b'{"translatedText":"ok","detectedLanguage":{"language":"en","confidence":NaN}}',
    b'{"translatedText":"ok","detectedLanguage":{"language":"en","confidence":true}}',
    b'{"translatedText":"ok"}',
    b'{"translatedText":"ok","detectedLanguage":{"language":"en","confidence":101}}',
    b'{"translatedText":"ok","detectedLanguage":{"language":"../en","confidence":90}}',
])
def test_local_detection_requires_one_finite_bounded_receipt(raw):
    with pytest.raises(ValueError):
        response(raw, 'translation.text', {'source': 'auto'}, maximum=1000)


def test_local_structured_job_cannot_drop_its_immutable_source_context(local):
    workspace = local.app.create_workspace('Current source')
    book = local.app.add_text(workspace, 'Original title', 'Exact source.')
    document = capture_library(local.app, [{'workspace': workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None}])
    identity = submit(local, source_text(document), document=document)
    changed = deepcopy(local.service.jobs.load(identity))
    changed['structure'] = None
    with pytest.raises(ValueError):
        validate_translation_job(changed)
    local.app.archive_workspace(workspace)
    with pytest.raises(ValueError):
        local.service.resume(identity)
    assert len(local.state.calls) == 1


def test_complete_local_translation_backup_restores_derivatives_without_endpoint_authority(local, tmp_path):
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    workspace = local.app.create_workspace('Local translation source')
    book = local.app.add_text(workspace, 'Original', '# Exact heading\n\nSource text.')
    document = capture_library(local.app, [{'workspace': workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    value = source_text(document)
    completed = submit(local, value, document=document)
    assert local.service.resume(completed)['status'] == 'complete'
    queued = submit(local, value, document=document)
    before = {identity: local.service.jobs.path(identity).read_bytes() for identity in (completed, queued)}
    backup = tmp_path / 'snapshot'
    pin = create_backup(local.app, backup)
    verify_backup(backup, pin)
    restored_root = tmp_path / 'restored'
    restore_backup(backup, restored_root, pin)
    for identity, raw in before.items():
        assert (restored_root / 'state/translation' / (identity + '.json')).read_bytes() == raw
    assert not (restored_root / 'api-connections.json').exists()
    assert not (restored_root / 'api-operations.sqlite').exists()
    restored = TranslationService(restored_root)
    calls = len(local.state.calls)
    output = tmp_path / 'restored-export'
    assert restored.export(completed, output)['status'] == 'complete'
    with pytest.raises(PermissionError, match='moved/restored'):
        restored.resume(queued)
    assert len(local.state.calls) == calls
    repacked = tmp_path / 'rebackup'
    verify_backup(repacked, create_backup(LibraryApp(restored_root), repacked))


def test_actual_cli_local_review_queue_run_and_offline_export(local, tmp_path, capsys):
    from carr_library import translation_cli
    source = tmp_path / 'source.md'
    source.write_text('# Title\n\nSource paragraph.', encoding='utf-8')
    common = ['--profile', local.profile.id, '--input', str(source), '--markdown',
              '--source', 'en', '--target', 'uk', '--budget-micros', '0']
    def invoke(*args):
        code = translation_cli.main(['--data-dir', str(local.app.root), *args],
                                    service_factory=lambda root: local.service)
        return code, json.loads(capsys.readouterr().out)
    code, preview = invoke('preview', *common)
    assert code == 0 and preview['estimated_cost'] == '0' and not preview['network_performed']
    code, queued = invoke('queue', *common, '--approve-profile', local.profile.fingerprint,
                         '--approve-preview', preview['review_sha256'], '--approve-transfer')
    assert code == 0 and len(local.state.calls) == 1
    code, completed = invoke('run', '--job', queued['id'], '--allow-network',
                             '--approve-job-sha256', queued['job_sha256'])
    assert code == 0 and completed['status'] == 'complete'
    code, exported = invoke('export', '--job', queued['id'], '--destination', str(tmp_path / 'cli-export'))
    assert code == 0 and exported['status'] == 'complete'


@pytest.mark.parametrize('sentinel', ['auto', 'AUTO', 'Auto'])
def test_reserved_auto_is_not_a_declared_language_or_target(sentinel):
    with pytest.raises(ValueError):
        request('translation.text', {'q': 'Synthetic text', 'source': 'en', 'target': sentinel})
    with pytest.raises(ValueError):
        validate_languages([{'language': sentinel, 'name': 'Automatic', 'targets': []}])
    raw = json.dumps({'translatedText': 'Synthetic derivative',
        'detectedLanguage': {'language': sentinel, 'confidence': 90}}).encode()
    with pytest.raises(ValueError):
        response(raw, 'translation.text', {'source': 'auto'}, maximum=1000)


@pytest.mark.parametrize('confidence', ['1' + '0' * 400, '-1' + '0' * 400, '1e309', '-1e309'])
def test_out_of_range_confidence_has_controlled_rejection(confidence):
    raw = ('{"translatedText":"ok","detectedLanguage":{"language":"en","confidence":'
           + confidence + '}}').encode('ascii')
    with pytest.raises(ValueError):
        response(raw, 'translation.text', {'source': 'auto'}, maximum=1000)


@pytest.mark.parametrize('local', [True], indirect=True)
@pytest.mark.parametrize('source,target,paragraph', [
    ('uk', 'en', 'Олена: 42 грн. «Цитата» &amp; Слово. '),
    ('en', 'uk', 'Olena: UAH 42. “Quote” &amp; Word. '),
])
def test_bidirectional_long_structured_job_resume_and_immutable_export(local, tmp_path, source, target, paragraph):
    from carr_library.assistant.translation_state import job_parts
    service, selected, state = local.service, local.profile, local.state
    value = '# Heading\n\n' + paragraph * 350 + '\n\n```text\nDO NOT TRANSLATE &amp;\n```\n'
    document = capture_text(value, markdown=True)
    permit = translation_approval(selected, value, source, target, 0, structure=document)
    identity = service.submit(selected, value, source, target, approval=permit, structure=document)
    initial = service.jobs.load(identity)
    parts, mask = job_parts(initial)
    expected = [part for part, send in zip(parts, mask) if send]
    assert len(expected) >= 3
    assert ''.join(parts) == value
    stop = Event()
    def progress(*args):
        if any(call[0] == 'POST' for call in state.calls):
            stop.set()
    assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    accepted = deepcopy(service.jobs.load(identity)['receipts'])
    assert len([call for call in state.calls if call[0] == 'POST']) == 1
    service.profiles.save(replace(selected, model='different-synthetic-model-label'))
    with pytest.raises(PermissionError, match='changed'):
        service.resume(identity)
    assert len([call for call in state.calls if call[0] == 'POST']) == 1
    assert service.jobs.load(identity)['receipts'] == accepted
    service.profiles.save(selected)
    assert service.resume(identity)['status'] == 'complete'
    saved = service.jobs.load(identity)
    assert saved['receipts'][:len(accepted)] == accepted
    posts = [call for call in state.calls if call[0] == 'POST']
    assert [call[2]['q'] for call in posts] == expected
    assert all(call[2]['source'] == source and call[2]['target'] == target for call in posts)
    assert all('DO NOT TRANSLATE' not in call[2]['q'] for call in posts)
    assert all(row['estimate_micros'] == 0 for row in service.gateway.ledger.report(identity))
    output = tmp_path / 'long-export'
    assert service.export(identity, output)['status'] == 'complete'
    assert (output / 'original.txt').read_bytes() == value.encode('utf-8')
    derived = (output / 'translated.txt').read_text(encoding='utf-8')
    assert 'DO NOT TRANSLATE &amp;' in derived
    assert derived != value
    report = json.loads((output / 'translation-provenance.json').read_text(encoding='utf-8'))
    assert report['source_sha256'] == sha256(value.encode('utf-8')).hexdigest()
    assert report['source_is_immutable'] and not report['quotation_authority']
    assert report['local_runtime_identity'] == 'not attested by the local API'
    assert service.resume(identity)['status'] == 'complete'
    assert len([call for call in state.calls if call[0] == 'POST']) == len(expected)


# This versioned local model uses a different bounded request plan, while every
# original generic-adapter contract above remains byte-for-byte unchanged.
_BOUNDED_MODEL_LABELS = (
    'gemma4-12b-qat-q4_0-29d0977-translation-v1',
    'madlad7b-mt-bt-int8_float32-3a41f00-translation-v1',
    'translategemma-12b-q6_k-41d7c8a-translation-v1',
)


def _gemma4_profile(local, model=None):
    from carr_library.assistant.translation_state import GEMMA4_TRANSLATION_MODEL
    if model is None:
        model = GEMMA4_TRANSLATION_MODEL
    selected = local.service.profiles.save(replace(local.profile, model=model))
    local.service.refresh_languages(selected, approval=language_approval(selected))
    local.profile = selected
    return selected


def _gemma4_sentences():
    return (
        'First ' + 'ordinary ' * 65 + 'sentence.',
        'Second ' + 'ordinary ' * 65 + 'sentence!',
        'Третє ' + 'звичайне ' * 65 + 'речення…',
    )


@pytest.mark.parametrize('value', [
    'The full context remains together. It has a second sentence.',
    'Увесь короткий контекст залишається разом. Це друге речення.',
    'A value of 3.14, the name Dr. Smith, and the literal &amp; stay exact.',
    '«Цитата» — e\u0301, 🙂 and <literal> are unchanged source characters.',
])
def test_gemma4_short_unicode_context_is_one_unmodified_part(value):
    from carr_library.assistant.translation_state import split_gemma4_v1_text
    assert split_gemma4_v1_text(value) == (value,)


def test_gemma4_sentence_boundaries_keep_exact_separate_whitespace():
    from carr_library.assistant.translation_state import split_gemma4_v1_text
    first, second, third = _gemma4_sentences()
    value = '\t' + first + '\r\n \t' + second + '\u00a0' + third + '\r\n'
    parts = split_gemma4_v1_text(value)
    assert parts == ('\t', first, '\r\n \t', second, '\u00a0', third, '\r\n')
    assert ''.join(parts).encode('utf-8') == value.encode('utf-8')
    assert all(0 < len(part) <= 1000 for part in parts)
    assert [part for part in parts if part.strip()] == [first, second, third]


def test_gemma4_common_abbreviations_and_initials_do_not_replace_a_sentence_boundary():
    from carr_library.assistant.translation_state import split_gemma4_v1_text
    first = 'A complete sentence ' + 'word ' * 100 + 'ends.'
    value = first + ' Dr. A. І. Петренко живе на вул. ' + 'continues with words ' * 100
    parts = split_gemma4_v1_text(value)
    assert parts[0] == first
    assert ''.join(parts) == value
    assert all(len(part) <= 1000 for part in parts)
    assert any('Dr. A. І. Петренко живе на вул.' in part for part in parts)


@pytest.mark.parametrize('ending,gap', [
    ('.”', ' '),
    ('…', '\t'),
    ('...', '\u00a0'),
    ('', '\r\n \r\n'),
])
def test_gemma4_quoted_ellipsis_and_paragraph_boundaries_are_preferred(ending, gap):
    from carr_library.assistant.translation_state import split_gemma4_v1_text
    first = 'descriptive ' * 47 + 'ending' + ending
    value = first + gap + 'continuation with words ' * 90
    parts = split_gemma4_v1_text(value)
    assert parts[0] == first
    assert parts[1] == gap
    assert ''.join(parts) == value
    assert all(len(part) <= 1000 for part in parts)


def test_gemma4_overlong_sentence_uses_whole_words_without_truncation():
    from carr_library.assistant.translation_state import split_gemma4_v1_text
    value = 'unchanged ' * 240 + 'tail'
    parts = split_gemma4_v1_text(value)
    sent = [part for part in parts if part.strip()]
    assert len(sent) == 3
    assert all(part == part.strip() and len(part) <= 1000 for part in sent)
    assert [word for part in sent for word in part.split()] == value.split()
    assert ''.join(parts) == value
    assert all(part.isspace() for part in parts if part not in sent)


def test_gemma4_exact_limit_is_admitted_but_unbroken_overflow_is_never_cut():
    from carr_library.assistant.translation_state import split_gemma4_v1_text
    exact = 'a' * 1000
    assert split_gemma4_v1_text(exact) == (exact,)
    assert split_gemma4_v1_text(exact + '\u00a0tail') == (exact, '\u00a0', 'tail')
    with pytest.raises(ValueError, match='unbroken.*1000'):
        split_gemma4_v1_text(exact + 'a')


def test_gemma4_large_literal_whitespace_and_combining_characters_roundtrip():
    from carr_library.assistant.translation_state import split_gemma4_v1_text
    value = '\r\n' * 1100 + 'e\u0301 ' * 350 + 'end \t\u00a0'
    parts = split_gemma4_v1_text(value)
    assert all(0 < len(part) <= 1000 for part in parts)
    assert ''.join(parts).encode('utf-8') == value.encode('utf-8')
    assert sha256(''.join(parts).encode('utf-8')).hexdigest() == sha256(value.encode('utf-8')).hexdigest()
    assert all(part == part.strip() for part in parts if part.strip())
    assert [word for part in parts if part.strip() for word in part.split()] == value.split()


def test_gemma4_geometry_selects_only_exact_local_model_and_keeps_qwen_dispatch():
    from carr_library.assistant.translation_state import (
        GEMMA4_TRANSLATION_MODEL, job_parts, profile_splitter, split_gemma4_v1_text, split_text)
    from carr_library.assistant.translation_qwen import split_text as qwen_split
    from carr_library.assistant.translation_qwen3 import split_text as qwen3_split
    from carr_library.providers import (
        LOCAL_TRANSLATION_PROVIDER, QWEN_TRANSLATION_PROVIDER, QWEN3_TRANSLATION_PROVIDER)
    assert profile_splitter(LOCAL_TRANSLATION_PROVIDER, GEMMA4_TRANSLATION_MODEL) is split_gemma4_v1_text
    assert profile_splitter(QWEN_TRANSLATION_PROVIDER, GEMMA4_TRANSLATION_MODEL) is qwen_split
    assert profile_splitter(QWEN3_TRANSLATION_PROVIDER, GEMMA4_TRANSLATION_MODEL) is qwen3_split
    for provider in (None, 'google-translation-v2', 'google-translation-v3'):
        assert profile_splitter(provider, GEMMA4_TRANSLATION_MODEL) is None
    value = 'legacy geometry is unchanged ' * 400
    for model in (None, 'declared-synthetic-models', 'hy-mt3-7b-q8_0-f116ef73-b12774-v1',
                  'madlad400-3b-mt-ct2-int8@aa32bbdeba78',
                  GEMMA4_TRANSLATION_MODEL.upper(), GEMMA4_TRANSLATION_MODEL + '-v2'):
        assert profile_splitter(LOCAL_TRANSLATION_PROVIDER, model) is None
        parts, mask = job_parts({'source_text': value, 'structure': None,
            'profile': {'provider': LOCAL_TRANSLATION_PROVIDER, 'model': model}})
        assert parts == split_text(value)
        assert mask == tuple(bool(part.strip()) for part in parts)


@pytest.mark.parametrize('model', _BOUNDED_MODEL_LABELS)
def test_gemma4_preview_approval_real_wire_and_export_share_the_same_exact_plan(local, tmp_path, model):
    from carr_library.assistant.translation_state import job_parts
    service, selected = local.service, _gemma4_profile(local, model)
    first, second, third = _gemma4_sentences()
    value = first + ' \t' + second + '\u00a0' + third
    preview = service.preview(selected, value, 'en', 'uk')
    permit = translation_approval(selected, value, 'en', 'uk', 0)
    assert preview['calls'] == permit.max_calls == len(permit.request_hashes) == 3
    assert preview['characters'] == len(value)
    assert preview['billable_characters'] == sum(map(len, (first, second, third)))
    assert preview['source_sha256'] == sha256(value.encode('utf-8')).hexdigest()
    assert not [call for call in local.state.calls if call[0] == 'POST']
    identity = service.submit(selected, value, 'en', 'uk', approval=permit)
    initial = service.jobs.load(identity)
    assert initial['schema'] == 'carr-translation-job/4'
    assert validate_translation_job(initial) == initial
    assert job_parts(initial) == ((first, ' \t', second, '\u00a0', third),
                                  (True, False, True, False, True))
    assert initial['allocations'] == [0, None, 0, None, 0]
    assert service.resume(identity)['status'] == 'complete'
    posts = [call for call in local.state.calls if call[0] == 'POST']
    assert [call[2] for call in posts] == [
        {'q': part, 'source': 'en', 'target': 'uk', 'format': 'text'}
        for part in (first, second, third)]
    saved = service.jobs.load(identity)
    assert saved['receipts'][1]['text'] == ' \t'
    assert saved['receipts'][3]['text'] == '\u00a0'
    assert all(saved['receipts'][index]['operation_id'] is None for index in (1, 3))
    assert len(service.gateway.ledger.report(identity)) == 3
    assert all(row['estimate_micros'] == 0 for row in service.gateway.ledger.report(identity))
    output = tmp_path / 'gemma-export'
    assert service.export(identity, output)['status'] == 'complete'
    assert (output / 'original.txt').read_bytes() == value.encode('utf-8')
    expected = ' \t'.join(('DERIVED: ' + first + ' &amp;', 'DERIVED: ' + second + ' &amp;'))
    expected += '\u00a0DERIVED: ' + third + ' &amp;'
    assert (output / 'translated.txt').read_bytes() == expected.encode('utf-8')
    structured = json.loads((output / 'structured-translation.json').read_text(encoding='utf-8'))
    sections = structured['documents'][0]['sections']
    assert ''.join(row['text'] for row in sections) == value
    assert ''.join(row['translated'] for row in sections) == expected


@pytest.mark.parametrize('local', [True], indirect=True)
@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('model', _BOUNDED_MODEL_LABELS)
def test_gemma4_real_pause_reopen_and_resume_does_not_repeat_accepted_parts(local, source, target, model):
    from carr_library.assistant.translation_state import job_parts
    selected, service = _gemma4_profile(local, model), local.service
    sentences = _gemma4_sentences()
    value = ' '.join(sentences)
    permit = translation_approval(selected, value, source, target, 0)
    identity = service.submit(selected, value, source, target, approval=permit)
    stop = Event()
    def progress(*args):
        if any(call[0] == 'POST' for call in local.state.calls):
            stop.set()
    assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    accepted = deepcopy(service.jobs.load(identity)['receipts'])
    assert len([call for call in local.state.calls if call[0] == 'POST']) == 1
    reopened = TranslationService(local.app.root, profiles=service.profiles, gateway=service.gateway)
    assert reopened.resume(identity)['status'] == 'complete'
    saved = reopened.jobs.load(identity)
    assert saved['receipts'][:len(accepted)] == accepted
    assert ''.join(job_parts(saved)[0]) == value
    posts = [call[2] for call in local.state.calls if call[0] == 'POST']
    assert posts == [{'q': part, 'source': source, 'target': target, 'format': 'text'}
                     for part in sentences]
    assert reopened.resume(identity)['status'] == 'complete'
    assert len([call for call in local.state.calls if call[0] == 'POST']) == 3


@pytest.mark.parametrize('model', _BOUNDED_MODEL_LABELS)
def test_gemma4_protected_code_and_identifiers_keep_exact_structured_exports(local, tmp_path, model):
    from carr_library.assistant.translation_state import job_parts
    selected, service = _gemma4_profile(local, model), local.service
    first, second, third = _gemma4_sentences()
    code = 'unchanged_code_' + 'x' * 1200
    tick = chr(96)
    value = ('# Exact heading\r\n\r\n' + ' '.join((first, second, third))
        + '\r\n\r\nKeep ' + tick + 'INLINE_ID_42' + tick + ' and '
        + tick + 'https://example.org/a?b=1' + tick + ' exact.\r\n\r\n'
        + tick * 3 + 'text\r\n' + code + '\r\n' + tick * 3 + '\r\n')
    document = capture_text(value, markdown=True)
    permit = translation_approval(selected, value, 'en', 'uk', 0, structure=document)
    identity = service.submit(selected, value, 'en', 'uk', approval=permit, structure=document)
    original = service.jobs.load(identity)
    parts, mask = job_parts(original)
    assert ''.join(parts) == value
    assert all(len(part) <= 1000 for part, send in zip(parts, mask) if send)
    protected = ''.join(part for part, send in zip(parts, mask) if not send)
    assert all(item in protected for item in (code, 'INLINE_ID_42', 'https://example.org/a?b=1'))
    assert service.resume(identity)['status'] == 'complete'
    saved = service.jobs.load(identity)
    for index, (part, send) in enumerate(zip(parts, mask)):
        if not send:
            assert saved['receipts'][index]['text'] == part
            assert saved['receipts'][index]['operation_id'] is None
    posts = [call[2]['q'] for call in local.state.calls if call[0] == 'POST']
    assert all(code not in part and 'INLINE_ID_42' not in part
               and 'https://example.org/a?b=1' not in part for part in posts)
    output = tmp_path / 'protected-export'
    assert service.export(identity, output)['status'] == 'complete'
    assert (output / 'original.txt').read_bytes() == value.encode('utf-8')
    result = json.loads((output / 'structured-translation.json').read_text(encoding='utf-8'))
    sections = result['documents'][0]['sections']
    assert ''.join(row['text'] for row in sections) == value
    assert all(row['translated'] == row['text'] for row in sections if row['kind'] == 'literal')
    assert code in (output / 'translated.txt').read_text(encoding='utf-8')


@pytest.mark.parametrize('model', _BOUNDED_MODEL_LABELS)
def test_gemma4_new_model_requires_fresh_discovery_and_exact_translation_approval(local, model):
    from carr_library.assistant.translation_state import GEMMA4_TRANSLATION_MODEL
    service, old = local.service, local.profile
    value = ' '.join(_gemma4_sentences())
    old_permit = translation_approval(old, value, 'en', 'uk', 0)
    assert old_permit.max_calls == 1
    selected = service.profiles.save(replace(old, model=model))
    calls = len(local.state.calls)
    with pytest.raises(ValueError, match='refresh'):
        service.languages(selected)
    assert len(local.state.calls) == calls
    service.refresh_languages(selected, approval=language_approval(selected))
    with pytest.raises(ValueError, match='approval'):
        service.submit(selected, value, 'en', 'uk', approval=old_permit)
    assert not [call for call in local.state.calls if call[0] == 'POST']
    assert service.list() == ()


def test_gemma4_resealed_legacy_geometry_cannot_be_rebound_as_a_new_recipe(local):
    from carr_library.assistant.translation_state import GEMMA4_TRANSLATION_MODEL, job_parts
    from carr_library.providers import translation_request
    value = ' '.join(_gemma4_sentences())
    identity = submit(local, value)
    original = local.service.jobs.load(identity)
    old_parts, old_mask = job_parts(original)
    assert old_parts == (value,) and old_mask == (True,)
    assert validate_translation_job(original) == original
    changed = deepcopy(original)
    changed['profile']['model'] = GEMMA4_TRANSLATION_MODEL
    selected = ProviderProfile.from_dict(changed['profile'])
    changed['approval']['profile_fingerprint'] = selected.fingerprint
    changed['approval']['request_hashes'] = [
        translation_request(selected, part, 'en', 'uk').fingerprint(selected)
        for part, send in zip(old_parts, old_mask) if send]
    changed['approval']['max_calls'] = 1
    assert changed['allocations'] == [0]
    with pytest.raises(ValueError, match='approval'):
        validate_translation_job(changed)
    assert local.service.jobs.load(identity) == original
    assert not [call for call in local.state.calls if call[0] == 'POST']


def test_gemma4_unbroken_overflow_refuses_before_job_or_provider_mutation(local):
    selected, service = _gemma4_profile(local), local.service
    value = 'unbroken' * 126
    calls = len(local.state.calls)
    permit = translation_approval(selected, 'Short source.', 'en', 'uk', 0)
    with pytest.raises(ValueError, match='unbroken.*1000'):
        service.preview(selected, value, 'en', 'uk')
    with pytest.raises(ValueError, match='unbroken.*1000'):
        translation_approval(selected, value, 'en', 'uk', 0)
    with pytest.raises(ValueError, match='unbroken.*1000'):
        service.submit(selected, value, 'en', 'uk', approval=permit)
    assert service.list() == ()
    assert len(local.state.calls) == calls


def test_gemma4_resealed_separator_mutation_is_not_a_translation_receipt(local):
    from carr_library.assistant.translation_state import job_parts
    selected, service = _gemma4_profile(local), local.service
    value = ' '.join(_gemma4_sentences())
    permit = translation_approval(selected, value, 'en', 'uk', 0)
    identity = service.submit(selected, value, 'en', 'uk', approval=permit)
    assert service.resume(identity)['status'] == 'complete'
    saved = service.jobs.load(identity)
    parts, mask = job_parts(saved)
    index = next(index for index, send in enumerate(mask) if not send)
    changed = deepcopy(saved)
    changed['receipts'][index]['text'] = '\t'
    changed['receipts'][index]['translation_sha256'] = sha256(b'\t').hexdigest()
    assert parts[index] == ' '
    with pytest.raises(ValueError, match='Whitespace and literal'):
        validate_translation_job(changed)
    assert service.jobs.load(identity) == saved


@pytest.mark.parametrize('model', _BOUNDED_MODEL_LABELS)
def test_gemma4_backup_retains_new_literal_parts_and_exports_without_new_network(local, tmp_path, model):
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    selected, service = _gemma4_profile(local, model), local.service
    value = ' \t'.join(_gemma4_sentences())
    permit = translation_approval(selected, value, 'en', 'uk', 0)
    identity = service.submit(selected, value, 'en', 'uk', approval=permit)
    assert service.resume(identity)['status'] == 'complete'
    exact = service.jobs.path(identity).read_bytes()
    backup = tmp_path / 'gemma-backup'
    pin = create_backup(local.app, backup)
    verify_backup(backup, pin)
    restored_root = tmp_path / 'gemma-restored'
    restore_backup(backup, restored_root, pin)
    assert (restored_root / 'state/translation' / (identity + '.json')).read_bytes() == exact
    calls = len(local.state.calls)
    restored = TranslationService(restored_root)
    output = tmp_path / 'gemma-restored-export'
    assert restored.export(identity, output)['status'] == 'complete'
    assert (output / 'original.txt').read_bytes() == value.encode('utf-8')
    assert len(local.state.calls) == calls


@pytest.mark.parametrize('model,next_model', [
    (_BOUNDED_MODEL_LABELS[0], _BOUNDED_MODEL_LABELS[1]),
    (_BOUNDED_MODEL_LABELS[0], _BOUNDED_MODEL_LABELS[2]),
    (_BOUNDED_MODEL_LABELS[1], _BOUNDED_MODEL_LABELS[0]),
    (_BOUNDED_MODEL_LABELS[1], _BOUNDED_MODEL_LABELS[2]),
    (_BOUNDED_MODEL_LABELS[2], _BOUNDED_MODEL_LABELS[0]),
    (_BOUNDED_MODEL_LABELS[2], _BOUNDED_MODEL_LABELS[1]),
])
def test_equal_geometry_does_not_reuse_another_models_discovery_or_approval(local, model, next_model):
    from carr_library.assistant.translation_state import job_parts, profile_splitter, split_gemma4_v1_text
    from carr_library.providers import LOCAL_TRANSLATION_PROVIDER
    service = local.service
    old = _gemma4_profile(local, model)
    value = ' \t'.join(_gemma4_sentences())
    permit = translation_approval(old, value, 'en', 'uk', 0)
    identity = service.submit(old, value, 'en', 'uk', approval=permit)
    original = service.jobs.load(identity)
    assert permit.max_calls == 3
    assert profile_splitter(LOCAL_TRANSLATION_PROVIDER, model) is split_gemma4_v1_text
    assert profile_splitter(LOCAL_TRANSLATION_PROVIDER, next_model) is split_gemma4_v1_text
    for wrong in (model.upper(), model + '-other', next_model + '-other'):
        assert profile_splitter(LOCAL_TRANSLATION_PROVIDER, wrong) is None
    selected = service.profiles.save(replace(old, model=next_model))
    assert selected.fingerprint != old.fingerprint
    changed_plan = dict(original, profile=dict(original['profile'], model=next_model))
    assert job_parts(changed_plan) == job_parts(original)
    calls = len(local.state.calls)
    with pytest.raises(ValueError, match='refresh'):
        service.languages(selected)
    with pytest.raises(PermissionError, match='changed or was disconnected'):
        service.resume(identity)
    assert len(local.state.calls) == calls
    assert service.jobs.load(identity) == original
    service.refresh_languages(selected, approval=language_approval(selected))
    with pytest.raises(ValueError, match='approval'):
        service.submit(selected, value, 'en', 'uk', approval=permit)
    assert not [call for call in local.state.calls if call[0] == 'POST']
    assert service.jobs.load(identity) == original
    fresh = translation_approval(selected, value, 'en', 'uk', 0)
    assert fresh.max_calls == permit.max_calls == 3
    assert fresh.request_hashes != permit.request_hashes
    new_identity = service.submit(selected, value, 'en', 'uk', approval=fresh)
    assert new_identity != identity
    assert service.jobs.load(new_identity)['profile']['model'] == next_model
