"""Bounded read-only UIA observation of one owned native confirmation.

TaskDialog text can live in virtual DirectUI elements without child HWNDs.
The separate MTA process lets the application's real GUI loop service UIA.
No expected body, profile data, button action or modal result enters the helper.
"""
import base64
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile
from time import monotonic


MAX_NODES = 128
MAX_TEXT_UNITS = 32768
MAX_RECEIPT_BYTES = 262144


def _validate_request(request):
    if (type(request) is not dict or set(request) != {'pid', 'hwnd', 'owner', 'title'}
            or any(type(request[key]) is not int or request[key] <= 0
                   for key in ('pid', 'hwnd', 'owner'))
            or type(request['title']) is not str
            or not 0 < len(request['title']) <= 1024):
        raise AssertionError('Invalid owned accessible dialog identity')


def _observe_names(request, automation, get_owner):
    """Read the same UIA Name properties, retaining the native owner boundary."""
    _validate_request(request)
    dialog = automation.ElementFromHandle(request['hwnd'])

    def identity():
        observed = dict(pid=int(dialog.CurrentProcessId),
                        hwnd=int(dialog.CurrentNativeWindowHandle),
                        title=dialog.CurrentName, **{'class': dialog.CurrentClassName},
                        enabled=bool(dialog.CurrentIsEnabled), offscreen=bool(dialog.CurrentIsOffscreen))
        expected = dict(pid=request['pid'], hwnd=request['hwnd'], title=request['title'],
                        **{'class': '#32770'}, enabled=True, offscreen=False)
        if observed != expected:
            raise AssertionError('The accessible dialog identity changed')
        seen = set()
        parent = get_owner(request['hwnd'])
        for _ in range(32):
            if not parent or parent in seen:
                break
            if parent == request['owner']:
                return observed
            seen.add(parent)
            parent = get_owner(parent)
        raise AssertionError('The accessible dialog owner changed')

    identity()
    # TreeScope_Descendants is relative to this exact dialog, never the desktop.
    elements = dialog.FindAll(4, automation.CreateTrueCondition())
    count = elements.Length
    if not 0 <= count <= MAX_NODES:
        raise AssertionError('Too many accessible dialog elements')
    rows, units = [], 0
    for index in range(count):
        element = elements.GetElement(index)
        pid = int(element.CurrentProcessId)
        if pid != request['pid']:
            raise AssertionError('A dialog element changed process')
        name = element.CurrentName
        if name is None:
            name = ''  # A null native BSTR is an empty UIA name.
        units += len(name.encode('utf-16-le', errors='surrogatepass')) // 2
        if units > MAX_TEXT_UNITS:
            raise AssertionError('Accessible dialog text exceeded its bound')
        native_handle = element.CurrentNativeWindowHandle
        # Virtual UIA elements have a NULL UIA_HWND; ctypes represents it as None.
        rows.append(dict(pid=pid, hwnd=0 if native_handle is None else int(native_handle),
                         type=int(element.CurrentControlType), name=name,
                         enabled=bool(element.CurrentIsEnabled), offscreen=bool(element.CurrentIsOffscreen)))
    # Retain no names if the native dialog or its owning window changed mid-read.
    observed = identity()
    return dict(status='NATIVE_DIALOG_TEXT', method='UIA_Name', **observed,
                owner=request['owner'], text_units=units, elements=rows)


def _client(payload):
    """A separate MTA process; no GUI, compiler, expected body or input API."""
    stage = 'request'
    request = {}
    try:
        if len(payload) > 16384:
            raise AssertionError('Owned dialog identity exceeded its bound')
        request = json.loads(base64.b64decode(payload, validate=True).decode('utf-8'))
        _validate_request(request)
        stage = 'com_initialization'
        # comtypes initializes its importing thread from this flag. The child
        # has no windows and has not imported COM on its main thread before now.
        sys.coinit_flags = 0  # COINIT_MULTITHREADED
        import ctypes
        from ctypes import wintypes
        import comtypes.client
        from comtypes import GUID
        library = comtypes.client.GetModule('UIAutomationCore.dll')
        automation = comtypes.client.CreateObject(GUID('{ff48dba4-60ef-4201-aa87-54103eef594e}'),
                                                  interface=library.IUIAutomation)
        get_window = ctypes.WinDLL('user32', use_last_error=True).GetWindow
        get_window.argtypes = [wintypes.HWND, wintypes.UINT]
        get_window.restype = wintypes.HWND
        stage = 'owned_dialog_names'
        receipt = _observe_names(request, automation, lambda hwnd: get_window(hwnd, 4))
        print(json.dumps(receipt, ensure_ascii=True), flush=True)
        return 0
    except Exception as exc:
        identity = {key: request.get(key) for key in ('pid', 'hwnd', 'owner')} if type(request) is dict else {}
        trace = exc.__traceback__
        while trace.tb_next is not None:
            trace = trace.tb_next
        location = dict(file=Path(trace.tb_frame.f_code.co_filename).name,
                        line=trace.tb_lineno, function=trace.tb_frame.f_code.co_name)
        print(json.dumps(dict(status='UIA_TEXT_FAILURE', **identity, stage=stage,
                              hresult=getattr(exc, 'hresult', None), error=type(exc).__name__,
                              location=location)), flush=True)
        return 1


