"""Actual public Linux Qwen/Piper/OCR graph through the existing services.

Only authored public text and separate test libraries are used. The existing
typed graph remains intact, including its synthetic archived ASR fixture.
This never substitutes that fixture for execution of the supplied ASR worker.
The caller acquires the reviewed assets, then enforces native network isolation.
"""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from multiprocessing import get_context
import os
from pathlib import Path
from threading import Event

import pytest

from carr_library import library_backup
from carr_library.application import LibraryApp
from carr_library.assistant import translation_qwen
from carr_library.assistant.translation import (
    TranslationService, language_approval, translation_approval,
)
from carr_library.assistant.translation_state import job_parts
from carr_library.assistant.translation_structure import capture_library, source_text
from carr_library.providers import (
    BudgetLedger, DirectTransport, ProfileStore, ProviderGateway, ProviderProfile,
)
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_res12_full_graph_crash_replay import _restore_child

ENDPOINT = 'http://127.0.0.1:18089'
MODEL = 'qwen2.5-7b-instruct-q4_k_m'
RUNTIME_SHA256 = '66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5'
MODEL_SHA256 = (
    'dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db',
    '539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a',
)
EXPORT_FILES = frozenset({
    'original.txt', 'translated.txt', 'bilingual.txt', 'translation.narration.json',
    'structured-translation.json', 'structured-bilingual.html',
})
PROVENANCE = 'translation-provenance.json'


def digest(raw):
    return sha256(raw).hexdigest()


