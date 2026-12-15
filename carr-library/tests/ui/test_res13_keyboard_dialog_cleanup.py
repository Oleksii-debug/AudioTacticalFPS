"""Regression coverage for owned keyboard dialog setup and focus cleanup."""
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import keyboard_settings as ks

from carr_library.ui.keyboard_settings import (
    KeyboardSettingsDialog, show_command_launcher, show_keyboard_settings,
)


class SetupFailure(Exception):
    pass


class FakeWidget:
    def __init__(self, state, *, dialog=False):
        self.state = state
        self.dialog = dialog
        self.destroyed = 0

    def Destroy(self):
        self.destroyed += 1
        if self.state.fail == "destroy":
            raise RuntimeError("native destruction failed")

    def SetFocus(self):
        if self is self.state.focus:
            self.state.restored += 1
        elif self.state.fail == "focus":
            raise SetupFailure("focus")

    def GetValue(self):
        return ""

    def GetSelection(self):
        return -1

    def ShowModal(self):
        if self.state.fail == "modal":
            raise SetupFailure("modal")
        return 0

    def __getattr__(self, name):
        if name in {"Add", "Wrap", "SetName", "SetSelection", "SetMinSize",
                    "SetSizer", "SetEscapeId", "Bind", "Set", "Enable",
                    "ChangeValue", "Disable"}:
            return lambda *args, **kwargs: None
        raise AttributeError(name)


def fixture(monkeypatch, language, failure):
    state = SimpleNamespace(fail=failure, dialogs=[], restored=0)
    state.focus = FakeWidget(state)

    def dialog(*args, **kwargs):
        if failure == "constructor":
            raise SetupFailure("constructor")
        widget = FakeWidget(state, dialog=True)
        state.dialogs.append(widget)
        return widget

    def widget(*args, **kwargs):
        return FakeWidget(state)

    def sizer(*args, **kwargs):
        if failure == "layout":
            raise SetupFailure("layout")
        return widget()

    fake = SimpleNamespace(
        Dialog=dialog, BoxSizer=sizer, WrapSizer=sizer, StaticText=widget,
        Choice=widget, TextCtrl=widget, ListBox=widget, Button=widget,
        Window=SimpleNamespace(FindFocus=lambda: state.focus),
        VERTICAL=1, HORIZONTAL=2, ALL=4, EXPAND=8, LEFT=16, TOP=32,
        RIGHT=64, ALIGN_RIGHT=128, TE_READONLY=256, TE_MULTILINE=512,
        ID_OK=1, ID_CANCEL=0, EVT_CHOICE=1, EVT_TEXT=2, EVT_LISTBOX=3,
        EVT_BUTTON=4, EVT_LISTBOX_DCLICK=5,
    )
    monkeypatch.setitem(sys.modules, "wx", fake)
    command = SimpleNamespace(command_id="library.new", label="New library", context="main")
    registry = SimpleNamespace(commands=lambda *args: [command])

    def available(command_id):
        if failure == "availability":
            raise SetupFailure("availability")
        return False

    manager = SimpleNamespace(
        frame=SimpleNamespace(ui_language=language), store=None, overrides={},
        load_notice="", registry=registry, available=available,
        invoke=lambda *args: pytest.fail("No command may execute on failure/cancel."),
        shortcut=lambda *args: "",
    )
    return state, manager


@pytest.mark.parametrize("language", ["en", "uk"])
@pytest.mark.parametrize("failure", ["layout", "focus"])
def test_settings_partial_setup_destroys_owned_dialog(monkeypatch, language, failure):
    state, manager = fixture(monkeypatch, language, failure)
    # No selected context is needed; exercise the real constructor's cleanup.
    with pytest.raises(SetupFailure, match=failure):
        KeyboardSettingsDialog(None, manager)
    assert len(state.dialogs) == 1
    assert state.dialogs[0].destroyed == 1


@pytest.mark.parametrize("language", ["en", "uk"])
@pytest.mark.parametrize("failure", ["layout", "focus", "modal"])
def test_settings_wrapper_restores_focus(monkeypatch, language, failure):
    state, manager = fixture(monkeypatch, language, failure)
    with pytest.raises(SetupFailure, match=failure):
        show_keyboard_settings(None, manager)
    assert state.dialogs[0].destroyed == 1
    assert state.restored == 1


@pytest.mark.parametrize("language", ["en", "uk"])
@pytest.mark.parametrize("failure", ["constructor", "layout", "availability", "focus", "modal"])
def test_launcher_failure_releases_owned_dialog_and_restores_focus(monkeypatch, language, failure):
    state, manager = fixture(monkeypatch, language, failure)
    with pytest.raises(SetupFailure, match=failure):
        show_command_launcher(None, manager)
    assert len(state.dialogs) == (0 if failure == "constructor" else 1)
    assert all(dialog.destroyed == 1 for dialog in state.dialogs)
    assert state.restored == 1