def admit_dialog_text(output, request):
    """Admit actual observed names; never insert expected review body text."""
    if type(output) is not bytes or len(output) > MAX_RECEIPT_BYTES:
        raise AssertionError('Owned accessible text receipt exceeded its bound')
    try:
        value = json.loads(output.decode('utf-8-sig'))
    except (ValueError, UnicodeError):
        raise AssertionError('Invalid owned accessible text receipt') from None
    expected = dict(status='NATIVE_DIALOG_TEXT', method='UIA_Name',
                    pid=request['pid'], hwnd=request['hwnd'], owner=request['owner'],
                    title=request['title'], **{'class': '#32770'}, enabled=True, offscreen=False)
    if (type(value) is not dict or set(value) != {*expected, 'text_units', 'elements'}
            or any(type(value.get(key)) is not type(item) or value[key] != item
                   for key, item in expected.items())
            or type(value['elements']) is not list or len(value['elements']) > MAX_NODES
            or type(value['text_units']) is not int):
        raise AssertionError('Owned accessible text receipt does not match the dialog')
    units, names = 0, []
    for row in value['elements']:
        if (type(row) is not dict
                or set(row) != {'pid', 'hwnd', 'type', 'name', 'enabled', 'offscreen'}
                or type(row['pid']) is not int or row['pid'] != request['pid']
                or type(row['hwnd']) is not int or row['hwnd'] < 0
                or type(row['type']) is not int or not 50000 <= row['type'] <= 50100
                or type(row['name']) is not str
                or type(row['enabled']) is not bool or type(row['offscreen']) is not bool):
            raise AssertionError('Invalid owned accessible text element')
        units += len(row['name'].encode('utf-16-le', errors='surrogatepass')) // 2
        if units > MAX_TEXT_UNITS:
            raise AssertionError('Owned accessible dialog text exceeded its bound')
        if not row['offscreen']:
            names.append(row['name'])
    if units != value['text_units']:
        raise AssertionError('Owned accessible text length does not match the receipt')
    return value, '\n'.join(names)


class AccessibleDialogText:
    """One read-only helper, polled without blocking the real GUI event loop."""

    def __init__(self, *, pid, hwnd, owner, title):
        self.request = dict(pid=pid, hwnd=hwnd, owner=owner, title=title)
        _validate_request(self.request)
        payload = base64.b64encode(json.dumps(self.request, ensure_ascii=False).encode('utf-8')).decode('ascii')
        # File-backed output cannot fill a pipe and deadlock a completed reader.
        # The helper itself bounds nodes/text; admission also bounds bytes.
        self.output, self.error = TemporaryFile(), TemporaryFile()
        self.process = None
        self.result = None
        self.deadline = monotonic() + 8
        try:
            self.process = subprocess.Popen(
                [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()), payload],
                stdin=subprocess.DEVNULL,
                stdout=self.output, stderr=self.error,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            if self.process is not None and self.process.poll() is None:
                self.process.kill()  # Only this bounded read-only helper, never the app.
                self.process.wait(timeout=1)
        finally:
            self.output.close()
            self.error.close()

    def poll(self):
        if self.result is not None:
            return self.result
        if self.process.poll() is None:
            if monotonic() >= self.deadline:
                self.close()
                raise AssertionError('Owned accessible text lookup exceeded eight seconds')
            return None
        self.output.seek(0)
        output = self.output.read(MAX_RECEIPT_BYTES + 1)
        if self.process.returncode:
            self.error.seek(0)
            error = self.error.read(8192).decode('utf-8', errors='replace')
            raise AssertionError('Owned accessible text observation failed: '
                                 + output[:8192].decode('utf-8-sig', errors='replace') + error)
        self.result = admit_dialog_text(output, self.request)
        return self.result


if __name__ == '__main__':
    raise SystemExit(_client(sys.argv[1]) if len(sys.argv) == 2 else 1)
