"""Independent retained-exception lock check against the accepted source."""
from contextlib import closing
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


@pytest.mark.parametrize('route', ['ordinary', 'streamed', 'file-pdf'])
def test_corrupt_replay_releases_read_locks_with_traceback_retained(tmp_path, monkeypatch, route):
    source = _source(tmp_path, route)
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    retained = None
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            checkpoints, graph = _checkpoints(ingest, job), _graph(storage)
            with ingest.transaction():
                ingest.db.execute('UPDATE checkpoint SET digest=? WHERE job=? AND ordinal=1',
                                  ('0' * 64, job))
            try:
                ingest.run('A', job, tmp_path, source.name)
            except Exception as error:
                retained = error
            else:
                pytest.fail('corrupt persisted checkpoint was accepted')
            assert retained.__traceback__ is not None
            assert not storage.db.in_transaction and not ingest.db.in_transaction
    # Keep the error and all its frames alive while a genuinely new writer
    # requires the exclusive database lock. Connection.close alone must not
    # leave prepared read statements holding SQLite shared locks.
    for path in (target, journal):
        with closing(sqlite3.connect(path, isolation_level=None, timeout=0.1)) as writer:
            writer.execute('BEGIN EXCLUSIVE')
            writer.rollback()
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            with ingest.transaction():
                ingest.db.execute('UPDATE checkpoint SET digest=? WHERE job=? AND ordinal=1',
                                  (checkpoints[0][2], job))
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('accepted revision must not be republished'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert retained.__traceback__ is not None
