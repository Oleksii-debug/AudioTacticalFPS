"""A failed publisher must release suspended checkpoint readers before reopen."""
from contextlib import closing
import importlib.util
from io import BytesIO
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import _CatalogPublisher
from carr_library.catalog.intake import snapshot
from carr_library.catalog.registration import Registration
from carr_library.storage.revisions import Storage

fixture_spec = importlib.util.spec_from_file_location('_res12_terminal_receipt_fixture',
    Path(__file__).resolve().with_name('test_res12_terminal_receipt.py'))
terminal_fixture = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(terminal_fixture)
_engine = terminal_fixture._engine
_checkpoints = terminal_fixture._checkpoints
_graph = terminal_fixture._graph


def _three_pages(root, route):
    source = terminal_fixture._source(root, route)
    if route != 'file-pdf':
        source.write_text('First exact passage\fSecond exact passage\fThird exact passage',
                          encoding='utf-8')
        return source
    from pypdf import PdfReader, PdfWriter
    with source.open('rb') as original:
        reader, writer = PdfReader(original), PdfWriter()
        for _ in range(3):
            writer.add_page(reader.pages[0])
        output = BytesIO()
        writer.write(output)
        writer.close()
    source.write_bytes(output.getvalue())
    return source


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
def test_failed_catalog_page_insert_releases_checkpoint_reader(tmp_path, monkeypatch, route):
    source = _three_pages(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    record = Registration('work', 'edition', snapshot(tmp_path, source.name).manifest(), 'Title')
    primary = sqlite3.OperationalError('injected page insertion I/O failure')
    original_connect = sqlite3.connect
    armed, fired, attempted = False, False, []

    class Fault(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            nonlocal armed, fired
            if armed and sql.startswith('INSERT INTO page('):
                attempted.append(parameters[1])
                if parameters[1] == 2:
                    armed, fired = False, True
                    raise primary
            return super().execute(sql, parameters)

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    def engine(storage):
        return _engine(journal, _CatalogPublisher(storage, record), route)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target, schema_version=5)) as storage:
        with storage.transaction():
            storage.db.execute('INSERT INTO workspace VALUES(?)', ('A',))
            storage.db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', ('A', 'Workspace'))
        before = _graph(storage)
        with closing(engine(storage)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            pending = ingest.run('A', job, tmp_path, source.name, max_steps=3)
            assert pending['state'] == 'pending'
            assert pending['completed'] == pending['total'] == 3
            checkpoints = _checkpoints(ingest, job)
            armed = True
            with pytest.raises(sqlite3.OperationalError) as caught:
                ingest.run('A', job, tmp_path, source.name)
            assert caught.value is primary and primary.__traceback__ is not None
            assert fired and attempted == [1, 2]
            assert ingest.inspect('A', job)['state'] == 'failed'
            assert not storage.db.in_transaction and not ingest.db.in_transaction
            assert _graph(storage) == before
            for table in ('catalog_edition', 'source_metadata'):
                assert storage.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original

    # The worker may retain this exception for reporting. Its traceback must
    # not keep a suspended journal SELECT alive after both stores are closed.
    for path in (target, journal):
        with closing(sqlite3.connect(path, isolation_level=None, timeout=0.1)) as writer:
            writer.execute('BEGIN EXCLUSIVE')
            writer.rollback()

    with closing(Storage(target, schema_version=5)) as storage:
        with closing(engine(storage)) as ingest:
            assert _checkpoints(ingest, job) == checkpoints
            ingest.retry('A', job)
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _checkpoints(ingest, job) == checkpoints
            accepted = _graph(storage)
            monkeypatch.setattr(ingest.storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a completed import'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == accepted
            for table in ('revision', 'catalog_edition', 'source_metadata'):
                assert storage.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 1
            storage.check()
            assert source.read_bytes() == original
            assert primary.__traceback__ is not None
