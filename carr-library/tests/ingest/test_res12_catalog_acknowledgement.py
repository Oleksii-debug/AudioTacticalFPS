"""Settle the actual catalog COMMIT before reporting an import outcome."""
from contextlib import closing
import errno
from hashlib import sha256
import json
import sqlite3

import pytest

from carr_library.ingest.file_pdf_ingest import FilePdfIngest
from carr_library.ingest.pipeline import Ingest
from carr_library.ingest.source_profiles import PdfProfile
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.streamed_text import TextProfile
from carr_library.storage.revisions import Page, Storage


def _source(root, route):
    source = root / ('source.pdf' if route == 'file-pdf' else 'source.txt')
    if route != 'file-pdf':
        source.write_bytes('Перший запис\r\n\fSecond exact passage'.encode('utf-8'))
        return source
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
    with source.open('wb') as output:
        writer.write(output)
    writer.close()
    return source


def _engine(journal, storage, route):
    if route == 'streamed':
        return StreamedTextIngest(journal, storage, profile=TextProfile())
    if route == 'file-pdf':
        return FilePdfIngest(journal, storage, profile=PdfProfile(1024**2))
    return Ingest(journal, storage)


def _checkpoints(ingest, job):
    rows = tuple(tuple(row) for row in ingest.db.execute(
        'SELECT ordinal,payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal', (job,)))
    assert len(rows) == 2
    assert all(ordinal == i and sha256(payload.encode('utf-8')).hexdigest() == digest
               for i, (ordinal, payload, digest) in enumerate(rows, 1))
    return rows


def _graph(storage):
    return {table: tuple(tuple(row) for row in storage.db.execute(f'SELECT * FROM {table} ORDER BY 1'))
            for table in ('revision', 'page', 'sealed', 'active', 'indexed')}


def _fault(monkeypatch, target, action):
    original_connect = sqlite3.connect

    class Fault(sqlite3.Connection):
        def commit(self):
            return action(self, super().commit)

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    return Fault


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('boundary', ['before', 'after', 'after-superseded'])
def test_catalog_acknowledgement_reports_durable_outcome(tmp_path, monkeypatch, route, kind, boundary):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'injected catalog acknowledgement') if kind == 'io'
               else InterruptedError('injected catalog acknowledgement'))
    armed, fired, late_stop = False, False, False

    def commit(connection, actual):
        nonlocal armed, fired, late_stop
        if not armed:
            return actual()
        armed, fired = False, True
        if boundary != 'before':
            actual()
            if boundary == 'after-superseded':
                storage.publish_revision('A', 'edition', 'newer', 'b' * 64, 'newer-config',
                                         [Page('New active source')])
            late_stop = True
        raise primary

    fault = _fault(monkeypatch, target, commit)
    with closing(Storage(target)) as storage:
        assert isinstance(storage.db, fault)
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            if boundary == 'before':
                if kind == 'stop' and route != 'ordinary':
                    result = ingest.run('A', job, tmp_path, source.name)
                    assert result['state'] == 'cancelled'
                else:
                    with pytest.raises(type(primary)) as caught:
                        ingest.run('A', job, tmp_path, source.name)
                    assert caught.value is primary
                assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
                assert ingest.inspect('A', job)['state'] == (
                    'cancelled' if kind == 'stop' and route != 'ordinary' else 'failed')
                ingest.retry('A', job)
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            else:
                result = ingest.run('A', job, tmp_path, source.name, cancelled=lambda: late_stop)
                assert result['state'] == ('superseded' if boundary == 'after-superseded' else 'complete')
                assert result['publication_recovered'] is True
                assert result['error'] is None
                assert result['completed'] == result['total'] == 2
            assert fired and not armed
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            graph = _graph(storage)
            storage.check()
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a committed source'))
            expected = 'superseded' if boundary == 'after-superseded' else 'complete'
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == expected
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('tamper', ['identity', 'page', 'seal'])
def test_acknowledgement_recovery_rejects_changed_catalog(tmp_path, monkeypatch, route, tamper):
    source = _source(tmp_path, route)
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = OSError(errno.EIO, 'injected catalog acknowledgement')
    armed, fired = False, False

    def commit(connection, actual):
        nonlocal armed, fired
        actual()
        if not armed:
            return
        armed, fired = False, True
        trigger = {'identity': 'revision_bu', 'page': 'page_bu', 'seal': 'sealed_bd'}[tamper]
        definition = connection.execute('SELECT sql FROM sqlite_master WHERE name=?', (trigger,)).fetchone()[0]
        connection.execute('DROP TRIGGER ' + trigger)
        if tamper == 'identity':
            connection.execute('UPDATE revision SET asset=? WHERE id=?', ('c' * 64, job))
        elif tamper == 'page':
            raw = 'Substituted but rehashed text'
            connection.execute('UPDATE page SET raw=?,digest=? WHERE revision=? AND ordinal=1',
                               (raw, sha256(raw.encode()).hexdigest(), job))
        else:
            connection.execute('DELETE FROM indexed')
            connection.execute('DELETE FROM active')
            connection.execute('DELETE FROM sealed WHERE revision=?', (job,))
        connection.execute(definition)
        raise primary

    _fault(monkeypatch, target, commit)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            with pytest.raises(OSError) as caught:
                ingest.run('A', job, tmp_path, source.name)
            assert caught.value is primary and fired
            assert ingest.inspect('A', job)['state'] == 'pending'
            assert _checkpoints(ingest, job) == checkpoints
            assert any('publication recovery' in note for note in primary.__notes__)
            assert not ingest.db.in_transaction and not storage.db.in_transaction


