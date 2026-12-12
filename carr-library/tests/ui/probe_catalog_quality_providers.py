"""Windows cross-process UIA and MSAA observation; not a screen reader test.

Run only in an authorized isolated native desktop with source dependencies.
Uses the actual CatalogQualityDialog and synthetic catalog metadata.
The independent client reads native HWNDs through Windows accessibility APIs.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from ctypes import wintypes
from tempfile import TemporaryDirectory


MAX_VALUE_UNITS = 16384


def observe_value(method, action):
    """Record an optional real provider value without manufacturing a default."""
    try:
        value = action()
    except Exception as exc:
        code = getattr(exc, 'hresult', None)
        code = code & 0xFFFFFFFF if isinstance(code, int) else None
        # E_NOTIMPL, E_NOINTERFACE, DISP_E_MEMBERNOTFOUND, UIA_E_NOTSUPPORTED.
        unavailable = code in (0x80004001, 0x80004002, 0x80020003, 0x80040204)
        return {'result': 'UNAVAILABLE' if unavailable else 'ERROR', 'method': method,
                'type': type(exc).__name__, 'error': str(exc),
                'hresult': f'0x{code:08x}' if code is not None else None}
    if value is None:
        return {'result': 'UNAVAILABLE', 'method': method,
                'reason': 'The provider returned no value or requested pattern.'}
    if not isinstance(value, str):
        return {'result': 'ERROR', 'method': method,
                'reason': 'The provider value was not text.', 'type': type(value).__name__}
    units = len(value.encode('utf-16-le', errors='surrogatepass')) // 2
    if units > MAX_VALUE_UNITS:
        return {'result': 'ERROR', 'method': method,
                'reason': 'The provider value exceeded the bounded observation.',
                'utf16_units': units, 'limit': MAX_VALUE_UNITS, 'value_prefix': value[:256]}
    return {'result': 'OBSERVED', 'method': method, 'value': value,
            'complete': True, 'utf16_units': units, 'limit': MAX_VALUE_UNITS}


def attempt(action):
    try:
        return {'result': 'OBSERVED', **action()}
    except Exception as exc:
        return {'result': 'ERROR', 'type': type(exc).__name__, 'error': str(exc)}


def client(targets):
    import comtypes
    import comtypes.client
    from comtypes import GUID

    def init_uia():
        library = comtypes.client.GetModule('UIAutomationCore.dll')
        automation = comtypes.client.CreateObject(GUID('{ff48dba4-60ef-4201-aa87-54103eef594e}'),
                                                  interface=library.IUIAutomation)
        return library, automation
    def init_msaa():
        library = comtypes.client.GetModule('oleacc.dll')
        interface = library.IAccessible
        api = ctypes.WinDLL('oleacc', use_last_error=True).AccessibleObjectFromWindow
        api.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.POINTER(GUID),
                        ctypes.POINTER(ctypes.POINTER(interface))]
        api.restype = ctypes.c_long
        return interface, api

    uia_library, uia, msaa, errors = None, None, None, {}
    try:
        uia_library, uia = init_uia()
    except Exception as exc:
        errors['uia'] = f'{type(exc).__name__}: {exc}'
    try:
        msaa = init_msaa()
    except Exception as exc:
        errors['msaa'] = f'{type(exc).__name__}: {exc}'

    def uia_value(element, kind):
        if kind == 'multiline':
            # A native MSAA provider may have no UIA TextPattern. Preserve that
            # observation before asking another real UIA interface for its value.
            # Only UNAVAILABLE permits the next API; errors and truncated values
            # remain failures. This route is explicit and leaves old callers alone.
            attempts = []
            for requested in ('text', 'value', 'legacy'):
                observation = uia_value(element, requested)
                attempts.append(observation)
                if observation['result'] != 'UNAVAILABLE':
                    break
            return {**observation, 'attempts': attempts}
        patterns = {
            'text': (10014, 'IUIAutomationTextPattern',
                     'IUIAutomationTextPattern.DocumentRange.GetText'),
            'value': (10002, 'IUIAutomationValuePattern',
                      'IUIAutomationValuePattern.CurrentValue'),
            'legacy': (10018, 'IUIAutomationLegacyIAccessiblePattern',
                       'IUIAutomationLegacyIAccessiblePattern.CurrentValue'),
        }
        if kind not in patterns:
            return {'result': 'ERROR', 'reason': 'Unsupported requested value pattern.'}
        pattern_id, interface_name, method = patterns[kind]

        def read():
            pointer = element.GetCurrentPattern(pattern_id)
            if not pointer:
                return None
            pattern = pointer.QueryInterface(getattr(uia_library, interface_name))
            return (pattern.DocumentRange.GetText(MAX_VALUE_UNITS + 1)
                    if kind == 'text' else pattern.CurrentValue)

        return observe_value(method, read)

    def uia_read(hwnd, value_kind=None):
        element = uia.ElementFromHandle(hwnd)
        row = {'name': element.CurrentName, 'role': int(element.CurrentControlType),
               'enabled': bool(element.CurrentIsEnabled),
               'focusable': bool(element.CurrentIsKeyboardFocusable),
               'has_focus': bool(element.CurrentHasKeyboardFocus)}
        if value_kind is not None:
            row['value_observation'] = uia_value(element, value_kind)
        return row

    def msaa_read(hwnd, value_kind=None):
        interface, api = msaa
        acc = ctypes.POINTER(interface)()
        iid = interface._iid_
        hr = api(hwnd, 0xFFFFFFFC, ctypes.byref(iid), ctypes.byref(acc))
        if hr < 0 or not acc:
            raise OSError(f'AccessibleObjectFromWindow HRESULT=0x{hr & 0xFFFFFFFF:08x}')
        name = acc.accName[0]
        role = acc.accRole[0]
        state = acc.accState[0]
        row = {'name': name, 'role': role, 'state': state}
        if value_kind is not None:
            row['value_observation'] = observe_value('IAccessible.accValue(CHILDID_SELF)',
                                                     lambda: acc.accValue[0])
        return row

    rows = []
    for target in targets:
        hwnd = int(target['hwnd'])
        value_kind = target.get('value_pattern')
        rows.append({**target,
            'uia': attempt(lambda: uia_read(hwnd, value_kind)) if uia is not None
                   else {'result':'ERROR','error':errors['uia']},
            'msaa': attempt(lambda: msaa_read(hwnd, value_kind)) if msaa is not None
                    else {'result':'ERROR','error':errors['msaa']}})
    # The wire format must survive redirected Windows cp1252 stdout, even
    # when native control names and values contain non-Latin characters.
    print(json.dumps({'client_pid': os.getpid(), 'rows': rows, 'initialization_errors': errors},
                     ensure_ascii=True), flush=True)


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
                        process = subprocess.Popen([sys.executable, '-X', 'utf8', '-B', str(Path(__file__).resolve()),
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
