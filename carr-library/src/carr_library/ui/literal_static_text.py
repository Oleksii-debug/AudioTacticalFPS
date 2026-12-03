"""Literal StaticText captions that remain literal in native Windows names."""
from __future__ import annotations

import ctypes
import os
import sys
import threading

SS_NOPREFIX = 0x0080
GWL_STYLE = -16
_FRAME_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
# Microsoft oleacc.h / UIAutomationCoreApi.h: annotate names only, never values,
# roles, keyboard input, focus or the native edit's other accessible properties.
_MSAA_NAME = "{608d3df8-8128-4aa7-a428-f55e49267291}"
_UIA_NAME = "{c3a6921b-4a99-44f1-bca6-61187052c431}"
_ACCESSIBILITY_LIBRARY = "{1ea4dbf0-3c3b-11cf-810c-00aa00389b71}"
_ACC_PROP_SERVICES = "{b5f8350b-0548-48b1-a6ee-88bd00b4a5e7}"
_OBJID_CLIENT = 0xFFFFFFFC
_NAME_CHANGED = 0x800C


def _text(value):
    if type(value) is not str or "\0" in value:
        raise ValueError("A literal control caption must be text without a null character.")
    return len(value.encode("utf-16-le", errors="strict")) // 2


class _WindowsStaticText:
    """Apply documented native STATIC styles only to this process/UI thread."""

    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("Native STATIC text is available only on Windows.")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        pointer = ctypes.c_void_p
        integer = ctypes.c_int32
        unsigned = ctypes.c_uint32
        long_pointer = ctypes.c_ssize_t if ctypes.sizeof(pointer) == 8 else integer
        suffix = "PtrW" if ctypes.sizeof(pointer) == 8 else "W"
        self.get_style = getattr(self.user32, "GetWindowLong" + suffix)
        self.get_style.argtypes = [pointer, integer]
        self.get_style.restype = long_pointer
        self.set_style = getattr(self.user32, "SetWindowLong" + suffix)
        self.set_style.argtypes = [pointer, integer, long_pointer]
        self.set_style.restype = long_pointer
        self.user32.GetWindowThreadProcessId.argtypes = [pointer, ctypes.POINTER(unsigned)]
        self.user32.GetWindowThreadProcessId.restype = unsigned
        self.kernel32.GetCurrentThreadId.argtypes = []
        self.kernel32.GetCurrentThreadId.restype = unsigned
        self.user32.GetClassNameW.argtypes = [pointer, ctypes.POINTER(ctypes.c_wchar), integer]
        self.user32.GetClassNameW.restype = integer
        self.user32.SetWindowPos.argtypes = [pointer, pointer, integer, integer, integer, integer, unsigned]
        self.user32.SetWindowPos.restype = integer
        self.user32.SetWindowTextW.argtypes = [pointer, ctypes.c_wchar_p]
        self.user32.SetWindowTextW.restype = integer
        self.user32.GetWindowTextLengthW.argtypes = [pointer]
        self.user32.GetWindowTextLengthW.restype = integer
        self.user32.GetWindowTextW.argtypes = [pointer, ctypes.POINTER(ctypes.c_wchar), integer]
        self.user32.GetWindowTextW.restype = integer
        self.user32.GetWindow.argtypes = [pointer, unsigned]
        self.user32.GetWindow.restype = pointer
        self.user32.GetParent.argtypes = [pointer]
        self.user32.GetParent.restype = pointer
        self.user32.NotifyWinEvent.argtypes = [unsigned, pointer, integer, integer]
        self.user32.NotifyWinEvent.restype = None

    @staticmethod
    def _zero_checked(function, *args):
        # A zero result can be a valid previous style/empty caption.
        ctypes.set_last_error(0)
        result = function(*args)
        error = ctypes.get_last_error()
        if result == 0 and error:
            raise OSError(error, "The native STATIC operation failed.")
        return result

    def owner(self, hwnd):
        if type(hwnd) is not int or not 0 < hwnd < 1 << (8 * ctypes.sizeof(ctypes.c_void_p)):
            raise ValueError("The literal label must have a valid native handle.")
        process = ctypes.c_uint32()
        thread = self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process))
        if (not thread or process.value != os.getpid()
                or thread != self.kernel32.GetCurrentThreadId()):
            raise RuntimeError("Only this UI thread's own label may change its native caption.")
        name = ctypes.create_unicode_buffer(32)
        if self.user32.GetClassNameW(hwnd, name, len(name)) <= 0 or name.value.casefold() != "static":
            raise RuntimeError("The literal-caption target is not a native STATIC control.")

    def edit_owner(self, edit):
        if type(edit) is not int or not 0 < edit < 1 << (8 * ctypes.sizeof(ctypes.c_void_p)):
            raise ValueError("The labelled edit must have a valid native handle.")
        process = ctypes.c_uint32()
        thread = self.user32.GetWindowThreadProcessId(edit, ctypes.byref(process))
        if (not thread or process.value != os.getpid()
                or thread != self.kernel32.GetCurrentThreadId()):
            raise RuntimeError("Only this UI thread's own edit may receive its literal name.")
        name = ctypes.create_unicode_buffer(32)
        if self.user32.GetClassNameW(edit, name, len(name)) <= 0 or name.value.casefold() != "edit":
            raise RuntimeError("The literal-name target is not a native EDIT control.")

    def edit_pair(self, label, edit):
        self.owner(label)
        self.edit_owner(edit)
        if (self.user32.GetWindow(edit, 3) != label  # GW_HWNDPREV
                or self.user32.GetParent(edit) != self.user32.GetParent(label)):
            raise RuntimeError("The literal label must immediately precede its own edit.")

    def name_changed(self, edit):
        self.user32.NotifyWinEvent(_NAME_CHANGED, edit, -4, 0)

    def style(self, hwnd):
        return int(self._zero_checked(self.get_style, hwnd, GWL_STYLE)) & 0xFFFFFFFF

    def change_style(self, hwnd, style):
        self._zero_checked(self.set_style, hwnd, GWL_STYLE, style)
        # Refresh the native style cache without moving, resizing, reordering or
        # activating this existing label. Its relationship to the edit survives.
        if not self.user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, _FRAME_FLAGS):
            raise OSError(ctypes.get_last_error(), "The native STATIC style refresh failed.")

    def change_text(self, hwnd, text):
        if not self.user32.SetWindowTextW(hwnd, text):
            raise OSError(ctypes.get_last_error(), "The literal native STATIC caption could not be set.")

    def read_text(self, hwnd, expected_units):
        length = self._zero_checked(self.user32.GetWindowTextLengthW, hwnd)
        if length != expected_units:
            raise RuntimeError("The native STATIC caption length differs from the literal text.")
        buffer = ctypes.create_unicode_buffer(expected_units + 1)
        if self.user32.GetWindowTextW(hwnd, buffer, len(buffer)) != expected_units:
            raise RuntimeError("The complete literal native STATIC caption could not be read back.")
        return buffer.value


