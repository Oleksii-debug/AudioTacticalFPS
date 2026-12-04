"""Real postpublication integrity-COMMIT faults and corruption controls.

These twelve independent PR #2139 comparison cases retain the exact SQLite
faults, source/checkpoint invariants and fail-closed corrupted-index checks.
Verified healthy publication returns completion in this implementation; failed
verification retains the original exception and an unresolved journal receipt.
"""
from contextlib import closing
import errno
import sqlite3
import pytest
from carr_library.application import _CatalogPublisher
from carr_library.catalog.intake import snapshot
from carr_library.catalog.registration import Registration
from carr_library.ingest.pipeline import Ingest
from carr_library.storage.revisions import Storage
from tests.ingest.test_res12_terminal_receipt import _source, _checkpoints, _graph

@pytest.mark.parametrize('corrupt', [False, True], ids=['healthy', 'corrupt-index'])
@pytest.mark.parametrize('publisher_schema', [None, 5, 6])
@pytest.mark.parametrize('kind', ['io', 'stop'])
def test_catalog_check_acknowledgement_settles_only_verified_publication(tmp_path, monkeypatch, publisher_schema, kind, corrupt):
    source = _source(tmp_path, 'ordinary')
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = OSError(errno.EIO, 'postpublication check acknowledgement') if kind == 'io' else InterruptedError('postpublication check acknowledgement')
    original_connect = sqlite3.connect
    armed, catalog_commits = False, 0
    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal catalog_commits
            result = super().commit()
            if armed:
                catalog_commits += 1
                if catalog_commits == 2:
                    if corrupt:
                        # Make a real committed integrity violation after the
                        # first check. Recovery must validate current rows.
                        self.execute('DELETE FROM indexed')
                    raise primary
            return result
    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = Fault
        return original_connect(database, *args, **kwargs)
    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target, **({} if publisher_schema is None else {'schema_version': publisher_schema}))) as storage:
        publisher = storage
        if publisher_schema is not None:
            with storage.transaction():
                storage.db.execute('INSERT INTO workspace VALUES(?)', ('A',))
                storage.db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', ('A', 'Workspace'))
            asset = snapshot(tmp_path, source.name)
            publisher = _CatalogPublisher(storage, Registration('work', 'edition', asset.manifest(), 'Title'))
        with closing(Ingest(journal, publisher)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            if corrupt:
                with pytest.raises(type(primary)) as caught:
                    ingest.run('A', job, tmp_path, source.name)
                assert caught.value is primary
            else:
                result = ingest.run('A', job, tmp_path, source.name)
                assert result['state'] == 'complete'
                assert result['publication_recovered'] is True
                assert result['recovered_publication'] is True
                assert result['completed'] == result['total'] == len(checkpoints)
                assert result['error'] is None
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            if corrupt:
                assert ingest.inspect('A', job)['state'] not in ('complete', 'superseded')
                assert storage.db.execute('SELECT count(*) FROM indexed').fetchone()[0] == 0
                with pytest.raises(ValueError):
                    storage.check()
                assert not storage.db.in_transaction
            else:
                assert ingest.inspect('A', job)['state'] == 'complete'
                assert ingest.inspect('A', job)['error'] is None
                graph = _graph(storage)
                monkeypatch.setattr(publisher, 'publish_revision', lambda *a, **k: pytest.fail('must not republish committed source'))
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
                assert _graph(storage) == graph
                storage.check()
