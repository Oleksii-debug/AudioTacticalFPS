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


class Edit:
    def __init__(self):
        self.handle = 91
        self.value = "Existing query & literal text"
        self.name = ""
        self.bindings = []

    def GetHandle(self):
        return self.handle

    def SetName(self, text):
        self.name = text

    def Bind(self, event, callback):
        self.bindings.append((event, callback))


class NameServices:
    def __init__(self):
        self.names = []
        self.cleared = []
        self.released = 0

    def set_name(self, hwnd, text):
        self.names.append((hwnd, text))

    def clear_name(self, hwnd):
        self.cleared.append(hwnd)

    def close(self):
        self.released += 1


class LabelledBoundary(NativeBoundary):
    def __init__(self, label, edit):
        super().__init__(label)
        self.edit = edit
        self.valid_pair = True
        self.changed = []

    def edit_owner(self, hwnd):
        if hwnd != 91 or self.edit.handle != hwnd:
            raise RuntimeError("The edit is no longer owned.")

    def edit_pair(self, label, edit):
        self.edit_owner(edit)
        if not self.valid_pair or label != 73 or self.label.handle != label:
            raise RuntimeError("The label/edit pair changed.")

    def name_changed(self, hwnd):
        self.changed.append(hwnd)


@pytest.fixture
def labelled_msw(monkeypatch):
    label, edit = Label(), Edit()
    api = LabelledBoundary(label, edit)
    services = []
    def create_service():
        service = NameServices()
        services.append(service)
        return service
    monkeypatch.setattr(literal.sys, "platform", "win32")
    monkeypatch.setitem(literal.sys.modules, "wx", SimpleNamespace(
        Platform="__WXMSW__", StaticText=Label, TextCtrl=Edit,
        EVT_WINDOW_DESTROY="owned-destroy"))
    monkeypatch.setattr(literal, "_WindowsStaticText", lambda: api)
    monkeypatch.setattr(literal, "_AccPropServices", create_service)
    return label, edit, api, services


def test_literal_native_edit_name_updates_and_resets_without_touching_query(labelled_msw):
    label, edit, api, services = labelled_msw
    query = edit.value
    values = ("Search words or phrase", "Selected: Prameň & AT&T 😀",
              "Selected: & Q&&A & {title}", "Search words or phrase")
    for text in values:
        literal.set_literal_static_text(label, text, labelled_edit=edit)
        assert label.native == label.GetLabelText() == edit.name == text
        assert edit.value == query and edit.handle == 91 and label.handle == 73
        if text == values[0] and not services:
            assert not edit.bindings  # Ordinary names keep the system fallback.
    assert len(services) == 1 and len(edit.bindings) == 1
    assert services[0].names == [(91, text) for text in values[1:]]
    assert api.changed == [91, 91, 91]
    assert not services[0].cleared and not services[0].released


def test_literal_name_cleanup_is_for_the_owned_edit_and_survives_label_destruction(labelled_msw):
    label, edit, api, services = labelled_msw
    literal.set_literal_static_text(label, "Title & author", labelled_edit=edit)
    callback = edit.bindings[0][1]
    skipped = []
    callback(SimpleNamespace(GetEventObject=lambda: label,
                             Skip=lambda: skipped.append("label")))
    assert not services[0].cleared
    label.handle = 0  # wx may destroy the preceding sibling first.
    event = SimpleNamespace(GetEventObject=lambda: edit,
                            Skip=lambda: skipped.append("edit"))
    callback(event)
    callback(event)
    assert skipped == ["label", "edit", "edit"]
    assert services[0].cleared == [91] and services[0].released == 1
    assert edit._literal_name_binding.closed
    assert api.changed == [91]


@pytest.mark.parametrize("failure", ["property", "bind"])
def test_failed_initial_annotation_cleans_only_its_owned_names(labelled_msw, monkeypatch, failure):
    label, edit, api, services = labelled_msw
    error = OSError("actual name boundary failed")
    def failed(*args):
        raise error
    monkeypatch.setattr(NameServices if failure == "property" else edit,
                        "set_name" if failure == "property" else "Bind", failed)
    with pytest.raises(OSError) as caught:
        literal.set_literal_static_text(label, "Title & author", labelled_edit=edit)
    assert caught.value is error
    assert not hasattr(edit, "_literal_name_binding")
    assert services[0].cleared == [91] and services[0].released == 1
    assert api.changed == ([] if failure == "property" else [91])


