"""RES-12: pending component admission and record-level cancellation."""
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import pytest
from carr_library import pending_backup as pending

class CatalogReached(Exception):
    pass


def _inventory(size_pairs):
    return {name: (1, index, 0, 1, size, 1, 1)
            for index, (name, size) in enumerate(size_pairs)}


def _setup(monkeypatch, tmp_path, pairs, budget):
    source = tmp_path / 'source'
    source.mkdir()
    stage = tmp_path / 'stage'
    app = SimpleNamespace(root=source, database=source / 'library.sqlite')
    monkeypatch.setattr(pending, 'capacity', lambda _: {'pending': budget, 'journal': 1024**2}, raising=False)
    monkeypatch.setattr(pending, 'local_path', lambda p, **kw: Path(p), raising=False)
    monkeypatch.setattr(pending, '_inventory', lambda *a, **kw: _inventory(pairs), raising=False)
    monkeypatch.setattr(pending, 'MAX_REQUEST', 100)
    monkeypatch.setattr(pending, 'MAX_BATCH', 100)
    monkeypatch.setattr(pending, 'MAX_REVIEWS', 100)
    def catalog(*args, **kwargs):
        raise CatalogReached()
    monkeypatch.setattr(pending, '_catalog', catalog, raising=False)
    return app, stage


@pytest.mark.parametrize('name', ['import-requests/a.json', 'import-batches/a.json', 'import-requests/reviews/a.json'])
@pytest.mark.parametrize('size', [0, 101])
def test_invalid_sidecar_size_before_staging(monkeypatch, tmp_path, name, size):
    app, stage = _setup(monkeypatch, tmp_path, [(name, size)], 1000)
    with pytest.raises(ValueError, match='size budget'):
        pending._snapshot_pending(app, stage)
    assert not stage.exists()


@pytest.mark.parametrize('sizes', [(51, 50), (100, 1), (40, 40, 21)])
def test_aggregate_rejection_before_staging(monkeypatch, tmp_path, sizes):
    pairs = [(f'import-requests/{i}.json', size) for i, size in enumerate(sizes)]
    app, stage = _setup(monkeypatch, tmp_path, pairs, 100)
    with pytest.raises(ValueError, match='total byte budget'):
        pending._snapshot_pending(app, stage)
    assert not stage.exists()


@pytest.mark.parametrize('sizes', [(), (100,), (50, 50), (1, 1, 1)])
def test_in_budget_reaches_catalog(monkeypatch, tmp_path, sizes):
    pairs = [(f'import-requests/{i}.json', size) for i, size in enumerate(sizes)]
    app, stage = _setup(monkeypatch, tmp_path, pairs, 100)
    with pytest.raises(CatalogReached):
        pending._snapshot_pending(app, stage)
    assert stage.is_dir()


