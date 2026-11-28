"""Actual batch publication, restart, imports and typed-backup continuation."""
from copy import deepcopy
from pathlib import Path
import os

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest import batch_scan, batches
from carr_library.library_backup import create_backup, restore_backup


@pytest.fixture
def selected(tmp_path, monkeypatch):
    # Exercise the same continuation at a small resource budget; the scanner's
    # separate filesystem regressions cross the actual 5000/20000 boundaries.
    monkeypatch.setattr(batch_scan, 'MAX_FILES', 1)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Continued import')
    folder = tmp_path / 'selected'
    folder.mkdir()
    for index in range(3):
        (folder / f'{index}.txt').write_text(f'Original page number {index}.', encoding='utf-8')
    return app, workspace, folder


def test_saved_scan_reopens_and_imports_each_page_through_actual_workers(selected):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    assert first['version'] == 2 and first['scan']['cursor'] is not None
    reopened = LibraryApp(app.root)
    current, ids, sources = first, set(), set()
    for _ in range(5):
        ids.add(current['batch_id'])
        sources.update(row['source'] for row in current['rows'])
        final = reopened.run_import_batch(workspace, current['batch_id'])
        assert all(row['state'] == 'complete' for row in final['rows'])
        if current['scan']['cursor'] is None:
            break
        current = reopened.continue_import_scan(workspace, current['batch_id'])
    else:
        pytest.fail('The finite scan did not finish.')
    assert len(sources) == 3 and len(ids) >= 3
    assert len(reopened.browse(workspace)) == 3
    assert len(reopened.search(workspace, 'Original')) == 3


def test_lost_next_page_reply_reuses_the_already_durable_batch(selected, monkeypatch):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    actual = batches.ImportBatchStore._store
    expected_next = first['scan']['next_batch_id']

    class LostReply(BaseException):
        pass

    def publish_then_crash(self, record, **options):
        actual(self, record, **options)
        if record['batch_id'] == expected_next:
            raise LostReply()

    with monkeypatch.context() as patch:
        patch.setattr(batches.ImportBatchStore, '_store', publish_then_crash)
        with pytest.raises(LostReply):
            app.continue_import_scan(workspace, first['batch_id'])
    committed = app.import_batch(workspace, expected_next)
    monkeypatch.setattr(batch_scan, 'planned_snapshot',
                        lambda *_, **_options: pytest.fail('A committed scan page was read a second time.'))
    replay = LibraryApp(app.root).continue_import_scan(workspace, first['batch_id'])
    assert replay == committed
    assert len(list((app.root / 'import-batches').glob('*.json'))) == 2


def test_pending_pages_keep_existing_cross_batch_duplicate_publication_guard(selected):
    app, workspace, folder = selected
    for path in folder.iterdir():
        path.write_text('Identical original in separate pages.', encoding='utf-8')
    first = app.plan_import_batch(workspace, [folder], paged=True)
    second = app.continue_import_scan(workspace, first['batch_id'])
    assert first['rows'][0]['state'] == second['rows'][0]['state'] == 'queued'
    assert app.run_import_batch(workspace, first['batch_id'])['counts']['complete'] == 1
    assert app.run_import_batch(workspace, second['batch_id'])['counts']['duplicate'] == 1
    assert len(app.browse(workspace)) == 1


