"""Actual EN/UK profile-list names through the original Windows providers.

This is a source-only, model-free dialog qualification. It calls the production
show_api_connections and the original UIA/MSAA client under the original owned
JobProcess helper. It does not qualify an installed bundle or spoken NVDA.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from hashlib import sha1, sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from time import monotonic
import traceback

PRODUCT = '20694eb4286c04f57822da6e9ff83089eefb4d0d'
TREE = 'ee4a546873484da6c5ca718a83dcfa22ba3d45b3'
PINS = {
    'src/carr_library/ui/api_connections.py': 'b9a640a43930cd631eeaa3d60b3650d01472dd88',
    'src/carr_library/ui/api_connection_labels.py': '6cc85430618b9f677ef9cb48d7bcd26a4ff20179',
    'src/carr_library/ui/studio_dialog_language.py': '7b36b90dd7da4b5cae2bda8e794068ec53f5e066',
    'src/carr_library/providers.py': '61e4569c3f7dd51cedafe1efd1fb0cca9a5cf6ee',
    'src/carr_library/application.py': '7f601b8114b187ed6efba7822c2a66eeae627070',
    'scripts/windows_standard_installer_smoke.py': 'f7ad5d260eb4c30809cbcb536094c13cc7b4c023',
    'tests/ui/probe_catalog_quality_providers.py': 'c8e9390cb991e038442c7d3cd756effdd05c6b1f',
    'tests/ui/native_federated_provider_smoke.py': 'b2385fa2cdb567c10b3847959a8f530df695dbb4',
}
EXPECTED = {
    'en': ('AI and API connections', 'Saved provider accounts',
           'Default: LOCAL ONLY. Profiles do not enable automatic external requests.'),
    'uk': ('Підключення ШІ та API', 'Збережені підключення до постачальників',
           'Типово — лише локальна робота. Профілі не вмикають автоматичні зовнішні запити.'),
}
_PENDING = []


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def write_new(path, value):
    raw = (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + '\n').encode()
    require(len(raw) <= 1024 * 1024, 'The fixed dialog receipt exceeded its bound.')
    with path.open('xb') as stream:
        stream.write(raw)


def source_snapshot(product):
    require(subprocess.check_output(['git', '--no-replace-objects', '-C', str(product),
        'rev-parse', 'HEAD'], text=True, timeout=10).strip() == PRODUCT, 'Wrong product commit.')
    require(subprocess.check_output(['git', '--no-replace-objects', '-C', str(product),
        'rev-parse', 'HEAD^{tree}'], text=True, timeout=10).strip() == TREE, 'Wrong product tree.')
    require(not subprocess.check_output(['git', '--no-replace-objects', '-C', str(product),
        'status', '--porcelain', '--untracked-files=no'], text=True, timeout=10).strip(),
        'Tracked product source is changed.')
    result = {}
    for relative, expected in PINS.items():
        path = product / relative
        require(path.is_file() and not path.is_symlink(), 'A fixed source is not ordinary.')
        raw = path.read_bytes()
        require(0 < len(raw) <= 256 * 1024 and blob(raw) == expected, 'A fixed source differs: ' + relative)
        result[relative] = {'bytes': len(raw), 'sha256': sha256(raw).hexdigest(), 'blob': expected}
    return result


def run(args, report):
    require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode
        and sys.flags.utf8_mode == 1, 'Use Windows Python -I -B -X utf8.')
    require(os.environ.get('GITHUB_ACTIONS') == 'true'
        and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted',
        'Use the disposable hosted Windows runner.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
        'This focused gate qualifies source, not a previously installed application.')
    product = args.product.resolve(strict=True)
    before_source = source_snapshot(product)
    args.output.mkdir(parents=False, exist_ok=False)
    sys.path[:0] = [str(product / 'src'), str(product)]
    import wx
    from carr_library.application import LibraryApp
    from carr_library.providers import ProfileStore, ProviderProfile
    from carr_library.ui import api_connections
    require(Path(api_connections.__file__).resolve(strict=True) ==
            product / 'src/carr_library/ui/api_connections.py', 'Wrong actual dialog origin.')
    owner = load(product / 'scripts/windows_standard_installer_smoke.py', '_profile_label_owner')
    checker = load(product / 'tests/ui/native_federated_provider_smoke.py', '_profile_label_checker')
    client = product / 'tests/ui/probe_catalog_quality_providers.py'

    app = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    library = LibraryApp(args.output / 'library')
    profiles = ProfileStore(library.root / 'api-connections.json')
    profile = ProviderProfile('profile-label-fixture', 'Local profile label fixture',
        'libretranslate-local', 'http://127.0.0.1:18090',
        'hy-mt3-7b-q8_0-llama-cpu-1', ('translation',), local=True)
    profiles.save(profile)
    original = profiles.path.read_bytes()
    frame = wx.Frame(None, title='Owned profile-label qualification')
    frame.library, frame.ui_language = library, args.language
    app.SetTopWindow(frame)
    simulator = wx.UIActionSimulator()
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.restype = user.GetFocus.restype = wintypes.HWND
    user.GetWindow.argtypes, user.GetWindow.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user.GetAncestor.argtypes, user.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClassNameW.restype = ctypes.c_int
    user.IsWindow.argtypes, user.IsWindow.restype = [wintypes.HWND], wintypes.BOOL
    user.GetAsyncKeyState.argtypes, user.GetAsyncKeyState.restype = [ctypes.c_int], ctypes.c_short
    title, list_label, warning = EXPECTED[args.language]
    deadline = monotonic() + 90
    errors, timers, threads = [], [], []
    modal = None
    modal_hwnd = None

    def pump(predicate, until=None):
        until = deadline if until is None else min(deadline, until)
        while monotonic() < until:
            app.Yield()
            require(not errors, 'A prior owned GUI failure remains.')
            if predicate():
                return
            wx.MilliSleep(10)
        raise TimeoutError('The focused native dialog exceeded its original bound.')

    def native_text(hwnd, class_name=False):
        buffer = ctypes.create_unicode_buffer(4096)
        copied = (user.GetClassNameW if class_name else user.GetWindowTextW)(hwnd, buffer, len(buffer))
        require(0 < copied < len(buffer) - 1, 'A native label or class was missing or truncated.')
        return buffer.value

    def owned(hwnd):
        pid = wintypes.DWORD()
        require(user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) and pid.value == os.getpid(),
                'A native control belongs to another process.')
        require(int(user.GetAncestor(hwnd, 2) or 0) == modal_hwnd, 'A control escaped the owned dialog.')

    def key(code):
        require(int(user.GetForegroundWindow() or 0) == modal_hwnd, 'The exact dialog lost foreground.')
        require(not any(user.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)),
                'An external modifier prevents owned key input.')
        primary = None
        try:
            require(simulator.KeyDown(code), 'Windows refused the introduced key-down.')
        except BaseException as error:
            primary = error
        finally:
            try:
                require(simulator.KeyUp(code), 'Windows refused release of the introduced key.')
            except BaseException as error:
                if primary is None:
                    primary = error
                else:
                    primary.add_note('Key release: ' + repr(error)[:1024])
        if primary is not None:
            raise primary
        report['keyboard'].append({'key': code, 'root': modal_hwnd, 'pid': os.getpid()})
        require(len(report['keyboard']) <= 32, 'The fixed keyboard cycle exceeded its bound.')

    def tab_to(target):
        require(target.IsShownOnScreen() and target.IsEnabled(), 'The exact target is not ready.')
        for _ in range(16):
            if wx.Window.FindFocus() is target and int(user.GetFocus() or 0) == int(target.GetHandle()):
                return
            key(wx.WXK_TAB)
            pump(lambda: True)
        raise AssertionError('Native Tab did not reach the actual target.')

    def close_failed():
        if any(thread.is_alive() for thread in threads):
            report['owned_cleanup'] = 'UNCONFIRMED'
            # The outer unchanged JobProcess's 105-second bound owns this
            # process and its provider child. Keep all native/source lifetimes.
            _PENDING.append((frame, modal, activation, app, owner, checker, threads))
            return
        if modal is not None and modal.IsModal():
            modal.EndModal(wx.ID_CANCEL)

    def scenario():
        nonlocal modal, modal_hwnd
        try:
            matches = [window for window in wx.GetTopLevelWindows()
                if isinstance(window, wx.Dialog) and window.GetParent() is frame
                and window.GetTitle() == title and window.IsModal() and window.IsShown()]
            require(len(matches) == 1, 'The exact production profile dialog is absent or ambiguous.')
            modal = matches[0]
            modal_hwnd = int(modal.GetHandle())
            pump(lambda: int(user.GetForegroundWindow() or 0) == modal_hwnd)
            lists = [child for child in modal.GetChildren() if isinstance(child, wx.ListBox)]
            require(len(lists) == 1, 'The production profile list is ambiguous.')
            control = lists[0]
            hwnd = int(control.GetHandle())
            owned(hwnd)
            # Move away once, then reach the list through real Tab traversal.
            key(wx.WXK_TAB)
            pump(lambda: True)
            tab_to(control)
            previous = int(user.GetWindow(hwnd, 3) or 0)  # GW_HWNDPREV: native label lookup.
            owned(previous)
            label_rows = [child for child in modal.GetChildren()
                if isinstance(child, wx.StaticText) and int(child.GetHandle()) == previous]
            warning_rows = [child for child in modal.GetChildren()
                if isinstance(child, wx.StaticText) and child.GetLabel() == warning]
            require(len(label_rows) == len(warning_rows) == 1
                and label_rows[0].IsShownOnScreen() and warning_rows[0].IsShownOnScreen(),
                'The intended label or unchanged warning is not an actual visible StaticText.')
            require(native_text(previous, True).casefold() == 'static'
                and native_text(previous) == list_label, 'The native preceding label differs.')
            report['native_label'] = {'hwnd': previous, 'class': native_text(previous, True),
                'text': native_text(previous), 'warning': warning,
                'warning_hwnd': int(warning_rows[0].GetHandle()), 'list_hwnd': hwnd}
            wanted = [{'control': 'profile_list', 'hwnd': hwnd, 'expected_name': list_label,
                       'expected_uia_role': 50008, 'expected_msaa_role': 33, 'expected_focus': True}]
            provider_errors, done = [], threading.Event()
            log = args.output / 'providers.json'
            def observe():
                try:
                    owner.owned_process([sys.executable, '-I', '-B', '-X', 'utf8',
                        client, '--client', json.dumps(wanted, ensure_ascii=True)],
                        cwd=args.output, log=log, timeout=15)
                except BaseException as error:
                    provider_errors.append(error)
                finally:
                    done.set()
            thread = threading.Thread(target=observe, name='owned-profile-provider-observer')
            threads.append(thread)
            thread.start()
            pump(lambda: done.is_set() and not thread.is_alive(), monotonic() + 20)
            if provider_errors:
                raise provider_errors[0]
            raw = log.read_bytes()
            require(0 < len(raw) <= 1024 * 1024, 'The native provider record exceeded its bound.')
            value = json.loads(raw)
            report['provider_observation'] = value
            report['provider_sha256'] = sha256(raw).hexdigest()
            require(value['client_pid'] != os.getpid() and not value['initialization_errors'],
                    'The original separate native provider did not initialize.')
            checker.validate_rows(wanted, value['rows'])
            report['checks'].append('actual UIA and MSAA expose the exact localized list name and focused role')
            close = modal.FindWindow(wx.ID_CLOSE)
            require(close is not None, 'The original Close button is absent.')
            tab_to(close)
            key(wx.WXK_SPACE)
        except BaseException as error:
            errors.append(error)
            report['error'] = traceback.format_exc()
            print(json.dumps({'native_label_failure': report}, ensure_ascii=True), flush=True)
            close_failed()

    def watchdog():
        if not errors:
            errors.append(TimeoutError('The actual dialog exceeded 90 seconds.'))
        close_failed()

    primary = None
    try:
        frame.Show()
        frame.Raise()
        timers.append(wx.CallLater(150, scenario))
        timers.append(wx.CallLater(90000, watchdog))
        api_connections.show_api_connections(frame)
        if errors:
            raise errors[0]
        require(modal_hwnd is not None, 'The actual dialog was never observed.')
        pump(lambda: not user.IsWindow(modal_hwnd) and frame.IsEnabled())
        require(profiles.path.read_bytes() == original and profiles.profiles() == (profile,),
                'A label observation changed the real saved profile.')
        require(not (library.root / 'api-operations.sqlite').exists(),
                'The label-only workflow created a provider request ledger.')
        require(source_snapshot(product) == before_source, 'The original source changed.')
        report['checks'].extend(['native Close returned and destroyed the actual modal',
            'saved profile and approval ledger remain unchanged'])
        report['source_files'] = before_source
        report['profile_sha256'] = sha256(original).hexdigest()
    except BaseException as error:
        primary = error
    finally:
        for timer in timers:
            timer.Stop()
        if any(thread.is_alive() for thread in threads):
            report['owned_cleanup'] = 'UNCONFIRMED'
            _PENDING.append((frame, modal, activation, app, owner, checker, threads))
        else:
            try:
                frame.Destroy()
                app.Yield()
                report['owned_cleanup'] = 'PASS'
            except BaseException as error:
                report['owned_cleanup'] = 'FAIL'
                if primary is None:
                    primary = error
                else:
                    primary.add_note('Owned frame cleanup: ' + repr(error)[:1024])
            finally:
                del activation
    if primary is not None:
        raise primary
    require(report.get('owned_cleanup') == 'PASS', 'The original child lifetime is not settled.')
    report['status'] = 'PASS'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = {'schema': 'resonance.profile-list-native-label/1', 'status': 'FAIL',
        'source_commit': PRODUCT, 'source_tree': TREE, 'language': args.language,
        'keyboard': [], 'checks': [], 'application_install': 'NOT_RUN', 'model_inference': 'NOT_RUN',
        'nvda': 'NOT_RUN', 'scope': 'PRODUCTION_API_DIALOG_NATIVE_LABEL_ONLY'}
    primary = None
    try:
        run(args, report)
    except BaseException as error:
        primary = error
        report['error'] = traceback.format_exc()
    try:
        write_new(args.output / 'qualification.json', report)
    except BaseException as error:
        if primary is None:
            primary = error
        else:
            primary.add_note('Receipt publication: ' + repr(error)[:1024])
    print(json.dumps(report, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
