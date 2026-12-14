"""Test-only experiment: literal Win32 Edit names through independent UIA/MSAA.

No production change; no NVDA, physical keyboard or installed-build claim.
Uses the documented IAccPropServices local HWND annotation ABI.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import time
import traceback
import uuid

from probe_literature_matrix_providers import observe
from carr_library.ui.literal_static_text import set_literal_static_text


class GUID(ctypes.Structure):
    _fields_ = [('Data1', ctypes.c_uint32), ('Data2', ctypes.c_uint16),
                ('Data3', ctypes.c_uint16), ('Data4', ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


CLSID = GUID.parse('B5F8350B-0548-48B1-A6EE-88BD00B4A5E7')
IID = GUID.parse('6E26E776-04F0-495D-80E4-3330352E3169')
MSAA_NAME = GUID.parse('608D3DF8-8128-4AA7-A428-F55E49267291')
UIA_NAME = GUID.parse('C3A6921B-4A99-44F1-BCA6-61187052C431')
OBJID_CLIENT = 0xFFFFFFFC


def checked(hr, action):
    if hr < 0:
        raise OSError(f'{action}: HRESULT 0x{hr & 0xFFFFFFFF:08X}')


class Annotation:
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


def run(report):
    import wx
    app = wx.App(False)
    frame = wx.Frame(None, title='Synthetic native literal Edit qualification', size=(740, 300))
    panel = wx.Panel(frame)
    layout = wx.BoxSizer(wx.VERTICAL)
    label = wx.StaticText(panel, label='Search words or phrase')
    query = wx.TextCtrl(panel, value='Railway')
    layout.Add(label, 0, wx.ALL, 10)
    layout.Add(query, 0, wx.EXPAND | wx.ALL, 10)
    panel.SetSizer(layout)
    frame.Show()
    frame.Raise()
    query.SetFocus()
    app.Yield()
    native = Annotation(int(query.GetHandle()))
    deadline = time.monotonic() + 100
    captions = (
        'Search words or phrase in selected edition: Однакова назва — Prameň & AT&T',
        'Пошукові слова або фраза у вибраному виданні: A&B && C& — Джерело',
        'Search words or phrase',
    )

    def read(stage, caption):
        remaining = min(12, deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError('Probe exceeded deadline')
        app.Yield()
        row = observe(app, [dict(control='query', hwnd=int(query.GetHandle()),
                                 value_pattern='value', expected_name=caption)], remaining)[0]
        uia, msaa = row['uia'], row['msaa']
        state = msaa.get('state')
        invariant = (uia.get('result') == msaa.get('result') == 'OBSERVED'
                     and uia.get('role') == 50004 and msaa.get('role') == 42
                     and uia.get('enabled') is True and uia.get('focusable') is True
                     and uia.get('has_focus') is True and isinstance(state, int)
                     and not state & 1 and bool(state & 4) and bool(state & 0x100000)
                     and all(x.get('value_observation', {}).get('value') == 'Railway'
                             and x.get('value_observation', {}).get('complete') is True
                             for x in (uia, msaa))
                     and query.GetValue() == 'Railway'
                     and int(query.GetHandle()) == native.hwnd
                     and label.GetLabelText() == caption)
        result = dict(stage=stage, caption=caption, invariant=invariant,
                      names_exact=(uia.get('name') == caption and msaa.get('name') == caption),
                      row=row)
        report['observations'].append(result)
        return result

    try:
        # Keep all strategies on the same Edit HWND, including both language changes
        # and a reset. Never infer one provider from the other.
        for mode, props in (('msaa', (MSAA_NAME,)), ('uia', (UIA_NAME,)),
                            ('both', (MSAA_NAME, UIA_NAME))):
            rows = []
            for caption in captions:
                native.reset()
                set_literal_static_text(label, caption)
                query.SetName(caption)
                baseline = read(mode + ':baseline', caption)
                try:
                    native.apply(props, caption)
                    annotated = read(mode + ':annotated', caption)
                except Exception:
                    report.setdefault('strategy_errors', []).append(
                        dict(mode=mode, caption=caption, error=traceback.format_exc()))
                    native.reset()
                    rows.append(False)
                    continue
                native.reset()
                restored = read(mode + ':cleared', caption)
                cleanup = (restored['row']['uia'].get('name') == baseline['row']['uia'].get('name')
                           and restored['row']['msaa'].get('name') == baseline['row']['msaa'].get('name'))
                rows.append(baseline['invariant'] and annotated['invariant'] and
                            restored['invariant'] and annotated['names_exact'] and cleanup)
            report['strategy_results'][mode] = all(rows)
        report['status'] = 'PASS' if any(report['strategy_results'].values()) else 'FAIL'
    finally:
        try:
            native.close()
        finally:
            frame.Destroy()
            app.Yield()


if __name__ == '__main__':
    report = dict(status='FAIL', observations=[], strategy_results={}, nvda='NOT_RUN',
                  physical_keyboard='NOT_RUN', installed_package='NOT_RUN',
                  test_only=True, source_commit=os.environ.get('TESTED_SHA'))
    try:
        if sys.platform != 'win32':
            report.update(status='NOT_RUN', reason='Windows is required')
        else:
            run(report)
    except BaseException:
        report.update(status='FAIL', error=traceback.format_exc())
    Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                 encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    raise SystemExit(0 if report['status'] == 'PASS' else 77 if report['status'] == 'NOT_RUN' else 1)
