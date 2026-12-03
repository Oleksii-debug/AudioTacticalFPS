"""Installed native SAPI 4 setup, absent-runtime and cancellation qualification.

No legacy voice is installed or substituted. The first explicitly requested
discovery uses the real fixed x86 worker. A second discovery is held immediately
before that unchanged worker boundary solely to observe Stop and modal close;
the real parent then refuses it before a second process starts.
"""
from argparse import ArgumentParser
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback

CHECKOUT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def helper():
    path = CHECKOUT / 'scripts/windows_installed_desktop_smoke.py'
    spec = importlib.util.spec_from_file_location('_sapi4_installed_desktop', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def no_legacy_runtime():
    import winreg
    for clsid in ('D67C0280-C743-11CD-80E5-00AA003E4B50', 'D4623720-E4B9-11CF-8D56-00A0C9034A7E'):
        try:
            key = winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,
                'CLSID\\{' + clsid + '}\\InprocServer32', 0,
                winreg.KEY_READ | winreg.KEY_WOW64_32KEY)
        except FileNotFoundError:
            continue
        else:
            key.Close()
            raise AssertionError('This absence-only probe must not load an installed legacy speech provider.')


def child(args, report, desktop):
    import ctypes
    import carr_library
    from carr_library import __main__ as entrypoint, preferences
    from carr_library.audio import sapi4
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    from carr_library.ui import engine_settings, sapi4_setup

    no_legacy_runtime()
    qualification = desktop.load_script('scripts/installed_qualification.py')
    package_root, binding = qualification.admit_installed(args.bundle, args.source_commit, CHECKOUT)
    report['installed_binding'] = binding
    private = args.probe_root.resolve(strict=True)
    library, settings = private / 'library', private / 'preferences/settings.json'
    voice_folder = private / 'owner-selected-empty-voice-folder'
    voice_folder.mkdir()
    release, entered, watcher_stop = Event(), Event(), Event()
    state = dict(frame=None, settings=None, setup=None, phase=0, closing=False,
                 launches=0, operations=[], checks=[], errors=[], timers=[], ready=False)
    deadline = monotonic() + 100
    native = ctypes.WinDLL('user32', use_last_error=True)
    native.IsWindow.argtypes, native.IsWindow.restype = (ctypes.c_void_p,), ctypes.c_int
    original = dict(preferences=preferences.preference_file,
                    settings_init=engine_settings.EngineSettingsDialog.__init__,
                    setup_init=sapi4_setup.SAPI4SetupDialog.__init__,
                    call=sapi4._call, run=sapi4._run)

    def check(label, condition):
        require(condition, label)
        state['checks'].append(label)
        print('PASS:', label, flush=True)

    def run(*args, **kwargs):
        state['launches'] += 1
        return original['run'](*args, **kwargs)

    def call(request, staging, *, cancelled, timeout=300):
        require(request == {'operation': 'voices'}, 'Only an explicit voice inventory is allowed.')
        state['operations'].append(request['operation'])
        if state['phase'] == 2:
            entered.set()
            require(release.wait(10), 'The bounded cancellation observation did not settle.')
        # Arguments, cancellation, timeout, process ownership and error are unchanged.
        return original['call'](request, staging, cancelled=cancelled, timeout=timeout)

    def press(view, key):
        import wx
        button = view.buttons[key]
        require(button.IsEnabled() and bool(button.GetName()), 'The native action is not available: ' + key)
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        require(button.GetEventHandler().ProcessEvent(event), 'Native button did not dispatch: ' + key)

    def schedule(function):
        import wx
        state['timers'].append(wx.CallLater(25, function))

    def fail():
        import wx
        state['errors'].append(traceback.format_exc())
        state['closing'] = True
        release.set()
        for key in ('setup', 'settings'):
            view = state.get(key)
            if view is not None:
                view.session.cancel.set()
                try:
                    view.close()
                except RuntimeError:
                    pass
        frame = state['frame']
        if frame is not None:
            wx.CallAfter(frame.Close)

    def poll_setup():
        import wx
        if state['closing']:
            return
        view = state['setup']
        try:
            require(monotonic() < deadline, 'Installed SAPI 4 UI did not settle in time.')
            if state['phase'] == 0:
                check('real SAPI4 modal opened by the installed profile action',
                      view.dialog.IsModal() and view.dialog.GetParent() is state['settings'].dialog)
                check('SAPI4 setup uses the actual Ukrainian dialog title',
                      view.dialog.GetTitle() == 'Перевірка встановленого SAPI 4')
                for key, caption in (('discover', 'Знайти встановлені голоси SAPI 4'),
                                     ('stop', 'Зупинити перевірку'),
                                     ('verify', 'Перевірити PCM і зареєструвати вибраний голос')):
                    require(view.buttons[key].GetName() == caption
                            and caption in view.buttons[key].GetLabel(),
                            'Native SAPI4 action lost its Ukrainian accessible label: ' + key)
                check('discovery, Stop and verification have Ukrainian native action names', True)
                check('unconfigured opening performs no COM discovery',
                      not state['operations'] and state['launches'] == 0)
                check('discovery and registration require explicit owner choices',
                      not view.buttons['discover'].IsEnabled() and not view.buttons['verify'].IsEnabled()
                      and not view.accept.GetValue() and view.voices.GetSelection() == -1)
                fields = (view.folder, view.license_path, view.license_text, view.voices,
                          view.name, view.sample, view.status)
                for field in fields:
                    previous = field.GetPrevSibling()
                    require(isinstance(previous, wx.StaticText) and previous.GetLabel().strip()
                            and field.GetName().strip(), 'Native field has no preceding visible label.')
                check('seven native fields have visible preceding labels and focus names', len(fields) == 7)
                check('Escape uses the ordinary supervised Close command',
                      view.dialog.GetEscapeId() == wx.ID_CLOSE)
                check('default test text cannot silently pick the UI language', view.sample.GetValue() == '')
                # This probe supplies its own empty folder; OS picker acceptance is separate.
                view.folder.ChangeValue(str(voice_folder))
                view.accept.SetValue(True)
                event = wx.CommandEvent(wx.EVT_CHECKBOX.typeId, view.accept.GetId())
                event.SetEventObject(view.accept)
                require(view.accept.GetEventHandler().ProcessEvent(event), 'Consent control did not dispatch.')
                state['phase'] = 1
                press(view, 'discover')
                schedule(poll_setup)
                return
            if state['phase'] == 1:
                if view.session.busy:
                    schedule(poll_setup)
                    return
                check('explicit discovery used one actual isolated x86 worker',
                      state['operations'] == ['voices'] and state['launches'] == 1)
                check('missing SAPI4 is an actionable failed inventory without substitution',
                      'Встановлений рушій SAPI 4 не виконав операцію. Перевірте вибраний голос і його середовище.'
                      in view.status.GetValue() and 'HRESULT 80040154.' in view.status.GetValue()
                      and view.voices.GetCount() == 0
                      and not view.buttons['verify'].IsEnabled())
                check('failed discovery creates no usable local profile',
                      EngineProfileStore(library).snapshot().profiles == ())
                state['phase'] = 2
                press(view, 'discover')
                schedule(poll_setup)
                return
            if state['phase'] == 2:
                if not entered.is_set():
                    schedule(poll_setup)
                    return
                check('second explicit operation entered before the cancellation observation',
                      view.session.busy and state['operations'] == ['voices', 'voices'])
                press(view, 'stop')
                check('Stop reaches the active operation cancellation token',
                      view.session.cancel.is_set() and view.session.stopped())
                press(view, 'close')
                check('Close retains the actual modal until the owned operation settles',
                      view.session.close_requested and not view.session.closed and view.dialog.IsModal())
                state['setup_hwnd'] = int(view.dialog.GetHandle())
                state['phase'] = 3
                release.set()
                schedule(after_setup)
        except Exception:
            fail()

    def after_setup():
        import wx
        if state['closing']:
            return
        try:
            require(monotonic() < deadline, 'Cancelled setup did not release its modal.')
            if native.IsWindow(state['setup_hwnd']) or getattr(state['frame'], 'working', False):
                schedule(after_setup)
                return
            check('cancelled queued discovery never launches a second process', state['launches'] == 1)
            check('failed and cancelled setup leave no engine registration',
                  EngineProfileStore(library).snapshot().profiles == ())
            check('failed and cancelled setup publish no WAV or verification profile',
                  not list(private.rglob('*.wav')) and not list(private.rglob('verification.json')))
            registry = configured_voice_registry(library)
            check('unconfigured SAPI4 remains unavailable after closing setup',
                  not any(getattr(engine, 'engine', None) == 'sapi4' or engine.id == 'sapi4'
                          for engine in registry.engines.values())
                  and state['launches'] == 1)
            state['ready'] = True
            press(state['settings'], 'close')
            wx.CallAfter(state['frame'].Close)
        except Exception:
            fail()

    def settings_init(view, *args, **kwargs):
        original['settings_init'](view, *args, **kwargs)
        state['settings'] = view
        def open_setup():
            try:
                check('actual profile modal starts with no SAPI4 registration',
                      view.dialog.IsModal() and view.store.snapshot().profiles == ())
                check('installed profile SAPI4 action retains its Ukrainian caption and accessible name',
                      view.buttons['sapi4'].GetLabel() == 'Перевірити встановлений SAPI 4... (&4)'
                      and view.buttons['sapi4'].GetName() == 'Перевірити встановлений SAPI 4')
                press(view, 'sapi4')
            except Exception:
                fail()
        import wx
        wx.CallAfter(open_setup)

    def setup_init(view, *args, **kwargs):
        original['setup_init'](view, *args, **kwargs)
        state['setup'] = view
        import wx
        wx.CallAfter(poll_setup)

    def observe():
        import wx
        from carr_library.ui.desktop_app import DesktopFrame
        try:
            require(monotonic() < deadline, 'The installed desktop did not become ready.')
            frames = [value for value in wx.GetTopLevelWindows() if type(value) is DesktopFrame]
            if not frames or not frames[0].IsShownOnScreen() or getattr(frames[0], 'working', False):
                schedule(observe)
                return
            require(len(frames) == 1 and wx.IsMainThread(), 'Use the one owned real desktop on its UI thread.')
            frame = state['frame'] = frames[0]
            check('real installed Ukrainian desktop and current isolated library',
                  frame.ui_language == 'uk' and frame.library.root.resolve() == library
                  and wx.Platform == '__WXMSW__')
            check('default desktop startup does not discover SAPI4',
                  state['launches'] == 0 and not state['operations'])
            # This is the product's installed, registered menu action.
            require(callable(frame.engine_settings_actions), 'Installed local-profile action is missing.')
            frame.engine_settings_actions()
        except Exception:
            fail()

    def enqueue():
        while not watcher_stop.wait(.02):
            wx = sys.modules.get('wx')
            if wx is not None and callable(getattr(wx, 'GetApp', None)) and wx.GetApp() is not None:
                wx.CallAfter(observe)
                return
            if monotonic() >= deadline:
                return

    preferences.preference_file = lambda: settings
    engine_settings.EngineSettingsDialog.__init__ = settings_init
    sapi4_setup.SAPI4SetupDialog.__init__ = setup_init
    sapi4._call, sapi4._run = call, run
    watcher = Thread(target=enqueue, name='installed-sapi4-observer', daemon=True)
    watcher.start()
    try:
        code = entrypoint.main(['--data-dir', str(library), '--ui-language', 'uk'])
    finally:
        release.set()
        watcher_stop.set()
        watcher.join(timeout=1)
        preferences.preference_file = original['preferences']
        engine_settings.EngineSettingsDialog.__init__ = original['settings_init']
        sapi4_setup.SAPI4SetupDialog.__init__ = original['setup_init']
        sapi4._call, sapi4._run = original['call'], original['run']
    require(code == 0 and state['ready'] and not state['errors'],
            '\n'.join(state['errors']) or 'The installed SAPI4 flow did not complete.')
    hashes = qualification.installed_modules(package_root, CHECKOUT, required=(
        'carr_library.__main__', 'carr_library.application', 'carr_library.ui.desktop_app',
        'carr_library.audio.sapi4', 'carr_library.audio.sapi4_worker',
        'carr_library.ui.sapi4_setup', 'carr_library.ui.engine_settings',
        'carr_library.runtime_settings'))
    report.update(installed_modules=len(hashes), source_sha256=hashes)
    report.update(status='PASS', checks=state['checks'], worker_launches=state['launches'],
                  discovery_attempts=len(state['operations']), exit_code=code,
                  cancellation_scope='Stop and modal close after queued entry, before second COM launch')


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--probe-root', type=Path, help=__import__('argparse').SUPPRESS)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', source_commit=args.source_commit,
                  real_voice_synthesis='NOT_RUN', voice_license='NOT_CLEARED',
                  manual_nvda='NOT_RUN', physical_keyboard='NOT_RUN', native_folder_picker='NOT_RUN')
    desktop = helper()
    try:
        require(sys.platform == 'win32', 'This qualification requires a native Windows installation.')
        bundle, digest = desktop.admit(args)
        report['owner_local_manifest_sha256'] = digest
        if args.probe_root is not None:
            child(args, report, desktop)
        else:
            with TemporaryDirectory(prefix='installed-sapi4-ui-') as temporary:
                private = Path(temporary)
                (private / 'local').mkdir()
                (private / 'roaming').mkdir()
                incoming = private / 'result.json'
                log = private / 'native.log'
                environment = dict(os.environ, LOCALAPPDATA=str(private / 'local'),
                                   APPDATA=str(private / 'roaming'))
                command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                           '--bundle', str(bundle), '--source-commit', args.source_commit,
                           '--report', str(incoming), '--probe-root', str(private)]
                with log.open('wb') as stream:
                    result = subprocess.run(command, cwd=CHECKOUT, env=environment,
                        stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, timeout=130)
                if incoming.is_file():
                    require(incoming.stat().st_size <= 1024 * 1024, 'Native UI report exceeds its bound.')
                    report = json.loads(incoming.read_bytes())
                if result.returncode != 0 or report.get('status') != 'PASS':
                    with log.open('rb') as stream:
                        stream.seek(max(0, log.stat().st_size - 16000))
                        report['child_log_tail'] = stream.read().decode('utf-8', 'replace')
                    raise RuntimeError('The installed SAPI4 native setup probe failed.')
    except Exception as error:
        report.update(status='FAIL', error=str(error))
    desktop.write_report(args.report, report)
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
