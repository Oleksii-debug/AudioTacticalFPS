"""Enclosing manifest and publication integration for resumable import backups."""
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.catalog.intake import snapshot
from carr_library.extract.page_ocr import Config
from carr_library.ingest.worker import prepare_request, record_progress, load_request
from carr_library.library_backup import create_backup, restore_backup


def test_complete_backup_survives_lost_original_and_resumes_identical_import(tmp_path):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Resumable source')
    original = tmp_path / 'original.txt'
    original.write_text('First original page.\fSecond original page.\fThird original page.', encoding='utf-8')
    metadata = dict(title='Unfinished book', authors=[], language=None, edition=None, volume=None,
                    collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    planned = snapshot(original.parent, original.name).manifest()
    request = prepare_request(app.root, workspace, original, metadata, Config(), expected_manifest=planned)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 2
    initial = app._import_file(workspace, original, **metadata, cancelled=cancelled,
                              _request_id=request['request_id'], _expected_manifest=planned)
    assert initial['completed'] == 1
    record_progress(app.root, request['request_id'], state='cancelled', result=initial)
    digest = create_backup(app, tmp_path / 'backup')
    original.unlink()
    restored = LibraryApp(restore_backup(tmp_path / 'backup', tmp_path / 'restored', digest))
    rebound = load_request(restored.root, request['request_id'])
    assert rebound['data_dir'] == str(restored.root)
    completed = restored.resume_import(workspace, request['request_id'])
    assert completed['state'] == 'complete'
    assert completed['id'] == initial['id'] and completed['edition'] == initial['edition']
    assert restored.search(workspace, 'Second')[0].quote == 'Second'


def test_complete_backup_preserves_prepared_request_before_first_worker_launch(tmp_path):
    """A queued request may have no journal/checkpoint or retained original yet."""
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Queued source')
    original = tmp_path / 'queued.txt'
    original.write_text('Queued original survives relocation.', encoding='utf-8')
    metadata = dict(title='Queued book', authors=[], language=None, edition=None, volume=None,
                    collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    planned = snapshot(original.parent, original.name).manifest()
    request = prepare_request(app.root, workspace, original, metadata, Config(), expected_manifest=planned)
    digest = create_backup(app, tmp_path / 'backup')
    original.unlink()
    restored = LibraryApp(restore_backup(tmp_path / 'backup', tmp_path / 'restored', digest))
    rebound = load_request(restored.root, request['request_id'])
    assert rebound['data_dir'] == str(restored.root)
    assert rebound['expected_manifest'] == planned
    from pathlib import Path
    retained = Path(rebound['source'])
    assert retained.is_relative_to(restored.root)
    assert retained.read_bytes() == b'Queued original survives relocation.'
    completed = restored.resume_import(workspace, request['request_id'])
    assert completed['state'] == 'complete'
    assert completed['edition'] == metadata['edition_id']
    assert restored.search(workspace, 'relocation')[0].quote == 'relocation'


@pytest.mark.parametrize('version,receipt', [(3, None), (4, None), (5, None), (6, None),
                                             (5, 'own'), (6, 'own'), (5, 'foreign'), (6, 'foreign')])
def test_pending_result_binds_existing_receipt_without_breaking_legacy(tmp_path, version, receipt):
    from contextlib import closing
    from carr_library import pending_backup as pending
    from carr_library.catalog.membership import Catalog
    from carr_library.storage.revisions import Page, Storage

    workspace, edition, revision, asset = 'w', 'e', 'a' * 64, 'b' * 64
    own, foreign = 'c' * 32, 'd' * 32
    with closing(Storage(tmp_path / 'catalog.sqlite', schema_version=version)) as storage:
        db = storage.db
        with storage.transaction():
            db.execute('INSERT INTO workspace VALUES(?)', (workspace,))
            db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', (workspace, workspace))
            catalog = Catalog(db, workspace)
            catalog.add_work('work', 'Synthetic receipt fixture')
            catalog.add_edition(edition, 'work', dict(sha256=asset, mime='text/plain', size=1))
            storage.stage_revision(workspace, edition, revision, asset, '{}', [Page('Synthetic page')])
            if receipt is not None:
                db.execute('INSERT INTO import_publication VALUES(?,?,?,?)',
                           (revision, own if receipt == 'own' else foreign, 'e' * 32, 'f' * 64))
        result = dict(state='complete', id=revision, edition=edition)
        before = tuple(db.iterdump())
        if receipt == 'foreign':
            with pytest.raises(ValueError, match='foreign publication receipt'):
                pending._result(result, workspace, edition, db, complete=True, asset=asset, request_id=own)
        else:
            pending._result(result, workspace, edition, db, complete=True, asset=asset, request_id=own)
        assert tuple(db.iterdump()) == before


def test_complete_backup_rejects_foreign_request_claim_to_real_publication(tmp_path):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Receipt authority')
    original = tmp_path / 'original.txt'
    original.write_text('The real published document.', encoding='utf-8')
    metadata = dict(title='Receipt authority', authors=[], language=None, edition=None, volume=None,
                    collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    planned = snapshot(original.parent, original.name).manifest()
    owner = prepare_request(app.root, workspace, original, metadata, Config(), expected_manifest=planned)
    result = app.resume_import(workspace, owner['request_id'])
    assert result['state'] == 'complete'
    with app.read(workspace) as db:
        assert db.execute('SELECT request_id FROM import_publication WHERE revision=?',
                          (result['id'],)).fetchone()[0] == owner['request_id']
    assert create_backup(app, tmp_path / 'valid-backup')
    foreign = prepare_request(app.root, workspace, original, metadata, Config(), expected_manifest=planned)
    assert foreign['request_id'] != owner['request_id']
    record_progress(app.root, foreign['request_id'], state='complete', asset_sha256=planned['sha256'],
                    result=dict(state='complete', id=result['id'], edition=metadata['edition_id']))
    before = load_request(app.root, foreign['request_id'])
    destination = tmp_path / 'rejected-backup'
    with pytest.raises(ValueError, match='foreign publication receipt'):
        create_backup(app, destination)
    assert not (destination / 'manifest.json').exists()
    assert load_request(app.root, foreign['request_id']) == before
    with app.read(workspace) as db:
        assert db.execute('SELECT request_id FROM import_publication WHERE revision=?',
                          (result['id'],)).fetchone()[0] == owner['request_id']
