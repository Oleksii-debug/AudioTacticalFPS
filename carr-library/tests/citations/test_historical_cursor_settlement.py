import hashlib
import sqlite3

import pytest
from carr_library.citations.anchors import Identity, Locator, Metadata, digest, make_anchor, resolve_span
from carr_library.citations.historical import historical_loader


class _RetainedHistoricalCursor(sqlite3.Cursor):
    def fetchone(self):
        value = super().fetchone()
        if self.connection.fail_read == self.kind:
            raise self.connection.read_error
        return value

    def fetchmany(self, size=None):
        value = super().fetchmany(size)
        if self.connection.fail_read == self.kind:
            raise self.connection.read_error
        return value

    def close(self):
        self.close_calls += 1
        super().close()
        if self.connection.fail_close == self.kind:
            raise self.connection.close_error


class _RetainedHistoricalConnection(sqlite3.Connection):
    def execute(self, sql, parameters=()):
        kind = ('pragma' if sql.startswith('PRAGMA read_uncommitted') else
                'source' if 'FROM revision r JOIN sealed' in sql else None)
        if kind is None:
            return super().execute(sql, parameters)
        cursor = self.cursor(factory=_RetainedHistoricalCursor)
        cursor.kind, cursor.close_calls = kind, 0
        self.retained.append(cursor)
        return cursor.execute(sql, parameters)


@pytest.mark.parametrize('kind,mode', [
    (None, 'success'), ('pragma', 'read'), ('source', 'read'),
    ('pragma', 'close'), ('source', 'close'),
    ('pragma', 'both'), ('source', 'both'),
])
def test_historical_read_settles_retained_cursors(tmp_path, kind, mode):
    path = tmp_path / 'Цитати.sqlite'
    text = 'Історичний текст — точна цитата.'
    identity = Identity('workspace', 'edition', 'a' * 64, 'old')
    locator = Locator('physical_page', 7, 'iv', True)
    anchor = make_anchor(identity, locator, text, 0, len(text),
                         Metadata('Author', 'Title'), text_verified=True)
    with sqlite3.connect(path) as seed:
        seed.executescript('''
            CREATE TABLE revision(id TEXT PRIMARY KEY, workspace TEXT NOT NULL,
                edition TEXT NOT NULL, asset TEXT NOT NULL, config TEXT NOT NULL,
                UNIQUE(workspace, edition, id));
            CREATE TABLE page(id INTEGER PRIMARY KEY, revision TEXT NOT NULL REFERENCES revision(id),
                ordinal INTEGER NOT NULL CHECK(ordinal>0), physical INTEGER CHECK(physical>0),
                printed TEXT, verified INTEGER NOT NULL CHECK(verified IN (0,1)),
                raw TEXT NOT NULL, digest TEXT NOT NULL, UNIQUE(revision,ordinal),
                UNIQUE(revision,physical), CHECK(verified=0 OR (printed IS NOT NULL AND physical IS NOT NULL)));
            CREATE TABLE sealed(revision TEXT PRIMARY KEY REFERENCES revision(id));
        ''')
        for revision, raw in [('old', text), ('new', 'Нова редакція')]:
            seed.execute('INSERT INTO revision VALUES(?,?,?,?,?)',
                         (revision, 'workspace', 'edition', 'a' * 64, 'config'))
            seed.execute('INSERT INTO page(revision,ordinal,physical,printed,verified,raw,digest) VALUES(?,?,?,?,?,?,?)',
                         (revision, 1, 7, 'iv', 1, raw, digest(raw)))
            seed.execute('INSERT INTO sealed VALUES(?)', (revision,))
    seed.close()
    before = hashlib.sha256(path.read_bytes()).digest()
    db = sqlite3.connect(path, factory=_RetainedHistoricalConnection)
    db.retained = []
    db.fail_read = kind if mode in ('read', 'both') else None
    db.fail_close = kind if mode in ('close', 'both') else None
    db.read_error = InterruptedError('original read failure')
    db.close_error = OSError('cursor settlement failure')
    attested = []

    def attest(i, l, sha):
        assert all(c.close_calls == 1 for c in db.retained)
        attested.append((i, l, sha))
        return True

    try:
        db.execute('BEGIN')
        loader = historical_loader(db, 'workspace', attest)
        if mode == 'success':
            assert resolve_span((anchor,), loader) == ((anchor, text),)
        else:
            expected = db.read_error if mode in ('read', 'both') else db.close_error
            with pytest.raises(type(expected)) as exc:
                resolve_span((anchor,), loader)
            assert exc.value is expected
            assert not attested
            assert db.in_transaction
            assert all(c.close_calls == 1 for c in db.retained)
            if mode == 'both':
                assert any('cleanup' in note for note in exc.value.__notes__)
            db.fail_read = db.fail_close = None
            assert resolve_span((anchor,), loader) == ((anchor, text),)
        assert attested == [(identity, locator, digest(text))]
        for cursor in db.retained:
            assert cursor.close_calls == 1
            with pytest.raises(sqlite3.ProgrammingError):
                sqlite3.Cursor.fetchone(cursor)
        assert db.in_transaction
        db.rollback()
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    finally:
        db.close()
    assert hashlib.sha256(path.read_bytes()).digest() == before
