"""Parent-owned short private LibreOffice profile for supported Windows Python.

The original snapshot and publication stay in the selected output directory.
Only the runtime profile can be staged in a shorter, verified local temp root.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from ..audio.jobs import checked_directory
from ..data_paths import guard_data_directory
from .models import ConversionError

PROFILE_BYTES = 64 * 1024**2
_PREFIX = 'r10p-'


def short_profile_root():
    # tempfile.mkdtemp uses mode 0o700. Windows private mkdir ACLs are
    # supported by CPython 3.13 and the 3.12.4 / 3.11.10 backports.
    # https://docs.python.org/3.11/library/os.html#os.mkdir
    version = sys.version_info
    private_mkdir = (version >= (3, 13)
        or version[:2] == (3, 12) and version >= (3, 12, 4)
        or version[:2] == (3, 11) and version >= (3, 11, 10))
    if os.name != 'nt' or not private_mkdir:
        return None
    try:
        return checked_directory(guard_data_directory(tempfile.gettempdir(),
            purpose='private LibreOffice profile'))
    except (OSError, ValueError, RuntimeError):
        return None


def _identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino


def check_profile(path, identity):
    try:
        resolved = checked_directory(path)
        if resolved != path or _identity(resolved) != tuple(identity):
            raise ConversionError('Private LibreOffice profile was replaced.')
    except (OSError, ValueError, RuntimeError) as exc:
        raise ConversionError('Private LibreOffice profile identity is invalid.') from exc
    return resolved


@contextmanager
def separate_profile(root, stage):
    """Own and clean the profile in the parent, after its worker family stops."""
    if root is None:
        yield None
        return
    root = checked_directory(root)
    stage = checked_directory(stage)
    if root != short_profile_root():
        raise ConversionError('The selected short LibreOffice profile root changed.')
    projected = root / (_PREFIX + '0' * 8)
    if (root.is_relative_to(stage)
            or len(projected.as_uri()) >= len((stage / 'libreoffice-profile').as_uri())):
        yield None
        return
    if shutil.disk_usage(root).free < PROFILE_BYTES:
        raise ConversionError('Not enough free disk for the private LibreOffice profile.')
    path = None
    identity = None
    primary = None
    try:
        path = Path(tempfile.mkdtemp(prefix=_PREFIX, dir=root))
        identity = _identity(path)
        check_profile(path, identity)
        yield dict(path=str(path), identity=list(identity))
    except BaseException as exc:
        primary = exc
        raise
    finally:
        if path is not None and identity is not None:
            # Never recursively delete a replacement or a substituted reparse point.
            try:
                check_profile(path, identity)
                shutil.rmtree(path)
            except BaseException as cleanup_error:
                if primary is None:
                    raise
                if isinstance(cleanup_error, Exception) or isinstance(
                        primary, (KeyboardInterrupt, SystemExit, GeneratorExit)):
                    if cleanup_error is not primary:
                        primary.add_note(
                            'Private LibreOffice profile cleanup also failed: '
                            + type(cleanup_error).__name__
                        )
                else:
                    if cleanup_error is not primary:
                        cleanup_error.add_note(
                            'Private LibreOffice profile operation also failed: '
                            + type(primary).__name__
                        )
                    raise
        elif path is not None and primary is not None:
            # Without a captured identity, preserving the path is safer than
            # recursively deleting a directory that could have been replaced.
            primary.add_note(
                'Private LibreOffice profile cleanup skipped because ownership identity was not established.'
            )


def admit_profile(receipt, stage):
    """A worker may use only the exact empty parent-owned local temp directory."""
    if (type(receipt) is not dict or set(receipt) != {'path', 'identity'}
            or type(receipt['path']) is not str
            or type(receipt['identity']) is not list or len(receipt['identity']) != 2
            or any(type(value) is not int or value < 0 for value in receipt['identity'])):
        raise ConversionError('Invalid private LibreOffice profile receipt.')
    path = Path(receipt['path'])
    root = short_profile_root()
    if (root is None or not path.is_absolute() or path.parent != root
            or not re.fullmatch(r'r10p-[a-z0-9_]{8}', path.name)
            or path.is_relative_to(stage) or stage.is_relative_to(path)):
        raise ConversionError('Private LibreOffice profile is outside its permitted staging root.')
    identity = tuple(receipt['identity'])
    check_profile(path, identity)
    if next(path.iterdir(), None) is not None:
        raise ConversionError('Private LibreOffice profile staging is not empty.')
    return path, identity
