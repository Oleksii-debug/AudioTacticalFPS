"""Exact accessible names for the existing native edition-search Edit control.

MSAA dynamic annotation is sufficient for both observed Windows providers.
The logical wx name and existing literal STATIC label remain authoritative.
"""
import ctypes
from ctypes import wintypes
import logging
import os
import sys
import uuid

class GUID(ctypes.Structure):
    _fields_ = [('Data1', ctypes.c_uint32), ('Data2', ctypes.c_uint16),
                ('Data3', ctypes.c_uint16), ('Data4', ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


CLSID = GUID.parse('B5F8350B-0548-48B1-A6EE-88BD00B4A5E7')
IID = GUID.parse('6E26E776-04F0-495D-80E4-3330352E3169')
MSAA_NAME = GUID.parse('608D3DF8-8128-4AA7-A428-F55E49267291')
OBJID_CLIENT = 0xFFFFFFFC


def checked(hr, action):
    if hr < 0:
        raise OSError(f'{action}: HRESULT 0x{hr & 0xFFFFFFFF:08X}')


class _Annotation:
    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.active = []
        self.pointer = ctypes.c_void_p()
        self.ole32 = ctypes.WinDLL('ole32')
        self.ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.ole32.CoInitializeEx.restype = ctypes.c_long
        self.ole32.CoUninitialize.argtypes = []
        self.ole32.CoUninitialize.restype = None
        self.ole32.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p,
            ctypes.c_uint32, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        self.ole32.CoCreateInstance.restype = ctypes.c_long
        user32 = ctypes.WinDLL('user32')
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        kernel32 = ctypes.WinDLL('kernel32')
        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        pid = wintypes.DWORD()
        thread = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not thread or pid.value != os.getpid() or thread != kernel32.GetCurrentThreadId():
            raise RuntimeError('Annotation must target this GUI thread and process')
        hr = self.ole32.CoInitializeEx(None, 2)
        checked(hr, 'CoInitializeEx')
        try:
            checked(self.ole32.CoCreateInstance(ctypes.byref(CLSID), None, 1,
                    ctypes.byref(IID), ctypes.byref(self.pointer)), 'CoCreateInstance')
            if not self.pointer:
                raise RuntimeError('Null IAccPropServices')
            table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            # IUnknown Release, IAccPropServices SetHwndPropStr, ClearHwndProps.
            self.release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
            self.set = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.HWND,
                wintypes.DWORD, wintypes.DWORD, GUID, ctypes.c_wchar_p)(table[7])
            self.clear = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.HWND,
                wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(GUID), ctypes.c_int)(table[9])
        except BaseException:
            if self.pointer:
                table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(self.pointer)
            self.ole32.CoUninitialize()
            raise

    def apply(self, props, name):
        for prop in props:
            checked(self.set(self.pointer, self.hwnd, OBJID_CLIENT, 0, prop, name),
                    'SetHwndPropStr')
            self.active.append(prop)

    def reset(self):
        # Clear only properties actually admitted by the COM service, one at
        # a time. Never ask it to remove an annotation that was never set.
        while self.active:
            prop = self.active[-1]
            props = (GUID * 1)(prop)
            checked(self.clear(self.pointer, self.hwnd, OBJID_CLIENT, 0, props, 1),
                    'ClearHwndProps')
            self.active.pop()

    def close(self):
        try:
            self.reset()
        finally:
            self.release(self.pointer)
            self.ole32.CoUninitialize()



def _native_edit(control):
    wx = sys.modules.get('wx')
    kind = getattr(wx, 'TextCtrl', None)
    return (sys.platform == 'win32' and getattr(wx, 'Platform', None) == '__WXMSW__'
            and isinstance(kind, type) and isinstance(control, kind))


def _dispose(control, event):
    try:
        # Destroy events can propagate from a child; do not clear a live Edit.
        if event.GetEventObject() == control:
            annotation = getattr(control, '_resonance_literal_annotation', None)
            if annotation is not None:
                control._resonance_literal_annotation = None
                try:
                    annotation.close()
                except Exception:
                    logging.getLogger(__name__).exception('Native Edit annotation cleanup failed')
    finally:
        event.Skip()


def set_literal_edit_name(control, caption):
    """Update an owned wx Edit without altering value, selection or focus."""
    if type(caption) is not str or '\0' in caption:
        raise ValueError('A literal Edit name must be text without a null character.')
    caption.encode('utf-16-le', errors='strict')
    control.SetName(caption)
    if not _native_edit(control):
        return
    annotation = getattr(control, '_resonance_literal_annotation', None)
    if annotation is None and '&' not in caption:
        return
    if annotation is None:
        annotation = _Annotation(int(control.GetHandle()))
        try:
            control.Bind(sys.modules['wx'].EVT_WINDOW_DESTROY,
                         lambda event: _dispose(control, event))
        except BaseException:
            annotation.close()
            raise
        control._resonance_literal_annotation = annotation
    if int(control.GetHandle()) != annotation.hwnd:
        raise RuntimeError('The native Edit handle changed during name annotation.')
    annotation.reset()
    if '&' in caption:
        annotation.apply((MSAA_NAME,), caption)
