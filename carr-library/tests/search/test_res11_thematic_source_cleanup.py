"""Thematic source cursors retain their first error without owning the read transaction."""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.catalog.membership import Catalog
from carr_library.search import thematic as t
from carr_library.storage.revisions import Storage, Page


class ObservedCursor:
    def __init__(self, cursor, original, closed):
        self.cursor = cursor
        self.original = original
        self.closed = closed

    def __iter__(self):
        return self

    def __next__(self):
        row = next(self.cursor)
        if self.original is not None:
            raise self.original
        return row

    def close(self):
        self.cursor.close()
        self.closed.append(True)
        raise OSError('secondary source cursor close failure')


class ObservedConnection:
    def __init__(self, db, route, original):
        self.db = db
        self.route = route
        self.original = original
        self.closed = []

    def __getattr__(self, name):
        return getattr(self.db, name)

    def execute(self, sql, *args):
        cursor = self.db.execute(sql, *args)
        if self.route == 'active' and 'FROM active_page WHERE' in sql:
            return ObservedCursor(cursor, self.original, self.closed)
        if self.route == 'catalog' and 'FROM active a JOIN revision r' in sql:
            return ObservedCursor(cursor, self.original, self.closed)
        return cursor


@pytest.fixture
def library(tmp_path):
    storage = Storage(tmp_path / 'library.db', schema_version=2)
    try:
        with storage.transaction():
            storage.db.execute('INSERT INTO workspace VALUES (?)', ('A',))
            c = Catalog(storage.db, 'A')
            c.add_work('work', 'Synthetic source', ('Author',))
            c.add_edition('e', 'work', {'sha256': 'a'*64, 'mime': 'text/plain', 'size': 5})
        storage.publish_revision('A', 'e', 'r1', 'a'*64, 'cfg',
                                 [Page('Railway archive. Cafe\u0301. Київ.')])
        yield storage
    finally:
        storage.close()


def run(db, route):
    if route == 'active':
        return t.search_active(db, 'A', {'e': 'work'}, 'railway')
    return t.search_catalog(db, 'A', 'railway')


@pytest.mark.parametrize('route', ['active', 'catalog'])
@pytest.mark.parametrize('kind', [RuntimeError, KeyboardInterrupt, SystemExit,
                                  MemoryError, sqlite3.OperationalError])
def test_primary_iteration_failure_survives_cursor_close(library, route, kind):
    original = kind('original source read failure')
    with library.transaction():
        observed = ObservedConnection(library.db, route, original)
        with pytest.raises(kind) as caught:
            run(observed, route)
        assert caught.value is original
        assert observed.closed == [True]
        assert any('source cursor' in n for n in original.__notes__)
        assert library.db.in_transaction
        hit, = run(library.db, route)
        assert hit['raw_quote'] == 'Railway archive. Cafe\u0301. Київ.'
        assert hit['raw_text_sha256'] == sha256(hit['raw_quote'].encode()).hexdigest()
        assert hit['revision_id'] == 'r1'


@pytest.mark.parametrize('route', ['active', 'catalog'])
def test_close_failure_after_success_is_reported(library, route):
    with library.transaction():
        observed = ObservedConnection(library.db, route, None)
        with pytest.raises(OSError, match='secondary source cursor close failure'):
            run(observed, route)
        assert observed.closed == [True]
        assert library.db.in_transaction
        assert run(library.db, route)


def test_close_failure_after_consumer_abort_reaches_outer_owner(library, monkeypatch):
    original = RuntimeError('consumer failure')
    def fail_after_read(workspace, passages, query, **kwargs):
        next(passages)
        raise original
    with library.transaction():
        observed = ObservedConnection(library.db, 'active', None)
        monkeypatch.setattr(t, 'search', fail_after_read)
        with pytest.raises(RuntimeError) as caught:
            run(observed, 'active')
        assert caught.value is original
        assert observed.closed == [True]
        assert any('active page iterator' in n for n in original.__notes__)
        assert library.db.in_transaction
