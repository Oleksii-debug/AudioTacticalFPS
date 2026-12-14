"""Catalog export picker settlement: actual LibraryApp, disk publication and controlled wx peers."""
from hashlib import sha256
from pathlib import Path
import importlib
import sqlite3
import sys
import threading
from types import ModuleType, SimpleNamespace

import pytest
from carr_library.application import LibraryApp


class Control:
    def __init__(self, *args, **kwargs):
        self.value = kwargs.get('value', '')
        self.items = list(kwargs.get('choices', ()))
        self.index = -1
        self.enabled = True
        self.focused = False
        self.destroyed = False
    def Bind(self, *args): pass
    def SetName(self, value): self.name = value
    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def SetSelection(self, value): self.index = value
    def GetSelection(self): return self.index
    def SetFocus(self): self.focused = True
    def SetInsertionPoint(self, value): pass
    def SetMaxLength(self, value): pass
    def SetMinSize(self, value): pass
    def SetSizer(self, value): pass
    def SetEscapeId(self, value): pass
    def Add(self, *args): pass
    def Enable(self, value): self.enabled = value
    def Destroy(self): self.destroyed = True; return True
    def EndModal(self, value): self.modal_result = value


class Host:
    def __init__(self, app, workspace, language):
        self.library, self.active, self.ui_language = app, workspace, language
        self.working = self.busy = self._closing = False
        self.cancel_event = threading.Event()
        self.jobs, self.messages = [], []
    def _workspace(self): return self.active
    def report(self, text): self.messages.append(text)
    def run_job(self, title, operation, done, failed):
        self.cancel_event.clear()
        self.working = self.busy = True
        self.jobs.append((operation, done, failed))
    def finish(self):
        operation, done, failed = self.jobs.pop(0)
        try:
            result = operation()
        except Exception as error:
            self.working = self.busy = False
            failed(error)
        else:
            self.working = self.busy = False
            done(result)