def test_annotation_failure_keeps_primary_error_when_release_also_fails(labelled_msw, monkeypatch):
    label, edit, api, services = labelled_msw
    primary = OSError("property setter failed")
    def fail_set(*args):
        raise primary
    def fail_close(*args):
        raise OSError("COM release failed")
    monkeypatch.setattr(NameServices, "set_name", fail_set)
    monkeypatch.setattr(NameServices, "close", fail_close)
    with pytest.raises(OSError) as caught:
        literal.set_literal_static_text(label, "Title & author", labelled_edit=edit)
    assert caught.value is primary
    assert any("COM release failed" in note for note in primary.__notes__)
    assert services[0].cleared == [91] and not api.changed


@pytest.mark.parametrize("change", ["pair", "handle", "other-label", "native-text"])
def test_changed_or_mismatched_pair_cannot_receive_a_new_name(labelled_msw, change):
    label, edit, api, services = labelled_msw
    literal.set_literal_static_text(label, "Title & author", labelled_edit=edit)
    binding = edit._literal_name_binding
    if change == "pair":
        api.valid_pair = False
    elif change == "handle":
        edit.handle = 92
    elif change == "native-text":
        label.native = "Other visible title"
    with pytest.raises(RuntimeError):
        if change == "other-label":
            literal._bind_literal_edit_name(Label(), edit, "Other & title",
                SimpleNamespace(EVT_WINDOW_DESTROY="destroy"), api)
        else:
            binding.update("Title & author")
    assert services[0].names == [(91, "Title & author")]
    assert api.changed == [91]


def test_unowned_pair_is_rejected_before_creating_a_property_service(labelled_msw):
    label, edit, api, services = labelled_msw
    api.valid_pair = False
    with pytest.raises(RuntimeError, match="pair changed"):
        literal.set_literal_static_text(label, "Title & author", labelled_edit=edit)
    assert not services and not edit.bindings


def test_name_cleanup_does_not_clear_a_reused_handle(labelled_msw):
    label, edit, api, services = labelled_msw
    literal.set_literal_static_text(label, "Title & author", labelled_edit=edit)
    edit.handle = 92
    skipped = []
    event = SimpleNamespace(GetEventObject=lambda: edit, Skip=lambda: skipped.append(True))
    with pytest.raises(RuntimeError, match="handle changed"):
        edit.bindings[0][1](event)
    assert skipped == [True]
    assert not services[0].cleared and services[0].released == 1


def test_portable_labelled_edit_keeps_logical_name_without_loading_com(monkeypatch):
    label, edit = Label(), Edit()
    monkeypatch.setattr(literal.sys, "platform", "linux")
    def forbidden():
        raise AssertionError("The portable path must not create a COM service.")
    monkeypatch.setattr(literal, "_AccPropServices", forbidden)
    literal.set_literal_static_text(label, "Prameň & AT&T", labelled_edit=edit)
    assert edit.name == label.GetLabelText() == "Prameň & AT&T"
    assert edit.value == "Existing query & literal text"
    assert not edit.bindings


def test_native_label_cannot_annotate_a_control_double(labelled_msw):
    label, edit, api, services = labelled_msw
    with pytest.raises(RuntimeError, match="actual TextCtrl"):
        literal.set_literal_static_text(label, "Title & author",
                                       labelled_edit=SimpleNamespace(SetName=lambda value: None))
    assert not services and not api.changed


def paired_api(*, process=None, thread=9, edit_class="Edit", previous=73, parent=11):
    api = owner_api(process=process, thread=thread)
    def window_class(hwnd, output, count):
        text = "Static" if hwnd == 73 else edit_class
        output.value = text
        return len(text)
    api.user32.GetClassNameW = window_class
    api.user32.GetWindow = lambda hwnd, relation: previous if relation == 3 else None
    api.user32.GetParent = lambda hwnd: 11 if hwnd == 73 else parent
    return api


@pytest.mark.parametrize("options", [
    {"process": os.getpid() + 1}, {"thread": 10}, {"edit_class": "Button"},
    {"previous": 72}, {"parent": 12},
])
def test_annotation_requires_the_actual_owned_native_label_edit_pair(options):
    paired_api().edit_pair(73, 91)
    with pytest.raises(RuntimeError):
        paired_api(**options).edit_pair(73, 91)


def test_name_change_notification_targets_only_the_native_edit():
    api = literal._WindowsStaticText.__new__(literal._WindowsStaticText)
    calls = []
    api.user32 = SimpleNamespace(NotifyWinEvent=lambda *args: calls.append(args))
    api.name_changed(91)
    assert calls == [(0x800C, 91, -4, 0)]


