"""Actual immutable histories, readable member libraries and no-clobber publication."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event

import pytest

from carr_library.application import LibraryApp
from carr_library.sync.collection import (CollectionPublishedError, MANIFEST, SnapshotSource,
                                         open_collection, selected_member)
from carr_library.sync.service import SyncService


PASSWORD = 'Synthetic collection password 12345'


def inventory(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def make_histories(tmp_path, *, encrypted=False):
    first = LibraryApp(tmp_path / 'Перша історія')
    workspace = first.create_workspace('Shared research')
    topic = first.create_topic(workspace, 'Exact quotation')
    first.add_text(workspace, 'Original', 'An immutable original quotation.')
    hit, = first.search(workspace, 'immutable original')
    evidence = first.save_hit(workspace, topic, hit.ref, hit.revision, 'Original note')
    service = SyncService(first)
    base = tmp_path / 'base-vault'
    initial = service.publish(base, 'Common ancestor', None)
    service.restore(base, initial['token'], tmp_path / 'Друга історія')
    second = LibraryApp(tmp_path / 'Друга історія')
    first.rename_workspace(workspace, 'First device changes')
    second.rename_workspace(workspace, 'Second device changes')
    first.add_text(workspace, 'First addition', 'LEFTONLY retained edit.')
    second.add_text(workspace, 'Second addition', 'RIGHTONLY retained edit.')
    for app, note in ((first, 'First separate note'), (second, 'Second separate note')):
        result, = app.search(workspace, 'immutable original')
        app.save_hit(workspace, topic, result.ref, result.revision, note)
    unique = second.create_workspace('Only on second device')
    second.add_text(unique, 'Independent', 'UNIQUERIGHT independent library.')
    left, right = tmp_path / 'left-vault', tmp_path / 'right-vault'
    password = PASSWORD if encrypted else None
    one = service.publish(left, 'First complete history', None, password)
    two = SyncService(second).publish(right, 'Second complete history', None, password)
    sources = (SnapshotSource(left, one['token']), SnapshotSource(right, two['token']))
    return service, sources, first, second, workspace, topic, evidence, unique


@pytest.fixture
def histories(tmp_path):
    return make_histories(tmp_path)


def test_merge_keeps_both_actual_editable_histories_and_exact_evidence(histories, tmp_path):
    service, sources, first, second, workspace, topic, evidence, unique = histories
    originals = [inventory(app.root) for app in (first, second)]
    vaults = [inventory(source.folder) for source in sources]
    expected_evidence = [app.evidence(workspace, topic) for app in (first, second)]
    review = service.preview_merge(sources)
    assert len(review.members) == 2 and len(review.conflicts) == 1
    assert review.conflicts[0].workspace == workspace
    assert review.conflicts[0].database_content_differs is True
    destination = tmp_path / 'Нова спільна колекція'
    result = service.merge_snapshots(review, destination, keep_both=True)
    assert result['verified'] and result['status'] == 'complete'
    collection = open_collection(destination)
    assert len(collection.members) == 2
    for index, word in enumerate(('LEFTONLY', 'RIGHTONLY')):
        root = selected_member(open_collection(destination), index)
        reopened = LibraryApp(root)
        assert reopened.evidence(workspace, topic) == expected_evidence[index]
        assert len(reopened.search(workspace, word)) == 1
        assert reopened.search(workspace, ('RIGHTONLY', 'LEFTONLY')[index]) == ()
        assert any(row.evidence_id == evidence for row in reopened.evidence(workspace, topic))
        created = reopened.create_workspace('New work after merge')
        reopened.add_text(created, 'Editable member', 'Writable after reopening.')
        assert reopened.search(created, 'Writable')
    assert LibraryApp(collection.members[1].root).search(unique, 'UNIQUERIGHT')
    assert [inventory(app.root) for app in (first, second)] == originals
    assert [inventory(source.folder) for source in sources] == vaults
    # Fresh process sees the usable collection without either source library.
    first.root.rename(tmp_path / 'original-first-detached')
    second.root.rename(tmp_path / 'original-second-detached')
    program = """
