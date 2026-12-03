"""Actual proxy algorithms with stubbed native/wx boundaries; no native PASS claim."""
import ctypes
from types import SimpleNamespace as N
from unittest.mock import Mock

import pytest

from carr_library.ui import accessible_check_list as module


class Control:
    def __init__(self):
        self.hwnd = 81
        self.checked = [True, False]
        self.bindings = {}
        self.accessible = None

    def GetHandle(self):
        return self.hwnd

    def GetCount(self):
        return len(self.checked)

    def IsChecked(self, index):
        return self.checked[index]

    def Bind(self, event, callback):
        self.bindings[event] = callback

    def SetAccessible(self, accessible):
        self.accessible = accessible


class Accessible:
    def __init__(self, window):
        self.window = window


def wx_boundary():
    # These values come from wx 3.2.8 access.h, not the native MSAA bit table.
    return N(Platform="__WXMSW__", CheckListBox=Control, Accessible=Accessible,
             EVT_WINDOW_DESTROY="destroy", ACC_OK=2, ACC_FAIL=0,
             ACC_NOT_IMPLEMENTED=3, ACC_INVALID_ARG=5,
             ROLE_NONE=0, ROLE_SYSTEM_CHECKBUTTON=12,
             ACC_STATE_SYSTEM_CHECKED=0x20, ACC_STATE_SYSTEM_MIXED=0x10000,
             ACC_STATE_SYSTEM_SELECTED=0x800000, ACC_STATE_SYSTEM_FOCUSED=0x1000,
             ACC_STATE_SYSTEM_FOCUSABLE=0x800, ACC_STATE_SYSTEM_SELECTABLE=0x400000,
             ACC_STATE_SYSTEM_UNAVAILABLE=0x2000000,
             ACC_STATE_SYSTEM_INVISIBLE=0x4000, ACC_STATE_SYSTEM_OFFSCREEN=0x40000)


def installed(monkeypatch):
    wx, control, events = wx_boundary(), Control(), []
    native = N(value=0x00310006)
    api = N(owner=lambda hwnd: events.append(("owner", hwnd)),
            state=lambda hwnd, child: native.value,
            notify=lambda hwnd, child: events.append(("notify", hwnd, child)))
    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setitem(module.sys.modules, "wx", wx)
    monkeypatch.setattr(module, "_WindowsListState", lambda: api)
    module.install_check_list_accessibility(control)
    return control, getattr(control, module._BINDING), wx, native, events


def test_live_checked_role_preserves_independent_native_focus_selection_and_visibility(monkeypatch):
    control, binding, wx, native, _ = installed(monkeypatch)
    proxy = control.accessible
    assert proxy.GetRole(1) == (wx.ACC_OK, wx.ROLE_SYSTEM_CHECKBUTTON)
    preserved = 0x800000 | 0x1000 | 0x800 | 0x400000 | 0x40000
    assert proxy.GetState(1) == (wx.ACC_OK, preserved | 0x20)
    control.checked[0] = False
    assert proxy.GetState(1) == (wx.ACC_OK, preserved)
    # Native selection remains independent of checking. No cached flags survive
    # a later availability/visibility observation.
    native.value = 0x00008003
    assert proxy.GetState(1) == (wx.ACC_OK, 0x2000000 | 0x4000 | 0x800000)
    control.checked[0] = True
    assert proxy.GetState(1) == (wx.ACC_OK, 0x2000000 | 0x4000 | 0x800000 | 0x20)
    assert binding.last_error is None


def test_standard_check_or_mixed_flags_cannot_replace_real_binary_state(monkeypatch):
    control, _, wx, native, _ = installed(monkeypatch)
    native.value = 0x00300030  # Standard proxy bits deliberately disagree.
    control.checked[0] = False
    assert control.accessible.GetState(1) == (wx.ACC_OK, 0x800 | 0x400000)
    control.checked[0] = True
    assert control.accessible.GetState(1) == (wx.ACC_OK, 0x800 | 0x400000 | 0x20)


