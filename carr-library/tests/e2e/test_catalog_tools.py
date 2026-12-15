"""The native tools' public LibraryApp services share real scoped source data."""
import csv
import io
import json

import pytest

import carr_library.application as application_module
from carr_library.application import LibraryApp
from carr_library.catalog import catalog_reports
from carr_library.catalog.ris_preview import preview_ris
from carr_library.library_backup import create_backup, restore_backup
from carr_library.research import export_file


def seed(tmp_path):
    app = LibraryApp(tmp_path / 'private-library')
    workspace = app.create_workspace('Academic workflow')
    collection = app.create_collection(workspace, 'Selected sources')
    topic = app.create_topic(workspace, 'Review question')
    imported = app.add_text(workspace, 'Джерело', 'An exact research passage.',
                           authors=('Author and Partners', 'Другий автор'),
                           language='uk', edition='First', collections=(collection,))
    assert imported['state'] == 'complete'
    app.add_text(workspace, 'Other source', 'Different source words.')
    hit, = app.search(workspace, 'exact research')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'PRIVATE RESEARCH NOTE')
    return app, workspace, collection


def _install_read_cleanup_failures(monkeypatch, *, rollback_error=None, close_error=None):
    original_connect = application_module.sqlite3.connect
    calls = []

    class ConnectionProxy:
        def __init__(self, connection):
            object.__setattr__(self, "_connection", connection)

        def __getattr__(self, name):
            return getattr(self._connection, name)

        def __setattr__(self, name, value):
            if name == "_connection":
                object.__setattr__(self, name, value)
            else:
                setattr(self._connection, name, value)

        def rollback(self):
            calls.append("rollback")
            self._connection.rollback()
            if rollback_error is not None:
                raise rollback_error

        def close(self):
            calls.append("close")
            self._connection.close()
            if close_error is not None:
                raise close_error

    monkeypatch.setattr(
        application_module.sqlite3,
        "connect",
        lambda *args, **kwargs: ConnectionProxy(original_connect(*args, **kwargs)),
    )
    return calls


def test_public_tools_compose_sources_bibliography_reports_and_verified_matrix(tmp_path):
    app, workspace, collection = seed(tmp_path)
    report = app.catalog_report(workspace, collection=collection)
    assert 'Registered editions: 1.' in report
    assert 'Джерело' in report and 'PRIVATE RESEARCH NOTE' not in report
    csl = json.loads(app.export_catalog(workspace, collection=collection))
    assert len(csl) == 1 and csl[0]['title'] == 'Джерело'
    assert csl[0]['author'] == [{'literal': 'Author and Partners'}, {'literal': 'Другий автор'}]
    ris = app.export_catalog(workspace, collection=collection, format='ris')
    hints = preview_ris(ris.encode('utf-8'))
    assert len(hints) == 1 and hints[0].authors == ('Author and Partners', 'Другий автор')
    bibtex = app.export_catalog(workspace, collection=collection, format='bibtex')
    assert '@misc{' in bibtex and 'Джерело' in bibtex
    inventory = list(csv.DictReader(io.StringIO(app.export_catalog(
        workspace, collection=collection, format='csv'))))
    assert len(inventory) == 1 and json.loads(inventory[0]['title_json']) == 'Джерело'
    for format in ('csl-json', 'ris', 'bibtex', 'csv'):
        text = app.export_catalog(workspace, collection=collection, format=format)
        assert 'PRIVATE RESEARCH NOTE' not in text and 'exact research passage' not in text
    matrix = list(csv.DictReader(io.StringIO(app.export_review_matrix(
        workspace, collection=collection))))
    assert len(matrix) == 1
    assert json.loads(matrix[0]['quotation_json']) == 'exact research'
    assert json.loads(matrix[0]['research_note_json']) == 'PRIVATE RESEARCH NOTE'


def test_catalog_tools_reopen_after_checked_backup_restore(tmp_path):
    app, workspace, collection = seed(tmp_path)
    before = {format: app.export_catalog(workspace, format=format)
              for format in ('csl-json', 'ris', 'bibtex', 'csv')}
    matrix = app.export_review_matrix(workspace, collection=collection)
    report = app.catalog_report(workspace, collection=collection)
    backup = tmp_path / 'backup'
    checksum = create_backup(app, backup)
    destination = restore_backup(backup, tmp_path / 'restored', checksum)
    restored = LibraryApp(destination)
    assert {format: restored.export_catalog(workspace, format=format)
            for format in before} == before
    assert restored.export_review_matrix(workspace, collection=collection) == matrix
    assert restored.catalog_report(workspace, collection=collection) == report


def test_all_public_tools_recheck_workspace_and_cancellation(tmp_path):
    app, workspace, collection = seed(tmp_path)
    operations = [app.catalog_report, app.export_review_matrix, app.export_catalog]
    for operation in operations:
        with pytest.raises(TimeoutError):
            operation(workspace, collection=collection, cancelled=lambda: True)
        with pytest.raises(ValueError):
            operation(workspace, collection='foreign-collection')
    app.archive_workspace(workspace)
    for operation in operations:
        with pytest.raises(ValueError, match='archived'):
            operation(workspace)