import json, sys
from carr_library.application import LibraryApp
from carr_library.sync.collection import open_collection
collection = open_collection(sys.argv[1])
counts = []
for member, word in zip(collection.members, ('LEFTONLY', 'RIGHTONLY')):
    app = LibraryApp(member.root)
    counts.append(len(app.search(sys.argv[2], word)))
print(json.dumps(counts))
"""
    environment = dict(os.environ)
    import carr_library
    environment['PYTHONPATH'] = str(Path(carr_library.__file__).resolve().parent.parent)
    completed = subprocess.run([sys.executable, '-B', '-c', program, str(destination), workspace],
        capture_output=True, text=True, encoding='utf-8', timeout=30, env=environment)
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == [1, 1]


def test_conflicting_histories_require_explicit_keep_both(histories, tmp_path):
    service, sources, *_ = histories
    review = service.preview_merge(sources)
    for choice in (False, None, 1):
        with pytest.raises(ValueError, match='Keep both'):
            service.merge_snapshots(review, tmp_path / 'refused', keep_both=choice)
    assert not (tmp_path / 'refused').exists()


def test_identical_transfer_tokens_are_deduplicated(histories, tmp_path):
    service, values, *_ = histories
    review = service.preview_merge((values[0], values[0]))
    assert len(review.members) == 1 and not review.conflicts
    target = tmp_path / 'one-member'
    service.merge_snapshots(review, target)
    collection = open_collection(target)
    assert len(collection.members) == len(list((target / 'members').iterdir())) == 1
    assert collection.members[0].token == values[0].token


def test_revised_preview_is_refused_without_output(histories, tmp_path):
    service, values, *_ = histories
    review = service.preview_merge(values)
    forged = replace(review, members=(replace(review.members[0], label='Unreviewed change'), review.members[1]))
    with pytest.raises(ValueError, match='preview changed'):
        service.merge_snapshots(forged, tmp_path / 'stale', keep_both=True)
    assert not (tmp_path / 'stale').exists()


def test_changed_snapshot_bytes_are_reverified_before_merge(histories, tmp_path):
    service, values, *_ = histories
    review = service.preview_merge(values)
    chunk = next(path for path in (values[1].folder / 'chunks').rglob('*') if path.is_file())
    data = chunk.read_bytes()
    chunk.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises(ValueError):
        service.merge_snapshots(review, tmp_path / 'tampered', keep_both=True)
    assert not (tmp_path / 'tampered').exists()


def test_existing_destination_and_source_containment_never_replace_data(histories, tmp_path):
    service, values, first, *_ = histories
    review = service.preview_merge(values)
    existing = tmp_path / 'existing'
    existing.mkdir()
    (existing / 'keep').write_bytes(b'Original user bytes')
    with pytest.raises(FileExistsError):
        service.merge_snapshots(review, existing, keep_both=True)
    for target in (first.root / 'nested', values[0].folder / 'nested', service.cache_root / 'nested'):
        with pytest.raises(ValueError):
            service.merge_snapshots(review, target, keep_both=True)
    assert (existing / 'keep').read_bytes() == b'Original user bytes'


def test_cancel_before_publication_removes_only_owned_staging(histories, tmp_path):
    service, values, *_ = histories
    review = service.preview_merge(values)
    cancel = Event()
    def status(value):
        if value == 'Publishing the verified keep-both library collection.':
            cancel.set()
    with pytest.raises(InterruptedError):
        service.merge_snapshots(review, tmp_path / 'cancelled', keep_both=True,
            cancelled=cancel.is_set, content_cancelled=cancel.is_set, on_status=status)
    assert not (tmp_path / 'cancelled').exists()
    assert not list(tmp_path.glob('.carr-collection-*'))


def test_destination_race_preserves_competing_original(histories, tmp_path, monkeypatch):
    from carr_library.sync import vault
    service, values, *_ = histories
    review = service.preview_merge(values)
    target = tmp_path / 'raced'
    original = vault._publish_directory
    def race(stage, destination, *, _committed=None):
        if destination == target:
            target.mkdir()
            (target / 'unrelated').write_bytes(b'Keep this')
        return original(stage, destination, _committed=_committed)
    monkeypatch.setattr(vault, '_publish_directory', race)
    with pytest.raises(FileExistsError):
        service.merge_snapshots(review, target, keep_both=True)
    assert (target / 'unrelated').read_bytes() == b'Keep this'
    assert not (target / MANIFEST).exists()


def test_after_commit_failure_reports_existing_usable_collection(histories, tmp_path, monkeypatch):
    from carr_library.sync import vault
    service, values, *_ = histories
    review = service.preview_merge(values)
    target = tmp_path / 'published'
    original = vault._sync_directory
    def fail(path):
        if path == target.parent and (target / MANIFEST).exists() and not (target / '.restore-incomplete').exists():
            raise OSError('Synthetic final parent flush failure')
        return original(path)
    monkeypatch.setattr(vault, '_sync_directory', fail)
    with pytest.raises(CollectionPublishedError) as caught:
        service.merge_snapshots(review, target, keep_both=True)
    assert caught.value.receipt['destination'] == str(target)
    assert caught.value.receipt['status'] == 'attention'
    assert caught.value.receipt['durability_confirmed'] is False
    assert len(open_collection(target).members) == 2


def test_encrypted_snapshots_need_current_operation_passwords(tmp_path):
    service, values, first, second, workspace, topic, *_ = make_histories(tmp_path, encrypted=True)
    with pytest.raises(ValueError):
        service.preview_merge(values)
    review = service.preview_merge(values, passwords=(PASSWORD, PASSWORD))
    target = tmp_path / 'encrypted-members'
    with pytest.raises(ValueError):
        service.merge_snapshots(review, target, keep_both=True, passwords=(PASSWORD, 'wrong password'))
    assert not target.exists()
    service.merge_snapshots(review, target, keep_both=True, passwords=(PASSWORD, PASSWORD))
    assert all(PASSWORD.encode() not in path.read_bytes() for path in target.rglob('*') if path.is_file())
    for original, member in zip((first, second), open_collection(target).members):
        assert LibraryApp(member.root).evidence(workspace, topic) == original.evidence(workspace, topic)


def test_selector_rejects_changed_receipt_or_member_and_invalid_selection(histories, tmp_path):
    from carr_library.sync.collection import _canonical
    service, values, *_ = histories
    target = tmp_path / 'selected'
    service.merge_snapshots(service.preview_merge(values), target, keep_both=True)
    collection = open_collection(target)
    for index in (-1, 2, True, None):
        with pytest.raises(ValueError):
            selected_member(collection, index)
    data = json.loads((target / MANIFEST).read_text(encoding='utf-8'))
    data['members'][0]['label'] = 'Changed while the selector was open'
    (target / MANIFEST).write_bytes(_canonical(data))
    with pytest.raises(ValueError, match='changed'):
        selected_member(collection, 0)
    current = open_collection(target)
    first = current.members[0].root
    first.rename(first.with_name('moved-member'))
    with pytest.raises(FileNotFoundError):
        selected_member(current, 0)


def test_collection_rejects_unexpected_path_fields_and_hardlinked_catalog(histories, tmp_path):
    from carr_library.sync.collection import _canonical
    service, values, *_ = histories
    target = tmp_path / 'strict-members'
    service.merge_snapshots(service.preview_merge(values), target, keep_both=True)
    data = json.loads((target / MANIFEST).read_text(encoding='utf-8'))
    data['members'][0]['path'] = '../outside'
    (target / MANIFEST).write_bytes(_canonical(data))
    with pytest.raises(ValueError):
        open_collection(target)
    del data['members'][0]['path']
    (target / MANIFEST).write_bytes(_canonical(data))
    catalog = target / 'members' / data['members'][0]['token'] / 'library.sqlite'
    os.link(catalog, tmp_path / 'linked-catalog')
    with pytest.raises(ValueError):
        open_collection(target)


def test_collection_container_cannot_be_initialized_as_an_empty_library(histories, tmp_path):
    service, values, *_ = histories
    target = tmp_path / 'container'
    service.merge_snapshots(service.preview_merge(values), target, keep_both=True)
    before = inventory(target)
    with pytest.raises(ValueError, match='snapshot collection'):
        LibraryApp(target)
    assert inventory(target) == before and not (target / 'library.sqlite').exists()


def test_actual_process_death_leaves_unopenable_collection(histories, tmp_path):
    service, values, *_ = histories
    target = tmp_path / 'interrupted'
    program = """
