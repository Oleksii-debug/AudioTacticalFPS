"""Literal-label contracts; real UIA/MSAA acceptance remains in the native probe."""
import ctypes
import os
from types import SimpleNamespace

import pytest

from carr_library.ui import literal_static_text as literal


class Label:
    def __init__(self):
        self.logical = ""
        self.native = ""
        self.handle = 73

    def SetLabelText(self, text):
        # This is the documented wxControl::EscapeMnemonics operation.
        self.logical = text.replace("&", "&&")
        self.native = self.logical

    def GetLabelText(self):
        return self.logical.replace("&&", "&")

    def GetHandle(self):
        return self.handle


class NativeBoundary:
    def __init__(self, label):
        self.label = label
        self.flags = 0x50000100
        self.calls = []
        self.bad_style = False
        self.bad_text = False

    def owner(self, hwnd):
        assert hwnd == self.label.handle
        self.calls.append(("owner", hwnd))

    def style(self, hwnd):
        self.calls.append(("style", hwnd))
        return self.flags | (0x1000 if self.bad_style else 0)

    def change_style(self, hwnd, value):
        self.calls.append(("change_style", hwnd, value))
        self.flags = value

    def change_text(self, hwnd, text):
        self.calls.append(("change_text", hwnd, text))
        self.label.native = text + ("&" if self.bad_text else "")

    def read_text(self, hwnd, units):
        self.calls.append(("read_text", hwnd, units))
        return self.label.native


@pytest.fixture
def msw(monkeypatch):
    label = Label()
    api = NativeBoundary(label)
    monkeypatch.setattr(literal.sys, "platform", "win32")
    monkeypatch.setitem(literal.sys.modules, "wx",
                        SimpleNamespace(Platform="__WXMSW__", StaticText=Label))
    monkeypatch.setattr(literal, "_WindowsStaticText", lambda: api)
    return label, api


@pytest.mark.parametrize("text", [
    "Однакова назва — Prameň & AT&T",
    "AT&T & Q&&A & {title}",
    "Leading &A; second &B; trailing &",
    "😀 & 𝄞 & Джерело",
    "&",
    "",
])
def test_exact_literal_reaches_native_text_without_changing_wx_text_or_handle(msw, text):
    label, api = msw
    original = api.flags
    literal.set_literal_static_text(label, text)
    assert label.logical == text.replace("&", "&&")
    assert label.GetLabelText() == text
    assert label.native == text
    assert label.handle == 73
    assert api.flags == original | literal.SS_NOPREFIX
    assert ("change_style", 73, original | literal.SS_NOPREFIX) in api.calls
    assert api.calls[-1] == ("read_text", 73, len(text.encode("utf-16-le")) // 2)


def test_same_native_label_is_updated_and_reset_without_replacing_or_reordering_it(msw):
    label, api = msw
    for text in ("Selected edition: Prameň & AT&T", "Search words or phrase",
                 "Вибране видання: & & Джерело"):
        literal.set_literal_static_text(label, text)
        assert label.native == label.GetLabelText() == text
        assert label.handle == 73
    assert len([row for row in api.calls if row[0] == "change_style"]) == 1
    assert len([row for row in api.calls if row[0] == "change_text"]) == 3


def test_mismatched_complete_native_text_is_an_error_not_a_fallback(msw):
    label, api = msw
    api.bad_text = True
    with pytest.raises(RuntimeError, match="complete literal text"):
        literal.set_literal_static_text(label, "Prameň & AT&T")


def test_native_style_and_operation_failures_are_not_hidden(msw, monkeypatch):
    label, api = msw
    original = api.style
    calls = 0
    def changed(hwnd):
        nonlocal calls
        calls += 1
        return original(hwnd) | (0x1000 if calls == 2 else 0)
    monkeypatch.setattr(api, "style", changed)
    with pytest.raises(RuntimeError, match="style was not retained"):
        literal.set_literal_static_text(label, "Literal & title")
    assert not any(row[0] == "change_text" for row in api.calls)


@pytest.mark.parametrize("method", ["owner", "change_style", "change_text", "read_text"])
def test_native_failures_propagate_without_claiming_a_name(msw, monkeypatch, method):
    label, api = msw
    def failed(*args):
        raise OSError("actual native boundary failed")
    monkeypatch.setattr(api, method, failed)
    with pytest.raises(OSError, match="actual native boundary"):
        literal.set_literal_static_text(label, "Prameň & AT&T")


def test_other_ports_keep_the_existing_wx_literal_behavior(monkeypatch):
    monkeypatch.setattr(literal.sys, "platform", "linux")
    def forbidden():
        raise AssertionError("another port must not load Windows APIs")
    monkeypatch.setattr(literal, "_WindowsStaticText", forbidden)
    label = Label()
    literal.set_literal_static_text(label, "Prameň & AT&T")
    assert label.GetLabelText() == "Prameň & AT&T"


def test_control_doubles_never_become_claimed_native_windows(monkeypatch):
    monkeypatch.setattr(literal.sys, "platform", "win32")
    class ActualStatic:
        pass
    monkeypatch.setitem(literal.sys.modules, "wx",
                        SimpleNamespace(Platform="__WXMSW__", StaticText=ActualStatic))
    def forbidden():
        raise AssertionError("a control double has no owned native HWND")
    monkeypatch.setattr(literal, "_WindowsStaticText", forbidden)
    label = Label()
    literal.set_literal_static_text(label, "Prameň & AT&T")
    assert label.GetLabelText() == "Prameň & AT&T"


@pytest.mark.parametrize("text", [None, 1, "NUL\0title", "\ud800"])
def test_invalid_native_strings_are_rejected_before_changing_logical_label(msw, text):
    label, api = msw
    with pytest.raises((ValueError, UnicodeError)):
        literal.set_literal_static_text(label, text)
    assert label.logical == ""
    assert not api.calls


def owner_api(*, process=None, thread=9, kind="Static"):
    api = literal._WindowsStaticText.__new__(literal._WindowsStaticText)
    def window_owner(hwnd, output):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_uint32)).contents.value = (
            os.getpid() if process is None else process)
        return thread
    def window_class(hwnd, output, count):
        output.value = kind
        return len(kind)
    api.user32 = SimpleNamespace(GetWindowThreadProcessId=window_owner,
                                 GetClassNameW=window_class)
    api.kernel32 = SimpleNamespace(GetCurrentThreadId=lambda: 9)
    return api


