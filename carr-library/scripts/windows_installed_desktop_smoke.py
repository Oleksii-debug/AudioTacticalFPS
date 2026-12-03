"""Observe installed model selection, native language choice, and ordinary reopen.

Run with the bundled installed Python -I -B. No wx application or DesktopFrame
is replaced. A thread only queues an observer with wx.CallAfter; all window
operations run in the actual application loop. Preferences and data are private
to this probe. The parent bounds the owned child process to 90 seconds.
"""
import argparse
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[1]
TIMEOUT = 90


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_script(name):
    spec = importlib.util.spec_from_file_location(
        '_desktop_probe_' + Path(name).stem, CHECKOUT / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def admit(args):
    require(re.fullmatch(r'[0-9a-f]{40}', args.source_commit), 'Use an exact source commit.')
    bundle = args.bundle.resolve(strict=True)
    require(Path(sys.executable).resolve(strict=True) ==
            (bundle / '.venv/Scripts/python.exe').resolve(strict=True),
            'Use the installed interpreter from this bundle.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Run the probe with -I -B.')
    require((bundle / '.venv/.installation-complete').is_file(),
            'The bundle installation is incomplete.')
    actual = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                     cwd=CHECKOUT, text=True, timeout=10).strip()
    require(actual == args.source_commit, 'The source checkout differs from the selected commit.')
    verifier = load_script('packaging/install_windows.py')
    raw = verifier._read_metadata(bundle, bundle / 'bundle-manifest.json', verifier.MAX_MANIFEST)
    manifest = verifier._manifest(bundle, raw)
    require(manifest.get('source_commit') == actual, 'The bundle belongs to another source commit.')
    return bundle, sha256(raw).hexdigest()


