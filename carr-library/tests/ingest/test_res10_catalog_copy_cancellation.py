"""Catalog copy orchestration with actual SQLite and files; retention is a spy."""
from hashlib import sha256
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.ingest import catalog_asset_copy as copy
from carr_library.ingest import streamed_text
from carr_library.ingest.retained_assets import RetentionError, SUFFIXES

CONSENT = dict(include_all_workspaces=True)


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.lookups = []
        self.streams = []
        self.byte_writes = []
        self.after_lookup = lambda: None
        self.after_stream = lambda: None

    def resolve(self, digest, *, profile=None, cancelled=lambda: False):
        self.lookups.append((digest, profile, cancelled))
        paths = list(self.root.glob(digest + '.*'))
        if len(paths) != 1 or sha256(paths[0].read_bytes()).hexdigest() != digest:
            raise RetentionError('invalid test original')
        self.after_lookup()
        return paths[0]

    def retain(self, data, mime, digest):
        self.byte_writes.append(digest)
        assert sha256(data).hexdigest() == digest
        (self.root / (digest + SUFFIXES[mime])).write_bytes(data)

    def retain_file(self, path, mime, digest, size, *, profile=None, cancelled=lambda: False):
        self.streams.append((digest, profile, cancelled))
        h = sha256()
        total = 0
        with path.open('rb') as src, (self.root / (digest + SUFFIXES[mime])).open('xb') as dst:
            while block := src.read(4096):
                if cancelled():
                    raise InterruptedError('test copy stopped')
                dst.write(block)
                h.update(block)
                total += len(block)
        assert total == size and h.hexdigest() == digest
        self.after_stream()


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    root = tmp_path / 'Оригінали – ľšč'
    root.mkdir()
    db = sqlite3.connect(tmp_path / 'snapshot.db')
    db.executescript('''
        PRAGMA foreign_keys=ON;
        CREATE TABLE catalog_asset(digest TEXT PRIMARY KEY,mime TEXT,size INTEGER);
        CREATE TABLE catalog_edition(workspace TEXT,id TEXT,asset TEXT REFERENCES catalog_asset(digest),PRIMARY KEY(workspace,id));
        CREATE TABLE revision(id TEXT PRIMARY KEY,workspace TEXT,edition TEXT,asset TEXT,config TEXT);
        CREATE TABLE sealed(revision TEXT PRIMARY KEY REFERENCES revision(id));
    ''')
    created = {}
    def add(i, mime='text/plain'):
        data = (f'Оригінал {i} — ľšč\r\n' * 13).encode()
        digest = sha256(data).hexdigest()
        path = root / (digest + SUFFIXES[mime])
        path.write_bytes(data)
        db.execute('INSERT INTO catalog_asset VALUES(?,?,?)', (digest, mime, len(data)))
        for workspace in ('a', 'b'):
            edition = str(i)
            rid = workspace + edition
            db.execute('INSERT INTO catalog_edition VALUES(?,?,?)', (workspace, edition, digest))
            db.execute('INSERT INTO revision VALUES(?,?,?,?,?)', (rid, workspace, edition, digest, '{}'))
            db.execute('INSERT INTO sealed VALUES(?)', (rid,))
        created[path.name] = data
        db.commit()
    targets = []
    def make_target(path):
        store = Store(path)
        targets.append(store)
        return store
    monkeypatch.setattr(copy, 'RetainedAssets', make_target)
    try:
        yield db, Store(root), add, created, targets
    finally:
        db.close()


def test_cancelled_inventory_executes_no_sql(catalog):
    db, *_ = catalog
    queries = []
    db.set_trace_callback(queries.append)
    with pytest.raises(InterruptedError):
        copy.catalog_inventory(db, cancelled=lambda: True, **CONSENT)
    assert queries == []


def test_inventory_cancels_after_one_profile(catalog, monkeypatch):
    db, _, add, *_ = catalog
    for i in range(10):
        add(i)
    checked = []
    def profile(*args):
        checked.append(args[1])
        return None
    monkeypatch.setattr(streamed_text, 'catalog_profile', profile)
    with pytest.raises(InterruptedError):
        copy.catalog_inventory(db, cancelled=lambda: bool(checked), **CONSENT)
    assert len(checked) == 1


@pytest.mark.parametrize('count', [0, 1, 10])
def test_cancelled_copy_never_creates_destination(catalog, tmp_path, count):
    db, store, add, *_ = catalog
    for i in range(count):
        add(i)
    dst = tmp_path / 'output'
    with pytest.raises(InterruptedError):
        copy.copy_catalog_assets(db, store, dst, cancelled=lambda: True, **CONSENT)
    assert not dst.exists() and not store.lookups