@pytest.mark.parametrize("child", [-1, 3, True])
def test_invalid_children_never_query_the_native_proxy(monkeypatch, child):
    control, binding, wx, _, _ = installed(monkeypatch)
    binding.api.state = Mock(side_effect=AssertionError("must not query"))
    assert control.accessible.GetState(child) == (wx.ACC_INVALID_ARG, 0)
    assert control.accessible.GetRole(child) == (wx.ACC_INVALID_ARG, wx.ROLE_NONE)
    binding.api.state.assert_not_called()


def test_parent_role_and_state_delegate_to_native_wx_fallback(monkeypatch):
    control, binding, wx, _, _ = installed(monkeypatch)
    binding.api.state = Mock(side_effect=AssertionError("not a child"))
    assert control.accessible.GetState(0) == (wx.ACC_NOT_IMPLEMENTED, 0)
    assert control.accessible.GetRole(0) == (wx.ACC_NOT_IMPLEMENTED, wx.ROLE_NONE)
    binding.api.state.assert_not_called()


@pytest.mark.parametrize("failure", [OSError("native read failed"), 0x40000000])
def test_native_failure_or_unrepresentable_state_cannot_invent_checked_state(monkeypatch, failure):
    control, binding, wx, native, _ = installed(monkeypatch)
    if isinstance(failure, BaseException):
        binding.api.state = Mock(side_effect=failure)
    else:
        native.value = failure
    assert control.accessible.GetState(1) == (wx.ACC_FAIL, 0)
    assert isinstance(binding.last_error, Exception)


def test_native_notification_uses_changed_child_without_changing_selection_or_focus(monkeypatch):
    control, _, _, _, events = installed(monkeypatch)
    control.checked[0] = False
    before = list(control.checked)
    module.notify_check_list_change(control, 0)
    assert events[-1] == ("notify", 81, 1)
    assert control.checked == before
    with pytest.raises(ValueError):
        module.notify_check_list_change(control, 2)
    assert sum(row[0] == "notify" for row in events) == 1


def test_destroy_closes_exact_wrapper_before_reused_numeric_handle_can_be_queried(monkeypatch):
    control, binding, wx, _, events = installed(monkeypatch)
    foreign = N(GetEventObject=lambda: object(), Skip=Mock())
    control.bindings["destroy"](foreign)
    assert not binding.closed
    foreign.Skip.assert_called_once_with()
    own = N(GetEventObject=lambda: control, Skip=Mock())
    control.bindings["destroy"](own)
    assert binding.closed and binding.control is None
    own.Skip.assert_called_once_with()
    count = len(events)
    assert control.accessible.GetState(1) == (wx.ACC_FAIL, 0)
    assert control.accessible.GetRole(1) == (wx.ACC_FAIL, wx.ROLE_NONE)
    assert len(events) == count
    with pytest.raises(RuntimeError, match="replaced"):
        module.notify_check_list_change(control, 0)


def test_changed_native_handle_is_refused_before_state_or_event(monkeypatch):
    control, binding, wx, _, events = installed(monkeypatch)
    control.hwnd = 82
    binding.api.state = Mock(side_effect=AssertionError("must not query"))
    assert control.accessible.GetState(1) == (wx.ACC_FAIL, 0)
    with pytest.raises(RuntimeError, match="replaced"):
        module.notify_check_list_change(control, 0)
    binding.api.state.assert_not_called()
    assert not any(row[0] == "notify" for row in events)


def test_install_is_idempotent_and_other_ports_keep_their_native_control(monkeypatch):
    control, binding, _, _, _ = installed(monkeypatch)
    module.install_check_list_accessibility(control)
    assert getattr(control, module._BINDING) is binding
    monkeypatch.setattr(module.sys, "platform", "linux")
    other = Control()
    module.install_check_list_accessibility(other)
    module.notify_check_list_change(other, 0)
    assert other.accessible is None and other.bindings == {}


