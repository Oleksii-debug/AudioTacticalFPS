"""Canonical pure Stop remains responsive through actual merged backup reads."""
from threading import Event

import pytest

from carr_library import backup_merge as merge
from carr_library.application import LibraryApp
from tests.storage.test_backup_merge import forks, args, apply, preview, tree_bytes
from tests.ui.test_backup_merge_dialog import wx, frame_for, choose_inputs
from carr_library.ui import backup_merge_dialog as ui


@pytest.mark.parametrize('explicit_stop', [False, True])
def test_content_queries_stay_separate_across_actual_backup_calls(forks, monkeypatch, explicit_stop):
    observed, forwarded, stopped = [], [], Event()
    before = [tree_bytes(path) for path in forks['folders']]
    def observe():
        observed.append(True)
        return False
    for name in ('create_backup', 'verify_backup', 'restore_backup'):
        original = getattr(merge.backup, name)
        def checked(*values, _original=original, **options):
            pure = options['content_cancelled']
            previous = len(observed)
            assert pure() is False
            assert len(observed) == previous
            forwarded.append(_original.__name__)
            return _original(*values, **options)
        monkeypatch.setattr(merge.backup, name, checked)
    options = dict(cancelled=observe)
    if explicit_stop:
        options['content_cancelled'] = stopped.is_set
    review = merge.preview_merge(*args(forks), **options)
    receipt = apply(forks, review, **options)
    assert observed and forwarded.count('restore_backup') == 5
    assert forwarded.count('create_backup') == forwarded.count('verify_backup') == 1
    assert receipt['verified'] and receipt['execution_resumed'] is False
    restored = LibraryApp(forks['destination'])
    assert restored.evidence(forks['workspace'], forks['topic'])[0].note == 'second note Ω'
    assert [tree_bytes(path) for path in forks['folders']] == before


@pytest.mark.parametrize('explicit_stop', [False, True])
def test_pure_stop_is_forwarded_to_private_input_verification(forks, monkeypatch, explicit_stop):
    stopped, observed = Event(), []
    before = [tree_bytes(path) for path in forks['folders']]
    original = merge.backup.restore_backup
    def observe():
        observed.append(True)
        return False
    def restore(*values, **options):
        pure = options['content_cancelled']
        assert pure() is False
        previous = len(observed)
        stopped.set()
        assert pure() is True
        assert len(observed) == previous
        return original(*values, **options)
    monkeypatch.setattr(merge.backup, 'restore_backup', restore)
    options = (dict(cancelled=observe, content_cancelled=stopped.is_set) if explicit_stop
               else dict(cancelled=stopped.is_set))
    with pytest.raises(InterruptedError):
        merge.preview_merge(*args(forks), **options)
    assert stopped.is_set() and not forks['destination'].exists()
    assert [tree_bytes(path) for path in forks['folders']] == before


