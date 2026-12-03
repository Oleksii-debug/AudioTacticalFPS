"""Actual scan-plan journals, SQLite schema and process death; no worker execution."""
from contextlib import contextmanager, closing
from hashlib import sha256
from multiprocessing import get_context
import os
from pathlib import Path
import sqlite3

import pytest
from carr_library.catalog.membership import Catalog
from carr_library.ingest.batches import ImportBatchStore
from carr_library.ingest.scan_pages import successor_id
from carr_library.storage.revisions import SCHEMA_V5


class PlanningApp:
    """Only the application read boundary; no import worker capability."""
    def __init__(self, root):
        self.root = Path(root)

    @contextmanager
    def read(self, workspace):
        with closing(sqlite3.connect(self.root / 'library.sqlite')) as db:
            db.execute('PRAGMA foreign_keys=ON')
            yield db


def crash(root, workspace, parent, boundary):
    store = ImportBatchStore(PlanningApp(root))
    real = store._store

    def stop(record, *args, **kwargs):
        child = record['batch_id'] != parent
        if boundary == 'before-child' and child:
            os._exit(73)
        result = real(record, *args, **kwargs)
        if boundary == 'after-child' and child:
            os._exit(73)
        if boundary == 'after-parent' and not child:
            os._exit(73)
        return result

    store._store = stop
    store.continue_scan(workspace, parent)
    os._exit(74)


@pytest.mark.parametrize('workspace', ['бібліотека-а', 'knižnica-b'])
@pytest.mark.parametrize('boundary', ['before-child', 'after-child', 'after-parent'])
@pytest.mark.parametrize('budget', [1, 3, 5])
def test_real_batch_journal_process_death(tmp_path, workspace, boundary, budget):
    root = tmp_path / 'сховище'
    source = tmp_path / 'документи'
    root.mkdir()
    source.mkdir()
    manifests = {}
    for i in range(13):
        path = source / f'документ-{i:02}.txt'
        data = f'Оригінал {i}: ґ ї є café č'.encode()
        path.write_bytes(data)
        manifests[str(path)] = dict(sha256=sha256(data).hexdigest(), mime='text/plain', size=len(data))
    workspaces = ('бібліотека-а', 'knižnica-b')
    with closing(sqlite3.connect(root / 'library.sqlite')) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA recursive_triggers=ON')
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript(SCHEMA_V5)
        for j, w in enumerate(workspaces):
            db.execute('INSERT INTO workspace VALUES(?)', (w,))
            db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', (w,w))
            c = Catalog(db, w)
            c.create_collection('collection-' + str(j), 'Колекція')
            for i, manifest in enumerate(manifests.values()):
                if i % 2 == j:
                    c.add_work('work-' + str(i), 'Видання')
                    c.add_edition('edition-' + str(i), 'work-' + str(i), manifest)
                    c.assign('collection-' + str(j), 'edition-' + str(i))
        db.commit()
    store = ImportBatchStore(PlanningApp(root))
    j = workspaces.index(workspace)
    parent = store.plan_page(workspace, [source], collections=['collection-' + str(j)],
                             file_budget=budget, entry_budget=100)
    parent_id = parent['batch_id']
    child_id = successor_id(parent_id, parent['scan']['next_cursor'])
    process = get_context('spawn').Process(target=crash, args=(root,workspace,parent_id,boundary))
    process.start()
    process.join(20)
    if process.is_alive():
        process.kill()
        process.join()
        pytest.fail('crash probe timed out')
    assert process.exitcode == 73
    store = ImportBatchStore(PlanningApp(root))
    before = store._load(parent_id)
    assert before['scan']['next_batch'] == (child_id if boundary == 'after-parent' else None)
    child_path = store._path(child_id)
    assert child_path.exists() == (boundary != 'before-child')
    persisted = child_path.read_bytes() if child_path.exists() else None
    child = store.continue_scan(workspace, parent_id)
    assert child['batch_id'] == child_id
    if persisted is not None:
        assert child_path.read_bytes() == persisted
    assert store._load(parent_id)['scan']['next_batch'] == child_id
    again = store.continue_scan(workspace, parent_id)
    assert again == child
    assert len(list(store._directory().glob('*.json'))) == 2
    seen = {}
    for record in (parent, child):
        for row in record['rows']:
            assert row['source'] not in seen
            seen[row['source']] = row['state']
            assert row['manifest'] == manifests[row['source']]
    current = child
    while current['scan']['next_cursor'] is not None:
        current = store.continue_scan(workspace, current['batch_id'])
        for row in current['rows']:
            assert row['source'] not in seen
            seen[row['source']] = row['state']
    assert set(seen) == set(manifests)
    for i, (path, manifest) in enumerate(manifests.items()):
        assert seen[path] == ('duplicate' if i % 2 == j else 'queued')
        assert sha256(Path(path).read_bytes()).hexdigest() == manifest['sha256']
    with pytest.raises(ValueError):
        store.get(workspaces[1-j], parent_id)
    with closing(sqlite3.connect(root / 'library.sqlite')) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 13
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
