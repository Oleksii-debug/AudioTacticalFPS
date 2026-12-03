"""Cooperating application/maintenance leases for installed Windows layouts.

A managed installation has an ``app``
directory beside ``managed-install.ini`` and a persistent, empty lease file.
Windows sharing rules (not process IDs or stale lock contents) own the lease.
POSIX flock supports the same lifecycle in source tests. This is a same-user
coordination boundary, not protection against an administrator or malicious
code running with the user's credentials. Owner-local bundles use the same OS
lease in a stable sibling control directory, outside the program tree replaced
by their existing update transaction.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from functools import wraps
from hashlib import sha256
import os
from pathlib import Path
import stat
import sys
import threading


MARKER = 'managed-install.ini'
LEASE = 'installation.lease'
_application_holds = {}
_application_hold_lock = threading.RLock()
_issued_leases = set()
OWNER_STATE = 'maintenance.json'


class _HeldLease:
    """A live same-process borrow; never serialized as update authority."""
    def __init__(self, root, exclusive, native_handle=None):
        self.root, self.exclusive = root, exclusive
        self.pid, self.thread = os.getpid(), threading.get_ident()
        self.native_handle, self.active = native_handle, False

    def check(self, root, exclusive):
        with _application_hold_lock:
            if (self not in _issued_leases or not self.active or self.pid != os.getpid()
                    or self.thread != threading.get_ident() or self.root != root
                    or exclusive and not self.exclusive):
                raise ValueError('The actual maintenance lease is no longer held for this installation.')

    def windows_owner(self):
        self.check(self.root, True)
        if self.native_handle is None:
            raise RuntimeError('A native Windows lease is required for the setup handoff.')
        return self.pid, self.native_handle


@contextmanager
def _issued_lease(root, exclusive, native_handle=None):
    held = _HeldLease(root, exclusive, native_handle)
    with _application_hold_lock:
        held.active = True
        _issued_leases.add(held)
    try:
        yield held
    finally:
        with _application_hold_lock:
            held.active = False
            _issued_leases.discard(held)


def plain(path: Path, *, directory=False, missing=False):
    path = Path(path).absolute()
    if '..' in path.parts:
        raise ValueError('Installation paths cannot contain parent traversal.')
    for item in reversed((path, *path.parents)):
        try:
            info = item.lstat()
        except FileNotFoundError:
            if item == path and missing:
                return None
            raise
        expected = stat.S_ISDIR if item != path or directory else stat.S_ISREG
        if (not expected(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
                or (not directory and item == path and info.st_nlink != 1)):
            raise ValueError('Installation paths must be plain, unlinked local files and directories.')
    return info


def _windows():
    from ctypes import wintypes as w
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p,
                               w.DWORD, w.DWORD, w.HANDLE)
    api.CreateFileW.restype = w.HANDLE
    api.CloseHandle.argtypes, api.CloseHandle.restype = (w.HANDLE,), w.BOOL
    api.GetCurrentProcess.restype = w.HANDLE
    api.OpenProcess.argtypes, api.OpenProcess.restype = (w.DWORD, w.BOOL, w.DWORD), w.HANDLE
    api.DuplicateHandle.argtypes = (w.HANDLE, w.HANDLE, w.HANDLE, ctypes.POINTER(w.HANDLE),
                                    w.DWORD, w.BOOL, w.DWORD)
    api.DuplicateHandle.restype = w.BOOL
    api.GetFinalPathNameByHandleW.argtypes = (w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)
    api.GetFinalPathNameByHandleW.restype = w.DWORD
    return api, w


@contextmanager
def installation_lease(root: Path, *, exclusive=False, owner=None):
    """Hold a shared app lease or an exclusive installer lease, without waiting.

    ``owner`` is only used by the compiled Inno script: duplicate its live,
    exact file handle while it synchronously waits for this fixed helper. The
    installer holds that handle for its entire transaction, including shortcuts
    and uninstall registration. No PID-based termination occurs.
    """
    root = Path(root).absolute()
    plain(root, directory=True)
    if isinstance(owner, _HeldLease):
        owner.check(root, exclusive)
        yield owner
        return
    path = root / LEASE
    plain(path, missing=exclusive and owner is None)
    if os.name == 'nt':
        api, w = _windows()
        handle = None
        if owner is not None:
            if not exclusive or len(owner) != 2 or any(type(n) is not int or n <= 0 for n in owner):
                raise ValueError('Invalid installer lease owner.')
            parent = api.OpenProcess(0x0040, False, owner[0])  # PROCESS_DUP_HANDLE
            if not parent:
                raise OSError(ctypes.get_last_error(), 'The installer lease owner is unavailable.')
            try:
                target = w.HANDLE()
                if not api.DuplicateHandle(parent, owner[1], api.GetCurrentProcess(),
                                           ctypes.byref(target), 0, False, 2):
                    raise OSError(ctypes.get_last_error(), 'Cannot retain the exact installer lease.')
                handle = target.value
            finally:
                api.CloseHandle(parent)
            try:
                buffer = ctypes.create_unicode_buffer(32768)
                size = api.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
                expected = os.path.normcase(str(path.resolve()))
                actual = os.path.normcase(buffer.value.removeprefix('\\\\?\\'))
                if not 0 < size < len(buffer) or actual != expected:
                    raise ValueError('The installer handle does not own this installation lease.')
                # An application's shared read handle points at the same file
                # too. It must not be relabelled as exclusive by passing its
                # PID/handle through the setup command line. A genuine native
                # exclusive handle denies even a fully shared read-only open.
                probe = api.CreateFileW(str(path), 0x80000000, 0x7, None, 3,
                                        0x00200080, None)
                if probe != ctypes.c_void_p(-1).value:
                    api.CloseHandle(probe)
                    raise ValueError('The borrowed installer lease is not exclusive.')
                error = ctypes.get_last_error()
                if error != 32:  # ERROR_SHARING_VIOLATION, not access denial
                    raise OSError(error, 'Cannot confirm the exclusive installer lease.')
            except BaseException:
                api.CloseHandle(handle)
                raise
        else:
            handle = api.CreateFileW(str(path), 0xC0000000 if exclusive else 0x80000000,
                                    0 if exclusive else 1, None, 4 if exclusive else 3,
                                    0x00200080, None)  # OPEN_REPARSE_POINT | NORMAL
            if handle == ctypes.c_void_p(-1).value:
                raise RuntimeError('Close Resonance and its running jobs before repairing or uninstalling.')
        try:
            plain(path)
            with _issued_lease(root, exclusive, handle) as held:
                yield held
        finally:
            api.CloseHandle(handle)
    else:
        if owner is not None:
            raise ValueError('A Windows installer handle is only valid on Windows.')
        import fcntl
        flags = (os.O_RDWR | os.O_CREAT if exclusive else os.O_RDONLY) | getattr(os, 'O_NOFOLLOW', 0)
        descriptor = os.open(path, flags, 0o600)
        try:
            info = os.fstat(descriptor)
            current = plain(path)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or (info.st_dev, info.st_ino) != (current.st_dev, current.st_ino):
                raise ValueError('The installation lease changed while opening.')
            try:
                fcntl.flock(descriptor, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError('Close Resonance and its running jobs before repairing or uninstalling.') from error
            with _issued_lease(root, exclusive) as held:
                yield held
        finally:
            os.close(descriptor)


def owner_local_control(program: Path, *, create=False):
    """Return the stable per-program control directory, including during rename."""
    program = Path(program).absolute()
    plain(program.parent, directory=True)
    if '..' in program.parts or not program.name:
        raise ValueError('The owner-local program path is invalid.')
    identity = sha256(os.path.normcase(str(program)).encode('utf-8')).hexdigest()
    root = program.parent / ('.resonance-owner-' + identity)
    if create:
        root.mkdir(mode=0o700, exist_ok=True)
    if os.path.lexists(root):
        plain(root, directory=True)
    return root


def owner_local_audio_path(program: Path, transaction):
    """Derive an immutable audio proof name from the existing transaction ID."""
    if (type(transaction) is not str or len(transaction) != 32
            or any(c not in '0123456789abcdef' for c in transaction)):
        raise ValueError('Invalid owner-local audio transaction identity.')
    return owner_local_control(program) / ('audio-successor-' + transaction + '.json')


def owner_local_state(program: Path):
    """Read bounded recovery admission without following a supplied journal."""
    from .security._files import json_value, read_bytes
    program = Path(program).absolute()
    root = owner_local_control(program)
    path = root / OWNER_STATE
    if not os.path.lexists(path):
        return None
    value = json_value(read_bytes(path, 8192), maximum=8192)
    keys = {'schema', 'program', 'journal', 'transaction', 'state'}
    if type(value) is dict and value.get('schema') == 2:
        keys.add('audio_successor_sha256')
    if (type(value) is not dict or set(value) != keys
            or type(value['schema']) is not int or value['schema'] not in (1, 2)
            or type(value['program']) is not str
            or os.path.normcase(value['program']) != os.path.normcase(str(program))
            or value['state'] not in ('pending', 'ready')
            or type(value['transaction']) is not str or len(value['transaction']) != 32
            or any(c not in '0123456789abcdef' for c in value['transaction'])
            or type(value['journal']) is not str or len(value['journal']) > 4096
            or not Path(value['journal']).is_absolute() or '..' in Path(value['journal']).parts
            or Path(value['journal']).name != 'activation.json'):
        raise ValueError('Invalid owner-local maintenance state. Use the existing update recovery procedure.')
    if value['schema'] == 2:
        expected = value['audio_successor_sha256']
        if (value['state'] != 'ready' or type(expected) is not str or len(expected) != 64
                or any(c not in '0123456789abcdef' for c in expected)
                or sha256(read_bytes(owner_local_audio_path(program, value['transaction']), 8192)).hexdigest() != expected):
            raise ValueError('The owner-local audio successor changed. Use the existing update recovery procedure.')
    return value


@contextmanager
def owner_local_lease(program: Path, *, exclusive=False):
    """Share the existing native lease implementation outside the renamed tree."""
    root = owner_local_control(program, create=True)
    path = root / LEASE
    if not os.path.lexists(path):
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY
                                  | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
    plain(path)
    with installation_lease(root, exclusive=exclusive) as held:
        yield held


def owner_local_phase(program: Path, journal: Path, record, *, owner, audio_successor_sha256=None):
    """Persist launch admission while the existing updater owns its OS lease."""
    from .security._files import atomic_write, json_bytes
    program, journal = Path(program).absolute(), Path(journal).absolute()
    root = owner_local_control(program)
    owner.check(root, True)
    phase = record['phase']
    if phase not in ('prepared', 'complete', 'rolled-back'):
        return
    prior = owner_local_state(program)
    if prior is not None and os.path.normcase(prior['journal']) != os.path.normcase(str(journal)):
        raise ValueError('The owner-local installation belongs to a different recovery workspace.')
    value = dict(schema=1, program=str(program), journal=str(journal),
                 transaction=record['transaction'],
                 state='pending' if phase == 'prepared' else 'ready')
    if audio_successor_sha256 is not None:
        from .security._files import read_bytes
        expected = audio_successor_sha256
        if (phase == 'prepared' or type(expected) is not str or len(expected) != 64
                or any(c not in '0123456789abcdef' for c in expected)
                or sha256(read_bytes(owner_local_audio_path(program, record['transaction']), 8192)).hexdigest() != expected):
            raise ValueError('The verified owner-local audio successor is not ready.')
        value.update(schema=2, audio_successor_sha256=expected)
    raw = json_bytes(value)
    if len(raw) > 8192:
        raise ValueError('Owner-local maintenance state exceeds its byte budget.')
    atomic_write(root / OWNER_STATE, raw)


def _owner_local_layout(program):
    if os.path.lexists(owner_local_control(program)):
        return True
    path = program / 'bundle-manifest.json'
    if not os.path.lexists(path):
        return False
    from .security._files import json_value, read_bytes
    value = json_value(read_bytes(path, 8 * 1024**2), maximum=8 * 1024**2)
    return (type(value) is dict and value.get('bundled_python') is True
            and type(value.get('files')) is dict
            and 'tools/native-setup/setup_local_native.py' in value['files'])


@contextmanager
def _process_application_hold(root, *, lease_factory=None):
    # Nested CLI dispatch and concurrent jobs share one actual OS lease. The
    # short registry lock is never retained while an application job executes.
    key = (os.getpid(), os.path.normcase(str(root)))
    with _application_hold_lock:
        held = _application_holds.get(key)
        if held is None:
            context = installation_lease(root) if lease_factory is None else lease_factory()
            context.__enter__()
            held = [context, 0]
            _application_holds[key] = held
        held[1] += 1
    try:
        yield
    finally:
        with _application_hold_lock:
            held[1] -= 1
            if held[1] == 0:
                del _application_holds[key]
                held[0].__exit__(*sys.exc_info())


@contextmanager
def application_lease(arguments=(), *, prefix=None, allow_bootstrap_self_test=False):
    """Guard ordinary installed entrypoints and the exact bootstrap self-test."""
    environment = Path(sys.prefix if prefix is None else prefix).absolute()
    program, root = environment.parent, environment.parent.parent
    if environment.name.casefold() != '.venv' or program.name.casefold() != 'app' or not os.path.lexists(root / MARKER):
        if environment.name.casefold() == '.venv' and _owner_local_layout(program):
            state = owner_local_state(program)
            # The installer and health gate run only this isolated synthetic
            # operation while the updater owns its exclusive native lease.
            if (allow_bootstrap_self_test and list(arguments) == ['--self-test']
                    and (state is not None and state['state'] == 'pending'
                         or not (environment / '.installation-complete').is_file())):
                yield
                return
            control = owner_local_control(program, create=True)
            with _process_application_hold(control, lease_factory=lambda: owner_local_lease(program)):
                state = owner_local_state(program)
                if state is not None and state['state'] != 'ready':
                    raise RuntimeError('The owner-local installation has pending maintenance. Finish update recovery before opening the application.')
                if plain(environment / '.installation-complete').st_size != 0:
                    raise RuntimeError('Installation is incomplete. Finish the owner-local installation first.')
                yield
            return
        yield
        return
    def state():
        import configparser
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        marker_info = plain(root / MARKER)
        if marker_info.st_size > 8192:
            raise ValueError('Managed installation state exceeds its byte budget.')
        with (root / MARKER).open('rb') as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            raise ValueError('Managed installation state exceeds its byte budget.')
        parser.read_string(raw.decode('utf-8'))
        return parser.get('installation', 'state', fallback='')

    # Only the installer's exact synthetic self-test may run while its native
    # exclusive lease is held. It cannot open the desktop or a user library.
    if allow_bootstrap_self_test and list(arguments) == ['--self-test']:
        current = state()
        if current in ('preparing', 'updating') or (
                current == 'complete' and not (environment / '.installation-complete').is_file()):
            yield
            return
    with _process_application_hold(root):
        # Read admission state after acquiring the actual shared lease. A
        # maintenance transaction may have started and crashed between an
        # earlier observation and lease acquisition; its ready B environment
        # alone must never admit an ordinary launch.
        if state() != 'complete':
            raise RuntimeError('The managed installation has pending maintenance. Finish its reviewed recovery before opening the application.')
        if not (environment / '.installation-complete').is_file():
            raise RuntimeError('Installation is incomplete. Run Repair from the Resonance setup.')
        yield


def installed_entrypoint(function=None, *, allow_bootstrap_self_test=False):
    """Guard a CLI lifetime, preserving its existing operation/error handling.

    Only the primary entrypoint opts into the exact offline-bootstrap self-test.
    Module imports have no lease side effects; callbacks start only after entry.
    """
    def decorate(callback):
        @wraps(callback)
        def guarded(argv=None, *args, **kwargs):
            arguments = list(sys.argv[1:] if argv is None else argv)
            context = application_lease(arguments,
                allow_bootstrap_self_test=allow_bootstrap_self_test)
            try:
                context.__enter__()
            except (ValueError, RuntimeError, OSError) as error:
                print('Resonance: ' + str(error), file=sys.stderr)
                return 1
            try:
                return callback(arguments, *args, **kwargs)
            finally:
                context.__exit__(*sys.exc_info())
        return guarded
    return decorate if function is None else decorate(function)
