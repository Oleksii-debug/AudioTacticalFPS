"""Catalog COMMIT acknowledgement faults precede the import-journal receipt.

These use an actual SQLite COMMIT, including the application's registration
publisher. They are separate from a journal COMMIT acknowledgement failure.
"""
from contextlib import closing
import errno
from hashlib import sha256
import json
import sqlite3

import pytest

from carr_library.application import _CatalogPublisher
from carr_library.catalog.registration import Registration
from carr_library.ingest.file_pdf_ingest import FilePdfIngest
from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.source_profiles import PdfProfile
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.storage.revisions import Page, Storage


def _source(root, route):
    path = root / ('original.pdf' if route == 'file-pdf' else 'original.txt')
    if route != 'file-pdf':
        path.write_bytes('Перший незмінний запис\r\n\fSecond exact passage'.encode('utf-8'))
        return path
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    for text in (b'First exact PDF passage', b'Second exact PDF passage'):
        page = writer.add_blank_page(width=600, height=800)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
            DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject()
        stream.set_data(b'BT /F1 16 Tf 40 700 Td (' + text + b') Tj ET')
        page[NameObject('/Contents')] = writer._add_object(stream)
    with path.open('wb') as output:
        writer.write(output)
    writer.close()
    return path


def _engine(journal, publisher, route):
    if route == 'streamed':
        return StreamedTextIngest(journal, publisher, profile=TextProfile())
    if route == 'file-pdf':
        return FilePdfIngest(journal, publisher, profile=PdfProfile(1024**2))
    return Ingest(journal, publisher)


def _publisher(storage, source, kind):
    if kind == 'storage':
        return storage
    registration = Registration('work', 'edition',
        dict(sha256=sha256(source.read_bytes()).hexdigest(),
             mime='application/pdf' if source.suffix == '.pdf' else 'text/plain',
             size=source.stat().st_size),
        title='Exact retained source', authors=('Synthetic author',), language='uk')
    return _CatalogPublisher(storage, registration)


def _checkpoints(ingest, job):
    rows = tuple(tuple(row) for row in ingest.db.execute(
        'SELECT ordinal,payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal', (job,)))
    assert len(rows) == 2
    for ordinal, (actual, payload, digest) in enumerate(rows, 1):
        assert actual == ordinal
        assert sha256(payload.encode('utf-8')).hexdigest() == digest
    return rows


def _graph(storage, publisher_kind):
    tables = ('revision', 'page', 'sealed', 'active', 'indexed')
    if publisher_kind == 'catalog':
        tables += ('catalog_work', 'catalog_edition', 'catalog_asset',
                   'catalog_author', 'catalog_membership', 'source_metadata')
    return {table: tuple(tuple(row) for row in storage.db.execute(
        'SELECT * FROM ' + table + ' ORDER BY 1')) for table in tables}


