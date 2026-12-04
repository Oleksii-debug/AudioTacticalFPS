"""Independent Windows provider probe for speech preparation UI. No NVDA claim."""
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


def native_caption(label, wx_name):
    """Keep the wx spoken name separate from the explicit native mnemonic."""
    if len(label) >= 5 and label[-5:-2] == ' (&' and label[-1] == ')':
        return wx_name + ' (' + label[-2] + ')'
    return wx_name


def self_test():
    cases = (
        ('Preparation &mode', 'Preparation mode', 'Preparation mode'),
        ('Speech &language', 'Speech language', 'Speech language'),
        ('Text &scope', 'Text scope', 'Text scope'),
        ('&Preview', 'Preview', 'Preview'),
        ('&Apply reviewed text', 'Apply reviewed text', 'Apply reviewed text'),
        ('&Undo last preparation', 'Undo last preparation', 'Undo last preparation'),
        ('Режим підготовки (&M)', 'Режим підготовки', 'Режим підготовки (M)'),
        ('Мова озвучення (&L)', 'Мова озвучення', 'Мова озвучення (L)'),
        ('Обсяг тексту (&S)', 'Обсяг тексту', 'Обсяг тексту (S)'),
        ('Переглянути (&P)', 'Переглянути', 'Переглянути (P)'),
        ('Застосувати перевірений текст (&A)', 'Застосувати перевірений текст', 'Застосувати перевірений текст (A)'),
        ('Скасувати останню підготовку (&U)', 'Скасувати останню підготовку', 'Скасувати останню підготовку (U)'),
        ('Close', 'Close', 'Close'),
        ('Закрити', 'Закрити', 'Закрити'),
    )
    for label, wx_name, expected in cases:
        assert native_caption(label, wx_name) == expected, label
    assert native_caption('Режим підготовки (&M)', 'Режим підготовки') != 'Режим підготовки (X)'
    assert native_caption('Режим підготовки (&M)', 'Режим підготовки') != 'Режим підготовки'
    print('16 native-caption contract cases passed (not native execution)')
    return 0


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
    from types import SimpleNamespace
    from threading import Event
    import wx
    from carr_library.ui.speech_preparation import create_speech_preparation, _SPEECH_LABELS
    from carr_library.ui.studio_dialog_language import accessible_caption, dialog_translator

    app = wx.App(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    frame = wx.Frame(None, title='Synthetic speech preparation accessibility')
    app.SetTopWindow(frame)
    frame.Show()
    records, errors, dialogs = [], [], []
    names = {
        'mode': 'Preparation &mode', 'locale': 'Speech &language',
        'scope': 'Text &scope', 'numbers': 'Read numbers as',
        'decimal': 'Decimal marker', 'date_format': 'Exact date format',
        'before': 'Exact selected source', 'after': 'Proposed reading text',
        'status': 'Speech preparation status',
        'expand_numbers': 'Expand numbers', 'expand_dates': 'Expand dates',
        'expand_units': 'Expand listed units', 'expand_abbreviations': 'Expand listed abbreviations',
        'expand_math': 'Read numeric arithmetic operators', 'expand_symbols': 'Read listed symbols',
        'structure_headings': 'Markdown headings', 'structure_tables': 'Simple pipe tables',
        'structure_footnotes': 'Markdown footnotes', 'structure_code': 'Fenced code blocks',
        'button_preview': '&Preview', 'button_stress': 'Suggest Ukrainian stress...',
        'button_apply': '&Apply reviewed text', 'button_undo': '&Undo last preparation',
        'button_cancel': 'Cancel preview', 'button_close': 'Close',
    }

    def observe(controls, translate, language, section):
        targets = [{'language': language, 'section': section, 'control': key,
            'hwnd': int(control.GetHandle()),
            'translated_label': translate(names[key]),
            'expected_wx_name': accessible_caption(translate(names[key])),
            'expected_native_name': native_caption(translate(names[key]), accessible_caption(translate(names[key]))),
            'wx_name': control.GetName(), 'wx_enabled': bool(control.IsEnabled())}
            for key, control in controls.items()]
        assert all(x['hwnd'] and x['expected_native_name'] for x in targets)
        assert all(x['wx_name'] == x['expected_wx_name'] for x in targets)
        process = None
        try:
            with TemporaryDirectory(prefix='res13-speech-provider-') as directory:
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


    def unexpected(*args, **kwargs):
        raise AssertionError('Provider probe must not start a worker or change source')

    try:
        for language in ('en', 'uk'):
            frame.ui_language = language
            translate = dialog_translator(frame, _SPEECH_LABELS)
            cancellation = Event()
            view = create_speech_preparation(frame, capture=lambda: SimpleNamespace(selection=(0, 0)),
                apply=unexpected, undo=unexpected, guard=lambda: None, run=unexpected,
                cancel=cancellation, wx_module=wx)
            def ready():
                try:
                    assert view.IsModal() and view.GetParent() is frame
                    controls = {key: getattr(view, key) for key in
                                ('mode','locale','scope','numbers','decimal','date_format','before','after','status')}
                    controls.update({'expand_' + key: item for key, item in view.expansions.items()})
                    controls.update({'structure_' + key: item for key, item in view.structures.items()})
                    controls.update({'button_' + key: item for key, item in view.buttons.items()})
                    assert set(controls) == set(names)
                    focus = wx.Window.FindFocus()
                    assert focus == view.mode, 'Initial focus must be the preparation mode'
                    dialogs.append({'language': language, 'initial_focus': focus.GetName() if focus else None})
                    for section, selected in (('verbatim', 0), ('speech', 1)):
                        view.mode.SetSelection(selected)
                        view.on_change()
                        expected_enabled = {
                            key: (bool(selected) if key in ('locale','numbers','decimal','date_format')
                                  or key.startswith(('expand_', 'structure_')) else
                                  False if key in ('button_apply','button_undo','button_cancel') else True)
                            for key in controls}
                        assert all(bool(control.IsEnabled()) == expected_enabled[key]
                                   for key, control in controls.items()), section
                        observe(controls, translate, language, section)
                except BaseException as exc:
                    errors.append(f'{language}: {type(exc).__name__}: {exc}')
                finally:
                    if view.IsModal():
                        view.on_close()
            try:
                wx.CallAfter(ready)
                result = view.ShowModal()
                assert result == wx.ID_CANCEL and cancellation.is_set() and not view.alive
            finally:
                view.Destroy()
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
    return int(bool(errors) or len(dialogs)!=2 or len(records)!=100 or any(
        r[layer]['result']!='OBSERVED' or r[layer].get('name') != r['expected_native_name']
        for r in records for layer in ('uia','msaa'))
        or any(r['uia'].get('enabled') != r['wx_enabled'] or
               bool(int(r['msaa'].get('state', 1)) & 1) == r['wx_enabled'] for r in records))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--client')
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--output', default='provider-observations.json')
    parser.add_argument('--timeout', type=float, default=30)
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.client is not None:
        client(json.loads(args.client))
        return 0
    return native(args.output,args.timeout)


if __name__ == '__main__':
    raise SystemExit(main())
