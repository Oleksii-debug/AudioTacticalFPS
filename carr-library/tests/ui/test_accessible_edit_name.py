"""Actual annotation/lifecycle code at a controlled native COM boundary.

The cross-process UIA/MSAA probes retain exact literal-name assertions; these
portable tests do not stand in for that Windows provider acceptance.
"""
import ctypes
import os
import sys
from types import SimpleNamespace
import uuid

import pytest

from carr_library.ui import accessible_edit_name as names


def guid(value):
    return str(uuid.UUID(bytes_le=bytes(value)))


class Function:
    def __init__(self, call):
        self.call = call

    def __call__(self, *args):
        return self.call(*args)


class System:
    """Real ctypes interface/vtable; only OS entry points are synthetic."""
    def __init__(self, monkeypatch, *, apartment=0):
        self.calls = []
        self.apartment = apartment
        self.initialize_result = 0
        self.create_result = 0
        self.create_null = False
        self.set_results = [0, 0]
        self.clear_result = 0
        self.process = os.getpid()
        self.thread = 91
        self.kind = "Edit"
        factory = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
        monkeypatch.setattr(ctypes, "WINFUNCTYPE", factory, raising=False)
        pointer, integer, unsigned = ctypes.c_void_p, ctypes.c_int32, ctypes.c_uint32

        def release(this):
            self.calls.append(("release", this))
            return 0

        def set_name(this, hwnd, object_id, child_id, property_id, text):
            self.calls.append(("set", this, hwnd, object_id, child_id, guid(property_id), text))
            return self.set_results.pop(0)

        def clear(this, hwnd, object_id, child_id, properties, count):
            self.calls.append(("clear", this, hwnd, object_id, child_id,
                               tuple(guid(properties[index]) for index in range(count))))
            return self.clear_result

        self.callbacks = [
            factory(unsigned, pointer)(release),
            factory(integer, pointer, pointer, unsigned, unsigned, names._GUID,
                    ctypes.c_wchar_p)(set_name),
            factory(integer, pointer, pointer, unsigned, unsigned,
                    ctypes.POINTER(names._GUID), integer)(clear),
        ]
        self.vtable = (pointer * 10)()
        for slot, callback in zip((2, 7, 9), self.callbacks):
            self.vtable[slot] = ctypes.cast(callback, pointer).value
        self.interface = (pointer * 1)(ctypes.addressof(self.vtable))
        self.address = ctypes.addressof(self.interface)

        def window_owner(hwnd, output):
            ctypes.cast(output, ctypes.POINTER(unsigned)).contents.value = self.process
            self.calls.append(("owner", hwnd))
            return self.thread

        def window_class(hwnd, output, count):
            output.value = self.kind
            return len(self.kind)

        def initialize(reserved, flags):
            self.calls.append(("initialize", reserved, flags))
            return self.initialize_result

        def create(clsid, outer, context, iid, output):
            self.calls.append(("create",
                guid(ctypes.cast(clsid, ctypes.POINTER(names._GUID)).contents), outer,
                context, guid(ctypes.cast(iid, ctypes.POINTER(names._GUID)).contents)))
            if not self.create_null:
                ctypes.cast(output, ctypes.POINTER(pointer)).contents.value = self.address
            return self.create_result

        self.user32 = SimpleNamespace(
            GetWindowThreadProcessId=Function(window_owner),
            GetClassNameW=Function(window_class),
            NotifyWinEvent=Function(lambda *args: self.calls.append(("notify", *args))),
        )
        self.kernel32 = SimpleNamespace(GetCurrentThreadId=Function(lambda: 91))
        self.ole32 = SimpleNamespace(
            CoGetApartmentType=Function(lambda *args: self.apartment),
            CoInitializeEx=Function(initialize),
            CoCreateInstance=Function(create),
            CoUninitialize=Function(lambda: self.calls.append(("uninitialize",))),
        )
        libraries = {"user32": self.user32, "kernel32": self.kernel32, "ole32": self.ole32}
        monkeypatch.setattr(names.sys, "platform", "win32")
        monkeypatch.setattr(ctypes, "WinDLL",
                            lambda name, **kwargs: libraries[name], raising=False)
        self.api = names._WindowsEditName()


def test_real_vtable_uses_both_literal_property_ids_and_exact_windows_widths(monkeypatch):
    system = System(monkeypatch)
    literal = "Пошук у джерелі — Prameň & AT&T 😀"
    system.api.set(73, literal)
    system.api.notify(73)
    system.api.clear(73)
    assert ctypes.sizeof(names._GUID) == 16
    assert system.ole32.CoCreateInstance.restype is ctypes.c_int32
    assert system.user32.NotifyWinEvent.argtypes == [
        ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32]
    expected_ids = ("c3a6921b-4a99-44f1-bca6-61187052c431",
                    "608d3df8-8128-4aa7-a428-f55e49267291")
    assert [row for row in system.calls if row[0] == "set"] == [
        ("set", system.address, 73, 0xFFFFFFFC, 0, identity, literal)
        for identity in expected_ids]
    assert [row for row in system.calls if row[0] == "clear"] == [
        ("clear", system.address, 73, 0xFFFFFFFC, 0, expected_ids)]
    assert [row for row in system.calls if row[0] == "create"] == [
        ("create", "b5f8350b-0548-48b1-a6ee-88bd00b4a5e7", None, 1,
         "6e26e776-04f0-495d-80e4-3330352e3169")] * 2
    assert ("notify", 0x800C, 73, -4, 0) in system.calls
    assert len([row for row in system.calls if row[0] == "release"]) == 2
    assert not any(row[0] in ("initialize", "uninitialize") for row in system.calls)


