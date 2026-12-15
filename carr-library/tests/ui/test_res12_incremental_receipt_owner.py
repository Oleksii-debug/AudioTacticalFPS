"""Exercise the exact desktop job consumer and real incremental receipts.

Only wx controls, GUI delivery and executor scheduling are controlled.
"""
import ast
from concurrent.futures import Future
from hashlib import sha256
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest
from carr_library import incremental_backup
from carr_library.application import LibraryApp
from carr_library.ui import incremental_backup_dialog as ui


def inventory(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


@pytest.fixture
def saved(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Immutable original Ω')
    app.add_text(workspace, 'Original', 'Railway exact original. Україна.')
    repository = tmp_path / 'repository'
    incremental_backup.initialize_repository(repository)
    receipt = incremental_backup.create_snapshot(app, repository)
    return app, workspace, repository, receipt['snapshot_sha256']


def consumer(monkeypatch, app, language):
    source = Path(ui.__file__).with_name('desktop_app.py')
    node = next(n for n in ast.parse(source.read_text(encoding='utf-8')).body
                if isinstance(n, ast.ClassDef) and n.name == 'DesktopFrame')
    methods = [n for n in node.body if isinstance(n, ast.FunctionDef)
               and n.name in {'run_job', '_finish_job_controls'}]
    assert len(methods) == 2
    klass = ast.ClassDef(name='DesktopFrame', bases=[], keywords=[], body=methods,
                         decorator_list=[], type_params=[])
    callbacks, tasks, shown, reports = [], [], [], []
    wx = SimpleNamespace(CallAfter=callbacks.append)
    env = dict(__name__='carr_library.ui._receipt_probe', __package__='carr_library.ui', wx=wx)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[klass], type_ignores=[])),
                 str(source), 'exec'), env)
    frame = env['DesktopFrame']()
    frame.library, frame.ui_language = app, language
    frame._closing = frame.working = frame.busy = False
    frame.cancel_event = Event()
    frame.status = Mock()
    frame.report = reports.append
    frame.menu_bar = Mock()
    menus = (Mock(), Mock())
    frame.menu_bar.GetMenuCount.return_value = len(menus)
    frame.menu_bar.GetMenu.side_effect = menus.__getitem__
    # Model the native contract: EnableTop changes the state subsequently
    # returned by IsEnabledTop. Keep one menu intrinsically disabled so the
    # real job consumer must restore the exact original state.
    enabled = [True, False]
    frame.menu_bar.IsEnabledTop.side_effect = enabled.__getitem__
    frame.menu_bar.EnableTop.side_effect = enabled.__setitem__

    def submit(operation):
        future = Future()
        tasks.append((operation, future))
        return future

    def finish():
        operation, future = tasks.pop(0)
        result = operation()
        future.set_result(result)
        callbacks.pop(0)()
        return result

    frame.executor = SimpleNamespace(submit=submit)
    desktop = SimpleNamespace(show_text=lambda parent, title, text: shown.append((title, text)))
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app', desktop)
    return SimpleNamespace(frame=frame, shown=shown, reports=reports, tasks=tasks,
                           callbacks=callbacks, finish=finish, desktop=desktop, menu_enabled=enabled)


def restore_selection(monkeypatch, repository, token, destination):
    monkeypatch.setattr(ui, '_action', lambda frame: 'restore')
    monkeypatch.setattr(ui, '_directory', lambda frame, title: repository)
    monkeypatch.setattr(ui, '_text', lambda *args: token)
    monkeypatch.setattr(ui, '_new_folder', lambda *args: destination)


def assert_reopened(destination, workspace, expected):
    rows = LibraryApp(destination).search(workspace, 'Railway')
    assert [(row.quote, row.citation) for row in rows] == expected


def expected_rows(app, workspace):
    return [(row.quote, row.citation) for row in app.search(workspace, 'Railway')]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('finish_new', [False, True])