def controls(monkeypatch, destination):
    wx = ModuleType('wx')
    for name in ('Dialog', 'BoxSizer', 'StaticText', 'TextCtrl', 'Choice', 'Button'):
        setattr(wx, name, Control)
    for n, name in enumerate(('VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL', 'LEFT', 'RIGHT',
            'TOP', 'ALIGN_RIGHT', 'TE_MULTILINE', 'TE_READONLY', 'ID_CANCEL', 'ID_OK',
            'EVT_BUTTON', 'EVT_CLOSE', 'EVT_CHOICE', 'FD_SAVE', 'FD_OVERWRITE_PROMPT',
            'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'ID_YES')):
        setattr(wx, name, 1 << n)
    wx.pickers, wx.questions = [], []
    wx.picker_mode = "normal"
    wx.host = None
    wx.form = None

    class FileDialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            wx.pickers.append(self)
        def ShowModal(self):
            if wx.picker_mode == 'cancel-close':
                return wx.ID_CANCEL
            if wx.picker_mode == 'show-and-close':
                raise ValueError('primary picker display failure')
            return wx.ID_OK
        def GetPath(self):
            if wx.picker_mode == 'path-and-close':
                raise ValueError('primary picker path failure')
            return str(destination)
        def Destroy(self):
            self.destroyed = True
            self.destroy_calls = getattr(self, 'destroy_calls', 0) + 1
            if wx.picker_mode in ('false-close', 'cancel-close'):
                return False
            if wx.picker_mode in ('raise-close', 'path-and-close', 'show-and-close'):
                raise RuntimeError('secondary picker cleanup failure')
            if wx.picker_mode == 'scope-change':
                wx.host.active = 'other workspace'
            return True

    class Question(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            wx.questions.append(self)
        def ShowModal(self): return wx.ID_YES
        def SetYesNoLabels(self, *args): pass

    wx.FileDialog, wx.MessageDialog = FileDialog, Question
    monkeypatch.setitem(sys.modules, 'wx', wx)
    # Import the actual installed module, not a checkout or extracted method.
    monkeypatch.delitem(sys.modules, 'carr_library.ui.catalog_tools_dialog', raising=False)
    module = importlib.import_module('carr_library.ui.catalog_tools_dialog')
    return wx, module


def asset_hashes(app):
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()}


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['false-close', 'raise-close', 'path-and-close',
                                  'show-and-close', 'cancel-close', 'scope-change'])
def test_catalog_matrix_picker_settlement_blocks_work_and_retry_reopens(tmp_path, monkeypatch, language, mode):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research')
    collection = app.create_collection(workspace, 'Selected')
    topic = app.create_topic(workspace, 'Тема')
    app.add_text(workspace, 'Original edition', 'Exact source phrase. Україна.',
                 edition_id='edition', language='uk', collections=(collection,))
    hit, = app.search(workspace, 'Exact source phrase')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Reviewed note')
    app.set_evidence_tags(workspace, topic, evidence, ('method', 'Їжак'))
    expected = app.export_review_matrix(workspace, collection=collection).encode('utf-8')
    hashes = asset_hashes(app)
    with app.read(workspace) as db:
        initial = tuple(db.iterdump())
    destination = tmp_path / 'Дослідження.csv'
    prior = b'previous approved export'
    destination.write_bytes(prior)
    wx, module = controls(monkeypatch, destination)
    frame = Host(app, workspace, language)
    form = module.LibraryToolsDialog(frame, workspace, ((collection, 'Selected'),), collection=collection)
    wx.host, wx.form, wx.picker_mode = frame, form, mode
    exception = None
    try:
        result = form.export_matrix()
    except Exception as error:
        result = None
        exception = error
    # Capture the actual observed boundary; if baseline admitted a job, execute it.
    submitted = len(frame.jobs)
    for _ in range(submitted):
        frame.finish()
    status = form.status.GetValue()
    no_write = destination.read_bytes() == prior
    no_questions = len(wx.questions) == 0
    assert len(wx.pickers) == 1 and wx.pickers[0].destroy_calls == 1
    assert asset_hashes(app) == hashes
    assert not list(tmp_path.glob('.research-export-*'))
    with app.read(workspace) as db:
        assert tuple(db.iterdump()) == initial
    # Explicit retry using a fresh ordinary library and a newly opened dialog.
    reopened = LibraryApp(app.root)
    frame = Host(reopened, workspace, language)
    form = module.LibraryToolsDialog(frame, workspace, ((collection, 'Selected'),), collection=collection)
    wx.host, wx.form, wx.picker_mode = frame, form, 'normal'
    assert form.export_matrix()
    assert len(frame.jobs) == 1
    frame.finish()
    assert destination.read_bytes() == expected
    assert not form.pending and form.matrix_button.enabled
    assert asset_hashes(reopened) == hashes
    with reopened.read(workspace) as db:
        assert tuple(db.iterdump()) == initial
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert not list(tmp_path.glob('.research-export-*'))
    assert exception is None and result is False, (mode, exception, result, submitted, no_write, no_questions)
    assert submitted == 0 and no_write and no_questions, (mode, submitted, no_write, no_questions)
    if mode in ('false-close', 'cancel-close'):
        assert ('did not confirm closure' if language == 'en' else 'не підтверджено') in status
    elif mode in ('path-and-close', 'show-and-close'):
        assert ('primary picker path failure' if mode == 'path-and-close' else 'primary picker display failure') in status
        assert 'secondary picker cleanup failure' in status
    elif mode == 'raise-close':
        assert 'secondary picker cleanup failure' in status
    else:
        assert ('changed' if language == 'en' else 'змінилася') in status


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('phase', ['picker-show', 'picker-destroy', 'confirmation-show', 'confirmation-destroy'])
@pytest.mark.parametrize('settlement', ['accepted', 'failed'])
def test_catalog_export_reentrant_modal_keeps_single_admission(tmp_path, monkeypatch, language, phase, settlement):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research')
    collection = app.create_collection(workspace, 'Selected')
    topic = app.create_topic(workspace, 'Тема')
    app.add_text(workspace, 'Original edition', 'Exact source phrase. Україна.',
                 edition_id='edition', language='uk', collections=(collection,))
    hit, = app.search(workspace, 'Exact source phrase')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Reviewed note')
    app.set_evidence_tags(workspace, topic, evidence, ('method', 'Їжак'))
    expected = app.export_review_matrix(workspace, collection=collection).encode('utf-8')
    hashes = asset_hashes(app)
    with app.read(workspace) as db:
        initial = tuple(db.iterdump())
    destination = tmp_path / 'Дослідження.csv'
    prior = b'previous approved export'
    destination.write_bytes(prior)
    wx, module = controls(monkeypatch, destination)
    frame = Host(app, workspace, language)
    form = module.LibraryToolsDialog(frame, workspace, ((collection, 'Selected'),), collection=collection)
    wx.host, wx.form = frame, form
    peer = wx.FileDialog if phase.startswith('picker-') else wx.MessageDialog
    method = 'ShowModal' if phase.endswith('-show') else 'Destroy'
    original = getattr(peer, method)
    observations = []
    armed = True

    def reenter(self):
        nonlocal armed
        if not armed:
            return original(self)
        armed = False
        nested_export = form.export_inventory()
        while frame.jobs:
            frame.finish()
        nested_report = form.refresh_report()
        while frame.jobs:
            frame.finish()
        observations.append((nested_export, nested_report, destination.read_bytes()))
        if settlement == 'failed':
            if method == 'ShowModal':
                raise RuntimeError('controlled native modal failure')
            original(self)
            return False
        return original(self)

    monkeypatch.setattr(peer, method, reenter)
    result = form.export_matrix()
    submitted = len(frame.jobs)
    while frame.jobs:
        frame.finish()
    final_bytes = destination.read_bytes()
    first_counts = (len(wx.pickers), len(wx.questions))
    # Retry the same dialog after both successful and failed modal settlement.
    assert not form.pending
    assert form.export_matrix()
    assert len(frame.jobs) == 1
    frame.finish()
    assert destination.read_bytes() == expected
    assert not form.pending and form.matrix_button.enabled
    assert not list(tmp_path.glob('.research-export-*'))
    reopened = LibraryApp(app.root)
    assert reopened.export_review_matrix(workspace, collection=collection).encode('utf-8') == expected
    assert asset_hashes(reopened) == hashes
    with reopened.read(workspace) as db:
        assert tuple(db.iterdump()) == initial
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert observations == [(False, False, prior)]
    assert first_counts == (1, 0 if settlement == 'failed' and phase.startswith('picker-') else 1)
    assert result is (settlement == 'accepted')
    assert submitted == (1 if settlement == 'accepted' else 0)
    assert final_bytes == (expected if settlement == 'accepted' else prior)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('phase', ['idle', 'queued', 'committed'])
@pytest.mark.parametrize('settlement', ['failed', 'accepted'])
def test_catalog_close_settlement_keeps_retry_and_export_ownership(tmp_path, monkeypatch, language, phase, settlement):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research')
    collection = app.create_collection(workspace, 'Selected')
    topic = app.create_topic(workspace, 'Тема')
    app.add_text(workspace, 'Original edition', 'Exact source phrase. Україна.',
                 edition_id='edition', language='uk', collections=(collection,))
    hit, = app.search(workspace, 'Exact source phrase')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Reviewed note')
    app.set_evidence_tags(workspace, topic, evidence, ('method', 'Їжак'))
    expected = app.export_review_matrix(workspace, collection=collection).encode('utf-8')
    hashes = asset_hashes(app)
    with app.read(workspace) as db:
        initial = tuple(db.iterdump())
    destination = tmp_path / 'Дослідження.csv'
    prior = b'previous approved export'
    destination.write_bytes(prior)
    wx, module = controls(monkeypatch, destination)
    frame = Host(app, workspace, language)
    form = module.LibraryToolsDialog(frame, workspace, ((collection, 'Selected'),), collection=collection)
    wx.host, wx.form = frame, form
    original = form.EndModal
    calls, nested = [], []
    armed = True

    def settle(code):
        nonlocal armed
        calls.append(code)
        if armed:
            armed = False
            form.close()
            nested.append((form.export_inventory(), form.refresh_report(), len(frame.jobs)))
            if settlement == 'failed':
                raise RuntimeError('controlled native close failure')
        original(code)

    monkeypatch.setattr(form, 'EndModal', settle)
    error = None
    try:
        if phase == 'idle':
            form.close()
        else:
            assert form.export_matrix()
            if phase == 'committed':
                operation, done, failed = frame.jobs.pop(0)
                result = operation()
                assert destination.read_bytes() == expected
                form.close()
                frame.working = frame.busy = False
                done(result)
            else:
                form.close()
                frame.finish()
    except RuntimeError as exc:
        error = exc
    first_calls = tuple(calls)
    first_status = form.status.GetValue()
    assert destination.read_bytes() == (expected if phase == 'committed' else prior)
    assert not frame.jobs and not form.pending
    if settlement == 'failed':
        assert error is None
        assert not form._closed and form.matrix_button.enabled
        assert 'controlled native close failure' in first_status
        if phase == 'committed':
            assert str(destination) in first_status
        # Same visible dialog remains usable; a new export must not inherit the close request.
        assert form.export_matrix()
        assert len(frame.jobs) == 1
        frame.finish()
        assert destination.read_bytes() == expected and not form._closed
        assert tuple(calls) == first_calls
        form.close()
        assert form._closed and len(calls) == 2
    else:
        assert error is None and form._closed
        assert form.export_matrix() is False and form.refresh_report() is False
        form.close()
        assert tuple(calls) == first_calls
        # Open the retained data in a new ordinary workspace after acknowledged dismissal.
        reopened = LibraryApp(app.root)
        frame = Host(reopened, workspace, language)
        form = module.LibraryToolsDialog(frame, workspace, ((collection, 'Selected'),), collection=collection)
        wx.host, wx.form = frame, form
        assert form.export_matrix()
        frame.finish()
        assert destination.read_bytes() == expected
    assert first_calls == (wx.ID_CANCEL,)
    assert nested == [(False, False, 0)]
    assert not list(tmp_path.glob('.research-export-*'))
    reopened = LibraryApp(app.root)
    assert asset_hashes(reopened) == hashes
    assert reopened.export_review_matrix(workspace, collection=collection).encode('utf-8') == expected
    with reopened.read(workspace) as db:
        assert tuple(db.iterdump()) == initial
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
