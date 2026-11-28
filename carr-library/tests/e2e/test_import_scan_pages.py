"""Durable bounded scan pages over the existing real import worker and queues."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest import batch_scan
from carr_library.ingest.batches import ImportBatchStore, validate_saved_scan_successor


def sources(tmp_path, count=5):
    directory = tmp_path / 'selected originals'
    directory.mkdir()
    for number in range(count):
        (directory / f'{number:06d}.txt').write_text(f'Immutable source {number}.', encoding='utf-8')
    return directory


def journal(app, identity):
    return app.root / 'import-batches' / (identity + '.json')


@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    return app, app.create_workspace('Scan pages')


def test_actual_5003_files_form_finite_saved_successors_after_reopen(library, tmp_path, monkeypatch):
    app, workspace = library
    root = sources(tmp_path, 5003)
    actual, calls = batch_scan.scan_paths_page, []
    def page(*args, **options):
        calls.append(dict(options))
        return actual(*args, **options)
    monkeypatch.setattr(batch_scan, 'scan_paths_page', page)
    # The explicit finite allowance belongs to this invocation. Current v2
    # journals preserve source/cursor authority, not a hidden future budget.
    first = app.plan_import_batch_page(workspace, [root], timeout=300)
    assert calls[0]['timeout'] == 300 and 'timeout' not in first['scan']
    assert first['version'] == 2 and first['total'] == 5000
    assert first['scan']['previous_batch_id'] is None and first['scan']['cursor']
    reopened = LibraryApp(app.root)
    second = reopened.continue_import_scan(workspace, first['batch_id'])
    assert second['total'] == 3 and second['scan']['cursor'] is None
    assert second['batch_id'] == first['scan']['next_batch_id']
    assert second['scan']['previous_batch_id'] == first['batch_id']
    assert sorted(row['file'] for row in first['rows'] + second['rows']) == [f'{i:06d}.txt' for i in range(5003)]
    assert len({row['request_id'] for row in first['rows'] + second['rows']}) == 5003
    saved_parent = reopened.import_batch(workspace, first['batch_id'])
    assert saved_parent['scan']['published_successor'] == {
        'version': 1, 'batch_id': second['batch_id'],
        'request_sha256': second['scan']['request_sha256']}
    assert reopened.continue_import_scan(workspace, first['batch_id'])['batch_id'] == second['batch_id']
    assert len(reopened.import_batches(workspace)) == 2
    assert (root / '005002.txt').read_bytes() == b'Immutable source 5002.'


def test_successive_pages_reuse_real_worker_and_preserve_reviewed_exclusions(library, tmp_path):
    app, workspace = library
    root = sources(tmp_path, 3)
    hashes = {path.name: sha256(path.read_bytes()).hexdigest() for path in root.iterdir()}
    first = app.plan_import_batch_page(workspace, [root], file_budget=2)
    first = app.set_import_batch_row(workspace, first['batch_id'], first['rows'][0]['row_id'], included=False)
    first = app.run_import_batch(workspace, first['batch_id'])
    assert first['counts']['excluded'] == 1 and first['counts']['complete'] == 1
    second = app.continue_import_scan(workspace, first['batch_id'])
    assert second['scan']['cursor'] is None
    second = app.run_import_batch(workspace, second['batch_id'])
    assert second['counts']['complete'] == 1
    reopened = LibraryApp(app.root)
    assert reopened.import_batch(workspace, first['batch_id'])['rows'][0]['state'] == 'excluded'
    assert len(reopened.search(workspace, 'Immutable')) == 2
    assert hashes == {path.name: sha256(path.read_bytes()).hexdigest() for path in root.iterdir()}


def test_cancelled_successor_does_not_change_parent_or_publish_child(library, tmp_path, monkeypatch):
    app, workspace = library
    root = sources(tmp_path, 3)
    first = app.plan_import_batch_page(workspace, [root], file_budget=1)
    before = journal(app, first['batch_id']).read_bytes()
    original, stopped = batch_scan.planned_snapshot, False
    def stop_after_snapshot(path, **options):
        nonlocal stopped
        result = original(path, **options)
        stopped = True
        return result
    with monkeypatch.context() as patch:
        patch.setattr(batch_scan, 'planned_snapshot', stop_after_snapshot)
        with pytest.raises(InterruptedError):
            app.continue_import_scan(workspace, first['batch_id'], cancelled=lambda: stopped)
    assert journal(app, first['batch_id']).read_bytes() == before
    assert not journal(app, first['scan']['next_batch_id']).exists()
    second = app.continue_import_scan(workspace, first['batch_id'])
    assert {row['file'] for row in second['rows']} == {p.name for p in root.iterdir()} - {first['rows'][0]['file']}


def test_crash_after_child_publication_recovers_without_rescanning_or_replacing(library, tmp_path, monkeypatch):
    app, workspace = library
    root = sources(tmp_path, 3)
    first = app.plan_import_batch_page(workspace, [root], file_budget=1)
    original = ImportBatchStore._store
    def fail_parent(self, record, **options):
        if record['batch_id'] == first['batch_id'] and 'published_successor' in record['scan']:
            raise OSError('injected parent-link interruption')
        return original(self, record, **options)
    with monkeypatch.context() as patch:
        patch.setattr(ImportBatchStore, '_store', fail_parent)
        with pytest.raises(OSError, match='parent-link'):
            app.continue_import_scan(workspace, first['batch_id'])
    child_id = first['scan']['next_batch_id']
    before = journal(app, child_id).read_bytes()
    monkeypatch.setattr(batch_scan, 'scan_paths_page', lambda *a, **k: pytest.fail('Saved successor was rescanned.'))
    second = LibraryApp(app.root).continue_import_scan(workspace, first['batch_id'])
    assert second['batch_id'] == child_id and journal(app, child_id).read_bytes() == before
    assert app.import_batch(workspace, first['batch_id'])['scan']['published_successor']['batch_id'] == child_id


def test_post_move_sync_failure_is_retried_before_child_acknowledgement(library, tmp_path, monkeypatch):
    from carr_library.audio import jobs
    app, workspace = library
    root = sources(tmp_path, 3)
    first = app.plan_import_batch_page(workspace, [root], file_budget=1)
    child_id = first['scan']['next_batch_id']
    original = jobs._sync_directory
    def fail(path):
        if Path(path).name == 'import-batches':
            raise OSError('injected directory durability failure')
        return original(path)
    with monkeypatch.context() as patch:
        patch.setattr(jobs, '_sync_directory', fail)
        with pytest.raises(OSError, match='durability'):
            app.continue_import_scan(workspace, first['batch_id'])
        assert journal(app, child_id).exists()
        saved = journal(app, child_id).read_bytes()
        with pytest.raises(OSError, match='durability'):
            app.continue_import_scan(workspace, first['batch_id'])
        assert 'published_successor' not in app.import_batch(workspace, first['batch_id'])['scan']
    second = app.continue_import_scan(workspace, first['batch_id'])
    assert second['batch_id'] == child_id and journal(app, child_id).read_bytes() == saved


def test_foreign_successor_is_never_overwritten_or_adopted(library, tmp_path):
    app, workspace = library
    root = sources(tmp_path, 3)
    first = app.plan_import_batch_page(workspace, [root], file_budget=1)
    child_id = first['scan']['next_batch_id']
    foreign = deepcopy(first)
    foreign['batch_id'] = child_id
    foreign['scan']['next_batch_id'] = 'e' * 32
    journal(app, child_id).write_text(json.dumps(foreign), encoding='utf-8')
    original = journal(app, child_id).read_bytes()
    with pytest.raises(ValueError, match='another import scan'):
        app.continue_import_scan(workspace, first['batch_id'])
    assert journal(app, child_id).read_bytes() == original
    assert 'published_successor' not in app.import_batch(workspace, first['batch_id'])['scan']


def test_changed_folder_cannot_advance_or_change_saved_page(library, tmp_path):
    app, workspace = library
    root = sources(tmp_path, 3)
    first = app.plan_import_batch_page(workspace, [root], file_budget=1)
    before = journal(app, first['batch_id']).read_bytes()
    root.rename(tmp_path / 'moved original folder')
    root.mkdir()
    (root / '000000.txt').write_text('Replacement original', encoding='utf-8')
    with pytest.raises(ValueError, match='scan directory changed'):
        app.continue_import_scan(workspace, first['batch_id'])
    assert journal(app, first['batch_id']).read_bytes() == before


def test_ordinary_legacy_plan_remains_version_one(library, tmp_path):
    app, workspace = library
    root = sources(tmp_path, 1)
    legacy = app.plan_import_batch(workspace, [root])
    assert legacy['version'] == 1 and 'scan' not in legacy
    with pytest.raises(ValueError, match='scan is complete'):
        app.continue_import_scan(workspace, legacy['batch_id'])


def test_current_real_batch_lock_refuses_a_second_scan_owner(library, tmp_path):
    app, workspace = library
    root = sources(tmp_path, 3)
    first = app.plan_import_batch_page(workspace, [root], file_budget=1)
    before = journal(app, first['batch_id']).read_bytes()
    with ImportBatchStore(app)._lock(first['batch_id']):
        with pytest.raises(ValueError, match='already running'):
            app.continue_import_scan(workspace, first['batch_id'])
    assert journal(app, first['batch_id']).read_bytes() == before


def test_chain_relations_reject_missing_and_foreign_pages(library, tmp_path):
    app, workspace = library
    root = sources(tmp_path, 3)
    first = app.plan_import_batch_page(workspace, [root], file_budget=1)
    second = app.continue_import_scan(workspace, first['batch_id'])
    first = app.import_batch(workspace, first['batch_id'])
    validate_saved_scan_successor(first, second)
    broken = deepcopy(second)
    broken['scan']['roots'] = [str(tmp_path / 'different')]
    with pytest.raises(ValueError):
        validate_saved_scan_successor(first, broken)
    # Acknowledgement is explicit; deleting its published child cannot become
    # permission to rescan an external folder or silently recreate the child.
    before = journal(app, first['batch_id']).read_bytes()
    journal(app, second['batch_id']).unlink()
    with pytest.raises(ValueError, match='successor is missing'):
        app.continue_import_scan(workspace, first['batch_id'])
    assert journal(app, first['batch_id']).read_bytes() == before
    assert not journal(app, second['batch_id']).exists()


def test_metadata_budget_failure_can_retry_same_cursor_with_smaller_page(library, tmp_path, monkeypatch):
    app, workspace = library
    root = sources(tmp_path, 8)
    first = app.plan_import_batch_page(workspace, [root], file_budget=3)
    before = journal(app, first['batch_id']).read_bytes()
    preview = batch_scan.scan_paths_page([root], cursor=first['scan']['cursor'], max_files=1)
    row, = preview.rows
    one = 2 + len(json.dumps(row, ensure_ascii=True, sort_keys=True,
                            separators=(',', ':'), allow_nan=False).encode('ascii'))
    with monkeypatch.context() as patch:
        patch.setattr(batch_scan, 'MAX_PAGE_METADATA_BYTES', one)
        with pytest.raises(OverflowError, match='metadata budget'):
            app.continue_import_scan(workspace, first['batch_id'])
        assert journal(app, first['batch_id']).read_bytes() == before
        assert not journal(app, first['scan']['next_batch_id']).exists()
        child = app.continue_import_scan(workspace, first['batch_id'], file_budget=1)
    assert child['total'] == 1 and 'file_budget' not in child['scan']
    assert child['rows'][0]['file'] == row['file']