@pytest.mark.parametrize("language", ["en", "uk"])
def test_launcher_cancel_destroys_once_without_invoking(monkeypatch, language):
    state, manager = fixture(monkeypatch, language, "cancel")
    assert show_command_launcher(None, manager) is False
    assert state.dialogs[0].destroyed == 1
    assert state.restored == 1


def test_launcher_restores_focus_even_when_destroy_raises(monkeypatch):
    state, manager = fixture(monkeypatch, "uk", "destroy")
    with pytest.raises(RuntimeError, match="native destruction failed"):
        show_command_launcher(None, manager)
    assert state.dialogs[0].destroyed == 1
    assert state.restored == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_failed_settings_setup_revokes_callbacks_before_destroy(monkeypatch, language):
    state, manager = fixture(monkeypatch, language, 'focus')
    owner = object.__new__(KeyboardSettingsDialog)
    dialog_factory = sys.modules['wx'].Dialog
    def dialog(*args, **kwargs):
        widget = dialog_factory(*args, **kwargs)
        destroy = widget.Destroy
        def late_destroy():
            destroy()
            owner.commands.GetSelection = lambda: pytest.fail('late access to destroyed commands')
            owner.rebuild()
            owner.selected()
        widget.Destroy = late_destroy
        return widget
    monkeypatch.setattr(sys.modules['wx'], 'Dialog', dialog)
    with pytest.raises(SetupFailure, match='focus'):
        owner.__init__(None, manager)
    assert state.dialogs[0].destroyed == 1
    assert owner._settled


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('route,phase', [('settings', 'layout'), ('settings', 'modal'),
                                         ('launcher', 'layout'), ('launcher', 'modal')])
def test_primary_keyboard_error_survives_failed_destroy(monkeypatch, language, route, phase):
    state, manager = fixture(monkeypatch, language, phase)
    dialog_factory = sys.modules['wx'].Dialog
    def dialog(*args, **kwargs):
        widget = dialog_factory(*args, **kwargs)
        destroy = widget.Destroy
        def failed_destroy():
            destroy()
            raise RuntimeError('synthetic native cleanup failure')
        widget.Destroy = failed_destroy
        return widget
    monkeypatch.setattr(sys.modules['wx'], 'Dialog', dialog)
    show = show_keyboard_settings if route == 'settings' else show_command_launcher
    with pytest.raises(SetupFailure, match=phase) as caught:
        show(None, manager)
    assert state.dialogs[0].destroyed == 1
    assert state.restored == 1
    assert any('Keyboard dialog cleanup also failed' in note for note in caught.value.__notes__)


# RES-13 keymap editor: single settlement, nested picker ownership and stale results.
def single_settlement_editor():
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
    d = single_settlement_editor()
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
    d = single_settlement_editor()
    d.manager.apply_overrides.side_effect = [OSError('not saved'), None]
    d.save()
    d.dialog.EndModal.assert_not_called()
    d.save()
    assert d.manager.apply_overrides.call_count == 2
    d.dialog.EndModal.assert_called_once_with(1)


def test_cancel_before_native_destruction_revokes_late_save():
    d = single_settlement_editor()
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
    def IsModal(self):
        return not self.state.destroying
    def IsShown(self):
        return not self.state.destroying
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


# Nested file pickers and overwrite confirmation must not publish stale drafts.
def editor(monkeypatch, tmp_path):
    d = object.__new__(ks.KeyboardSettingsDialog)
    d.original_store = SimpleNamespace(path=tmp_path / 'private' / 'keyboard-shortcuts.json')
    d.original_overrides = {'main.one': 'Ctrl+1'}
    d.draft = {'main.one': 'Ctrl+2'}
    d.manager = SimpleNamespace(store=d.original_store, overrides=dict(d.original_overrides),
                                validate=Mock(side_effect=dict), apply_overrides=Mock())
    d.contexts = ['main']
    d.context = Mock()
    d.context.GetSelection.return_value = 0
    d.rows = [SimpleNamespace(command_id='main.one')]
    d.commands = Mock()
    d.commands.GetSelection.return_value = 0
    d.shortcut = Mock()
    d.shortcut.GetValue.return_value = 'Ctrl+3'
    d.dialog = Mock()
    d.rebuild = Mock()
    d._message = Mock()
    d.tr = lambda message: message
    selected = tmp_path / 'external.json'
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetPath.return_value = str(selected)
    d.wx = SimpleNamespace(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8,
                           FileDialog=Mock(return_value=chooser))
    reader = Mock()
    reader.return_value.load.return_value = {'main.one': 'Ctrl+4'}
    approval = Mock(return_value=object())
    writer = Mock()
    monkeypatch.setattr(ks, 'KeymapStore', reader)
    monkeypatch.setattr(ks, 'approve_export_destination', approval)
    monkeypatch.setattr(ks, 'write_export', writer)
    return d, chooser, reader, approval, writer


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
@pytest.mark.parametrize('callback', ['assign', 'reset_selected', 'reset_all', 'save',
                                      'import_map', 'export_map'])
