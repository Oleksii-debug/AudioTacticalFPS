"""Small bounded local-file primitives for publisher-controlled client state.

Parents must be private, stable local directories. These checks reject link and
reparse redirection; they do not claim to defeat an administrator replacing the
running application or its trusted configuration.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile
import unicodedata


class TrustError(ValueError):
    pass


class BusyError(TrustError):
    pass


def component(value: str) -> str:
    if (not isinstance(value, str) or not value or len(value) > 240
            or value in ('.', '..') or value[-1] in ' .'
            or any(unicodedata.category(c) in ('Cc', 'Cs') or c in '/\\:<>"|?*' for c in value)
            or len(value.encode('utf-16-le')) // 2 > 240
            or re.fullmatch(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]',
                            value.partition('.')[0].rstrip(' '), re.I)):
        raise TrustError('Unsafe local filename.')
    return value


def directory(path, *, create=False) -> Path:
    raw = os.fspath(path)
    if raw.startswith(('//', '\\\\')):
        raise TrustError('Use a local directory, without network shares.')
    path = Path(raw).absolute()
    for name in path.parts[1:]:
        component(name)
    for candidate in (*reversed(path.parents), path):
        if os.path.lexists(candidate):
            info = candidate.lstat()
            if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                    or getattr(info, 'st_file_attributes', 0) & 0x400):
                raise TrustError('Directory is linked, redirected, or not a directory.')
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        return directory(path)
    if not path.is_dir():
        raise TrustError('Local directory does not exist.')
    return path


def file_info(path):
    path = Path(path)
    directory(path.parent)
    component(path.name)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400):
        raise TrustError('Expected an ordinary, unlinked local file.')
    return info


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink


def require_snapshot(path, stream, before):
    expected = _publication_stamp(before)
    try:
        unchanged = (_publication_stamp(os.fstat(stream.fileno())) == expected
                     and _publication_stamp(file_info(path)) == expected)
    except FileNotFoundError:
        unchanged = False
    if not unchanged:
        raise TrustError('Local file changed while reading.')


@contextmanager
def owned_stream(fd, mode):
    """Transfer an owned descriptor to a binary stream or close it on failure."""
    try:
        stream = os.fdopen(fd, mode)
    except BaseException:
        os.close(fd)
        raise
    with stream as opened:
        yield opened


@contextmanager
def snapshot_reader(path, before):
    """Open an admitted file without blocking on a substituted FIFO."""
    flags = (os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        raise TrustError('Local file disappeared while opening.') from None
    with owned_stream(fd, 'rb') as opened:
        require_snapshot(path, opened, before)
        yield opened
        require_snapshot(path, opened, before)


def read_bytes(path, maximum=65536) -> bytes:
    path = Path(path)
    before = file_info(path)
    if before.st_size > maximum:
        raise TrustError('Document exceeds its size budget.')
    with snapshot_reader(path, before) as stream:
        raw = stream.read(before.st_size + 1)
        if len(raw) != before.st_size:
            raise TrustError('Local file changed or exceeded its size budget.')
    return raw


def sync_directory(path):
    if os.name == 'posix':
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _object_identity(info):
    return info.st_dev, info.st_ino


def _publication_stamp(info):
    # Windows st_ctime is creation time; use native change time when exposed.
    changed = getattr(info, 'st_changetime_ns', None)
    if changed is None and os.name == 'posix':
        changed = info.st_ctime_ns
    return _identity(info), changed


def _destination_stamp(path):
    if not os.path.lexists(path):
        return None
    return _publication_stamp(file_info(path))


def atomic_write(path, raw: bytes, *, prefix='.trust-', sync_parent=True):
    path = Path(path)
    parent = directory(path.parent)
    component(path.name)
    previous = _destination_stamp(path)
    fd, name = tempfile.mkstemp(prefix=prefix, dir=parent)
    owned = None
    published = False
    try:
        try:
            owned = _object_identity(os.fstat(fd))
        except BaseException:
            os.close(fd)
            raise
        with owned_stream(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            sealed = _publication_stamp(os.fstat(stream.fileno()))
            os.fsync(stream.fileno())
            if os.name == 'posix' and _publication_stamp(os.fstat(stream.fileno())) != sealed:
                raise TrustError('Staged client state changed before publication.')
        # Windows can defer the final last-write timestamp until handle close.
        # Capture the post-close stamp and verify the actual bounded bytes.
        admitted = file_info(name)
        if (_object_identity(admitted) != owned
                or (os.name == 'posix' and _publication_stamp(admitted) != sealed)
                or read_bytes(name, len(raw)) != raw
                or _publication_stamp(file_info(name)) != _publication_stamp(admitted)):
            raise TrustError('Staged client state changed before publication.')
        if _destination_stamp(path) != previous:
            raise TrustError('Client state destination changed before publication.')
        if _publication_stamp(file_info(name)) != _publication_stamp(admitted):
            raise TrustError('Staged client state changed before publication.')
        os.replace(name, path)
        published = True
        if sync_parent:
            sync_directory(parent)
    finally:
        # Do not unlink a substituted object or revisit the staging name after commit.
        if not published:
            try:
                remaining = os.lstat(name)
            except FileNotFoundError:
                pass
            else:
                if owned is not None and _object_identity(remaining) == owned:
                    os.unlink(name)


def json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=True, allow_nan=False,
                      sort_keys=True, separators=(',', ':')).encode('ascii')


def json_value(raw: bytes, *, maximum=65536):
    if not isinstance(raw, bytes) or len(raw) > maximum:
        raise TrustError('Document exceeds its size budget.')
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise TrustError('Duplicate JSON field.')
            result[key] = value
        return result
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise TrustError('Non-finite JSON.')
        return number
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs,
                          parse_float=finite_float,
                          parse_constant=lambda value: (_ for _ in ()).throw(TrustError('Non-finite JSON.')))
    except TrustError:
        raise
    except (ValueError, RecursionError):
        raise TrustError('Invalid UTF-8 JSON document.') from None


@contextmanager
def locked(root, name='.trust.lock'):
    component(name)
    root = directory(root, create=True)
    path = root / name
    before = file_info(path) if os.path.lexists(path) else None
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
                 | getattr(os, 'O_NONBLOCK', 0), 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, 'st_file_attributes', 0) & 0x400):
            raise TrustError('Unsafe client lock.')
        identity = _object_identity(info)
        if ((before is not None and _object_identity(before) != identity)
                or _object_identity(file_info(path)) != identity):
            raise TrustError('Client lock changed while opening.')
        if not info.st_size:
            os.write(fd, b'0')
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise BusyError('Another trusted-client operation is running.') from None
        if _object_identity(file_info(path)) != identity:
            raise TrustError('Client lock changed while acquiring.')
        yield root
    finally:
        os.close(fd)
