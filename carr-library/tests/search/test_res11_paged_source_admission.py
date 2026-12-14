"""Paged retrieval must bound native source values and preserve primary failures."""
from contextlib import closing
from hashlib import sha256
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.search import pagination as pag


ASSET = 'a' * 64
SELECTED = "SELECT 'ed' AS id, 'W' AS workspace, :asset AS asset, 'work' AS work"


@pytest.fixture
def db():
    with closing(sqlite3.connect(':memory:')) as connection:
        connection.execute('CREATE TABLE page(id,revision,raw)')
        connection.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,'
                           'ordinal,physical,printed,verified,raw,digest)')
        yield connection


def insert(db, raw, digest):
    db.execute('INSERT INTO page VALUES(1,?,?)', ('rev', raw))
    db.execute('INSERT INTO active_page VALUES(1,?,?,?,?,1,1,NULL,0,?,?)',
               ('W', 'ed', 'rev', ASSET, raw, digest))


def metadata(db):
    with closing(pag._metadata_rows(db, SELECTED, {'asset': ASSET}, None, 1)) as rows:
        return rows.fetchone()


@pytest.mark.parametrize('bad', ['a\x00b', 'a\x00' + 'x' * 100_000, b'a', 1, None],
                         ids=['nul', 'long-nul', 'blob', 'integer', 'null'])
def test_bad_native_value_has_no_admitted_length(db, bad):
    insert(db, bad, 'b' * 64)
    assert metadata(db)[9] is None


@pytest.mark.parametrize('bad', ['a\x00b', 'a\x00' + 'x' * 100_000, b'a', 1, 'ab', ''],
                         ids=['nul', 'long-nul', 'blob', 'integer', 'longer', 'empty'])
def test_invalid_read_value_is_filtered_before_python_materialization(db, bad):
    insert(db, bad, sha256(b'a').hexdigest())
    # Model stale or corrupt raw metadata independently of the SQL length guard.
    row = (1, 'W', 'ed', 'rev', ASSET, 1, 1, None, 0, 1,
           sha256(b'a').hexdigest(), 'work')
    seen = []

    def observe(cursor, result):
        seen.append(result)
        return result

    db.row_factory = observe
    with pytest.raises(ValueError, match='Invalid source text'):
        pag._read_source(db, row, 'W', lambda: None)
    # A SQLite NULL may be copied, but the rejected source value must not be.
    assert seen == [(None,)]


@pytest.mark.parametrize('raw', ['a', 'Їжак🙂', 'Cafe\u0301', '', 'A\r\nB', "п'ять"])
def test_valid_unicode_read_keeps_exact_codepoints_and_digest(db, raw):
    digest = sha256(raw.encode('utf-8')).hexdigest()
    insert(db, raw, digest)
    row = metadata(db)
    assert row[9] == len(raw)
    result, anchor, work = pag._read_source(db, row, 'W', lambda: None)
    assert result == raw and anchor['raw_text_sha256'] == digest
    assert anchor['edition_id'] == 'ed' and work == 'work'


class FaultyClose:
    def __init__(self, cursor, error):
        self.cursor = cursor
        self.error = error

    def __iter__(self):
        return iter(self.cursor)

    def close(self):
        self.cursor.close()
        raise self.error


def run_cursor_case(monkeypatch, db, phase, primary, cleanup):
    # The native cursor is actually closed before the controlled cleanup fault.
    if phase == 'snapshot':
        cursor = db.execute("SELECT 'ed',1,2,3,4,5,6,7,8,NULL,10,11,12,13")
    else:
        cursor = db.execute('SELECT 1 WHERE ?', (int(primary is not None),))
    rows = FaultyClose(cursor, cleanup)

    def check():
        if primary is not None:
            raise primary

    if phase == 'snapshot':
        runner = lambda: pag._scope_snapshot(
            SimpleNamespace(execute=lambda *args: rows), '', {'scope': 'W'}, check)
    else:
        monkeypatch.setattr(pag, 'Catalog', lambda *args: None)
        monkeypatch.setattr(pag, '_selection', lambda *args, **kwargs: (None, '', {}))
        monkeypatch.setattr(pag, '_scope_snapshot', lambda *args: ('b' * 64, 1))
        monkeypatch.setattr(pag, '_metadata_rows', lambda *args: rows)
        runner = lambda: pag.candidates(db, 'W', 'railway', binding='a' * 64,
                                        budget=SimpleNamespace(check=check))
    expected = primary if primary is not None else cleanup
    with pytest.raises(type(expected)) as caught:
        runner()
    assert caught.value is expected
    if primary is not None:
        assert 'cleanup failure' in ' '.join(getattr(primary, '__notes__', []))
    with pytest.raises(sqlite3.ProgrammingError):
        cursor.fetchone()
    assert db.execute('SELECT 1').fetchone() == (1,)


