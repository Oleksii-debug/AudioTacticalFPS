"""Read-only catalog export/preview on a synthetic, multi-workspace SQLite fixture."""
from contextlib import closing
import hashlib
import json
import sqlite3

import pytest

from carr_library.catalog.bibliography import export_bibliography
from carr_library.catalog.reference_exchange import preview_references
from carr_library.catalog._rispy_parser import RisParser

FIELDS = ('titles', 'authors', 'languages', 'editions', 'volumes')


def values(hint):
    return tuple(getattr(hint, field) for field in FIELDS)


@pytest.fixture
def catalogue(tmp_path):
    # This fixture supplies the read-view schema, not a production migration.
    path = tmp_path / 'Бібліотеки.db'
    expected = {}
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript('''
            CREATE TABLE workspace(id TEXT PRIMARY KEY);
            CREATE TABLE catalog_work(workspace TEXT,id TEXT,title TEXT,PRIMARY KEY(workspace,id));
            CREATE TABLE catalog_author(workspace TEXT,work TEXT,position INTEGER,name TEXT,
                PRIMARY KEY(workspace,work,position));
            CREATE TABLE catalog_edition(workspace TEXT,id TEXT,work TEXT,asset TEXT,
                language TEXT,edition TEXT,volume TEXT,PRIMARY KEY(workspace,id));
            CREATE TABLE catalog_collection(workspace TEXT,id TEXT,name TEXT,archived INTEGER,
                PRIMARY KEY(workspace,id));
            CREATE TABLE catalog_membership(workspace TEXT,edition TEXT,collection TEXT,
                PRIMARY KEY(workspace,edition,collection));
            CREATE TABLE private_source(raw TEXT);
            INSERT INTO private_source VALUES('PRIVATE ORIGINAL SYNTHETIC TEXT');
        ''')
        for workspace, count in (('a', 1005), ('b', 17)):
            db.execute('INSERT INTO workspace VALUES(?)', (workspace,))
            db.execute('INSERT INTO catalog_collection VALUES(?,?,?,0)', (workspace,'same','Selection'))
            db.execute('INSERT INTO catalog_collection VALUES(?,?,?,1)', (workspace,'old','Archived'))
            all_rows, subset = [], []
            for i in range(count):
                edition_id = f'e{i:04d}'
                work_id = f'w{i:04d}'
                title = (None if i == 0 else ('Історія — Žilina 東京' if workspace == 'a' else 'PRIVATE OTHER SCOPE'))
                authors = () if i == 0 else ('Олена Коваль', 'Müller, J.', 'Олена Коваль')
                language = None if i == 0 else ('uk','en','sk','ja')[i%4]
                edition = None if i == 0 else str(i)
                volume = None if i == 0 else ('IV','V')[i%2]
                db.execute('INSERT INTO catalog_work VALUES(?,?,?)', (workspace, work_id, title))
                db.executemany('INSERT INTO catalog_author VALUES(?,?,?,?)',
                               [(workspace,work_id,j,name) for j,name in enumerate(authors)])
                db.execute('INSERT INTO catalog_edition VALUES(?,?,?,?,?,?,?)',
                           (workspace,edition_id,work_id,'a'*64,language,edition,volume))
                row = ((title,) if title else (), authors, (language,) if language else (),
                       (edition,) if edition else (), (volume,) if volume else ())
                all_rows.append(row)
                if i%2 == 0:
                    db.execute('INSERT INTO catalog_membership VALUES(?,?,?)',(workspace,edition_id,'same'))
                    subset.append(row)
            expected[workspace,None] = tuple(all_rows)
            expected[workspace,'same'] = tuple(subset)
    original = hashlib.sha256(path.read_bytes()).hexdigest()
    db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, isolation_level=None)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        yield db, expected
        assert db.total_changes == 0 and db.in_transaction
    finally:
        db.close()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == original


@pytest.mark.parametrize('format', ['ris','csl-json'])
@pytest.mark.parametrize('workspace,collection',[('a',None),('a','same'),('b','same')])
def test_scoped_metadata_roundtrip(catalogue, format, workspace, collection):
    db, expected = catalogue
    allowed = {'workspace','catalog_work','catalog_author','catalog_edition',
               'catalog_collection','catalog_membership'}
    reads = set()
    def authorize(action, first, second, database, trigger):
        if action == sqlite3.SQLITE_READ:
            reads.add(first)
            if first not in allowed:
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    db.set_authorizer(authorize)
    out = export_bibliography(db,workspace,collection=collection,format=format)
    data = out.encode('utf-8')
    hints = preview_references(data,format=format)
    assert tuple(values(hint) for hint in hints) == expected[workspace,collection]
    assert [hint.record_number for hint in hints] == list(range(1,len(hints)+1))
    digest = hashlib.sha256(data).hexdigest()
    assert all(not h.metadata_verified and h.batch_sha256 == digest for h in hints)
    assert export_bibliography(db,workspace,collection=collection,format=format) == out
    assert 'PRIVATE ORIGINAL SYNTHETIC TEXT' not in out and reads <= allowed
    if workspace == 'a':
        assert 'PRIVATE OTHER SCOPE' not in out


def test_distinct_edition_and_workspace_ids_agree_across_formats(catalogue):
    db,_ = catalogue
    def ids(workspace, collection=None):
        ris = export_bibliography(db,workspace,collection=collection,format='ris')
        csl = json.loads(export_bibliography(db,workspace,collection=collection,format='csl-json'))
        r = [row['id'] for row in RisParser().parse(ris)]
        j = [row['id'] for row in csl]
        assert r == j and len(set(j)) == len(j)
        return j
    full = ids('a')
    assert ids('a','same') == full[::2]
    assert set(ids('b')).isdisjoint(full)


@pytest.mark.parametrize('format', ['ris','csl-json'])
def test_cancel_mid_export_and_retry(catalogue,format):
    db,expected = catalogue
    calls = 0
    def cancel():
        nonlocal calls
        calls += 1
        return calls >= 150
    with pytest.raises(TimeoutError):
        export_bibliography(db,'a',format=format,cancelled=cancel)
    assert calls == 150
    data = export_bibliography(db,'a',format=format).encode()
    assert tuple(map(values,preview_references(data,format=format))) == expected['a',None]


@pytest.mark.parametrize('format', ['ris','csl-json'])
def test_archived_collection_rejected(catalogue,format):
    db,_ = catalogue
    with pytest.raises(ValueError,match='unknown or archived'):
        export_bibliography(db,'a',collection='old',format=format)
