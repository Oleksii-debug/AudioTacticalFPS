"""Regression coverage for owned keyboard dialog setup and focus cleanup."""
import sys
from types import SimpleNamespace

import pytest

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
