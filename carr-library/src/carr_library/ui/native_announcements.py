"""Native page-change announcements without moving the reader's focus.

A focused Windows edit control does not necessarily announce a programmatic
content replacement. After the reader accepts a new source page, send an
ordinary UI Automation notification through that control's real MSAA provider.
There is no screen-reader-specific client, synthesized speech, or object overlay.
"""
from functools import lru_cache
import sys


MAX_SOURCE_ANNOUNCEMENT = 2048


def source_announcement(text, *, already_focused):
    """Choose a bounded exact source line only for an already-focused reader."""
    if already_focused is not True or type(text) is not str:
        return None
    # Native Windows edit controls stop at a NUL. Never announce hidden content
    # beyond that boundary. Keep the retained source and the visible edit intact.
    prefix = text[:MAX_SOURCE_ANNOUNCEMENT].partition('\0')[0]
    for line in prefix.splitlines():
        if line.strip():
            return line
    return None


@lru_cache(maxsize=1)
def _system_api():
    import ctypes
    from ctypes import wintypes
    from types import SimpleNamespace
    from uuid import UUID

    class GUID(ctypes.Structure):
        _fields_ = [('data1', wintypes.DWORD), ('data2', wintypes.WORD),
                    ('data3', wintypes.WORD), ('data4', wintypes.BYTE * 8)]

    # Load only the standard Windows system DLLs.
    user = ctypes.WinDLL('user32.dll', winmode=0x800)
    accessible = ctypes.WinDLL('oleacc.dll', winmode=0x800)
    automation = ctypes.WinDLL('UIAutomationCore.dll', winmode=0x800)
    strings = ctypes.WinDLL('oleaut32.dll', winmode=0x800)
    user.GetFocus.argtypes = []
    user.GetFocus.restype = wintypes.HWND
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetAncestor.restype = wintypes.HWND
    accessible.AccessibleObjectFromWindow.argtypes = [
        wintypes.HWND, wintypes.DWORD, ctypes.POINTER(GUID),
        ctypes.POINTER(ctypes.c_void_p)]
    accessible.AccessibleObjectFromWindow.restype = ctypes.c_long
    automation.UiaProviderFromIAccessible.argtypes = [
        ctypes.c_void_p, ctypes.c_long, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    automation.UiaProviderFromIAccessible.restype = ctypes.c_long
    automation.UiaRaiseNotificationEvent.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    automation.UiaRaiseNotificationEvent.restype = ctypes.c_long
    strings.SysAllocString.argtypes = [ctypes.c_wchar_p]
    strings.SysAllocString.restype = ctypes.c_void_p
    strings.SysFreeString.argtypes = [ctypes.c_void_p]
    strings.SysFreeString.restype = None
    iid_accessible = GUID.from_buffer_copy(UUID('618736e0-3c3d-11cf-810c-00aa00389b71').bytes_le)

    def release(pointer):
        if pointer.value:
            table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(pointer)

    return SimpleNamespace(ctypes=ctypes, user=user, accessible=accessible,
                           automation=automation, strings=strings,
                           iid_accessible=iid_accessible, release=release)


def source_control_has_focus(control):
    """Check actual thread and foreground focus; never request or move focus."""
    if sys.platform != 'win32':
        return False
    try:
        hwnd = int(control.GetHandle())
        if not hwnd:
            return False
        api = _system_api()
        root = api.user.GetAncestor(hwnd, 2)
        return bool(root and api.user.GetFocus() == hwnd
                    and root == api.user.GetForegroundWindow())
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def announce_source_page(control, text, *, already_focused):
    """Notify assistive technology of accepted source text through Windows."""
    announcement = source_announcement(text, already_focused=already_focused)
    if announcement is None or not source_control_has_focus(control):
        return False
    api = _system_api()
    native = api.ctypes
    accessible = native.c_void_p()
    provider = native.c_void_p()
    message = activity = None
    try:
        # OBJID_CLIENT and CHILDID_SELF identify the existing native edit.
        if api.accessible.AccessibleObjectFromWindow(
                int(control.GetHandle()), 0xfffffffc, native.byref(api.iid_accessible),
                native.byref(accessible)) < 0 or not accessible.value:
            return False
        # The host-only provider cannot raise events. Wrap the actual native
        # IAccessible object using Windows' supported MSAA/UIA bridge instead.
        if api.automation.UiaProviderFromIAccessible(
                accessible, 0, 0, native.byref(provider)) < 0 or not provider.value:
            return False
        # The API requires BSTRs, not raw LPCWSTR pointers.
        message = api.strings.SysAllocString(announcement)
        activity = api.strings.SysAllocString('Resonance.Reader.Source')
        if not message or not activity:
            return False
        # ActionCompleted / ImportantMostRecent: an explicit page navigation
        # supersedes an older page announcement and leaves native focus intact.
        return api.automation.UiaRaiseNotificationEvent(provider, 2, 1, message, activity) >= 0
    except (AttributeError, OSError, TypeError, ValueError):
        return False
    finally:
        if activity:
            api.strings.SysFreeString(activity)
        if message:
            api.strings.SysFreeString(message)
        api.release(provider)
        api.release(accessible)