@pytest.mark.parametrize("initialize_result", [0, 1])
def test_only_a_new_apartment_is_balanced_including_s_false(monkeypatch, initialize_result):
    system = System(monkeypatch, apartment=names._CO_E_NOTINITIALIZED)
    system.initialize_result = initialize_result
    system.api.set(73, "Literal & name")
    assert ("initialize", None, 2) in system.calls
    assert system.calls[-2:] == [("release", system.address), ("uninitialize",)]


@pytest.mark.parametrize("boundary", ["apartment", "initialize", "create", "null-interface"])
def test_admission_failure_never_sets_names_and_balances_only_owned_resources(monkeypatch, boundary):
    system = System(monkeypatch, apartment=names._CO_E_NOTINITIALIZED)
    if boundary == "apartment":
        system.apartment = 0x80004005
    elif boundary == "initialize":
        system.initialize_result = 0x80010106
    elif boundary == "create":
        system.create_result = 0x80004005
        system.create_null = True
    else:
        system.create_null = True
    with pytest.raises((OSError, RuntimeError)):
        system.api.set(73, "Literal & name")
    assert not any(row[0] in ("set", "clear", "notify", "release") for row in system.calls)
    assert (("uninitialize",) in system.calls) is (boundary in ("create", "null-interface"))


def test_second_property_failure_clears_both_and_preserves_first_cleanup_error(monkeypatch):
    system = System(monkeypatch, apartment=names._CO_E_NOTINITIALIZED)
    system.set_results = [0, 0x80070005]
    system.clear_result = 0x80004005
    method = names._method
    release_error = RuntimeError("release boundary")
    def failing_release(pointer, slot, result, *arguments):
        if slot == 2:
            def failed(*args):
                system.calls.append(("release-error",))
                raise release_error
            return failed
        return method(pointer, slot, result, *arguments)
    monkeypatch.setattr(names, "_method", failing_release)
    with pytest.raises(OSError, match="0x80070005") as failure:
        system.api.set(73, "Literal & name")
    assert any(row[0] == "clear" for row in system.calls)
    assert system.calls[-2:] == [("release-error",), ("uninitialize",)]
    assert any("0x80004005" in note for note in failure.value.__notes__)
    assert any("release boundary" in note for note in failure.value.__notes__)
    assert not any(row[0] == "notify" for row in system.calls)


def test_successful_annotation_does_not_hide_a_final_release_failure(monkeypatch):
    system = System(monkeypatch, apartment=names._CO_E_NOTINITIALIZED)
    method = names._method
    error = RuntimeError("final release")
    def failing_release(pointer, slot, result, *arguments):
        if slot == 2:
            def fail(*args):
                raise error
            return fail
        return method(pointer, slot, result, *arguments)
    monkeypatch.setattr(names, "_method", failing_release)
    with pytest.raises(RuntimeError) as failure:
        system.api.set(73, "literal")
    assert failure.value is error
    assert system.calls[-1] == ("uninitialize",)


def test_foreign_thread_process_class_and_invalid_handles_never_reach_com(monkeypatch):
    system = System(monkeypatch)
    for key, invalid in (("process", os.getpid() + 1), ("thread", 92), ("kind", "Static")):
        old = getattr(system, key)
        setattr(system, key, invalid)
        with pytest.raises(RuntimeError):
            system.api.set(73, "literal")
        setattr(system, key, old)
    for handle in (0, -1, True, 1 << (ctypes.sizeof(ctypes.c_void_p) * 8)):
        with pytest.raises(ValueError):
            system.api.set(handle, "literal")
    assert not any(row[0] in ("create", "initialize", "set") for row in system.calls)


class Edit:
    def __init__(self):
        self.handle = 73
        self.names = []
        self.bindings = []
        self.value = "unchanged query"
        self.focus = object()
        self.tab_neighbours = (object(), object())

    def SetName(self, text):
        self.names.append(text)

    def GetHandle(self):
        return self.handle

    def Bind(self, event, handler):
        self.bindings.append((event, handler))


class Boundary:
    def __init__(self):
        self.calls = []

    def owner(self, hwnd):
        self.calls.append(("owner", hwnd))

    def set(self, hwnd, text):
        self.calls.append(("set", hwnd, text))

    def notify(self, hwnd):
        self.calls.append(("notify", hwnd))

    def clear(self, hwnd):
        self.calls.append(("clear", hwnd))