def test_cancel_during_source_preflight(catalog, tmp_path):
    db, store, add, *_ = catalog
    for i in range(10):
        add(i)
    dst = tmp_path / 'output'
    with pytest.raises(InterruptedError):
        copy.copy_catalog_assets(db, store, dst, cancelled=lambda: bool(store.lookups), **CONSENT)
    assert len(store.lookups) == 1 and not dst.exists()


def test_checked_path_passes_exact_callback_for_ordinary_asset(catalog):
    db, store, add, *_ = catalog
    add(0)
    entry, = copy.catalog_inventory(db, **CONSENT)
    stopped = lambda: False
    copy._checked_path(store, entry, stopped)
    assert store.lookups[0][2] is stopped


def test_cancellation_after_final_verification_lookup(catalog):
    db, store, add, *_ = catalog
    add(0)
    with pytest.raises(InterruptedError):
        copy.verify_catalog_assets(db, store, cancelled=lambda: bool(store.lookups), **CONSENT)


def test_empty_verification_honors_cancel(catalog):
    db, store, *_ = catalog
    with pytest.raises(InterruptedError):
        copy.verify_catalog_assets(db, store, cancelled=lambda: True, **CONSENT)


def test_namespace_rejects_first_extra_without_enumerating_rest(catalog, monkeypatch):
    db, store, *_ = catalog
    class Names:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def __iter__(self):
            yield SimpleNamespace(name='unexpected', path=str(store.root / 'unexpected'))
            pytest.fail('must not enumerate beyond first unexpected entry')
    monkeypatch.setattr(copy.os, 'scandir', lambda path: Names())
    with pytest.raises(RetentionError, match='namespace'):
        copy.verify_catalog_assets(db, store, **CONSENT)


def test_cancel_inside_namespace(catalog, monkeypatch):
    db, store, add, created, _ = catalog
    add(0)
    seen = []
    class Names:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def __iter__(self):
            seen.append(True)
            name = next(iter(created))
            yield SimpleNamespace(name=name, path=str(store.root / name))
            pytest.fail('must stop at cancellation before next entry')
    monkeypatch.setattr(copy.os, 'scandir', lambda path: Names())
    with pytest.raises(InterruptedError):
        copy.verify_catalog_assets(db, store, cancelled=lambda: bool(seen), **CONSENT)
    assert seen == [True] and not store.lookups


@pytest.mark.parametrize('missing', [True, False])
def test_namespace_mismatch(catalog, missing):
    db, store, add, created, _ = catalog
    add(0)
    if missing:
        (store.root / next(iter(created))).unlink()
    else:
        (store.root / 'extra').write_bytes(b'extra')
    with pytest.raises(RetentionError, match='namespace'):
        copy.verify_catalog_assets(db, store, **CONSENT)
    assert not store.lookups


def test_mixed_copy_uses_file_retention_and_dedupes_revisions(catalog, tmp_path):
    db, store, add, created, targets = catalog
    for i, mime in enumerate(('text/plain', 'application/pdf',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/epub+zip') * 25):
        add(i, mime)
    stopped = lambda: False
    dst = tmp_path / 'Копія'
    entries = copy.copy_catalog_assets(db, store, dst, cancelled=stopped, **CONSENT)
    assert len(entries) == 100
    assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 200
    assert len(targets[0].streams) == 100 and not targets[0].byte_writes
    assert all(call[2] is stopped for call in targets[0].streams)
    assert {p.name:p.read_bytes() for p in dst.iterdir()} == created
    assert {p.name:p.read_bytes() for p in store.root.iterdir()} == created
    assert copy.verify_catalog_assets(db, targets[0], **CONSENT) == entries
    with pytest.raises(FileExistsError):
        copy.copy_catalog_assets(db, store, dst, **CONSENT)


def test_cancel_after_first_retention_leaves_only_incomplete_copy(catalog, tmp_path, monkeypatch):
    db, store, add, created, targets = catalog
    for i in range(5):
        add(i)
    dst = tmp_path / 'partial'
    # Trigger cancellation after the first actual retention, not before copying.
    done = []
    def make(path):
        result = Store(path)
        result.after_stream = lambda: done.append(True)
        targets.append(result)
        return result
    monkeypatch.setattr(copy, 'RetainedAssets', make)
    with pytest.raises(InterruptedError):
        copy.copy_catalog_assets(db, store, dst, cancelled=lambda: bool(done), **CONSENT)
    assert len(list(dst.iterdir())) == 1
    assert {p.name:p.read_bytes() for p in store.root.iterdir()} == created
    with pytest.raises(RetentionError, match='namespace'):
        copy.verify_catalog_assets(db, targets[0], **CONSENT)
