"""Native V5 graph proof: release every SQLite reader without masking failure."""
from collections import Counter
import errno
from pathlib import Path
import sqlite3

import pytest

from carr_library import pending_backup as pending
from carr_library.ingest import catalog_asset_copy
from carr_library.ingest.restore import RestoreError
from carr_library.ingest.writer_guard import exclusive_writer
from tests.storage.test_preserved_source_graph import bundle, bytes_map, graph


@pytest.mark.parametrize("target", [
    "live-catalog", "archive-catalog", "live-journal", "archive-journal",
    "live-cursor", "archive-cursor",
])
@pytest.mark.parametrize("mode", ["validation", "stop", "close-only", "success"])
@pytest.mark.parametrize("close_kind", ["sqlite", "io"])
def test_graph_reader_cleanup(tmp_path, monkeypatch, target, mode, close_kind):
    item = bundle(tmp_path)
    archive_bytes = bytes_map(item.snapshot)
    database_bytes = item.app.database.read_bytes()
    journal = item.app.root / "imports.sqlite"
    journal_bytes = journal.read_bytes()
    primary = (InterruptedError("injected graph Stop") if mode == "stop"
               else RestoreError("injected graph validation failure"))
    secondary = (sqlite3.OperationalError("injected close") if close_kind == "sqlite"
                 else OSError(errno.EIO, "injected close"))
    real_catalog = pending._catalog
    real_journal = pending._journal
    real_inventory = catalog_asset_copy.catalog_inventory
    real_relations = pending._relations
    opened, closed = [], []

    def fail():
        if mode in ("validation", "stop"):
            raise primary

    class Reader:
        def __init__(self, value, name):
            self.value, self.name = value, name
            opened.append(name)

        def __getattr__(self, name):
            return getattr(self.value, name)

        def execute(self, sql, *args):
            cursor = self.value.execute(sql, *args)
            if self.name.endswith("-journal") and sql == "SELECT * FROM job ORDER BY id":
                return Reader(cursor, self.name.replace("-journal", "-cursor"))
            return cursor

        def __iter__(self):
            return self

        def __next__(self):
            if self.name == target:
                fail()
            return next(self.value)

        def close(self):
            closed.append(self.name)
            self.value.close()
            if self.name == target and mode != "success":
                raise secondary

    def catalog(path, *args, **kwargs):
        name = "live-catalog" if Path(path) == item.app.database else "archive-catalog"
        return Reader(real_catalog(path, *args, **kwargs), name)

    def journal_reader(path, *args, **kwargs):
        value, jobs = real_journal(path, *args, **kwargs)
        name = "live-journal" if Path(path) == journal else "archive-journal"
        return Reader(value, name), jobs

    def inventory(*args, **kwargs):
        if target.endswith("-catalog"):
            fail()
        return real_inventory(*args, **kwargs)

    def relations(*args, **kwargs):
        if target.endswith("-journal"):
            fail()
        return real_relations(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(pending, "_catalog", catalog)
        patch.setattr(pending, "_journal", journal_reader)
        patch.setattr(catalog_asset_copy, "catalog_inventory", inventory)
        patch.setattr(pending, "_relations", relations)
        with exclusive_writer(item.app.root), graph(item) as check:
            if mode == "success":
                assert check() is True
            else:
                expected = secondary if mode == "close-only" else primary
                with pytest.raises(type(expected)) as caught:
                    check()
                assert caught.value is expected
                if mode != "close-only":
                    assert any("close also failed" in note for note in caught.value.__notes__)
        assert Counter(opened) == Counter(closed)
        assert opened.count(target) == 1
    assert bytes_map(item.snapshot) == archive_bytes
    assert item.app.database.read_bytes() == database_bytes
    assert journal.read_bytes() == journal_bytes
    with exclusive_writer(item.app.root), graph(item) as again:
        assert again() is True
