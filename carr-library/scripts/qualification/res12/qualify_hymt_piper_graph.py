"""Opt-in Windows D15-B graph: actual pinned Hy-MT3, Piper and OCR.

Synthetic public inputs only. The existing typed-graph and real Piper/OCR
assertions are retained. The supplied ASR worker is still NOT_RUN.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from threading import Event

import pytest

from carr_library.assistant.translation import (
    TranslationService, language_approval, translation_approval,
)
from carr_library.assistant.translation_structure import capture_library, source_text
from carr_library.assistant.translation_state import job_parts
from carr_library.providers import (
    BudgetLedger, DirectTransport, ProviderGateway, ProviderProfile,
    ProfileStore, HYMT_CONTEXT_MODEL,
)
from tests.storage.test_backup_unified_audio import combined

ROOT = Path(__file__).resolve().parents[3]
FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
WEIGHTS = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
LOCK = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'


def digest(raw):
    return sha256(raw).hexdigest()


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def worker(manifest, directory, challenge):
    helper = load_module('res12_hymt_setup', ROOT / 'packaging/setup_local_translation.py')
    def ready(info):
        target = directory / 'ready.json'
        temp = target.with_suffix('.tmp')
        temp.write_text(json.dumps({**info, 'worker_pid': os.getpid(),
            'worker_parent_pid': os.getppid(), 'challenge': challenge}), encoding='utf-8')
        os.replace(temp, target)
    result = helper.run(manifest, cancelled=(directory / 'stop').exists, on_ready=ready,
                        approved_manifest_sha256=digest(manifest.read_bytes()))
    assert result == {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False}
    (directory / 'stopped').write_text('PASS', encoding='utf-8')


@pytest.fixture(scope='session')
def local_bridge(tmp_path_factory):
    assert sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18)
    manifest = Path(os.environ['CARR_RES12_HYMT_MANIFEST']).resolve(strict=True)
    identity = digest(manifest.read_bytes())
    directory = tmp_path_factory.mktemp('res12-hymt-bridge')
    challenge = secrets.token_hex(32)
    with (directory / 'bridge.log').open('x', encoding='utf-8') as log:
        proc = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', str(Path(__file__).resolve()),
            '--worker', str(manifest), str(directory), challenge], stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 600
            ready = directory / 'ready.json'
            while not ready.exists():
                assert proc.poll() is None and time.monotonic() < deadline, 'Bridge failed to become ready'
                time.sleep(.2)
            info = json.loads(ready.read_text(encoding='utf-8'))
            assert info['challenge'] == challenge and info['bridge_pid'] == info['worker_pid']
            assert info['worker_pid'] == proc.pid or info['worker_parent_pid'] == proc.pid
            assert info['family'] == FAMILY == HYMT_CONTEXT_MODEL
            assert info['model_sha256'] == WEIGHTS and info['source_lock_sha256'] == LOCK
            assert info['manifest_sha256'] == identity and info['api_weight_attestation'] is False
            assert info['wire_revision'] == 'explicit-context/1'
            assert info['endpoint'].startswith('http://127.0.0.1:')
            assert proc.poll() is None
            yield info
        finally:
            (directory / 'stop').write_text('stop\n', encoding='utf-8')
            try:
                assert proc.wait(timeout=90) == 0
                assert (directory / 'stopped').read_text(encoding='utf-8') == 'PASS'
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=30)
        assert digest(manifest.read_bytes()) == identity


class NoVault:
    def get(self, *args):
        pytest.fail('Unexpected credential lookup')
    def put(self, *args):
        pytest.fail('Unexpected credential write')
    def delete(self, *args):
        pytest.fail('Unexpected credential deletion')


def create_actual_translation(app, workspace, info, route, tmp_path):
    source, target, original, background = (
        ('en', 'uk', 'The archive preserves the original document.\n\nThe reader checks the saved citation.',
         'A fictional library restoration exercise.') if route == 'direct' else
        ('uk', 'en', 'Архів зберігає первинний документ.\n\nЧитач перевіряє збережену цитату.',
         'Вигаданий приклад відновлення бібліотеки.'))
    book = app.add_text(workspace, 'Local translation source', original)
    structure = capture_library(app, [{'workspace': workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    value = source_text(structure)
    assert value == original
    calls = []

    class ObservedTransport(DirectTransport):
        def post(self, profile, route, payload, headers, **kwargs):
            assert profile.endpoint == info['endpoint'] and route == '/translate-context' and not headers
            body = json.loads(payload)
            assert set(body) == {'q', 'source', 'target', 'format', 'background'}
            raw = super().post(profile, route, payload, headers, **kwargs)
            calls.append((body, digest(raw), json.loads(raw)['translatedText']))
            return raw

    vault = NoVault()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile(id='res12-hymt-local', name='Reviewed local Hy-MT3',
        provider='libretranslate-local', endpoint=info['endpoint'], model=FAMILY,
        capabilities=('translation',), local=True))
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
        vault=vault, transport=ObservedTransport())
    service = TranslationService(app.root, profiles=profiles, gateway=gateway)
    service.refresh_languages(profile, approval=language_approval(profile))
    preview = service.preview(profile, value, source, target, structure=structure, background=background)
    assert preview['calls'] >= 2 and not calls
    def submit():
        approval = translation_approval(profile, value, source, target, 0,
            structure=structure, background=background)
        return service.submit(profile, value, source, target, approval=approval,
            structure=structure, background=background,
            expected_language_catalog_sha256=preview['language_catalog_sha256'])
    identity = submit()
    initial = service.jobs.load(identity)
    parts, mask = job_parts(initial)
    remote = [i for i, flag in enumerate(mask) if flag]
    assert len(remote) == preview['calls']
    stop = Event()
    def progress(done, total, message):
        if done >= remote[0] + 1:
            stop.set()
    assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    prefix = service.jobs.load(identity)
    assert len(calls) == 1 and prefix['pending'] is None
    service = TranslationService(app.root, profiles=profiles, gateway=gateway)
    assert service.resume(identity)['status'] == 'complete'
    complete = service.jobs.load(identity)
    assert complete['receipts'][:len(prefix['receipts'])] == prefix['receipts']
    assert len(calls) == len(remote)
    for index, (body, response_hash, text) in zip(remote, calls):
        receipt = complete['receipts'][index]
        assert body == {'q': parts[index], 'source': source, 'target': target,
                        'format': 'text', 'background': background}
        assert receipt['response_sha256'] == response_hash and receipt['text'] == text and text.strip()
    ledger = gateway.ledger.report(identity)
    assert len(ledger) == len(remote) and len({row['id'] for row in ledger}) == len(remote)
    assert all(row['state'] == 'complete' and row['estimate_micros'] == 0 for row in ledger)
    # Current gateway evidence must bind decoded semantics as well as the raw
    # real response. Historical successful runs predate this atomic ledger row.
    assert gateway.ledger.translation_receipts(identity) == {
        row['operation_id']: row['decoded_sha256'] for row in complete['receipts']
        if row['operation_id'] is not None}
    # A second partially accepted job tests permission non-transfer.
    unfinished = submit()
    stop.clear()
    assert service.resume(unfinished, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    partial = service.jobs.load(unfinished)
    assert len(calls) == len(remote) + 1 and partial['pending'] is None
    assert gateway.ledger.translation_receipts(unfinished) == {
        row['operation_id']: row['decoded_sha256'] for row in partial['receipts']
        if row['operation_id'] is not None}
    out = tmp_path / 'actual-translation-before'
    assert service.export(identity, out)['status'] == 'complete'
    assert (out / 'original.txt').read_bytes() == original.encode('utf-8')
    hashes = {p.name: digest(p.read_bytes()) for p in out.iterdir()}
    assert len(hashes) >= 5
    return identity, unfinished, complete, partial, hashes, calls, len(calls), source, target


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_hymt_piper_ocr_same_library_restore(combined, tmp_path, monkeypatch, route, local_bridge):
    qualify_hymt_graph(combined, tmp_path, monkeypatch, route, local_bridge)


def qualify_hymt_graph(combined, tmp_path, monkeypatch, route, local_bridge, *,
                       before_snapshot=None, before_restore=None):
    original = load_module('res12_public_piper_graph', Path(__file__).with_name('qualify_public_piper_graph.py'))
    app, _, page, *_ = combined
    identity, unfinished, complete, partial, hashes, calls, before, source, target = create_actual_translation(
        app, page.location.workspace, local_bridge, route, tmp_path)
    marker = 'translation-provenance.json'
    live_provenance = json.loads((tmp_path / 'actual-translation-before' / marker).read_bytes())
    assert live_provenance['decoded_receipt_evidence'] == [
        'literal' if row['operation_id'] is None else 'ledger-bound' for row in complete['receipts']]
    # Keep every existing Piper/OCR/typed graph check, including source detach.
    original.qualify_public_graph(combined, tmp_path, monkeypatch, route,
                                  before_snapshot=before_snapshot, before_restore=before_restore)
    assert not app.root.exists()
    restored_root = tmp_path / 'new-library'
    assert not (restored_root / 'api-connections.json').exists()
    def forbidden(*args, **kwargs):
        pytest.fail('Restored translation must not issue any provider request')
    monkeypatch.setattr(DirectTransport, 'post', forbidden)
    monkeypatch.setattr(DirectTransport, 'get', forbidden)
    restored = TranslationService(restored_root)
    assert restored.jobs.load(identity) == complete
    assert restored.jobs.load(unfinished) == partial
    assert restored.resume(identity)['status'] == 'complete'
    with pytest.raises(PermissionError, match='moved/restored'):
        restored.resume(unfinished)
    assert restored.jobs.load(unfinished) == partial
    assert restored.gateway.ledger.report(identity) == []
    assert restored.gateway.ledger.report(unfinished) == []
    out = tmp_path / 'actual-translation-after'
    assert restored.export(identity, out)['status'] == 'complete'
    offline_hashes = {p.name: digest(p.read_bytes()) for p in out.iterdir()}
    assert set(offline_hashes) == set(hashes)
    payload_hashes = {name: value for name, value in hashes.items() if name != marker}
    assert {name: value for name, value in offline_hashes.items() if name != marker} == payload_hashes
    # Restoring deliberately excludes the live ledger. Permit exactly that
    # evidence downgrade, while requiring every other provenance field and
    # all derivative payloads to retain their independent original value.
    offline_provenance = json.loads((out / marker).read_bytes())
    assert offline_provenance == dict(live_provenance, decoded_receipt_evidence=[
        'literal' if row['operation_id'] is None else 'checkpoint-only' for row in complete['receipts']])
    assert digest((tmp_path / 'actual-translation-before' / marker).read_bytes()) == hashes[marker]
    assert len(calls) == before
    assert not (restored_root / 'api-connections.json').exists()
    print('HYMT_PIPER_OCR_GRAPH: ' + json.dumps({
        'route': route, 'direction': source + '-' + target, 'actual_translation_calls': before,
        'restored_translation_calls': 0, 'completed_and_partial_receipts': 'PASS',
        'moved_permission_refused': 'PASS', 'exact_translation_export': payload_hashes,
        'current_decoded_ledger': 'PASS',
        'restored_provenance_transition': 'ledger-bound to checkpoint-only; every other field unchanged',
        'model_sha256': WEIGHTS, 'asr_model': 'NOT_RUN', 'language_quality': 'NOT_RUN',
    }, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    assert len(sys.argv) == 5 and sys.argv[1] == '--worker'
    worker(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
