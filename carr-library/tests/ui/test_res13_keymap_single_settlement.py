"""Single settlement of keyboard settings and command-launcher native events."""
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.keyboard_settings import KeyboardSettingsDialog, show_command_launcher


def editor():
    d = object.__new__(KeyboardSettingsDialog)
    d.original_store = object()
    d.original_overrides = {}
    d.draft = {}
    d.manager = SimpleNamespace(store=d.original_store, overrides={},
                                apply_overrides=Mock(), validate=Mock(side_effect=dict))
    d.contexts = ['main']
    d.context = Mock()
    d.context.GetSelection.return_value = 0
    d.rows = []
    d.dialog = Mock()
    d.wx = SimpleNamespace(ID_OK=1)
    d.tr = lambda message: message
    d._message = Mock()
    return d


@pytest.mark.parametrize('mode', ['duplicate', 'apply-reentry', 'end-reentry'])
def test_keyboard_save_settles_once(mode):
    d = editor()
    calls = []
    def apply(value):
        calls.append(dict(value))
        if mode == 'apply-reentry' and len(calls) == 1:
            d.save()
    def end(value):
        if mode == 'end-reentry' and d.dialog.EndModal.call_count == 1:
            d.save()
    d.manager.apply_overrides.side_effect = apply
    d.dialog.EndModal.side_effect = end
    d.save()
    if mode == 'duplicate':
        d.save()
    assert calls == [{}]
    d.dialog.EndModal.assert_called_once_with(1)


def test_failed_save_can_be_retried():
    d = editor()
    d.manager.apply_overrides.side_effect = [OSError('not saved'), None]
    d.save()
    d.dialog.EndModal.assert_not_called()
    d.save()
    assert d.manager.apply_overrides.call_count == 2
    d.dialog.EndModal.assert_called_once_with(1)


def test_cancel_before_native_destruction_revokes_late_save():
    d = editor()
    d.dialog.ShowModal.return_value = 0
    d.dialog.Destroy.side_effect = d.save
    assert not d.show()
    d.manager.apply_overrides.assert_not_called()
    d.dialog.EndModal.assert_not_called()
    d.dialog.Destroy.assert_called_once()


@pytest.mark.parametrize('method', ['assign', 'reset_selected', 'reset_all', 'import_map',
                                    'export_map', 'rebuild', 'selected'])
def test_closed_editor_ignores_late_control_callbacks(method):
    d = object.__new__(KeyboardSettingsDialog)
    d.dialog = Mock()
    d.dialog.ShowModal.return_value = 0
    d.wx = SimpleNamespace(ID_OK=1)
    assert not d.show()
    # No live manager or controls remain. Every callback must return before using them.
    getattr(d, method)()


class Widget:
    def __init__(self, state, kind):
        self.state, self.kind = state, kind
        self.handlers = {}
        self.index = -1
    def Bind(self, event, callback):
        self.handlers[event] = callback
    def GetValue(self):
        if self.state.destroying:
            raise RuntimeError('destroyed control')
        return ''
    def GetSelection(self):
        if self.state.destroying and self.state.mode == 'late-ui':
            raise RuntimeError('destroyed control')
        return self.index
    def SetSelection(self, index):
        self.index = index
    def Set(self, rows):
        self.index = -1
    def __getattr__(self, name):
        if name in {'Add', 'SetName', 'SetMinSize', 'SetSizer', 'SetEscapeId',
                    'SetFocus', 'Enable', 'ChangeValue'}:
            return lambda *args: None
        raise AttributeError(name)
    def EndModal(self, value):
        self.state.ends.append(value)
        if self.state.mode == 'end-reentry' and len(self.state.ends) == 1:
            self.state.second()
    def ShowModal(self):
        if self.state.mode == 'cancel':
            return 0
        self.state.run.handlers[4]()
        if self.state.mode == 'queued':
            self.state.second()
        return 1
    def Destroy(self):
        self.state.destroying = True
        if self.state.mode in {'destroy', 'cancel'}:
            self.state.second()
        if self.state.mode == 'late-ui':
            self.state.search.handlers[2]()
            self.state.results.handlers[3]()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['end-reentry', 'queued', 'destroy', 'cancel', 'late-ui'])
def test_launcher_retains_first_settlement_and_ignores_late_callbacks(monkeypatch, language, mode):
    state = SimpleNamespace(mode=mode, ends=[], destroying=False, search=None, run=None)
    def text(*args, **kwargs):
        w = Widget(state, 'text')
        if state.search is None:
            state.search = w
        return w
    def listbox(*args, **kwargs):
        state.results = Widget(state, 'list')
        return state.results
    def button(parent, identifier, label):
        w = Widget(state, 'button')
        if identifier == 1:
            state.run = w
        return w
    def second():
        state.results.index = 1
        state.run.handlers[4]()
    state.second = second
    fake = SimpleNamespace(
        Dialog=lambda *a, **k: Widget(state, 'dialog'),
        BoxSizer=lambda *a: Widget(state, 'sizer'),
        StaticText=lambda *a, **k: Widget(state, 'label'),
        TextCtrl=text, ListBox=listbox, Button=button,
        Window=SimpleNamespace(FindFocus=lambda: None),
        VERTICAL=1, HORIZONTAL=2, ALL=4, EXPAND=8, ALIGN_RIGHT=16,
        TE_READONLY=32, TE_MULTILINE=64, ID_OK=1, ID_CANCEL=0,
        EVT_TEXT=2, EVT_LISTBOX=3, EVT_BUTTON=4, EVT_LISTBOX_DCLICK=5,
    )
    monkeypatch.setitem(sys.modules, 'wx', fake)
    specs = [SimpleNamespace(command_id='main.' + x, label=x) for x in ('first', 'second')]
    invoke = Mock(return_value=True)
    manager = SimpleNamespace(frame=SimpleNamespace(ui_language=language),
                              registry=SimpleNamespace(commands=lambda c: specs),
                              shortcut=lambda c: '', available=lambda c: True, invoke=invoke)
    result = show_command_launcher(None, manager)
    if mode == 'cancel':
        assert result is False
        assert state.ends == []
        invoke.assert_not_called()
    else:
        assert result is True
        assert state.ends == [1]
        invoke.assert_called_once_with('main.first')
