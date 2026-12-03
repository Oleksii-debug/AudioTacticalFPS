"""Windows cross-process UIA and MSAA observation; not a screen reader test.

Run only in an authorized isolated native desktop with source dependencies.
Uses the actual CatalogQualityDialog and synthetic catalog metadata.
The independent client reads native HWNDs through Windows accessibility APIs.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from ctypes import wintypes
from tempfile import TemporaryDirectory


def attempt(action):
    try:
        return {'result': 'OBSERVED', **action()}
    except Exception as exc:
        return {'result': 'ERROR', 'type': type(exc).__name__, 'error': str(exc)}


def _interpreter_identity():
    paths = {'executable': sys.executable,
             'base_executable': getattr(sys, '_base_executable', None),
             'prefix': sys.prefix, 'base_prefix': sys.base_prefix}
    if any(not isinstance(value, str) or not os.path.isabs(value)
           for value in paths.values()):
        raise RuntimeError('The provider client requires exact absolute CPython paths.')
    return {key: os.path.normcase(os.path.abspath(value)) for key, value in paths.items()}


def _provider_client_command(targets):
    identity = _interpreter_identity()
    if not Path(sys._base_executable).is_file() or not Path(sys.executable).is_file():
        raise RuntimeError('The provider client interpreter is unavailable.')
    # CPython's Windows venv redirector starts another process. Use its exact
    # physical interpreter and the same upstream venv handoff so the owned PID
    # is the observing Python process without changing installed site-packages.
    environment = dict(os.environ)
    environment.pop('PYTHONEXECUTABLE', None)
    environment['__PYVENV_LAUNCHER__'] = sys.executable
    command = [sys._base_executable, '-I', '-B', '-X', 'utf8',
               str(Path(__file__).resolve()), '--client',
               json.dumps(targets, ensure_ascii=False)]
    return command, environment, identity


def _require_client_interpreter(response, expected):
    if not isinstance(response, dict) or response.get('interpreter') != expected:
        raise AssertionError('The accessibility client used another installed interpreter.')


def client(targets):
    import comtypes
    import comtypes.client
    from comtypes import GUID

    def init_uia():
        library = comtypes.client.GetModule('UIAutomationCore.dll')
        return comtypes.client.CreateObject(GUID('{ff48dba4-60ef-4201-aa87-54103eef594e}'),
                                           interface=library.IUIAutomation)
    def init_msaa():
        library = comtypes.client.GetModule('oleacc.dll')
        interface = library.IAccessible
        api = ctypes.WinDLL('oleacc', use_last_error=True).AccessibleObjectFromWindow
        api.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.POINTER(GUID),
                        ctypes.POINTER(ctypes.POINTER(interface))]
        api.restype = ctypes.c_long
        return interface, api

    uia, msaa, errors = None, None, {}
    try:
        uia = init_uia()
    except Exception as exc:
        errors['uia'] = f'{type(exc).__name__}: {exc}'
    try:
        msaa = init_msaa()
    except Exception as exc:
        errors['msaa'] = f'{type(exc).__name__}: {exc}'

    def uia_read(hwnd):
        element = uia.ElementFromHandle(hwnd)
        return {'name': element.CurrentName, 'role': int(element.CurrentControlType),
                'enabled': bool(element.CurrentIsEnabled),
                'focusable': bool(element.CurrentIsKeyboardFocusable),
                'has_focus': bool(element.CurrentHasKeyboardFocus)}

    def msaa_read(hwnd):
        interface, api = msaa
        acc = ctypes.POINTER(interface)()
        iid = interface._iid_
        hr = api(hwnd, 0xFFFFFFFC, ctypes.byref(iid), ctypes.byref(acc))
        if hr < 0 or not acc:
            raise OSError(f'AccessibleObjectFromWindow HRESULT=0x{hr & 0xFFFFFFFF:08x}')
        name = acc.accName[0]
        role = acc.accRole[0]
        state = acc.accState[0]
        return {'name': name, 'role': role, 'state': state}

    rows = []
    for target in targets:
        hwnd = int(target['hwnd'])
        rows.append({**target,
            'uia': attempt(lambda: uia_read(hwnd)) if uia is not None
                   else {'result':'ERROR','error':errors['uia']},
            'msaa': attempt(lambda: msaa_read(hwnd)) if msaa is not None
                    else {'result':'ERROR','error':errors['msaa']}})
    print(json.dumps({'client_pid': os.getpid(), 'interpreter': _interpreter_identity(),
                     'rows': rows, 'initialization_errors': errors},
                     ensure_ascii=False), flush=True)


def require_provider_observations(response, targets, child_pid):
    """Reject diagnostic-only client success unless every native target agrees."""
    if (not isinstance(response, dict) or response.get('client_pid') != child_pid
            or child_pid == os.getpid() or response.get('initialization_errors') != {}
            or not isinstance(response.get('rows'), list)
            or len(response['rows']) != len(targets)):
        raise AssertionError('The accessibility client did not return its exact target inventory.')
    for row, target in zip(response['rows'], targets):
        if not isinstance(row, dict) or any(row.get(key) != value for key, value in target.items()):
            raise AssertionError('The accessibility client returned another native target.')
        for layer in ('uia', 'msaa'):
            observation = row.get(layer)
            if (not isinstance(observation, dict) or observation.get('result') != 'OBSERVED'
                    or observation.get('name') != target['expected_native_name']):
                raise AssertionError('The native ' + layer + ' caption was not observed exactly.')
        if (row['uia'].get('enabled') is not True
                or type(row['msaa'].get('state')) is not int
                or row['msaa']['state'] & 1):
            raise AssertionError('The native accessibility target is disabled.')


class NativeControlObservation:
    """Advance bounded native Tab/provider checks from the caller's event turns.

    The caller keeps its existing window watchdog and must close this observer
    in its cleanup path. No nested event loop or direct target focus is used.
    """
    LOG_LIMIT = 1024 * 1024

    def __init__(self, wx, dialog, controls, records, *, timeout=8, modal=True):
        if sys.platform != 'win32':
            raise RuntimeError('Native accessibility observations require Windows.')
        from carr_library.audio import capture_process

        if type(modal) is not bool:
            raise ValueError('Select an explicit boolean native window mode.')
        self.modal = modal
        self.wx, self.dialog, self.owner = wx, dialog, capture_process
        self.process = self.output = self.errors = None
        self.closed, self.done, self.index = False, False, 0
        self.deadline = time.monotonic() + timeout
        self.waiting = None
        self.seen, self.departed = set(), False
        self.controls = list(controls)
        if not 1 <= len(self.controls) <= 5 or len({key for key, _, _ in self.controls}) != len(self.controls):
            raise ValueError('Supply one bounded inventory of distinct native controls.')
        self.api = ctypes.WinDLL('user32', use_last_error=True)
        self.api.GetForegroundWindow.argtypes = []
        self.api.GetForegroundWindow.restype = wintypes.HWND
        self.api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.api.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.dialog_hwnd = int(dialog.GetHandle())
        self.simulator = wx.UIActionSimulator()
        self.targets = [{'control': key, 'hwnd': int(control.GetHandle()),
                         'expected_wx_name': control.GetName(), 'expected_native_name': caption,
                         'app_pid': os.getpid(), 'dialog_hwnd': self.dialog_hwnd}
                        for key, control, caption in self.controls]
        self.record = {'status': 'RUNNING', 'targets': self.targets, 'tab_observations': [],
                       'window_mode': 'modal' if self.modal else 'modeless',
                       'provider_helper_sha256': hashlib.sha256(
                           Path(__file__).read_bytes()).hexdigest(),
                       'native_keyboard': 'NOT_RUN', 'native_provider_names': 'NOT_RUN'}
        records.append(self.record)

    def _pid(self, hwnd):
        pid = wintypes.DWORD()
        if not self.api.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
            raise AssertionError('A native accessibility window no longer exists.')
        return pid.value

    def _live(self):
        if (self.closed or not self.dialog or self.dialog.IsModal() != self.modal
                or int(self.dialog.GetHandle()) != self.dialog_hwnd
                or self.api.GetForegroundWindow() != self.dialog_hwnd
                or self._pid(self.dialog_hwnd) != os.getpid()):
            raise AssertionError('Native accessibility observation lost its owned foreground window.')
        for (_, control, _), target in zip(self.controls, self.targets):
            if (not control or int(control.GetHandle()) != target['hwnd']
                    or self._pid(target['hwnd']) != os.getpid()
                    or self.wx.GetTopLevelParent(control) != self.dialog
                    or control.GetName() != target['expected_wx_name']
                    or not control.IsEnabled() or not control.IsShownOnScreen()):
                raise AssertionError('A native accessibility target changed ownership or presentation.')
        focus = self.wx.Window.FindFocus()
        if (focus is None or self.wx.GetTopLevelParent(focus) != self.dialog
                or self._pid(focus.GetHandle()) != os.getpid()):
            raise AssertionError('Native Tab focus left the owned modal.')
        return focus

    def _logs(self):
        for stream in (self.output, self.errors):
            if stream is not None and os.fstat(stream.fileno()).st_size > self.LOG_LIMIT:
                raise AssertionError('The native provider client exceeded its output bound.')

    def _start_client(self):
        from tempfile import TemporaryFile
        command, environment, identity = _provider_client_command(self.targets)
        self.record['client_interpreter'] = identity
        self.output, self.errors = TemporaryFile('w+b'), TemporaryFile('w+b')
        self.process = self.owner.start_owned_process(
            command, env=environment, stdout=self.output, stderr=self.errors)
        self.record['client_pid'] = self.process.pid

    def advance(self):
        """Return True only after native traversal, provider checks and child cleanup."""
        if self.done:
            return True
        try:
            if time.monotonic() >= self.deadline:
                raise TimeoutError('Native Tab/provider observation exceeded its deadline.')
            focus = self._live()
            if self.index < len(self.controls):
                key, control, _ = self.controls[self.index]
                if self.waiting is not None:
                    if int(focus.GetHandle()) == self.waiting:
                        return False
                    self.waiting = None
                if focus == control and self.departed:
                    self.record['tab_observations'].append({
                        'control': key, 'hwnd': int(control.GetHandle()), 'app_pid': os.getpid(),
                        'dialog_hwnd': self.dialog_hwnd, 'navigation': 'native Tab',
                        'native_focus': 'PASS', 'foreground_owner': 'PASS'})
                    self.index += 1
                    self.seen, self.departed = set(), False
                    return False
                previous = int(focus.GetHandle())
                if previous in self.seen or len(self.seen) >= 64:
                    raise AssertionError('Native Tab navigation cycled before reaching ' + key)
                self.seen.add(previous)
                self.waiting = previous
                try:
                    if not self.simulator.KeyDown(self.wx.WXK_TAB):
                        raise RuntimeError('Windows refused native Tab input.')
                finally:
                    if not self.simulator.KeyUp(self.wx.WXK_TAB):
                        raise RuntimeError('Windows refused to release native Tab.')
                self.departed = True
                return False
            if focus != self.controls[-1][1]:
                raise AssertionError('The final native target lost keyboard focus before provider inspection.')
            if self.process is None:
                self._start_client()
                return False
            self._logs()
            code = self.process.poll()
            if code is None:
                return False
            self.record['client_exit'] = code
            self.close()
            if code != 0:
                raise AssertionError('The native accessibility client failed.')
            response = json.loads(self.record['client_stdout'])
            self.record['provider_response'] = response
            _require_client_interpreter(response, self.record['client_interpreter'])
            require_provider_observations(response, self.targets, self.record['client_pid'])
            if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != self.record['provider_helper_sha256']:
                raise AssertionError('The native provider helper changed during observation.')
            self.done = True
            self.record.update(status='PASS', native_keyboard='PASS', native_provider_names='PASS')
            return True
        except BaseException as error:
            self.record.update(status='FAIL', error={'type': type(error).__name__, 'message': str(error)})
            self.close()
            raise

    def close(self):
        if self.closed:
            return
        try:
            if self.process is not None:
                self.owner.stop_owned_process(self.process)
            for label, stream in (('client_stdout', self.output), ('client_stderr', self.errors)):
                if stream is not None:
                    stream.seek(0)
                    self.record[label] = stream.read(self.LOG_LIMIT).decode('utf-8', 'replace')
            self._logs()
        finally:
            self.closed = True
            for stream in (self.output, self.errors):
                if stream is not None:
                    stream.close()
            if not self.done and self.record['status'] == 'RUNNING':
                self.record['status'] = 'NOT_COMPLETED'


def native(output, timeout):
    if sys.platform != 'win32':
        print('NOT_RUN: Windows desktop required')
        return 77
    import wx
    from carr_library.ui.catalog_quality import CatalogQualityDialog
    from carr_library.catalog.quality import CatalogQualitySnapshot, QualityIssue, QualitySummary
    from carr_library.catalog.read_views import EditionView

    app = wx.App(False)
    frame = wx.Frame(None, title='Synthetic accessibility provider probe')
    frame.Show()
    row = EditionView('e1', 'w1', 'a'*64, 'Книга {raw} &', 'uk', None, None, ('Олена',))
    snap = CatalogQualitySnapshot('library', None, (('c', 'Synthetic collection'),), (row,),
        (QualityIssue('unfiled', ('e1',), 'This edition is not assigned to any active collection.'),),
        QualitySummary(1,1,1,1,1,1,1))
    records = []
    controls = ('summary','collection','filter','results','previous','next','details','status','refresh','edit','close_button')
    try:
        for language in ('en','uk'):
            frame.ui_language = language
            dialog = CatalogQualityDialog(frame, snap, can_edit=True)
            process = None
            try:
                dialog.Show()
                app.Yield()
                targets = [{'language': language, 'control': key,
                    'hwnd': int(getattr(dialog,key).GetHandle()),
                    'expected_wx_name': getattr(dialog,key).GetName(),
                    'expected_native_name': (getattr(dialog,key).GetLabel().replace('&', '')
                        if isinstance(getattr(dialog,key), wx.Button) else getattr(dialog,key).GetName()),
                    'wx_enabled': bool(getattr(dialog,key).IsEnabled())} for key in controls]
                assert all(x['hwnd'] and x['expected_wx_name'] for x in targets)
                # A child can emit more than a Windows anonymous pipe buffer.
                # Use private temporary files so the GUI event pump never waits
                # for a child blocked while writing its observation JSON.
                with TemporaryDirectory(prefix='res13-provider-') as directory:
                    out_path = Path(directory) / 'out.json'
                    err_path = Path(directory) / 'err.txt'
                    with out_path.open('w', encoding='utf-8') as out, err_path.open('w', encoding='utf-8') as err:
                        process = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()),
                            '--client', json.dumps(targets, ensure_ascii=False)], stdout=out, stderr=err)
                        deadline = time.monotonic() + timeout
                        while process.poll() is None and time.monotonic() < deadline:
                            app.Yield()
                            time.sleep(.01)
                        if process.poll() is None:
                            process.kill()
                            process.wait(timeout=5)
                            raise TimeoutError('Cross-process provider client exceeded deadline')
                    stdout = out_path.read_text(encoding='utf-8')
                    stderr = err_path.read_text(encoding='utf-8')
                if process.returncode:
                    raise RuntimeError(f'Provider client exit {process.returncode}: {stderr}')
                response = json.loads(stdout)
                assert response['client_pid'] != os.getpid()
                assert len(response['rows']) == len(targets)
                records.extend(response['rows'])
            finally:
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                dialog.Destroy()
                app.Yield()
    finally:
        frame.Destroy()
        app.Yield()
        def summary(layer):
            rows = [r[layer] for r in records]
            return {'observed':sum(r['result']=='OBSERVED' for r in rows),
                    'errors':sum(r['result']=='ERROR' for r in rows),
                    'nonempty_names':sum(bool(r.get('name')) for r in rows),
                    'exact_native_names':sum(r[layer].get('name')==r['expected_native_name'] for r in records)}
        result = {'schema':'resonance-native-provider-observations/1',
            'platform':platform.platform(),'python':sys.version,'wx':wx.version(),
            'host_pid':os.getpid(),'source_sha':os.environ.get('TESTED_SHA'),
            'uia':summary('uia'),'msaa':summary('msaa'),'rows':records,
            'physical_keyboard':'NOT_RUN','nvda':'NOT_RUN','braille':'NOT_RUN'}
        Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False),flush=True)
    # Observation is not a blanket acceptance gate. Report any provider errors
    # or missing names as a failed probe, preserving actual values for diagnosis.
    return int(len(records)!=22 or any(r[layer]['result']!='OBSERVED' or
        r[layer].get('name') != r['expected_native_name'] for r in records for layer in ('uia','msaa'))
        or any(r['uia'].get('enabled') != r['wx_enabled'] or
               bool(int(r['msaa'].get('state', 1)) & 1) == r['wx_enabled'] for r in records))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--client')
    parser.add_argument('--output', default='provider-observations.json')
    parser.add_argument('--timeout', type=float, default=30)
    args = parser.parse_args()
    if args.client is not None:
        client(json.loads(args.client))
        return 0
    return native(args.output,args.timeout)


if __name__ == '__main__':
    raise SystemExit(main())