@pytest.mark.parametrize('phase', ['snapshot', 'candidates'])
@pytest.mark.parametrize('error', [RuntimeError, TimeoutError, KeyboardInterrupt, SystemExit])
def test_primary_cursor_failure_survives_cleanup(monkeypatch, db, phase, error):
    run_cursor_case(monkeypatch, db, phase, error('primary'), OSError('cleanup'))


@pytest.mark.parametrize('phase', ['snapshot', 'candidates'])
def test_standalone_cursor_cleanup_failure_remains_visible(monkeypatch, db, phase):
    run_cursor_case(monkeypatch, db, phase, None, OSError('cleanup'))



def test_paged_fixture_ids_fit_native_environment(request):
    # Windows os.environ rejects values above 32767 characters. Keep the
    # actual oversized source fixtures; constrain only their pytest node IDs.
    items = [item for item in request.session.items
             if item.path == request.node.path]
    assert items
    assert all(len(item.nodeid.encode('utf-16-le')) // 2 < 1024 for item in items)


@pytest.mark.parametrize('case', ['ordinary', 'fetch-primary', 'close-primary',
                                  'invalid-primary', 'stop-fetch', 'stop-close'])
def test_paged_source_read_settlement(db, case):
    raw = 'Їжак🙂'
    digest = sha256(raw.encode('utf-8')).hexdigest()
    insert(db, '' if case in ('invalid-primary', 'stop-fetch') else raw, digest)
    row = (1, 'W', 'ed', 'rev', ASSET, 1, 1, None, 0, len(raw), digest, 'work')
    stopped = False
    primary = RuntimeError('primary read')
    cleanup = OSError('cleanup')
    stop = InterruptedError('Stop')
    cursor = None
    closes = 0

    class ReadCursor:
        def fetchone(self):
            nonlocal stopped
            if case == 'fetch-primary':
                raise primary
            value = cursor.fetchone()
            if case == 'stop-fetch':
                stopped = True
            return value

        def close(self):
            nonlocal closes, stopped
            closes += 1
            cursor.close()
            if case == 'stop-close':
                stopped = True
            if case in ('fetch-primary', 'close-primary', 'invalid-primary'):
                raise cleanup

    def execute(*args):
        nonlocal cursor
        cursor = db.execute(*args)
        return ReadCursor()

    def check():
        if stopped:
            raise stop

    def run():
        return pag._read_source(SimpleNamespace(execute=execute), row, 'W', check)

    before = tuple(db.iterdump())
    if case == 'ordinary':
        assert run()[0] == raw
    elif case == 'invalid-primary':
        with pytest.raises(ValueError, match='Invalid source text') as caught:
            run()
        assert 'cleanup failure' in ' '.join(getattr(caught.value, '__notes__', []))
    else:
        expected = {'fetch-primary': primary, 'close-primary': cleanup,
                    'stop-fetch': stop, 'stop-close': stop}[case]
        with pytest.raises(type(expected)) as caught:
            run()
        assert caught.value is expected
        if case == 'fetch-primary':
            assert 'cleanup failure' in ' '.join(getattr(primary, '__notes__', []))
    assert closes == 1
    with pytest.raises(sqlite3.ProgrammingError):
        cursor.fetchone()
    assert tuple(db.iterdump()) == before
    # Ordinary retry, using the same database connection and exact text.
    if case in ('invalid-primary', 'stop-fetch'):
        db.execute('UPDATE page SET raw=? WHERE id=1', (raw,))
    assert pag._read_source(db, row, 'W', lambda: None)[0] == raw