@pytest.mark.parametrize('kind', ['workspace', 'cancel', 'changed-directory'])
def test_denied_continuation_does_not_publish_another_batch(selected, monkeypatch, kind):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    before = {path.name: path.read_bytes() for path in (app.root / 'import-batches').glob('*.json')}
    if kind == 'workspace':
        workspace = app.create_workspace('Other library')
    elif kind == 'changed-directory':
        (folder / 'new.txt').write_text('New source', encoding='utf-8')
        info = folder.stat()
        os.utime(folder, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
    monkeypatch.setattr(batch_scan, 'planned_snapshot',
                        lambda *_, **_options: pytest.fail('A rejected continuation reached a source.'))
    with pytest.raises((ValueError, InterruptedError)):
        app.continue_import_scan(workspace, first['batch_id'], cancelled=lambda: kind == 'cancel')
    assert {path.name: path.read_bytes() for path in (app.root / 'import-batches').glob('*.json')} == before


def test_backup_restores_scanned_bytes_but_never_reacquires_external_scan_scope(selected, tmp_path, monkeypatch):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    row = first['rows'][0]
    expected = Path(row['source']).read_bytes()
    digest = create_backup(app, tmp_path / 'backup')
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()
    restored = LibraryApp(restore_backup(tmp_path / 'backup', tmp_path / 'restored', digest))
    saved = restored.import_batch(workspace, first['batch_id'])
    assert saved['scan']['review_required'] is True
    assert saved['scan']['unscanned_sources'] == 'external_not_copied'
    assert Path(saved['rows'][0]['source']).read_bytes() == expected
    with monkeypatch.context() as patch:
        patch.setattr(batch_scan, 'planned_snapshot',
                      lambda *_, **_options: pytest.fail('Restoration followed an unscanned external root.'))
        with pytest.raises(ValueError, match='not copied'):
            restored.continue_import_scan(workspace, first['batch_id'])
    complete = restored.run_import_batch(workspace, first['batch_id'])
    assert complete['counts']['complete'] == 1 and len(restored.browse(workspace)) == 1


def test_backup_refuses_malformed_cursor_even_when_scanned_rows_are_valid(selected, tmp_path):
    from carr_library.ingest.pipeline import canonical
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    changed = deepcopy(first)
    changed['scan']['cursor']['stack'][0]['path'] = str(tmp_path)
    path = app.root / 'import-batches' / (first['batch_id'] + '.json')
    path.write_bytes((canonical(changed) + '\n').encode('utf-8'))
    with pytest.raises(ValueError, match='scan|root'):
        create_backup(app, tmp_path / 'backup')
    assert not (tmp_path / 'backup').exists()


def test_legacy_unpaged_batch_keeps_its_original_schema(selected):
    app, workspace, folder = selected
    old = app.plan_import_batch(workspace, [folder])
    assert old['version'] == 1 and 'scan' not in old
    with pytest.raises(ValueError, match='complete'):
        app.continue_import_scan(workspace, old['batch_id'])


def _write_saved_scan(app, record):
    from carr_library.ingest.pipeline import canonical
    path = app.root / 'import-batches' / (record['batch_id'] + '.json')
    path.write_bytes((canonical(record) + '\n').encode('utf-8'))
    return path


def test_legacy_scan_read_preserves_absent_publication_acknowledgement(selected):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    assert 'published_successor' not in first['scan']
    path = app.root / 'import-batches' / (first['batch_id'] + '.json')
    before = path.read_bytes()
    assert LibraryApp(app.root).import_batch(workspace, first['batch_id']) == first
    assert path.read_bytes() == before
    assert 'published_successor' not in app.import_batch(workspace, first['batch_id'])['scan']


@pytest.mark.parametrize('published', [False, True])
def test_scan_child_reply_recovery_preserves_one_published_child(selected, monkeypatch, published):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    original = batches.ImportBatchStore._store

    class LostAcknowledgement(BaseException):
        pass

    def lose_parent_reply(self, record, **options):
        if record['batch_id'] == first['batch_id']:
            if published:
                original(self, record, **options)
            raise LostAcknowledgement()
        return original(self, record, **options)

    with monkeypatch.context() as patch:
        patch.setattr(batches.ImportBatchStore, '_store', lose_parent_reply)
        with pytest.raises(LostAcknowledgement):
            app.continue_import_scan(workspace, first['batch_id'])
    child_id = first['scan']['next_batch_id']
    child_path = app.root / 'import-batches' / (child_id + '.json')
    child_before = child_path.read_bytes()
    parent = app.import_batch(workspace, first['batch_id'])
    assert ('published_successor' in parent['scan']) is published
    monkeypatch.setattr(batch_scan, 'scan_paths_page',
        lambda *a, **k: pytest.fail('An existing child must not be rescanned.'))
    child = LibraryApp(app.root).continue_import_scan(workspace, first['batch_id'])
    assert child['batch_id'] == child_id and child_path.read_bytes() == child_before
    parent = app.import_batch(workspace, first['batch_id'])
    assert parent['scan']['published_successor'] == {
        'version': 1, 'batch_id': child_id,
        'request_sha256': child['scan']['request_sha256']}
    assert len(list((app.root / 'import-batches').glob('*.json'))) == 2
    batches.validate_saved_scan_successor(parent, child)


@pytest.mark.parametrize('legacy', [False, True])
def test_review_required_scan_reopens_only_its_verified_saved_child(selected, monkeypatch, legacy):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    child = app.continue_import_scan(workspace, first['batch_id'])
    parent = app.import_batch(workspace, first['batch_id'])
    parent['scan']['review_required'] = True
    if legacy:
        parent['scan'].pop('published_successor')
    _write_saved_scan(app, parent)
    child_path = app.root / 'import-batches' / (child['batch_id'] + '.json')
    child_before = child_path.read_bytes()
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()
    monkeypatch.setattr(batch_scan, 'scan_paths_page',
        lambda *a, **k: pytest.fail('Saved-child replay must not reacquire external scope.'))
    assert LibraryApp(app.root).continue_import_scan(workspace, first['batch_id']) == child
    assert child_path.read_bytes() == child_before
    saved = app.import_batch(workspace, first['batch_id'])
    assert saved['scan']['review_required'] is True
    assert saved['scan']['published_successor']['batch_id'] == child['batch_id']


@pytest.mark.parametrize('review_required', [False, True])
def test_missing_acknowledged_scan_child_is_not_recreated(selected, monkeypatch, review_required):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    child = app.continue_import_scan(workspace, first['batch_id'])
    parent = app.import_batch(workspace, first['batch_id'])
    parent['scan']['review_required'] = review_required
    parent_path = _write_saved_scan(app, parent)
    child_path = app.root / 'import-batches' / (child['batch_id'] + '.json')
    child_path.unlink()
    before = parent_path.read_bytes()
    monkeypatch.setattr(batch_scan, 'scan_paths_page',
        lambda *a, **k: pytest.fail('A previously acknowledged child must not be recreated.'))
    with pytest.raises(ValueError, match='acknowledged.*missing'):
        LibraryApp(app.root).continue_import_scan(workspace, first['batch_id'])
    assert parent_path.read_bytes() == before and not child_path.exists()


@pytest.mark.parametrize('change', [
    'boolean-version', 'future-version', 'missing-digest', 'extra-field',
    'foreign-child', 'foreign-request', 'null',
])
def test_saved_scan_acknowledgement_has_one_closed_versioned_shape(selected, change):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    app.continue_import_scan(workspace, first['batch_id'])
    parent = app.import_batch(workspace, first['batch_id'])
    ack = parent['scan']['published_successor']
    if change == 'boolean-version':
        ack['version'] = True
    elif change == 'future-version':
        ack['version'] = 2
    elif change == 'missing-digest':
        del ack['request_sha256']
    elif change == 'extra-field':
        ack['status'] = 'complete'
    elif change == 'foreign-child':
        ack['batch_id'] = 'f' * 32
    elif change == 'foreign-request':
        ack['request_sha256'] = 'f' * 64
    else:
        parent['scan']['published_successor'] = None
    path = _write_saved_scan(app, parent)
    before = path.read_bytes()
    with pytest.raises(ValueError, match='acknowledgement'):
        LibraryApp(app.root).import_batch(workspace, first['batch_id'])
    assert path.read_bytes() == before


@pytest.mark.parametrize('field', [
    'workspace', 'data_dir', 'previous', 'request', 'roots',
    'recursive', 'collections', 'config',
])
def test_passive_scan_successor_relation_refuses_foreign_saved_binding(selected, field, monkeypatch):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    child = app.continue_import_scan(workspace, first['batch_id'])
    parent = app.import_batch(workspace, first['batch_id'])
    wrong = deepcopy(child)
    if field in ('workspace', 'data_dir'):
        wrong[field] += '-foreign'
    elif field == 'previous':
        wrong['scan']['previous_batch_id'] = 'f' * 32
    elif field == 'request':
        wrong['scan']['request_sha256'] = 'f' * 64
    elif field == 'roots':
        wrong['scan']['roots'] = [str(folder / 'foreign')]
    elif field == 'recursive':
        wrong['recursive'] = not wrong['recursive']
    elif field == 'collections':
        wrong['collections'] = ['foreign']
    else:
        wrong['config'] = dict(wrong['config'], foreign=True)
    monkeypatch.setattr(batch_scan, 'scan_paths_page',
        lambda *a, **k: pytest.fail('Passive validation must not inspect external sources.'))
    with pytest.raises(ValueError):
        batches.validate_saved_scan_successor(parent, wrong)
    batches.validate_saved_scan_successor(parent, child)


def test_cancelled_saved_child_reopen_does_not_acknowledge_or_mutate(selected, monkeypatch):
    app, workspace, folder = selected
    first = app.plan_import_batch(workspace, [folder], paged=True)
    app.continue_import_scan(workspace, first['batch_id'])
    parent = app.import_batch(workspace, first['batch_id'])
    parent['scan'].pop('published_successor')
    _write_saved_scan(app, parent)
    before = {p.name: p.read_bytes() for p in (app.root / 'import-batches').glob('*.json')}
    callbacks = iter((False, True))
    monkeypatch.setattr(batch_scan, 'scan_paths_page',
        lambda *a, **k: pytest.fail('Cancellation must not scan.'))
    with pytest.raises(InterruptedError, match='cancelled'):
        app.continue_import_scan(workspace, first['batch_id'], cancelled=lambda: next(callbacks))
    assert {p.name: p.read_bytes() for p in (app.root / 'import-batches').glob('*.json')} == before
