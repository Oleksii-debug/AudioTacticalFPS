"""Pending SQLite resource failures, on real connections with injected faults."""
import errno
from hashlib import sha256
import sqlite3

import pytest

from carr_library import pending_backup as pending
from carr_library.application import LibraryApp


@pytest.mark.parametrize("route", [
    "catalog", "journal", "journal-stop",
    "validate", "validate-stop", "validate-close-only", "validate-success",
])
@pytest.mark.parametrize("close_kind", ["sqlite", "io"])
def test_pending_database_close_preserves_primary(tmp_path, monkeypatch, route, close_kind):
    app = LibraryApp(tmp_path / "library")
    app.create_workspace("Synthetic recovery")
    catalog_path = app.database.resolve()
    journal_path = tmp_path / "imports.sqlite"
    with sqlite3.connect(journal_path) as db:
        db.executescript(pending._SCHEMA)
    db.close()
    original = {p: sha256(p.read_bytes()).hexdigest() for p in (catalog_path, journal_path)}
    real_connect = sqlite3.connect
    closes = []
    opened = []
    primary = (sqlite3.OperationalError("injected SQL validation failure")
               if route.startswith("journal") else ValueError("injected validation failure"))
    secondary = {}
    stopped = False

    class FaultyConnection:
        def __init__(self, connection, kind):
            object.__setattr__(self, "connection", connection)
            object.__setattr__(self, "kind", kind)

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def __setattr__(self, name, value):
            setattr(self.connection, name, value)

        def execute(self, sql, *args):
            if route == "catalog" and self.kind == "catalog" and sql == "PRAGMA trusted_schema=OFF":
                raise primary
            return self.connection.execute(sql, *args)

        def set_progress_handler(self, *args):
            nonlocal stopped
            if self.kind == "journal" and route.startswith("journal"):
                stopped = route == "journal-stop"
                raise primary
            return self.connection.set_progress_handler(*args)

        def close(self):
            closes.append(self.kind)
            self.connection.close()
            if route != "validate-success":
                fault = (sqlite3.OperationalError("injected secondary close failure")
                         if close_kind == "sqlite" else OSError(errno.EIO, "injected secondary close failure"))
                secondary[self.kind] = fault
                raise fault

    def connect(database, *args, **kwargs):
        db = real_connect(database, *args, **kwargs)
        name = str(database)
        kind = ("catalog" if name == catalog_path.as_uri() + "?mode=ro"
                else "journal" if name == journal_path.as_uri() + "?mode=ro" else None)
        if kind is None:
            return db
        opened.append(kind)
        return FaultyConnection(db, kind)

    monkeypatch.setattr(pending.sqlite3, "connect", connect)

    if route in ("validate", "validate-stop"):
        def records(*args, **kwargs):
            if route == "validate-stop":
                raise InterruptedError("injected verification stop")
            raise primary
        monkeypatch.setattr(pending, "_records", records)

    def perform():
        if route == "catalog":
            return pending._catalog(catalog_path)
        if route.startswith("journal"):
            # A journal setup error precedes any catalog query.
            return pending._journal(journal_path, None, lambda: stopped)
        metadata = dict(version=1, data_dir=str(tmp_path), files=[{
            "filename": "imports.sqlite", "size_bytes": journal_path.stat().st_size,
            "sha256": original[journal_path],
        }], assets=[], sources=[])
        return pending._validated_contents(tmp_path, catalog_path, metadata,
                                           journal_path=journal_path, cancelled=lambda: stopped)

    if route == "validate-success":
        assert perform() == ({}, {}, {}, {})
    else:
        expected = ((sqlite3.OperationalError if close_kind == "sqlite" else OSError)
                    if route == "validate-close-only" else
                    InterruptedError if route.endswith("-stop") else type(primary))
        with pytest.raises(expected) as caught:
            perform()
        if route == "validate-close-only":
            assert caught.value is secondary["catalog"]
            count = 1
        else:
            if not route.endswith("-stop"):
                assert caught.value is primary
            count = 2 if route.startswith("validate") else 1
        notes = getattr(caught.value, "__notes__", [])
        assert sum("close also failed" in note for note in notes) == count

    expected_owners = (["catalog", "journal"] if route.startswith("validate") else
                       ["journal"] if route.startswith("journal") else ["catalog"])
    assert opened == expected_owners
    assert closes == expected_owners
    assert {p: sha256(p.read_bytes()).hexdigest() for p in original} == original