def test_native_action_forwards_its_owned_pure_query_to_both_operations(forks, wx, monkeypatch):
    frame = frame_for(forks, 'en', monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    queries = []
    for name in ('preview_merge', 'merge_backups'):
        original = getattr(ui, name)
        def checked(*values, _original=original, **options):
            pure = options['content_cancelled']
            assert pure is options['cancelled'] and pure() is False
            queries.append(pure)
            return _original(*values, **options)
        monkeypatch.setattr(ui, name, checked)
    def select(dialog):
        dialog.choice.SetSelection(2)
        dialog.choice.callbacks[wx.EVT_CHOICE](None)
        dialog.merge.callbacks[wx.EVT_BUTTON](None)
        return dialog.modal_result
    wx.inspect = select
    ui.show_merge_backups(frame)
    _, operation, done = frame.jobs[0]
    done(operation())
    _, operation, done = frame.jobs[1]
    receipt = operation()
    done(receipt)
    assert len(queries) == 2 and receipt['verified']
    frame.cancel_event.set()
    assert all(query() is True for query in queries)


@pytest.mark.parametrize('phase', [
    'pre-stop', 'first-setup', 'second-open', 'second-setup', 'read', 'close-only', 'late-stop', 'late-stop-close-error', 'read-late-stop', 'read-late-stop-close-error', 'success',
])
def test_pending_merge_preview_sqlite_settlement(tmp_path, monkeypatch, phase):
    import sqlite3
    from contextlib import closing
    from carr_library import backup_merge_pending as pending

    paths = [tmp_path / (side + '.sqlite') for side in ('first', 'second')]
    for path, state in zip(paths, ('queued', 'failed')):
        with closing(sqlite3.connect(path)) as db:
            db.executescript(pending.pending_backup._SCHEMA)
            db.execute('INSERT INTO job VALUES (?,?,?,?,?,?,?,?,?)',
                       ('job', 'workspace', 'edition', 'asset', '{}', 1, None, state, None))
            db.execute('INSERT INTO checkpoint VALUES (?,?,?,?)', ('job', 0, '{}', 'digest'))
            db.commit()
    before = [path.read_bytes() for path in paths]
    expected = pending.preview(*paths)
    assert expected['tables']['job'] == {'first': 1, 'second': 1, 'merged': 1}
    assert expected['tables']['checkpoint'] == {'first': 1, 'second': 1, 'merged': 1}
    assert not expected['blockers'] and len(expected['conflicts']) == 1
    assert expected['conflicts'][0]['second_preview'] == {'state': 'failed'}
    real_connect = sqlite3.connect
    opened, closed, connections = [], [], []
    primary = sqlite3.OperationalError('injected primary query failure')
    cleanup = [OSError('first cleanup'), sqlite3.OperationalError('second cleanup')]
    stopped = phase == 'pre-stop'

    class FaultyConnection:
        def __init__(self, connection, index):
            self.connection, self.index = connection, index

        @property
        def row_factory(self):
            return self.connection.row_factory

        @row_factory.setter
        def row_factory(self, value):
            self.connection.row_factory = value

        def execute(self, sql, *args):
            if (sql == 'PRAGMA trusted_schema=OFF' and
                    phase == ('first-setup' if self.index == 0 else 'second-setup')):
                raise primary
            if phase in ('read', 'read-late-stop', 'read-late-stop-close-error') and self.index == 0 and sql.startswith('SELECT'):
                raise primary
            return self.connection.execute(sql, *args)

        def close(self):
            nonlocal stopped
            closed.append(self.index)
            self.connection.close()
            if phase in ('late-stop', 'read-late-stop') and self.index == 0:
                stopped = True
            if phase in ('late-stop-close-error', 'read-late-stop-close-error') and self.index == 0:
                stopped = True
                raise cleanup[self.index]
            if phase in ('first-setup', 'second-open', 'second-setup', 'read', 'close-only'):
                raise cleanup[self.index]

    def connect(database, *args, **kwargs):
        index = paths.index(next(path for path in paths if path.as_uri() + '?mode=ro' == str(database)))
        if phase == 'second-open' and index == 1:
            raise primary
        db = real_connect(database, *args, **kwargs)
        connections.append(db)
        opened.append(index)
        return FaultyConnection(db, index)

    try:
        with monkeypatch.context() as patcher:
            patcher.setattr(sqlite3, 'connect', connect)
            if phase in ('pre-stop', 'late-stop', 'late-stop-close-error', 'read-late-stop', 'read-late-stop-close-error'):
                with pytest.raises(InterruptedError) as caught:
                    pending.preview(*paths, cancelled=lambda: stopped)
                if phase in ('late-stop-close-error', 'read-late-stop-close-error'):
                    assert any('Merge SQLite connection close also failed' in note
                               for note in caught.value.__notes__)
                if phase in ('read-late-stop', 'read-late-stop-close-error'):
                    assert any('Merge SQLite connection operation also failed (OperationalError)' in note
                               for note in caught.value.__notes__)
            elif phase in ('first-setup', 'second-open', 'second-setup', 'read', 'close-only'):
                with pytest.raises(sqlite3.OperationalError) as caught:
                    pending.preview(*paths, cancelled=lambda: stopped)
                assert caught.value is (cleanup[1] if phase == 'close-only' else primary)
                count = 1 if phase in ('first-setup', 'second-open', 'close-only') else 2
                assert sum('close also failed' in note for note in caught.value.__notes__) == count
            else:
                assert pending.preview(*paths, cancelled=lambda: stopped) == expected
            owners = ([] if phase == 'pre-stop' else [0] if phase in ('first-setup', 'second-open', 'close-only') else [0, 1])
            assert opened == owners and closed == list(reversed(owners))
            for db in connections:
                with pytest.raises(sqlite3.ProgrammingError):
                    db.execute('SELECT 1')
    finally:
        # Keep the failing baseline itself from leaking handles on Windows.
        for db in connections:
            db.close()
    assert [path.read_bytes() for path in paths] == before
    assert pending.preview(*paths) == expected
    for path in paths:
        with closing(sqlite3.connect(path)) as db:
            assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)


def test_catalog_preview_late_stop_then_real_merge_and_reopen(forks, monkeypatch):
    from carr_library import backup_merge_catalog as catalog

    paths = [app.database for app in forks['apps']]
    before = [tree_bytes(path) for path in forks['folders']]
    expected = catalog.preview(*paths)
    stopped, closed = Event(), []
    read = catalog.read_database

    class ClosingConnection:
        def __init__(self, db, path):
            self.db, self.path = db, path

        def __getattr__(self, name):
            return getattr(self.db, name)

        def close(self):
            self.db.close()
            closed.append(self.path)
            if self.path == paths[0]:
                stopped.set()

    with monkeypatch.context() as patcher:
        patcher.setattr(catalog, 'read_database',
                        lambda path: ClosingConnection(read(path), path))
        with pytest.raises(InterruptedError):
            catalog.preview(*paths, cancelled=stopped.is_set)
    assert closed == list(reversed(paths))
    assert not forks['destination'].exists()
    assert catalog.preview(*paths) == expected
    review = preview(forks)
    receipt = apply(forks, review)
    assert receipt['verified'] and not receipt['execution_resumed']
    restored = LibraryApp(forks['destination'])
    assert restored.evidence(forks['workspace'], forks['topic'])[0].note == 'second note Ω'
    assert [tree_bytes(path) for path in forks['folders']] == before


def test_catalog_preview_late_stop_and_close_error_preserve_stop_then_retry(forks, monkeypatch):
    from carr_library import backup_merge_catalog as catalog

    paths = [app.database for app in forks['apps']]
    before = [tree_bytes(path) for path in forks['folders']]
    expected = catalog.preview(*paths)
    stopped, closed = Event(), []
    read = catalog.read_database

    class ClosingConnection:
        def __init__(self, db, path):
            self.db, self.path = db, path

        def __getattr__(self, name):
            return getattr(self.db, name)

        def close(self):
            self.db.close()
            closed.append(self.path)
            if self.path == paths[0]:
                stopped.set()
                raise OSError('injected catalog close failure')

    with monkeypatch.context() as patcher:
        patcher.setattr(catalog, 'read_database',
                        lambda path: ClosingConnection(read(path), path))
        with pytest.raises(InterruptedError) as caught:
            catalog.preview(*paths, cancelled=stopped.is_set)
    assert any('Merge SQLite connection close also failed' in note
               for note in caught.value.__notes__)
    assert closed == list(reversed(paths))
    assert not forks['destination'].exists()
    assert [tree_bytes(path) for path in forks['folders']] == before
    assert catalog.preview(*paths) == expected