def _capture(call):
    try:
        return call(), None
    except Exception as error:
        return None, error


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('publisher_kind', ['storage', 'catalog'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_catalog_commit_ack_preserves_durable_outcome(
        tmp_path, monkeypatch, route, publisher_kind, kind, boundary):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'injected catalog acknowledgement') if kind == 'io'
               else InterruptedError('injected catalog acknowledgement'))
    real_connect = sqlite3.connect
    armed, fired, committed = False, False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired, committed
            if armed:
                armed, fired = False, True
                assert self.in_transaction
                assert self.execute('SELECT count(*) FROM sealed').fetchone()[0] == 1
                if boundary == 'after':
                    super().commit()
                    committed = True
                    assert not self.in_transaction
                raise primary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    schema = 6 if publisher_kind == 'catalog' else 1
    with closing(Storage(target, schema_version=schema)) as storage:
        assert isinstance(storage.db, Fault)
        if publisher_kind == 'catalog':
            with storage.transaction():
                storage.db.execute("INSERT INTO workspace VALUES('A')")
                storage.db.execute("INSERT INTO workspace_meta VALUES('A','Library','',0)")
        publisher = _publisher(storage, source, publisher_kind)
        with closing(_engine(journal, publisher, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            pending = ingest.run('A', job, tmp_path, source.name, max_steps=2)
            assert pending['state'] == 'pending'
            assert pending['completed'] == pending['total'] == 2
            checkpoints = _checkpoints(ingest, job)
            empty_graph = _graph(storage, publisher_kind)
            armed = True
            result, caught = _capture(lambda: ingest.run('A', job, tmp_path, source.name))
            assert fired and committed is (boundary == 'after')
            assert not storage.db.in_transaction and not ingest.db.in_transaction
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()
            graph = _graph(storage, publisher_kind)
            expected = ('complete' if boundary == 'after' else
                        'cancelled' if kind == 'stop' and route != 'ordinary' else 'failed')
            if boundary == 'after':
                assert len(graph['revision']) == len(graph['sealed']) == len(graph['active']) == 1
                pages = storage.db.execute('SELECT raw,digest FROM page WHERE revision=? ORDER BY ordinal',
                                           (job,)).fetchall()
                assert [row[0] for row in pages] == [json.loads(payload)['raw_text']
                                                    for _, payload, _ in checkpoints]
                assert all(sha256(row[0].encode('utf-8')).hexdigest() == row[1] for row in pages)
                if publisher_kind == 'catalog':
                    assert len(graph['catalog_edition']) == len(graph['source_metadata']) == 1
                    registration = storage.db.execute('SELECT e.work,e.asset,a.mime,a.size,e.language,w.title '
                        'FROM catalog_edition e JOIN catalog_asset a ON a.digest=e.asset '
                        'JOIN catalog_work w ON w.workspace=e.workspace AND w.id=e.work '
                        "WHERE e.workspace='A' AND e.id='edition'").fetchone()
                    assert tuple(registration) == ('work', sha256(original).hexdigest(),
                        'application/pdf' if route == 'file-pdf' else 'text/plain',
                        len(original), 'uk', 'Exact retained source')
                    metadata = storage.db.execute('SELECT author,title,volume,edition_label '
                        'FROM source_metadata WHERE workspace=? AND edition=? AND revision=?',
                        ('A', 'edition', job)).fetchone()
                    assert tuple(metadata) == ('Synthetic author', 'Exact retained source', None, None)
                # The exact committed source returns a verified receipt from
                # this attempt without a false failed or cancelled outcome.
                assert caught is None
                assert result['state'] == expected and result['publication_recovered'] is True
                assert result['completed'] == result['total'] and result['error'] is None
                assert ingest.inspect('A', job)['state'] == expected
            else:
                assert graph == empty_graph
                assert ingest.inspect('A', job)['state'] == expected
                if expected == 'cancelled':
                    assert caught is None and result['state'] == expected
                else:
                    assert caught is primary

    with closing(Storage(target, schema_version=schema)) as storage:
        publisher = _publisher(storage, source, publisher_kind)
        with closing(_engine(journal, publisher, route)) as ingest:
            assert ingest.inspect('A', job)['state'] == expected
            original_publish = publisher.publish_revision
            calls = []

            def publish(*args, **kwargs):
                calls.append(args[2])
                if boundary == 'after':
                    pytest.fail('must not republish a durably committed import')
                return original_publish(*args, **kwargs)

            monkeypatch.setattr(publisher, 'publish_revision', publish)
            if boundary == 'before':
                ingest.retry('A', job)
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
                assert _checkpoints(ingest, job) == checkpoints
            assert calls == ([job] if boundary == 'before' else [])
            assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
            if boundary == 'after':
                assert _graph(storage, publisher_kind) == graph
            assert source.read_bytes() == original
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
def test_catalog_ack_cannot_accept_different_committed_source(tmp_path, monkeypatch, route, kind):
    """A valid seal and self-consistent hashes do not identify the intended source."""
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'injected catalog acknowledgement') if kind == 'io'
               else InterruptedError('injected catalog acknowledgement'))
    real_connect = sqlite3.connect
    armed, fired = False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            value = super().commit()
            if armed:
                armed, fired = False, True
                raise primary
            return value

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            original_publish = storage.publish_revision

            def different_source(workspace, edition, revision, asset, config, pages):
                changed = (Page('Different committed text', page.physical,
                                page.printed, page.verified) for page in pages)
                return original_publish(workspace, edition, revision, asset, config, changed)

            monkeypatch.setattr(storage, 'publish_revision', different_source)
            armed = True
            result, caught = _capture(lambda: ingest.run('A', job, tmp_path, source.name))
            assert fired
            if caught is None:
                assert kind == 'stop' and route != 'ordinary' and result['state'] == 'cancelled'
            else:
                assert caught is primary
            assert ingest.inspect('A', job)['state'] not in ('complete', 'superseded')
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert storage.db.execute('SELECT count(*) FROM sealed').fetchone()[0] == 1
            assert not storage.db.in_transaction and not ingest.db.in_transaction
            storage.check()
            graph = _graph(storage, 'storage')
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a mismatching sealed revision'))
            with pytest.raises(ValueError):
                ingest.run('A', job, tmp_path, source.name)
            assert ingest.inspect('A', job)['state'] not in ('complete', 'superseded')
            assert _graph(storage, 'storage') == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('fault', ['late-cancel', 'closed-catalog'])
def test_catalog_ack_late_cancel_or_unavailable_handle(tmp_path, monkeypatch, route, kind, fault):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'injected catalog acknowledgement') if kind == 'io'
               else InterruptedError('injected catalog acknowledgement'))
    real_connect = sqlite3.connect
    armed, fired, cancelled = False, False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired, cancelled
            value = super().commit()
            if armed:
                armed, fired = False, True
                assert not self.in_transaction
                if fault == 'late-cancel':
                    cancelled = True
                else:
                    self.close()
                raise primary
            return value

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target, schema_version=6)) as storage:
        with storage.transaction():
            storage.db.execute("INSERT INTO workspace VALUES('A')")
            storage.db.execute("INSERT INTO workspace_meta VALUES('A','Library','',0)")
        publisher = _publisher(storage, source, 'catalog')
        with closing(_engine(journal, publisher, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            result, caught = _capture(lambda: ingest.run('A', job, tmp_path, source.name,
                                                         cancelled=lambda: cancelled))
            assert fired
            assert cancelled is (fault == 'late-cancel')
            expected = 'complete' if fault == 'late-cancel' else 'pending'
            if fault == 'late-cancel':
                assert caught is None
                assert result['state'] == expected and result['publication_recovered'] is True
                assert result['completed'] == result['total'] and result['error'] is None
            else:
                assert caught is primary
            assert ingest.inspect('A', job)['state'] == expected
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction
    with closing(Storage(target, schema_version=6)) as storage:
        graph = _graph(storage, 'catalog')
        assert len(graph['sealed']) == len(graph['catalog_edition']) == len(graph['source_metadata']) == 1
        publisher = _publisher(storage, source, 'catalog')
        with closing(_engine(journal, publisher, route)) as ingest:
            assert ingest.inspect('A', job)['state'] == expected
            monkeypatch.setattr(publisher, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a committed import'))
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage, 'catalog') == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()
