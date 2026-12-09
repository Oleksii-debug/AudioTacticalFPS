"""The job journal must retain a terminal receipt after an acknowledged SQLite commit fails."""
from contextlib import closing
import errno
from hashlib import sha256
import sqlite3

import pytest

from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.ingest.file_pdf_ingest import FilePdfIngest
from carr_library.ingest.source_profiles import PdfProfile
from carr_library.storage.revisions import Storage


def _source(root, route, replacement=False):
    name = 'new' if replacement else 'book'
    if route != 'file-pdf':
        path = root / (name + '.txt')
        path.write_text('New exact passage' if replacement else 'First exact passage\fSecond exact passage',
                        encoding='utf-8')
        return path
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    path = root / (name + '.pdf')
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
        DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    text = b'New exact PDF' if replacement else b'Original exact PDF'
    stream.set_data(b'BT /F1 16 Tf 40 700 Td (' + text + b') Tj ET')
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


def _checkpoints(ingest, job):
    rows = tuple(tuple(row) for row in ingest.db.execute(
        'SELECT ordinal,payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal', (job,)))
    assert rows
    assert all(ordinal == i and sha256(payload.encode('utf-8')).hexdigest() == digest
               for i, (ordinal, payload, digest) in enumerate(rows, 1))
    return rows


def _graph(storage):
    return {table: tuple(tuple(r) for r in storage.db.execute(f'SELECT * FROM {table} ORDER BY 1'))
            for table in ('revision', 'page', 'sealed', 'active', 'indexed')}


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
@pytest.mark.parametrize('terminal', ['complete', 'superseded'])
def test_terminal_receipt_commit_acknowledgement(tmp_path, monkeypatch, route, kind, boundary, terminal):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'injected terminal receipt acknowledgement') if kind == 'io'
               else InterruptedError('injected terminal receipt acknowledgement'))
    original_connect = sqlite3.connect
    armed, fired, job = False, False, None

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            if armed:
                row = self.execute('SELECT state FROM job WHERE id=?', (job,)).fetchone()
                if row is not None and row[0] == terminal:
                    armed, fired = False, True
                    if boundary == 'after':
                        super().commit()
                    raise primary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database == journal:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            assert isinstance(ingest.db, Fault)
            job = ingest.start('A', 'edition', tmp_path, source.name)
            if terminal == 'superseded':
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
                replacement = _source(tmp_path, route, True)
                newer = ingest.start('A', 'edition', tmp_path, replacement.name)
                assert ingest.run('A', newer, tmp_path, replacement.name)['state'] == 'complete'
                # Reconstruct the genuine cross-database receipt window, keeping
                # all accepted catalog rows and checkpoint bytes unchanged.
                with ingest.transaction():
                    ingest._set(job, 'pending')
            else:
                newer = None
                steps = 1 if route == 'file-pdf' else 2
                pending = ingest.run('A', job, tmp_path, source.name, max_steps=steps)
                assert pending['state'] == 'pending'
                assert pending['completed'] == pending['total'] == steps
            checkpoints = _checkpoints(ingest, job)
            armed = True
            try:
                if boundary == 'before' and kind == 'stop' and route != 'ordinary':
                    assert ingest.run('A', job, tmp_path, source.name)['state'] == 'cancelled'
                else:
                    with pytest.raises(type(primary)) as caught:
                        ingest.run('A', job, tmp_path, source.name)
                    assert caught.value is primary
            finally:
                armed = False
            assert fired
            expected = terminal if boundary == 'after' else ('cancelled' if kind == 'stop' and route != 'ordinary' else 'failed')
            assert ingest.inspect('A', job)['state'] == expected
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == (newer or job)
            graph = _graph(storage)
            storage.check()
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a durable revision'))
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == terminal
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()
