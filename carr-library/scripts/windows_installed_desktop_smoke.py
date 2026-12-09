"""Start the real installed Ukrainian desktop, observe its loop, and close it.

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


def voice_setup_menu(frame, wx, bundle, report):
    """Use the real native menu; capture only the final external-window opener.

    This proves command routing and verification of the actual shipped files.
    The separate interactive console/consent/download are deliberately not run
    by a desktop liveness probe, and are not claimed as native setup acceptance.
    """
    from carr_library.ui.keyboard_labels import command_label
    command = 'engines.ukrainian_setup'
    manager = frame.keyboard_commands
    spec = manager.registry.get(command)
    item = manager.bindings[command].item
    launch, requests, languages = wx.LaunchDefaultApplication, [], []

    def observe_launch(path):
        require(Path(path) == bundle / 'SetupUkrainianVoices.cmd',
                'The command attempted to open a different setup.')
        requests.append(path)
        return True

    wx.LaunchDefaultApplication = observe_launch
    try:
        for language, caption, status in (
                ('en', 'Set up Ukrainian voices', 'Opening Ukrainian voice setup.'),
                ('uk', 'Налаштувати українські голоси', 'Відкриваємо налаштування українських голосів.')):
            frame.set_interface_language(language)
            require(item.IsEnabled() and caption in item.GetItemLabelText(),
                    'The native setup menu is missing its current language or availability.')
            require(command_label(language, spec) == caption,
                    'The same setup command is missing from localized command search.')
            before = len(requests)
            event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
            require(frame.GetEventHandler().ProcessEvent(event), 'The native setup menu event was not handled.')
            require(len(requests) == before + 1 and status in frame.status.GetValue(),
                    'The real setup handler did not verify and dispatch the shipped launcher.')
            languages.append(language)
    finally:
        wx.LaunchDefaultApplication = launch
        frame.set_interface_language('uk')
    report['ukrainian_voice_setup'] = dict(status='PASS', native_menu_languages=languages,
        verified_launcher=str(bundle / 'SetupUkrainianVoices.cmd'), native_menu_invocations=len(requests),
        external_window='NOT_RUN', interactive_consent='NOT_RUN', downloads='NOT_RUN', registration='NOT_RUN',
        observation='Only the final OS file opener was captured; product admission and native menu routing ran.')
    report['checks'].extend(['EN/UK native Ukrainian voice setup command',
        'actual shipped setup inventory verified before dispatch', 'localized setup command search'])



def local_model_menu(frame, wx, bundle, report):
    """Dispatch both real native commands; intercept only the final file opener."""
    from carr_library.ui.keyboard_labels import command_label
    commands = (
        ('engines.local_model_setup', 'SetupLocalModel.cmd',
         'Set up local model', 'Налаштувати локальну модель',
         'Opening local model setup.', 'Відкриваємо налаштування локальної моделі.'),
        ('engines.local_model_start', 'StartLocalModel.cmd',
         'Start local model', 'Запустити локальну модель',
         'Opening local model start.', 'Відкриваємо запуск локальної моделі.'),
    )
    manager = frame.keyboard_commands
    allowed = {bundle / row[1] for row in commands}
    launch, requests = wx.LaunchDefaultApplication, []

    def observe_launch(path):
        selected = Path(path).resolve(strict=True)
        require(selected in allowed, 'A model menu command attempted to open a different file.')
        requests.append(selected)
        return True

    wx.LaunchDefaultApplication = observe_launch
    try:
        for language in ('en', 'uk'):
            frame.set_interface_language(language)
            for command, filename, english, ukrainian, en_status, uk_status in commands:
                spec = manager.registry.get(command)
                item = manager.bindings[command].item
                caption, status = ((ukrainian, uk_status) if language == 'uk' else (english, en_status))
                require(item.IsEnabled() and caption in item.GetItemLabelText(),
                        'The native model command is missing its language or availability.')
                require(command_label(language, spec) == caption,
                        'The same model command is missing from localized command search.')
                before = len(requests)
                event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
                require(frame.GetEventHandler().ProcessEvent(event),
                        'The native model menu event was not handled.')
                require(len(requests) == before + 1 and requests[-1] == bundle / filename,
                        'The real model handler did not dispatch its fixed shipped launcher.')
                require(status in frame.status.GetValue(),
                        'The model command did not explain its separate confirmation step.')
    finally:
        wx.LaunchDefaultApplication = launch
        frame.set_interface_language('uk')
    report['local_model_commands'] = dict(status='PASS', native_menu_languages=['en', 'uk'],
        native_menu_invocations=len(requests), launchers=[row[1] for row in commands],
        external_window='NOT_RUN', interactive_consent='NOT_RUN', downloads='NOT_RUN',
        provider_registration='NOT_RUN', server_start='NOT_RUN', model_inference='NOT_RUN',
        observation='Only the final OS file opener was captured; actual installed admission and native menu routing ran.')
    report['checks'].extend(['EN/UK native local model setup and start commands',
        'complete shipped model helper inventory verified before dispatch',
        'localized local model command search'])


def local_translator_menu(frame, wx, bundle, report):
    """Dispatch both real native commands; intercept only the final file opener."""
    from carr_library.ui.keyboard_labels import command_label
    commands = (
        ('engines.local_translator_setup', 'SetupLocalTranslator.cmd',
         'Set up local translator', 'Налаштувати локальний перекладач',
         'Opening local translator setup.', 'Відкриваємо налаштування локального перекладача.'),
        ('engines.local_translator_start', 'StartLocalTranslator.cmd',
         'Start local translator', 'Запустити локальний перекладач',
         'Opening local translator start.', 'Відкриваємо запуск локального перекладача.'),
    )
    manager = frame.keyboard_commands
    allowed = {bundle / row[1] for row in commands}
    launch, requests = wx.LaunchDefaultApplication, []

    def observe_launch(path):
        selected = Path(path).resolve(strict=True)
        require(selected in allowed, 'A translator menu command attempted to open a different file.')
        requests.append(selected)
        return True

    wx.LaunchDefaultApplication = observe_launch
    try:
        for language in ('en', 'uk'):
            frame.set_interface_language(language)
            for command, filename, english, ukrainian, en_status, uk_status in commands:
                spec = manager.registry.get(command)
                item = manager.bindings[command].item
                caption, status = ((ukrainian, uk_status) if language == 'uk' else (english, en_status))
                require(item.IsEnabled() and caption in item.GetItemLabelText(),
                        'The native translator command is missing its language or availability.')
                require(command_label(language, spec) == caption,
                        'The same translator command is missing from localized command search.')
                before = len(requests)
                event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
                require(frame.GetEventHandler().ProcessEvent(event),
                        'The native translator menu event was not handled.')
                require(len(requests) == before + 1 and requests[-1] == bundle / filename,
                        'The real translator handler did not dispatch its fixed shipped launcher.')
                require(status in frame.status.GetValue(),
                        'The translator command did not explain its separate confirmation step.')
    finally:
        wx.LaunchDefaultApplication = launch
        frame.set_interface_language('uk')
    report['local_translator_commands'] = dict(status='PASS', native_menu_languages=['en', 'uk'],
        native_menu_invocations=len(requests), launchers=[row[1] for row in commands],
        external_window='NOT_RUN', interactive_consent='NOT_RUN', downloads='NOT_RUN',
        provider_registration='NOT_RUN', server_start='NOT_RUN', model_inference='NOT_RUN',
        observation='Only the final OS file opener was captured; actual installed admission and native menu routing ran.')
    report['checks'].extend(['EN/UK native local translator setup and start commands',
        'complete shipped translator helper inventory verified before dispatch',
        'localized local translator command search'])


def local_audio_menu(frame, wx, bundle, report):
    """Observe fixed audio setup routing without accepting an external download."""
    from carr_library.ui.keyboard_labels import command_label
    command = 'engines.local_audio_setup'
    manager = frame.keyboard_commands
    spec, item = manager.registry.get(command), manager.bindings[command].item
    launch, requests = wx.LaunchDefaultApplication, []

    def observe_launch(path):
        require(Path(path) == bundle / 'SetupLocalAudio.cmd',
                'The audio command attempted to open a different setup.')
        requests.append(path)
        return True

    wx.LaunchDefaultApplication = observe_launch
    try:
        for language, caption, status in (
                ('en', 'Set up local audio', 'Opening local audio setup.'),
                ('uk', 'Налаштувати локальне аудіо', 'Відкриваємо налаштування локального аудіо.')):
            frame.set_interface_language(language)
            require(item.IsEnabled() and caption in item.GetItemLabelText(),
                    'The native audio setup command is missing its language or availability.')
            require(command_label(language, spec) == caption,
                    'The audio setup command is missing from localized command search.')
            before = len(requests)
            event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
            require(frame.GetEventHandler().ProcessEvent(event), 'The native audio menu event was not handled.')
            require(len(requests) == before + 1 and status in frame.status.GetValue(),
                    'The audio handler did not verify and dispatch the fixed shipped setup.')
    finally:
        wx.LaunchDefaultApplication = launch
        frame.set_interface_language('uk')
    report['local_audio_setup'] = dict(status='PASS', native_menu_languages=['en', 'uk'],
        verified_launcher=str(bundle / 'SetupLocalAudio.cmd'), native_menu_invocations=len(requests),
        external_window='NOT_RUN', interactive_consent='NOT_RUN', downloads='NOT_RUN',
        runtime_selection='NOT_RUN', native_audio='NOT_RUN',
        observation='Only the final OS file opener was captured; actual installed admission and native menu routing ran.')
    report['checks'].extend(['EN/UK native local audio setup command',
        'complete shipped audio setup inventory verified before dispatch',
        'localized local audio command search'])


def cpu_voice_menu(frame, wx, bundle, report):
    """Use native EN/UK commands and installed admission, without accepting setup."""
    from carr_library.ui.keyboard_labels import command_label
    command = 'engines.cpu_voice_setup'
    manager = frame.keyboard_commands
    spec, item = manager.registry.get(command), manager.bindings[command].item
    launch, requests = wx.LaunchDefaultApplication, []

    def observe_launch(path):
        require(Path(path) == bundle / 'SetupCpuVoice.cmd',
                'The CPU voice command attempted to open a different setup.')
        requests.append(path)
        return True

    wx.LaunchDefaultApplication = observe_launch
    try:
        for language, caption, status in (
                ('en', 'Set up CPU voice cloning', 'Opening CPU voice setup.'),
                ('uk', 'Налаштувати клонування голосу на CPU',
                 'Відкриваємо налаштування клонування голосу на CPU.')):
            frame.set_interface_language(language)
            require(item.IsEnabled() and caption in item.GetItemLabelText(),
                    'The CPU voice command is missing its language or availability.')
            require(command_label(language, spec) == caption,
                    'The CPU voice command is missing from localized command search.')
            before = len(requests)
            event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
            require(frame.GetEventHandler().ProcessEvent(event),
                    'The native CPU voice menu event was not handled.')
            require(len(requests) == before + 1 and status in frame.status.GetValue(),
                    'The CPU voice handler did not verify and dispatch its fixed setup.')
    finally:
        wx.LaunchDefaultApplication = launch
        frame.set_interface_language('uk')
    report['cpu_voice_setup'] = dict(status='PASS', native_menu_languages=['en', 'uk'],
        verified_launcher=str(bundle / 'SetupCpuVoice.cmd'), native_menu_invocations=len(requests),
        external_window='NOT_RUN', interactive_consent='NOT_RUN', package_preparation='NOT_RUN',
        voice_registration='NOT_RUN', model_inference='NOT_RUN',
        observation='Only the final OS file opener was captured; installed admission and native menu routing ran.')
    report['checks'].extend(['EN/UK native CPU voice setup command',
        'complete shipped CPU voice setup inventory verified before dispatch',
        'localized CPU voice command search'])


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
    data, settings = private / 'library', private / 'preferences/settings.json'
    # Only the location provider changes; the real preference reader/writer and
    # application entrypoint remain intact. Do not touch the user's settings.
    original_preference_file = preferences.preference_file
    preferences.preference_file = lambda: settings
    stop = threading.Event()
    state = {'frame': None, 'shown': False, 'destroyed': False, 'errors': []}
    native = ctypes.WinDLL('user32', use_last_error=True)
    native.IsWindow.argtypes = [wintypes.HWND]
    native.IsWindow.restype = wintypes.BOOL
    native.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    native.GetWindowThreadProcessId.restype = wintypes.DWORD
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
            require(frame.GetTitle() == 'Резонанс' and frame.ui_language == 'uk',
                    'The real entrypoint did not select the Ukrainian desktop.')
            require(frame.library.root.resolve() == data and (data / 'library.sqlite').is_file(),
                    'The desktop did not open its isolated real library.')
            require(frame.menu_bar.GetMenuCount() >= 4 and any(
                'Бібліотека' in frame.menu_bar.GetMenuLabel(i)
                for i in range(frame.menu_bar.GetMenuCount())), 'The Ukrainian main menu is missing.')
            require(frame.status.IsShownOnScreen() and bool(frame.status.GetValue()),
                    'The main desktop status control is not ready.')
            window.update(id=frame.GetId(), hwnd=int(frame.GetHandle()))
            owner = wintypes.DWORD()
            native.GetWindowThreadProcessId(window['hwnd'], ctypes.byref(owner))
            window.update(owner_pid=owner.value, live_before_close=bool(native.IsWindow(window['hwnd'])))
            require(window['hwnd'] and window['live_before_close'] and owner.value == os.getpid(),
                    'The visible desktop must own a live native window in this child process.')
            voice_setup_menu(frame, wx, args.bundle.resolve(strict=True), report)
            local_model_menu(frame, wx, args.bundle.resolve(strict=True), report)
            local_translator_menu(frame, wx, args.bundle.resolve(strict=True), report)
            local_audio_menu(frame, wx, args.bundle.resolve(strict=True), report)
            cpu_voice_menu(frame, wx, args.bundle.resolve(strict=True), report)
            installed_origins(root, report)
            state['shown'] = True
            report['checks'].extend(['real installed main entrypoint', 'actual wxMSW event loop',
                'visible Ukrainian DesktopFrame and menus', 'isolated SQLite data and preferences',
                'exact installed module origins and candidate bytes'])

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
        code = entrypoint.main(['--data-dir', str(data), '--ui-language', 'uk'])
    finally:
        stop.set()
        watcher.join(timeout=1)
        preferences.preference_file = original_preference_file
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
        report.update(manifest_sha256=manifest_digest, interpreter=str(Path(sys.executable).resolve()))
        if args.probe_root is not None:
            child(args, report)
        else:
            with TemporaryDirectory(prefix='res10 installed desktop ') as temporary:
                private = Path(temporary)
                child_report, log = private / 'result.json', private / 'native.log'
                environment = dict(os.environ, LOCALAPPDATA=str(private / 'local'),
                                   APPDATA=str(private / 'roaming'))
                (private / 'local').mkdir()
                (private / 'roaming').mkdir()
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
    except Exception as error:
        report.update(status='FAIL', error=str(error))
    write_report(args.report, report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
