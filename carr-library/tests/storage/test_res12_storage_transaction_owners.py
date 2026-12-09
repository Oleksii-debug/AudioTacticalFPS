"""Preserve original SQLite admission/transaction errors across cleanup."""
from contextlib import closing
import errno
import sqlite3

import pytest

from carr_library.storage import revisions


@pytest.mark.parametrize("route", ["row-factory", "pragma", "schema"])
@pytest.mark.parametrize("kind", ["sqlite", "io"])
def test_failed_storage_admission_closes_once(tmp_path, monkeypatch, route, kind):
    source = tmp_path / "source.db"
    with closing(revisions.Storage(source, schema_version=2)) as original:
        original.db.execute("INSERT INTO workspace(id) VALUES ('original')")
    original_bytes = source.read_bytes()
    real_connect = revisions.sqlite3.connect
    real_check = revisions.Storage._check_schema
    primary = OSError(errno.ENOSPC, "injected admission")
    secondary = (sqlite3.OperationalError("injected close") if kind == "sqlite"
                 else OSError(errno.EIO, "injected close"))
    opened, closes = [], []

    class Admission(sqlite3.Connection):
        @property
        def row_factory(self):
            return sqlite3.Connection.row_factory.__get__(self)

        @row_factory.setter
        def row_factory(self, value):
            if route == "row-factory":
                raise primary
            sqlite3.Connection.row_factory.__set__(self, value)

        def execute(self, sql, *args):
            if route == "pragma" and sql == "PRAGMA foreign_keys=ON":
                raise primary
            return super().execute(sql, *args)

        def close(self):
            closes.append(self)
            super().close()
            raise secondary

    def connect(database, *args, **kwargs):
        if database == source:
            kwargs["factory"] = Admission
            db = real_connect(database, *args, **kwargs)
            opened.append(db)
            return db
        return real_connect(database, *args, **kwargs)

    def check(value):
        if route == "schema" and isinstance(value.db, Admission):
            raise primary
        return real_check(value)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(revisions.sqlite3, "connect", connect)
            patch.setattr(revisions.Storage, "_check_schema", check)
            with pytest.raises(OSError) as caught:
                revisions.Storage(source, schema_version=2)
            assert caught.value is primary
            assert len(opened) == 1 and closes == opened
            assert any("close also failed" in note for note in caught.value.__notes__)
    finally:
        # Keep the negative control removable on Windows if the constructor
        # leaks a connection before its cleanup scope is entered.
        for db in opened:
            if db not in closes:
                sqlite3.Connection.close(db)
    assert source.read_bytes() == original_bytes
    with closing(revisions.Storage(source, schema_version=2)) as original:
        original.check()
        assert original.db.execute("SELECT id FROM workspace").fetchone()[0] == "original"


@pytest.mark.parametrize("route", ["body", "commit"])
@pytest.mark.parametrize("kind", ["sqlite", "io"])
def test_transaction_preserves_failure_after_real_rollback(tmp_path, monkeypatch, route, kind):
    path = tmp_path / "source.db"
    real_connect = revisions.sqlite3.connect
    primary = InterruptedError("injected Stop")
    secondary = (sqlite3.OperationalError("injected rollback") if kind == "sqlite"
                 else OSError(errno.EIO, "injected rollback"))
    armed = False
    rollbacks = []

    class Fault(sqlite3.Connection):
        def commit(self):
            if armed and route == "commit":
                raise primary
            return super().commit()

        def rollback(self):
            super().rollback()
            if armed:
                rollbacks.append("rollback")
                raise secondary

    def connect(database, *args, **kwargs):
        if database == path:
            kwargs["factory"] = Fault
        return real_connect(database, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(revisions.sqlite3, "connect", connect)
        with closing(revisions.Storage(path, schema_version=2)) as source:
            original = path.read_bytes()
            armed = True
            try:
                with pytest.raises(InterruptedError) as caught:
                    with source.transaction():
                        source.db.execute("INSERT INTO workspace(id) VALUES ('uncommitted')")
                        if route == "body":
                            raise primary
                assert caught.value is primary
                assert any("close also failed" in note for note in caught.value.__notes__)
                assert rollbacks == ["rollback"]
                assert not source.db.in_transaction
                assert path.read_bytes() == original
            finally:
                armed = False
            with source.transaction():
                source.db.execute("INSERT INTO workspace(id) VALUES ('accepted')")
            assert [r[0] for r in source.db.execute("SELECT id FROM workspace")] == ["accepted"]
            source.check()


def test_failed_nested_begin_does_not_rollback_outer_transaction(tmp_path):
    with closing(revisions.Storage(tmp_path / "source.db", schema_version=2)) as source:
        with source.transaction():
            source.db.execute("INSERT INTO workspace(id) VALUES ('outer')")
            with pytest.raises(sqlite3.OperationalError):
                with source.transaction():
                    pytest.fail("nested transaction unexpectedly started")
            assert source.db.in_transaction
        assert source.db.execute("SELECT id FROM workspace").fetchone()[0] == "outer"
        source.check()


def test_normal_body_error_rolls_back_without_cleanup_note(tmp_path):
    primary = InterruptedError("normal Stop")
    with closing(revisions.Storage(tmp_path / "source.db", schema_version=2)) as source:
        with pytest.raises(InterruptedError) as caught:
            with source.transaction():
                source.db.execute("INSERT INTO workspace(id) VALUES ('cancelled')")
                raise primary
        assert caught.value is primary
        assert not getattr(primary, "__notes__", [])
        assert not source.db.in_transaction
        assert source.db.execute("SELECT count(*) FROM workspace").fetchone()[0] == 0
