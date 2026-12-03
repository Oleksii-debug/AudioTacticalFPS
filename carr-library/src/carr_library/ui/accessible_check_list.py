"""Expose the real check state of an owned wxMSW checklist item.

wx 3.2.8 draws the check mark itself, while the standard LISTBOX proxy reports
selection only. This wrapper keeps the standard proxy's live focus, selection,
availability and visibility state and adds the actual wx check state and role.
Other accessibility methods retain wx's standard native delegation.

Primary ABI: oleacc.h 179b03fa7f84399055a7e6638b9d2d67c7ac75e6,
oaidl.h 305b9c35f8eee608875c1a9aefb6c40ec3fb3c91; wx 3.2.8
src/msw/ole/access.cpp 79e05cad1d471cefa57ee05fe04f583c63965ba6.
"""
from __future__ import annotations

import ctypes
import os
import sys

from .accessible_edit_name import _GUID, _checked, _method, _note

_BINDING = "_carr_check_list_accessibility"
_IID_ACCESSIBLE = _GUID.parse("618736e0-3c3d-11cf-810c-00aa00389b71")
_OBJID_CLIENT = -4
_EVENT_OBJECT_STATECHANGE = 0x800A
_VT_I4 = 3

# MSAA state bits differ from wxACC_STATE_SYSTEM_*; never pass them through.
# These are exactly the states wx 3.2.8 converts back to Windows. Its list-item
# proxy has no password, link, resizable-window or popup state.
_STATE_FLAGS = (
    ("UNAVAILABLE", 0x00000001), ("SELECTED", 0x00000002),
    ("FOCUSED", 0x00000004), ("PRESSED", 0x00000008),
    ("CHECKED", 0x00000010), ("MIXED", 0x00000020),
    ("READONLY", 0x00000040), ("HOTTRACKED", 0x00000080),
    ("DEFAULT", 0x00000100), ("EXPANDED", 0x00000200),
    ("COLLAPSED", 0x00000400), ("BUSY", 0x00000800),
    ("FLOATING", 0x00001000), ("MARQUEED", 0x00002000),
    ("ANIMATED", 0x00004000), ("INVISIBLE", 0x00008000),
    ("OFFSCREEN", 0x00010000), ("SELFVOICING", 0x00080000),
    ("FOCUSABLE", 0x00100000), ("SELECTABLE", 0x00200000),
    ("MULTISELECTABLE", 0x01000000), ("EXTSELECTABLE", 0x02000000),
    ("ALERT_LOW", 0x04000000), ("ALERT_MEDIUM", 0x08000000),
    ("ALERT_HIGH", 0x10000000),
)
_SUPPORTED_STATES = sum(bit for _, bit in _STATE_FLAGS)


class _Record(ctypes.Structure):
    _fields_ = [("record", ctypes.c_void_p), ("info", ctypes.c_void_p)]


class _VariantValue(ctypes.Union):
    _fields_ = [("integer", ctypes.c_int32), ("wide", ctypes.c_int64),
                ("record", _Record)]


class _Variant(ctypes.Structure):
    # VARIANT's DECIMAL alternative is 16 bytes; the BRECORD alternative makes
    # the full union 24 bytes on Windows x64 and 16 bytes on Windows x86.
    _anonymous_ = ("value",)
    _fields_ = [("vt", ctypes.c_uint16), ("reserved1", ctypes.c_uint16),
                ("reserved2", ctypes.c_uint16), ("reserved3", ctypes.c_uint16),
                ("value", _VariantValue)]


def _wx_state(native_state, checked, wx):
    if (type(native_state) is not int or native_state < 0
            or native_state & ~_SUPPORTED_STATES or type(checked) is not bool):
        raise ValueError("The standard checklist state cannot be represented faithfully.")
    # A wx.CheckListBox item is binary. Selection never means checked.
    native_state &= ~(0x10 | 0x20)
    if checked:
        native_state |= 0x10
    return sum(getattr(wx, "ACC_STATE_SYSTEM_" + name)
               for name, bit in _STATE_FLAGS if native_state & bit)


