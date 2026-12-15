"""Saved search definition lifetime: native dismissal must precede mutation."""
import sys
from types import SimpleNamespace
from threading import Event
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.research.query_manager import QueryManager
from carr_library.ui import query_manager as ui


@pytest.fixture
def native(monkeypatch):
    state = SimpleNamespace(approve=True, primary=False, cleanup='ok',
                            destroys=0, name='New definition', query='Railway')
    class Widget:
        def __init__(self, *args, **kwargs):
            self.value = kwargs.get('value', kwargs.get('initial'))
            self.selection = 0

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

        def SetSelection(self, index):
            self.selection = index

        def GetSelection(self):
            return self.selection

        def GetValue(self):
            return self.value

    class Dialog(Widget):
        def ShowModal(self):
            if state.primary:
                raise ValueError('primary read failure')
            return 1 if state.approve else 2

        def Destroy(self):
            state.destroys += 1
            if state.cleanup == 'raise':
                raise RuntimeError('secondary cleanup')
            return state.cleanup != 'false'

    def text_control(*args, **kwargs):
        widget = Widget(*args, **kwargs)
        widget.value = state.query if kwargs.get('style') else state.name
        return widget

    wx = SimpleNamespace(Dialog=Dialog, BoxSizer=Widget, StaticText=Widget,
                         TextCtrl=text_control, Choice=Widget, SpinCtrl=Widget,
                         ID_OK=1, ID_CANCEL=2)
    for key in ('VERTICAL LEFT RIGHT TOP TE_MULTILINE EXPAND ALL OK CANCEL ALIGN_RIGHT').split():
        setattr(wx, key, 1)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setattr(ui, 'localize_dialog_buttons', lambda *args: None)
    return state


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('approve,primary,cleanup', [
    (True, False, 'ok'), (False, False, 'ok'),
    (True, False, 'false'), (False, False, 'false'),
    (True, True, 'ok'), (True, True, 'false'),
    (True, True, 'raise'), (True, False, 'raise'),
])
def test_definition_requires_acknowledged_cleanup(native, language, approve, primary, cleanup):
    native.approve, native.primary, native.cleanup = approve, primary, cleanup
    parent = SimpleNamespace(ui_language=language)
    dialogs = ui.QueryDialogs()
    if primary:
        with pytest.raises(ValueError, match='primary read failure') as exc:
            dialogs.definition(parent, 'Saved search')
        notes = getattr(exc.value, '__notes__', [])
        if cleanup == 'ok':
            assert not notes
        else:
            assert len(notes) == 1
            assert ('Також не вдалося' if language == 'uk' else 'cleanup also failed') in notes[0]
    elif cleanup != 'ok':
        with pytest.raises(RuntimeError):
            dialogs.definition(parent, 'Saved search')
    elif approve:
        assert dialogs.definition(parent, 'Saved search') == dict(
            name=native.name, query=native.query, field='quote', limit=50)
    else:
        assert dialogs.definition(parent, 'Saved search') is None
    assert native.destroys == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('operation', ['create', 'edit'])
def test_refused_definition_never_writes_and_explicit_retry_survives_reopen(
        tmp_path, native, language, operation):
    root = tmp_path / 'library'
    app = LibraryApp(root)
    workspace = app.create_workspace('Research')
    topic = app.create_topic(workspace, 'Topic')
    assert app.add_text(workspace, 'Source', 'Railway source text.')['state'] == 'complete'
    hit, = app.search(workspace, 'Railway')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Independent note.')
    evidence = app.evidence(workspace, topic)
    manager = QueryManager(app, workspace, topic)
    if operation == 'edit':
        original = manager.create('Original', 'Railway')
    old = manager.list().rows
    frame = SimpleNamespace(library=app, active=(workspace, topic), ui_language=language,
                            working=False, busy=False, _closing=False, report=Mock(),
                            run_job=Mock(), status=Mock(), cancel_event=Event())
    dialogs = ui.QueryDialogs()
    actions = ui.QueryActions(frame, dialogs)

    def attempt():
        dialogs.choose = Mock(side_effect=[0] if operation == 'create' else [1, 1])
        actions.manage()

    native.cleanup = 'false'
    attempt()
    reopened = LibraryApp(root)
    assert QueryManager(reopened, workspace, topic).list().rows == old
    assert reopened.evidence(workspace, topic) == evidence
    assert ('не підтверджено' if language == 'uk' else 'did not confirm closure') in frame.report.call_args.args[0]
    frame.run_job.assert_not_called()
    native.cleanup = 'ok'
    attempt()
    final = LibraryApp(root)
    saved, = QueryManager(final, workspace, topic).list().rows
    assert saved.name == native.name and saved.query == native.query
    if operation == 'edit':
        assert saved.id == original.id
    assert final.evidence(workspace, topic) == evidence
    assert native.destroys == 2
