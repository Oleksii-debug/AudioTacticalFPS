"""Literal accessible names for an owned wxMSW EDIT control.

The standard EDIT proxy may remove mnemonic ampersands from its neighbouring
STATIC even when that label has SS_NOPREFIX. Direct annotation supplies the
same literal localized caption to UIA and MSAA without touching the edit value.

ABI: Microsoft win32metadata oleacc.h blob
179b03fa7f84399055a7e6638b9d2d67c7ac75e6 (IAccPropServices slots 2, 7, 9);
UIAutomationCoreApi.h blob 675367b41c8961fb92ec47c4a84246ef1356b6e8.
https://learn.microsoft.com/en-us/accessibility-tools-docs/items/win32/control_name
https://learn.microsoft.com/en-us/windows/win32/winauto/using-direct-annotation
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import os
import sys
import uuid

_OBJID_CLIENT = 0xFFFFFFFC
_CHILDID_SELF = 0
_EVENT_OBJECT_NAMECHANGE = 0x800C
_CO_E_NOTINITIALIZED = 0x800401F0
_BINDING = "_carr_literal_edit_name"


class _GUID(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_uint32), ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16), ("data4", ctypes.c_uint8 * 8),
    ]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


_CLSID = _GUID.parse("b5f8350b-0548-48b1-a6ee-88bd00b4a5e7")
_IID = _GUID.parse("6e26e776-04f0-495d-80e4-3330352e3169")
_UIA_NAME = _GUID.parse("c3a6921b-4a99-44f1-bca6-61187052c431")
_MSAA_NAME = _GUID.parse("608d3df8-8128-4aa7-a428-f55e49267291")
_NAME_PROPERTIES = (_UIA_NAME, _MSAA_NAME)


def _text(value):
    if type(value) is not str or "\0" in value:
        raise ValueError("An accessible edit name must be text without a null character.")
    value.encode("utf-16-le", errors="strict")


def _checked(result, operation):
    code = int(result) & 0xFFFFFFFF
    if code & 0x80000000:
        raise OSError(f"{operation} failed (HRESULT 0x{code:08X}).")
    return code


def _note(primary, secondary, operation):
    try:
        primary.add_note(f"{operation}: {type(secondary).__name__}: {secondary}")
    except BaseException:
        # Diagnostics must never replace the operation's first failure.
        pass


def _method(pointer, index, result, *arguments):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *arguments)(table[index])


class _WindowsEditName:
    """No interface or COM apartment ownership escapes one synchronous call."""

    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("Native EDIT annotation is available only on Windows.")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        pointer, integer, unsigned = ctypes.c_void_p, ctypes.c_int32, ctypes.c_uint32
        self.user32.GetWindowThreadProcessId.argtypes = [pointer, ctypes.POINTER(unsigned)]
        self.user32.GetWindowThreadProcessId.restype = unsigned
        self.kernel32.GetCurrentThreadId.argtypes = []
        self.kernel32.GetCurrentThreadId.restype = unsigned
        self.user32.GetClassNameW.argtypes = [pointer, ctypes.POINTER(ctypes.c_wchar), integer]
        self.user32.GetClassNameW.restype = integer
        self.user32.NotifyWinEvent.argtypes = [unsigned, pointer, integer, integer]
        self.user32.NotifyWinEvent.restype = None
        self.ole32.CoGetApartmentType.argtypes = [ctypes.POINTER(integer), ctypes.POINTER(integer)]
        self.ole32.CoGetApartmentType.restype = integer
        self.ole32.CoInitializeEx.argtypes = [pointer, unsigned]
        self.ole32.CoInitializeEx.restype = integer
        self.ole32.CoUninitialize.argtypes = []
        self.ole32.CoUninitialize.restype = None
        self.ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID), pointer, unsigned, ctypes.POINTER(_GUID),
            ctypes.POINTER(pointer),
        ]
        self.ole32.CoCreateInstance.restype = integer

    def owner(self, hwnd):
        if type(hwnd) is not int or not 0 < hwnd < 1 << (8 * ctypes.sizeof(ctypes.c_void_p)):
            raise ValueError("The accessible-name target must have a valid native handle.")
        process = ctypes.c_uint32()
        thread = self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process))
        if (not thread or process.value != os.getpid()
                or thread != self.kernel32.GetCurrentThreadId()):
            raise RuntimeError("Only this UI thread's own edit may change its accessible name.")
        kind = ctypes.create_unicode_buffer(32)
        if self.user32.GetClassNameW(hwnd, kind, len(kind)) <= 0 or kind.value.casefold() != "edit":
            raise RuntimeError("The accessible-name target is not a native EDIT control.")

    @contextmanager
    def _services(self):
        # wx/OLE or another caller may already own this thread's apartment.
        # Observe it without changing or uninitializing that ownership.
        owned = False
        pointer = ctypes.c_void_p()
        primary = None
        try:
            apartment, qualifier = ctypes.c_int32(), ctypes.c_int32()
            result = int(self.ole32.CoGetApartmentType(
                ctypes.byref(apartment), ctypes.byref(qualifier))) & 0xFFFFFFFF
            if result == _CO_E_NOTINITIALIZED:
                _checked(self.ole32.CoInitializeEx(None, 2), "Initialize edit annotation apartment")
                owned = True
            elif _checked(result, "Observe edit annotation apartment") != 0:
                raise RuntimeError("The edit annotation apartment observation was not S_OK.")
            _checked(self.ole32.CoCreateInstance(
                ctypes.byref(_CLSID), None, 1, ctypes.byref(_IID), ctypes.byref(pointer)),
                "Create IAccPropServices")
            if not pointer.value:
                raise RuntimeError("IAccPropServices returned an empty interface.")
            yield pointer
        except BaseException as error:
            primary = error
            raise
        finally:
            cleanup = None
            actions = []
            if pointer.value:
                actions.append(("Release IAccPropServices",
                    lambda: _method(pointer, 2, ctypes.c_uint32)(pointer)))
            if owned:
                actions.append(("Uninitialize edit annotation apartment", self.ole32.CoUninitialize))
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

    @staticmethod
    def _clear(pointer, hwnd):
        properties = (_GUID * len(_NAME_PROPERTIES))(*_NAME_PROPERTIES)
        call = _method(pointer, 9, ctypes.c_int32, ctypes.c_void_p,
                       ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(_GUID), ctypes.c_int32)
        _checked(call(pointer, hwnd, _OBJID_CLIENT, _CHILDID_SELF, properties, len(properties)),
                 "Clear owned EDIT name annotations")

    def set(self, hwnd, text):
        _text(text)
        self.owner(hwnd)
        with self._services() as pointer:
            try:
                call = _method(pointer, 7, ctypes.c_int32, ctypes.c_void_p,
                               ctypes.c_uint32, ctypes.c_uint32, _GUID, ctypes.c_wchar_p)
                for prop in _NAME_PROPERTIES:
                    _checked(call(pointer, hwnd, _OBJID_CLIENT, _CHILDID_SELF, prop, text),
                             "Set literal EDIT name annotation")
            except BaseException as error:
                try:
                    self._clear(pointer, hwnd)
                except BaseException as cleanup:
                    _note(error, cleanup, "Clear incomplete EDIT name annotations")
                raise

    def clear(self, hwnd):
        self.owner(hwnd)
        with self._services() as pointer:
            self._clear(pointer, hwnd)

    def notify(self, hwnd):
        self.owner(hwnd)
        self.user32.NotifyWinEvent(_EVENT_OBJECT_NAMECHANGE, hwnd, -4, _CHILDID_SELF)


class _EditNameBinding:
    """Tie annotations to this particular live wx control, never a reused HWND."""

    def __init__(self, control, api):
        self.control = control
        self.hwnd = int(control.GetHandle())
        self.api = api
        self.closed = False
        self.api.owner(self.hwnd)

    def _same_control(self, control):
        if self.closed or self.control is not control or int(control.GetHandle()) != self.hwnd:
            raise RuntimeError("The annotated edit control was destroyed or replaced.")
        self.api.owner(self.hwnd)

    def update(self, control, text):
        self._same_control(control)
        control.SetName(text)
        self.api.set(self.hwnd, text)
        # Both native names and wx state exist before potentially reentrant
        # accessibility notification. Never change text, selection or focus.
        self.api.notify(self.hwnd)

    def destroyed(self, event):
        primary = None
        own_event = False
        try:
            control = self.control
            own_event = control is not None and event.GetEventObject() is control and not self.closed
            if own_event:
                try:
                    self._same_control(control)
                finally:
                    # Never retry against this numeric HWND after destruction.
                    self.closed = True
                self.api.clear(self.hwnd)
        except BaseException as error:
            primary = error
            raise
        finally:
            if own_event:
                # Keep the Python wrapper alive until the native destroy event,
                # then break the control/binding cycle even when cleanup fails.
                self.control = None
            try:
                event.Skip()
            except BaseException as error:
                if primary is None:
                    raise
                _note(primary, error, "Continue window destruction")


def set_accessible_edit_name(control, text):
    """Use normal wx names on other ports; annotate only an actual owned MSW edit."""
    _text(text)
    wx = sys.modules.get("wx")
    edit_type = getattr(wx, "TextCtrl", None)
    if (sys.platform != "win32" or getattr(wx, "Platform", None) != "__WXMSW__"
            or not isinstance(edit_type, type) or not isinstance(control, edit_type)):
        control.SetName(text)
        return
    binding = getattr(control, _BINDING, None)
    if binding is None:
        binding = _EditNameBinding(control, _WindowsEditName())
        control.Bind(wx.EVT_WINDOW_DESTROY, binding.destroyed)
        setattr(control, _BINDING, binding)
    elif type(binding) is not _EditNameBinding:
        raise RuntimeError("The edit's annotation binding was replaced.")
    binding.update(control, text)
