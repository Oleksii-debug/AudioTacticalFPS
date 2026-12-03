"""Synthetic local HTTP through the actual HPLT gateway and durable service.

The fixture echoes text explicitly; it establishes no model or linguistic result.
"""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import translation_hplt as hplt
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_state import job_parts, validate_language_cache, validate_translation_job
from carr_library.assistant.translation_structure import capture_text
from carr_library.providers import BudgetLedger, ProfileStore, ProviderError, ProviderGateway, ProviderProfile


@pytest.fixture
def local(tmp_path):
    state = SimpleNamespace(calls=[], entered=Event(), release=Event(), quiet=False, invalid=False)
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
            state.calls.append(('GET', self.path, None, dict(self.headers)))
            self.send([dict(code='en', name='English', targets=['uk']),
                       dict(code='uk', name='Українська', targets=['en'])])
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            state.calls.append(('POST', self.path, body, dict(self.headers)))
            state.entered.set()
            if state.quiet and not state.release.wait(8):
                return
            result = {'translatedText': body['q']}
            if state.invalid:
                result['detectedLanguage'] = None
            self.send(result)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    try:
        app = LibraryApp(tmp_path / 'library')
        profiles = ProfileStore(app.root / 'api-connections.json')
        selected = profiles.save(ProviderProfile('hplt', 'Explicit synthetic HPLT wire',
            hplt.ADAPTER, f'http://127.0.0.1:{server.server_port}', hplt.MODEL,
            ('translation',), local=True))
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


def test_actual_transport_pause_reopen_and_export_preserve_all_original_text(local, tmp_path):
    original = '# Public source\r\n\r\n' + ('Exact QX-17 and A_B-09 &amp; literal. ' * 400)
    original += '\r\n\r\n```text\n{literal unchanged}\n```\n'
    identity = submit(local, original, structure=capture_text(original, markdown=True))
    initial = local.service.jobs.load(identity)
    assert initial['schema'] == 'carr-translation-job/6'
    parts, mask = job_parts(initial)
    assert ''.join(parts) == original and sum(mask) > 2
    assert initial['approval']['mode'] == 'LOCAL_ONLY'
    assert initial['approval']['budget_micros'] == 0
    stop = Event()
    result = local.service.resume(identity, cancelled=stop.is_set,
        progress=lambda *args: stop.set() if len(local.state.calls) > 1 else None)
    assert result['status'] == 'paused'
    accepted = deepcopy(local.service.jobs.load(identity)['receipts'])
    assert accepted and len(accepted) < len(parts)
    reopened = TranslationService(local.app.root)
    assert reopened.resume(identity)['status'] == 'complete'
    complete = reopened.jobs.load(identity)
    assert complete['receipts'][:len(accepted)] == accepted
    assert ''.join(row['text'] for row in complete['receipts']) == original
    calls = len(local.state.calls)
    assert reopened.resume(identity)['status'] == 'complete'
    assert len(local.state.calls) == calls
    destination = tmp_path / 'export'
    reopened.export(identity, destination)
    assert (destination / 'original.txt').read_bytes() == original.encode()
    assert (destination / 'translated.txt').read_bytes() == original.encode()
    report = json.loads((destination / 'translation-provenance.json').read_text(encoding='utf-8'))
    assert report['provider'] == hplt.ADAPTER and report['model'] == hplt.MODEL
    assert 'HPLT' in report['local_protocol'] and not report['quotation_authority']
    assert report['local_runtime_identity'] == 'not attested by the local API'
    assert report['automated_translation_quality'] == 'not independently qualified'
    assert len([row for row in local.state.calls if row[0] == 'POST']) == sum(mask)
    assert local.state.calls[0][:3] == ('GET', '/languages', None)
    for method, route, body, headers in local.state.calls:
        assert not any(key.casefold() in ('authorization', 'x-api-key') for key in headers)
        if method == 'POST':
            assert route == '/translate'
            assert set(body) == {'q', 'source', 'target', 'format'}
            assert body['source'] == 'en' and body['target'] == 'uk' and body['format'] == 'text'


def test_fresh_family_cache_and_protocol_bound_checkpoint_cannot_reuse_old_versions(local, monkeypatch):
    cache = json.loads(local.service.jobs.cache_path(local.profile).read_text(encoding='utf-8'))
    assert cache['schema'] == 'carr-translation-languages/5'
    assert validate_language_cache(cache) == cache
    for changes in (
        {'schema': 'carr-translation-languages/4'},
        {'model': 'qwen2.5-7b-instruct-q4_k_m'},
        {'languages': [dict(language='en', name='English', targets=['uk'])]},
    ):
        with pytest.raises(ValueError):
            validate_language_cache({**cache, **changes})
    identity = submit(local, 'Exact original.')
    saved = local.service.jobs.load(identity)
    for schema in ('carr-translation-job/4', 'carr-translation-job/5'):
        with pytest.raises(ValueError):
            validate_translation_job({**saved, 'schema': schema})
    monkeypatch.setattr(hplt, 'PROTOCOL', hplt.PROTOCOL + '-different')
    with pytest.raises(ValueError):
        validate_translation_job(saved)
    assert len(local.state.calls) == 1


def test_uncertain_native_http_cancellation_never_replays_selected_text(local):
    identity = submit(local, 'One exact original QX-17.')
    local.state.quiet = True
    stopped, errors = Event(), []
    def operation():
        try:
            local.service.resume(identity, cancelled=stopped.is_set)
        except Exception as error:
            errors.append(error)
    worker = Thread(target=operation)
    worker.start()
    try:
        assert local.state.entered.wait(3)
        stopped.set()
        worker.join(3)
        assert not worker.is_alive()
        assert errors and isinstance(errors[0], ProviderError)
        saved = local.service.jobs.load(identity)
        assert saved['pending'] is not None and not saved['receipts']
        calls = len(local.state.calls)
        with pytest.raises(ProviderError):
            local.service.resume(identity)
        assert len(local.state.calls) == calls
    finally:
        stopped.set()
        local.state.release.set()
        worker.join(5)
        assert not worker.is_alive()


def test_incompatible_response_keeps_unresolved_intent_and_has_no_fallback(local):
    local.state.invalid = True
    identity = submit(local, 'Exact original; do not retry elsewhere.')
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    saved = local.service.jobs.load(identity)
    assert saved['pending'] is not None and not saved['receipts']
    with pytest.raises(ProviderError):
        local.service.resume(identity)
    assert len(local.state.calls) == 2


def test_complete_backup_retains_hplt_history_without_restoring_connection_permission(local, tmp_path):
    from carr_library.assistant.translation_structure import source_text
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    from tests.storage.test_translation_structure_backup import selection
    app, workspace, book, document = selection(local.service)
    original = source_text(document)
    identity = submit(local, original, structure=document)
    assert local.service.resume(identity)['status'] == 'complete'
    app.update_metadata(workspace, book['edition'], title='Later source title')
    app.archive_workspace(workspace)
    backup, restored = tmp_path / 'backup', tmp_path / 'restored'
    checksum = create_backup(app, backup)
    verify_backup(backup, checksum)
    restore_backup(backup, restored, checksum)
    assert not (restored / 'api-connections.json').exists()
    assert not (restored / 'api-operations.sqlite').exists()
    calls = len(local.state.calls)
    offline = TranslationService(restored)
    offline.export(identity, tmp_path / 'restored-export')
    assert (tmp_path / 'restored-export/original.txt').read_bytes() == original.encode()
    assert (tmp_path / 'restored-export/translated.txt').read_bytes() == original.encode()
    assert offline.gateway.ledger.report(identity) == []
    assert len(local.state.calls) == calls
