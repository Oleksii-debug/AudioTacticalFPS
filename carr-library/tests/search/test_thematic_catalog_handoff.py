"""Cross-PR candidate tests. Requires real PR53 catalog and PR21 storage.

A standalone PR25 checkout cannot satisfy this integration suite; skips are
not an acceptance result. Assemble the pinned candidate files before running.
"""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search.thematic import search_active, search_catalog


@pytest.fixture
def library(tmp_path):
    catalog = pytest.importorskip('carr_library.catalog.membership')
    revisions = pytest.importorskip('carr_library.storage.revisions')
    storage = revisions.Storage(tmp_path / 'library.db', schema_version=2)
    db = storage.db
    try:
        with storage.transaction():
            for ws in ('A', 'B'):
                db.execute('INSERT INTO workspace VALUES (?)', (ws,))
                c = catalog.Catalog(db, ws)
                c.add_work('work', 'Same title', ('Author ' + ws,))
                c.add_edition('e', 'work', {'sha256': ws.lower()*64, 'mime': 'text/plain', 'size': 5})
                c.create_collection('c', 'First')
                c.create_collection('d', 'Second')
                c.assign('c', 'e')
                c.assign('d', 'e')
            c = catalog.Catalog(db, 'A')
            c.add_work('other', 'Same title', ('Third author',))
            c.add_edition('other', 'other', {'sha256': 'c'*64, 'mime': 'text/plain', 'size': 5})
            c.create_collection('empty', 'Empty')
        storage.publish_revision('A', 'e', 'r1', 'a'*64, 'cfg', [revisions.Page('Railway old.')])
        storage.publish_revision('A', 'e', 'r2', 'a'*64, 'cfg', [revisions.Page('Railway Cafe\u0301. Залізниця.')])
        storage.publish_revision('B', 'e', 'rB', 'b'*64, 'cfg', [revisions.Page('Railway '*100)])
        storage.publish_revision('A', 'other', 'rOther', 'c'*64, 'cfg', [revisions.Page('Railway other.', 1)])
        yield storage, catalog.Catalog, revisions.Page
    finally:
        storage.close()


def test_collection_scope_and_exact_revision(library):
    storage, _, _ = library
    db = storage.db
    with storage.transaction():
        hit, = search_catalog(db, 'A', 'railway', collection='c')
        assert hit['workspace_id'] == 'A' and hit['revision_id'] == 'r2'
        assert hit['asset_sha256'] == 'a'*64 and hit['segment_index'] == 1
        assert hit['physical_index'] is None and hit['printed_label'] is None
        assert hit['raw_quote'] == 'Railway Cafe\u0301. Залізниця.'
        assert hit['raw_text_sha256'] == sha256(hit['raw_quote'].encode()).hexdigest()
        assert search_catalog(db, 'A', 'railway', collection='d') == [hit]
        assert search_catalog(db, 'A', 'railway', collection='empty') == []
        assert {h['edition_id'] for h in search_catalog(db, 'A', 'railway')} == {'e', 'other'}
        assert search_catalog(db, 'B', 'railway', collection='c')[0]['revision_id'] == 'rB'


def test_membership_remove_and_archive(library):
    storage, Catalog, _ = library
    db = storage.db
    with storage.transaction():
        c = Catalog(db, 'A')
        assert c.remove('c', 'e')
        assert search_catalog(db, 'A', 'railway', collection='c') == []
        assert search_catalog(db, 'A', 'railway', collection='d')
        c.archive('d')
        with pytest.raises(ValueError, match='archived'):
            search_catalog(db, 'A', 'railway', collection='d')
        assert db.in_transaction
    assert storage.get_page('A', 'r2', 1) is not None


def test_asset_mismatch_fails_even_for_nonmatching_text(library):
    storage, _, Page = library
    db = storage.db
    # Canonical V2 now rejects this mismatch before it can enter the index.
    # Preserve the regression at the stronger shared-storage publication boundary.
    with pytest.raises(sqlite3.IntegrityError, match='FOREIGN KEY'):
        storage.publish_revision('A', 'e', 'wrong', 'f'*64, 'cfg', [Page('Unrelated topic.')])
    assert storage.get_page('A', 'wrong', 1) is None
    with storage.transaction():
        assert search_active(db, 'A', {'e': 'work'}, 'unrelated') == []
        assert search_catalog(db, 'A', 'unrelated', collection='c') == []
        hit, = search_catalog(db, 'A', 'railway', collection='c')
        assert hit['asset_sha256'] == 'a'*64 and hit['revision_id'] == 'r2'