def test_old_receipt_does_not_interrupt_new_request_started_by_native_status(
        saved, tmp_path, monkeypatch, language, finish_new):
    app, workspace, repository, token = saved
    before, expected = inventory(repository), expected_rows(app, workspace)
    c = consumer(monkeypatch, app, language)
    first, second = tmp_path / 'first-restore', tmp_path / 'second-restore'
    restore_selection(monkeypatch, repository, token, first)
    ui.show_incremental_backup(c.frame)
    assert c.frame.working and len(c.tasks) == 1

    def start_new(_summary):
        c.frame.status.SetValue.side_effect = None
        restore_selection(monkeypatch, repository, token, second)
        ui.show_incremental_backup(c.frame)
        if finish_new:
            assert c.finish()['restored']

    c.frame.status.SetValue.side_effect = start_new
    old = c.finish()
    assert old['restored']
    if not finish_new:
        assert c.frame.working and len(c.tasks) == 1
        assert c.shown == [], 'Old completion opened a modal above the newer active job.'
        assert c.finish()['restored']
    assert not c.frame.working
    assert c.menu_enabled == [True, False]
    assert len(c.shown) == 1 and str(second) in c.shown[0][1] and str(first) not in c.shown[0][1]
    assert_reopened(first, workspace, expected)
    assert_reopened(second, workspace, expected)
    assert inventory(repository) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_receipt_modal_reentry_is_not_a_second_restore(saved, tmp_path, monkeypatch, language):
    app, workspace, repository, token = saved
    before, expected = inventory(repository), expected_rows(app, workspace)
    c = consumer(monkeypatch, app, language)
    first, second = tmp_path / 'first-restore', tmp_path / 'second-restore'
    restore_selection(monkeypatch, repository, token, first)
    ui.show_incremental_backup(c.frame)

    def display(parent, title, text):
        c.shown.append((title, text))
        restore_selection(monkeypatch, repository, token, second)
        ui.show_incremental_backup(c.frame)

    c.desktop.show_text = display
    receipt = c.finish()
    assert receipt['restored'] and len(c.shown) == 1
    assert c.tasks == [] and not c.frame.working and not second.exists()
    assert_reopened(first, workspace, expected)
    c.desktop.show_text = lambda parent, title, text: c.shown.append((title, text))
    ui.show_incremental_backup(c.frame)  # fresh explicit invocation after modal returns
    assert len(c.tasks) == 1
    c.finish()
    assert_reopened(second, workspace, expected)
    assert len(c.shown) == 2 and inventory(repository) == before
    assert c.menu_enabled == [True, False]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['restore', 'create'])
def test_committed_receipt_survives_display_failure(saved, tmp_path, monkeypatch, language, action):
    app, workspace, repository, token = saved
    before, expected = inventory(repository), expected_rows(app, workspace)
    c = consumer(monkeypatch, app, language)
    destination = tmp_path / 'restored'
    if action == 'restore':
        restore_selection(monkeypatch, repository, token, destination)
    else:
        monkeypatch.setattr(ui, '_action', lambda frame: 'create')
        monkeypatch.setattr(ui, '_directory', lambda frame, title: repository)
        monkeypatch.setattr(ui, '_text', lambda *args: token)
    ui.show_incremental_backup(c.frame)
    assert len(c.tasks) == 1
    c.desktop.show_text = Mock(side_effect=RuntimeError('native receipt display failed'))
    result = c.finish()
    message = c.reports[-1]
    assert 'native receipt display failed' in message
    assert ('результат отримано, але не вдалося його показати' if language == 'uk'
            else 'result returned, but its display failed') in message
    assert not c.frame.working and not c.frame._incremental_backup_prompt_active
    assert c.menu_enabled == [True, False]
    if action == 'create':
        assert result['published'] and result['parent'] == token
        assert result['snapshot_sha256'] in message and result['backup_manifest_sha256'] in message
        assert incremental_backup.verify_snapshot(repository, result['snapshot_sha256'])['payloads_verified']
        assert incremental_backup.restore_snapshot(repository, result['snapshot_sha256'], destination)['restored']
        assert len(incremental_backup.list_snapshots(repository)) >= 2
    else:
        assert result['restored'] and str(destination) in message
        assert inventory(repository) == before
    assert_reopened(destination, workspace, expected)
    assert incremental_backup.verify_snapshot(repository, token)['payloads_verified']
