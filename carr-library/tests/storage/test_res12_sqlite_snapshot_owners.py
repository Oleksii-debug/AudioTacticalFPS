"""Real SQLite snapshot owners must preserve primary failures and close exactly once."""
from contextlib import closing
import errno
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.storage import revisions


CASES = [(route, kind) for route in ("writer", "copy", "reset")
         for kind in ("sqlite", "io")] + [("stage", "io"), ("flush", "io")]


@pytest.mark.parametrize("route,close_kind", CASES)
@pytest.mark.parametrize("mode", ["validation", "stop", "close-only", "success"])
def test_snapshot_owner_cleanup(tmp_path, monkeypatch, route, close_kind, mode):
    app = LibraryApp(tmp_path / "source")
    workspace = app.create_workspace("Snapshot")
    app.add_text(workspace, "Original", "Незмінний текст. Exact snapshot.")
    original = app.database.read_bytes()
    target = tmp_path / "snapshot.sqlite"
    real_storage = revisions.Storage
    real_connect = sqlite3.connect
    real_temporary = revisions.TemporaryDirectory
    real_open = Path.open
    real_fsync = revisions.os.fsync
    primary = (InterruptedError("injected Stop") if mode == "stop"
               else OSError(errno.ENOSPC, "injected disk full"))
    secondary = (sqlite3.OperationalError("injected close") if close_kind == "sqlite"
                 else OSError(errno.EIO, "injected close"))
    opened, closed, copy_closed, progress = [], [], [], []

    def fail():
        if mode in ("validation", "stop"):
            raise primary

    def close_error():
        if mode != "success":
            raise secondary

    class Writer(sqlite3.Connection):
        def close(self):
            closed.append("writer")
            super().close()
            close_error()

    def connect(database, *args, **kwargs):
        if route == "writer" and Path(database).name == "snapshot.db" and not opened:
            kwargs["factory"] = Writer
            result = real_connect(database, *args, **kwargs)
            opened.append("writer")
            return result
        return real_connect(database, *args, **kwargs)

    class Source:
        def __init__(self, value):
            self.value = value

        def __getattr__(self, name):
            return getattr(self.value, name)

        def execute(self, sql, *args):
            if route in ("writer", "stage") and sql == "PRAGMA page_size":
                fail()
            return self.value.execute(sql, *args)

    class Progress:
        def __init__(self, value):
            self.value = value

        def __getattr__(self, name):
            return getattr(self.value, name)

        def set_progress_handler(self, callback, count):
            progress.append("setup" if callback is not None else "reset")
            self.value.set_progress_handler(callback, count)
            if route == "reset" and callback is None:
                # Model a failed reset after the SQLite connection was closed.
                # This keeps the negative control removable on Windows while
                # independently requiring the owning Storage.close invocation.
                if mode != "success":
                    self.value.close()
                close_error()

    class Copy:
        def __init__(self, value):
            self.value = value
            self.db = Progress(value.db)
            opened.append(route)

        def check(self):
            fail()
            return self.value.check()

        def close(self):
            copy_closed.append(route)
            self.value.close()
            closed.append(route)
            if route == "copy":
                close_error()

    def storage(*args, **kwargs):
        value = real_storage(*args, **kwargs)
        return Copy(value) if route in ("copy", "reset") else value

    class Stage(real_temporary):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append("stage")

        def cleanup(self):
            closed.append("stage")
            super().cleanup()
            close_error()

    class Flush:
        def __init__(self, value):
            self.value = value
            opened.append("flush")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

        def fileno(self):
            return self.value.fileno()

        def close(self):
            closed.append("flush")
            self.value.close()
            close_error()

    def file_open(path, *args, **kwargs):
        value = real_open(path, *args, **kwargs)
        # Publication performs a separate legitimate durability flush; inject only
        # at the explicit Storage.backup-owned file.
        if route == "flush" and not opened and path.name == "snapshot.db" and args == ("r+b",):
            return Flush(value)
        return value

    def fsync(fd):
        if route == "flush" and opened == ["flush"] and not closed:
            fail()
        return real_fsync(fd)

    with closing(real_storage(app.database)) as source:
        real_source = source.db
        source.db = Source(real_source)
        with monkeypatch.context() as patch:
            patch.setattr(revisions.sqlite3, "connect", connect)
            patch.setattr(revisions, "Storage", storage)
            if route == "stage":
                patch.setattr(revisions, "TemporaryDirectory", Stage)
            if route == "flush":
                patch.setattr(Path, "open", file_open)
                patch.setattr(revisions.os, "fsync", fsync)
            if mode == "success":
                source.backup(target)
            else:
                expected = secondary if mode == "close-only" else primary
                with pytest.raises(type(expected)) as caught:
                    source.backup(target)
                assert caught.value is expected
                if mode != "close-only":
                    assert any("close also failed" in note for note in caught.value.__notes__)
            assert opened == closed == [route]
            if route in ("copy", "reset"):
                assert copy_closed == [route]
                assert progress == ["setup", "reset"]
        source.db = real_source
        published = mode == "success" or (route == "stage" and mode == "close-only")
        assert target.exists() == published
        assert app.database.read_bytes() == original
        if not published:
            source.backup(target)
        accepted = target.read_bytes()
        with pytest.raises(FileExistsError):
            source.backup(target)
        assert target.read_bytes() == accepted
    with closing(real_storage(target)) as verified:
        verified.check()
    assert app.database.read_bytes() == original


@pytest.mark.parametrize("kind", ["sqlite", "io"])
def test_failed_progress_setup_closes_snapshot_without_reset(tmp_path, monkeypatch, kind):
    app = LibraryApp(tmp_path / "source")
    target = tmp_path / "snapshot.sqlite"
    real_storage = revisions.Storage
    primary = OSError(errno.ENOSPC, "injected progress setup")
    secondary = (sqlite3.OperationalError("injected reset") if kind == "sqlite"
                 else OSError(errno.EIO, "injected reset"))
    calls = []

    class Progress:
        def __init__(self, db):
            self.db = db

        def set_progress_handler(self, callback, count):
            if callback is not None:
                calls.append("setup")
                raise primary
            calls.append("reset")
            self.db.close()
            raise secondary

    class Copy:
        def __init__(self, value):
            self.value = value
            self.db = Progress(value.db)

        def close(self):
            calls.append("close")
            self.value.close()

    with closing(real_storage(app.database)) as source:
        with monkeypatch.context() as patch:
            patch.setattr(revisions, "Storage", lambda *a, **k: Copy(real_storage(*a, **k)))
            with pytest.raises(OSError) as caught:
                source.backup(target)
            assert caught.value is primary
            assert calls == ["setup", "close"]
            assert not target.exists()
        source.backup(target)
    with closing(real_storage(target)) as checked:
        checked.check()
