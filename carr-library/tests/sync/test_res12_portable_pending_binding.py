"""Portable restore must keep pending import roots valid after staging is deleted."""
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from carr_library.application import LibraryApp
from carr_library.catalog.intake import snapshot
from carr_library.extract.page_ocr import Config
from carr_library.ingest.worker import prepare_request, record_progress, load_request
from carr_library.library_backup import create_backup, restore_backup
from carr_library.sync.service import SyncService


def password_for(encrypted):
    if encrypted:
        pytest.importorskip('cryptography')
        return 'Synthetic pending import transfer Ω 2026'
    return None


@pytest.mark.parametrize('encrypted', [False, True])
@pytest.mark.parametrize('line_ending', ['\n', '\r\n'], ids=['LF', 'CRLF'])
def test_portable_pending_batch_rebinds_retained_original_to_final_root(tmp_path, encrypted, line_ending):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Pending portable imports')
    original = tmp_path / 'Черга.txt'
    # Retain exact original bytes on both Windows and POSIX; text-mode writes
    # otherwise translate LF to CRLF on Windows before import even begins.
    raw = ('Queued immutable source.' + line_ending + 'Точний текст для пошуку.').encode('utf-8')
    original.write_bytes(raw)
    checksum = sha256(raw).hexdigest()
    assert original.read_bytes() == raw
    batch = app.plan_import_batch(workspace, [original])
    assert batch['counts']['queued'] == 1
    service = SyncService(app)
    password = password_for(encrypted)
    folder = tmp_path / 'portable'
    receipt = service.publish(folder, 'Pending imports', None, password)
    original.unlink()
    assert service.inspect(folder, receipt['token'], password)['verified']
    target = tmp_path / 'new-library'
    service.restore(folder, receipt['token'], target, password)
    restored = LibraryApp(target)
    rebound = restored.import_batch(workspace, batch['batch_id'])
    row = rebound['rows'][0]
    retained = Path(row['source'])
    assert retained.parent == restored.assets_dir
    assert retained.read_bytes() == raw
    assert sha256(retained.read_bytes()).hexdigest() == checksum
    assert not list(service.cache_root.glob('read-*'))
    completed = restored.run_import_batch(workspace, batch['batch_id'])
    assert completed['state'] == 'complete' and completed['counts']['complete'] == 1
    assert len(restored.search(workspace, 'Queued')) == 1
    # A new backup must be valid with no original or temporary read directory.
    checked = tmp_path / 'restored-backup'
    digest = create_backup(restored, checked)
    second = LibraryApp(restore_backup(checked, tmp_path / 'second-library', digest))
    assert len(second.search(workspace, 'Queued')) == 1
    assert retained.read_bytes() == raw
    assert (second.assets_dir / retained.name).read_bytes() == raw
    assert sha256((second.assets_dir / retained.name).read_bytes()).hexdigest() == checksum


@pytest.mark.parametrize('encrypted', [False, True])
@pytest.mark.parametrize('initial_state', ['prepared', 'cancelled'])
def test_portable_pending_request_survives_private_stage_cleanup(tmp_path, encrypted, initial_state):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Pending portable request')
    original = tmp_path / 'source.txt'
    raw = 'First original page.\fSecond original page.\fThird original page.'
    original.write_text(raw, encoding='utf-8')
    metadata = dict(title='Unfinished book', authors=[], language=None, edition=None, volume=None,
                    collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    planned = snapshot(original.parent, original.name).manifest()
    request = prepare_request(app.root, workspace, original, metadata, Config(), expected_manifest=planned)
    initial = None
    if initial_state == 'cancelled':
        calls = 0
        def cancelled():
            nonlocal calls
            calls += 1
            return calls >= 2
        initial = app._import_file(workspace, original, **metadata, cancelled=cancelled,
                                  _request_id=request['request_id'], _expected_manifest=planned)
        assert initial['completed'] == 1
        record_progress(app.root, request['request_id'], state='cancelled', result=initial)
    service = SyncService(app)
    password = password_for(encrypted)
    folder = tmp_path / 'portable'
    receipt = service.publish(folder, 'Pending request', None, password)
    original.unlink()
    target = tmp_path / 'new-library'
    assert service.restore(folder, receipt['token'], target, password)['verified']
    assert not list(service.cache_root.glob('read-*'))
    restored = LibraryApp(target)
    rebound = load_request(restored.root, request['request_id'])
    assert rebound['data_dir'] == str(restored.root)
    retained = Path(rebound['source'])
    assert retained.parent == restored.assets_dir
    assert retained.read_bytes() == raw.encode('utf-8')
    assert rebound['expected_manifest'] == planned
    assert not {'attempt', 'publication_candidate', 'publication_watermark'} & rebound.keys()
    completed = restored.resume_import(workspace, request['request_id'])
    assert completed['state'] == 'complete' and completed['edition'] == metadata['edition_id']
    if initial is not None:
        assert completed['id'] == initial['id'] and completed['edition'] == initial['edition']
    assert restored.search(workspace, 'Second')[0].quote == 'Second'


@pytest.mark.parametrize('binding', ['existing', 'inside-backup', 'inside-stage'])
def test_private_pending_binding_rejects_non_new_or_overlapping_final_root(tmp_path, binding):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Pending binding validation')
    app.add_text(workspace, 'Original', 'Retained original.')
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    staging = tmp_path / 'staging'
    if binding == 'existing':
        final = tmp_path / 'existing'
        final.mkdir()
        (final / 'keep').write_bytes(b'owner file')
    elif binding == 'inside-backup':
        final = backup / 'new'
    else:
        final = staging / 'new'
    with pytest.raises((ValueError, FileExistsError, FileNotFoundError)):
        restore_backup(backup, staging, digest, _pending_destination=final)
    assert not staging.exists()
    if binding == 'existing':
        assert (final / 'keep').read_bytes() == b'owner file'
