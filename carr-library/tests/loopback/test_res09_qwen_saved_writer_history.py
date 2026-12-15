"""Preserve actual saved Qwen writer policies through stop, resume and backup.

The existing numeric-loopback fixture returns synthetic replies. No model runs.
"""
from copy import deepcopy
from hashlib import sha256
import json
from threading import Event
import pytest
from carr_library.application import LibraryApp
from carr_library.assistant import translation as service_module
from carr_library.assistant import translation_qwen as qwen
from carr_library.assistant import translation_state as state_module
from carr_library.assistant.translation import TranslationService, translation_approval
from carr_library.assistant.translation_state import job_parts
from carr_library.assistant.translation_structure import capture_text
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from tests.loopback.test_translation_qwen_adapter import local


@pytest.mark.parametrize('schema', [
    'carr-translation-job/5', 'carr-translation-job/6',
    'carr-translation-job/7', 'carr-translation-job/8',
])
@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
def test_saved_qwen_writer_policy_survives_stop_and_backup(
        local, tmp_path, monkeypatch, schema, source, target):
    url = 'https://example.test/path?item=QX-17#frag'
    original = '!' * 1522 + url + ' end'
    document = capture_text(original, markdown=False)
    splitter = state_module.profile_splitter(qwen.ADAPTER, qwen.MODEL, schema=schema)
    expected_parts = splitter(original)
    assert ''.join(expected_parts) == original

    def submit():
        permit = translation_approval(local.profile, original, source, target, 0,
                                      structure=document)
        return local.service.submit(local.profile, original, source, target,
                                    approval=permit, structure=document)

    # Execute the historical writer contract, never rewrite saved checkpoints
    # or manufacture request approvals after the job has been committed.
    with monkeypatch.context() as writer:
        writer.setattr(service_module, 'QWEN_SCHEMA', schema)
        writer.setattr(service_module, 'profile_splitter',
                       lambda provider, model=None, **kwargs: splitter)
        complete_id, queued_id = submit(), submit()
    initial = local.service.jobs.load(complete_id)
    assert initial['schema'] == schema
    parts, mask = job_parts(initial)
    assert parts == expected_parts
    assert sum(part.count(url) for part in parts) == (1 if schema.endswith('/8') else 0)
    stopped = Event()
    assert local.service.resume(complete_id, cancelled=stopped.is_set,
        progress=lambda done, *args: stopped.set() if done == 1 else None)['status'] == 'paused'
    paused = deepcopy(local.service.jobs.load(complete_id))
    paused_bytes = local.service.jobs.path(complete_id).read_bytes()
    assert len(paused['receipts']) == 1

    reopened = TranslationService(local.app.root)
    assert reopened.jobs.load(complete_id) == paused
    assert reopened.jobs.path(complete_id).read_bytes() == paused_bytes
    assert reopened.resume(complete_id)['status'] == 'complete'
    complete = reopened.jobs.load(complete_id)
    assert complete['schema'] == schema
    assert complete['approval'] == initial['approval']
    assert complete['structure'] == initial['structure']
    assert complete['receipts'][:1] == paused['receipts']
    assert sum(row[0] == 'POST' for row in local.state.calls) == sum(mask)
    calls = len(local.state.calls)
    assert reopened.resume(complete_id)['status'] == 'complete'
    assert len(local.state.calls) == calls
    before = tmp_path / 'before'
    reopened.export(complete_id, before)
    snapshots = {identity: reopened.jobs.path(identity).read_bytes()
                 for identity in (complete_id, queued_id)}

    backup, root = tmp_path / 'backup', tmp_path / 'restored'
    checksum = create_backup(local.app, backup)
    verify_backup(backup, checksum)
    restore_backup(backup, root, checksum)
    assert not (root / 'api-connections.json').exists()
    assert not (root / 'api-operations.sqlite').exists()
    restored = TranslationService(root)
    for identity, raw in snapshots.items():
        assert restored.jobs.path(identity).read_bytes() == raw
        assert job_parts(restored.jobs.load(identity)) == (parts, mask)
    output = tmp_path / 'after'
    assert restored.export(complete_id, output)['status'] == 'complete'
    assert (output / 'original.txt').read_bytes() == original.encode()
    assert (output / 'translated.txt').read_bytes() == original.encode()
    old_report = json.loads((before / 'translation-provenance.json').read_bytes())
    new_report = json.loads((output / 'translation-provenance.json').read_bytes())
    assert old_report.pop('decoded_receipt_evidence') == [
        'ledger-bound' if remote else 'literal' for remote in mask]
    assert new_report.pop('decoded_receipt_evidence') == [
        'checkpoint-only' if remote else 'literal' for remote in mask]
    assert new_report == old_report
    for name, digest in new_report['files'].items():
        assert (output / name).read_bytes() == (before / name).read_bytes()
        assert sha256((output / name).read_bytes()).hexdigest() == digest
    with pytest.raises(PermissionError, match='moved/restored'):
        restored.resume(queued_id)
    assert restored.jobs.path(queued_id).read_bytes() == snapshots[queued_id]
    rebackup = tmp_path / 'rebackup'
    verify_backup(rebackup, create_backup(LibraryApp(root), rebackup))
    assert len(local.state.calls) == calls
