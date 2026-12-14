"""Shared bounded local input for bibliography imports and custom CSL styles."""
import os
from pathlib import Path, PureWindowsPath
import stat

from ..native_file_metadata import identity_timestamp_ns, stream_change_time
from .academic_library import MAX_IMPORT_BYTES


def _linked(info):
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, 'st_file_attributes', 0) &
                 getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)))


def _state(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, identity_timestamp_ns(info))


def _local_path(path, label):
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw:
        raise ValueError(f'Choose a local {label} file, without a network or device path.')
    normalized = raw.replace('\\', '/')
    if normalized.startswith(('//', '/??/')):
        raise ValueError(f'Choose a local {label} file, without a network or device path.')
    # pathlib discards terminal separators and dot components. Win32 also
    # trims trailing spaces and dots, potentially selecting another file.
    if normalized.rsplit('/', 1)[-1] in ('', '.', '..'):
        raise ValueError(f'Choose a local {label} filename, not a folder or alias.')
    windows = PureWindowsPath(raw)
    native = Path(raw)
    parts = [part for part in windows.parts if part != windows.anchor]
    parts.extend(part for part in native.parts if part != native.anchor)
    if (windows.drive and (len(windows.drive) != 2 or windows.drive[1] != ':'
                          or windows.drive[0] not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
                          or not windows.root)
            or (os.name == 'nt' and windows.root and not windows.drive)
            or any(PureWindowsPath(part).is_reserved() or ':' in part
                   or (part != '..' and part.rstrip(' .') != part)
                   or any(char in '<>"/\\|?*' or ord(char) < 32
                          or 127 <= ord(char) < 160 or 0xD800 <= ord(char) <= 0xDFFF
                          for char in part) for part in parts)):
        raise ValueError(f'Choose a local {label} filename without Windows devices, alternate streams or trailing dots/spaces.')
    requested = native.absolute()
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        if requested.drive.startswith('\\\\'):
            raise ValueError(f'Choose a {label} file on a local drive.')
        drive_type = ctypes.WinDLL('kernel32', use_last_error=True).GetDriveTypeW
        drive_type.argtypes, drive_type.restype = [wintypes.LPCWSTR], wintypes.UINT
        if drive_type(requested.anchor) not in (2, 3, 5, 6):
            raise ValueError(f'Choose a {label} file on an available local drive.')
    for parent in reversed(requested.parents):
        info = parent.lstat()
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError(f'Choose a local {label} file without links or Windows reparse points.')
    return requested


def read_local_metadata_file(path, *, max_bytes, label, size_message,
                             check_cancelled=lambda: None):
    """Admit one regular file, with two bounded observations of its bytes.

    Path and handle observations detect ordinary replacement or mutation.
    They are not a native filesystem sandbox or a snapshot of hostile writes.
    """
    check_cancelled()
    requested = _local_path(path, label)
    check_cancelled()
    before = requested.lstat()
    check_cancelled()
    if _linked(before) or not stat.S_ISREG(before.st_mode):
        raise ValueError(f'Choose a regular local {label} file.')
    if before.st_size > max_bytes:
        raise ValueError(size_message)
    flags = (os.O_RDONLY | getattr(os, 'O_BINARY', 0) |
             getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOFOLLOW', 0))
    descriptor = os.open(requested, flags)
    # Keep descriptor ownership explicit even if the buffered wrapper fails.
    try:
        check_cancelled()
        source = os.fdopen(descriptor, 'rb', closefd=False)
        try:
            check_cancelled()
            info = os.fstat(source.fileno())
            check_cancelled()
            if _linked(info) or _state(info) != _state(before):
                raise ValueError(f'The {label} file changed before reading. Choose it again.')
            native_before = stream_change_time(source)
            check_cancelled()
            chunks = []
            remaining = before.st_size + 1
            while remaining:
                check_cancelled()
                size = min(65536, remaining)
                block = source.read(size)
                check_cancelled()
                if not block:
                    break
                chunks.append(block)
                remaining -= len(block)
                if len(block) < size:
                    break
            data = b''.join(chunks)
            del chunks
            check_cancelled()
            if len(data) > max_bytes:
                raise ValueError(size_message)
            if (len(data) != before.st_size or _state(os.fstat(source.fileno())) != _state(before)
                    or stream_change_time(source) != native_before):
                raise ValueError(f'The {label} file changed while reading. Choose it again.')
            # Windows timestamps (including native change time) may not distinguish
            # a rapid same-size rewrite. Compare a second bounded observation on the
            # same descriptor, bypassing the first read's buffered data. No reopen.
            check_cancelled()
            os.lseek(source.fileno(), 0, os.SEEK_SET)
            check_cancelled()
            expected = memoryview(data)
            offset = 0
            while offset < len(expected):
                check_cancelled()
                chunk = os.read(source.fileno(), min(65536, len(expected) - offset))
                check_cancelled()
                if not chunk or chunk != expected[offset:offset + len(chunk)]:
                    raise ValueError(f'The {label} file changed while reading. Choose it again.')
                offset += len(chunk)
            check_cancelled()
            extra = os.read(source.fileno(), 1)
            check_cancelled()
            if (extra
                    or _state(os.fstat(source.fileno())) != _state(before)
                    or stream_change_time(source) != native_before):
                raise ValueError(f'The {label} file changed while reading. Choose it again.')
            check_cancelled()
            after = requested.lstat()
            check_cancelled()
            if _linked(after) or _state(after) != _state(before):
                raise ValueError(f'The {label} file changed while reading. Choose it again.')
        except BaseException as error:
            try:
                source.close()
            except Exception as cleanup:
                error.add_note('Local metadata stream cleanup also failed; release could not be confirmed.')
            raise
        else:
            source.close()
    except BaseException as error:
        # Do not let a secondary descriptor-close failure replace the read or
        # cancellation failure. Never retry close: the descriptor may already
        # have been released and reused by another thread.
        try:
            os.close(descriptor)
        except BaseException as cleanup:
            # Keep the established first-failure identity, including cancellation.
            # Record the secondary control/cleanup class without private details.
            error.add_note('Local metadata descriptor cleanup also failed; '
                           f'release could not be confirmed ({type(cleanup).__name__}).')
        raise
    else:
        os.close(descriptor)
    check_cancelled()
    return data


def read_bibliography_file(path):
    return read_local_metadata_file(path, max_bytes=MAX_IMPORT_BYTES,
                                    label='bibliography',
                                    size_message='Import files must be at most 8 MiB. '
                                                 'Split this bibliography into smaller files.')