def installed_origins(root, report):
    hashes = {}
    expected_root = CHECKOUT / 'src/carr_library'
    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        relative = Path(*name.split('.')[1:])
        filename = getattr(module, '__file__', None)
        if filename is None:
            require(list(map(lambda p: Path(p).resolve(), module.__path__)) == [root / relative],
                    'Namespace package is outside the installed wheel: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        actual = Path(filename).resolve(strict=True)
        require(actual == root / relative, 'Module is outside the installed wheel: ' + name)
        expected = expected_root / relative
        digest = sha256(actual.read_bytes()).hexdigest()
        require(digest == sha256(expected.read_bytes()).hexdigest(),
                'Installed module differs from the candidate: ' + name)
        hashes[name] = digest
    for name in ('carr_library', 'carr_library.__main__', 'carr_library.application',
                 'carr_library.ui.desktop_app', 'carr_library.ui.workspace_shell'):
        require(name in hashes, 'Required installed module was not executed: ' + name)
    report['installed_modules'] = len(hashes)
    report['source_sha256'] = hashes


def selected_model(frame, bundle, report):
    """Require inference from the exact ranker delivered to the visible frame."""
    manifest = bundle / 'models/minilm-manifest.json'
    ranker = frame.library.semantic_ranker
    if not manifest.is_file():
        require(ranker is None, 'A model-free bundle unexpectedly selected a semantic runtime.')
        report['semantic_inference'] = 'NOT_INCLUDED'
        return
    from carr_library.semantic import OfflineSemanticRanker
    require(isinstance(ranker, OfflineSemanticRanker),
            'The visible desktop fell back instead of selecting its bundled semantic model.')
    require(ranker.directory == (bundle / 'models/minilm').resolve(strict=True),
            'The desktop selected a semantic model from another directory.')
    require(not frame.library.semantic_notice, 'The desktop reported a model or location fallback.')
    texts = ('Railway transport connected industrial cities.',
             'Залізниця з’єднувала промислові міста.',
             'Botanists studied flowers in a garden.',
             'У саду ботаніки досліджували квіти.')
    keys = tuple(('first-run', f'fixture-{index}', 'source', 'page') for index in range(4))
    ranked = ranker('How did trains link manufacturing towns?', tuple(zip(keys, texts)))
    require(set(ranked[:2]) == set(keys[:2]),
            'The desktop-selected actual MiniLM did not rank the multilingual fixture correctly.')
    report.update(semantic_inference='PASS', model_directory=str(ranker.directory),
                  model_manifest_sha256=sha256(manifest.read_bytes()).hexdigest())
    report['checks'].append('actual inference through the visible desktop-selected bundled MiniLM')


def child(args, report):
    import ctypes
    from ctypes import wintypes
    import carr_library
    from carr_library import __main__ as entrypoint
    from carr_library import preferences
    origin = load_script('scripts/windows_automatic_ocr_smoke.py')
    root = origin._installed_package_root(
        importlib.metadata.distributions(), carr_library.__file__, CHECKOUT)
    private = args.probe_root.resolve(strict=True)
    from platformdirs import user_data_path
    data = user_data_path('Universal Research Library', appauthor=False, roaming=False).resolve()
    settings = preferences.preference_file().resolve()
    require(data.is_relative_to(private) and settings.is_relative_to(private),
            'Platform directory overrides did not isolate the real data and preferences.')
    require(not settings.exists(), 'First-run acceptance requires an empty private preference profile.')
    stop = threading.Event()
    state = {'frame': None, 'shown': False, 'destroyed': False, 'errors': []}
    native = ctypes.WinDLL('user32', use_last_error=True)
    native.IsWindow.argtypes = [wintypes.HWND]
    native.IsWindow.restype = wintypes.BOOL
    native.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    native.GetWindowThreadProcessId.restype = wintypes.DWORD
    native.GetForegroundWindow.restype = wintypes.HWND
    native.SetForegroundWindow.argtypes = [wintypes.HWND]
    native.SetForegroundWindow.restype = wintypes.BOOL
    window = report['window'] = dict(close_requested=False, destroy_event_id=None,
                                    observed_destroy_ids=[])
    deadline = monotonic() + 60

    def observe():
        import wx
        from carr_library.ui.desktop_app import DesktopFrame
        try:
            require(monotonic() < deadline, 'The native desktop did not become ready in time.')
            frames = [w for w in wx.GetTopLevelWindows() if type(w) is DesktopFrame]
            if not frames or not frames[0].IsShownOnScreen():
                wx.CallLater(50, observe)
                return
            require(len(frames) == 1, 'Expected one owned desktop window.')
            frame = state['frame'] = frames[0]
            require(wx.Platform == '__WXMSW__' and wx.IsMainThread(),
                    'The observer must run in the native Windows application loop.')
            require(frame.GetTitle() == 'Resonance' and frame.ui_language == 'en',
                    'The real entrypoint did not honor the initial default language.')
            require(frame.library.root.resolve() == data and (data / 'library.sqlite').is_file(),
                    'The desktop did not open its isolated real library.')
            require(frame.menu_bar.GetMenuCount() >= 4 and any(
                'Library' in frame.menu_bar.GetMenuLabel(i)
                for i in range(frame.menu_bar.GetMenuCount())), 'The initial main menu is missing.')
            require(frame.status.IsShownOnScreen() and bool(frame.status.GetValue()),
                    'The main desktop status control is not ready.')
            window.update(id=frame.GetId(), hwnd=int(frame.GetHandle()))
            owner = wintypes.DWORD()
            native.GetWindowThreadProcessId(window['hwnd'], ctypes.byref(owner))
            window.update(owner_pid=owner.value, live_before_close=bool(native.IsWindow(window['hwnd'])))
            require(window['hwnd'] and window['live_before_close'] and owner.value == os.getpid(),
                    'The visible desktop must own a live native window in this child process.')
            selected_model(frame, args.bundle, report)
            installed_origins(root, report)
            state['shown'] = True
            report['checks'].extend(['real installed main entrypoint', 'actual wxMSW event loop',
                'visible initial-language DesktopFrame and menus', 'isolated SQLite data and preferences',
                'exact installed module origins and candidate bytes'])

            def choose_ukrainian():
                dialog = next((w for w in wx.GetTopLevelWindows()
                               if isinstance(w, wx.SingleChoiceDialog) and w.IsModal()
                               and w.GetTitle() == 'Interface language'), None)
                try:
                    require(monotonic() < deadline, 'The native language chooser did not settle.')
                    if dialog is None:
                        wx.CallLater(50, choose_ukrainian)
                        return
                    def descendants(control):
                        for item in control.GetChildren():
                            yield item
                            yield from descendants(item)
                    choices = [item for item in descendants(dialog) if isinstance(item, wx.ListBox)
                               and tuple(item.GetStrings()) == ('English', 'Українська')]
                    require(len(choices) == 1, 'The real native language choice is absent or ambiguous.')
                    choice = choices[0]
                    dialog.Raise()
                    native.SetForegroundWindow(dialog.GetHandle())
                    choice.SetFocus()
                    simulator = wx.UIActionSimulator()

                    def own_input():
                        foreground = native.GetForegroundWindow()
                        pid = wintypes.DWORD()
                        native.GetWindowThreadProcessId(foreground, ctypes.byref(pid))
                        focus = wx.Window.FindFocus()
                        require(pid.value == os.getpid() and focus is not None
                                and focus.GetHandle() == choice.GetHandle(),
                                'Refusing to send acceptance keys outside the owned native choice.')

                    own_input()
                    require(simulator.Char(wx.WXK_END), 'Native language-selection input failed.')

                    def accept_selection():
                        try:
                            own_input()
                            if choice.GetSelection() != 1 and monotonic() < deadline:
                                wx.CallLater(50, accept_selection)
                                return
                            require(choice.GetSelection() == 1, 'Native keyboard input did not select Ukrainian.')
                            require(simulator.Char(wx.WXK_RETURN), 'Native language-acceptance input failed.')
                        except Exception:
                            state['errors'].append(traceback.format_exc())
                            dialog.EndModal(wx.ID_CANCEL)
                    wx.CallLater(100, accept_selection)
                except Exception:
                    state['errors'].append(traceback.format_exc())
                    if dialog is not None:
                        dialog.EndModal(wx.ID_CANCEL)
                    else:
                        frame.Close()

            wx.CallLater(50, choose_ukrainian)
            frame.choose_interface_language()
            require(not state['errors'], '\n'.join(state['errors']))
            require(frame.ui_language == 'uk' and frame.GetTitle() == 'Резонанс',
                    'The native accepted language did not reach the visible desktop.')
            require(preferences.selected_interface_language() == 'uk',
                    'The native language choice was not persisted by the real entrypoint callback.')
            require(any('Бібліотека' in frame.menu_bar.GetMenuLabel(i)
                        for i in range(frame.menu_bar.GetMenuCount())), 'The Ukrainian main menu is missing.')
            report.update(saved_language='uk', settings_path=str(settings),
                          settings_sha256=sha256(settings.read_bytes()).hexdigest())
            report['checks'].extend(['native keyboard choice updates visible Ukrainian menus',
                                     'real preference writer persists the accepted language'])

            def destroyed(event):
                # wx emits this from the base destructor, after derived class
                # teardown; the event's Python wrapper need not be `frame`.
                # WindowDestroyEvent's raw event ID is not the window ID.
                destroyed_window = event.GetWindow()
                destroyed_id = destroyed_window.GetId() if destroyed_window is not None else None
                if len(window['observed_destroy_ids']) < 32:
                    window['observed_destroy_ids'].append(destroyed_id)
                if destroyed_id == window['id']:
                    state['destroyed'] = True
                    window['destroy_event_id'] = destroyed_id
                event.Skip()

            frame.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
            def close_owned():
                window['close_requested'] = True
                frame.Close()

            # Ordinary Close executes the product's save/worker shutdown path.
            # Never destroy or enumerate other applications' windows.
            wx.CallAfter(close_owned)
        except Exception:
            state['errors'].append(traceback.format_exc())
            if state['frame'] is not None:
                state['frame'].Close()
            wx.GetApp().ExitMainLoop()

    def enqueue_observer():
        while not stop.wait(0.02):
            wx = sys.modules.get('wx')
            if wx is not None and callable(getattr(wx, 'GetApp', None)) and wx.GetApp() is not None:
                # CallAfter is the thread-safe boundary; the real entrypoint
                # imports wx, constructs wx.App and runs MainLoop itself.
                wx.CallAfter(observe)
                return
            if monotonic() >= deadline:
                return

    watcher = threading.Thread(target=enqueue_observer, name='desktop-smoke-observer', daemon=True)
    watcher.start()
    try:
        launcher = load_script('packaging/native-launcher/probe_installed_windows.py')
        # These are the same fixed application arguments admitted from the
        # native process in the ordinary EXE observation. Neither launch forces
        # a UI language or replaces the application's model/preference readers.
        code = entrypoint.main(launcher.expected_arguments(args.bundle)[7:])
    finally:
        stop.set()
        watcher.join(timeout=1)
    window.update(main_return_code=code, shown=state['shown'], destroy_event_seen=state['destroyed'],
                  live_after_main=bool(native.IsWindow(window.get('hwnd', 0))),
                  remaining_top_level_windows=len(sys.modules['wx'].GetTopLevelWindows()))
    require(code == 0, 'The actual application entrypoint returned a failure.')
    require(not state['errors'], '\n'.join(state['errors']))
    require(state['shown'] and window['close_requested'], 'The owned desktop did not show and close normally.')
    require(not window['live_after_main'], 'The owned native desktop window was not destroyed.')
    require(not window['remaining_top_level_windows'], 'The owned process retained a desktop window.')
    with sqlite3.connect(data / 'library.sqlite') as db:
        require(db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok', 'Library integrity failed.')
    report['checks'].extend(['ordinary owned window shutdown', 'main returned zero', 'SQLite integrity'])
    report['status'] = 'PASS'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--probe-root', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', source_commit=args.source_commit, checks=[], nvda='NOT_RUN',
                  native_file_picker='NOT_RUN', physical_devices='NOT_RUN')
    if sys.platform != 'win32':
        report.update(status='NOT_RUN', reason='A native Windows installation is required.')
        write_report(args.report, report)
        print(json.dumps(report), flush=True)
        return 77
    try:
        bundle, manifest_digest = admit(args)
        args.bundle = bundle
        report.update(manifest_sha256=manifest_digest, interpreter=str(Path(sys.executable).resolve()))
        if args.probe_root is not None:
            child(args, report)
        else:
            with TemporaryDirectory(prefix='res10 installed desktop ') as temporary:
                private = Path(temporary).resolve(strict=True)
                child_report, log = private / 'result.json', private / 'native.log'
                launcher = load_script('packaging/native-launcher/probe_installed_windows.py')
                environment = launcher.profile_environment(private)
                command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                           '--bundle', str(bundle), '--source-commit', args.source_commit,
                           '--report', str(child_report), '--probe-root', str(private)]
                with log.open('wb') as stream:
                    result = subprocess.run(command, cwd=CHECKOUT, env=environment,
                                            stdin=subprocess.DEVNULL, stdout=stream,
                                            stderr=subprocess.STDOUT, timeout=TIMEOUT)
                if child_report.is_file():
                    report = json.loads(child_report.read_bytes())
                if result.returncode != 0 or report.get('status') != 'PASS':
                    with log.open('rb') as stream:
                        stream.seek(max(0, log.stat().st_size - 16000))
                        report['child_log_tail'] = stream.read().decode('utf-8', 'replace')
                    raise RuntimeError('The installed desktop child did not pass.')
                settings = Path(report['settings_path'])
                require(settings.resolve().is_relative_to(private),
                        'The accepted language belongs to an external preference profile.')
                require(sha256(settings.read_bytes()).hexdigest() == report['settings_sha256'],
                        'The accepted language changed before ordinary restart.')
                manifest = json.loads((bundle / 'bundle-manifest.json').read_bytes())
                if manifest.get('bundled_launcher'):
                    ordinary = launcher.observe_ordinary_launch(bundle, language='uk',
                        environment=environment, log=args.report.with_suffix('.ordinary-launch.txt'))
                    require(sha256(settings.read_bytes()).hexdigest() == report['settings_sha256'],
                            'Ordinary launch changed the saved language preference.')
                    report['ordinary_launch'] = ordinary
                    report['checks'].extend(['shipped EXE opens with no arguments',
                        'owned Python child receives bundled model paths',
                        'saved Ukrainian title and native menus survive ordinary EXE restart'])
                else:
                    report['ordinary_launch'] = {'status': 'NOT_INCLUDED'}
    except Exception as error:
        report.update(status='FAIL', error=str(error))
    write_report(args.report, report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
