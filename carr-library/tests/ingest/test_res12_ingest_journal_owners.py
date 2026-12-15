"""Real SQLite journal ownership and secondary status-write regression tests."""
from contextlib import closing
import errno
import sqlite3

import pytest

from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.storage.revisions import Storage


def _factory(monkeypatch, path, connection):
    original = sqlite3.connect

    def connect(database, *args, **kwargs):
        if database == path:
            kwargs["factory"] = connection
        return original(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)


def _engine(path, storage, route):
    if route == "streamed":
        return StreamedTextIngest(path, storage, profile=TextProfile())
    return Ingest(path, storage)


def _rows(ingest, job):
    return tuple(tuple(r) for r in ingest.db.execute(
        "SELECT ordinal,payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal", (job,)))


@pytest.mark.parametrize("route", ["begin-after", "body", "commit-before"])
@pytest.mark.parametrize("phase", ["before", "after"])
@pytest.mark.parametrize("kind", ["sqlite", "io"])
def test_owned_journal_failure(tmp_path, monkeypatch, route, phase, kind):
    target = tmp_path / "imports.sqlite"
    primary = InterruptedError("injected primary")
    secondary = (sqlite3.OperationalError("injected rollback") if kind == "sqlite"
                 else OSError(errno.EIO, "injected rollback"))
    armed = False
    closes = []

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            result = super().execute(sql, *args)
            if armed and route == "begin-after" and sql == "BEGIN IMMEDIATE":
                raise primary
            return result

        def commit(self):
            if armed and route == "commit-before":
                raise primary
            return super().commit()

        def rollback(self):
            if armed and phase == "before":
                raise secondary
            super().rollback()
            if armed:
                raise secondary

        def close(self):
            if armed:
                closes.append("close")
            return super().close()

    _factory(monkeypatch, target, Fault)
    with closing(Ingest(target, None)) as ingest:
        ingest.db.execute("CREATE TABLE audit(id TEXT PRIMARY KEY)")
        with ingest.transaction():
            ingest.db.execute("INSERT INTO audit VALUES ('old')")
        armed = True
        try:
            with pytest.raises(InterruptedError) as caught:
                with ingest.transaction():
                    ingest.db.execute("INSERT INTO audit VALUES ('partial')")
                    if route == "body":
                        raise primary
            assert caught.value is primary
            assert any("rollback close also failed" in note for note in primary.__notes__)
            if phase == "before":
                assert closes == ["close"]
                with pytest.raises(RuntimeError, match="invalidated"):
                    with ingest.transaction():
                        pytest.fail("invalidated journal admitted")
                with pytest.raises(sqlite3.ProgrammingError):
                    sqlite3.Connection.commit(ingest.db)
            else:
                assert not ingest.db.in_transaction and closes == []
        finally:
            armed = False
        if phase == "after":
            with ingest.transaction():
                ingest.db.execute("INSERT INTO audit VALUES ('retry')")
    with closing(Ingest(target, None)) as reopened:
        assert [r[0] for r in reopened.db.execute("SELECT id FROM audit ORDER BY id")] == (
            ["old"] if phase == "before" else ["old", "retry"])
        assert reopened.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


@pytest.mark.parametrize("kind", ["sqlite", "io"])
def test_unacquired_journal_begin(tmp_path, monkeypatch, kind):
    target = tmp_path / "imports.sqlite"
    primary = (sqlite3.OperationalError("injected begin") if kind == "sqlite"
               else OSError(errno.ENOSPC, "injected begin"))
    armed = False

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            if armed and sql == "BEGIN IMMEDIATE":
                raise primary
            return super().execute(sql, *args)

        def rollback(self):
            if armed:
                pytest.fail("rollback attempted without ownership")
            return super().rollback()

    _factory(monkeypatch, target, Fault)
    with closing(Ingest(target, None)) as ingest:
        armed = True
        try:
            with pytest.raises(type(primary)) as caught:
                with ingest.transaction():
                    pytest.fail("unacquired journal entered")
            assert caught.value is primary
            assert not ingest.db.in_transaction
        finally:
            armed = False
        with ingest.transaction():
            ingest.db.execute("CREATE TABLE accepted(id INTEGER)")


