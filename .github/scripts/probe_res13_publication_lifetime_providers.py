"""Independent Windows provider probe for clip, marker and publication UI. No NVDA claim."""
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
    from carr_library.audio.production import parse_script
    from carr_library.ui.audio_clips import FIELDS, show_clip_editor
    from carr_library.ui.clip_labels import clip_translator
    from carr_library.ui.audio_markers import show_marker_editor, _UK as marker_uk
    from carr_library.ui.audio_publication import show_publication_options, _UK as publication_uk
    from carr_library.ui.studio_dialog_language import dialog_translator

    app = wx.App(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    frame = wx.Frame(None, title='Synthetic clip, marker and publication accessibility')
    app.SetTopWindow(frame)
    frame.Show()
    records, errors, dialogs = [], [], []
    plan = parse_script('# First\n[clip retained.wav id=clip-one duration=.5 title="Голос"]\n'
                        '# Second\n[duration 1]')
    clip_names = dict(scene='Chapter', clip='Clip', title='Clip name', track='Track role',
        destination='Move to chapter', minimum='Minimum chapter duration, seconds',
        split_at='Split position from clip start, seconds',
        join='Adjacent clip to join, consolidate or crossfade',
        crossfade_seconds='Crossfade duration, seconds',
        **{key: label for key, label, _ in FIELDS})
    marker_names = dict(scene='Marker scene', marker='Existing scene marker',
        label='Marker name', position='Position in scene, seconds')
    publication_names = dict(language='Publication language code', creator='Creator name (optional)',
                             publisher='Publisher (required for DAISY)')

    def observe(controls, names, translate, language, section):
        targets = [{'language': language, 'section': section, 'control': key,
            'hwnd': int(control.GetHandle()), 'expected_native_name': translate(names[key]),
            'wx_name': control.GetName(), 'wx_enabled': bool(control.IsEnabled())}
            for key, control in controls.items()]
        assert all(x['hwnd'] and x['expected_native_name'] for x in targets)
        assert all(x['wx_name'] == x['expected_native_name'] for x in targets)
        process = None
        try:
            with TemporaryDirectory(prefix='res13-clip-provider-') as directory:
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

    def verify_modal(language, section, launch, names, status_name, translate):
        def ready(dialog, controls, *tail):
            try:
                status = tail[-1]
                assert dialog.IsModal() and dialog.GetParent() is frame
                assert dialog.GetEscapeId() == wx.ID_CANCEL
                # Independently observe names through both OS providers.
                all_controls = {**controls, 'status': status}
                assert set(all_controls) == set(names) | {'status'}
                observe(all_controls, {**names, 'status': status_name}, translate, language, section)
                dialogs.append({'language': language, 'section': section,
                    'initial_focus': (wx.Window.FindFocus().GetName()
                                      if wx.Window.FindFocus() else None),
                    'native_escape_id': dialog.GetEscapeId(), 'programmatic_cancel': True})
            except BaseException as exc:
                errors.append(f'{language}/{section}: {type(exc).__name__}: {exc}')
            finally:
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)
        result = launch(ready)
        assert result is None

    try:
        for language in ('en', 'uk'):
            frame.ui_language = language
            verify_modal(language, 'clip',
                lambda ready: show_clip_editor(frame, plan, selected_id='clip-one', on_ready=ready),
                clip_names, 'Clip editing status', clip_translator(frame))
            verify_modal(language, 'marker',
                lambda ready: show_marker_editor(frame, plan, on_ready=ready),
                marker_names, 'Scene marker editing status', dialog_translator(frame, marker_uk))
            for kind in ('epub', 'daisy-2.02'):
                names = {key: value for key, value in publication_names.items()
                         if key != 'publisher' or kind == 'daisy-2.02'}
                verify_modal(language, kind,
                    lambda ready: show_publication_options(frame, kind, language='sk-SK', on_ready=ready),
                    names, 'Audiobook export scope and validation status',
                    dialog_translator(frame, publication_uk))
    finally:
        frame.Destroy()
        app.ProcessPendingEvents()
        native_loop.ProcessIdle()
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
            'dialogs':dialogs,'physical_keyboard':'NOT_RUN','nvda':'NOT_RUN','braille':'NOT_RUN',
            'playback':'NOT_RUN','independent_reader':'NOT_RUN'}
        Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False),flush=True)
    for row in records:
        for layer in ('uia','msaa'):
            if row[layer].get('name') != row['expected_native_name']:
                print(json.dumps({'language':row['language'],'section':row['section'],'control':row['control'],
                    'expected':row['expected_native_name'],'layer':layer,'actual':row[layer]}, ensure_ascii=False))
    return int(bool(errors) or len(dialogs)!=8 or len(records)!=58 or any(
        r[layer]['result']!='OBSERVED' or r[layer].get('name') != r['expected_native_name']
        for r in records for layer in ('uia','msaa'))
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
