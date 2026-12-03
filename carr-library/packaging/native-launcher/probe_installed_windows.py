"""Explicit acceptance against an already offline-installed private Windows bundle.

Never install, repair, delete, or replace an environment. This checks the actual
installed Python application through the exact native launcher. Its ordinary-launch
check observes real windows and the owned Python child's arguments, without NVDA.
"""
import argparse
from contextlib import ExitStack
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time


def profile_environment(private):
    """Use platformdirs' supported Windows overrides in every owned process."""
    private = Path(private).resolve(strict=True)
    local, roaming = private / 'local', private / 'roaming'
    local.mkdir(exist_ok=True)
    roaming.mkdir(exist_ok=True)
    return dict(os.environ, LOCALAPPDATA=str(local), APPDATA=str(roaming),
                WIN_PD_OVERRIDE_LOCAL_APPDATA=str(local),
                WIN_PD_OVERRIDE_APPDATA=str(roaming))


def expected_arguments(bundle):
    arguments = [str(bundle / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
                 '-m', 'carr_library']
    if (bundle / 'models/minilm-manifest.json').is_file():
        arguments += ['--model-dir', str(bundle / 'models/minilm'), '--model-manifest',
                      str(bundle / 'models/minilm-manifest.json')]
    return arguments


def validate_arguments(arguments, bundle, *, runtime=False):
    expected = expected_arguments(bundle)
    if runtime:
        # CPython 3.11's Windows venv redirector starts the base interpreter
        # with its own executable name and the remaining arguments unchanged.
        expected[0] = str(bundle / 'runtime/python.exe')
    if arguments != expected:
        raise RuntimeError('The ordinary native launcher used unexpected application arguments: '
                           + repr(arguments))


def validate_child(row, arguments, bundle, parent_pid, *, runtime=False):
    """Admit an observed direct child or its exact bundled venv target."""
    executable = bundle / ('runtime/python.exe' if runtime else '.venv/Scripts/python.exe')
    if (not isinstance(row, dict) or type(row.get('ProcessId')) is not int
            or not 0 < row['ProcessId'] <= 0xffffffff
            or row.get('ParentProcessId') != parent_pid
            or not isinstance(row.get('ExecutablePath'), str)
            or Path(row['ExecutablePath']).resolve() != executable.resolve()):
        raise RuntimeError('The native launch child belongs to another process chain or interpreter.')
    validate_arguments(arguments, bundle, runtime=runtime)
    return dict(pid=row['ProcessId'], parent_pid=parent_pid,
                executable=row['ExecutablePath'], arguments=arguments)


def query_python_children(powershell, parent_pid, *, deadline, log):
    """Observe one inventory within the caller's unchanged launch deadline."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return []
    command = ("$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
        f"@(Get-CimInstance Win32_Process -Filter \"ParentProcessId = {parent_pid} AND Name = 'python.exe'\" | "
        "Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine) | ConvertTo-Json -Compress")
    timeout = min(10, remaining)
    try:
        raw = subprocess.check_output([str(powershell), '-NoProfile', '-NonInteractive',
                                       '-Command', command], timeout=timeout)
    except subprocess.TimeoutExpired:
        # check_output kills and reaps this query process. No identity was
        # observed; the ordinary-launch loop may retry only before its deadline.
        log.write((json.dumps({'event': 'ordinary-process-query-timeout',
                               'parent_pid': parent_pid, 'timeout_seconds': timeout})
                   + '\n').encode('utf-8'))
        log.flush()
        return []
    if len(raw) > 65536:
        raise RuntimeError('The native child observation exceeds its fixed bound.')
    rows = json.loads(raw.decode('utf-8-sig')) if raw.strip() else []
    rows = [] if rows is None else rows if isinstance(rows, list) else [rows]
    if len(rows) > 1:
        raise RuntimeError('The native launcher has an unexpected child inventory.')
    return rows


def observe_ordinary_launch(bundle, *, language, environment, log):
    """Open the shipped EXE without switches and close only its own live window."""
    if os.name != 'nt' or language not in ('en', 'uk'):
        raise RuntimeError('Ordinary-launch observation requires native Windows and a known UI language.')
    import ctypes
    from ctypes import wintypes
    from carr_library.audio.windows_job import JobProcess
    from carr_library.audio.capture_types import AudioCleanupPending

    # Keep the existing private-Job cleanup through uncertain shutdown.
    source = Path(__file__).resolve().parents[2] / 'scripts/windows_standard_installer_smoke.py'
    spec = importlib.util.spec_from_file_location('_ordinary_launch_cleanup', source)
    cleanup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cleanup)
    user = ctypes.WinDLL('user32', use_last_error=True)
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user.EnumWindows.restype = wintypes.BOOL
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.IsWindowVisible.restype = wintypes.BOOL
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.GetMenu.argtypes = [wintypes.HWND]
    user.GetMenu.restype = wintypes.HMENU
    user.GetMenuItemCount.argtypes = [wintypes.HMENU]
    user.GetMenuItemCount.restype = ctypes.c_int
    user.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR,
                                    ctypes.c_int, wintypes.UINT]
    user.GetMenuStringW.restype = ctypes.c_int
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW.restype = wintypes.BOOL
    shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    kernel.IsProcessInJob.restype = wintypes.BOOL
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    title = 'Резонанс' if language == 'uk' else 'Resonance'
    library_label = 'Бібліотека' if language == 'uk' else 'Library'
    deadline = time.monotonic() + 75
    child_identity, runtime_identity, window = None, None, None

    def close_handle(handle):
        if not kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())

    with Path(log).open('xb') as stream, ExitStack() as retained:
        try:
            process = JobProcess([str(bundle / 'ResearchLibrary.exe')], cwd=bundle,
                                 env=environment, stdin_pipe=False, stdout=stream, stderr=stream)
        except AudioCleanupPending as error:
            cleanup.wait_cleanup_owner(error.cleanup_owner)
            raise
        process_handles = {}

        def live_member(handle):
            belongs = wintypes.BOOL()
            if not kernel.IsProcessInJob(handle, process._job, ctypes.byref(belongs)):
                raise ctypes.WinError(ctypes.get_last_error())
            if not belongs.value or kernel.WaitForSingleObject(handle, 0) != 0x102:
                raise RuntimeError('The observed desktop process is not a live member of this private Job.')

        def capture(row, parent_pid, *, runtime=False):
            argc = ctypes.c_int()
            argv = shell.CommandLineToArgvW(row['CommandLine'], ctypes.byref(argc))
            if not argv:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                if not 7 <= argc.value <= 32:
                    raise RuntimeError('The native child arguments exceed their fixed bounds.')
                arguments = [argv[index] for index in range(argc.value)]
            finally:
                kernel.LocalFree(argv)
            identity = validate_child(row, arguments, bundle, parent_pid, runtime=runtime)
            # Retain exact process objects through Close; a recycled PID cannot
            # redirect either observation or input to another application.
            handle = kernel.OpenProcess(0x00101000, False, identity['pid'])
            if not handle:
                raise ctypes.WinError(ctypes.get_last_error())
            retained.callback(close_handle, handle)
            live_member(handle)
            name, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
            if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            if Path(name.value).resolve() != Path(identity['executable']).resolve():
                raise RuntimeError('The retained process differs from the observed bundled interpreter.')
            process_handles[identity['pid']] = handle
            identity['private_job_member'] = True
            return identity

        try:
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError('The ordinary native launcher exited before its desktop was observed.')
                if child_identity is None:
                    rows = query_python_children(powershell, process.pid, deadline=deadline, log=stream)
                    if rows:
                        child_identity = capture(rows[0], process.pid)
                if child_identity is not None:
                    if runtime_identity is None:
                        rows = query_python_children(powershell, child_identity['pid'],
                                                     deadline=deadline, log=stream)
                        if rows:
                            runtime_identity = capture(rows[0], child_identity['pid'], runtime=True)
                    observed = []

                    @callback_type
                    def inspect(handle, _):
                        pid = wintypes.DWORD()
                        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                        if pid.value not in process_handles or not user.IsWindowVisible(handle):
                            return True
                        text = ctypes.create_unicode_buffer(1024)
                        user.GetWindowTextW(handle, text, len(text))
                        if text.value != title:
                            return True
                        menu = user.GetMenu(handle)
                        count = user.GetMenuItemCount(menu) if menu else -1
                        if not 4 <= count <= 32:
                            return True
                        labels = []
                        for index in range(count):
                            label = ctypes.create_unicode_buffer(1024)
                            user.GetMenuStringW(menu, index, label, len(label), 0x400)
                            labels.append(label.value)
                        if any(library_label in label.replace('&', '') for label in labels):
                            observed.append(dict(hwnd=int(handle), pid=pid.value,
                                                 title=text.value, menu_labels=labels))
                        return True

                    if not user.EnumWindows(inspect, 0):
                        raise ctypes.WinError(ctypes.get_last_error())
                    if len(observed) > 1:
                        raise RuntimeError('The ordinary launch created more than one matching desktop.')
                    if observed:
                        window = observed[0]
                        pid = wintypes.DWORD()
                        user.GetWindowThreadProcessId(window['hwnd'], ctypes.byref(pid))
                        if pid.value != window['pid']:
                            raise RuntimeError('The observed desktop window changed owner before Close.')
                        live_member(process_handles[pid.value])
                        if not user.PostMessageW(window['hwnd'], 0x0010, 0, 0):
                            raise RuntimeError('The owned desktop could not accept an ordinary Close request.')
                        if process.wait(timeout=20) != 0:
                            raise RuntimeError('The ordinary native launch did not close successfully.')
                        break
                time.sleep(0.05)
            if window is None:
                raise TimeoutError('The ordinary native desktop did not expose its expected language and menus.')
        finally:
            cleanup.stop_owned_process(process)
    return dict(status='PASS', ui_language=language, launch_arguments=[],
                child=child_identity, runtime_child=runtime_identity,
                window=window, ordinary_close='PASS',
                nvda='NOT_RUN', semantic_inference='NOT_CLAIMED')


def inspect_installed(bundle, *, log=None):
    if os.name != "nt":
        raise RuntimeError("Installed application acceptance requires native Windows")
    launcher = bundle / "ResearchLibrary.exe"
    before = hashlib.sha256(launcher.read_bytes()).hexdigest()
    state = subprocess.run([str(launcher), "--launcher-check"], capture_output=True, timeout=15)
    if state.returncode or json.loads(state.stdout).get("state") != "ready":
        raise RuntimeError("A complete offline-installed private package is required; no installation was attempted")
    results = []
    for option in ("--check-installation", "--self-test"):
        process = subprocess.run([str(launcher), option], capture_output=True, timeout=300)
        if process.returncode:
            raise RuntimeError(f"Native launcher {option} failed: {process.returncode}; "
                               + process.stderr.decode("utf-8", "replace"))
        results.append(option)
    with TemporaryDirectory(prefix='resonance ordinary launch ') as temporary:
        private = Path(temporary)
        ordinary = observe_ordinary_launch(bundle, language='en',
            environment=profile_environment(private), log=log or private / 'ordinary-launch.log')
    if hashlib.sha256(launcher.read_bytes()).hexdigest() != before:
        raise RuntimeError("The launcher changed during acceptance")
    return {"schema": 1, "status": "passed", "launcher_sha256": before, "checks": results,
            "actual_installed_app_self_test_verified": True, "actual_fresh_installation_verified": False,
            "gui_verified": True, "ordinary_launch": ordinary,
            "nvda_verified": False, "authenticode_verified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    report = inspect_installed(args.bundle_root.resolve(strict=True),
                               log=args.report.with_suffix('.ordinary-launch.txt'))
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
