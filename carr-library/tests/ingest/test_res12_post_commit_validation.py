"""A failed post-publication integrity-check COMMIT must retain durable pages."""
from contextlib import closing
import errno
import importlib.util
from pathlib import Path
import sqlite3

import pytest

from carr_library.storage.revisions import Storage

fixture_spec = importlib.util.spec_from_file_location('_res12_terminal_receipt_fixture',
    Path(__file__).resolve().with_name('test_res12_terminal_receipt.py'))
terminal_fixture = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(terminal_fixture)
_source = terminal_fixture._source
_engine = terminal_fixture._engine
_checkpoints = terminal_fixture._checkpoints
_graph = terminal_fixture._graph


@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_post_publication_check_commit_reconciles_exact_revision(tmp_path, monkeypatch, kind, boundary):
    source = _source(tmp_path, 'ordinary')
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = (OSError(errno.EIO, 'integrity-check COMMIT acknowledgement') if kind == 'io'
               else InterruptedError('integrity-check COMMIT acknowledgement'))
    original_connect = sqlite3.connect
    armed, catalog_commits = False, 0

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, catalog_commits
            if armed:
                catalog_commits += 1
                # The first COMMIT publishes the revision. The second belongs
                # to the ordinary route's subsequent Storage.check().
                if catalog_commits == 2:
                    armed = False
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
        with closing(_engine(journal, storage, 'ordinary')) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name, max_steps=2)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            result = ingest.run('A', job, tmp_path, source.name)
            assert result['state'] == 'complete' and result['publication_recovered'] is True
            assert result['completed'] == result['total'] and result['error'] is None
            assert catalog_commits == 2 and not armed
            assert ingest.inspect('A', job)['state'] == 'complete'
            assert ingest.inspect('A', job)['error'] is None
            assert not storage.db.in_transaction and not ingest.db.in_transaction
            assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            graph = _graph(storage)
            storage.check()

    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, 'ordinary')) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a committed revision'))
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()