def test_ordinary_settlement_rereads_journal_after_outer_rollback(tmp_path, monkeypatch):
    source = _source(tmp_path, 'ordinary')
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = OSError(errno.EIO, 'injected catalog acknowledgement')
    original_connect = sqlite3.connect
    armed, catalog_fired, journal_changed = False, False, False

    class CatalogFault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, catalog_fired
            super().commit()
            if armed:
                armed, catalog_fired = False, True
                raise primary

    class JournalFault(sqlite3.Connection):
        def rollback(self):
            nonlocal journal_changed
            super().rollback()
            if catalog_fired and not journal_changed:
                journal_changed = True
                assert not self.in_transaction
                raw, = self.execute('SELECT payload FROM checkpoint WHERE job=? AND ordinal=1', (job,)).fetchone()
                value = json.loads(raw)
                value['raw_text'] = 'Changed after catalog COMMIT and journal rollback'
                raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                self.execute('UPDATE checkpoint SET payload=?,digest=? WHERE job=? AND ordinal=1',
                             (raw, sha256(raw.encode('utf-8')).hexdigest(), job))

    def connect(database, *args, **kwargs):
        if database in (target, journal):
            kwargs['factory'] = CatalogFault if database == target else JournalFault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(Ingest(journal, storage)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            with pytest.raises(OSError) as caught:
                ingest.run('A', job, tmp_path, source.name)
            assert caught.value is primary and catalog_fired and journal_changed
            assert ingest.inspect('A', job)['state'] == 'pending'
            changed = _checkpoints(ingest, job)
            assert changed != checkpoints and changed[1] == checkpoints[1]
            assert any('publication recovery' in note for note in primary.__notes__)
            stored = storage.db.execute('SELECT raw FROM page WHERE revision=? ORDER BY ordinal', (job,)).fetchall()
            assert '\f'.join(row[0] for row in stored).encode('utf-8') == source.read_bytes()
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_settlement_receipt_failure_keeps_primary_and_committed_state(tmp_path, monkeypatch, route, boundary):
    source = _source(tmp_path, route)
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = OSError(errno.EIO, 'injected catalog acknowledgement')
    secondary = OSError(errno.ENOSPC, 'injected settlement receipt')
    armed, catalog_fired, journal_fired = False, False, False

    def catalog_commit(connection, actual):
        nonlocal armed, catalog_fired
        actual()
        if armed:
            armed, catalog_fired = False, True
            raise primary

    def journal_commit(connection, actual):
        nonlocal journal_fired
        if catalog_fired and not journal_fired:
            row = connection.execute('SELECT state FROM job WHERE id=?', (job,)).fetchone()
            if row is not None and row[0] == 'complete':
                journal_fired = True
                if boundary == 'after':
                    actual()
                raise secondary
        return actual()

    _fault(monkeypatch, target, catalog_commit)
    _fault(monkeypatch, journal, journal_commit)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            with pytest.raises(OSError) as caught:
                ingest.run('A', job, tmp_path, source.name)
            assert caught.value is primary
            assert catalog_fired and journal_fired
            assert ingest.inspect('A', job)['state'] == ('complete' if boundary == 'after' else 'pending')
            assert any('publication recovery' in note for note in primary.__notes__)
            assert _checkpoints(ingest, job) == checkpoints
            graph = _graph(storage)
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('settlement must not replay publication'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
def test_application_reports_recovered_commit_before_late_cancellation(tmp_path, monkeypatch, route, kind):
    from carr_library.application import LibraryApp
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source publication')
    collection = app.create_collection(workspace, 'Selected sources')
    source = _source(tmp_path, route)
    original = source.read_bytes()
    primary = (OSError(errno.EIO, 'injected catalog acknowledgement') if kind == 'io'
               else InterruptedError('injected catalog acknowledgement'))
    fired, late_stop = False, False

    def commit(connection, actual):
        nonlocal fired, late_stop
        publishing = connection.execute('SELECT 1 FROM sealed').fetchone() is not None
        actual()
        if publishing and not fired:
            fired, late_stop = True, True
            raise primary

    _fault(monkeypatch, app.database, commit)
    profile = (PdfProfile(1024**2) if route == 'file-pdf' else TextProfile())
    options = {} if route == 'ordinary' else {'_source_profile': profile}
    result = app._import_file(workspace, source, title='Exact source',
        authors=('Synthetic author',), work_id='source-work', edition_id='source-edition',
        collections=(collection,), cancelled=lambda: late_stop, **options)
    assert fired and result['state'] == 'complete' and result['publication_recovered'] is True
    assert result['verified'] is (route != 'file-pdf')
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM page').fetchone()[0] == 2
        assert db.execute('SELECT revision FROM active').fetchone()[0] == result['id']
        assert db.execute('SELECT count(*) FROM catalog_membership WHERE collection=?',
                          (collection,)).fetchone()[0] == 1
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as journal:
        assert journal.execute('SELECT state,error FROM job WHERE id=?', (result['id'],)).fetchone() == ('complete', None)
    assert app.assets.resolve(result['asset']).read_bytes() == source.read_bytes() == original
    # The recovered flag belongs only to this completed attempt. A later
    # deliberate replay must still perform its own metadata/membership gate.
    late_stop = False
    additional = app.create_collection(workspace, 'Later selection')
    replay = app._import_file(workspace, source, title='Exact source',
        authors=('Synthetic author',), work_id='source-work', edition_id='source-edition',
        collections=(additional,), **options)
    assert replay['state'] == 'complete' and replay['id'] == result['id']
    assert not replay.get('publication_recovered')
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM catalog_membership').fetchone()[0] == 2
