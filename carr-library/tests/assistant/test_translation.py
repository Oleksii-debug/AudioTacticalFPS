"""Real files, locks, receipts and exports with synthetic provider responses only."""
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import shutil
import socket
from threading import Event, Thread
import pytest

from carr_library.assistant.models import canonical
from carr_library.assistant.state import atomic_json
from carr_library.assistant.translation import (
    TranslationService, language_approval, translation_approval, split_text)
from carr_library.assistant.translation_state import (
    TranslationStore, allocations, is_state_path, snapshot_guard, state_limit,
    state_paths, validate_state_document, validate_state_tree, validate_translation_job)
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.providers import (
    BudgetLedger, ProfileStore, ProviderError, ProviderGateway, ProviderProfile,
    GOOGLE_TRANSLATION_ENDPOINT, decoded_translation_sha256)
from carr_library.reader.narration_text import NarrationDraft

SECRET = 'synthetic-account-key-do-not-send'


class Vault:
    def __init__(self):
        self.values = {}
        self.on_get = lambda: None

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        self.on_get()
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class Transport:
    def __init__(self):
        self.calls, self.error = [], None

    def get(self, profile, route, headers, **kwargs):
        self.calls.append(('languages', profile.id, route, dict(headers)))
        if self.error:
            raise self.error
        return json.dumps({'data': {'languages': [
            {'language': 'en', 'name': 'English'}, {'language': 'uk', 'name': 'Ukrainian'},
            {'language': 'sl', 'name': 'Slovenian'}]}}).encode()

    def post(self, profile, route, payload, headers, **kwargs):
        self.calls.append(('text', profile.id, json.loads(payload), dict(headers)))
        if self.error:
            raise self.error
        return json.dumps({'data': {'translations': [{
            'translatedText': 'ПЕРЕКЛАД: ' + json.loads(payload)['q'],
            'detectedSourceLanguage': 'en', 'model': 'nmt'}]}}).encode()


@pytest.fixture
def ready(tmp_path, monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: pytest.fail('No real network in this suite'))
    root = tmp_path / 'library'
    root.mkdir()
    vault, transport = Vault(), Transport()
    profiles = ProfileStore(root / 'api-connections.json', vault)
    selected = profiles.save(ProviderProfile(
        'google-test', 'Synthetic NMT account', 'google-translation-v2',
        GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)), secret=SECRET)
    gateway = ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), vault=vault, transport=transport)
    service = TranslationService(root, gateway=gateway, profiles=profiles)
    service.refresh_languages(selected, approval=language_approval(selected))
    return service, selected, vault, transport


def submit(service, selected, value='Synthetic source', **changes):
    permit = translation_approval(selected, value, 'en', 'uk', 2_000_000)
    return service.submit(selected, value, 'en', 'uk', approval=permit, **changes)


def text_calls(transport):
    return [row for row in transport.calls if row[0] == 'text']


def test_opening_preview_and_submit_never_send_selected_text(ready):
    service, selected, _, transport = ready
    value = 'Український synthetic source 🙂\r\n' * 300
    result = service.preview(selected, value, 'en', 'uk', rate_per_million='20')
    assert result['source_sha256'] == sha256(value.encode()).hexdigest()
    assert Decimal(result['estimated_cost']) == Decimal(len(value)) * 20 / 1_000_000
    identity = submit(service, selected, value)
    assert service.jobs.load(identity)['schema'] == 'carr-translation-job/1'
    assert not text_calls(transport)
    assert len(transport.calls) == 1


def test_typed_translation_never_writes_generic_assistant_checkpoint(ready):
    service, selected, _, _ = ready
    identity = submit(service, selected)
    assert service.jobs.path(identity).parent == service.root / 'state' / 'translation'
    assert not (service.root / 'state' / 'assistant').exists()
    validate_translation_job(service.jobs.load(identity), identity=identity)


@pytest.mark.parametrize('source,target', [('xx', 'uk'), ('en', 'xx'), ('en', 'en')])
def test_supported_pair_is_required_before_job_creation(ready, source, target):
    service, selected, _, transport = ready
    with pytest.raises(ValueError):
        service.preview(selected, 'Synthetic source', source, target)
    assert not text_calls(transport)


