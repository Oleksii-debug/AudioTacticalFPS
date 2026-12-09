"""Exercise the maximum batch and a lost acknowledgement on the production catalog DDL."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import os
import sqlite3
import subprocess
import sys

import pytest
from carr_library.catalog.membership import Catalog
from carr_library.catalog.registration import Registration, register_batch
from carr_library.storage.revisions import CATALOG_V2


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    return db


def records():
    return tuple(Registration(
        f'work-{i}', f'edition-{i}',
        dict(sha256=sha256(f'Ґанок {i}'.encode()).hexdigest(),
             mime='text/plain', size=len(f'Ґанок {i}'.encode())),
        title=f'Назва {i}', authors=('Автор',), language='uk',
        collections=('one', 'two')) for i in range(5000))


def counts(db):
    return tuple(db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                 for table in ('catalog_work', 'catalog_edition', 'catalog_asset',
                               'catalog_membership', 'catalog_author'))


def test_maximum_batch_replays_after_commit_without_acknowledgement(tmp_path):
    path = tmp_path / 'Бібліотека-ґ-ž.sqlite'
    with closing(connect(path)) as db:
        db.executescript(CATALOG_V2)
        db.execute("INSERT INTO workspace VALUES('a'),('b')")
        db.execute('BEGIN IMMEDIATE')
        for scope in ('a', 'b'):
            catalog = Catalog(db, scope)
            catalog.create_collection('one', 'Перша')
            catalog.create_collection('two', 'Druhá')
        db.commit()
    child = '''import os, runpy, sys
ns = runpy.run_path(sys.argv[1])
db = ns['connect'](sys.argv[2])
db.execute('BEGIN IMMEDIATE')
ns['register_batch'](ns['Catalog'](db, 'a'), ns['records']())
db.commit()
os._exit(73)
'''
    result = subprocess.run([sys.executable, '-B', '-c', child, __file__, str(path)],
                            timeout=120, check=False)
    assert result.returncode == 73
    batch = records()
    with closing(connect(path)) as db:
        assert counts(db) == (5000, 5000, 5000, 10000, 5000)
        a, b = Catalog(db, 'a'), Catalog(db, 'b')
        db.execute('BEGIN IMMEDIATE')
        register_batch(a, batch)
        assert counts(db) == (5000, 5000, 5000, 10000, 5000)
        register_batch(b, batch)
        assert counts(db) == (10000, 10000, 5000, 20000, 10000)
        db.commit()
        for catalog in (a, b):
            assert len(catalog.editions('one')) == len(catalog.editions('two')) == 5000
        expected = counts(db)
        db.execute('BEGIN IMMEDIATE')
        with pytest.raises(ValueError, match='invalid batch'):
            register_batch(a, batch + batch[:1])
        fresh = replace(batch[0], work='fresh', edition_id='fresh')
        bad = replace(batch[-1], manifest={'sha256': batch[-1].manifest['sha256']})
        with pytest.raises(ValueError, match='invalid asset manifest'):
            register_batch(a, (fresh,) + batch[1:-1] + (bad,))
        assert db.in_transaction
        assert counts(db) == expected
        db.commit()
    with closing(connect(path)) as db:
        assert counts(db) == expected
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
