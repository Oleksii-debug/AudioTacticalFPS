"""Bounded actual-NVDA observation around an unchanged native keyboard probe.

This diagnostic runs only on a disposable Windows Actions runner. It creates a
new portable NVDA directory and private profile, refuses an existing NVDA
process, and cleans up only processes assigned to its own Windows job objects.
No application build/installation, speech injection, voice override, user NVDA
configuration or manual accessibility acceptance is performed.
"""
from argparse import ArgumentParser
from collections import Counter
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
import traceback


SOURCE = '55fa284d2e128e41dbbec7fbfc45359e9c4a897d'
SOURCE_TREE = '04697126825110e85624e70deac7c60135726777'
SCRIPT = 'tests/ui/native_keyboard_settings_smoke.py'
SCRIPT_SHA256 = '67d4ca66021123a1ecb42760652fb5da0f61a70f932ba5a4003f62489411b9d8'
NVDA_VERSION = '2026.3.1'
INSTALLER_SIZE = 69896584
INSTALLER_SHA256 = '6f80a5b0ca720a7d0d314b5be212f37388bbe81a1107ac3298c1821a1cd3f052'
STREAM_LIMIT = 1024 * 1024
PHRASES = ('Keyboard shortcuts', 'Find a command')
EXPECTED_CHECKS = Counter({
    'Cancel preserves the complete unsaved evidence note': 1,
    'Cancel preserves the saved keymap bytes and active binding': 1,
    'actual Escape cancels the native settings dialog': 1,
    'actual default shortcut dispatches the current native menu handler': 1,
    'actual shortcut cannot dispatch a disabled native menu item': 1,
    'all keyboard workflows preserve the original data root, source, saved note, and unsaved draft': 1,
    'cancel probe chooses an available integrated shortcut': 1,
    'cancel probe has an unapplied native settings draft': 1,
    'conflicting shortcut remains in the open native settings dialog': 1,
    'extension command uses the production stable-ID registry': 1,
    'failed native Save preserves the previous file, binding, source, and note': 1,
    'native Assign edits a draft before persistence': 1,
    'native Ctrl+A still selects editable note text': 1,
    'native Save closes the settings dialog successfully': 1,
    'native launcher finds an available command with no assigned shortcut': 1,
    'native launcher invokes the original current menu handler': 1,
    'native reset selects the original command shortcut': 1,
    'native settings save the reset shortcut': 1,
    'native settings support explicit unassignment': 1,
    'new native menu accelerator dispatches exactly once': 1,
    'old native menu accelerator stops after remapping': 1,
    'probe starts with a real unsaved research note': 1,
    'production DesktopFrame opens the synthetic evidence topic': 1,
    'rejected settings can be cancelled without publication': 1,
    'reset removes the previously custom native accelerator': 1,
    'reset restores the original native accelerator': 1,
    'saved native settings persist a semantic command ID and update the menu': 1,
    'saving keyboard settings preserves the complete unsaved research note': 1,
    'settings use named native controls in a real modal dialog': 5,
    'unassigned native accelerator no longer dispatches': 1,
})

CONFIG = '''[general]
language = en
showWelcomeDialogAtStartup = False
saveConfigurationOnExit = False
askToExit = False
[update]
autoCheck = False
allowUsageStats = False
askedAllowUsageStats = True
[development]
enableScratchpadDir = True
'''


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def exclusive_json(path, value):
    data = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    with Path(path).open('xb') as stream:
        stream.write(data)


def git(repository, *arguments):
    return subprocess.check_output(['git', '--no-replace-objects', '-C', str(repository), *arguments],
                                   timeout=30)