import os, sys
from pathlib import Path
from carr_library.application import LibraryApp
from carr_library.sync.service import SyncService
from carr_library.sync.collection import SnapshotSource
service = SyncService(LibraryApp(sys.argv[1]))
sources = (SnapshotSource(Path(sys.argv[2]), sys.argv[3]), SnapshotSource(Path(sys.argv[4]), sys.argv[5]))
review = service.preview_merge(sources)
def stopped(message):
    if message == 'Publishing the verified keep-both library collection.':
        os._exit(73)
service.merge_snapshots(review, sys.argv[6], keep_both=True, on_status=stopped)
"""
    import carr_library
    environment = dict(os.environ, PYTHONPATH=str(Path(carr_library.__file__).resolve().parent.parent))
    result = subprocess.run([sys.executable, '-B', '-c', program, str(service.root),
        str(values[0].folder), values[0].token, str(values[1].folder), values[1].token, str(target)],
        capture_output=True, text=True, encoding='utf-8', timeout=40, env=environment)
    assert result.returncode == 73, result.stderr
    assert (target / '.restore-incomplete').is_file()
    with pytest.raises(ValueError, match='incomplete'):
        open_collection(target)
    with pytest.raises(ValueError, match='incomplete'):
        LibraryApp(target)
    # Retry uses a fresh directory, preserving the interrupted evidence.
    retry = tmp_path / 'retry'
    service.merge_snapshots(service.preview_merge(values), retry, keep_both=True)
    assert len(open_collection(retry).members) == 2
    assert (target / '.restore-incomplete').exists()


def test_pending_import_rebinds_to_actual_final_member_and_remains_resumable(tmp_path):
    app = LibraryApp(tmp_path / 'pending-source')
    workspace = app.create_workspace('Pending library')
    original = tmp_path / 'Точний оригінал.txt'
    raw = 'QUEUEDCOLLECTION. Точний збережений текст.'.encode('utf-8')
    original.write_bytes(raw)
    batch = app.plan_import_batch(workspace, [original])
    service, vault = SyncService(app), tmp_path / 'pending-vault'
    receipt = service.publish(vault, 'Pending source history', None)
    value = SnapshotSource(vault, receipt['token'])
    review = service.preview_merge((value, value))
    original.unlink()
    target = tmp_path / 'pending-collection'
    service.merge_snapshots(review, target)
    member, = open_collection(target).members
    restored = LibraryApp(member.root)
    rebound = restored.import_batch(workspace, batch['batch_id'])
    retained = Path(rebound['rows'][0]['source'])
    assert retained.parent == restored.assets_dir and retained.read_bytes() == raw
    assert not list(service.cache_root.glob('read-*'))
    completed = restored.run_import_batch(workspace, batch['batch_id'])
    assert completed['state'] == 'complete' and completed['counts']['complete'] == 1
    assert len(restored.search(workspace, 'QUEUEDCOLLECTION')) == 1
