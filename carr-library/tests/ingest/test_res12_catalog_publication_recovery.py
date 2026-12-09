"""Reconcile real catalog COMMIT acknowledgement failures before returning."""
from contextlib import closing
import errno
import importlib.util
from pathlib import Path
from hashlib import sha256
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


ROUTES = ['ordinary', 'streamed', 'file-pdf']


def _failure(kind):
    return (OSError(errno.EIO, 'injected catalog acknowledgement') if kind == 'io'
            else InterruptedError('injected catalog acknowledgement'))


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('kind', ['io', 'stop'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_catalog_commit_acknowledgement_is_classified_immediately(
        tmp_path, monkeypatch, route, kind, boundary):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = _failure(kind)
    original_connect = sqlite3.connect
    armed, fired = False, False

    class Fault(sqlite3.Connection):
        def commit(self):
            nonlocal armed, fired
            if armed:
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
            job = ingest.start('A', 'edition', tmp_path, source.name)
            steps = 1 if route == 'file-pdf' else 2
            assert ingest.run('A', job, tmp_path, source.name, max_steps=steps)['state'] == 'pending'
            checkpoints = _checkpoints(ingest, job)
            armed = True
            if boundary == 'before' and kind == 'stop' and route != 'ordinary':
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'cancelled'
            elif boundary == 'after':
                result = ingest.run('A', job, tmp_path, source.name)
                assert result['state'] == 'complete' and result['publication_recovered'] is True
                assert result['completed'] == result['total'] and result['error'] is None
            else:
                with pytest.raises(type(primary)) as caught:
                    ingest.run('A', job, tmp_path, source.name)
                assert caught.value is primary
            assert fired and not armed
            expected = ('complete' if boundary == 'after' else
                        'cancelled' if kind == 'stop' and route != 'ordinary' else 'failed')
            assert ingest.inspect('A', job)['state'] == expected
            if boundary == 'after':
                assert ingest.inspect('A', job)['error'] is None
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == (boundary == 'after')
            graph = _graph(storage)
            storage.check()
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            if boundary == 'after':
                monkeypatch.setattr(storage, 'publish_revision',
                                    lambda *a, **k: pytest.fail('must not republish a committed revision'))
            else:
                ingest.retry('A', job)
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            if boundary == 'after':
                assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            storage.check()


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('kind', ['io', 'stop'])
def test_failed_acknowledgement_retains_newer_active_revision(tmp_path, monkeypatch, route, kind):
    source = _source(tmp_path, route)
    replacement = _source(tmp_path, route, replacement=True)
    journal, target = tmp_path / 'imports.sqlite', tmp_path / 'catalog.sqlite'
    primary = _failure(kind)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            steps = 1 if route == 'file-pdf' else 2
            ingest.run('A', job, tmp_path, source.name, max_steps=steps)
            checkpoints = _checkpoints(ingest, job)
            publish = storage.publish_revision
            newer = None

            def committed(*args, **kwargs):
                nonlocal newer
                publish(*args, **kwargs)
                # Another complete publisher advances the edition before this
                # operation receives its original COMMIT acknowledgement.
                monkeypatch.setattr(storage, 'publish_revision', publish)
                with closing(_engine(tmp_path / 'newer.sqlite', storage, route)) as other:
                    newer = other.start('A', 'edition', tmp_path, replacement.name)
                    assert other.run('A', newer, tmp_path, replacement.name)['state'] == 'complete'
                raise primary

            monkeypatch.setattr(storage, 'publish_revision', committed)
            result = ingest.run('A', job, tmp_path, source.name)
            assert result['state'] == 'superseded' and result['publication_recovered'] is True
            assert result['completed'] == result['total'] and result['error'] is None
            assert ingest.inspect('A', job)['state'] == 'superseded'
            assert ingest.inspect('A', job)['error'] is None
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == newer
            assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 2
            graph = _graph(storage)
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must retain historical committed revision'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'superseded'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            storage.check()


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('fault', ['checkpoint', 'identity', 'index', 'open', 'invalidated', 'closed'])
def test_unverifiable_catalog_never_produces_a_success_receipt(tmp_path, monkeypatch, route, fault):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    primary = _failure('io')
    with closing(Storage(tmp_path / 'catalog.sqlite')) as storage:
        with closing(_engine(tmp_path / 'imports.sqlite', storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            publish = storage.publish_revision
            producer = importlib.import_module(type(ingest).__module__)
            settle = producer.settle_publication_error
            published, changed = False, False

            def committed(*args, **kwargs):
                nonlocal published
                publish(*args, **kwargs)
                published = True
                raise primary

            def changed_boundary(*args, **kwargs):
                nonlocal changed
                # The producer has rolled back its journal transaction. Inject
                # before the recovery helper checks catalog transaction state
                # or rereads the current identity and publication receipt.
                assert published and not changed
                assert not ingest.db.in_transaction
                changed = True
                if fault == 'checkpoint':
                    payload = '{}'
                    ingest.db.execute('UPDATE checkpoint SET payload=?,digest=? WHERE job=? AND ordinal=1',
                        (payload, sha256(payload.encode()).hexdigest(), job))
                elif fault == 'identity':
                    ingest.db.execute('UPDATE job SET edition=? WHERE id=?', ('changed-edition', job))
                elif fault == 'index':
                    storage.db.execute('DELETE FROM indexed')
                elif fault == 'open':
                    storage.db.execute('BEGIN IMMEDIATE')
                elif fault == 'invalidated':
                    storage._revision_transaction_failed = True
                else:
                    storage.db.close()
                return settle(*args, **kwargs)

            monkeypatch.setattr(storage, 'publish_revision', committed)
            monkeypatch.setattr(producer, 'settle_publication_error', changed_boundary)
            try:
                with pytest.raises(OSError) as caught:
                    ingest.run('A', job, tmp_path, source.name)
                assert caught.value is primary
                assert published and changed
                assert ingest.inspect('A', job)['state'] == 'pending'
                assert any('publication recovery could not be completed' in note for note in primary.__notes__)
                assert not ingest.db.in_transaction
                assert source.read_bytes() == original
                if fault == 'open':
                    assert storage.db.in_transaction  # The failure handler does not own it.
            finally:
                if fault == 'open':
                    storage.db.rollback()
                if fault == 'invalidated':
                    storage._revision_transaction_failed = False


@pytest.mark.parametrize('route', ROUTES)
def test_stop_arriving_after_catalog_commit_cannot_cancel_accepted_rows(tmp_path, monkeypatch, route):
    source = _source(tmp_path, route)
    primary = _failure('stop')
    stopped = False
    with closing(Storage(tmp_path / 'catalog.sqlite')) as storage:
        with closing(_engine(tmp_path / 'imports.sqlite', storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            publish = storage.publish_revision

            def committed(*args, **kwargs):
                nonlocal stopped
                publish(*args, **kwargs)
                stopped = True
                raise primary

            monkeypatch.setattr(storage, 'publish_revision', committed)
            caller_cancelled = lambda: stopped
            prior_cancelled = ingest._cancelled if route == 'file-pdf' else None
            result = ingest.run('A', job, tmp_path, source.name, cancelled=caller_cancelled)
            assert result['state'] == 'complete' and result['publication_recovered'] is True
            assert result['completed'] == result['total'] and result['error'] is None
            assert ingest.inspect('A', job)['state'] == 'complete'
            assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
            if route == 'file-pdf':
                # The caller still observes Stop, but its callback must not leak into a later attempt.
                assert caller_cancelled() is True
                assert ingest._cancelled is prior_cancelled
                assert ingest._cancelled() is False
            storage.check()


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_reconciliation_receipt_failure_keeps_original_catalog_error(tmp_path, monkeypatch, route, boundary):
    source = _source(tmp_path, route)
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = _failure('io')
    secondary = sqlite3.OperationalError('private secondary receipt failure')
    original_connect = sqlite3.connect
    catalog_armed = receipt_armed = receipt_fired = False

    class CatalogFault(sqlite3.Connection):
        def commit(self):
            nonlocal catalog_armed, receipt_armed
            result = super().commit()
            if catalog_armed:
                catalog_armed, receipt_armed = False, True
                raise primary
            return result

    class ReceiptFault(sqlite3.Connection):
        def commit(self):
            nonlocal receipt_armed, receipt_fired
            if receipt_armed:
                state = self.execute('SELECT state FROM job').fetchone()[0]
                if state == 'complete':
                    receipt_armed, receipt_fired = False, True
                    if boundary == 'after':
                        super().commit()
                    raise secondary
            return super().commit()

    def connect(database, *args, **kwargs):
        if database in (target, journal):
            kwargs['factory'] = CatalogFault if database == target else ReceiptFault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            steps = 1 if route == 'file-pdf' else 2
            ingest.run('A', job, tmp_path, source.name, max_steps=steps)
            checkpoints = _checkpoints(ingest, job)
            catalog_armed = True
            with pytest.raises(OSError) as caught:
                ingest.run('A', job, tmp_path, source.name)
            assert caught.value is primary
            assert receipt_fired and not receipt_armed
            assert any('publication recovery could not be completed' in note for note in primary.__notes__)
            assert all(str(secondary) not in note for note in primary.__notes__)
            assert ingest.inspect('A', job)['state'] == ('complete' if boundary == 'after' else 'pending')
            assert _checkpoints(ingest, job) == checkpoints
            assert not ingest.db.in_transaction and not storage.db.in_transaction
            graph = _graph(storage)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must recover exact accepted publication'))
            assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            storage.check()


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('kind', ['io', 'stop'])
def test_persistent_catalog_acknowledgement_failure_requires_reopen(tmp_path, monkeypatch, route, kind):
    source = _source(tmp_path, route)
    original = source.read_bytes()
    target, journal = tmp_path / 'catalog.sqlite', tmp_path / 'imports.sqlite'
    primary = _failure(kind)
    original_connect = sqlite3.connect
    armed, failed_commits = False, 0

    class PersistentFault(sqlite3.Connection):
        def commit(self):
            nonlocal failed_commits
            result = super().commit()
            if armed:
                # Both the publication and the subsequent integrity-check
                # COMMIT lose their acknowledgement. The latter must not be
                # treated as successful verification of the former.
                failed_commits += 1
                raise primary
            return result

    def connect(database, *args, **kwargs):
        if database == target:
            kwargs['factory'] = PersistentFault
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', connect)
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            job = ingest.start('A', 'edition', tmp_path, source.name)
            steps = 1 if route == 'file-pdf' else 2
            ingest.run('A', job, tmp_path, source.name, max_steps=steps)
            checkpoints = _checkpoints(ingest, job)
            armed = True
            try:
                with pytest.raises(type(primary)) as caught:
                    ingest.run('A', job, tmp_path, source.name)
                assert caught.value is primary
                assert failed_commits == 2
                assert any('publication recovery could not be completed' in note for note in primary.__notes__)
                expected = 'pending'
                assert ingest.inspect('A', job)['state'] == expected
                assert not ingest.db.in_transaction and not storage.db.in_transaction
                assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
                assert storage.db.execute('SELECT revision FROM active').fetchone()[0] == job
                assert _checkpoints(ingest, job) == checkpoints
                assert source.read_bytes() == original
                graph = _graph(storage)
            finally:
                armed = False
    with closing(Storage(target)) as storage:
        with closing(_engine(journal, storage, route)) as ingest:
            monkeypatch.setattr(storage, 'publish_revision',
                                lambda *a, **k: pytest.fail('must not republish a durable unacknowledged revision'))
            for _ in range(2):
                assert ingest.run('A', job, tmp_path, source.name)['state'] == 'complete'
            assert _graph(storage) == graph
            assert _checkpoints(ingest, job) == checkpoints
            assert source.read_bytes() == original
            assert failed_commits == 2
            storage.check()