class _WindowsListState:
    """Read one standard LISTBOX state; retain no COM interface between calls."""

    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("The native checklist proxy is available only on Windows.")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.oleacc = ctypes.WinDLL("oleacc", use_last_error=True)
        self.oleaut32 = ctypes.WinDLL("oleaut32", use_last_error=True)
        pointer, integer, unsigned = ctypes.c_void_p, ctypes.c_int32, ctypes.c_uint32
        self.user32.GetWindowThreadProcessId.argtypes = [pointer, ctypes.POINTER(unsigned)]
        self.user32.GetWindowThreadProcessId.restype = unsigned
        self.kernel32.GetCurrentThreadId.argtypes = []
        self.kernel32.GetCurrentThreadId.restype = unsigned
        self.user32.GetClassNameW.argtypes = [pointer, ctypes.POINTER(ctypes.c_wchar), integer]
        self.user32.GetClassNameW.restype = integer
        self.user32.NotifyWinEvent.argtypes = [unsigned, pointer, integer, integer]
        self.user32.NotifyWinEvent.restype = None
        self.oleacc.CreateStdAccessibleObject.argtypes = [
            pointer, integer, ctypes.POINTER(_GUID), ctypes.POINTER(pointer)]
        self.oleacc.CreateStdAccessibleObject.restype = integer
        self.oleaut32.VariantClear.argtypes = [ctypes.POINTER(_Variant)]
        self.oleaut32.VariantClear.restype = integer

    def owner(self, hwnd):
        if type(hwnd) is not int or not 0 < hwnd < 1 << (8 * ctypes.sizeof(ctypes.c_void_p)):
            raise ValueError("The checklist must have a valid native handle.")
        process = ctypes.c_uint32()
        thread = self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process))
        if (not thread or process.value != os.getpid()
                or thread != self.kernel32.GetCurrentThreadId()):
            raise RuntimeError("Only the owned UI thread may query the checklist proxy.")
        kind = ctypes.create_unicode_buffer(32)
        if self.user32.GetClassNameW(hwnd, kind, len(kind)) <= 0 or kind.value.casefold() != "listbox":
            raise RuntimeError("The checklist target is not a native LISTBOX control.")

    def state(self, hwnd, child_id):
        self.owner(hwnd)
        if type(child_id) is not int or not 0 < child_id < 1 << 31:
            raise ValueError("A checklist item requires a positive native child ID.")
        pointer = ctypes.c_void_p()
        value = _Variant()
        child = _Variant()
        child.vt, child.integer = _VT_I4, child_id
        primary = None
        try:
            # Use the standard proxy directly, as wx's own fallback does. An
            # AccessibleObjectFromWindow call would re-enter our wrapper.
            result = self.oleacc.CreateStdAccessibleObject(
                hwnd, _OBJID_CLIENT, ctypes.byref(_IID_ACCESSIBLE), ctypes.byref(pointer))
            if _checked(result, "Create the standard checklist proxy") != 0 or not pointer.value:
                raise RuntimeError("The standard checklist proxy was not created.")
            call = _method(pointer, 14, ctypes.c_int32, _Variant, ctypes.POINTER(_Variant))
            if _checked(call(pointer, child, ctypes.byref(value)), "Read standard checklist state") != 0:
                raise RuntimeError("The standard checklist state was not returned.")
            if value.vt != _VT_I4:
                raise RuntimeError("The standard checklist returned a non-integer state.")
            return int(value.integer)
        except BaseException as error:
            primary = error
            raise
        finally:
            cleanup = None
            actions = [("Clear checklist state VARIANT",
                        lambda: _checked(self.oleaut32.VariantClear(ctypes.byref(value)),
                                         "Clear checklist state VARIANT"))]
            if pointer.value:
                actions.append(("Release standard checklist proxy",
                                lambda: _method(pointer, 2, ctypes.c_uint32)(pointer)))
            for operation, action in actions:
                try:
                    action()
                except BaseException as error:
                    if primary is not None:
                        _note(primary, error, operation)
                    elif cleanup is None:
                        cleanup = error
                    else:
                        _note(cleanup, error, operation)
            if cleanup is not None:
                raise cleanup

    def notify(self, hwnd, child_id):
        self.owner(hwnd)
        self.user32.NotifyWinEvent(_EVENT_OBJECT_STATECHANGE, hwnd, _OBJID_CLIENT, child_id)