def test_nested_journal_acquisition_retains_caller(tmp_path):
    with closing(Ingest(tmp_path / "imports.sqlite", None)) as ingest:
        with ingest.transaction():
            ingest.db.execute("CREATE TABLE audit(id INTEGER)")
            ingest.db.execute("INSERT INTO audit VALUES (1)")
            with pytest.raises(sqlite3.OperationalError):
                with ingest.transaction():
                    pytest.fail("nested journal admitted")
            assert ingest.db.in_transaction
            ingest.db.execute("INSERT INTO audit VALUES (2)")
        assert [r[0] for r in ingest.db.execute("SELECT id FROM audit ORDER BY id")] == [1, 2]


@pytest.mark.parametrize("kind", ["sqlite", "io"])
def test_after_actual_journal_commit_does_not_rollback(tmp_path, monkeypatch, kind):
    target = tmp_path / "imports.sqlite"
    primary = (sqlite3.OperationalError("injected commit result") if kind == "sqlite"
               else OSError(errno.EIO, "injected commit result"))
    armed = False

    class Fault(sqlite3.Connection):
        def commit(self):
            super().commit()
            if armed:
                raise primary

        def rollback(self):
            if armed:
                pytest.fail("rollback attempted after actual commit")
            return super().rollback()

    _factory(monkeypatch, target, Fault)
    with closing(Ingest(target, None)) as ingest:
        ingest.db.execute("CREATE TABLE audit(id INTEGER)")
        armed = True
        try:
            with pytest.raises(type(primary)) as caught:
                with ingest.transaction():
                    ingest.db.execute("INSERT INTO audit VALUES (1)")
            assert caught.value is primary
            assert not ingest.db.in_transaction
        finally:
            armed = False
    with closing(Ingest(target, None)) as reopened:
        assert reopened.db.execute("SELECT id FROM audit").fetchone()[0] == 1


@pytest.mark.parametrize("route", ["ordinary", "streamed"])
def test_checkpoint_rollback_failure_retains_first_durable_part(tmp_path, monkeypatch, route):
    target = tmp_path / "imports.sqlite"
    (tmp_path / "book.txt").write_bytes(b"First\fSecond")
    primary = InterruptedError("injected after checkpoint insert")
    armed = False

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            result = super().execute(sql, *args)
            if armed and sql.startswith("INSERT INTO checkpoint"):
                raise primary
            return result

        def rollback(self):
            if armed:
                raise sqlite3.OperationalError("injected persistent rollback")
            return super().rollback()

    _factory(monkeypatch, target, Fault)
    with closing(Storage(tmp_path / "library.sqlite")) as storage:
        with closing(_engine(target, storage, route)) as ingest:
            job = ingest.start("A", "E", tmp_path, "book.txt")
            assert ingest.run("A", job, tmp_path, "book.txt", max_steps=1)["completed"] == 1
            first = _rows(ingest, job)
            armed = True
            try:
                with pytest.raises(InterruptedError) as caught:
                    ingest.run("A", job, tmp_path, "book.txt")
                assert caught.value is primary
                assert any("invalidated" in n for n in primary.__notes__)
            finally:
                armed = False
        with closing(_engine(target, storage, route)) as reopened:
            assert reopened.inspect("A", job)["state"] == "pending"
            assert _rows(reopened, job) == first
            assert storage.db.execute("SELECT count(*) FROM revision").fetchone()[0] == 0
            assert reopened.run("A", job, tmp_path, "book.txt")["state"] == "complete"
            assert _rows(reopened, job)[:1] == first
            assert storage.db.execute("SELECT count(*) FROM revision").fetchone()[0] == 1
            storage.check()


