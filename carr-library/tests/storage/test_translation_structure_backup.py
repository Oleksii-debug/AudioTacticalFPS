"""Current complete backup preserves structured derivatives without remote authority."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant.state import atomic_json
from carr_library.assistant.translation import TranslationService
from carr_library.assistant.translation_state import validate_translation_job
from carr_library.assistant.translation_structure import capture_library, source_text
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from tests.assistant.test_translation import ready, text_calls, SECRET
from tests.assistant.test_translation_structure import submit


def selection(service):
    app = LibraryApp(service.root)
    workspace = app.create_workspace('Structured backup source')
    book = app.add_text(workspace, 'Original source', '# Exact title\n\nFirst paragraph.\fSecond page.')
    document = capture_library(app, [{'workspace': workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    return app, workspace, book, document


def test_complete_structured_backup_restores_exact_sources_and_offline_exports_only(ready, tmp_path):
    service, selected, vault, transport = ready
    app, workspace, book, document = selection(service)
    complete = submit(service, selected, document)
    assert service.resume(complete)['status'] == 'complete'
    queued = submit(service, selected, document)
    before = {identity: service.jobs.path(identity).read_bytes() for identity in (complete, queued)}
    calls = len(text_calls(transport))
    # Old sealed source lineage remains recoverable after a newer source-metadata
    # revision and library archival. It never becomes current run authority.
    app.update_metadata(workspace, book['edition'], title='Later title')
    app.archive_workspace(workspace)
    backup = tmp_path / 'complete-backup'
    checksum = create_backup(app, backup)
    verify_backup(backup, checksum)
    target = tmp_path / 'restored'
    restore_backup(backup, target, checksum)
    for identity, raw in before.items():
        assert (target / 'state/translation' / (identity + '.json')).read_bytes() == raw
    assert not (target / 'api-connections.json').exists()
    assert not (target / 'api-operations.sqlite').exists()
    restored = TranslationService(target)
    output = tmp_path / 'offline-structured-export'
    result = restored.export(complete, output)
    assert result['status'] == 'complete'
    assert (output / 'original.txt').read_bytes() == source_text(document).encode('utf-8')
    structured = json.loads((output / 'structured-translation.json').read_text(encoding='utf-8'))
    assert structured['documents'][0]['context'] == document['documents'][0]['context']
    manifest = json.loads((output / 'translation-provenance.json').read_text(encoding='utf-8'))
    assert manifest['schema'] == 'carr-translation-export/3' and not manifest['quotation_authority']
    for name, digest in manifest['files'].items():
        assert sha256((output / name).read_bytes()).hexdigest() == digest
    with pytest.raises(PermissionError, match='moved/restored'):
        restored.resume(queued)
    assert len(text_calls(transport)) == calls
    rebackup = tmp_path / 'rebackup'
    receipt = create_backup(LibraryApp(target), rebackup)
    verify_backup(rebackup, receipt)
    assert all(SECRET.encode() not in path.read_bytes() for path in backup.rglob('*') if path.is_file())


@pytest.mark.parametrize('change', ['metadata', 'workspace'])
def test_rehashed_structured_history_must_match_the_copied_database(ready, tmp_path, change):
    service, selected, vault, transport = ready
    app, workspace, book, document = selection(service)
    identity = submit(service, selected, document)
    job = deepcopy(service.jobs.load(identity))
    context = job['structure']['documents'][0]['context']
    if change == 'metadata':
        context['source_metadata']['author'] = 'Invented source author'
    else:
        context['source_anchor']['workspace'] = 'missing-workspace'
        for section in job['structure']['documents'][0]['sections']:
            if section['origin'] is not None:
                section['origin']['location']['workspace'] = 'missing-workspace'
    # Request bytes/hashes can remain self-consistent; the database binding is
    # a separate requirement and cannot be replaced by rehashing the envelope.
    validate_translation_job(job)
    atomic_json(service.jobs.path(identity), job)
    target = tmp_path / 'refused'
    with pytest.raises(ValueError, match='source|metadata'):
        create_backup(app, target)
    assert not target.exists() and not text_calls(transport)


def _translation_crash_child(root, identity, values, boundary, trace):
    """Run the actual store and ledger; only the transport response is synthetic."""
    import os
    from pathlib import Path
    import socket
    from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway
    from tests.assistant.test_translation import Vault, Transport

    def deny_network(*args, **kwargs):
        raise AssertionError('No real network in the crash test')

    socket.getaddrinfo = deny_network
    root = Path(root)
    vault = Vault()
    vault.values.update(values)

    class TracedTransport(Transport):
        def post(self, *args, **kwargs):
            result = super().post(*args, **kwargs)
            with open(trace, 'ab') as stream:
                stream.write(b'call\n')
                stream.flush()
                os.fsync(stream.fileno())
            return result

    profiles = ProfileStore(root / 'api-connections.json', vault)
    gateway = ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'),
                              vault=vault, transport=TracedTransport())
    service = TranslationService(root, gateway=gateway, profiles=profiles)
    save = service.jobs.save

    def crash(value, **kwargs):
        if len(value['receipts']) == 2 and value['pending'] is None:
            if boundary == 'before':
                os._exit(73)
            save(value, **kwargs)
            os._exit(73)
        return save(value, **kwargs)

    service.jobs.save = crash
    service.resume(identity)
    os._exit(74)


@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_translation_receipt_real_process_death(ready, tmp_path, boundary):
    """A lost accepted-output write never repeats a settled request."""
    from multiprocessing import get_context
    from threading import Event
    from carr_library.providers import ProviderError
    from carr_library.assistant.translation import split_text
    from tests.assistant.test_translation import submit as submit_plain

    service, selected, vault, transport = ready
    source = 'Synthetic paragraph. ' * 1000
    parts = split_text(source)
    assert len(parts) > 2
    identity = submit_plain(service, selected, source)
    stop = Event()
    assert service.resume(identity, cancelled=stop.is_set,
                          progress=lambda *args: stop.set())['completed'] == 1
    first = deepcopy(service.jobs.load(identity)['receipts'][0])
    assert len(text_calls(transport)) == 1
    trace = tmp_path / 'child-calls.txt'
    worker = get_context('spawn').Process(
        target=_translation_crash_child,
        args=(service.root, identity, vault.values, boundary, trace),
    )
    worker.start()
    try:
        worker.join(60)
        assert not worker.is_alive(), 'worker did not reach receipt boundary'
        assert worker.exitcode == 73
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join()
        worker.close()
    assert trace.read_bytes() == b'call\n'
    reopened = TranslationService(service.root, gateway=service.gateway,
                                  profiles=service.profiles)
    saved = reopened.jobs.load(identity)
    assert saved['receipts'][0] == first
    rows = {row['id']: row for row in service.gateway.ledger.report(identity)}
    assert len(rows) == 2
    assert all(row['state'] == 'complete' for row in rows.values())
    if boundary == 'before':
        assert len(saved['receipts']) == 1
        assert saved['pending'] == {'index': 1, 'operation_id': identity + '_1'}
        checkpoint = reopened.jobs.path(identity).read_bytes()
        for _ in range(2):
            with pytest.raises(ProviderError, match='not retried'):
                reopened.resume(identity)
        assert reopened.jobs.path(identity).read_bytes() == checkpoint
        assert len(text_calls(transport)) == 1
        assert {row['id']: row for row in service.gateway.ledger.report(identity)} == rows
    else:
        assert len(saved['receipts']) == 2 and saved['pending'] is None
        accepted = deepcopy(saved['receipts'])
        assert reopened.resume(identity)['status'] == 'complete'
        complete = reopened.jobs.load(identity)
        assert complete['receipts'][:2] == accepted
        assert len(text_calls(transport)) + 1 == len(parts)
        assert len(service.gateway.ledger.report(identity)) == len(parts)
        assert reopened.resume(identity)['status'] == 'complete'
        assert len(text_calls(transport)) + 1 == len(parts)
        for part, receipt in zip(parts, complete['receipts']):
            assert receipt['source_sha256'] == sha256(part.encode()).hexdigest()
            assert receipt['translation_sha256'] == sha256(receipt['text'].encode()).hexdigest()
    assert trace.read_bytes() == b'call\n'
