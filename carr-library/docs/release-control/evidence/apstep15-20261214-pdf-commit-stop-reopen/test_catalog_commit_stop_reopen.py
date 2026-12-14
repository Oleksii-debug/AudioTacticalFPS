"""Independent actual catalog-commit Stop and reopen receipt, on synthetic documents."""
from contextlib import closing
from hashlib import sha256
import sqlite3
import pytest
from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.ingest.file_pdf_ingest import FilePdfIngest
from carr_library.ingest.source_profiles import PdfProfile
from carr_library.storage.revisions import Storage


def _source(root, route):
    if route != 'file-pdf':
        path = root / 'book.txt'
        path.write_text('First exact passage\fSecond exact passage', encoding='utf-8')
        return path
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    path = root / 'book.pdf'
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
        DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 16 Tf 40 700 Td (Original exact PDF) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    with path.open('wb') as output:
        writer.write(output)
    writer.close()
    return path


def _engine(journal, storage, route):
    if route == 'streamed':
        return StreamedTextIngest(journal, storage, profile=TextProfile())
    if route == 'file-pdf':
        return FilePdfIngest(journal, storage, profile=PdfProfile(1024**2))
    return Ingest(journal, storage)


def checkpoints(ingest, job):
    rows = tuple(tuple(row) for row in ingest.db.execute(
        'SELECT ordinal,payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal', (job,)))
    assert rows
    assert all(ordinal == i and sha256(payload.encode('utf-8')).hexdigest() == digest
               for i, (ordinal, payload, digest) in enumerate(rows, 1))
    return rows


def graph(storage):
    return {table: tuple(tuple(r) for r in storage.db.execute(f'SELECT * FROM {table} ORDER BY 1'))
            for table in ('revision', 'page', 'sealed', 'active', 'indexed')}


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
def test_actual_commit_stop_reopens_without_republication(tmp_path, monkeypatch, route):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    primary = InterruptedError('injected catalog acknowledgement')
    stopped = False
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            publish = storage.publish_revision
            previous_cancelled = ingest._cancelled if route == 'file-pdf' else None

            def committed(*args, **kwargs):
                nonlocal stopped
                publish(*args, **kwargs)
                stopped = True
                raise primary

            monkeypatch.setattr(storage, 'publish_revision', committed)

            def cancelled():
                return stopped

            result = ingest.run('A', job, tmp_path, source.name, cancelled=cancelled)
            assert result['state'] == 'complete' and result['publication_recovered'] is True
            assert result['completed'] == result['total'] and result['error'] is None
            assert ingest.inspect('A', job)['state'] == 'complete'
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
            assert cancelled() is True
            storage.check()
            assert not storage.db.in_transaction and not ingest.db.in_transaction
            before_graph = graph(storage)
            before_checkpoints = checkpoints(ingest, job)
            assert source.read_bytes() == original
            # Verify the acknowledged publication on the same invocation owner.
            if route == 'file-pdf':
                assert ingest._cancelled is previous_cancelled
                assert ingest._cancelled() is False
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish accepted revision'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert graph(storage) == before_graph
            assert checkpoints(ingest, job) == before_checkpoints
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish after reopen'))
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert ingest.inspect('A', job)['error'] is None
            assert graph(storage) == before_graph
            assert checkpoints(ingest, job) == before_checkpoints
            storage.check()
    with closing(sqlite3.connect(target)) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert conn.execute('SELECT count(*) FROM revision').fetchone() == (1,)
        assert conn.execute('SELECT revision FROM sealed').fetchall() == [(job,)]
    with closing(sqlite3.connect(journal)) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert conn.execute('SELECT state,error FROM job').fetchall() == [('complete', None)]
    assert source.read_bytes() == original
