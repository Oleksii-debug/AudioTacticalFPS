"""Windows cross-process UIA and MSAA observation; not a screen reader test.

Run only in an authorized isolated native desktop with source dependencies.
Uses the actual effect editor and synthetic script; no voice enumeration or inference.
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
    print(json.dumps({'client_pid': os.getpid(), 'rows': rows, 'initialization_errors': errors},
                     ensure_ascii=False), flush=True)


def native(output, timeout):
    if sys.platform != 'win32':
        print('NOT_RUN: Windows desktop required')
        return 77
    import wx
    from carr_library.audio.effect_editing import RoleEffectEditor
    from carr_library.ui.audio_effects import show_effect_editor
    from carr_library.ui.studio_labels import studio_text

    app = wx.App(False)
    frame = wx.Frame(None, title='Synthetic effect accessibility provider probe')
    frame.Show()
    records = []
    errors = []

    def observe(controls, language, section):
        process = None
        try:
            targets = [{'language': language, 'section': section, 'control': key,
                'hwnd': int(control.GetHandle()), 'expected_native_name': studio_text(language, message),
                'wx_enabled': bool(control.IsEnabled())}
                for key, (control, message) in controls.items()]
            assert all(x['hwnd'] and x['expected_native_name'] for x in targets)
            with TemporaryDirectory(prefix='res13-effect-provider-') as directory:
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

    source = '[effect Narrator gain gain_db=-6]\nSynthetic words.'
    try:
        with TemporaryDirectory(prefix='res13-effect-ui-') as folder:
            for language in ('en', 'uk'):
                editor = RoleEffectEditor(source)

                def ready(dialog, fields, buttons, status):
                    try:
                        assert dialog.IsModal()
                        role = fields['role']
                        assert role.GetSelection() == 0
                        assert not fields['master_mix'].IsEnabled()
                        assert buttons['bypass'].IsEnabled()
                        base = {
                            'target': (role, 'Effect chain target'),
                            'master_mix': (fields['master_mix'], 'Master dry wet mix from zero to one'),
                            'chain': (fields['chain'], 'Effects in processing order'),
                            'preset_name': (fields['preset_name'], 'Effect preset name'),
                            'preset_preview': (fields['preset_preview'], 'Loaded effect preset preview'),
                            'status': (status, 'Effect editing status'),
                            'add': (buttons['add'], 'Add effect'),
                            'edit': (buttons['edit'], 'Edit settings'),
                            'apply_preset': (buttons['apply_preset'], 'Apply loaded preset'),
                            'accept': (buttons['accept'], 'Apply chain changes'),
                            'cancel': (buttons['cancel'], 'Cancel chain changes'),
                        }
                        observe({**base, 'bypass': (buttons['bypass'], 'Bypass effect')}, language, 'role')
                        role.SetSelection(len(editor.roles))
                        event = wx.CommandEvent(wx.EVT_CHOICE.typeId, role.GetId())
                        event.SetEventObject(role)
                        assert role.GetEventHandler().ProcessEvent(event)
                        assert fields['master_mix'].IsEnabled()
                        assert not buttons['bypass'].IsEnabled()
                        observe({**base, 'bypass': (buttons['bypass'], 'Enable effect')}, language, 'master')
                    except BaseException as exc:
                        errors.append(f'{language}: {type(exc).__name__}: {exc}')
                    finally:
                        if dialog.IsModal():
                            dialog.EndModal(wx.ID_CANCEL)

                result = show_effect_editor(frame, editor, private_root=Path(folder),
                    on_ready=ready, language=language)
                assert result is None and editor.script() == source
    finally:
        frame.Destroy()
        app.Yield()
        def summary(layer):
            rows = [r[layer] for r in records]
            return {'observed':sum(r['result']=='OBSERVED' for r in rows),
                    'errors':sum(r['result']=='ERROR' for r in rows),
                    'exact_native_names':sum(r[layer].get('name')==r['expected_native_name'] for r in records)}
        result = {'schema':'resonance-native-provider-observations/1',
            'platform':platform.platform(),'python':sys.version,'wx':wx.version(),
            'host_pid':os.getpid(),'source_sha':os.environ.get('TESTED_SHA'),
            'uia':summary('uia'),'msaa':summary('msaa'),'rows':records,'driver_errors':errors,
            'physical_keyboard':'NOT_RUN','nvda':'NOT_RUN','braille':'NOT_RUN',
            'playback':'NOT_RUN','independent_reader':'NOT_RUN'}
        Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False),flush=True)
    for row in records:
        for layer in ('uia','msaa'):
            if row[layer].get('name') != row['expected_native_name']:
                print(json.dumps({'language':row['language'],'section':row['section'],'control':row['control'],
                    'expected':row['expected_native_name'],'layer':layer,'actual':row[layer]}, ensure_ascii=False))
    return int(bool(errors) or len(records)!=48 or any(r[layer]['result']!='OBSERVED' or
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