def test_real_sqlite_plus_sidecars_budget(monkeypatch, tmp_path):
    app, stage = _setup(monkeypatch, tmp_path, [('import-requests/a.json', 100)], 8192)
    journal = app.root / 'imports.sqlite'
    with closing(sqlite3.connect(journal)) as db, db:
        db.execute('PRAGMA page_size=4096')
        db.execute('CREATE TABLE checkpoint(payload BLOB)')
        db.execute('INSERT INTO checkpoint VALUES (?)', (b'a' * 100,))
    original = journal.read_bytes()
    assert len(original) == 8192
    monkeypatch.setattr(pending, '_catalog', lambda *a, **kw: sqlite3.connect(':memory:'), raising=False)
    monkeypatch.setattr(pending, 'optional_present', Path.exists, raising=False)
    monkeypatch.setattr(pending, '_recover_live_journal', lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(pending, '_journal', lambda path, *a, **kw: (sqlite3.connect(path), {}), raising=False)
    monkeypatch.setattr(pending, '_entry', lambda *a, **kw: (_ for _ in ()).throw(CatalogReached()), raising=False)
    with pytest.raises(ValueError, match='total byte budget'):
        pending._snapshot_pending(app, stage)
    assert journal.read_bytes() == original
    assert (stage / 'imports.sqlite').stat().st_size == 0


@pytest.mark.parametrize('names,stop_after,expected_reads', [
    (['import-requests/a.json'], 0, 0),
    (['import-batches/a.json', 'import-requests/b.json'], 1, 1),
    (['import-requests/reviews/a.json'], 1, 1),
    ([], 0, 0),
    (['originals/skip.txt', 'imports.sqlite'], 0, 0),
])
def test_record_stop(monkeypatch, tmp_path, names, stop_after, expected_reads):
    reads = []
    def read(path, maximum, *, cancelled):
        reads.append(path.name)
        return {'value': path.name}
    monkeypatch.setattr(pending, '_read', read, raising=False)
    monkeypatch.setattr(pending, '_decode', lambda x: x, raising=False)
    monkeypatch.setattr(pending, '_batch', lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(pending, '_request', lambda *a, **kw: None, raising=False)
    with pytest.raises(InterruptedError):
        pending._records(tmp_path, str(tmp_path), None, names, cancelled=lambda: len(reads) >= stop_after)
    assert len(reads) == expected_reads


def test_records_backward_compatible(monkeypatch, tmp_path):
    monkeypatch.setattr(pending, '_read', lambda path, max_bytes, **kw: path.name, raising=False)
    monkeypatch.setattr(pending, '_decode', lambda x: x, raising=False)
    monkeypatch.setattr(pending, '_batch', lambda *a: None, raising=False)
    monkeypatch.setattr(pending, '_request', lambda *a: None, raising=False)
    assert pending._records(tmp_path, str(tmp_path), None, ['import-batches/a.json', 'import-requests/b.json', 'import-requests/reviews/c.json', 'imports.sqlite']) == ({'b': 'b.json'}, {'a': 'a.json'}, {'c': 'c.json'})



@pytest.mark.parametrize('name', ['import-requests/a.json', 'import-batches/a.json', 'import-requests/reviews/a.json'])
@pytest.mark.parametrize('mode', ['matching', 'same-size-different', 'length-different', 'stop-in-read', 'stop-before-decode'])
def test_record_parse_bound_to_exact_manifest_bytes_and_live_stop(monkeypatch, tmp_path, name, mode):
    from hashlib import sha256
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    original = b'{"value":"old"}\n'
    replacement = {'same-size-different': b'{"value":"new"}\n',
                   'length-different': b'{"value":"longer"}\n'}.get(mode, original)
    path.write_bytes(replacement)
    entry = {'filename': name, 'size_bytes': len(original), 'sha256': sha256(original).hexdigest()}
    read = pending._read
    decoded = []
    stopping = False

    def stop():
        return stopping

    def observed_read(path, maximum, *, cancelled):
        nonlocal stopping
        assert cancelled is stop
        if mode == 'stop-in-read':
            stopping = True
        raw = read(path, maximum, cancelled=cancelled)
        if mode == 'stop-before-decode':
            stopping = True
        return raw

    decode = pending._decode
    def observed_decode(raw):
        decoded.append(raw)
        return decode(raw)

    monkeypatch.setattr(pending, '_read', observed_read)
    monkeypatch.setattr(pending, '_decode', observed_decode)
    monkeypatch.setattr(pending, '_request', lambda *args: None)
    monkeypatch.setattr(pending, '_batch', lambda *args: None)
    if mode == 'matching':
        result = pending._records(tmp_path, str(tmp_path), None, [name], cancelled=stop, expected_files={name: entry})
        assert sum(len(items) for items in result) == 1
        assert decoded == [original]
    else:
        expected = InterruptedError if mode.startswith('stop') else ValueError
        with pytest.raises(expected, match='cancelled' if mode.startswith('stop') else 'checksum mismatch'):
            pending._records(tmp_path, str(tmp_path), None, [name], cancelled=stop, expected_files={name: entry})
        assert not decoded
    assert path.read_bytes() == replacement