def test_snapshot_and_cancellation(library):
    storage, Catalog, _ = library
    db = storage.db
    with pytest.raises(ValueError, match='snapshot'):
        search_catalog(db, 'A', 'railway')
    db.execute('BEGIN')
    try:
        Catalog(db, 'A').remove('c', 'e')
        assert search_catalog(db, 'A', 'railway', collection='c') == []
        with pytest.raises(TimeoutError):
            search_catalog(db, 'A', 'railway', cancelled=lambda: True)
        assert db.in_transaction
    finally:
        db.rollback()
    with storage.transaction():
        assert search_catalog(db, 'A', 'railway', collection='c')
        with pytest.raises(ValueError, match='unknown workspace'):
            search_catalog(db, 'missing', 'railway')
        with pytest.raises(ValueError, match='unknown or archived collection'):
            search_catalog(db, 'A', 'railway', collection='missing')


@pytest.mark.parametrize('count', [0, 1, 499, 500, 501, 502, 800])
def test_catalog_scope_transfer_bounded_before_materialization(library, count):
    storage, Catalog, _ = library
    db = storage.db
    with storage.transaction():
        catalog = Catalog(db, 'A')
        catalog.create_collection('bounded', 'Bounded source scope')
        for i in reversed(range(count)):
            edition = f'bounded-{i:04d}'
            catalog.add_edition(edition, 'work', {'sha256': 'a'*64, 'mime': 'text/plain', 'size': 5})
            catalog.assign('bounded', edition)
        observed = []
        previous = db.row_factory

        def observe(cursor, row):
            if tuple(col[0] for col in cursor.description) == (
                    'id', 'work', 'asset', 'title', 'language', 'edition', 'volume'):
                observed.append(row[0])
            return previous(cursor, row) if previous is not None else row

        db.row_factory = observe
        try:
            if count > 500:
                with pytest.raises(ValueError, match='edition budget'):
                    search_catalog(db, 'A', 'railway', collection='bounded')
            else:
                assert search_catalog(db, 'A', 'railway', collection='bounded') == []
        finally:
            db.row_factory = previous
        assert observed == [f'bounded-{i:04d}' for i in range(min(count, 501))]
        assert db.in_transaction
        assert len(catalog.editions('bounded')) == count


@pytest.mark.parametrize('limit', [1, 2, 20, 2**63 - 1])
def test_catalog_optional_limit_preserves_order_and_scope(library, limit):
    storage, Catalog, _ = library
    with storage.transaction():
        for scope in (None, 'c', 'd', 'empty'):
            catalog = Catalog(storage.db, 'A')
            assert catalog.editions(scope, limit=limit) == catalog.editions(scope)[:limit]
        foreign = Catalog(storage.db, 'B')
        assert foreign.editions('c', limit=limit) == foreign.editions('c')[:limit]


@pytest.mark.parametrize('bad', [False, True, 0, -1, 1.0, 2**63, '1', float('inf')],
                         ids=['false', 'true', 'zero', 'negative', 'float', 'overflow', 'str', 'inf'])
def test_catalog_limit_refused_before_sql(library, bad):
    storage, Catalog, _ = library
    with storage.transaction():
        catalog = Catalog(storage.db, 'A')
        statements = []
        storage.db.set_trace_callback(statements.append)
        try:
            with pytest.raises(ValueError, match='edition limit'):
                catalog.editions('c', limit=bad)
        finally:
            storage.db.set_trace_callback(None)
        assert not statements


@pytest.mark.parametrize('bad', [' ', '\t', '\x00', '\ud800'],
                         ids=['space', 'tab', 'nul', 'surrogate'])
def test_catalog_workspace_invalid_before_sql(library, bad):
    storage, _, _ = library
    with storage.transaction():
        statements = []
        storage.db.set_trace_callback(statements.append)
        try:
            with pytest.raises(ValueError, match='read snapshot'):
                search_catalog(storage.db, bad, 'railway')
        finally:
            storage.db.set_trace_callback(None)
        assert not statements
        assert storage.db.in_transaction


@pytest.mark.parametrize('field', [0, 1], ids=['edition', 'work'])
def test_catalog_invalid_source_row_refused_before_active_query(library, monkeypatch, field):
    storage, Catalog, _ = library
    with storage.transaction():
        row = ['e', 'work', 'a'*64, 'title', 'uk', None, None]
        row[field] = ' '
        monkeypatch.setattr(Catalog, 'editions', lambda self, collection=None, **kw: (tuple(row),))
        statements = []
        storage.db.set_trace_callback(statements.append)
        try:
            with pytest.raises(ValueError, match='catalog edition identity'):
                search_catalog(storage.db, 'A', 'railway')
        finally:
            storage.db.set_trace_callback(None)
        assert not any('FROM active a' in sql for sql in statements)
        assert storage.db.in_transaction
