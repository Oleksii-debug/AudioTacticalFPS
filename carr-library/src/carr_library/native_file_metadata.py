"""Shared bounded Windows change-time queries for already selected files."""
import ctypes
from contextlib import contextmanager
from functools import lru_cache
import os


def identity_timestamp_ns(info):
    """Use one Windows creation-time value for both path and handle snapshots."""
    if os.name == 'nt':
        # Newer CPython may report actual change time through fstat() while
        # lstat() still reports creation time in st_ctime_ns.
        return getattr(info, 'st_birthtime_ns', info.st_ctime_ns)
    return info.st_ctime_ns


class _WindowsFileBasicInfo(ctypes.Structure):
    _fields_ = [('CreationTime', ctypes.c_int64), ('LastAccessTime', ctypes.c_int64),
                ('LastWriteTime', ctypes.c_int64), ('ChangeTime', ctypes.c_int64),
                ('FileAttributes', ctypes.c_uint32)]


@lru_cache(maxsize=1)
def _windows_file_api():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create, query, close = (kernel.CreateFileW, kernel.GetFileInformationByHandleEx,
                            kernel.CloseHandle)
    create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                       ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    create.restype = ctypes.c_void_p
    query.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_uint32]
    query.restype = ctypes.c_int32
    close.argtypes = [ctypes.c_void_p]
    close.restype = ctypes.c_int32
    return create, query, close


def _handle_change_time(handle):
    _, query, _ = _windows_file_api()
    basic = _WindowsFileBasicInfo()
    if not query(handle, 0, ctypes.byref(basic), ctypes.sizeof(basic)):
        raise ctypes.WinError(ctypes.get_last_error())
    if basic.FileAttributes & (0x400 | 0x10) or basic.ChangeTime <= 0:
        raise ValueError('The selected input has no usable regular-file change time.')
    return basic.ChangeTime


def path_change_time(path):
    """Pin Windows write freshness before the caller's first stat/content open."""
    if os.name != 'nt':
        return None
    create, _, close = _windows_file_api()
    # Read attributes only, preserve ordinary sharing, and do not follow a
    # final-component reparse point. The caller retains its path-scope checks.
    handle = create(os.fspath(path), 0x80, 0x7, None, 3, 0x00200000, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        changed = _handle_change_time(handle)
    except BaseException as exc:
        if not close(handle):
            exc.add_note('The native metadata handle could not be closed: '
                         + str(ctypes.WinError(ctypes.get_last_error())))
        raise
    if not close(handle):
        raise ctypes.WinError(ctypes.get_last_error())
    return changed


def stream_change_time(stream):
    """Retain native write freshness without reopening or closing this stream.

    Windows CPython3.11 st_ctime represents creation time. Its ordinary stat
    tuple can therefore miss a same-size write whose timestamp is unchanged.
    POSIX callers keep their existing descriptor/path stat checks.
    """
    if os.name != 'nt':
        return None
    import msvcrt
    return _handle_change_time(msvcrt.get_osfhandle(stream.fileno()))


def open_snapshot_descriptor(path, flags):
    """Open the actual reader descriptor without permitting concurrent Windows writes.

    A Windows change-time query alone may not observe same-size writes while
    another handle is open. Deny write/delete sharing on the same handle that
    supplies the bytes; do not use a separate path-based lock. POSIX retains
    its ordinary nonblocking/no-follow open and subsequent stat checks.
    """
    if os.name != 'nt':
        return os.open(path, flags)
    return _open_windows_snapshot_descriptor(path)


def _open_windows_snapshot_descriptor(path):
    import msvcrt
    create, _, close = _windows_file_api()
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, OPEN_REPARSE_POINT.
    # No inheritable security attributes or write/delete share permissions.
    handle = create(os.fspath(path), 0x80000000, 0x1, None, 3, 0x00200000, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # Ownership transfers to the CRT descriptor only on success.
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException as exc:
        if not close(handle):
            exc.add_note('The native snapshot handle could not be closed: '
                         + str(ctypes.WinError(ctypes.get_last_error())))
        raise

@contextmanager
def snapshot_selection(path):
    """Keep the Windows selection stable from admission through data-handle close.

    The caller first rejects nonregular paths. The protected interval begins
    when this read-only handle is acquired, not at an earlier UI file choice.
    POSIX keeps the existing descriptor/path identity checks.
    """
    if os.name != 'nt':
        yield
        return
    try:
        descriptor = _open_windows_snapshot_descriptor(path)
    except OSError as exc:
        raise ValueError('The selected document could not be opened safely.') from exc
    try:
        yield
    except BaseException as exc:
        try:
            os.close(descriptor)
        except OSError as cleanup:
            exc.add_note('The selection descriptor could not be closed: ' + str(cleanup))
        raise
    else:
        os.close(descriptor)