def test_native_wrapper_accepts_only_owned_static_on_the_current_ui_thread():
    owner_api().owner(73)
    for options in ({"process": os.getpid() + 1}, {"thread": 10}, {"kind": "Edit"}):
        with pytest.raises(RuntimeError):
            owner_api(**options).owner(73)
    for handle in (0, -1, True, 1 << (ctypes.sizeof(ctypes.c_void_p) * 8)):
        with pytest.raises(ValueError):
            owner_api().owner(handle)


@pytest.fixture
def last_error(monkeypatch):
    state = [0]
    monkeypatch.setattr(ctypes, "set_last_error", lambda value: state.__setitem__(0, value),
                        raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: state[0], raising=False)
    return state


def test_native_zero_result_is_checked_with_real_last_error_contract(last_error):
    assert literal._WindowsStaticText._zero_checked(lambda: 0) == 0
    def failure():
        last_error[0] = 5
        return 0
    with pytest.raises(OSError):
        literal._WindowsStaticText._zero_checked(failure)


def test_style_refresh_preserves_size_position_order_and_activation(last_error):
    api = literal._WindowsStaticText.__new__(literal._WindowsStaticText)
    calls = []
    api.set_style = lambda *args: calls.append(("style", args)) or 0x50000100
    api.user32 = SimpleNamespace(SetWindowPos=lambda *args: calls.append(("position", args)) or 1)
    api.change_style(73, 0x50000180)
    assert calls[0] == ("style", (73, -16, 0x50000180))
    assert calls[1] == ("position", (73, None, 0, 0, 0, 0, 0x0037))


def test_native_readback_uses_complete_utf16_length_and_rejects_truncation(last_error):
    api = literal._WindowsStaticText.__new__(literal._WindowsStaticText)
    text = "😀 & AT&T"
    units = len(text.encode("utf-16-le")) // 2
    def read(hwnd, output, count):
        assert count == units + 1
        output.value = text
        return units
    api.user32 = SimpleNamespace(GetWindowTextLengthW=lambda hwnd: units, GetWindowTextW=read)
    assert api.read_text(73, units) == text
    with pytest.raises(RuntimeError, match="caption length"):
        api.read_text(73, units - 1)
    api.user32.GetWindowTextW = lambda hwnd, output, count: units - 1
    with pytest.raises(RuntimeError, match="complete literal"):
        api.read_text(73, units)


@pytest.mark.parametrize("module_entry", ["absent", "none"])
@pytest.mark.parametrize("text", ["Prameň & AT&T", "Джерело {title} & текст", ""])
def test_windows_headless_caption_does_not_import_optional_wx(monkeypatch, module_entry, text):
    import builtins
    monkeypatch.setattr(literal.sys, "platform", "win32")
    if module_entry == "absent":
        monkeypatch.delitem(literal.sys.modules, "wx", raising=False)
    else:
        monkeypatch.setitem(literal.sys.modules, "wx", None)
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "wx":
            raise ModuleNotFoundError("No module named 'wx'", name="wx")
        return original_import(name, *args, **kwargs)

    def forbidden():
        raise AssertionError("a headless control has no native HWND")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(literal, "_WindowsStaticText", forbidden)
    label = Label()
    literal.set_literal_static_text(label, text)
    assert label.GetLabelText() == text

def test_windows_control_double_does_not_import_optional_wx(monkeypatch):
    import builtins
    original_import = builtins.__import__
    def guarded_import(name, *args, **kwargs):
        if name == "wx" or name.startswith("wx."):
            raise AssertionError("Optional wx must not be imported for a control double")
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(literal.sys, "platform", "win32")
    monkeypatch.delitem(literal.sys.modules, "wx", raising=False)
    def forbidden():
        raise AssertionError("A portable double has no native STATIC")
    monkeypatch.setattr(literal, "_WindowsStaticText", forbidden)
    label = Label()
    literal.set_literal_static_text(label, "Prameň & AT&T")
    assert label.GetLabelText() == "Prameň & AT&T"


@pytest.mark.parametrize("module_entry", ["absent", "none"])
@pytest.mark.parametrize("text", ["Prameň & AT&T", "Джерело {title} & текст", ""])
def test_windows_headless_caption_does_not_import_optional_wx(monkeypatch, module_entry, text):
    import builtins
    monkeypatch.setattr(literal.sys, "platform", "win32")
    if module_entry == "absent":
        monkeypatch.delitem(literal.sys.modules, "wx", raising=False)
    else:
        monkeypatch.setitem(literal.sys.modules, "wx", None)
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "wx":
            raise ModuleNotFoundError("No module named 'wx'", name="wx")
        return original_import(name, *args, **kwargs)

    def forbidden():
        raise AssertionError("a headless control has no native HWND")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(literal, "_WindowsStaticText", forbidden)
    label = Label()
    literal.set_literal_static_text(label, text)
    assert label.GetLabelText() == text
