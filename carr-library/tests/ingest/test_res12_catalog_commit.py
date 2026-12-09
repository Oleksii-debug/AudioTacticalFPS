"""Catalog acknowledgement and retained-reader regressions from PR #2140.

All 36 real-SQLite fault cases from f90bf30a7798121249df04002bf570bb34155e5c
are retained. A publication verified against the source, catalog and current
journal returns a successful result in this implementation. If that verification
or its receipt fails, the original exception and durable pending/complete state
survive. Only the successful return and diagnostic-note assertions differ from
the donor; the six retained-exception reader cases are unchanged.
"""
from contextlib import closing, contextmanager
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


def _source(root, route):
    if route != 'file-pdf':
        path = root / 'book.txt'
        path.write_text('First exact passage\fДруге незмінене джерело', encoding='utf-8')
        return path, 2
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
    return path, 1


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
def test_catalog_commit_acknowledgement(tmp_path, monkeypatch, route, kind, boundary):
    source, steps = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'injected catalog acknowledgement') if kind == 'io'
               else InterruptedError('injected catalog acknowledgement'))
    original_connect = sqlite3.connect
    armed, fired, job = False, False, None

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            if armed:
                assert self.execute('SELECT 1 FROM sealed WHERE revision=?', (job,)).fetchone()
                armed, fired = False, True
                if boundary == 'after':
                    super().commit()
                raise primary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            assert isinstance(storage.db, Fault)
            job = ingest.start('A', 'edition', tmp_path, source.name)
            pending = ingest.run('A', job, tmp_path, source.name, max_steps=steps)
            assert pending['state'] == 'pending'
            assert pending['completed'] == pending['total'] == steps
            checkpoints, before = _checkpoints(ingest, job), _graph(storage)
            armed = True
            try:
                if boundary == 'after':
                    result = ingest.run('A', job, tmp_path, source.name,
                                        cancelled=lambda: fired and kind == 'stop')
                    assert result['state'] == 'complete'
                    assert result['publication_recovered'] is True
                    assert result['recovered_publication'] is True
                    assert result['completed'] == result['total'] == steps
                    assert result['error'] is None
                elif kind == 'stop' and route != 'ordinary':
                    result = ingest.run('A', job, tmp_path, source.name,
                                        cancelled=lambda: fired and kind == 'stop')
                    assert result['state'] == 'cancelled'
                else:
                    with pytest.raises(type(primary)) as caught:
                        ingest.run('A', job, tmp_path, source.name,
                                   cancelled=lambda: fired and kind == 'stop')
                    assert caught.value is primary
            finally:
                armed = False
            assert fired
            expected = ('complete' if boundary == 'after' else
                        'cancelled' if kind == 'stop' and route != 'ordinary' else 'failed')
            assert ingest.inspect('A', job)['state'] == expected
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            if boundary == 'before':
                assert _graph(storage) == before
            else:
                assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
                assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
                assert storage.db.execute('SELECT count(*) FROM page').fetchone()[0] == steps
            graph = _graph(storage)
            storage.check()
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            assert ingest.inspect('A', job)['state'] == expected
            if boundary == 'after':
                monkeypatch.setattr(storage, 'publish_revision',
                                    lambda *a, **k: pytest.fail('must not republish a durable revision'))
            else:
                assert _graph(storage) == graph
                ingest.retry('A', job)
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            if boundary == 'after':
                assert _graph(storage) == graph
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('completed replay must not publish again'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('receipt_boundary', ['before', 'after'])
def test_catalog_error_survives_reconciliation_receipt_error(
        tmp_path, monkeypatch, route, kind, receipt_boundary):
    source, steps = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'catalog primary') if kind == 'io'
               else InterruptedError('catalog primary'))
    secondary = OSError(errno.ENOSPC, 'journal secondary')
    original_connect = sqlite3.connect
    armed, catalog_fired, journal_fired, job = False, False, False, None

    class CatalogFault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, catalog_fired
            if armed:
                armed, catalog_fired = False, True
                super().commit()
                raise primary
            return super().commit()

    class JournalFault(sqlite3.Connection):
        def commit(self):
            nonlocal journal_fired
            if catalog_fired and not journal_fired:
                row = self.execute('SELECT state FROM job WHERE id=?', (job,)).fetchone()
                if row is not None and row[0] == 'complete':
                    journal_fired = True
                    if receipt_boundary == 'after':
                        super().commit()
                    raise secondary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = CatalogFault
        elif database == journal:
            kwargs['factory'] = JournalFault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=steps)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            with pytest.raises(type(primary)) as caught:
                ingest.run('A', job, tmp_path, source.name, cancelled=lambda: catalog_fired and kind == 'stop')
            assert caught.value is primary
            assert catalog_fired and journal_fired
            assert any('publication recovery could not be completed' in note for note in primary.__notes__)
            expected = 'complete' if receipt_boundary == 'after' else 'pending'
            assert ingest.inspect('A', job)['state'] == expected
            assert _checkpoints(ingest, job) == checkpoints
            assert not storage.db.in_transaction and not ingest.db.in_transaction
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
            graph = _graph(storage)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            assert ingest.inspect('A', job)['state'] == expected
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must reconcile the existing catalog'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
def test_invalidated_catalog_never_supplies_a_completion_receipt(tmp_path, monkeypatch, route, kind):
    source, steps = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'catalog primary') if kind == 'io'
               else InterruptedError('catalog primary'))
    original_connect = sqlite3.connect
    armed, commit_fired, rollback_fired = False, False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, commit_fired
            if armed:
                armed, commit_fired = False, True
                raise primary
            return super().commit()

        def rollback(self):
            nonlocal rollback_fired
            if commit_fired and not rollback_fired:
                rollback_fired = True
                raise OSError(errno.EIO, 'catalog rollback secondary')
            return super().rollback()

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=steps)['state'] == 'pending'
            checkpoints, before = _checkpoints(ingest, job), _graph(storage)
            armed = True
            with pytest.raises(type(primary)) as caught:
                ingest.run('A', job, tmp_path, source.name, cancelled=lambda: commit_fired and kind == 'stop')
            assert caught.value is primary
            assert commit_fired and rollback_fired
            assert storage._revision_transaction_failed
            with pytest.raises(sqlite3.ProgrammingError):
                storage.db.execute('SELECT 1')
            assert ingest.inspect('A', job)['state'] == 'pending'
            assert _checkpoints(ingest, job) == checkpoints
            assert not ingest.db.in_transaction
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            assert _graph(storage) == before
            assert ingest.inspect('A', job)['state'] == 'pending'
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
def test_corrupt_reconciliation_closes_readers_with_exception_retained(tmp_path, monkeypatch, route, kind):
    source, steps = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'committed catalog primary') if kind == 'io'
               else InterruptedError('committed catalog primary'))
    original_connect = sqlite3.connect
    armed, fired, corrupted = False, False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            if armed:
                armed, fired = False, True
                super().commit()
                raise primary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=steps)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            original_transaction = ingest.transaction

            @contextmanager
            def transaction():
                nonlocal corrupted
                if fired and not corrupted:
                    assert not ingest.db.in_transaction
                    corrupted = True
                    ingest.db.execute('UPDATE checkpoint SET digest=? WHERE job=? AND ordinal=1',
                                      ('0' * 64, job))
                with original_transaction():
                    yield

            monkeypatch.setattr(ingest, 'transaction', transaction)
            armed = True
            with pytest.raises(type(primary)) as caught:
                ingest.run('A', job, tmp_path, source.name, cancelled=lambda: fired and kind == 'stop')
            assert caught.value is primary
            assert fired and corrupted
            # Retain the exception, including its context and traceback, while
            # opening fresh writers. Garbage collection is not a close owner.
            retained = (caught, primary, primary.__context__, primary.__traceback__)
            assert ingest.inspect('A', job)['state'] == 'pending'
            assert ingest.db.execute('SELECT digest FROM checkpoint WHERE job=? AND ordinal=1',
                                     (job,)).fetchone()[0] == '0' * 64
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            graph = _graph(storage)
            assert len(graph['revision']) == len(graph['sealed']) == 1
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            assert _graph(storage) == graph
            # Repair only the deliberately corrupted synthetic journal; the
            # immutable catalog and original source must remain unchanged.
            with ingest.transaction():
                ingest.db.execute('UPDATE checkpoint SET digest=? WHERE job=? AND ordinal=1',
                                  (checkpoints[0][2], job))
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a durable revision'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert retained[1] is primary and retained[2] is primary.__context__
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('field,replacement', [
    ('workspace', 'different-workspace'), ('edition', 'different-edition'),
    ('asset', '0' * 64), ('config', '{"changed":true}'),
    ('count', 99), ('expected_active', 'different-previous-revision'),
])
def test_reconciliation_revalidates_current_journal_identity(
        tmp_path, monkeypatch, route, kind, field, replacement):
    source, steps = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'committed catalog primary') if kind == 'io'
               else InterruptedError('committed catalog primary'))
    original_connect = sqlite3.connect
    armed, fired, changed = False, False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            if armed:
                armed, fired = False, True
                super().commit()
                raise primary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=steps)['state'] == 'pending'
            original_row = dict(ingest._job('A', job))
            assert original_row[field] != replacement
            checkpoints = _checkpoints(ingest, job)
            original_transaction = ingest.transaction

            @contextmanager
            def transaction():
                nonlocal changed
                if fired and not changed:
                    assert not ingest.db.in_transaction
                    changed = True
                    ingest.db.execute(f'UPDATE job SET {field}=? WHERE id=?', (replacement, job))
                with original_transaction():
                    yield

            monkeypatch.setattr(ingest, 'transaction', transaction)
            armed = True
            with pytest.raises(type(primary)) as caught:
                ingest.run('A', job, tmp_path, source.name, cancelled=lambda: fired and kind == 'stop')
            assert caught.value is primary
            assert fired and changed
            retained = (caught, primary, primary.__context__, primary.__traceback__)
            current = ingest.db.execute('SELECT * FROM job WHERE id=?', (job,)).fetchone()
            assert current['state'] == 'pending' and current['error'] is None
            assert current[field] == replacement
            assert any('publication recovery could not be completed' in note for note in primary.__notes__)
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            assert _checkpoints(ingest, job) == checkpoints
            graph = _graph(storage)
            assert len(graph['revision']) == len(graph['sealed']) == 1
            revision = storage.db.execute('SELECT workspace,edition,asset,config FROM revision WHERE id=?',
                                          (job,)).fetchone()
            assert tuple(revision) == tuple(original_row[key] for key in ('workspace', 'edition', 'asset', 'config'))
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            current = ingest.db.execute('SELECT * FROM job WHERE id=?', (job,)).fetchone()
            assert current['state'] == 'pending' and current[field] == replacement
            assert _graph(storage) == graph
            # Repair only the deliberately changed synthetic identity. Keep
            # the catalog, original bytes and checkpoint payloads untouched.
            with ingest.transaction():
                ingest.db.execute(f'UPDATE job SET {field}=? WHERE id=?', (original_row[field], job))
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a durable revision'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert retained[1] is primary and retained[2] is primary.__context__
            storage.check()
