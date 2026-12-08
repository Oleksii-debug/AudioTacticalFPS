"""Completed batch rows cannot claim an absent or conflicting worker result."""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest.batches import ImportBatchStore


@pytest.fixture
def imported(tmp_path):
    original = tmp_path / 'Ґанок-č.txt'
    data = 'Ґанок, їжак, knižnica. Exact source authority.'.encode('utf-8')
    original.write_bytes(data)
    app = LibraryApp(tmp_path / 'Бібліотека-ľ')
    workspace = app.create_workspace('Перша бібліотека')
    plan = app.plan_import_batch(workspace, [original])
    final = app.run_import_batch(workspace, plan['batch_id'])
    row, = final['rows']
    assert final['state'] == 'complete' and row['state'] == 'complete'
    assert row['result']['edition'] == row['edition_id']
    assert row['result']['asset'] == sha256(data).hexdigest()
    store = ImportBatchStore(app)
    path = store._path(final['batch_id'])
    return app, workspace, store, path, final, original, data


@pytest.mark.parametrize('bad', ('none', 'empty', 'state', 'edition', 'workspace', 'asset', 'id',
                                 'nonexistent_revision', 'foreign_request', 'row_request',
                                 'legacy_edition', 'legacy_asset', 'legacy_request'))
def test_corrupt_completed_result_is_never_reported_complete(imported, bad):
    app, scope, store, path, final, original, data = imported
    record = deepcopy(final)
    row, = record['rows']
    if bad == 'none':
        row['result'] = None
    elif bad == 'empty':
        row['result'] = {}
    elif bad == 'nonexistent_revision':
        row['result']['id'] = '0' * 64
    elif bad == 'foreign_request':
        row['result']['request_id'] = uuid4().hex
    elif bad.startswith('legacy_'):
        row['result'] = {'state': 'complete', 'edition': row['edition_id']}
        if bad == 'legacy_edition':
            row['edition_id'] = row['result']['edition'] = uuid4().hex
        elif bad == 'legacy_asset':
            row['manifest']['sha256'] = '0' * 64
        else:
            row['request_id'] = uuid4().hex
    elif bad == 'row_request':
        replacement = uuid4().hex
        row['request_id'] = replacement
        if 'request_id' in row['result']:
            row['result']['request_id'] = replacement
    else:
        row['result'][bad] = {'state': 'failed', 'edition': uuid4().hex,
                              'workspace': 'інша', 'asset': '0'*64, 'id': ''}[bad]
    original_journal = path.read_bytes()
    corrupted = json.dumps(record, ensure_ascii=False, allow_nan=False).encode('utf-8')
    path.write_bytes(corrupted)
    with pytest.raises(ValueError, match='Completed import batch result'):
        app.import_batch(scope, final['batch_id'])
    with pytest.raises(ValueError, match='Completed import batch result'):
        app.run_import_batch(scope, final['batch_id'])
    with pytest.raises(ValueError, match='Completed import batch result'):
        app.import_batches(scope)
    assert path.read_bytes() == corrupted
    assert original.read_bytes() == data
    assert app.assets.resolve(row['manifest']['sha256']).read_bytes() == data
    with app.read(scope) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(*) FROM revision WHERE workspace=?', (scope,)).fetchone()[0] == 1
    # Restoring the original valid journal remains a no-op replay.
    path.write_bytes(original_journal)
    assert app.run_import_batch(scope, final['batch_id'])['rows'] == final['rows']


@pytest.mark.parametrize('legacy', (False, True))
def test_valid_completed_row_still_loads(imported, legacy):
    app, scope, store, path, final, original, data = imported
    record = deepcopy(final)
    row, = record['rows']
    if legacy:
        # Keep the older minimal state/edition receipt accepted by existing
        # journal fixtures; optional identity fields are checked if present.
        row['result'] = {'state': 'complete', 'edition': row['edition_id']}
    store._store(record)
    assert app.import_batch(scope, final['batch_id'])['rows'] == record['rows']
    assert original.read_bytes() == data


@pytest.mark.parametrize('foreign_workspace', (False, True))
def test_existing_revision_cannot_be_substituted_for_completed_result(imported, tmp_path,
                                                                 foreign_workspace):
    app, scope, store, path, final, original, data = imported
    other = app.create_workspace('Інша бібліотека') if foreign_workspace else scope
    other_source = tmp_path / 'Інший документ.txt'
    other_source.write_text('Інше незалежне джерело.', encoding='utf-8')
    other_plan = app.plan_import_batch(other, [other_source])
    other_final = app.run_import_batch(other, other_plan['batch_id'])
    other_row, = other_final['rows']
    assert other_row['state'] == 'complete'
    altered = deepcopy(final)
    row, = altered['rows']
    assert row['result']['id'] != other_row['result']['id']
    row['result']['id'] = other_row['result']['id']
    valid_journal = path.read_bytes()
    corrupted = json.dumps(altered, ensure_ascii=False, allow_nan=False).encode('utf-8')
    path.write_bytes(corrupted)
    for action in (lambda: app.import_batch(scope, final['batch_id']),
                   lambda: app.run_import_batch(scope, final['batch_id']),
                   lambda: app.import_batches(scope)):
        with pytest.raises(ValueError, match='Completed import batch result'):
            action()
    assert path.read_bytes() == corrupted
    assert original.read_bytes() == data
    path.write_bytes(valid_journal)
    assert app.run_import_batch(scope, final['batch_id'])['rows'] == final['rows']
    assert app.run_import_batch(other, other_plan['batch_id'])['rows'] == other_final['rows']


def test_minimal_completed_row_without_publication_is_rejected(tmp_path):
    original = tmp_path / 'Ґрунт.txt'
    data = 'Ґрунт. Unpublished source.'.encode('utf-8')
    original.write_bytes(data)
    app = LibraryApp(tmp_path / 'Бібліотека')
    scope = app.create_workspace('Перша бібліотека')
    record = app.plan_import_batch(scope, [original])
    row, = record['rows']
    assert row['state'] == 'queued'
    row.update(state='complete', result={'state': 'complete', 'edition': row['edition_id']})
    store = ImportBatchStore(app)
    path = store._path(record['batch_id'])
    store._store(record)
    before = path.read_bytes()
    for action in (lambda: app.import_batch(scope, record['batch_id']),
                   lambda: app.run_import_batch(scope, record['batch_id']),
                   lambda: app.import_batches(scope)):
        with pytest.raises(ValueError, match='Completed import batch result'):
            action()
    assert path.read_bytes() == before
    assert original.read_bytes() == data
    with app.read(scope) as db:
        assert db.execute('SELECT count(*) FROM revision WHERE workspace=?', (scope,)).fetchone()[0] == 0
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