def native_boundary(monkeypatch, *, create_result=0, state_result=0, vt=3,
                    clear_error=None, release_error=None):
    calls = []
    api = module._WindowsListState.__new__(module._WindowsListState)
    api.owner = lambda hwnd: calls.append(("owner", hwnd))

    def create(hwnd, object_id, iid, output):
        assert hwnd == 81 and object_id == -4
        assert ctypes.string_at(iid, 16) == bytes.fromhex("e03687613d3ccf11810c00aa00389b71")
        ctypes.cast(output, ctypes.POINTER(ctypes.c_void_p)).contents.value = 99
        calls.append("create")
        return create_result

    def clear(output):
        calls.append("clear")
        if clear_error is not None:
            raise clear_error
        return 0

    def method(pointer, slot, result_type, *arguments):
        assert pointer.value == 99
        if slot == 14:
            assert result_type is ctypes.c_int32
            assert arguments == (module._Variant, ctypes.POINTER(module._Variant))
            def get_state(pointer, child, output):
                assert child.vt == 3 and child.integer == 2
                assert child.reserved1 == child.reserved2 == child.reserved3 == 0
                state = ctypes.cast(output, ctypes.POINTER(module._Variant)).contents
                state.vt, state.integer = vt, 0x00300002
                calls.append("state")
                return state_result
            return get_state
        assert slot == 2 and result_type is ctypes.c_uint32 and arguments == ()
        def release(pointer):
            calls.append("release")
            if release_error is not None:
                raise release_error
            return 0
        return release

    api.oleacc = N(CreateStdAccessibleObject=create)
    api.oleaut32 = N(VariantClear=clear)
    monkeypatch.setattr(module, "_method", method)
    return api, calls


def test_actual_standard_proxy_call_uses_by_value_variant_and_releases_both_owners(monkeypatch):
    assert ctypes.sizeof(module._Variant) == (24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 16)
    assert module._Variant.value.offset == 8
    api, calls = native_boundary(monkeypatch)
    assert api.state(81, 2) == 0x00300002
    assert calls == [("owner", 81), "create", "state", "clear", "release"]


@pytest.mark.parametrize("options,expected", [
    ({"create_result": -2147467259}, "Create the standard"),
    ({"state_result": -2147467259}, "Read standard"),
    ({"state_result": 1}, "not returned"),
    ({"vt": 8}, "non-integer"),
])
def test_native_com_failure_or_wrong_variant_still_releases_owned_proxy(monkeypatch, options, expected):
    api, calls = native_boundary(monkeypatch, **options)
    with pytest.raises((OSError, RuntimeError), match=expected):
        api.state(81, 2)
    assert calls[-2:] == ["clear", "release"]


def test_native_primary_error_survives_all_attempted_cleanup_failures(monkeypatch):
    api, calls = native_boundary(monkeypatch, state_result=-2147467259,
                                 clear_error=OSError("clear secondary"),
                                 release_error=OSError("release secondary"))
    with pytest.raises(OSError, match="Read standard") as caught:
        api.state(81, 2)
    assert calls[-2:] == ["clear", "release"]
    assert any("clear secondary" in note for note in caught.value.__notes__)
    assert any("release secondary" in note for note in caught.value.__notes__)


def test_close_only_failure_cannot_publish_a_valid_native_state(monkeypatch):
    api, calls = native_boundary(monkeypatch, clear_error=OSError("clear failed"))
    with pytest.raises(OSError, match="clear failed"):
        api.state(81, 2)
    assert calls[-2:] == ["clear", "release"]


@pytest.mark.parametrize("pid,thread,kind", [(999, 7, "ListBox"), (1, 8, "ListBox"), (1, 7, "Edit")])
def test_native_owner_refuses_foreign_process_thread_or_control_class(monkeypatch, pid, thread, kind):
    api = module._WindowsListState.__new__(module._WindowsListState)
    monkeypatch.setattr(module.os, "getpid", lambda: 1)
    def owner(hwnd, output):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_uint32)).contents.value = pid
        return thread
    def name(hwnd, output, count):
        output.value = kind
        return len(kind)
    api.user32 = N(GetWindowThreadProcessId=owner, GetClassNameW=name)
    api.kernel32 = N(GetCurrentThreadId=lambda: 7)
    with pytest.raises(RuntimeError):
        api.owner(81)
