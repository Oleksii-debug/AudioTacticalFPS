"""Installed-origin catalog export handler, real SQLite, controlled wx peers."""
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

    class FileDialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            wx.pickers.append(self)
        def ShowModal(self): return wx.ID_OK
        def GetPath(self): return str(destination)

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
@pytest.mark.parametrize('missing_count', [1, 2])
def test_installed_matrix_export_refuses_incomplete_tag_graph_and_retries(tmp_path, monkeypatch, language, missing_count):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Дослідження')
    foreign = app.create_workspace('Other workspace')
    collection = app.create_collection(workspace, 'Selected')
    topic = app.create_topic(workspace, 'Тема')
    other = app.create_topic(foreign, 'Other scope')
    text = 'Exact shared phrase. Україна.\r\nSeparate second sentence.'
    assert app.add_text(workspace, 'Original edition', text, edition_id='edition', language='uk', collections=(collection,))['state'] == 'complete'
    hit, = app.search(workspace, 'Exact shared phrase')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Reviewed local note')
    app.set_evidence_tags(workspace, topic, evidence, ('method', 'Їжак'))
    assert app.add_text(foreign, 'Foreign source', text, edition_id='edition')['state'] == 'complete'
    foreign_hit, = app.search(foreign, 'Exact shared phrase')
    app.save_hit(foreign, other, foreign_hit.ref, foreign_hit.revision, 'Foreign private note')
    expected = app.export_review_matrix(workspace, collection=collection).encode('utf-8')
    assert 'Reviewed local note' in expected.decode() and 'Foreign private note' not in expected.decode()
    hashes = asset_hashes(app)
    destination = tmp_path / 'Дослідження.csv'
    prior = b'previous approved export'
    destination.write_bytes(prior)
    wx, module = controls(monkeypatch, destination)
    frame = Host(app, workspace, language)
    form = module.LibraryToolsDialog(frame, workspace, ((collection, 'Selected'),), collection=collection)
    # The fixture simulates an incomplete retained graph only in a disposable local DB.
    with sqlite3.connect(app.database) as db:
        db.execute('PRAGMA foreign_keys=OFF')
        missing = db.execute('SELECT workspace,id,name FROM research_tag WHERE workspace=? ORDER BY name LIMIT ?', (workspace, missing_count)).fetchall()
        assert len(missing) == missing_count
        db.executemany('DELETE FROM research_tag WHERE workspace=? AND id=?', [(w,t) for w,t,_ in missing])
    with app.read(workspace) as db:
        damaged = tuple(db.iterdump())
    assert form.export_matrix()
    assert len(frame.jobs) == 1 and len(wx.questions) == 1 and wx.questions[0].destroyed and wx.pickers[0].destroyed
    frame.finish()
    # Record both conditions; complete repair/reopen and retry even on baseline.
    observed = (destination.read_bytes() == prior, 'Invalid stored tags in review matrix' in form.status.GetValue())
    assert not form.pending and form.matrix_button.enabled and form.close_button.enabled
    assert not tuple(tmp_path.glob('.research-export-*'))
    assert asset_hashes(app) == hashes
    with app.read(workspace) as db:
        assert tuple(db.iterdump()) == damaged
    with sqlite3.connect(app.database) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.executemany('INSERT INTO research_tag(workspace,id,name) VALUES(?,?,?)', missing)
    reopened = LibraryApp(app.root)
    frame = Host(reopened, workspace, language)
    form = module.LibraryToolsDialog(frame, workspace, ((collection, 'Selected'),), collection=collection)
    assert form.export_matrix()
    frame.finish()
    assert destination.read_bytes() == expected
    assert asset_hashes(reopened) == hashes
    with reopened.read(workspace) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert not form.pending and not tuple(tmp_path.glob('.research-export-*'))
    assert observed == (True, True), observed
