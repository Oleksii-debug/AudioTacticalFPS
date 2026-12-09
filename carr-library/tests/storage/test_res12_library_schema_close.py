"""Real SQLite schema readers: preserve primary failures across close."""
import errno
from hashlib import sha256
import sqlite3

import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp


@pytest.mark.parametrize("route", ["historical", "restored"])
@pytest.mark.parametrize("mode", ["validation", "stop", "close-only", "success"])
@pytest.mark.parametrize("close_kind", ["sqlite", "io"])
def test_schema_reader_cleanup(tmp_path, monkeypatch, route, mode, close_kind):
    app = LibraryApp(tmp_path / "library")
    app.create_workspace("Synthetic recovery")
    source = app.database.resolve()
    target = tmp_path / "restored.sqlite"
    original = source.read_bytes()
    digest = sha256(original).hexdigest()
    real_connect = sqlite3.connect
    db = real_connect(source.as_uri() + "?mode=ro", uri=True)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        fingerprint = backup.schema_fingerprint(db)
    finally:
        db.close()
    manifest = dict(version=2, schema_version=version, schema_fingerprint=fingerprint,
                    database=dict(size_bytes=len(original), sha256=digest))
    primary = (InterruptedError("injected Stop") if mode == "stop"
               else backup.RestoreError("injected schema validation failure"))
    secondary = (sqlite3.OperationalError("injected close failure") if close_kind == "sqlite"
                 else OSError(errno.EIO, "injected close failure"))
    closed = []
    opened = []
    uri = (source if route == "historical" else target).as_uri() + "?mode=ro"
    trigger = "PRAGMA query_only=ON" if route == "historical" else "PRAGMA trusted_schema=OFF"

    class FaultyReader:
        def __init__(self, connection):
            self.connection = connection

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def execute(self, sql, *args):
            if sql == trigger and mode in ("validation", "stop"):
                raise primary
            return self.connection.execute(sql, *args)

        def close(self):
            closed.append(uri)
            self.connection.close()
            if mode != "success":
                raise secondary

    def connect(database, *args, **kwargs):
        db = real_connect(database, *args, **kwargs)
        if str(database) == uri:
            opened.append(uri)
            return FaultyReader(db)
        return db

    def run():
        if route == "historical":
            return backup._preserved_source_schema(app, version)
        return backup._copy_database(source, target, manifest)

    with monkeypatch.context() as patch:
        patch.setattr(backup.sqlite3, "connect", connect)
        if mode == "success":
            run()
        else:
            expected = secondary if mode == "close-only" else primary
            with pytest.raises(type(expected)) as caught:
                run()
            assert caught.value is expected
            if mode != "close-only":
                assert any("close also failed" in note for note in caught.value.__notes__)
        assert opened == closed == [uri]
    assert sha256(source.read_bytes()).hexdigest() == digest
    if route == "restored":
        assert sha256(target.read_bytes()).hexdigest() == digest
        target.unlink()
    run()
    if route == "restored":
        assert target.read_bytes() == original
    assert source.read_bytes() == original
