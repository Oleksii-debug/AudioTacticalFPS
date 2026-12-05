"""Exercise both real SQLite progress handlers without a model or GUI."""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search import literal


RAW = 'Передмова. CAFE\u0301\t\nresearch. Кінець.'
QUOTE = 'CAFE\u0301\t\nresearch'
QUERY = 'café research'


def _seed(db):
    db.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,ordinal,'
               'physical,printed,verified,raw,digest)')
    for page, workspace, edition, raw in (
        ('p', 'w', 'e', RAW), ('foreign', 'other', 'e', RAW),
        ('unrelated', 'w', 'different', 'nothing relevant'),
    ):
        db.execute('INSERT INTO active_page VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                   (page, workspace, edition, 'rev', 'a' * 64, 1, 1, None, 0, raw,
                    sha256(raw.encode()).hexdigest()))
    db.commit()


@pytest.mark.parametrize('route,phase', [
    ('direct-index', 'CREATE VIRTUAL TABLE'),
    ('direct-index', 'INSERT INTO scoped'),
    ('direct-index', 'SELECT rowid FROM scoped'),
    ('file-source', 'PRAGMA foreign_keys'),
    ('file-source', 'SELECT id,workspace'),
    ('file-index', 'CREATE VIRTUAL TABLE'),
    ('file-index', 'INSERT INTO scoped'),
    ('file-index', 'SELECT rowid FROM scoped'),
])
@pytest.mark.parametrize('signal', [RuntimeError, KeyboardInterrupt, SystemExit,
                                    sqlite3.OperationalError, 'cancel'])
def test_first_native_signal_and_retry(tmp_path, monkeypatch, route, phase, signal):
    real_connect = sqlite3.connect
    source = real_connect(tmp_path / 'sources.sqlite')
    _seed(source)
    before = tuple(source.execute('SELECT * FROM active_page ORDER BY id'))
    in_target = False
    calls_after_signal = 0
    fired = False
    opened = []
    failure = None if signal == 'cancel' else signal('first native callback failure')

    def cancelled():
        nonlocal fired, calls_after_signal
        if fired:
            calls_after_signal += 1
            return True
        if in_target:
            fired = True
            if failure is not None:
                raise failure
            return True
        return False

    class Tracked(sqlite3.Connection):
        phase = ''

        def execute(self, sql, *args):
            self.phase = sql
            return super().execute(sql, *args)

        def set_progress_handler(self, handler, interval):
            def wrapped():
                nonlocal in_target
                old = in_target
                in_target = self.target and self.phase.startswith(phase)
                try:
                    return handler()
                finally:
                    in_target = old
            # Use native SQLite execution, with deterministic callback delivery.
            return super().set_progress_handler(wrapped, 1)

    def connect(database, *args, **kwargs):
        connection = real_connect(database, *args, factory=Tracked, **kwargs)
        connection.target = ((database == ':memory:') == (route != 'file-source'))
        opened.append(connection)
        return connection

    def run(callback):
        if route == 'direct-index':
            return literal.search(source, 'w', QUERY, cancelled=callback)
        return literal.search_file(tmp_path / 'sources.sqlite', 'w', QUERY,
                                   cancelled=callback)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(literal.sqlite3, 'connect', connect)
            with pytest.raises(TimeoutError if failure is None else signal) as caught:
                run(cancelled)
        assert fired
        if failure is not None:
            assert caught.value is failure
            assert caught.value.__cause__ is not caught.value
        assert calls_after_signal == 0
        assert opened
        for connection in opened:
            with pytest.raises(sqlite3.ProgrammingError, match='closed'):
                connection.execute('SELECT 1')
        hits = run(lambda: False)
        assert len(hits) == 1
        hit = hits[0]
        assert (hit['workspace_id'], hit['edition_id'], hit['revision_id'], hit['page_id']) == ('w', 'e', 'rev', 'p')
        assert hit['raw_quote'] == QUOTE == RAW[hit['start']:hit['end']]
        assert hit['raw_text_sha256'] == sha256(RAW.encode()).hexdigest()
        assert hit['locator_kind'] == 'physical_page' and hit['physical_index'] == 1
        assert hit['segment_index'] is None
        assert hit['printed_label'] is None and not hit['printed_label_verified']
        assert tuple(source.execute('SELECT * FROM active_page ORDER BY id')) == before
    finally:
        source.close()


def test_unrelated_sql_failure_is_not_relabelled(monkeypatch):
    source = sqlite3.connect(':memory:')  # Deliberately missing active_page.
    original_connect = sqlite3.connect
    failed = False

    class Index(sqlite3.Connection):
        pass

    class Source:
        def execute(self, *args):
            nonlocal failed
            try:
                return source.execute(*args)
            except sqlite3.OperationalError:
                failed = True
                raise

    def callback():
        if failed:
            raise AssertionError('callback must not hide an existing SQL error')
        return False

    monkeypatch.setattr(literal.sqlite3, 'connect',
                        lambda *a, **k: original_connect(*a, factory=Index, **k))
    try:
        with pytest.raises(sqlite3.OperationalError, match='no such table'):
            literal.search(Source(), 'w', QUERY, cancelled=callback)
        assert failed
    finally:
        source.close()
