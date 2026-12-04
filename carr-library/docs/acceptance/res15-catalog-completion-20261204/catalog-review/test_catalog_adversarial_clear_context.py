"""Independent actual-SQLite review probes; synthetic fixtures only."""
from contextlib import closing, contextmanager
import errno
import sqlite3

import pytest

from carr_library.storage.revisions import Storage, Page
from tests.ingest.test_res12_catalog_commit import _source, _engine, _checkpoints, _graph


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('scenario', ['newer_active', 'transient_read', 'corrupt_checkpoint'])
def test_catalog_error_adversarial_review(tmp_path, monkeypatch, route, kind, scenario):
    source, steps = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'independent committed catalog acknowledgement')
               if kind == 'io' else InterruptedError('independent committed stop'))
    original_connect = sqlite3.connect
    armed = fired = read_failed = corrupted = False
    storage = None

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            if armed:
                armed, fired = False, True
                super().commit()
                if scenario == 'newer_active':
                    storage.publish_revision('A', 'edition', 'newer-revision', 'b' * 64,
                                             '{"review":"newer"}', [Page('Newer exact publication')])
                raise primary
            return super().commit()

        def execute(self, sql, *args, **kwargs):
            nonlocal read_failed
            if (scenario == 'transient_read' and fired and not read_failed
                    and sql.startswith('SELECT ') and 'FROM revision WHERE id=' in sql):
                read_failed = True
                raise sqlite3.OperationalError('independent transient catalog read')
            return super().execute(sql, *args, **kwargs)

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
                if scenario == 'corrupt_checkpoint' and fired and not corrupted:
                    assert not ingest.db.in_transaction
                    corrupted = True
                    ingest.db.execute('UPDATE checkpoint SET digest=? WHERE job=? AND ordinal=1',
                                      ('0' * 64, job))
                with original_transaction():
                    yield

            monkeypatch.setattr(ingest, 'transaction', transaction)
            armed = True
            with pytest.raises(type(primary)) as caught:
                ingest.run('A', job, tmp_path, source.name,
                           cancelled=lambda: fired and kind == 'stop')
            assert caught.value is primary
            assert fired
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            if scenario == 'newer_active':
                assert ingest.inspect('A', job)['state'] == 'superseded'
                assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == 'newer-revision'
                assert _checkpoints(ingest, job) == checkpoints
                assert len(_graph(storage)['revision']) == 2
            else:
                assert ingest.inspect('A', job)['state'] == 'pending'
                assert any('could not be reconciled' in note for note in primary.__notes__)
                assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
                assert len(_graph(storage)['revision']) == 1
                if scenario == 'transient_read':
                    assert read_failed
                    assert _checkpoints(ingest, job) == checkpoints
                else:
                    assert corrupted
                    assert ingest.db.execute('SELECT digest FROM checkpoint WHERE job=? AND ordinal=1',
                                             (job,)).fetchone()[0] == '0' * 64
                    # Repair the deliberately corrupted synthetic journal to
                    # prove deterministic replay, never alter catalog pages.
                    ingest.db.execute('UPDATE checkpoint SET digest=? WHERE job=? AND ordinal=1',
                                      (checkpoints[0][2], job))
            graph = _graph(storage)
            storage.check()
    primary.__context__ = None
    import gc
    gc.collect()
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a durable revision'))
            expected = 'superseded' if scenario == 'newer_active' else 'complete'
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == expected
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()