class Windows:
    def __init__(self):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        k, u = self.kernel, self.user
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        k.GetProcessTimes.restype = wintypes.BOOL
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        k.QueryFullProcessImageNameW.restype = wintypes.BOOL
        u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.FindWindowW.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.PostMessageW.restype = wintypes.BOOL
        u.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
        u.SystemParametersInfoW.restype = wintypes.BOOL

    def identity(self, pid):
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            values = [wintypes.FILETIME() for _ in range(4)]
            if not self.kernel.GetProcessTimes(handle, *(ctypes.byref(x) for x in values)):
                raise ctypes.WinError(ctypes.get_last_error())
            created = values[0]
            length = wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(length.value)
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                raise ctypes.WinError(ctypes.get_last_error())
            return {'pid': pid, 'created_filetime': str((created.dwHighDateTime << 32) | created.dwLowDateTime),
                    'image': os.path.normcase(os.path.normpath(buffer.value))}
        finally:
            self.kernel.CloseHandle(handle)

    def screen_reader_flag(self):
        active = wintypes.BOOL()
        if not self.user.SystemParametersInfoW(0x0046, 0, ctypes.byref(active), 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return bool(active.value)

    def nvda_processes(self):
        class Entry(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                        ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                        ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                        ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', wintypes.LONG),
                        ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]
        k = self.kernel
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
        k.Process32FirstW.restype = wintypes.BOOL
        k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
        k.Process32NextW.restype = wintypes.BOOL
        handle = k.CreateToolhelp32Snapshot(2, 0)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            row = Entry()
            row.dwSize = ctypes.sizeof(row)
            result = []
            present = k.Process32FirstW(handle, ctypes.byref(row))
            if not present and ctypes.get_last_error() != 18:
                raise ctypes.WinError(ctypes.get_last_error())
            while present:
                if row.szExeFile.casefold().startswith('nvda'):
                    result.append({'pid': row.th32ProcessID, 'name': row.szExeFile})
                present = k.Process32NextW(handle, ctypes.byref(row))
            if ctypes.get_last_error() != 18:
                raise ctypes.WinError(ctypes.get_last_error())
            return result
        finally:
            k.CloseHandle(handle)

    def require_no_nvda(self):
        existing = self.nvda_processes()
        require(not existing and not self.user.FindWindowW('wxWindowClassNR', 'NVDA'),
                'An NVDA process/window already exists; no existing process or profile will be changed.')

    def quit_owned_nvda(self, identity):
        require(self.identity(identity['pid']) == identity, 'Owned NVDA process identity changed before cleanup.')
        hwnd = self.user.FindWindowW('wxWindowClassNR', 'NVDA')
        require(bool(hwnd), 'The owned NVDA message window was not found for graceful cleanup.')
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        require(pid.value == identity['pid'], 'The NVDA message window belongs to another process.')
        # This is the same WM_QUIT mechanism used by NVDA's own launcher,
        # after proving that the window and process belong to this diagnostic.
        if not self.user.PostMessageW(hwnd, 0x0012, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())


class OwnedJob:
    def __init__(self, windows):
        class BasicLimits(ctypes.Structure):
            _fields_ = [('per_process_time', ctypes.c_longlong), ('per_job_time', ctypes.c_longlong),
                        ('flags', wintypes.DWORD), ('minimum_working_set', ctypes.c_size_t),
                        ('maximum_working_set', ctypes.c_size_t), ('active_limit', wintypes.DWORD),
                        ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]
        class Counters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in
                        ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic', BasicLimits), ('io', Counters), ('process_memory', ctypes.c_size_t),
                        ('job_memory', ctypes.c_size_t), ('peak_process_memory', ctypes.c_size_t),
                        ('peak_job_memory', ctypes.c_size_t)]
        self.windows = windows
        self.kernel = windows.kernel
        k = self.kernel
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.SetInformationJobObject.restype = wintypes.BOOL
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k.AssignProcessToJobObject.restype = wintypes.BOOL
        k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        k.QueryInformationJobObject.restype = wintypes.BOOL
        k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.TerminateJobObject.restype = wintypes.BOOL
        self.handle = k.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, owned processes only.
        if not k.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            k.CloseHandle(self.handle)
            self.handle = None
            raise ctypes.WinError(ctypes.get_last_error())

    def assign(self, process):
        handle = self.kernel.OpenProcess(0x0100 | 0x0001, False, process.pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.kernel.AssignProcessToJobObject(self.handle, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.kernel.CloseHandle(handle)

    def active(self):
        class Accounting(ctypes.Structure):
            _fields_ = [(name, ctypes.c_longlong) for name in ('user', 'kernel', 'period_user', 'period_kernel')] + [
                (name, wintypes.DWORD) for name in ('faults', 'total_processes', 'active_processes', 'terminated_processes')]
        value = Accounting()
        if not self.kernel.QueryInformationJobObject(self.handle, 1, ctypes.byref(value), ctypes.sizeof(value), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return value.active_processes

    def close(self):
        if self.handle:
            try:
                if self.active():
                    if not self.kernel.TerminateJobObject(self.handle, 1):
                        raise ctypes.WinError(ctypes.get_last_error())
                    end = time.monotonic() + 5
                    while self.active() and time.monotonic() < end:
                        time.sleep(0.05)
                    if self.active():
                        raise OSError('Owned job descendants did not terminate within5seconds.')
            finally:
                self.kernel.CloseHandle(self.handle)
                self.handle = None


def wait_bounded(process, job, seconds, paths=()):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if any(path.exists() and path.stat().st_size > STREAM_LIMIT for path in paths):
            raise RuntimeError('A native process output exceeded its unchanged diagnostic bound.')
        if process.poll() is not None and job.active() == 0:
            return process.returncode
        time.sleep(0.05)
    raise TimeoutError('Owned native process/job did not finish within its explicit deadline.')


def read_ready(path, process, seconds=45):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        require(process.poll() is None, 'NVDA exited before the observer became ready.')
        if path.exists():
            require(path.stat().st_size < 16384, 'Observer ready receipt exceeded its bound.')
            try:
                return json.loads(path.read_text(encoding='utf-8'))
            except json.JSONDecodeError:
                pass  # A single exclusive startup write may still be completing.
        time.sleep(0.05)
    raise TimeoutError('The actual NVDA observer did not become ready within45seconds.')


def prove_source(source):
    repository = source.parent
    require(git(repository, 'rev-parse', 'HEAD').decode().strip() == SOURCE, 'Checkout is not the pinned candidate.')
    require(git(repository, 'rev-parse', 'HEAD^{tree}').decode().strip() == SOURCE_TREE, 'Candidate tree mismatch.')
    require(not git(repository, 'status', '--porcelain', '--untracked-files=no').strip(), 'Tracked source is modified.')
    required = [SCRIPT, 'packaging/windows-cp311.lock', 'packaging/windows-sbom.cdx.json', 'src/carr_library/application.py',
                'src/carr_library/keyboard_preferences.py', 'src/carr_library/ui/desktop_app.py',
                'src/carr_library/ui/keyboard_settings.py']
    files = {}
    for path in required:
        current = source / path
        expected = git(repository, 'show', SOURCE + ':carr-library/' + path)
        require(not current.is_symlink() and current.read_bytes() == expected, 'Source byte mismatch: ' + path)
        files[path] = {'bytes': len(expected), 'sha256': hashlib.sha256(expected).hexdigest()}
    require(files[SCRIPT]['sha256'] == SCRIPT_SHA256, 'Canonical native script bytes changed.')
    return {'source_commit': SOURCE, 'source_tree': SOURCE_TREE, 'tracked_checkout_clean': True, 'files': files}


def validate_native(output, source):
    text = (output / 'canonical-keyboard.stdout.txt').read_text(encoding='utf-8-sig')
    actual = Counter(line[6:] for line in text.splitlines() if line.startswith('PASS: '))
    require(actual == EXPECTED_CHECKS, 'Canonical native observations differ from the exact34/30-name Counter.')
    summaries = [json.loads(line) for line in text.splitlines() if line.startswith('{') and line.endswith('}')]
    require(len(summaries) == 1, 'Native probe did not return exactly one result receipt.')
    result = summaries[0]
    require(result['status'] == 'PASS' and result['checks'] == 34, 'Native probe did not pass all34 observations.')
    require(result['platform'] == 'Windows' and result['native_key_backend'] == 'wx.UIActionSimulator',
            'The probe did not execute actual Windows native keys.')
    require(Path(result['source_override']).resolve() == source, 'Native source override mismatch.')
    expected_origins = {
        'carr_library.application': source / 'src/carr_library/application.py',
        'carr_library.keyboard_preferences': source / 'src/carr_library/keyboard_preferences.py',
        'carr_library.ui.desktop_app': source / 'src/carr_library/ui/desktop_app.py',
        'carr_library.ui.keyboard_settings': source / 'src/carr_library/ui/keyboard_settings.py',
    }
    require(set(result['origins']) == set(expected_origins), 'Native module origin inventory changed.')
    require(all(Path(result['origins'][name]).resolve() == path.resolve() for name, path in expected_origins.items()),
            'A native module loaded outside the exact candidate.')
    # Preserve the original script's NVDA=NOT_RUN field. It does not itself
    # observe NVDA; the separate real observer evidence below makes that claim.
    require(result['nvda'] == 'NOT_RUN', 'Canonical native result was unexpectedly rewritten.')
    return result


def validate_observer(output, nvda_identity, target_identity, nonce):
    path = output / 'nvda-events.jsonl'
    require(path.stat().st_size <= 2 * 1024 * 1024, 'Observer output exceeded its bound.')
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    require(2 <= len(rows) <= 2048, 'Observer row count is out of bounds.')
    require([row['sequence'] for row in rows] == list(range(len(rows))), 'Observer events are incomplete or repeated.')
    require(all(row['kind'] in {'ready', 'focus', 'speech_queued', 'terminated'} for row in rows),
            'The observer recorded an error or an unexpected event kind.')
    require(sum(row['kind'] == 'ready' for row in rows) == sum(row['kind'] == 'terminated' for row in rows) == 1,
            'Observer startup/termination records were duplicated or missing.')
    require(all(row['nvda_pid'] == nvda_identity['pid'] for row in rows), 'Unexpected observer process.')
    require(rows[0]['kind'] == 'ready' and rows[0]['nonce'] == nonce, 'Observer startup identity mismatch.')
    require(rows[-1]['kind'] == 'terminated' and rows[-1]['nonce'] == nonce and not rows[-1]['observer_failed'],
            'Observer did not terminate cleanly.')
    require(not any(row['kind'] == 'observer_error' for row in rows), 'Actual NVDA observer recorded an error.')
    focus = [row for row in rows if row['kind'] == 'focus']
    speech = [row for row in rows if row['kind'] == 'speech_queued']
    require(focus and speech, 'Actual target-bound focus and queued speech were not both observed.')
    require(all(row['target_identity'] == target_identity for row in focus + speech), 'Observation target identity mismatch.')
    def native_backend(row):
        return any(name.startswith(('NVDAObjects.UIA.', 'NVDAObjects.IAccessible.')) for name in row['class_mro'])
    eligible = [row for row in focus if native_backend(row)]
    roles = {row['role'] for row in eligible}
    require({'EDITABLETEXT', 'BUTTON'} <= roles, 'NVDA did not observe both actual editable and button accessibility roles.')
    phrases = {}
    for phrase in PHRASES:
        matching = [row['sequence'] for row in speech
                    if phrase.casefold() in ' '.join(row['strings']).casefold()]
        phrases[phrase] = matching
        require(bool(matching), 'Required actual NVDA announcement was not observed: ' + phrase)
    drivers = sorted({row['driver']['name'] for row in speech if row['driver'] is not None})
    require(drivers and all(name and name != 'silence' for name in drivers), 'No actual non-silence NVDA synthesis driver was observed.')
    return {'focus_events': len(focus), 'speech_events': len(speech), 'event_rows': len(rows),
            'required_phrase_event_sequences': phrases, 'actual_accessibility_roles': sorted(roles),
            'actual_accessibility_classes': sorted({name for row in eligible for name in row['class_mro']
                                                  if name.startswith(('NVDAObjects.UIA.', 'NVDAObjects.IAccessible.'))}),
            'actual_synthesis_drivers': drivers, 'speech_injected': False, 'speech_sequence_modified': False,
            'observed_pipeline': 'NVDA pre_speechQueued; no listening or acoustic-output claim'}


def run(args):
    require(sys.platform == 'win32', 'This actual-NVDA diagnostic requires Windows; no simulated fallback exists.')
    require(os.environ.get('GITHUB_ACTIONS') == 'true' and os.environ.get('RUNNER_OS') == 'Windows',
            'This diagnostic is restricted to the disposable Windows Actions runner.')
    source, plugin, installer = (path.resolve(strict=True) for path in (args.source, args.plugin, args.installer))
    output, work = args.output.absolute(), args.work.absolute()
    output.mkdir(parents=True, exist_ok=False)
    result = {'schema': 'resonance-actual-nvda-keyboard/1', 'status': 'FAIL',
              'source_commit': SOURCE, 'source_tree': SOURCE_TREE, 'nvda_version_expected': NVDA_VERSION,
              'manual_nvda': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN', 'listening_quality': 'NOT_RUN',
              'scope': 'Actual NVDA focus/speech around unchanged synthetic native Main keyboard/settings workflow.'}
    windows = None
    jobs, processes = [], []
    nvda = None
    identity = None
    original_flag = None
    work_created = False
    failure = None
    try:
        windows = Windows()
        require(work.resolve().is_relative_to(Path(os.environ['RUNNER_TEMP']).resolve()),
                'Portable NVDA/profile must be in the disposable runner temporary directory.')
        require(output.resolve().is_relative_to(Path(os.environ['GITHUB_WORKSPACE']).resolve()),
                'Text evidence must be in this diagnostic checkout workspace.')
        result['source_proof'] = prove_source(source)
        result['workflow_context'] = {'run_id': os.environ.get('GITHUB_RUN_ID'),
                                      'run_attempt': os.environ.get('GITHUB_RUN_ATTEMPT'),
                                      'diagnostic_commit': os.environ.get('GITHUB_SHA')}
        require(installer.stat().st_size == INSTALLER_SIZE and digest(installer) == INSTALLER_SHA256,
                'NVDA installer size/hash differs from the exact official asset.')
        windows.require_no_nvda()
        original_flag = windows.screen_reader_flag()
        result['screen_reader_flag_before'] = original_flag
        work.mkdir(parents=True, exist_ok=False)
        work_created = True
        portable = work / 'portable'
        bootstrap = work / 'bootstrap-profile'
        profile = work / 'observer-profile'
        bootstrap.mkdir()
        profile.mkdir()
        for directory in (bootstrap, profile):
            (directory / 'nvda.ini').write_bytes(CONFIG.encode('ascii'))
        (output / 'isolated-nvda-config.ini').write_bytes(CONFIG.encode('ascii'))
        plugin_destination = profile / 'scratchpad/globalPlugins/resonanceObserver.py'
        plugin_destination.parent.mkdir(parents=True)
        with plugin_destination.open('xb') as stream:
            stream.write(plugin.read_bytes())
        result['observer_plugin_sha256'] = digest(plugin_destination)
        result['wrapper_sha256'] = digest(Path(__file__))

        prep_job = OwnedJob(windows)
        jobs.append(prep_job)
        with (output / 'portable-create.stdout.txt').open('xb') as stdout, (output / 'portable-create.stderr.txt').open('xb') as stderr:
            prep = subprocess.Popen([str(installer), '--create-portable-silent', '--portable-path', str(portable),
                                     '-c', str(bootstrap), '--no-sr-flag', '--minimal',
                                     '--log-file', str(output / 'portable-create.nvda.log')], stdout=stdout, stderr=stderr)
            processes.append(prep)
            prep_job.assign(prep)
            require(wait_bounded(prep, prep_job, 180, [output / 'portable-create.stdout.txt', output / 'portable-create.stderr.txt',
                                                     output / 'portable-create.nvda.log']) == 0,
                    'Pinned NVDA portable creation failed.')
        prep_job.close()
        windows.require_no_nvda()
        require(not (portable / 'userConfig').exists(), 'Portable setup unexpectedly copied a user configuration.')
        executable = portable / 'nvda.exe'
        require(executable.is_file() and not executable.is_symlink(), 'Portable NVDA executable is unavailable.')
        result['portable_nvda_executable_sha256'] = digest(executable)
        nonce = secrets.token_hex(16)
        exclusive_json(output / 'observer-config.json', {'schema': 'resonance-nvda-observer/1', 'nonce': nonce})
        env = dict(os.environ)
        env['RESONANCE_NVDA_OBSERVER_CONFIG'] = str(output / 'observer-config.json')
        nvda_job = OwnedJob(windows)
        jobs.append(nvda_job)
        with (output / 'nvda.stdout.txt').open('xb') as stdout, (output / 'nvda.stderr.txt').open('xb') as stderr:
            nvda = subprocess.Popen([str(executable), '-c', str(profile), '--minimal', '--no-sr-flag',
                                     '--log-file', str(output / 'nvda.log')], env=env, stdout=stdout, stderr=stderr)
            processes.append(nvda)
            nvda_job.assign(nvda)
            identity = windows.identity(nvda.pid)
            require(identity['image'] == os.path.normcase(os.path.normpath(str(executable))), 'NVDA launched from an unexpected executable.')
            ready = read_ready(output / 'observer-ready.json', nvda)
            require(ready['nonce'] == nonce and ready['nvda_version'] == NVDA_VERSION and ready['nvda_identity'] == identity,
                    'Actual observer readiness/version/process identity mismatch.')
            require(Path(ready['observer_file']).resolve() == plugin_destination.resolve(), 'Unexpected NVDA observer module origin.')
            result['nvda_process'] = ready
            target_job = OwnedJob(windows)
            jobs.append(target_job)
            target_env = dict(os.environ, PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1',
                              CARR_CI_ALLOW_NETWORK='0', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
            target_env.pop('RESONANCE_NVDA_OBSERVER_CONFIG', None)
            target_env.pop('PYTHONPATH', None)
            with (output / 'canonical-keyboard.stdout.txt').open('xb') as target_out, (output / 'canonical-keyboard.stderr.txt').open('xb') as target_err:
                target = subprocess.Popen([sys.executable, '-I', '-B', str(source / SCRIPT), '--native', '--source', str(source)],
                                          cwd=source, env=target_env, stdout=target_out, stderr=target_err)
                processes.append(target)
                target_job.assign(target)
                target_identity = windows.identity(target.pid)
                require(target_identity['image'] == os.path.normcase(os.path.normpath(sys.executable)), 'Unexpected native-probe executable.')
                temporary = output / 'target.pending.json'
                exclusive_json(temporary, {'schema': 'resonance-nvda-target/1', 'nonce': nonce, 'identity': target_identity})
                # os.rename is atomic and refuses an existing destination on Windows.
                os.rename(temporary, output / 'target.json')
                result['target_process'] = target_identity
                require(wait_bounded(target, target_job, 150,
                                     [output / 'canonical-keyboard.stdout.txt', output / 'canonical-keyboard.stderr.txt',
                                      output / 'nvda.stdout.txt', output / 'nvda.stderr.txt', output / 'nvda.log']) == 0,
                        'Unchanged native keyboard probe failed or returned NOT_RUN.')
            target_job.close()
            require(nvda.poll() is None, 'NVDA exited before the native workflow completed.')
            result['canonical_native_result'] = validate_native(output, source)
            windows.quit_owned_nvda(identity)
            require(wait_bounded(nvda, nvda_job, 15, [output / 'nvda.stdout.txt', output / 'nvda.stderr.txt']) == 0,
                    'Owned NVDA did not exit cleanly.')
            result['owned_nvda_graceful_exit'] = True
        nvda_job.close()
        result['actual_nvda_observation'] = validate_observer(output, identity, target_identity, nonce)
        require(prove_source(source) == result['source_proof'], 'Tracked source changed during the diagnostic.')
        require(windows.screen_reader_flag() == original_flag, 'The system screen-reader flag changed.')
        windows.require_no_nvda()
        result['screen_reader_flag_after'] = original_flag
        result['status'] = 'PASS'
    except BaseException as exc:
        failure = exc
        result['error_type'] = type(exc).__name__
        result['error'] = str(exc)
        (output / 'wrapper-error.txt').write_bytes(traceback.format_exc().encode('utf-8'))
    finally:
        # Close only our private job handles. Their kill-on-close policy cannot
        # select an unrelated NVDA/user process by name or a recycled PID.
        cleanup_errors = []
        for job in reversed(jobs):
            try:
                job.close()
            except OSError as exc:
                cleanup_errors.append(str(exc))
        for process in processes:
            if process.poll() is None:
                # Covers an assignment failure before a process entered its
                # owned job. Popen retains the original process handle.
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    if process.poll() is None:
                        cleanup_errors.append('An owned process did not stop: ' + str(exc))
        if original_flag is not None and windows is not None:
            try:
                after = windows.screen_reader_flag()
                result['screen_reader_flag_after'] = after
                if after != original_flag:
                    cleanup_errors.append('The observed system screen-reader flag changed; no repair mutation was attempted.')
            except OSError as exc:
                cleanup_errors.append(str(exc))
        if work_created:
            try:
                shutil.rmtree(work)
                result['owned_private_directories_removed'] = True
            except OSError as exc:
                cleanup_errors.append(str(exc))
        if cleanup_errors:
            result['status'] = 'FAIL'
            result['cleanup_error'] = cleanup_errors
        result['evidence'] = {str(path.relative_to(output)): {'bytes': path.stat().st_size, 'sha256': digest(path)}
                              for path in sorted(output.rglob('*')) if path.is_file()}
        exclusive_json(output / 'qualification.json', result)
        print(json.dumps({'status': result['status'], 'source_commit': SOURCE,
                          'qualification': str(output / 'qualification.json'),
                          'error': result.get('error'), 'cleanup_error': result.get('cleanup_error')}, ensure_ascii=False))
    if failure is not None or result['status'] != 'PASS':
        return 1
    return 0


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('source', 'plugin', 'installer', 'output', 'work'):
        parser.add_argument('--' + name, required=True, type=Path)
    return run(parser.parse_args())


if __name__ == '__main__':
    raise SystemExit(main())