@pytest.mark.parametrize("route", ["ordinary", "streamed"])
@pytest.mark.parametrize("kind", ["io", "stop"])
def test_failure_status_write_preserves_publication_error(tmp_path, monkeypatch, route, kind):
    target = tmp_path / "imports.sqlite"
    (tmp_path / "book.txt").write_bytes(b"First\fSecond")
    primary = (OSError(errno.ENOSPC, "injected publication") if kind == "io"
               else InterruptedError("injected publication Stop"))
    armed = False

    class Fault(sqlite3.Connection):
        def execute(self, sql, *args):
            if armed and sql.startswith("UPDATE job SET state"):
                raise sqlite3.OperationalError("injected status write")
            return super().execute(sql, *args)

    _factory(monkeypatch, target, Fault)
    with closing(Storage(tmp_path / "library.sqlite")) as storage:
        with closing(_engine(target, storage, route)) as ingest:
            job = ingest.start("A", "E", tmp_path, "book.txt")
            assert ingest.run("A", job, tmp_path, "book.txt", max_steps=2)["completed"] == 2
            checkpoints = _rows(ingest, job)
            publish = storage.publish_revision

            def fail(*args, **kwargs):
                raise primary

            monkeypatch.setattr(storage, "publish_revision", fail)
            armed = True
            try:
                with pytest.raises(type(primary)) as caught:
                    ingest.run("A", job, tmp_path, "book.txt")
                assert caught.value is primary
                assert any("failure status write also failed" in n for n in primary.__notes__)
            finally:
                armed = False
            assert ingest.inspect("A", job)["state"] == "pending"
            assert _rows(ingest, job) == checkpoints
            assert not ingest.db.in_transaction
            monkeypatch.setattr(storage, "publish_revision", publish)
            assert ingest.run("A", job, tmp_path, "book.txt")["state"] == "complete"
            assert _rows(ingest, job) == checkpoints
            storage.check()

@pytest.mark.parametrize("route", ["complete", "limited", "validation"])
def test_streamed_retained_checkpoint_reader_settles(tmp_path, monkeypatch, route):
    """A retained traceback or early return must not keep a journal cursor open."""
    from carr_library.ingest import streamed_ingest

    target = tmp_path / "imports.sqlite"
    (tmp_path / "book.txt").write_bytes(b"First\fSecond\fThird")
    cursors = []
    primary = streamed_ingest.IngestError("injected retained checkpoint failure")
    with closing(Storage(tmp_path / "library.sqlite")) as storage:
        with closing(_engine(target, storage, "streamed")) as ingest:
            job = ingest.start("A", "E", tmp_path, "book.txt")
            assert ingest.run("A", job, tmp_path, "book.txt", max_steps=1)["completed"] == 1
            first = _rows(ingest, job)
            read = ingest._rows

            def track(*args):
                cursor = read(*args)
                cursors.append(cursor)
                return cursor

            monkeypatch.setattr(ingest, "_rows", track)
            if route == "validation":
                def fail(*args):
                    raise primary
                monkeypatch.setattr(streamed_ingest, "checked_checkpoint", fail)
                with pytest.raises(streamed_ingest.IngestError) as caught:
                    ingest.run("A", job, tmp_path, "book.txt")
                assert caught.value is primary
                assert ingest.inspect("A", job)["state"] == "failed"
                assert _rows(ingest, job) == first
            elif route == "limited":
                result = ingest.run("A", job, tmp_path, "book.txt", max_steps=1)
                assert result["state"] == "pending"
                assert result["completed"] == 2
            else:
                assert ingest.run("A", job, tmp_path, "book.txt")["state"] == "complete"
            assert cursors
            for cursor in cursors:
                with pytest.raises(sqlite3.ProgrammingError):
                    cursor.fetchone()
            assert _rows(ingest, job)[:1] == first
            assert ingest.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