def test_cancellation_during_file_flush_keeps_existing_export(tmp_path, monkeypatch):
    app, workspace, collection = seed(tmp_path)
    content = app.export_catalog(workspace, collection=collection)
    destination = tmp_path / 'bibliography.json'
    destination.write_bytes(b'Previous export must survive.')
    stopped = False
    fsync = export_file.os.fsync

    def cancel_after_flush(fd):
        nonlocal stopped
        fsync(fd)
        stopped = True

    monkeypatch.setattr(export_file.os, 'fsync', cancel_after_flush)
    with pytest.raises(TimeoutError, match='destination was not changed'):
        export_file.write_export(destination, content, private_root=app.root,
                                 cancelled=lambda: stopped)
    assert destination.read_bytes() == b'Previous export must survive.'
    assert list(tmp_path.glob('.research-export-*')) == []


def test_cancelled_export_without_previous_file_creates_nothing(tmp_path):
    destination = tmp_path / 'review.csv'
    with pytest.raises(TimeoutError):
        export_file.write_export(destination, 'Pending content',
                                 private_root=tmp_path / 'private', cancelled=lambda: True)
    assert not destination.exists() and list(tmp_path.glob('.research-export-*')) == []

@pytest.mark.parametrize('phase', ['normal', 'none', 'stop', 'callback',
                                   'primary', 'cleanup'])
def test_catalog_report_settles_read_before_return(tmp_path, monkeypatch, phase):
    from contextlib import contextmanager

    app, workspace, collection = seed(tmp_path)
    expected = app.catalog_report(workspace, collection=collection)
    original_read = app.read
    with original_read(workspace) as db:
        original_rows = tuple(db.iterdump())
    state = {'armed': True, 'late': False}
    callback_error = RuntimeError('late cancellation callback failed')
    cleanup_error = OSError('read cleanup failed')

    @contextmanager
    def read(scope):
        try:
            with original_read(scope) as db:
                yield db
        finally:
            if state['armed']:
                state['late'] = True
                if phase == 'cleanup':
                    raise cleanup_error

    def cancelled():
        if state['late'] and phase in ('callback', 'primary'):
            raise callback_error
        return state['late'] and phase in ('stop', 'cleanup')

    monkeypatch.setattr(app, 'read', read)
    if phase == 'stop':
        with pytest.raises(TimeoutError, match='Catalog report cancelled'):
            app.catalog_report(workspace, collection=collection, cancelled=cancelled)
    elif phase == 'callback':
        with pytest.raises(RuntimeError) as caught:
            app.catalog_report(workspace, collection=collection, cancelled=cancelled)
        assert caught.value is callback_error
    elif phase == 'primary':
        with pytest.raises(ValueError):
            app.catalog_report(workspace, collection='foreign-collection', cancelled=cancelled)
    elif phase == 'cleanup':
        with pytest.raises(OSError) as caught:
            app.catalog_report(workspace, collection=collection, cancelled=cancelled)
        assert caught.value is cleanup_error
    else:
        callback = None if phase == 'none' else cancelled
        assert app.catalog_report(workspace, collection=collection, cancelled=callback) == expected
    assert state['late']
    state.update(armed=False, late=False)
    assert app.catalog_report(workspace, collection=collection, cancelled=cancelled) == expected
    with original_read(workspace) as db:
        assert tuple(db.iterdump()) == original_rows



def test_read_preserves_primary_report_failure_when_rollback_and_close_fail(tmp_path, monkeypatch):
    app, workspace, collection = seed(tmp_path)
    primary = ValueError("primary catalog report failure")
    rollback_error = OSError("read rollback failed")
    close_error = OSError("read connection close failed")

    def fail_report(*args, **kwargs):
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(catalog_reports, "catalog_report", fail_report)
        calls = _install_read_cleanup_failures(
            patch, rollback_error=rollback_error, close_error=close_error
        )
        with pytest.raises(ValueError) as caught:
            app.catalog_report(workspace, collection=collection)

    assert caught.value is primary
    assert calls == ["rollback", "close"]
    notes = "\n".join(primary.__notes__)
    assert "Database read rollback cleanup also failed: OSError" in notes
    assert "Database read close cleanup also failed: OSError" in notes
    assert "Registered editions: 1." in app.catalog_report(workspace, collection=collection)


def test_read_process_control_cleanup_interrupts_primary_report_failure(tmp_path, monkeypatch):
    app, workspace, collection = seed(tmp_path)
    primary = ValueError("primary catalog report failure")
    interrupt = KeyboardInterrupt("read connection close interrupted")

    def fail_report(*args, **kwargs):
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(catalog_reports, "catalog_report", fail_report)
        calls = _install_read_cleanup_failures(patch, close_error=interrupt)
        with pytest.raises(KeyboardInterrupt) as caught:
            app.catalog_report(workspace, collection=collection)

    assert caught.value is interrupt
    assert calls == ["rollback", "close"]
    assert any("Database read operation also failed: ValueError" in note
               for note in interrupt.__notes__)
    assert "Registered editions: 1." in app.catalog_report(workspace, collection=collection)


def test_read_cleanup_only_failure_propagates_after_connection_close(tmp_path, monkeypatch):
    app, workspace, collection = seed(tmp_path)
    cleanup_error = OSError("read rollback failed")

    with monkeypatch.context() as patch:
        patch.setattr(catalog_reports, "catalog_report", lambda *args, **kwargs: "report")
        calls = _install_read_cleanup_failures(patch, rollback_error=cleanup_error)
        with pytest.raises(OSError) as caught:
            app.catalog_report(workspace, collection=collection)

    assert caught.value is cleanup_error
    assert calls == ["rollback", "close"]
    assert "Registered editions: 1." in app.catalog_report(workspace, collection=collection)