@pytest.fixture
def com_boundary(monkeypatch):
    # Exercise our actual COM-wrapper argument/lifetime contract portably.
    # This does not claim Windows registration, MSAA or UIA execution.
    from types import ModuleType
    calls = []
    class Guid(ctypes.Structure):
        _fields_ = [("text", ctypes.c_wchar * 40)]
        def __init__(self, text):
            super().__init__()
            self.text = text
    class Service:
        def SetHwndPropStr(self, hwnd, object_id, child_id, prop, text):
            calls.append(("set", hwnd, object_id, child_id, prop.text, text))
        def ClearHwndProps(self, hwnd, object_id, child_id, properties, count):
            calls.append(("clear", hwnd, object_id, child_id,
                          tuple(properties[i].text for i in range(count))))
    module, client = ModuleType("comtypes"), ModuleType("comtypes.client")
    module.__path__ = []
    module.client = client
    module.GUID = Guid
    module.COINIT_APARTMENTTHREADED = 2
    module.CLSCTX_INPROC_SERVER = 1
    module.CoInitializeEx = lambda mode: calls.append(("initialize", mode))
    module.CoUninitialize = lambda: calls.append(("uninitialize",))
    interface = object()
    service = Service()
    def get_module(identity):
        calls.append(("typelib", identity))
        return SimpleNamespace(IAccPropServices=interface)
    def create_object(identity, *, interface, clsctx):
        calls.append(("object", identity, interface, clsctx))
        return service
    client.GetModule, client.CreateObject = get_module, create_object
    monkeypatch.setitem(literal.sys.modules, "comtypes", module)
    monkeypatch.setitem(literal.sys.modules, "comtypes.client", client)
    return SimpleNamespace(calls=calls, module=module, client=client,
                           interface=interface, service=service)


def test_registered_system_service_sets_and_clears_only_both_name_properties(com_boundary):
    boundary = com_boundary
    service = literal._AccPropServices()
    text = "Однакова назва — Prameň & AT&T 😀"
    service.set_name(91, text)
    service.clear_name(91)
    service.close()
    service.close()
    assert boundary.calls == [
        ("initialize", 2),
        ("typelib", ("{1ea4dbf0-3c3b-11cf-810c-00aa00389b71}", 1, 1)),
        ("object", "{b5f8350b-0548-48b1-a6ee-88bd00b4a5e7}", boundary.interface, 1),
        ("set", 91, 0xFFFFFFFC, 0, "{608d3df8-8128-4aa7-a428-f55e49267291}", text),
        ("set", 91, 0xFFFFFFFC, 0, "{c3a6921b-4a99-44f1-bca6-61187052c431}", text),
        ("clear", 91, 0xFFFFFFFC, 0, ("{608d3df8-8128-4aa7-a428-f55e49267291}",
                                  "{c3a6921b-4a99-44f1-bca6-61187052c431}")),
        ("uninitialize",),
    ]
    assert service._service is None
    with pytest.raises(RuntimeError, match="has closed"):
        service.set_name(91, text)


@pytest.mark.parametrize("step", ["typelib", "object"])
def test_system_service_constructor_failure_balances_only_its_com_initialization(
        com_boundary, monkeypatch, step):
    primary = OSError("system COM setup failed")
    def fail(*args, **kwargs):
        raise primary
    monkeypatch.setattr(com_boundary.client,
                        "GetModule" if step == "typelib" else "CreateObject", fail)
    with pytest.raises(OSError) as caught:
        literal._AccPropServices()
    assert caught.value is primary
    assert com_boundary.calls[0] == ("initialize", 2)
    assert com_boundary.calls[-1] == ("uninitialize",)
    assert com_boundary.calls.count(("uninitialize",)) == 1


def test_failed_com_initialization_is_not_uninitialized(com_boundary, monkeypatch):
    primary = OSError("wrong COM apartment")
    def fail(mode):
        raise primary
    monkeypatch.setattr(com_boundary.module, "CoInitializeEx", fail)
    with pytest.raises(OSError) as caught:
        literal._AccPropServices()
    assert caught.value is primary
    assert not com_boundary.calls


def test_com_reference_cannot_be_used_or_released_on_another_thread(com_boundary, monkeypatch):
    service = literal._AccPropServices()
    actual_thread = service._thread
    monkeypatch.setattr(literal, "threading", SimpleNamespace(get_ident=lambda: actual_thread + 1))
    for action in (lambda: service.set_name(91, "Title & author"),
                   lambda: service.clear_name(91), service.close):
        with pytest.raises(RuntimeError, match="another UI thread"):
            action()
    assert not service._closed and service._service is com_boundary.service
    assert not any(row[0] in ("set", "clear", "uninitialize") for row in com_boundary.calls)
    monkeypatch.setattr(literal, "threading", SimpleNamespace(get_ident=lambda: actual_thread))
    service.close()
    assert com_boundary.calls[-1] == ("uninitialize",)