def _set_windows_literal(hwnd, text, api):
    units = _text(text)
    api.owner(hwnd)
    original = api.style(hwnd)
    wanted = original | SS_NOPREFIX
    if original != wanted:
        api.change_style(hwnd, wanted)
    if api.style(hwnd) != wanted:
        raise RuntimeError("The native literal-caption style was not retained.")
    api.change_text(hwnd, text)
    if api.read_text(hwnd, units) != text:
        raise RuntimeError("The native STATIC caption differs from the complete literal text.")


class _AccPropServices:
    """Own one UI-thread COM reference to the system accessibility name store.

    Uses the documented Win32 edit-name annotation and clears it on destruction:
    https://learn.microsoft.com/en-us/accessibility-tools-docs/items/win32/edit_name
    """

    def __init__(self):
        import comtypes
        import comtypes.client
        self._comtypes = comtypes
        self._thread = threading.get_ident()
        self._service = None
        self._closed = False
        comtypes.CoInitializeEx(comtypes.COINIT_APARTMENTTHREADED)
        try:
            # Resolve the registered Windows Accessibility typelib, never a DLL
            # relative to the document or application working directory.
            library = comtypes.client.GetModule((_ACCESSIBILITY_LIBRARY, 1, 1))
            self._service = comtypes.client.CreateObject(
                _ACC_PROP_SERVICES, interface=library.IAccPropServices,
                clsctx=comtypes.CLSCTX_INPROC_SERVER)
            self._properties = (comtypes.GUID(_MSAA_NAME), comtypes.GUID(_UIA_NAME))
        except BaseException as error:
            try:
                self.close()
            except BaseException as cleanup:
                error.add_note("Accessibility service cleanup also failed: " + str(cleanup))
            raise

    def _owned_thread(self):
        if threading.get_ident() != self._thread:
            raise RuntimeError("The accessible-name service belongs to another UI thread.")

    def set_name(self, hwnd, text):
        self._owned_thread()
        if self._closed:
            raise RuntimeError("The owned accessible-name service has closed.")
        for prop in self._properties:
            self._service.SetHwndPropStr(hwnd, _OBJID_CLIENT, 0, prop, text)

    def clear_name(self, hwnd):
        self._owned_thread()
        if not self._closed and self._service is not None:
            properties = (self._comtypes.GUID * len(self._properties))(*self._properties)
            self._service.ClearHwndProps(hwnd, _OBJID_CLIENT, 0, properties, len(properties))

    def close(self):
        self._owned_thread()
        if self._closed:
            return
        self._closed = True
        # comtypes owns the interface reference; dropping it releases that
        # reference before balancing this object's explicit COM initialization.
        self._service = None
        self._comtypes.CoUninitialize()


