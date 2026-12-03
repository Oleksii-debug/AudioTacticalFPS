"""Literal native STATIC display captions with unchanged wx logical labels."""
from __future__ import annotations

import ctypes
import os
import sys

SS_NOPREFIX = 0x0080
GWL_STYLE = -16
_FRAME_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020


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


def set_literal_static_text(label, text):
    """Keep wx sizing/bookkeeping and the existing native caption exact.

    wx 3.2 SetLabelText doubles ampersands before calling the native STATIC.
    For an actual wxMSW StaticText, SS_NOPREFIX plus the raw caption preserves
    its literal display. The standard EDIT accessibility proxy can still strip
    label mnemonics; its Name is annotated separately by accessible_edit_name.
    GetLabelText still uses wx's escaped logical label.
    Other wx ports and portable control doubles retain the normal wx path.
    """
    _text(text)
    label.SetLabelText(text)
    if sys.platform != "win32":
        return
    # An actual wx control necessarily comes from an already loaded wx module.
    # Portable control doubles must not import the optional desktop dependency.
    wx = sys.modules.get("wx")
    static_type = getattr(wx, "StaticText", None)
    if (getattr(wx, "Platform", None) == "__WXMSW__"
            and isinstance(static_type, type) and isinstance(label, static_type)):
        _set_windows_literal(int(label.GetHandle()), text, _WindowsStaticText())
