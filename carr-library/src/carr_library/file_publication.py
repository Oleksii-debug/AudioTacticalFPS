"""Atomic no-replace publication shared by local artifact producers.

Callers validate their own paths and finish writing the private staging tree.
These primitives only perform the no-replace rename. Returning marks the commit
point; callers record that fact before attempting directory fsync or callbacks.
"""
import ctypes
import errno
import os
from pathlib import Path
import stat
import sys
import time


_WINDOWS_RENAME_SECONDS = 1.0
_WINDOWS_RENAME_ATTEMPTS = 40
_WINDOWS_RENAME_PAUSE = .025


def _windows_rename_no_replace(stage, destination, *, before_retry=None):
    """Retry only transient WinError 5 on an unchanged owned directory.

    A real descendant FindFirstFileW scan can temporarily prevent an ancestor
    rename. This one-second local bound stays inside the caller's operation
    budget. No retry changes permissions, removes files, replaces a target, or
    runs after the native rename succeeds. Permanent errors retain their first
    native exception; a caller's cancellation/admission error takes precedence.
    """
    if os.name != 'nt':
        raise RuntimeError('The Windows rename boundary requires Windows.')
    if before_retry is not None and not callable(before_retry):
        raise TypeError('A publication retry guard must be callable.')
    stage, destination = Path(stage), Path(destination)

    def ordinary(path, *, directory=False):
        info = path.lstat()
        kind = stat.S_ISDIR if directory else lambda mode: stat.S_ISDIR(mode) or stat.S_ISREG(mode)
        if (not kind(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & 0x400 or not info.st_ino):
            raise ValueError('A publication path is not an ordinary identified local path.')
        return info

    def parent_identity(path):
        info = ordinary(path, directory=True)
        return info.st_dev, info.st_ino

    def stage_identity():
        info = ordinary(stage)
        return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns,
                getattr(info, 'st_birthtime_ns', info.st_ctime_ns), info.st_nlink)

    source_parent = parent_identity(stage.parent)
    target_parent = parent_identity(destination.parent)
    admitted = stage_identity()
    is_directory = stat.S_ISDIR(admitted[2])
    first_error = None
    deadline = None
    for attempt in range(_WINDOWS_RENAME_ATTEMPTS):
        if first_error is not None:
            if time.monotonic() >= deadline:
                raise first_error
            if before_retry is not None:
                before_retry()
        if (parent_identity(stage.parent) != source_parent
                or parent_identity(destination.parent) != target_parent
                or stage_identity() != admitted):
            raise ValueError('Publication stage or parents changed during the native rename.')
        try:
            destination.lstat()
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError('The publication destination already exists.')
        if first_error is not None and time.monotonic() >= deadline:
            raise first_error
        try:
            os.rename(stage, destination)
        except PermissionError as error:
            if not is_directory or getattr(error, 'winerror', None) != 5:
                raise
            if first_error is None:
                first_error = error
                deadline = time.monotonic() + _WINDOWS_RENAME_SECONDS
            remaining = deadline - time.monotonic()
            if attempt + 1 == _WINDOWS_RENAME_ATTEMPTS or remaining <= 0:
                raise first_error
            time.sleep(min(_WINDOWS_RENAME_PAUSE, remaining))
        else:
            return  # Exact commit point: do not introduce a fallible post-move action.
    raise AssertionError('The bounded Windows rename did not terminate.')


def publish_directory_no_replace(stage, destination):
    """Publish a complete tree without replacing even an empty destination.

    Fail closed where the operating system has no supported exclusive rename.
    No durability operation follows the rename here, so errors cannot hide a
    successful commit. The caller separately syncs the destination's parent.
    """
    if os.name == 'nt':
        # Keep native no-replace semantics while an owned scanner closes.
        _windows_rename_no_replace(stage, destination)
        return
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith('linux'):
        operation = getattr(library, 'renameat2', None)
        if operation is None:
            raise RuntimeError('Atomic no-replace directory publication is unavailable.')
        operation.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                              ctypes.c_char_p, ctypes.c_uint]
        operation.restype = ctypes.c_int
        failed = operation(-100, os.fsencode(stage), -100, os.fsencode(destination), 1)
    elif sys.platform == 'darwin':
        operation = getattr(library, 'renamex_np', None)
        if operation is None:
            raise RuntimeError('Atomic no-replace directory publication is unavailable.')
        operation.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        operation.restype = ctypes.c_int
        failed = operation(os.fsencode(stage), os.fsencode(destination), 4)
    else:
        raise RuntimeError('Atomic no-replace directory publication is unavailable on this platform.')
    if failed:
        code = ctypes.get_errno()
        if code in (errno.EEXIST, errno.ENOTEMPTY):
            raise FileExistsError('The destination already exists.')
        raise OSError(code, 'Atomic directory publication failed.')


def publish_file_no_replace(stage, destination):
    """Publish a complete staged file with the same exclusive rename primitive.

    Callers must stage on the destination filesystem and validate their paths.
    Returning is the commit point, as for directory publication.
    """
    return publish_directory_no_replace(stage, destination)
