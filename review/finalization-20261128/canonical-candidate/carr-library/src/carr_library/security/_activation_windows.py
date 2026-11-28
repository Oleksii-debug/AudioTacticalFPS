"""Native handles for the explicit installed-update handoff, without PID polling.

Microsoft documents process creation FILETIMEs, image queries and signalled
process handles as separate identities. The handoff retains both real handles
until the app and its launcher have exited; it never terminates either owner.
"""
from contextlib import ExitStack, contextmanager
import ctypes
from hashlib import sha256
import os
from pathlib import Path
import sys
import time

from ._files import TrustError, file_info
from ..installation_lease import plain


def _api():
    if os.name != 'nt':
        raise TrustError('Installed activation requires the standard Windows application.')
    from ctypes import wintypes as w
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    signatures = {
        'OpenProcess': ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
        'CloseHandle': ([w.HANDLE], w.BOOL),
        'GetProcessTimes': ([w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4, w.BOOL),
        'QueryFullProcessImageNameW': ([w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
        'WaitForSingleObject': ([w.HANDLE, w.DWORD], w.DWORD),
        'GetExitCodeProcess': ([w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL),
        'CreateToolhelp32Snapshot': ([w.DWORD, w.DWORD], w.HANDLE),
        'CreateFileW': ([w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p,
                         w.DWORD, w.DWORD, w.HANDLE], w.HANDLE),
    }
    for name, (arguments, result) in signatures.items():
        method = getattr(api, name)
        method.argtypes, method.restype = arguments, result
    return api, w


def parent_pid(pid):
    api, w = _api()
    class Entry(ctypes.Structure):
        _fields_ = [('dwSize', w.DWORD), ('cntUsage', w.DWORD), ('th32ProcessID', w.DWORD),
                    ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', w.DWORD),
                    ('cntThreads', w.DWORD), ('th32ParentProcessID', w.DWORD),
                    ('pcPriClassBase', w.LONG), ('dwFlags', w.DWORD), ('szExeFile', w.WCHAR * 260)]
    for name in ('Process32FirstW', 'Process32NextW'):
        method = getattr(api, name)
        method.argtypes, method.restype = [w.HANDLE, ctypes.POINTER(Entry)], w.BOOL
    handle = api.CreateToolhelp32Snapshot(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), 'Cannot inspect the actual launcher relationship.')
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(entry)
        present = api.Process32FirstW(handle, ctypes.byref(entry))
        count = 0
        while present:
            count += 1
            if count > 100000:
                raise TrustError('The process snapshot exceeds the handoff bound.')
            if entry.th32ProcessID == pid:
                return int(entry.th32ParentProcessID)
            present = api.Process32NextW(handle, ctypes.byref(entry))
        raise TrustError('The application is no longer present in the process snapshot.')
    finally:
        api.CloseHandle(handle)


class ProcessOwner:
    def __init__(self, pid):
        if type(pid) is not int or not 0 < pid < 2**32:
            raise TrustError('Use an actual live application process.')
        self.api, self.w = _api()
        self.handle = self.api.OpenProcess(0x00100000 | 0x1000, False, pid)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), 'Cannot retain the actual application process.')
        try:
            times = [self.w.FILETIME() for _ in range(4)]
            if not self.api.GetProcessTimes(self.handle, *(ctypes.byref(item) for item in times)):
                raise OSError(ctypes.get_last_error(), 'Cannot identify process creation time.')
            name = ctypes.create_unicode_buffer(32768)
            size = self.w.DWORD(len(name))
            if not self.api.QueryFullProcessImageNameW(self.handle, 0, name, ctypes.byref(size)):
                raise OSError(ctypes.get_last_error(), 'Cannot identify the actual process image.')
            image = Path(name.value).absolute()
            plain(image)
            self.record = {'pid': pid, 'created': times[0].dwLowDateTime | times[0].dwHighDateTime << 32,
                           'image': str(image)}
        except BaseException:
            self.close()
            raise

    def alive(self):
        if not self.handle:
            raise TrustError('The captured process handle has already been released.')
        value = self.api.WaitForSingleObject(self.handle, 0)
        if value not in (0, 258):
            raise OSError(ctypes.get_last_error(), 'Cannot observe the captured process.')
        return value == 258

    def successful_exit(self):
        if self.alive():
            return False
        value = self.w.DWORD()
        if not self.api.GetExitCodeProcess(self.handle, ctypes.byref(value)):
            raise OSError(ctypes.get_last_error(), 'Cannot confirm the captured process exit.')
        return value.value == 0

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@contextmanager
def application_owners(program, records=None):
    """Retain the exact app/optional venv redirector/native-launcher chain."""
    program = Path(program).absolute()
    venv = program / 'app' / '.venv' / 'Scripts' / 'python.exe'
    base = program / 'app' / 'runtime' / 'python.exe'
    launcher = program / 'app' / 'ResearchLibrary.exe'
    if records is None:
        if Path(sys.executable).absolute() != venv:
            raise TrustError('Open the standard installed application through its Resonance launcher.')
        next_pid = os.getpid()
    else:
        if (type(records) is not list or len(records) not in (2, 3)
                or any(type(item) is not dict or set(item) != {'pid', 'created', 'image'}
                       or type(item['created']) is not int or not 0 < item['created'] < 2**64
                       or type(item['image']) is not str or not 0 < len(item['image']) < 32768
                       for item in records)):
            raise TrustError('The handoff needs the exact application and launcher process chain.')
        next_pid = records[0]['pid']
    with ExitStack() as stack:
        owners = []
        for _ in range(3):
            owner = stack.enter_context(ProcessOwner(next_pid))
            if not owner.alive() or any(item.record['pid'] == next_pid for item in owners):
                raise TrustError('The actual installed process chain is no longer live.')
            if owners and owner.record['created'] > owners[-1].record['created']:
                raise TrustError('The captured parent is newer than its application child.')
            owners.append(owner)
            if Path(owner.record['image']) == launcher:
                break
            next_pid = parent_pid(next_pid)
        images = [Path(item.record['image']) for item in owners]
        if images not in ([venv, launcher], [base, venv, launcher]):
            raise TrustError('The processes do not own this exact installed app, redirector and launcher.')
        actual = [item.record for item in owners]
        if records is not None and records != actual:
            raise TrustError('A captured application process was replaced.')
        # Parent IDs are observed again with all original handles retained.
        if any(parent_pid(child.record['pid']) != parent.record['pid']
               for child, parent in zip(owners, owners[1:])):
            raise TrustError('The captured launcher relationship changed.')
        if not all(item.alive() for item in owners):
            raise TrustError('An installed owner exited before handoff admission.')
        yield tuple(owners)


def require_spawned_by(application, configured_python):
    """Allow only the direct host or its actual configured venv redirector."""
    expected = Path(configured_python).absolute()
    with ProcessOwner(os.getpid()) as host:
        immediate = parent_pid(os.getpid())
        if Path(host.record['image']) == expected:
            valid = immediate == application['pid'] and application['created'] <= host.record['created']
        else:
            with ProcessOwner(immediate) as redirector:
                valid = (Path(redirector.record['image']) == expected and redirector.alive()
                         and application['created'] <= redirector.record['created'] <= host.record['created']
                         and parent_pid(redirector.record['pid']) == application['pid'])
        if not valid:
            raise TrustError('The reviewed application did not launch this exact independent host.')


@contextmanager
def pinned_executable(path, expected, *, deadline):
    """Deny write/delete sharing while the reviewed external file is launched."""
    import msvcrt
    api, _ = _api()
    before = file_info(path)
    if before.st_size > 32 * 1024**2:
        raise TrustError('The external host entry exceeds its finite identity bound.')
    handle = api.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x00200080, None)
    if handle == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), 'Cannot retain the reviewed external host file.')
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        api.CloseHandle(handle)
        raise
    try:
        stream = os.fdopen(descriptor, 'rb')
    except BaseException:
        os.close(descriptor)
        raise
    stamp = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)
    with stream:
        if stamp(os.fstat(stream.fileno())) != stamp(before):
            raise TrustError('The reviewed external host changed while opening.')
        digest = sha256()
        total = 0
        while block := stream.read(65536):
            if time.monotonic() >= deadline:
                raise TimeoutError('The external host identity exceeded its deadline.')
            total += len(block)
            if total > 32 * 1024**2:
                raise TrustError('The external host identity exceeds its byte bound.')
            digest.update(block)
        if (digest.hexdigest() != expected or total != before.st_size
                or stamp(os.fstat(stream.fileno())) != stamp(before) or stamp(file_info(path)) != stamp(before)):
            raise TrustError('The external host differs from its independently reviewed identity.')
        yield
        if stamp(os.fstat(stream.fileno())) != stamp(before) or stamp(file_info(path)) != stamp(before):
            raise TrustError('The held external host identity changed during admission.')