class DestroyEvent:
    def __init__(self, control):
        self.control = control
        self.skips = 0

    def GetEventObject(self):
        return self.control

    def Skip(self):
        self.skips += 1


@pytest.fixture
def control(monkeypatch):
    edit, api = Edit(), Boundary()
    monkeypatch.setattr(names.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "wx", SimpleNamespace(
        Platform="__WXMSW__", TextCtrl=Edit, EVT_WINDOW_DESTROY=object()))
    monkeypatch.setattr(names, "_WindowsEditName", lambda: api)
    return edit, api


def test_update_reset_and_destruction_use_one_binding_without_changing_query_or_focus(control):
    edit, api = control
    value, focus, tab = edit.value, edit.focus, edit.tab_neighbours
    captions = ["Selected: Prameň & AT&T", "Search words or phrase", "Видання: & & джерело"]
    for caption in captions:
        names.set_accessible_edit_name(edit, caption)
    assert edit.names == captions
    assert [row[2] for row in api.calls if row[0] == "set"] == captions
    assert len(edit.bindings) == 1
    assert (edit.value, edit.focus, edit.tab_neighbours) == (value, focus, tab)
    handler = edit.bindings[0][1]
    unrelated = DestroyEvent(object())
    handler(unrelated)
    assert unrelated.skips == 1 and not any(row[0] == "clear" for row in api.calls)
    destroyed = DestroyEvent(edit)
    handler(destroyed)
    handler(destroyed)
    assert destroyed.skips == 2
    assert getattr(edit, names._BINDING).control is None
    assert [row for row in api.calls if row[0] == "clear"] == [("clear", 73)]
    with pytest.raises(RuntimeError, match="destroyed or replaced"):
        names.set_accessible_edit_name(edit, "stale")
    assert edit.names == captions


def test_replaced_handle_is_refused_before_logical_or_native_update(control):
    edit, api = control
    names.set_accessible_edit_name(edit, "first")
    original = list(api.calls)
    edit.handle = 74
    with pytest.raises(RuntimeError, match="destroyed or replaced"):
        names.set_accessible_edit_name(edit, "wrong control")
    assert api.calls == original and edit.names == ["first"]
    event = DestroyEvent(edit)
    with pytest.raises(RuntimeError, match="destroyed or replaced"):
        edit.bindings[0][1](event)
    assert event.skips == 1
    assert getattr(edit, names._BINDING).closed
    assert not any(row[0] == "clear" for row in api.calls)


def test_destruction_keeps_first_failure_and_never_reuses_the_handle(control, monkeypatch):
    edit, api = control
    names.set_accessible_edit_name(edit, "first")
    first = OSError("clear native names")
    def failed(hwnd):
        raise first
    monkeypatch.setattr(api, "clear", failed)
    event = DestroyEvent(edit)
    def skip_failure():
        event.skips += 1
        raise RuntimeError("secondary event failure")
    monkeypatch.setattr(event, "Skip", skip_failure)
    with pytest.raises(OSError) as failure:
        edit.bindings[0][1](event)
    assert failure.value is first
    assert event.skips == 1 and getattr(edit, names._BINDING).closed
    assert any("secondary event failure" in note for note in first.__notes__)


def test_owner_refusal_precedes_wx_mutation(control, monkeypatch):
    edit, api = control
    def foreign(hwnd):
        raise RuntimeError("foreign UI thread")
    monkeypatch.setattr(api, "owner", foreign)
    with pytest.raises(RuntimeError, match="foreign UI thread"):
        names.set_accessible_edit_name(edit, "rejected")
    assert edit.names == [] and edit.bindings == []


@pytest.mark.parametrize("text", [None, 1, "NUL\0name", "\ud800"])
def test_invalid_names_do_not_touch_wx_or_native_state(control, text):
    edit, api = control
    with pytest.raises((ValueError, UnicodeError)):
        names.set_accessible_edit_name(edit, text)
    assert edit.names == [] and edit.bindings == [] and api.calls == []


@pytest.mark.parametrize("platform,loaded_wx", [
    ("linux", None), ("win32", None),
    ("win32", SimpleNamespace(Platform="__WXMSW__", TextCtrl=type("RealEdit", (), {}))),
])
def test_other_ports_and_control_doubles_require_no_optional_native_dependency(
        monkeypatch, platform, loaded_wx):
    monkeypatch.setattr(names.sys, "platform", platform)
    if loaded_wx is None:
        monkeypatch.delitem(sys.modules, "wx", raising=False)
    else:
        monkeypatch.setitem(sys.modules, "wx", loaded_wx)
    def forbidden():
        raise AssertionError("No native control was supplied")
    monkeypatch.setattr(names, "_WindowsEditName", forbidden)
    edit = Edit()
    names.set_accessible_edit_name(edit, "Literal & caption")
    assert edit.names == ["Literal & caption"] and edit.bindings == []
