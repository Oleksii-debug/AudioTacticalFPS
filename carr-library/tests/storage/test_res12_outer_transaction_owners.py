"""Real SQLite transaction acquisition and persistent rollback fault regressions."""
from contextlib import closing
import errno
import sqlite3

import pytest
from carr_library.storage import revisions


@pytest.mark.parametrize('kind', ['sqlite', 'io'])
@pytest.mark.parametrize('route', ['begin-after', 'body', 'commit-before'])
@pytest.mark.parametrize('rollback_phase', ['before', 'after'])
def test_owned_transaction_failure(tmp_path, monkeypatch, kind, route, rollback_phase):
    path = tmp_path / 'source.db'
    primary = InterruptedError('injected primary')
    secondary = (sqlite3.OperationalError('injected rollback') if kind == 'sqlite'
                 else OSError(errno.EIO, 'injected rollback'))
    armed = False
    closes = []
    real_connect = revisions.sqlite3.connect

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            value = super().execute(sql, *args)
            if armed and route == 'begin-after' and sql == 'BEGIN IMMEDIATE':
                raise primary
            return value

        def commit(self):
            if armed and route == 'commit-before':
                raise primary
            return super().commit()

        def rollback(self):
            if armed and rollback_phase == 'before':
                raise secondary
            super().rollback()
            if armed:
                raise secondary

        def close(self):
            if armed:
                closes.append('close')
            return super().close()

    def connect(database, *args, **kwargs):
        if database == path:
            kwargs['factory'] = Fault
        return real_connect(database, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(revisions.sqlite3, 'connect', connect)
        with closing(revisions.Storage(path, schema_version=2)) as source:
            with source.transaction():
                source.db.execute("INSERT INTO workspace(id) VALUES ('old')")
            original = path.read_bytes()
            armed = True
            try:
                with pytest.raises(InterruptedError) as caught:
                    with source.transaction():
                        source.db.execute("INSERT INTO workspace(id) VALUES ('partial')")
                        if route == 'body':
                            raise primary
                assert caught.value is primary
                assert any('rollback close also failed' in n for n in primary.__notes__)
                if rollback_phase == 'before':
                    assert closes == ['close']
                    with pytest.raises(RuntimeError, match='invalidated'):
                        with source.transaction():
                            pytest.fail('invalidated transaction admitted')
                    with pytest.raises(sqlite3.ProgrammingError):
                        sqlite3.Connection.commit(source.db)
                else:
                    assert not source.db.in_transaction and closes == []
                assert path.read_bytes() == original
            finally:
                armed = False
            if rollback_phase == 'after':
                with source.transaction():
                    source.db.execute("INSERT INTO workspace(id) VALUES ('retry')")
    with closing(revisions.Storage(path, schema_version=2)) as reopened:
        reopened.check()
        rows = [r[0] for r in reopened.db.execute('SELECT id FROM workspace ORDER BY id')]
        assert rows == (['old'] if rollback_phase == 'before' else ['old', 'retry'])
        if rollback_phase == 'before':
            with reopened.transaction():
                reopened.db.execute("INSERT INTO workspace(id) VALUES ('retry')")
            reopened.check()


@pytest.mark.parametrize('kind', ['sqlite', 'io'])
def test_unacquired_transaction_remains_usable(tmp_path, monkeypatch, kind):
    path = tmp_path / 'source.db'
    primary = (sqlite3.OperationalError('injected begin') if kind == 'sqlite'
               else OSError(errno.ENOSPC, 'injected begin'))
    armed = False
    real_connect = revisions.sqlite3.connect

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            if armed and sql == 'BEGIN IMMEDIATE':
                raise primary
            return super().execute(sql, *args)

        def rollback(self):
            if armed:
                pytest.fail('rollback attempted without ownership')
            return super().rollback()

    def connect(database, *args, **kwargs):
        if database == path:
            kwargs['factory'] = Fault
        return real_connect(database, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(revisions.sqlite3, 'connect', connect)
        with closing(revisions.Storage(path, schema_version=2)) as source:
            armed = True
            try:
                with pytest.raises(type(primary)) as caught:
                    with source.transaction():
                        pytest.fail('unacquired transaction entered')
                assert caught.value is primary and not getattr(primary, '__notes__', [])
                assert not source.db.in_transaction
            finally:
                armed = False
            with source.transaction():
                source.db.execute("INSERT INTO workspace(id) VALUES ('accepted')")
            source.check()