class _LiteralEditName:
    """Keep the real visible caption and both native name APIs synchronized."""

    def __init__(self, label, edit, native):
        self.label, self.edit, self.native = label, edit, native
        self.label_hwnd, self.edit_hwnd = int(label.GetHandle()), int(edit.GetHandle())
        self.closed = False
        self.native.edit_pair(self.label_hwnd, self.edit_hwnd)
        self.services = _AccPropServices()

    def update(self, text):
        if (self.closed or int(self.label.GetHandle()) != self.label_hwnd
                or int(self.edit.GetHandle()) != self.edit_hwnd):
            raise RuntimeError("The owned literal label/edit pair changed.")
        self.native.edit_pair(self.label_hwnd, self.edit_hwnd)
        if self.native.read_text(self.label_hwnd, _text(text)) != text:
            raise RuntimeError("The edit name must equal its current visible literal caption.")
        self.services.set_name(self.edit_hwnd, text)
        self.native.edit_pair(self.label_hwnd, self.edit_hwnd)
        self.native.name_changed(self.edit_hwnd)

    def on_destroy(self, event):
        try:
            if event.GetEventObject() is self.edit:
                self.close()
        finally:
            event.Skip()

    def close(self):
        if self.closed:
            return
        self.closed = True
        primary = None
        try:
            if int(self.edit.GetHandle()) != self.edit_hwnd:
                raise RuntimeError("The owned edit handle changed before name cleanup.")
            # A preceding label can already have been destroyed. Only this
            # still-owned edit is needed to clear its two name properties.
            self.native.edit_owner(self.edit_hwnd)
            self.services.clear_name(self.edit_hwnd)
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                self.services.close()
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note("Accessibility service release also failed: " + str(cleanup))


def _bind_literal_edit_name(label, edit, text, wx, native):
    binding = getattr(edit, "_literal_name_binding", None)
    if binding is not None:
        if binding.label is not label or binding.edit is not edit:
            raise RuntimeError("The accessible-name binding belongs to another label/edit pair.")
        binding.update(text)
        return
    if "&" not in text:
        return  # Plain captions already have the standard native label name.
    binding = _LiteralEditName(label, edit, native)
    try:
        binding.update(text)
        edit.Bind(wx.EVT_WINDOW_DESTROY, binding.on_destroy)
    except BaseException as error:
        try:
            binding.close()
        except BaseException as cleanup:
            error.add_note("Literal edit name cleanup also failed: " + str(cleanup))
        raise
    edit._literal_name_binding = binding


def set_literal_static_text(label, text, *, labelled_edit=None):
    """Keep the visible label literal and, when supplied, name its actual edit.

    SS_NOPREFIX controls STATIC rendering. The system edit-name fallback can
    still remove the first ampersand from that label. Direct Windows annotation
    therefore supplies this same visible caption to MSAA and UIA for a labelled
    edit; it does not replace the edit's native value, role or focus behavior.
    Other wx ports and portable control doubles retain the normal wx path.
    """
    _text(text)
    label.SetLabelText(text)
    if labelled_edit is not None:
        labelled_edit.SetName(text)
    if sys.platform != "win32":
        return
    import wx
    static_type = getattr(wx, "StaticText", None)
    if (getattr(wx, "Platform", None) == "__WXMSW__"
            and isinstance(static_type, type) and isinstance(label, static_type)):
        native = _WindowsStaticText()
        _set_windows_literal(int(label.GetHandle()), text, native)
        if labelled_edit is not None:
            edit_type = getattr(wx, "TextCtrl", None)
            if not isinstance(edit_type, type) or not isinstance(labelled_edit, edit_type):
                raise RuntimeError("An actual wxMSW label must name its actual TextCtrl.")
            _bind_literal_edit_name(label, labelled_edit, text, wx, native)
