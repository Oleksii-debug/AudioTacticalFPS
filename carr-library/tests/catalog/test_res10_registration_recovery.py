"""Exercise the existing catalog transaction against real on-disk SQLite."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
import sqlite3
import subprocess
import sys

import pytest
from carr_library.catalog.membership import Catalog
from carr_library.catalog.registration import Registration, register_batch

SCHEMA = Path(__file__).with_name('catalog_membership_candidate.sql').read_text()


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    return db


def manifest(data=b'synthetic'):
    return dict(sha256=sha256(data).hexdigest(), mime='text/plain', size=len(data))


def init(path):
    db = connect(path)
    db.executescript('CREATE TABLE workspace(id TEXT PRIMARY KEY);' + SCHEMA)
    db.execute("INSERT INTO workspace VALUES('a'),('b')")
    db.execute('BEGIN IMMEDIATE')
    for scope in ('a', 'b'):
        c = Catalog(db, scope)
        c.create_collection('one', 'Перша')
        c.create_collection('two', 'Druhá')
    db.commit()
    return db


@pytest.fixture
def db(tmp_path):
    con = init(tmp_path / 'Бібліотека.sqlite')
    con.execute('BEGIN IMMEDIATE')
    yield con
    con.close()


BAD_MANIFESTS = [None, [], {}, {'sha256': 'x'},
    {**manifest(), 'size': 2**63}, {**manifest(), 'size': -1},
    {**manifest(), 'size': True}, {**manifest(), 'size': 1.0},
    {**manifest(), 'mime': None}, {**manifest(), 'mime': ''},
    {**manifest(), 'mime': 'x\x00y'}, {**manifest(), 'mime': 'x\ud800'},
    {**manifest(), 'sha256': 'A'*64}]


@pytest.mark.parametrize('bad', BAD_MANIFESTS)
@pytest.mark.parametrize('route', ['direct', 'batch'])
def test_invalid_manifest_is_value_error_and_atomic(db, bad, route):
    c = Catalog(db, 'a')
    c.add_work('w', 'Title')
    if route == 'direct':
        call = lambda: c.add_edition('e', 'w', bad)
    else:
        call = lambda: register_batch(c, (Registration('good', 'good', manifest()),
                                          Registration('bad', 'bad', bad)))
    with pytest.raises(ValueError):
        call()
    assert db.in_transaction
    db.commit()
    assert db.execute('SELECT id FROM catalog_work').fetchall() == [('w',)]
    for table in ('catalog_asset', 'catalog_edition', 'catalog_membership'):
        assert db.execute('SELECT count(*) FROM '+table).fetchone() == (0,)


def records(start, stop):
    return tuple(Registration(f'work-{i:04}', f'edition-{i:04}',
        manifest(f'Матеріал {i % 500} č š ї є'.encode()),
        title=f'Назва {i}', authors=('Автор', 'Autor'), language='uk',
        edition='2' if i % 2 else '1', collections=('one', 'two'))
        for i in range(start, stop))


def counts(db):
    return tuple(db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in (
        'catalog_work', 'catalog_edition', 'catalog_asset', 'catalog_membership', 'catalog_author'))


def test_large_batch_recovery_and_retry(tmp_path):
    path = tmp_path / 'Нова бібліотека.sqlite'
    db = init(path)
    try:
        for scope in ('a', 'b'):
            db.execute('BEGIN IMMEDIATE')
            register_batch(Catalog(db, scope), records(0, 1000))
            db.commit()
        assert counts(db) == (2000, 2000, 500, 4000, 4000)
        # A separate process exits abruptly after staging 1000 editions but before commit.
        child = '''import os, runpy, sys
ns=runpy.run_path(sys.argv[1]); db=ns['connect'](sys.argv[2]); db.execute('BEGIN IMMEDIATE')
ns['register_batch'](ns['Catalog'](db,'a'), ns['records'](1000,2000)); os._exit(73)
'''
        result = subprocess.run([sys.executable, '-c', child, __file__, str(path)], timeout=30)
        assert result.returncode == 73
        assert counts(db) == (2000, 2000, 500, 4000, 4000)
        db.close()
        db = connect(path)
        db.execute('BEGIN IMMEDIATE')
        register_batch(Catalog(db, 'a'), records(1000, 2000))
        db.commit()
        assert counts(db) == (3000, 3000, 500, 6000, 6000)
        db.execute('BEGIN IMMEDIATE')
        register_batch(Catalog(db, 'a'), records(0, 2000))
        register_batch(Catalog(db, 'b'), records(0, 1000))
        db.commit()
        assert counts(db) == (3000, 3000, 500, 6000, 6000)
        for scope, expected in [('a', 2000), ('b', 1000)]:
            c = Catalog(db, scope)
            assert len(c.editions('one')) == len(c.editions('two')) == expected
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    finally:
        db.close()


def test_late_conflict_does_not_leave_work_or_membership(db):
    c = Catalog(db, 'a')
    initial = records(0, 100)
    register_batch(c, initial)
    baseline = counts(db)
    conflicting = replace(initial[0], title='Changed without approval')
    with pytest.raises(ValueError, match='work identity conflict'):
        register_batch(c, records(100, 200) + (conflicting,))
    assert counts(db) == baseline
    db.commit()
    assert counts(db) == baseline


def test_exact_sqlite_integer_limit_remains_supported(db):
    c = Catalog(db, 'a')
    r = Registration('w', 'e', {**manifest(), 'size': 2**63-1})
    register_batch(c, (r,))
    register_batch(c, (r,))
    assert db.execute('SELECT size FROM catalog_asset').fetchone() == (2**63-1,)


def test_mapping_and_extra_manifest_fields_remain_compatible(db):
    c = Catalog(db, 'a')
    r = Registration('w', 'e', MappingProxyType({**manifest(), 'extra': 'ignored'}))
    register_batch(c, (r,))
    register_batch(c, (r,))
    assert counts(db) == (1, 1, 1, 0, 0)


def test_invalid_retry_cannot_add_membership(db):
    c = Catalog(db, 'a')
    r = Registration('w', 'e', manifest(), collections=('one',))
    register_batch(c, (r,))
    bad = replace(r, manifest={'sha256': r.manifest['sha256']}, collections=('two',))
    with pytest.raises(ValueError):
        register_batch(c, (bad,))
    assert len(c.editions('one')) == 1 and c.editions('two') == ()


@pytest.mark.parametrize('route,savepoint', [
    ('work', 'catalog_register_work'),
    ('edition', 'catalog_register_edition'),
    ('batch', 'catalog_register_batch'),
    ('batch', 'catalog_register_work'),
    ('batch', 'catalog_register_edition'),
])
def test_refused_savepoint_release_rolls_back_only_owned_rows(tmp_path, route, savepoint):
    path = tmp_path / 'Бібліотека release.sqlite'
    db = init(path)
    r = Registration('w', 'e', manifest(), title='Назва', authors=('Автор',),
                     collections=('one',))
    try:
        db.execute('BEGIN IMMEDIATE')
        c = Catalog(db, 'a')
        c.add_work('retained', 'Existing outer transaction')
        if route == 'edition':
            c.add_work(r.work, r.title, r.authors)
        before = counts(db)
        call = {'work': lambda: c.add_work(r.work, r.title, r.authors),
                'edition': lambda: c.add_edition(r.edition_id, r.work, r.manifest),
                'batch': lambda: register_batch(c, (r,))}[route]
        refused = []

        def authorize(action, operation, name, database, trigger):
            if (action == sqlite3.SQLITE_SAVEPOINT and operation == 'RELEASE'
                    and name == savepoint and not refused):
                refused.append(name)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        db.set_authorizer(authorize)
        try:
            with pytest.raises(sqlite3.DatabaseError, match='not authorized'):
                call()
        finally:
            db.set_authorizer(None)
        assert refused == [savepoint]
        assert db.in_transaction
        assert counts(db) == before
        # A caught service error must not silently commit any rejected records.
        db.commit()
        db.close()
        db = connect(path)
        assert counts(db) == before
        assert db.execute('SELECT title FROM catalog_work WHERE id=?',
                          ('retained',)).fetchone() == ('Existing outer transaction',)
        db.execute('BEGIN IMMEDIATE')
        c = Catalog(db, 'a')
        register_batch(c, (r,))
        register_batch(c, (r,))
        db.commit()
        assert counts(db) == (2, 1, 1, 1, 1)
        assert c.editions('one')[0][0:2] == ('e', 'w')
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    finally:
        db.close()