class _CheckListBinding:
    def __init__(self, control, wx, api):
        self.control, self.wx, self.api = control, wx, api
        self.hwnd = int(control.GetHandle())
        self.closed = False
        self.last_error = None
        self.api.owner(self.hwnd)

    def child(self, child_id):
        control = self.control
        if self.closed or control is None or int(control.GetHandle()) != self.hwnd:
            raise RuntimeError("The accessible checklist was destroyed or replaced.")
        self.api.owner(self.hwnd)
        count = control.GetCount()
        if type(child_id) is not int or not 0 <= child_id <= count:
            raise ValueError("The accessible checklist child is outside the current list.")
        return child_id - 1

    def changed(self, index):
        self.child(index + 1)
        # The native toggle has completed before this event. Notify the actual
        # child, retaining keyboard focus and the controller's original event.
        self.api.notify(self.hwnd, index + 1)

    def destroyed(self, event):
        try:
            if event.GetEventObject() is self.control:
                self.closed = True
                self.control = None
        finally:
            event.Skip()


def _accessible(binding, wx):
    class CheckListAccessible(wx.Accessible):
        def __init__(self):
            super().__init__(binding.control)

        def GetRole(self, child_id):
            try:
                index = binding.child(child_id)
                if index < 0:
                    return wx.ACC_NOT_IMPLEMENTED, wx.ROLE_NONE
                return wx.ACC_OK, wx.ROLE_SYSTEM_CHECKBUTTON
            except ValueError as error:
                binding.last_error = error
                return wx.ACC_INVALID_ARG, wx.ROLE_NONE
            except Exception as error:
                binding.last_error = error
                return wx.ACC_FAIL, wx.ROLE_NONE

        def GetState(self, child_id):
            try:
                index = binding.child(child_id)
                if index < 0:
                    return wx.ACC_NOT_IMPLEMENTED, 0
            except ValueError as error:
                binding.last_error = error
                return wx.ACC_INVALID_ARG, 0
            except Exception as error:
                binding.last_error = error
                return wx.ACC_FAIL, 0
            try:
                native = binding.api.state(binding.hwnd, child_id)
                return wx.ACC_OK, _wx_state(native, binding.control.IsChecked(index), wx)
            except Exception as error:
                binding.last_error = error
                return wx.ACC_FAIL, 0

    return CheckListAccessible()


def install_check_list_accessibility(control):
    """Wrap this owned MSW checklist; preserve other ports and native actions."""
    wx = sys.modules.get("wx")
    checklist_type = getattr(wx, "CheckListBox", None)
    if (sys.platform != "win32" or getattr(wx, "Platform", None) != "__WXMSW__"
            or not isinstance(checklist_type, type) or not isinstance(control, checklist_type)):
        return
    existing = getattr(control, _BINDING, None)
    if existing is not None:
        if type(existing) is not _CheckListBinding:
            raise RuntimeError("The checklist accessibility binding was replaced.")
        existing.child(0)
        return
    binding = _CheckListBinding(control, wx, _WindowsListState())
    accessible = _accessible(binding, wx)
    # wx takes ownership of its Accessible object; the Python reference also
    # keeps the overrides alive until the real native destruction event.
    binding.accessible = accessible
    control.Bind(wx.EVT_WINDOW_DESTROY, binding.destroyed)
    control.SetAccessible(accessible)
    setattr(control, _BINDING, binding)


def notify_check_list_change(control, index):
    wx = sys.modules.get("wx")
    if sys.platform != "win32" or getattr(wx, "Platform", None) != "__WXMSW__":
        return
    binding = getattr(control, _BINDING, None)
    if binding is None:
        return
    if type(binding) is not _CheckListBinding or binding.control is not control:
        raise RuntimeError("The checklist accessibility binding was replaced.")
    if type(index) is not int or index < 0:
        raise ValueError("The changed checklist item must have a nonnegative index.")
    binding.changed(index)
