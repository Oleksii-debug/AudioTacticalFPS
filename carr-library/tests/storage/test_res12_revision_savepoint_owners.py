"""Real SQLite savepoint fault injection and fail-closed revision publication."""
from contextlib import closing
import errno
import sqlite3

import pytest

from carr_library.storage import revisions


def _graph(storage):
    return {
        table: [tuple(row) for row in storage.db.execute(f"SELECT * FROM {table} ORDER BY 1")]
        for table in ("revision", "page", "sealed", "active", "indexed")
    }


def _stage(storage, revision, pages):
    storage.stage_revision("w", "e", revision, "a" * 64, "v1", pages)


@pytest.mark.parametrize("kind", ["sqlite", "io"])
@pytest.mark.parametrize("route", [
    "rollback-before", "rollback-after",
    "cleanup-release-before", "cleanup-release-after",
    "success-release-before", "success-release-after",
])
def test_revision_savepoint_fault(tmp_path, monkeypatch, route, kind):
    path = tmp_path / "source.db"
    primary = InterruptedError("injected Stop")
    secondary = (sqlite3.OperationalError("injected savepoint")
                 if kind == "sqlite" else OSError(errno.EIO, "injected savepoint"))
    armed = failed = False
    closes = []
    real_connect = revisions.sqlite3.connect

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            nonlocal failed
            target = ("ROLLBACK TO stage_revision" if route.startswith("rollback")
                      else "RELEASE stage_revision")
            if armed and not failed and sql == target:
                failed = True
                if route.endswith("after"):
                    super().execute(sql, *args)
                raise secondary
            return super().execute(sql, *args)

        def close(self):
            if armed:
                closes.append("close")
            return super().close()

    def connect(database, *args, **kwargs):
        if database == path:
            kwargs["factory"] = Fault
        return real_connect(database, *args, **kwargs)

    def pages():
        yield revisions.Page("new text")
        if not route.startswith("success"):
            raise primary

    with monkeypatch.context() as patch:
        patch.setattr(revisions.sqlite3, "connect", connect)
        with closing(revisions.Storage(path, schema_version=1)) as source:
            with source.transaction():
                _stage(source, "old", [revisions.Page("retained text")])
            source.check()
            graph = _graph(source)
            original = path.read_bytes()
            caught = outer = None
            armed = True
            try:
                try:
                    with source.transaction():
                        try:
                            _stage(source, "new", pages())
                        except BaseException as error:
                            # A legitimate caller can catch a stage failure.
                            caught = error
                except BaseException as error:
                    outer = error
                assert failed
            finally:
                armed = False

    # Inspect the actual durable graph after closing and reopening, even when
    # the caller attempted to continue after an uncertain stage failure.
    if route != "success-release-before":
        assert path.read_bytes() == original
    with closing(revisions.Storage(path, schema_version=1)) as reopened:
        assert _graph(reopened) == graph
        reopened.check()
        assert reopened.get_page("w", "old", 1)["raw"] == "retained text"
        assert reopened.get_page("w", "new", 1) is None
        with reopened.transaction():
            _stage(reopened, "retry", [revisions.Page("retried text")])
        reopened.check()

    if route == "success-release-before":
        # A normal rollback to the still-owned savepoint succeeds; only
        # SQLite's physical change counter may advance on the outer commit.
        assert caught is secondary and outer is None and not closes
    else:
        assert caught is (secondary if route.startswith("success") else primary)
        assert isinstance(outer, RuntimeError) and "invalidated" in str(outer)
        assert closes == ["close"]
        assert any("savepoint" in note.lower() for note in caught.__notes__)


def test_normal_stop_keeps_caller_transaction_usable(tmp_path):
    primary = InterruptedError("normal Stop")

    def pages():
        yield revisions.Page("cancelled text")
        raise primary

    with closing(revisions.Storage(tmp_path / "source.db", schema_version=1)) as source:
        with source.transaction():
            _stage(source, "old", [revisions.Page("retained text")])
        with source.transaction():
            with pytest.raises(InterruptedError) as caught:
                _stage(source, "cancelled", pages())
            assert caught.value is primary and not getattr(primary, "__notes__", [])
            assert source.db.in_transaction
            _stage(source, "accepted", [revisions.Page("accepted text")])
        assert [r[0] for r in source.db.execute("SELECT id FROM revision ORDER BY id")] == [
            "accepted", "old"]
        assert source.db.execute("SELECT revision FROM active").fetchone()[0] == "accepted"
        source.check()


def test_failed_outer_rollback_and_close_block_publication(tmp_path, monkeypatch):
    path = tmp_path / "source.db"
    armed = False
    primary = InterruptedError("injected Stop")
    real_connect = revisions.sqlite3.connect

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            if armed and sql == "ROLLBACK TO stage_revision":
                raise OSError(errno.EIO, "injected rollback to")
            return super().execute(sql, *args)

        def rollback(self):
            if armed:
                raise sqlite3.OperationalError("injected outer rollback")
            return super().rollback()

        def close(self):
            if armed:
                raise OSError(errno.EIO, "injected close")
            return super().close()

    def connect(database, *args, **kwargs):
        if database == path:
            kwargs["factory"] = Fault
        return real_connect(database, *args, **kwargs)

    def pages():
        yield revisions.Page("partial text")
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(revisions.sqlite3, "connect", connect)
        with closing(revisions.Storage(path, schema_version=1)) as source:
            with source.transaction():
                _stage(source, "old", [revisions.Page("retained text")])
            graph = _graph(source)
            original = path.read_bytes()
            caught = None
            armed = True
            try:
                with pytest.raises(RuntimeError, match="invalidated"):
                    with source.transaction():
                        try:
                            _stage(source, "new", pages())
                        except BaseException as error:
                            caught = error
                assert caught is primary and len(primary.__notes__) >= 3
                with pytest.raises(RuntimeError, match="invalidated"):
                    with source.transaction():
                        pytest.fail("invalidated transaction was admitted")
            finally:
                # Actual SQLite close now rolls back the outstanding transaction.
                armed = False

    assert path.read_bytes() == original
    with closing(revisions.Storage(path, schema_version=1)) as reopened:
        assert _graph(reopened) == graph
        reopened.check()
