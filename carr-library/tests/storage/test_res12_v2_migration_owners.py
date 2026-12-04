"""V2 migration cleanup must preserve the primary failure and immutable input."""
from contextlib import closing
import errno
from pathlib import Path
import sqlite3

import pytest

from carr_library.storage import revisions


@pytest.mark.parametrize("route,mode", [
    (route, mode) for route in ("source", "writer", "verifier", "stage")
    for mode in ("failure", "stop", "close-only", "success")
] + [("rollback", "failure"), ("rollback", "stop")])
def test_v2_migration_owners(tmp_path, monkeypatch, route, mode):
    source, target = tmp_path / "source.db", tmp_path / "target.db"
    real_storage = revisions.Storage
    real_connect = revisions.sqlite3.connect
    real_stage = revisions.TemporaryDirectory
    with closing(real_storage(source, schema_version=2)) as original:
        original.db.execute("INSERT INTO workspace(id) VALUES (?)", ("Простір",))
    source_bytes = source.read_bytes()
    primary = (InterruptedError("injected Stop") if mode == "stop"
               else OSError(errno.ENOSPC, "injected disk full"))
    secondary = OSError(errno.EIO, "injected cleanup")
    opened, closed = [], []

    def fail():
        if mode in ("failure", "stop"):
            raise primary

    def cleanup_failure():
        if mode != "success":
            raise secondary

    class Owner:
        def __init__(self, value):
            self.value = value
            opened.append(route)

        def backup(self, *args, **kwargs):
            fail()
            return self.value.backup(*args, **kwargs)

        def close(self):
            closed.append(route)
            self.value.close()
            cleanup_failure()

    def storage(*args, **kwargs):
        value = real_storage(*args, **kwargs)
        version = kwargs.get("schema_version")
        if (route, version) in (("source", 2), ("verifier", 3)):
            return Owner(value)
        return value

    class Writer(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql.startswith("INSERT INTO workspace_meta"):
                fail()
            return super().execute(sql, *args)

        def rollback(self):
            super().rollback()
            if route == "rollback":
                closed.append(route)
                cleanup_failure()

        def close(self):
            super().close()
            if route == "writer":
                closed.append(route)
                cleanup_failure()

    def connect(database, *args, **kwargs):
        # The migration writer is distinct from the Storage constructors
        # and the inner snapshot writer.
        if (route in ("writer", "rollback") and Path(database).name == "library.db"
                and kwargs == {"isolation_level": None}):
            opened.append(route)
            kwargs["factory"] = Writer
        return real_connect(database, *args, **kwargs)

    class Stage(real_stage):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.migration = kwargs.get("prefix") == ".carr-migrate-"
            if self.migration:
                opened.append(route)

        def cleanup(self):
            super().cleanup()
            if self.migration:
                closed.append(route)
                cleanup_failure()

    with monkeypatch.context() as patch:
        patch.setattr(revisions, "Storage", storage)
        patch.setattr(revisions.sqlite3, "connect", connect)
        if route == "stage":
            patch.setattr(revisions, "TemporaryDirectory", Stage)
            # Inject the primary failure inside the migration stage.
            if mode in ("failure", "stop"):
                def stage_storage(*args, **kwargs):
                    if kwargs.get("schema_version") == 2:
                        fail()
                    return storage(*args, **kwargs)
                patch.setattr(revisions, "Storage", stage_storage)
        if mode == "success":
            assert revisions.migrate_v2_snapshot(source, target) == target
        else:
            expected = secondary if mode == "close-only" else primary
            with pytest.raises(type(expected)) as caught:
                revisions.migrate_v2_snapshot(source, target)
            assert caught.value is expected
            if expected is primary:
                assert any("close also failed" in note for note in caught.value.__notes__)
        assert opened == closed == [route]
    published = mode == "success" or (mode == "close-only" and route in ("verifier", "stage"))
    assert target.exists() == published
    assert source.read_bytes() == source_bytes
    if not published:
        assert revisions.migrate_v2_snapshot(source, target) == target
    accepted = target.read_bytes()
    with closing(real_storage(target, schema_version=3)) as migrated:
        migrated.check()
        assert tuple(migrated.db.execute("SELECT workspace,name FROM workspace_meta").fetchone()) == ("Простір", "Простір")
    with pytest.raises(FileExistsError):
        revisions.migrate_v2_snapshot(source, target)
    assert source.read_bytes() == source_bytes
    assert target.read_bytes() == accepted