def test_preview_requires_exact_profile_language_inventory(ready):
    service, selected, _, transport = ready
    service._languages_path(selected).unlink()
    with pytest.raises(ValueError, match='fetch the supported'):
        service.preview(selected, 'Synthetic source', 'en', 'uk')
    assert not text_calls(transport)


@pytest.mark.parametrize('change', ['text', 'target', 'profile', 'calls', 'mode', 'currency', 'loopback'])
def test_submit_cannot_expand_reviewed_authority(ready, change):
    service, selected, _, transport = ready
    value, target = 'Original exact text', 'uk'
    permit = translation_approval(selected, value, 'en', target, 100)
    if change == 'text':
        value = 'Different text'
    elif change == 'target':
        target = 'sl'
    elif change == 'profile':
        permit = replace(permit, profile_fingerprint='f' * 64)
    else:
        permit = replace(permit, **{
            'calls': {'max_calls': 2}, 'mode': {'mode': 'LOCAL_ONLY'},
            'currency': {'currency': 'EUR'}, 'loopback': {'allow_loopback': True},
        }[change])
    with pytest.raises(ValueError):
        service.submit(selected, value, 'en', target, approval=permit)
    assert not text_calls(transport) and not service.list()


def test_accepted_chunks_survive_restart_and_never_rebill(ready):
    service, selected, _, transport = ready
    source = 'Synthetic paragraph. ' * 1000
    identity = submit(service, selected, source)
    stop = Event()
    result = service.resume(identity, cancelled=stop.is_set, progress=lambda *args: stop.set())
    assert result['status'] == 'paused' and result['completed'] == 1
    before = len(text_calls(transport))
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    assert reopened.resume(identity)['status'] == 'complete'
    expected = sum(bool(part.strip()) for part in split_text(source))
    assert len(text_calls(transport)) == expected and before == 1
    reopened.resume(identity)
    assert len(text_calls(transport)) == expected
    assert sum(row['estimate_micros'] for row in service.gateway.ledger.report(identity)) == 2_000_000


def test_whitespace_chunks_are_preserved_without_billable_requests(ready):
    service, selected, _, transport = ready
    source = ' ' * 4500 + 'Synthetic source\r\n'
    identity = submit(service, selected, source)
    result = service.resume(identity)
    job = service.jobs.load(identity)
    assert result['status'] == 'complete' and job['receipts'][0]['text'] == ' ' * 4500
    assert job['receipts'][0]['operation_id'] is None and job['allocations'][0] is None
    assert len(text_calls(transport)) == job['approval']['max_calls'] == 1


def test_known_unsent_pause_can_resume_exact_call(ready):
    service, selected, vault, transport = ready
    identity = submit(service, selected)
    stop = Event()
    vault.on_get = stop.set
    result = service.resume(identity, cancelled=stop.is_set)
    assert result['status'] == 'paused' and result['completed'] == 0
    assert service.gateway.ledger.report(identity)[0]['state'] == 'cancelled_before_send'
    assert not text_calls(transport)
    vault.on_get = lambda: None
    stop.clear()
    assert service.resume(identity, cancelled=stop.is_set)['status'] == 'complete'
    assert len(text_calls(transport)) == 1


def test_uncertain_charge_survives_restart_without_automatic_retry(ready):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    transport.error = RuntimeError('Synthetic transport leak: ' + SECRET)
    with pytest.raises(ProviderError) as caught:
        service.resume(identity)
    assert SECRET not in str(caught.value)
    assert service.jobs.load(identity)['status'] == 'attention'
    assert service.gateway.ledger.report(identity)[0]['state'] == 'uncertain'
    transport.error = None
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    with pytest.raises(ProviderError, match='not retried'):
        reopened.resume(identity)
    assert len(text_calls(transport)) == 1


