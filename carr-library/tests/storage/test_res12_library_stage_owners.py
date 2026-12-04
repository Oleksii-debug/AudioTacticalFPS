"""Real library stages: preserve primary errors when an owner fails to close."""
import errno
from pathlib import Path
import sqlite3

import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp


@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / "source")
    workspace = app.create_workspace("Recovery")
    app.add_text(workspace, "Original", "Точна цитата. Recovery.")
    archive = tmp_path / "archive"
    digest = backup.create_backup(app, archive)
    return app, archive, digest


def inventory(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("route", ["live", "snapshot", "verify"])
@pytest.mark.parametrize("mode", ["validation", "stop", "close-only", "success"])
@pytest.mark.parametrize("close_kind", ["sqlite", "io"])
def test_storage_owner_cleanup(library, tmp_path, monkeypatch, route, mode, close_kind):
    app, archive, digest = library
    before = inventory(archive)
    original = app.database.read_bytes()
    target = tmp_path / "new-backup"
    real_storage = backup.Storage
    real_copy = backup.copy_catalog_assets
    primary = (InterruptedError("injected Stop") if mode == "stop"
               else backup.RestoreError("injected catalog failure"))
    secondary = (sqlite3.OperationalError("injected close") if close_kind == "sqlite"
                 else OSError(errno.EIO, "injected close"))
    opened, closed = [], []

    def fail():
        if mode in ("validation", "stop"):
            raise primary

    class FaultyStorage:
        def __init__(self, storage):
            self.storage = storage

        def __getattr__(self, name):
            return getattr(self.storage, name)

        def backup(self, *args, **kwargs):
            fail()
            return self.storage.backup(*args, **kwargs)

        def check(self, *args, **kwargs):
            fail()
            return self.storage.check(*args, **kwargs)

        def close(self):
            closed.append(route)
            self.storage.close()
            if mode != "success":
                raise secondary

    def storage(database, *args, **kwargs):
        real = real_storage(database, *args, **kwargs)
        is_live = Path(database).resolve() == app.database.resolve()
        if (route == "live" and is_live) or (route != "live" and not is_live):
            opened.append(route)
            return FaultyStorage(real)
        return real

    def copy(*args, **kwargs):
        if route == "snapshot":
            fail()
        return real_copy(*args, **kwargs)

    def run():
        if route == "verify":
            return backup.verify_backup(archive, digest)
        return backup.create_backup(app, target)

    with monkeypatch.context() as patch:
        patch.setattr(backup, "Storage", storage)
        patch.setattr(backup, "copy_catalog_assets", copy)
        if mode == "success":
            run()
        else:
            expected = secondary if mode == "close-only" else primary
            with pytest.raises(type(expected)) as caught:
                run()
            assert caught.value is expected
            if mode != "close-only":
                assert any("close also failed" in note for note in caught.value.__notes__)
            assert not target.exists()
        assert opened == closed == [route]
    assert inventory(archive) == before
    assert app.database.read_bytes() == original
    if mode != "success":
        run()
    if route != "verify":
        backup.verify_backup(target, backup.sha256((target / backup.MANIFEST).read_bytes()).hexdigest())


@pytest.mark.parametrize("route", ["backup", "verify", "restore"])
@pytest.mark.parametrize("mode", ["disk-full", "stop", "success"])
def test_temporary_owner_cleanup(library, tmp_path, monkeypatch, route, mode):
    app, archive, digest = library
    before = inventory(archive)
    original = app.database.read_bytes()
    target = tmp_path / "destination"
    real_temporary = backup.TemporaryDirectory
    real_inventory = backup._sidecar_inventory
    real_verify = backup._verify_contents
    primary = (InterruptedError("injected Stop") if mode == "stop"
               else OSError(errno.ENOSPC, "injected disk full"))
    secondary = OSError(errno.EIO, "injected staging cleanup")
    opened, closed = [], []

    class FaultyDirectory(real_temporary):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append(self.name)

        def cleanup(self):
            closed.append(self.name)
            super().cleanup()
            if mode != "success":
                raise secondary

    def fail():
        if mode != "success":
            raise primary

    def sidecars(*args, **kwargs):
        fail()
        return real_inventory(*args, **kwargs)

    def verify(*args, **kwargs):
        fail()
        return real_verify(*args, **kwargs)

    def run():
        if route == "backup":
            return backup.create_backup(app, target)
        if route == "verify":
            return backup.verify_backup(archive, digest)
        return backup.restore_backup(archive, target, digest)

    with monkeypatch.context() as patch:
        patch.setattr(backup, "TemporaryDirectory", FaultyDirectory)
        patch.setattr(backup, "_sidecar_inventory", sidecars)
        patch.setattr(backup, "_verify_contents", verify)
        if mode == "success":
            run()
        else:
            with pytest.raises(type(primary)) as caught:
                run()
            assert caught.value is primary
            assert any("close also failed" in note for note in caught.value.__notes__)
            assert not target.exists()
        assert opened == closed and len(opened) == 1
        assert not Path(opened[0]).exists()
    assert inventory(archive) == before
    assert app.database.read_bytes() == original
    if mode != "success":
        run()
    if route == "restore":
        assert not (target / backup.INCOMPLETE).exists()
        assert LibraryApp(target).workspaces()