def test_nested_picker_blocks_parent_mutations(monkeypatch, tmp_path, operation, callback):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def show():
        if chooser.ShowModal.call_count == 1:
            getattr(d, callback)()
            return 1
        return 0
    chooser.ShowModal.side_effect = show
    getattr(d, operation)()
    d.wx.FileDialog.assert_called_once()
    chooser.Destroy.assert_called_once()
    d.manager.apply_overrides.assert_not_called()
    d.dialog.EndModal.assert_not_called()
    if operation == 'import_map':
        assert d.draft == {'main.one': 'Ctrl+4'}
        reader.return_value.load.assert_called_once()
        writer.assert_not_called()
        d.rebuild.assert_called_once()
    else:
        assert d.draft == {'main.one': 'Ctrl+2'}
        reader.assert_not_called()
        writer.assert_called_once()
        assert json.loads(writer.call_args.args[1])['bindings'] == d.draft
        d.rebuild.assert_not_called()


def invalidate(d, kind):
    if kind == 'close':
        d._settled = True
    elif kind == 'root':
        d.manager.store = SimpleNamespace(path=d.original_store.path.parent / 'other.json')
    elif kind == 'overrides':
        d.manager.overrides = {'main.one': 'Ctrl+5'}
    else:
        d.draft = {'main.one': 'Ctrl+6'}


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
@pytest.mark.parametrize('stage', ['picker', 'destroy'])
@pytest.mark.parametrize('kind', ['close', 'root', 'overrides', 'draft'])
def test_stale_picker_result_does_not_read_or_write(monkeypatch, tmp_path, operation, stage, kind):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def stale():
        invalidate(d, kind)
        return 1
    if stage == 'picker':
        chooser.ShowModal.side_effect = stale
    else:
        chooser.Destroy.side_effect = stale
    getattr(d, operation)()
    chooser.Destroy.assert_called_once()
    reader.assert_not_called()
    approval.assert_not_called()
    writer.assert_not_called()
    d.rebuild.assert_not_called()
    if kind == 'close':
        d._message.assert_not_called()


@pytest.mark.parametrize('kind', ['close', 'root', 'overrides', 'draft'])
def test_stale_overwrite_confirmation_cannot_publish(monkeypatch, tmp_path, kind):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def confirm(*args, **kwargs):
        invalidate(d, kind)
        return object()
    approval.side_effect = confirm
    d.export_map()
    approval.assert_called_once()
    writer.assert_not_called()
    if kind == 'close':
        d._message.assert_not_called()


@pytest.mark.parametrize('callback', ['assign', 'reset_selected', 'reset_all', 'save',
                                      'import_map', 'export_map'])
def test_overwrite_confirmation_cannot_reenter_parent(monkeypatch, tmp_path, callback):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    def confirm(*args, **kwargs):
        if approval.call_count == 1:
            getattr(d, callback)()
        return object()
    approval.side_effect = confirm
    d.export_map()
    approval.assert_called_once()
    d.wx.FileDialog.assert_called_once()
    d.manager.apply_overrides.assert_not_called()
    d.dialog.EndModal.assert_not_called()
    writer.assert_called_once()
    assert json.loads(writer.call_args.args[1])['bindings'] == {'main.one': 'Ctrl+2'}
    assert d.draft == {'main.one': 'Ctrl+2'}


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
def test_picker_failure_is_reported_and_retry_is_possible(monkeypatch, tmp_path, operation):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    chooser.ShowModal.side_effect = [RuntimeError('picker failed'), 1]
    getattr(d, operation)()
    chooser.Destroy.assert_called_once()
    assert 'picker failed' in d._message.call_args.args[0]
    reader.assert_not_called()
    writer.assert_not_called()
    getattr(d, operation)()
    assert chooser.Destroy.call_count == 2
    if operation == 'import_map':
        reader.return_value.load.assert_called_once()
    else:
        writer.assert_called_once()


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
def test_cancel_releases_nested_lock_without_publication(monkeypatch, tmp_path, operation):
    d, chooser, reader, approval, writer = editor(monkeypatch, tmp_path)
    chooser.ShowModal.side_effect = [0, 1]
    getattr(d, operation)()
    reader.assert_not_called()
    writer.assert_not_called()
    d._message.assert_not_called()
    getattr(d, operation)()
    assert chooser.Destroy.call_count == 2
    assert reader.call_count + writer.call_count == 1
