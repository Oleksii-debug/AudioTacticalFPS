"""Exercise Qwen checkpoint generations through actual backup/restore.

The HTTP fixture is the reviewed loopback protocol echo, never real inference.
Restored jobs keep history, not authority to execute a provider request.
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
from carr_library.assistant.translation_structure import capture_text
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from tests.loopback.test_translation_qwen_adapter import local


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('policy', ['v5', 'v7-id', 'v7-url'])
def test_mixed_qwen_checkpoint_backup_retains_receipts_but_not_authority(
        local, tmp_path, monkeypatch, source, target, policy):
    if policy == 'v5':
        capacity = len(qwen.legacy_split_text('.' * 4000)[0])
        original = '.' * (capacity - 2) + 'QX-17' + '.' * 100
        old_schema = state_module.QWEN_LEGACY_SCHEMA
        old_splitter = qwen.legacy_split_text
    else:
        capacity = len(qwen.legacy_split_text('!' * 4000)[0])
        url = 'https://example.test/path?item=QX-17#frag'
        original = '!' * (capacity - 5) + url + ' end'
        old_schema = state_module.QWEN_SHARED_SCHEMA
        old_splitter = qwen.identifier_split_text if policy == 'v7-id' else qwen.split_text
        assert qwen.identifier_split_text(original) != qwen.split_text(original)
    document = capture_text(original, markdown=False)
    assert (old_splitter(original) == qwen.split_text(original)) is (policy == 'v7-url')

    def submit():
        approval = translation_approval(local.profile, original, source, target, 0,
                                        structure=document)
        return local.service.submit(local.profile, original, source, target,
                                    approval=approval, structure=document)

    # Use the same historical writer contract as the existing versioned
    # checkpoint test. Never mutate the persisted schema or receipt hashes.
    with monkeypatch.context() as legacy:
        legacy.setattr(service_module, 'QWEN_SCHEMA', old_schema)
        legacy.setattr(service_module, 'profile_splitter',
                       lambda provider, **kwargs: old_splitter)
        old_complete, old_paused = submit(), submit()
    new_complete, new_paused = submit(), submit()
    complete_ids = (old_complete, new_complete)
    paused_ids = (old_paused, new_paused)

    for identity in complete_ids:
        assert local.service.resume(identity)['status'] == 'complete'
    for identity in paused_ids:
        stopped = Event()
        posts_before = sum(row[0] == 'POST' for row in local.state.calls)
        assert local.service.resume(identity, cancelled=stopped.is_set,
            progress=lambda *args: stopped.set() if sum(
                row[0] == 'POST' for row in local.state.calls) > posts_before else None)['status'] == 'paused'
        job = local.service.jobs.load(identity)
        assert len(job['receipts']) == 1
        assert job['pending'] is None

    snapshots = {identity: deepcopy(local.service.jobs.load(identity))
                 for identity in (*complete_ids, *paused_ids)}
    raw = {identity: local.service.jobs.path(identity).read_bytes()
           for identity in snapshots}
    assert snapshots[old_complete]['schema'] == old_schema
    assert snapshots[old_paused]['schema'] == old_schema
    assert snapshots[new_complete]['schema'] == state_module.QWEN_SCHEMA
    assert snapshots[new_paused]['schema'] == state_module.QWEN_SCHEMA
    assert (snapshots[old_complete]['approval']['request_hashes']
            == snapshots[new_complete]['approval']['request_hashes']) is (policy == 'v7-url')
    for identity in (old_complete, old_paused):
        assert state_module.job_parts(snapshots[identity])[0] == old_splitter(original)
    for identity in (new_complete, new_paused):
        assert state_module.job_parts(snapshots[identity])[0] == qwen.split_text(original)

    calls = len(local.state.calls)
    backup, root = tmp_path / 'mixed-backup', tmp_path / 'restored'
    receipt = create_backup(local.app, backup)
    verify_backup(backup, receipt)
    restore_backup(backup, root, receipt)
    assert not (root / 'api-connections.json').exists()
    assert not (root / 'api-operations.sqlite').exists()
    for identity, data in raw.items():
        path = root / 'state/translation' / (identity + '.json')
        assert path.read_bytes() == data

    restored = TranslationService(root)
    for identity in snapshots:
        recovered = restored.jobs.load(identity)
        assert recovered == snapshots[identity]
        assert state_module.job_parts(recovered) == state_module.job_parts(snapshots[identity])
        assert restored.gateway.ledger.report(identity) == []
    for identity in complete_ids:
        output = tmp_path / ('export-' + identity)
        restored.export(identity, output)
        assert (output / 'original.txt').read_bytes() == original.encode('utf-8')
        assert (output / 'translated.txt').read_bytes() == original.encode('utf-8')
        manifest = json.loads((output / 'translation-provenance.json').read_text(encoding='utf-8'))
        assert not manifest['quotation_authority']
        for name, digest in manifest['files'].items():
            assert sha256((output / name).read_bytes()).hexdigest() == digest
        assert restored.resume(identity)['status'] == 'complete'
    for identity in paused_ids:
        with pytest.raises(PermissionError, match='moved/restored'):
            restored.resume(identity)
        assert restored.jobs.path(identity).read_bytes() == raw[identity]

    # Rebackup after an offline export and denied resume. History must remain
    # valid in the new root and provider credentials/ledger must not transfer.
    second = tmp_path / 'second-backup'
    second_receipt = create_backup(LibraryApp(root), second)
    verify_backup(second, second_receipt)
    assert len(local.state.calls) == calls
