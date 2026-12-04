"""Retain every native fault scenario from the merged catalog receipt donor.

Donor: PR #2136, e8352ccc370332d2e495bafe8f7424a7a209793f;
original test blob: 98af9b67a760ea229da5ed6ee18fb8be9ee2bdfa.
All 45 cases and their actual SQLite boundaries are preserved, including
OperationalError, an independent superseding Storage and malformed checkpoints.

The single reconciled implementation reports a fully verified committed import
as a successful terminal result with publication_recovered=True; the donor
instead raised its original acknowledgement error after saving that receipt.
An unverifiable catalog/checkpoint or failed recovery write keeps the original
exception and the pending/already committed journal state, without attempting a
secondary failed-status write. Assertions below reflect that outcome contract;
the publication, identity, immutability and no-replay requirements are unchanged.
"""
from contextlib import closing
import errno
import json
import sqlite3

import pytest

from carr_library.storage.revisions import Page, Storage
from carr_library.ingest.pipeline import canonical, digest
from tests.ingest.test_res12_terminal_receipt import _checkpoints, _engine, _graph, _source


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop', 'sqlite'])
@pytest.mark.parametrize('boundary', ['before', 'after', 'after-superseded'])
def test_catalog_commit_acknowledgement_retains_publication(tmp_path, monkeypatch, route, kind, boundary):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = {'io': OSError(errno.EIO, 'catalog commit acknowledgement'),
               'stop': InterruptedError('catalog commit acknowledgement'),
               'sqlite': sqlite3.OperationalError('catalog commit acknowledgement')}[kind]
    original_connect = sqlite3.connect
    armed, fired, cancelled = False, False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired, cancelled
            if armed:
                armed, fired = False, True
                if boundary != 'before':
                    super().commit()
                    if boundary == 'after-superseded':
                        # Another genuine catalog writer wins after our commit.
                        # Recovery may record history, but must not restore our head.
                        with closing(Storage(target)) as other:
                            other.publish_revision('A', 'edition', 'newer', 'b' * 64,
                                                   'later source', [Page('Later exact source')])
                if kind == 'stop':
                    cancelled = True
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
            steps = 1 if route == 'file-pdf' else 2
            pending = ingest.run('A', job, tmp_path, source.name, max_steps=steps)
            assert pending['state'] == 'pending'
            assert pending['completed'] == pending['total'] == steps
            checkpoints = _checkpoints(ingest, job)
            armed = True
            terminal = 'superseded' if boundary == 'after-superseded' else 'complete'
            try:
                if boundary != 'before':
                    result = ingest.run('A', job, tmp_path, source.name,
                                        cancelled=lambda: cancelled)
                    assert result['state'] == terminal
                    assert result['publication_recovered'] is True
                    assert result['recovered_publication'] is True
                    assert result['completed'] == result['total'] == steps
                    assert result['error'] is None
                elif kind == 'stop' and route != 'ordinary':
                    assert ingest.run('A', job, tmp_path, source.name,
                                      cancelled=lambda: cancelled)['state'] == 'cancelled'
                else:
                    with pytest.raises(type(primary)) as caught:
                        ingest.run('A', job, tmp_path, source.name, cancelled=lambda: cancelled)
                    assert caught.value is primary
            finally:
                armed = False
            assert fired
            expected = terminal if boundary != 'before' else (
                'cancelled' if kind == 'stop' and route != 'ordinary' else 'failed')
            assert ingest.inspect('A', job)['state'] == expected
            if boundary != 'before':
                assert ingest.inspect('A', job)['error'] is None
                assert result['state'] == ingest.inspect('A', job)['state']
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            with closing(original_connect(journal)) as independent:
                assert independent.execute('SELECT state FROM job WHERE id=?', (job,)).fetchone()[0] == expected
            graph = _graph(storage)
            storage.check()

    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            publish, calls = storage.publish_revision, []

            def tracked(*args, **kwargs):
                calls.append(args[2])
                return publish(*args, **kwargs)

            monkeypatch.setattr(storage, 'publish_revision', tracked)
            if boundary == 'before':
                ingest.retry('A', job)
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == terminal
            assert calls == ([job] if boundary == 'before' else [])
            if boundary != 'before':
                assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == (
                'newer' if boundary == 'after-superseded' else job)
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('changed', ['identity', 'page'])
def test_catalog_receipt_recovery_refuses_changed_publication(tmp_path, monkeypatch, route, changed):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = OSError(errno.EIO, 'catalog commit acknowledgement')
    original_connect = sqlite3.connect
    armed, fired, restore = False, False, None

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired, restore
            result = super().commit()
            if armed:
                armed, fired = False, True
                table, column = ('revision', 'asset') if changed == 'identity' else ('page', 'raw')
                trigger = table + '_bu'
                definition = self.execute('SELECT sql FROM sqlite_master WHERE name=?', (trigger,)).fetchone()[0]
                previous = self.execute(f'SELECT {column} FROM {table} ORDER BY 1 LIMIT 1').fetchone()[0]
                predicate = 'id=?' if changed == 'identity' else 'revision=? AND ordinal=1'
                self.execute('DROP TRIGGER ' + trigger)
                self.execute(f'UPDATE {table} SET {column}=? WHERE {predicate}',
                             ('f' * 64 if changed == 'identity' else 'Changed exact page', job))
                self.execute(definition)
                restore = (table, column, predicate, trigger, definition, previous)
                raise primary
            return result

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            ingest.run('A', job, tmp_path, source.name, max_steps=1 if route == 'file-pdf' else 2)
            checkpoints = _checkpoints(ingest, job)
            armed = True
            with pytest.raises(OSError) as caught:
                ingest.run('A', job, tmp_path, source.name)
            assert caught.value is primary and fired
            assert ingest.inspect('A', job)['state'] == 'pending'
            assert any('publication recovery could not be completed' in note for note in primary.__notes__)
            assert not any('durable publication receipt' in note for note in primary.__notes__)
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            table, column, predicate, trigger, definition, previous = restore
            storage.db.execute('DROP TRIGGER ' + trigger)
            storage.db.execute(f'UPDATE {table} SET {column}=? WHERE {predicate}', (previous, job))
            storage.db.execute(definition)
            storage.check()
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must recover without a second publication'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('journal_boundary', ['before', 'after'])
def test_catalog_recovery_receipt_error_retains_primary_and_durable_state(tmp_path, monkeypatch, route, journal_boundary):
    source = _source(tmp_path, route)
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = OSError(errno.EIO, 'catalog commit acknowledgement')
    secondary = OSError(errno.ENOSPC, 'journal recovery acknowledgement')
    original_connect = sqlite3.connect
    armed, receipt_armed, fired, receipt_fired = False, False, False, False

    class CatalogFault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, receipt_armed, fired
            result = super().commit()
            if armed:
                armed, receipt_armed, fired = False, True, True
                raise primary
            return result

    class JournalFault(sqlite3.Connection):
        def commit(self):
            nonlocal receipt_armed, receipt_fired
            if receipt_armed and self.execute('SELECT state FROM job WHERE id=?', (job,)).fetchone()[0] == 'complete':
                receipt_armed, receipt_fired = False, True
                if journal_boundary == 'after':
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
            ingest.run('A', job, tmp_path, source.name, max_steps=1 if route == 'file-pdf' else 2)
            checkpoints = _checkpoints(ingest, job)
            armed = True
            with pytest.raises(OSError) as caught:
                ingest.run('A', job, tmp_path, source.name)
            assert caught.value is primary and fired and receipt_fired
            assert ingest.inspect('A', job)['state'] == ('complete' if journal_boundary == 'after' else 'pending')
            assert any('publication recovery could not be completed' in note for note in primary.__notes__)
            assert _checkpoints(ingest, job) == checkpoints
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            graph = _graph(storage)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must retain the original catalog publication'))
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            storage.check()


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('corruption', ['missing-field', 'provenance-type'])
def test_catalog_recovery_corrupt_checkpoint_preserves_primary(tmp_path, monkeypatch, route, corruption):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = OSError(errno.EIO, 'catalog commit acknowledgement')
    original_connect = sqlite3.connect
    armed, recovering, changed = False, False, False

    def corrupt_released_journal():
        nonlocal recovering, changed
        recovering, changed = False, True
        # A separate writer can acquire the journal after the failed operation
        # releases it. A matching JSON digest cannot authorize a malformed row.
        with closing(original_connect(journal, isolation_level=None)) as other:
            value = json.loads(other.execute(
                'SELECT payload FROM checkpoint WHERE job=? AND ordinal=1', (job,)).fetchone()[0])
            if corruption == 'missing-field':
                del value['physical_index']
            else:
                value['provenance'] = []
            payload = canonical(value)
            other.execute('UPDATE checkpoint SET payload=?, digest=? WHERE job=? AND ordinal=1',
                          (payload, digest(payload), job))

    class CatalogFault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, recovering
            result = super().commit()
            if armed:
                armed, recovering = False, True
                if route != 'ordinary':
                    corrupt_released_journal()
                raise primary
            return result

    class JournalFault(sqlite3.Connection):
        def rollback(self):
            result = super().rollback()
            if recovering:
                corrupt_released_journal()
            return result

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = CatalogFault
        elif database == journal:
            kwargs['factory'] = JournalFault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage, closing(_engine(journal, storage, route)) as ingest:
        job = ingest.start('A', 'edition', tmp_path, source.name)
        ingest.run('A', job, tmp_path, source.name, max_steps=1 if route == 'file-pdf' else 2)
        armed = True
        with pytest.raises(OSError) as caught:
            ingest.run('A', job, tmp_path, source.name)
        assert caught.value is primary and changed
        assert ingest.inspect('A', job)['state'] == 'pending'
        assert any('publication recovery could not be completed' in note for note in primary.__notes__)
        assert not any('durable publication receipt' in note for note in primary.__notes__)
        assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
        assert storage.db.execute('SELECT 1 FROM sealed WHERE revision=?', (job,)).fetchone()
        assert not ingest.db.in_transaction and not storage.db.in_transaction
        with closing(original_connect(journal)) as independent:
            assert independent.execute('SELECT state FROM job WHERE id=?', (job,)).fetchone()[0] == 'pending'
        assert source.read_bytes() == original
        storage.check()

