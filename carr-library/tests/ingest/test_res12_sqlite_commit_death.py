"""Real child-process death at the SQLite publication commit, not an exception mock."""
from contextlib import closing
from hashlib import sha256
from multiprocessing import get_context
import errno
import os
from pathlib import Path
import sqlite3

import pytest

from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.storage import revisions


def _engine(root, storage, route):
    journal = root / "imports.sqlite"
    if route == "streamed":
        return StreamedTextIngest(journal, storage, profile=TextProfile())
    return Ingest(journal, storage)


def _child(root, route, job, boundary):
    root = Path(root)
    target = root / "library.sqlite"
    original_connect = sqlite3.connect
    armed = False

    class Fault(sqlite3.Connection):
        def commit(self):
            if armed and boundary == "before":
                os._exit(73)
            result = super().commit()
            if armed and boundary == "after":
                os._exit(73)
            return result

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs["factory"] = Fault
        return original_connect(database, *args, **kwargs)

    sqlite3.connect = connect
    with closing(revisions.Storage(target)) as storage:
        assert isinstance(storage.db, Fault)
        with closing(_engine(root, storage, route)) as ingest:
            armed = True
            ingest.run("A", job, root, "original.txt")
    os._exit(74)


def _checkpoints(ingest, job):
    rows = tuple(tuple(row) for row in ingest.db.execute(
        "SELECT ordinal,payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal", (job,)))
    assert rows
    for ordinal, (actual, payload, digest) in enumerate(rows, 1):
        assert actual == ordinal
        assert sha256(payload.encode("utf-8")).hexdigest() == digest
    return rows


def _graph(storage):
    return {table: tuple(tuple(r) for r in storage.db.execute(
        f"SELECT * FROM {table} ORDER BY 1"))
        for table in ("revision", "page", "sealed", "active", "indexed")}


@pytest.mark.parametrize("route", ["ordinary", "streamed"])
@pytest.mark.parametrize("boundary", ["before", "after", "after-superseded"])
def test_real_commit_process_death(tmp_path, monkeypatch, route, boundary):
    root = tmp_path / "сховище"
    root.mkdir()
    original = "Перший запис\r\n\fSecond exact passage".encode("utf-8")
    (root / "original.txt").write_bytes(original)
    target = root / "library.sqlite"
    with closing(revisions.Storage(target)) as storage:
        with closing(_engine(root, storage, route)) as ingest:
            job = ingest.start("A", "edition", root, "original.txt")
            result = ingest.run("A", job, root, "original.txt", max_steps=2)
            assert result["state"] == "pending"
            assert result["completed"] == result["total"] == 2
            checkpoints = _checkpoints(ingest, job)
            assert storage.db.execute("SELECT count(*) FROM revision").fetchone()[0] == 0

    process = get_context("spawn").Process(
        target=_child, args=(str(root), route, job, "before" if boundary == "before" else "after"))
    process.start()
    try:
        process.join(60)
        assert not process.is_alive(), "child did not reach actual COMMIT"
        assert process.exitcode == 73
    finally:
        if process.is_alive():
            process.kill()
            process.join(10)
        process.close()

    with closing(revisions.Storage(target)) as storage:
        with closing(_engine(root, storage, route)) as ingest:
            storage.check()
            assert ingest.inspect("A", job)["state"] == "pending"
            assert _checkpoints(ingest, job) == checkpoints
            assert storage.db.execute("SELECT count(*) FROM revision").fetchone()[0] == (
                0 if boundary == "before" else 1)
            if boundary == "after-superseded":
                (root / "new.txt").write_text("New active revision", encoding="utf-8")
                newer = ingest.start("A", "edition", root, "new.txt")
                assert ingest.run("A", newer, root, "new.txt")["state"] == "complete"
            else:
                newer = None
            previous = _graph(storage)
            publish = storage.publish_revision
            calls = []

            def track(*args, **kwargs):
                calls.append(args[2])
                return publish(*args, **kwargs)

            monkeypatch.setattr(storage, "publish_revision", track)
            expected = "superseded" if newer else "complete"
            for _ in range(2):
                result = ingest.run("A", job, root, "original.txt")
                assert result["state"] == expected
                assert _checkpoints(ingest, job) == checkpoints
            assert calls == ([job] if boundary == "before" else [])
            if boundary != "before":
                assert _graph(storage) == previous
            assert storage.db.execute("SELECT revision FROM active").fetchone()[0] == (newer or job)
            assert storage.db.execute("SELECT count(*) FROM revision").fetchone()[0] == (2 if newer else 1)
            pages = storage.db.execute("SELECT raw,digest FROM page WHERE revision=? ORDER BY ordinal",
                                       (job,)).fetchall()
            assert len(pages) == 2
            assert "\f".join(row[0] for row in pages).encode("utf-8") == original
            assert all(sha256(row[0].encode("utf-8")).hexdigest() == row[1] for row in pages)
            assert (root / "original.txt").read_bytes() == original
            storage.check()


@pytest.mark.parametrize("route", ["ordinary", "streamed"])
@pytest.mark.parametrize("kind", ["io", "stop"])
def test_commit_returns_error_after_actual_publication(tmp_path, monkeypatch, route, kind):
    target = tmp_path / "library.sqlite"
    (tmp_path / "original.txt").write_bytes(b"First\fSecond")
    original_connect = sqlite3.connect
    armed = False
    error = (OSError(errno.EIO, "injected after commit") if kind == "io"
             else InterruptedError("injected after commit"))

    class Fault(sqlite3.Connection):
        def commit(self):
            super().commit()
            if armed:
                raise error

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs["factory"] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)
    with closing(revisions.Storage(target)) as storage:
        with closing(_engine(tmp_path, storage, route)) as ingest:
            job = ingest.start("A", "edition", tmp_path, "original.txt")
            armed = True
            try:
                if route == "streamed" and kind == "stop":
                    assert ingest.run("A", job, tmp_path, "original.txt")["state"] == "cancelled"
                else:
                    with pytest.raises(type(error)) as caught:
                        ingest.run("A", job, tmp_path, "original.txt")
                    assert caught.value is error
            finally:
                armed = False
            checkpoints = _checkpoints(ingest, job)
            graph = _graph(storage)
            assert storage.db.execute("SELECT count(*) FROM sealed").fetchone()[0] == 1
    with closing(revisions.Storage(target)) as storage:
        with closing(_engine(tmp_path, storage, route)) as ingest:
            monkeypatch.setattr(storage, "publish_revision",
                                lambda *a, **k: pytest.fail("durable revision must not be republished"))
            ingest.retry("A", job)
            assert ingest.run("A", job, tmp_path, "original.txt")["state"] == "complete"
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            storage.check()
