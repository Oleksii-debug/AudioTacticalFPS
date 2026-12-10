"""Catalog COMMIT receipts through the production publisher and current schemas."""
from contextlib import closing
import errno
import importlib.util
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import _CatalogPublisher
from carr_library.catalog.intake import snapshot
from carr_library.catalog.registration import Registration
from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.worker import RuntimeBoundIngest
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.ingest.file_pdf_ingest import FilePdfIngest
from carr_library.ingest.source_profiles import PdfProfile
from carr_library.storage.revisions import Storage

fixture_spec = importlib.util.spec_from_file_location('_res12_terminal_receipt_fixture',
    Path(__file__).resolve().with_name('test_res12_terminal_receipt.py'))
terminal_fixture = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(terminal_fixture)
_source = terminal_fixture._source
_checkpoints = terminal_fixture._checkpoints
_graph = terminal_fixture._graph


@pytest.mark.parametrize('schema', [5, 6])
@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'runtime-pdf', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_catalog_publisher_commit_receipt(tmp_path, monkeypatch, schema, route, kind, boundary):
    source = _source(tmp_path, 'file-pdf' if route in ('runtime-pdf', 'file-pdf') else route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    asset = snapshot(tmp_path, source.name)
    record = Registration('work', 'edition', asset.manifest(), 'Title')
    primary = (OSError(errno.EIO, 'catalog commit acknowledgement') if kind == 'io'
               else InterruptedError('catalog commit acknowledgement'))
    armed, fired = False, False
    original_connect = sqlite3.connect

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            if armed:
                armed, fired = False, True
                if boundary == 'after':
                    super().commit()
                raise primary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    def engine(storage):
        # Exercise the actual application's atomic registration and publication
        # owner, including the native PDF runtime-bound subclass.
        publisher = _CatalogPublisher(storage, record)
        if route == 'streamed':
            ingest = StreamedTextIngest(journal, publisher, profile=TextProfile())
        elif route == 'file-pdf':
            ingest = FilePdfIngest(journal, publisher, profile=PdfProfile(1024**2), review_asset=source)
        elif route == 'runtime-pdf':
            ingest = RuntimeBoundIngest(journal, publisher, review_asset=original)
        else:
            ingest = Ingest(journal, publisher)
        if isinstance(ingest, RuntimeBoundIngest):
            publisher.review_records = lambda: tuple(ingest.validated_reviews.values())
        return ingest

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target, schema_version=schema)) as storage:
        with storage.transaction():
            storage.db.execute('INSERT INTO workspace VALUES(?)', ('A',))
            storage.db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', ('A', 'Workspace'))
        with closing(engine(storage)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            steps = 1 if route in ('runtime-pdf', 'file-pdf') else 2
            assert ingest.run('A', job, tmp_path, source.name, max_steps=steps)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            if boundary == 'before' and kind == 'stop' and route in ('streamed', 'file-pdf'):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'cancelled'
                expected = 'cancelled'
            elif boundary == 'after':
                result = ingest.run('A', job, tmp_path, source.name)
                assert result['state'] == 'complete' and result['publication_recovered'] is True
                assert result['completed'] == result['total'] and result['error'] is None
                expected = 'complete'
            else:
                with pytest.raises(type(primary)) as caught:
                    ingest.run('A', job, tmp_path, source.name)
                assert caught.value is primary
                expected = 'failed'
            assert fired and not armed
            assert ingest.inspect('A', job)['state'] == expected
            if boundary == 'after':
                assert ingest.inspect('A', job)['error'] is None
            assert not storage.db.in_transaction and not ingest.db.in_transaction
            # Registration and source metadata belong to the same commit as the
            # revision; an uncommitted attempt must expose none of these rows.
            for table in ('revision', 'catalog_edition', 'source_metadata'):
                assert storage.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == int(boundary == 'after')
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            graph = _graph(storage)
            storage.check()

    with closing(Storage(target, schema_version=schema)) as storage:
        with closing(engine(storage)) as ingest:
            if boundary == 'after':
                monkeypatch.setattr(ingest.storage, 'publish_revision',
                                    lambda *a, **k: pytest.fail('must not republish a committed catalog revision'))
            else:
                ingest.retry('A', job)
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _checkpoints(ingest, job) == checkpoints
            if boundary == 'after':
                assert _graph(storage) == graph
            for table in ('revision', 'catalog_edition', 'source_metadata'):
                assert storage.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 1
            storage.check()
            assert source.read_bytes() == original