def test_lost_paid_output_checkpoint_blocks_rebilling(ready, monkeypatch):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    save = service.jobs.save
    def full_disk(value, **kwargs):
        if value['receipts']:
            raise OSError('synthetic full disk after paid response')
        return save(value, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(service.jobs, 'save', full_disk)
        with pytest.raises(OSError):
            service.resume(identity)
    assert service.jobs.load(identity)['pending'] is not None
    assert service.gateway.ledger.report(identity)[0]['state'] == 'complete'
    with pytest.raises(ProviderError, match='paid output is missing'):
        service.resume(identity)
    assert len(text_calls(transport)) == 1


def test_failed_intent_publication_sends_no_request(ready, monkeypatch):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    save = service.jobs.save
    def stop_intent(value, **kwargs):
        if value['pending'] is not None:
            raise OSError('synthetic disk failure')
        return save(value, **kwargs)
    monkeypatch.setattr(service.jobs, 'save', stop_intent)
    with pytest.raises(OSError):
        service.resume(identity)
    assert not text_calls(transport) and not service.gateway.ledger.report(identity)


@pytest.mark.parametrize('change', ['profile-renamed', 'profile-removed', 'ledger-replaced', 'root-moved'])
def test_live_binding_changes_revoke_saved_remote_permission(ready, tmp_path, change):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    if change == 'profile-renamed':
        service.profiles.save(replace(selected, name='Different reviewed account name'))
    elif change == 'profile-removed':
        service.profiles.remove(selected.id)
    elif change == 'ledger-replaced':
        ledger_path = service.gateway.ledger.path
        ledger_path.rename(ledger_path.with_suffix('.retained'))
        BudgetLedger(ledger_path)
    else:
        moved = tmp_path / 'restored-library'
        shutil.copytree(service.root, moved)
        service = TranslationService(moved, profiles=ProfileStore(moved / 'api-connections.json', service.profiles.vault),
            gateway=ProviderGateway(BudgetLedger(moved / 'api-operations.sqlite'),
                                    vault=service.profiles.vault, transport=transport))
    with pytest.raises((PermissionError, ValueError)):
        service.resume(identity)
    assert not text_calls(transport)


def test_unknown_pending_intent_without_ledger_never_restarts_silently(ready):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    job = service.jobs.load(identity)
    job['status'] = 'running'
    job['pending'] = {'index': 0, 'operation_id': identity + '_0'}
    service.jobs.save(job)
    with pytest.raises(ProviderError, match='unresolved'):
        service.resume(identity)
    assert not text_calls(transport)


def test_export_is_new_source_pinned_narration_derivative(ready, tmp_path):
    service, selected, _, transport = ready
    source = 'Original synthetic source.\r\nУкраїнський текст.'
    original = tmp_path / 'source.txt'
    original.write_bytes(source.encode())
    identity = submit(service, selected, source)
    assert service.resume(identity)['status'] == 'complete'
    target = tmp_path / 'new-translation'
    service.export(identity, target)
    assert original.read_bytes() == (target / 'original.txt').read_bytes() == source.encode()
    draft = NarrationDraft.from_dict(json.loads((target / 'translation.narration.json').read_text(encoding='utf-8')),
                                    source_text=source, source_id='translation-source:' + sha256(source.encode()).hexdigest())
    assert draft.text != source and draft.source_range(0, len(draft.text))[2] is False
    assert draft.undo() and draft.text == source
    report = json.loads((target / 'translation-provenance.json').read_text())
    assert report['source_is_immutable'] is True and report['quotation_authority'] is False
    for name, digest in report['files'].items():
        assert sha256((target / name).read_bytes()).hexdigest() == digest
    for file in target.iterdir():
        assert SECRET not in file.read_text(encoding='utf-8')
        assert selected.credential_ref not in file.read_text(encoding='utf-8')
    with pytest.raises(FileExistsError):
        service.export(identity, target)
    with pytest.raises(ValueError, match='outside'):
        service.export(identity, service.root / 'forbidden-export')
    assert not (service.root / 'forbidden-export').exists()
    assert len(text_calls(transport)) == 1


def test_complete_restored_derivative_exports_offline_without_rebinding(ready, tmp_path):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    service.resume(identity)
    moved = tmp_path / 'restored-library'
    shutil.copytree(service.root, moved)
    restored = TranslationService(moved)
    output = tmp_path / 'restored-export'
    restored.export(identity, output)
    assert (output / 'translation-provenance.json').is_file()
    assert len(text_calls(transport)) == 1


@pytest.mark.parametrize('mutation', ['text', 'detected', 'remove-marker', 'remove-ledger-proof'])
@pytest.mark.parametrize('complete', [False, True])
def test_decoded_receipts_block_rehashed_semantics_without_rebilling(ready, tmp_path, mutation, complete):
    service, selected, _, transport = ready
    identity = submit(service, selected, 'Original source. ' * 600)
    stop = Event()
    service.resume(identity, cancelled=stop.is_set,
                   progress=lambda *args: None if complete else stop.set())
    value = service.jobs.load(identity)
    assert value['status'] == ('complete' if complete else 'paused')
    row = next(r for r in value['receipts'] if r['operation_id'] is not None)
    ledger = service.gateway.ledger
    assert ledger.translation_receipts(identity)[row['operation_id']] == row['decoded_sha256']
    if mutation == 'text':
        row['text'] = 'Rehashed substituted translation'
        row['translation_sha256'] = sha256(row['text'].encode()).hexdigest()
    elif mutation == 'detected':
        row['detected_source'] = 'sl'
    elif mutation == 'remove-marker':
        del row['decoded_sha256']
    else:
        with ledger._db() as db:
            db.execute('DELETE FROM translation_receipt WHERE id=?', (row['operation_id'],))
    if mutation in ('text', 'detected'):
        row['decoded_sha256'] = decoded_translation_sha256(row['text'], row['detected_source'])
    # Pure validation cannot attest the original response independently.
    validate_translation_job(value)
    atomic_json(service.jobs.path(identity), value)
    before = len(transport.calls)
    with pytest.raises(PermissionError, match='Decoded translation receipt'):
        service.resume(identity)
    if complete:
        output = tmp_path / 'rejected-export'
        with pytest.raises(PermissionError, match='Decoded translation receipt'):
            service.export(identity, output)
        assert not output.exists()
    assert len(transport.calls) == before


def test_decoded_receipts_keep_historical_checkpoint_and_offline_export(ready, tmp_path):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    service.resume(identity)
    job = service.jobs.load(identity)
    row = next(r for r in job['receipts'] if r['operation_id'] is not None)
    ledger = service.gateway.ledger
    assert ledger.translation_receipts(identity)[row['operation_id']] == row['decoded_sha256']
    live = tmp_path / 'live-export'
    service.export(identity, live)
    assert json.loads((live / 'translation-provenance.json').read_text())['decoded_receipt_evidence'] == ['ledger-bound']
    moved = tmp_path / 'copied-proof-library'
    shutil.copytree(service.root, moved)
    restored = TranslationService(moved)
    offline = tmp_path / 'offline-export'
    restored.export(identity, offline)
    assert json.loads((offline / 'translation-provenance.json').read_text())['decoded_receipt_evidence'] == ['checkpoint-only']
    # Simulate the genuine older wire-only format, without manufacturing a proof.
    del row['decoded_sha256']
    with ledger._db() as db:
        db.execute('DELETE FROM translation_receipt WHERE id=?', (row['operation_id'],))
    atomic_json(service.jobs.path(identity), job)
    before = service.jobs.path(identity).read_bytes()
    assert service.resume(identity)['status'] == 'complete'
    historical = tmp_path / 'historical-export'
    service.export(identity, historical)
    assert json.loads((historical / 'translation-provenance.json').read_text())['decoded_receipt_evidence'] == ['legacy-wire-only']
    assert service.jobs.path(identity).read_bytes() == before
    assert len(text_calls(transport)) == 1


def test_pure_snapshot_validation_and_same_owner_lock_reuse(ready):
    service, selected, _, _ = ready
    identity = submit(service, selected)
    before = {path.name: path.read_bytes() for path in state_paths(service.root)}
    with service.jobs.lock(identity):
        with exclusive_writer(service.root), snapshot_guard(service.root):
            validate_state_tree(None, service.root)
            paths = state_paths(service.root)
            assert len(paths) == 2
            for path in paths:
                relative = path.relative_to(service.root).as_posix()
                assert is_state_path(relative)
                assert len(path.read_bytes()) <= state_limit(relative)
                validate_state_document(path.name, path.read_bytes())
    assert before == {path.name: path.read_bytes() for path in state_paths(service.root)}


def test_snapshot_cannot_borrow_another_threads_live_job_guard(ready):
    service, selected, _, _ = ready
    identity = submit(service, selected)
    entered, release = Event(), Event()
    errors = []
    def hold():
        try:
            with service.jobs.lock(identity):
                entered.set()
                assert release.wait(5)
        except BaseException as exc:
            errors.append(exc)
    worker = Thread(target=hold)
    worker.start()
    try:
        assert entered.wait(5)
        with exclusive_writer(service.root):
            with pytest.raises(RuntimeError):
                with snapshot_guard(service.root):
                    pytest.fail('Snapshot borrowed another owner lock')
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive() and not errors


@pytest.mark.parametrize('mutation', ['extra-field', 'source', 'chunk-hash', 'budget-type', 'pending-index',
                                    'complete-early', 'profile-secret', 'receipt-order'])
def test_forged_state_is_rejected_before_resume_or_backup(ready, mutation):
    service, selected, _, transport = ready
    identity = submit(service, selected)
    if mutation in ('chunk-hash', 'receipt-order'):
        service.resume(identity)
    value = service.jobs.load(identity)
    if mutation == 'extra-field':
        value['unknown'] = True
    elif mutation == 'source':
        value['source_text'] += 'tampered'
    elif mutation == 'chunk-hash':
        value['receipts'][0]['translation_sha256'] = 'f' * 64
    elif mutation == 'budget-type':
        value['allocations'][0] = float(value['allocations'][0])
    elif mutation == 'pending-index':
        value['pending'] = {'index': 2, 'operation_id': identity + '_2'}
    elif mutation == 'complete-early':
        value['status'] = 'complete'
    elif mutation == 'profile-secret':
        value['profile']['api_key'] = SECRET
    else:
        value['receipts'][0]['index'] = True
    raw = canonical(value).encode()
    with pytest.raises(ValueError):
        validate_state_document(identity + '.json', raw)
    atomic_json(service.jobs.path(identity), value)  # Simulate untrusted/damaged storage, bypassing writer validation.
    before = len(transport.calls)
    with pytest.raises(ValueError):
        service.resume(identity)
    with pytest.raises(ValueError):
        validate_state_tree(None, service.root)
    assert len(transport.calls) == before


def test_snapshot_rejects_unknown_files_and_traversal(ready):
    service, _, _, _ = ready
    for relative in ('state/translation/../secret.json', 'state/translation/nested/' + 'a' * 32 + '.json',
                     'state/translation/.state.lock', 'state/assistant/' + 'a' * 32 + '.json'):
        assert not is_state_path(relative)
    rogue = service.directory / 'unknown.json'
    rogue.write_text('{}')
    with pytest.raises(ValueError, match='Unexpected'):
        state_paths(service.root)


def test_chunking_and_integer_allocations_preserve_all_unicode():
    source = '  абв🙂\r\n' * 3000
    parts = split_text(source)
    assert ''.join(parts) == source and max(map(len, parts)) <= 4500
    reserved = allocations(parts, 7)
    assert sum(value for value in reserved if value is not None) == 7
    assert all(value is None or type(value) is int for value in reserved)


@pytest.mark.parametrize('point', ['intent', 'accepted-output', 'ledger-read'])
def test_res12_settlement_failure_preserves_primary_error_and_inert_receipt(ready, monkeypatch, point):
    import errno
    service, selected, _, transport = ready
    identity = submit(service, selected)
    save = service.jobs.save
    operations = service._operations
    primary = OSError(errno.ENOSPC, 'primary translation checkpoint failure')
    secondary = OSError(errno.EIO, 'secondary translation settlement failure')
    attempted = False

    def fail_save(value, **kwargs):
        nonlocal attempted
        if value['status'] == 'attention':
            raise secondary
        if (point == 'intent' and value['pending'] is not None
                or point == 'accepted-output' and value['receipts']):
            attempted = True
            raise primary
        return save(value, **kwargs)

    def fail_ledger(value):
        if attempted:
            raise secondary
        return operations(value)

    def fail_send(*args, **kwargs):
        nonlocal attempted
        attempted = True
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(service.jobs, 'save', fail_save)
        if point == 'ledger-read':
            patch.setattr(service, '_operations', fail_ledger)
            patch.setattr(service.gateway, 'perform', fail_send)
        with pytest.raises(OSError) as exc:
            service.resume(identity)
    assert exc.value is primary
    assert any('Could not settle translation checkpoint: OSError' in note
               for note in getattr(primary, '__notes__', []))
    saved = service.jobs.load(identity)
    assert saved['source_text'] == 'Synthetic source'
    assert saved['receipts'] == []
    if point == 'intent':
        assert saved['pending'] is None
        assert not text_calls(transport)
        assert service.resume(identity)['status'] == 'complete'
    else:
        assert saved['pending'] == {'index': 0, 'operation_id': identity + '_0'}
        before = len(text_calls(transport))
        assert before == (1 if point == 'accepted-output' else 0)
        with pytest.raises(ProviderError, match='not retried'):
            service.resume(identity)
        assert len(text_calls(transport)) == before

@pytest.mark.parametrize('version', ['6', '7', '8'])
def test_canonical_qwen_checkpoint_version_keeps_exact_approved_receipts(tmp_path, version):
    """Published schemas must preserve their exact approved Qwen wire."""
    from copy import deepcopy
    from dataclasses import asdict
    from carr_library.assistant import translation_qwen as qwen
    from carr_library.assistant import translation_state as state
    from carr_library.assistant.translation_structure import capture_text

    profile = ProviderProfile('qwen-compat', 'Synthetic checkpoint',
        qwen.ADAPTER, 'http://127.0.0.1:18089', qwen.MODEL,
        ('translation',), local=True)
    source = 'Preserve QX-17.\r\n\r\nAnother synthetic paragraph.'
    structure = capture_text(source, markdown=True)
    approval = translation_approval(profile, source, 'en', 'uk', 0, structure=structure)
    job = {
        'schema': 'carr-translation-job/6', 'id': approval.job_id,
        'library_root': str(tmp_path), 'ledger_identity': [1, 2],
        'created': '2026-12-03T00:00:00+00:00', 'updated': '2026-12-03T00:00:00+00:00',
        'status': 'complete', 'profile': json.loads(json.dumps(asdict(profile))),
        'title': 'Synthetic checkpoint', 'source_text': source,
        'source_sha256': state.text_hash(source), 'source_language': 'en',
        'target_language': 'uk', 'language_catalog_sha256': 'c' * 64,
        'approval': json.loads(json.dumps(asdict(approval))), 'glossary': '',
        'structure': structure, 'pending': None,
    }
    parts, mask = state.job_parts(job)
    job['allocations'] = state.allocations(parts, 0, mask=mask)
    job['receipts'] = [
        {'index': index, 'source_sha256': state.text_hash(part), 'text': part,
         'translation_sha256': state.text_hash(part), 'detected_source': None,
         'operation_id': approval.job_id + '_' + str(index) if remote else None,
         'request_hash': state.translation_request(profile, part, 'en', 'uk').fingerprint(profile)
                         if remote else None,
         'response_sha256': state.text_hash('synthetic reply: ' + part) if remote else None}
        for index, (part, remote) in enumerate(zip(parts, mask))
    ]
    assert state.validate_translation_job(job) is job
    job['schema'] = 'carr-translation-job/' + version
    before = deepcopy(job)
    assert not state.is_hymt_job(job)
    expected_splitter = qwen.split_text if version == '8' else qwen.identifier_split_text
    assert state.job_splitter(job) is expected_splitter
    assert state.job_parts(job) == (parts, mask)
    assert state.validate_translation_job(job) is job
    assert job == before
    corrupt = deepcopy(job)
    first = next(index for index, remote in enumerate(mask) if remote)
    corrupt['receipts'][first]['request_hash'] = 'f' * 64
    with pytest.raises(ValueError):
        state.validate_translation_job(corrupt)


@pytest.mark.parametrize('version', ['6', '7'])
def test_shared_translation_schema_discriminates_exact_hymt_model(version):
    from carr_library.assistant import translation_state as state
    from carr_library.assistant import translation_qwen as qwen

    job = {'schema': 'carr-translation-job/' + version, 'profile': {
        'provider': state.LOCAL_TRANSLATION_PROVIDER, 'model': state.HYMT_MODEL}}
    assert state.is_hymt_job(job)
    assert state.job_splitter(job) is state._hymt_split_text
    job['profile']['model'] = 'unreviewed-model'
    assert not state.is_hymt_job(job)
    job['profile'] = {'provider': qwen.ADAPTER, 'model': qwen.MODEL}
    assert not state.is_hymt_job(job)
    assert state.job_splitter(job) is qwen.identifier_split_text




@pytest.mark.parametrize('limit', [2, 3])
def test_rendered_seam_counts_toward_durable_output_budget(ready, monkeypatch, limit):
    from carr_library.assistant import translation, translation_state
    service, selected, _, transport = ready
    source = 'a' * 4499 + ' b'
    assert split_text(source) == ('a' * 4499 + ' ', 'b')
    identity = submit(service, selected, source)
    def post(profile, route, payload, headers, **kwargs):
        transport.calls.append(('text', profile.id, json.loads(payload), dict(headers)))
        return json.dumps({'data': {'translations': [{
            'translatedText': 'x', 'detectedSourceLanguage': 'en', 'model': 'nmt'}]}}).encode()
    monkeypatch.setattr(transport, 'post', post)
    monkeypatch.setattr(translation, 'MAX_OUTPUT_CHARACTERS', limit)
    monkeypatch.setattr(translation_state, 'MAX_OUTPUT_CHARACTERS', limit)
    if limit == 2:
        with pytest.raises(ValueError, match='storage budget'):
            service.resume(identity)
        saved = service.jobs.load(identity)
        assert saved['status'] == 'attention'
        assert len(saved['receipts']) == 1 and saved['pending']['index'] == 1
        with pytest.raises(ProviderError, match='paid output is missing'):
            service.resume(identity)
    else:
        assert service.resume(identity)['status'] == 'complete'
        saved = service.jobs.load(identity)
        assert translation_state.rendered_translation(saved) == 'x x'
        monkeypatch.setattr(translation_state, 'MAX_OUTPUT_CHARACTERS', 2)
        with pytest.raises(ValueError, match='storage budget'):
            validate_translation_job(saved)
    assert len(text_calls(transport)) == 2



@pytest.mark.parametrize('change', ['rename', 'reorder', 'add', 'remove', 'same'])
def test_controller_binds_reviewed_language_catalog_to_new_checkpoint(ready, monkeypatch, change):
    """The actual service may refresh a still-supported pair during consent."""
    from carr_library.ui.translation_dialog import TranslationController
    service, profile, vault, transport = ready
    controller = TranslationController(service.root, service=service)
    chosen = (profile, 'Олена, 17 — bank / берег.', 'en', 'uk', '1')
    first = controller.preview(*chosen)
    rows = list(service.languages(profile))
    if change == 'rename':
        rows[0] = {**rows[0], 'name': 'English revised'}
    elif change == 'reorder':
        rows.reverse()
    elif change == 'add':
        rows.append({'language': 'de', 'name': 'German'})
    elif change == 'remove':
        rows = [row for row in rows if row['language'] != 'sl']
    # Discovery remains a separate explicit approved operation, no text POST.
    monkeypatch.setattr(transport, 'get', lambda *args, **kwargs:
        json.dumps({'data': {'languages': rows}}).encode())
    service.refresh_languages(profile, approval=language_approval(profile))
    current = service.preview(profile, chosen[1], 'en', 'uk')
    if current['language_catalog_sha256'] != first['language_catalog_sha256']:
        with pytest.raises(PermissionError, match='inventory changed'):
            controller.submit(*chosen, approved=True)
        assert controller.reviewed is None and service.list() == ()
        with pytest.raises(PermissionError, match='Preview'):
            controller.submit(*chosen, approved=True)
        assert not text_calls(transport)
        controller.preview(*chosen)
    else:
        # A fresh discovery with identical admitted rows does not invalidate
        # consent merely because its operation ID and timestamp changed.
        assert change == 'same' or change == 'reorder'
    identity = controller.submit(*chosen, approved=True)
    assert service.jobs.load(identity)['language_catalog_sha256'] == current['language_catalog_sha256']
    assert not text_calls(transport)