def write(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def verify_restored_export(before, after, complete, expected_hashes):
    """Keep every derivative byte; require the documented loss of live proof.

    Provider ledgers are deliberately excluded from backup. The restored
    manifest must say checkpoint-only, never claim the original live ledger.
    No other field, receipt, file, or byte difference is admitted.
    """
    assert set(expected_hashes) == EXPORT_FILES | {PROVENANCE}
    original = {path.name: path.read_bytes() for path in before.iterdir()}
    restored = {path.name: path.read_bytes() for path in after.iterdir()}
    assert set(original) == set(restored) == set(expected_hashes)
    assert {name: digest(raw) for name, raw in original.items()} == expected_hashes
    assert all(restored[name] == original[name] for name in EXPORT_FILES)
    report = json.loads(original[PROVENANCE])
    receipts = complete['receipts']
    assert receipts and any(row['operation_id'] is not None for row in receipts)
    assert all(row['operation_id'] is None or 'decoded_sha256' in row for row in receipts)
    live = ['literal' if row['operation_id'] is None else 'ledger-bound' for row in receipts]
    offline = ['literal' if row['operation_id'] is None else 'checkpoint-only' for row in receipts]
    assert report['decoded_receipt_evidence'] == live
    assert report['chunks'] == [{key: value for key, value in row.items() if key != 'text'}
                                for row in receipts]
    assert report['job_id'] == complete['id']
    assert report['source_sha256'] == complete['source_sha256']
    assert report['files'] == {name: expected_hashes[name] for name in EXPORT_FILES}
    expected = dict(report, decoded_receipt_evidence=offline)
    encoded = json.dumps(expected, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode('utf-8') + b'\n'
    assert restored[PROVENANCE] == encoded, 'Restored provenance changed beyond live-ledger evidence'
    return dict(status='PASS', changed_field='decoded_receipt_evidence',
                before_evidence=live, after_evidence=offline,
                before_sha256=expected_hashes[PROVENANCE],
                after_sha256=digest(restored[PROVENANCE]),
                provider_ledger_restored=False, unchanged_files=report['files'])


class NoVault:
    def get(self, *args):
        pytest.fail('A public local graph must not read credentials')

    def put(self, *args):
        pytest.fail('A public local graph must not write credentials')

    def delete(self, *args):
        pytest.fail('A public local graph must not delete credentials')


class ObservedTransport(DirectTransport):
    """Retain the actual request/response; never replace the model or transport."""
    def __init__(self, evidence):
        self.evidence = evidence
        self.calls = []

    def persist(self):
        (self.evidence / 'transport-progress.json').write_text(
            json.dumps(self.calls, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
            encoding='utf-8')

    def check(self, profile, headers):
        assert profile.endpoint == ENDPOINT and profile.model == MODEL
        assert profile.local and profile.credential_ref is None and not headers
        assert profile.provider == translation_qwen.ADAPTER

    def get(self, profile, route, headers, **options):
        self.check(profile, headers)
        assert route == '/v1/models'
        raw = super().get(profile, route, headers, **options)
        row = dict(method='GET', route=route, response_sha256=digest(raw))
        self.calls.append(row)
        self.persist()
        (self.evidence / f'response-{len(self.calls):03d}.json').write_bytes(raw)
        return raw

    def post(self, profile, route, payload, headers, **options):
        self.check(profile, headers)
        assert route == '/completion'
        row = dict(method='POST', route=route, request_sha256=digest(payload),
                   status='STARTED')
        self.calls.append(row)
        self.persist()
        number = len(self.calls)
        (self.evidence / f'request-{number:03d}.json').write_bytes(payload)
        raw = super().post(profile, route, payload, headers, **options)
        (self.evidence / f'response-{number:03d}.json').write_bytes(raw)
        # Production independently validates the complete b6000 response before
        # it accepts this text. Save bytes even when that validation fails.
        response = json.loads(raw)
        row.update(status='RECEIVED', response_sha256=digest(raw),
                   text=json.loads(response['content'])['translation'])
        self.persist()
        return raw

    @property
    def posts(self):
        return [row for row in self.calls if row['method'] == 'POST']


def actual_translation(app, workspace, route, evidence):
    source, target, original = (
        ('en', 'uk', 'The archive preserves the original document.\n\n'
         'The reader checks the saved citation.') if route == 'direct' else
        ('uk', 'en', 'Архів зберігає первинний документ.\n\n'
         'Читач перевіряє збережену цитату.'))
    book = app.add_text(workspace, 'Public Qwen translation source', original)
    structure = capture_library(app, [{'workspace': workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    value = source_text(structure)
    assert value == original
    observed = ObservedTransport(evidence)
    vault = NoVault()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile(id='res12-qwen-public', name='Reviewed local Qwen',
        provider=translation_qwen.ADAPTER, endpoint=ENDPOINT, model=MODEL,
        capabilities=('translation',), local=True))
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
                              vault=vault, transport=observed)
    def service():
        return TranslationService(app.root, profiles=profiles, gateway=gateway)
    current = service()
    catalog = current.refresh_languages(profile, approval=language_approval(profile))
    assert list(catalog) == translation_qwen.languages()
    preview = current.preview(profile, value, source, target, structure=structure)
    assert preview['calls'] == 2 and not observed.posts
    def submit():
        approval = translation_approval(profile, value, source, target, 0, structure=structure)
        return current.submit(profile, value, source, target, approval=approval,
            structure=structure, expected_language_catalog_sha256=preview['language_catalog_sha256'])
    identity = submit()
    initial = current.jobs.load(identity)
    parts, mask = job_parts(initial)
    remote = [i for i, flag in enumerate(mask) if flag]
    assert len(remote) == 2
    # Pre-cancel is exercised through the real service before any model POST.
    assert current.resume(identity, cancelled=lambda: True)['status'] == 'paused'
    assert not observed.posts
    stop = Event()
    def progress(done, total, message):
        if done >= remote[0] + 1:
            stop.set()
    assert current.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    prefix = deepcopy(current.jobs.load(identity))
    assert len(observed.posts) == 1 and prefix['pending'] is None
    current = service()
    assert current.resume(identity)['status'] == 'complete'
    complete = deepcopy(current.jobs.load(identity))
    assert complete['receipts'][:len(prefix['receipts'])] == prefix['receipts']
    assert len(observed.posts) == 2
    for index, row in zip(remote, observed.posts, strict=True):
        receipt = complete['receipts'][index]
        assert receipt['response_sha256'] == row['response_sha256']
        assert receipt['text'] == row['text'] and row['text'].strip()
        # The request is generated by the unchanged typed translation adapter.
        expected = json.dumps(translation_qwen.wire(parts[index], source, target),
                              ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
        # Compare parsed payloads: provider JSON key ordering is not a wire promise.
        files = sorted(evidence.glob('request-*.json'))
        assert any(json.loads(path.read_bytes()) == json.loads(expected) for path in files)
    ledger = gateway.ledger.report(identity)
    assert len(ledger) == 2 and len({row['id'] for row in ledger}) == 2
    assert all(row['state'] == 'complete' and row['estimate_micros'] == 0 for row in ledger)
    before_repeat = len(observed.calls)
    assert current.resume(identity)['status'] == 'complete'
    assert len(observed.calls) == before_repeat
    unfinished = submit()
    stop.clear()
    assert current.resume(unfinished, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    partial = deepcopy(current.jobs.load(unfinished))
    assert len(observed.posts) == 3 and partial['pending'] is None
    output = evidence / 'before'
    assert current.export(identity, output)['status'] == 'complete'
    assert (output / 'original.txt').read_bytes() == original.encode('utf-8')
    hashes = {p.name: digest(p.read_bytes()) for p in output.iterdir()}
    assert set(hashes) == EXPORT_FILES | {PROVENANCE}
    return dict(identity=identity, unfinished=unfinished, complete=complete, partial=partial,
                hashes=hashes, observed=observed, source=source, target=target,
                calls_before_restore=len(observed.calls))


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_actual_qwen_piper_ocr_crash_restore(combined, tmp_path, monkeypatch, route, request):
    evidence = Path(os.environ['CARR_RES12_QWEN_EVIDENCE']).resolve(strict=True) / request.node.name
    evidence.mkdir()
    app, _, page, *_ = combined
    record = None
    try:
        record = actual_translation(app, page.location.workspace, route, evidence)
        path = Path(__file__).with_name('qualify_public_piper_graph.py')
        spec = importlib.util.spec_from_file_location('res12_qwen_public_piper_graph', path)
        original = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(original)
        base_check = original._check_complete_graph
        boundary = 'claim' if route == 'direct' else 'database'
        crash_receipt = {}
        def crash(backup, expected):
            interrupted = tmp_path / 'qwen-graph-interrupted-root'
            process = get_context('spawn').Process(target=_restore_child,
                args=(str(backup), str(interrupted), expected, boundary))
            process.start()
            try:
                process.join(120)
                crash_receipt.update(boundary=boundary, exitcode=process.exitcode,
                    interrupted_format='plain-library-backup', recovery_route=route)
                assert not process.is_alive() and process.exitcode == 73
            finally:
                if process.is_alive():
                    process.kill()
                    process.join(10)
                process.close()
            assert (interrupted / library_backup.INCOMPLETE).is_file()
            with pytest.raises(ValueError, match='restore is incomplete'):
                LibraryApp(interrupted)
            library_backup.verify_backup(backup, expected)
            assert not (tmp_path / 'new-library').exists()
            crash_receipt.update(incomplete_root_refused=True, archive_unchanged=True)
        def checked(*args, **kwargs):
            assert 'before_restore' not in kwargs
            return base_check(*args, before_restore=crash, **kwargs)
        with monkeypatch.context() as patch:
            patch.setattr(original, '_check_complete_graph', checked)
            original.test_public_piper_and_ocr_in_complete_library(combined, tmp_path, monkeypatch, route)
        assert crash_receipt['exitcode'] == 73 and not app.root.exists()
        restored_root = tmp_path / 'new-library'
        assert not (restored_root / 'api-connections.json').exists()
        def forbidden(*args, **kwargs):
            pytest.fail('Restored translation must not issue any provider request')
        with monkeypatch.context() as patch:
            patch.setattr(DirectTransport, 'post', forbidden)
            patch.setattr(DirectTransport, 'get', forbidden)
            restored = TranslationService(restored_root)
            assert restored.jobs.load(record['identity']) == record['complete']
            assert restored.jobs.load(record['unfinished']) == record['partial']
            assert restored.resume(record['identity'])['status'] == 'complete'
            with pytest.raises(PermissionError, match='moved/restored'):
                restored.resume(record['unfinished'])
            assert restored.jobs.load(record['unfinished']) == record['partial']
            assert restored.gateway.ledger.report(record['identity']) == []
            assert restored.gateway.ledger.report(record['unfinished']) == []
            output = evidence / 'after'
            assert restored.export(record['identity'], output)['status'] == 'complete'
            export_provenance = verify_restored_export(
                evidence / 'before', output, record['complete'], record['hashes'])
            assert restored.jobs.load(record['identity']) == record['complete']
            assert restored.jobs.load(record['unfinished']) == record['partial']
        assert len(record['observed'].calls) == record['calls_before_restore']
        assert not (restored_root / 'api-connections.json').exists()
        report = dict(status='PASS', route=route, direction=record['source'] + '-' + record['target'],
            provider=translation_qwen.ADAPTER, model=MODEL, runtime_sha256=RUNTIME_SHA256,
            model_sha256=list(MODEL_SHA256), actual_translation_posts=3, restored_requests=0,
            pre_cancelled_without_dispatch=True, completed_without_repeat=True,
            moved_permission_refused=True, completed_and_partial_receipts='PASS',
            exact_translation_export=export_provenance['unchanged_files'],
            export_provenance=export_provenance, process_death=crash_receipt,
            asr_model='NOT_RUN', linguistic_quality='NOT_REVIEWED', human_listening='NOT_RUN',
            native_nvda='NOT_RUN', model_identity='WORKFLOW_HASHES_NOT_API_ATTESTATION')
        write(evidence / 'result.json', report)
        print('QWEN_PIPER_OCR_GRAPH: ' + json.dumps(report, ensure_ascii=False), flush=True)
    finally:
        if record is not None:
            write(evidence / 'transport.json', record['observed'].calls)
