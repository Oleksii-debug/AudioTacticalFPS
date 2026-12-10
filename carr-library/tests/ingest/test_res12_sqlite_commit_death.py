"""Real child-process death at the SQLite publication commit, not an exception mock."""
from contextlib import closing
from hashlib import sha256
from multiprocessing import get_context
import errno
import json
import os
from pathlib import Path
import sqlite3

import pytest

from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.file_pdf_ingest import FilePdfIngest
from carr_library.ingest.source_profiles import PdfProfile
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.storage import revisions


def _engine(root, storage, route):
    journal = root / "imports.sqlite"
    if route == "file-pdf":
        return FilePdfIngest(journal, storage, profile=PdfProfile(1024**2))
    if route == "streamed":
        return StreamedTextIngest(journal, storage, profile=TextProfile())
    return Ingest(journal, storage)


def _source(root, route, *, replacement=False):
    relative = ('new' if replacement else 'original') + ('.pdf' if route == 'file-pdf' else '.txt')
    path = root / relative
    if route == 'file-pdf':
        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
        writer = PdfWriter()
        for text in (('New active first', 'New active second') if replacement else ('First exact PDF passage', 'Second exact PDF passage')):
            page = writer.add_blank_page(width=600, height=800)
            font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
            page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
                DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
            stream = DecodedStreamObject()
            stream.set_data(b'BT /F1 16 Tf 40 700 Td (' + text.encode('ascii') + b') Tj ET')
            page[NameObject('/Contents')] = writer._add_object(stream)
        with path.open('wb') as output:
            writer.write(output)
        writer.close()
    else:
        path.write_bytes(b'New active revision' if replacement else 'Перший запис\r\n\fSecond exact passage'.encode('utf-8'))
    return relative, path.read_bytes()


def _child(root, route, job, boundary, relative):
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
            ingest.run("A", job, root, relative)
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


@pytest.mark.parametrize("route", ["ordinary", "streamed", "file-pdf"])
@pytest.mark.parametrize("boundary", ["before", "after", "after-superseded"])
def test_real_commit_process_death(tmp_path, monkeypatch, route, boundary):
    root = tmp_path / "сховище"
    root.mkdir()
    relative, original = _source(root, route)
    target = root / "library.sqlite"
    with closing(revisions.Storage(target)) as storage:
        with closing(_engine(root, storage, route)) as ingest:
            job = ingest.start("A", "edition", root, relative)
            result = ingest.run("A", job, root, relative, max_steps=2)
            assert result["state"] == "pending"
            assert result["completed"] == result["total"] == 2
            checkpoints = _checkpoints(ingest, job)
            assert storage.db.execute("SELECT count(*) FROM revision").fetchone()[0] == 0

    process = get_context("spawn").Process(
        target=_child, args=(str(root), route, job, "before" if boundary == "before" else "after", relative))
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
                new_relative, _ = _source(root, route, replacement=True)
                newer = ingest.start("A", "edition", root, new_relative)
                assert ingest.run("A", newer, root, new_relative)["state"] == "complete"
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
                result = ingest.run("A", job, root, relative)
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
            if route == "file-pdf":
                assert [row[0] for row in pages] == [json.loads(payload)["raw_text"] for _, payload, _ in checkpoints]
                assert all(expected in row[0] for row, expected in zip(pages, ("First exact PDF passage", "Second exact PDF passage")))
            else:
                assert "\f".join(row[0] for row in pages).encode("utf-8") == original
            assert all(sha256(row[0].encode("utf-8")).hexdigest() == row[1] for row in pages)
            assert (root / relative).read_bytes() == original
            storage.check()


@pytest.mark.parametrize("route", ["ordinary", "streamed", "file-pdf"])
@pytest.mark.parametrize("kind", ["io", "stop"])
def test_commit_returns_error_after_actual_publication(tmp_path, monkeypatch, route, kind):
    target = tmp_path / "library.sqlite"
    relative, original = _source(tmp_path, route)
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
            job = ingest.start("A", "edition", tmp_path, relative)
            armed = True
            try:
                # The fault repeats during the recovery integrity check, so
                # this run cannot acknowledge even the committed publication.
                # Preserve the original error and resumable pending receipt;
                # do not misreport a durable catalog change as cancellation.
                with pytest.raises(type(error)) as caught:
                    ingest.run("A", job, tmp_path, relative)
                assert caught.value is error
                assert ingest.inspect("A", job)["state"] == "pending"
                assert any("publication recovery" in note for note in error.__notes__)
            finally:
                armed = False
            checkpoints = _checkpoints(ingest, job)
            graph = _graph(storage)
            assert storage.db.execute("SELECT count(*) FROM sealed").fetchone()[0] == 1
    with closing(revisions.Storage(target)) as storage:
        with closing(_engine(tmp_path, storage, route)) as ingest:
            monkeypatch.setattr(storage, "publish_revision",
                                lambda *a, **k: pytest.fail("durable revision must not be republished"))
            assert ingest.inspect("A", job)["state"] == "pending"
            assert ingest.run("A", job, tmp_path, relative)["state"] == "complete"
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            storage.check()
            assert (tmp_path / relative).read_bytes() == original

@pytest.mark.parametrize("route", ["ordinary", "streamed", "file-pdf"])
@pytest.mark.parametrize("kind", ["io", "stop"])
def test_repeated_commit_errors_preserve_pending_publication_recovery(tmp_path, monkeypatch, route, kind):
    target = tmp_path / "library.sqlite"
    relative, original = _source(tmp_path, route)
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
            job = ingest.start("A", "edition", tmp_path, relative)
            armed = True
            try:
                # The fault repeats during the recovery integrity check, so
                # this run cannot acknowledge even the committed publication.
                # Preserve the original error and resumable pending receipt;
                # do not misreport a durable catalog change as cancellation.
                with pytest.raises(type(error)) as caught:
                    ingest.run("A", job, tmp_path, relative)
                assert caught.value is error
                assert ingest.inspect("A", job)["state"] == "pending"
                assert any("publication recovery" in note for note in error.__notes__)
            finally:
                armed = False
            checkpoints = _checkpoints(ingest, job)
            graph = _graph(storage)
            assert storage.db.execute("SELECT count(*) FROM sealed").fetchone()[0] == 1
    with closing(revisions.Storage(target)) as storage:
        with closing(_engine(tmp_path, storage, route)) as ingest:
            monkeypatch.setattr(storage, "publish_revision",
                                lambda *a, **k: pytest.fail("durable revision must not be republished"))
            assert ingest.inspect("A", job)["state"] == "pending"
            assert ingest.run("A", job, tmp_path, relative)["state"] == "complete"
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            storage.check()
            assert (tmp_path / relative).read_bytes() == original
