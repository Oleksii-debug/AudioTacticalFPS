"""Compact verification receipts for every byte of a completed local backup.

The producer's trusted manifest hash identifies the backup. A second streamed
tree digest binds all files and directories, so resumed jobs cannot mistake an
unchanged manifest for an unchanged database or retained original. No backup is
executed, restored, or modified while a receipt is captured or checked.
"""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

from ..audio.jobs import _close_stage_resource, _windows_drive_type
from ..native_file_metadata import (identity_timestamp_ns, open_snapshot_descriptor,
                                    stream_change_time)


_SHA = re.compile(r'[0-9a-f]{64}')
_SCHEMA = 'carr-backup-receipt/1'


def _digest(value):
    if not isinstance(value, str) or _SHA.fullmatch(value) is None:
        raise ValueError('A saved SHA256 is required for this backup.')
    return value


def _positive(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f'{name} must be a positive integer.')
    return value


def _plain(path, *, directory=False):
    value = path.lstat()
    if (stat.S_ISLNK(value.st_mode) or getattr(value, 'st_file_attributes', 0) & 0x400
            or not (stat.S_ISDIR(value.st_mode) if directory else stat.S_ISREG(value.st_mode))):
        raise ValueError('Backup receipts require ordinary local files and directories.')
    return value


def _root(value):
    path = Path(value).expanduser().absolute()
    if str(value).startswith(('\\\\', '//')) or '://' in str(value):
        raise ValueError('Choose a local backup directory.')
    if str(path).startswith(('\\\\', '//')):
        raise ValueError('Choose a local backup directory.')
    if sys.platform == 'win32' and _windows_drive_type(path.anchor) == 4:
        raise ValueError('Choose a local backup directory, without mapped network drives.')
    for part in (path, *path.parents):
        _plain(part, directory=True)
    return path


def _stamp(value):
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size,
            value.st_mtime_ns, identity_timestamp_ns(value))


@contextmanager
def _open_pinned(path, stamp):
    """Admit the actual file descriptor before wrapping it, and always close it."""
    flags = (os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0))
    # Use the same handle for both protected admission and byte reads. On
    # Windows this denies concurrent write/delete sharing; POSIX retains
    # nonblocking/no-follow admission and the existing identity checks.
    fd = open_snapshot_descriptor(path, flags)
    with _close_stage_resource(fd, label='Backup receipt descriptor', close=os.close):
        if _stamp(os.fstat(fd)) != stamp:
            raise ValueError('The backup tree changed during verification.')
        # The descriptor remains ours even if wrapping or stream close fails.
        # Neither cleanup error may replace a cancellation or rejected input.
        stream = os.fdopen(fd, 'rb', closefd=False)
        with _close_stage_resource(stream, label='Backup receipt stream'):
            yield stream


def _native_pin(path):
    """A bounded final read handle pin; Windows ChangeTime is not creation time."""
    before = _plain(path)
    with _open_pinned(path, _stamp(before)) as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError('The backup tree changed during verification.')
        native = stream_change_time(stream)
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError('The backup tree changed during verification.')
    if _stamp(_plain(path)) != _stamp(before):
        raise ValueError('The backup tree changed during verification.')
    return _stamp(before) + (native,)


def _quiet_content(path, stamp, expected, native_pin):
    """Re-attest recorded bytes after the last external cancellation callback."""
    digest, remaining = sha256(), stamp[3]
    with _open_pinned(path, stamp) as stream:
        if (_stamp(os.fstat(stream.fileno())) != stamp
                or stream_change_time(stream) != native_pin[-1]):
            raise ValueError('The backup tree changed during verification.')
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            if not block or len(block) > remaining:
                raise ValueError('The backup tree changed during verification.')
            digest.update(block)
            remaining -= len(block)
        if (stream.read(1) or digest.hexdigest() != expected
                or _stamp(os.fstat(stream.fileno())) != stamp
                or stream_change_time(stream) != native_pin[-1]):
            raise ValueError('The backup tree changed during verification.')


def _final_pins(observed, native_pins):
    """No external callback after this finite final namespace/payload pass."""
    for path, (is_directory, stamp, expected) in observed.items():
        try:
            if _stamp(_plain(path, directory=is_directory)) != stamp:
                raise ValueError('The backup tree changed during verification.')
            if not is_directory:
                # Even native timestamps can repeat on a rapid Windows rewrite.
                # This final quiet pass costs one additional bounded read of
                # every recorded byte; no caller code can alter an earlier
                # attestation while later entries are checked.
                _quiet_content(path, stamp, expected, native_pins[path])
                if _native_pin(path) != native_pins[path]:
                    raise ValueError('The backup tree changed during verification.')
                continue
            names = []
            with _close_stage_resource(os.scandir(path), label='Backup receipt directory scanner') as entries:
                for entry in entries:
                    if len(names) >= len(expected):
                        raise ValueError('The backup tree changed during verification.')
                    names.append(entry.name)
            if (tuple(sorted(names)) != expected
                    or _stamp(_plain(path, directory=True)) != stamp):
                raise ValueError('The backup tree changed during verification.')
        except (InterruptedError, TimeoutError):
            raise
        except OSError:
            raise ValueError('The backup tree changed during verification.') from None


@dataclass(frozen=True)
class BackupReceipt:
    manifest_sha256: str
    tree_sha256: str
    total_bytes: int
    files: int
    directories: int
    schema: str = _SCHEMA

    def __post_init__(self):
        if self.schema != _SCHEMA:
            raise ValueError('Unsupported backup receipt.')
        _digest(self.manifest_sha256)
        _digest(self.tree_sha256)
        _positive(self.total_bytes, 'Backup bytes')
        _positive(self.files, 'Backup files')
        if type(self.directories) is not int or self.directories < 0:
            raise ValueError('Invalid backup directory count.')

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if type(value) is not dict or set(value) != {
                'schema', 'manifest_sha256', 'tree_sha256', 'total_bytes', 'files', 'directories'}:
            raise ValueError('Invalid backup receipt fields.')
        return cls(**value)


def capture_backup_receipt(directory, manifest_sha256, *, max_bytes, max_files,
                           cancelled=lambda: False):
    """Hash a complete backup within the approved byte/file budget.

    The caller stages the existing backup service's output and enforces this
    receipt before publication. Its snapshot creation retains the existing
    backup service's separate working-space limits. This scan independently
    validates the resulting artifact and keeps job checkpoint size constant.
    """
    _digest(manifest_sha256)
    _positive(max_bytes, 'Backup byte budget')
    _positive(max_files, 'Backup file budget')
    if not callable(cancelled):
        raise ValueError('A cancellation handler is required.')
    if cancelled():
        raise InterruptedError('Backup verification was cancelled.')
    root = _root(directory)
    aggregate = sha256()
    total = files = directories = visited = 0
    found_manifest = False
    observed = {}
    native_pins = {}

    def check():
        if cancelled():
            raise InterruptedError('Backup verification was cancelled.')

    def add(kind, relative, size=0, digest=''):
        raw = json.dumps([kind, relative, size, digest], ensure_ascii=False,
                         separators=(',', ':')).encode('utf-8')
        aggregate.update(len(raw).to_bytes(8, 'big'))
        aggregate.update(raw)

    def walk(path, depth):
        nonlocal total, files, directories, visited, found_manifest
        check()
        if depth > 64:
            raise ValueError('Backup directory nesting exceeds the verification budget.')
        before = _plain(path, directory=True)
        names = []
        with _close_stage_resource(os.scandir(path), label='Backup receipt directory scanner') as entries:
            for entry in entries:
                check()
                visited += 1
                # Bound empty-directory trees too, before allocating a list.
                if visited > max_files * 4 + 1024:
                    raise ValueError('Backup directory entries exceed the verification budget.')
                if '\\' in entry.name or ':' in entry.name:
                    raise ValueError('Backup paths must be portable local paths.')
                names.append(entry.name)
        for name in sorted(names):
            check()
            child = path / name
            relative = child.relative_to(root).as_posix()
            before_file = child.lstat()
            if stat.S_ISDIR(before_file.st_mode):
                _plain(child, directory=True)
                directories += 1
                add('directory', relative)
                walk(child, depth + 1)
                continue
            before_file = _plain(child)
            files += 1
            if files > max_files or total + before_file.st_size > max_bytes:
                raise ValueError('The complete backup exceeds the approved file or byte budget.')
            digest = sha256()
            count = 0
            with _open_pinned(child, _stamp(before_file)) as stream:
                if _stamp(os.fstat(stream.fileno())) != _stamp(before_file):
                    raise ValueError('A backup file changed during verification.')
                native_before = stream_change_time(stream)
                while block := stream.read(min(1024 * 1024, before_file.st_size - count + 1)):
                    check()
                    count += len(block)
                    if total + count > max_bytes or count > before_file.st_size:
                        raise ValueError('The complete backup exceeds its approved budget or changed while reading.')
                    digest.update(block)
                if (_stamp(os.fstat(stream.fileno())) != _stamp(before_file)
                        or stream_change_time(stream) != native_before):
                    raise ValueError('A backup file changed during verification.')
            if count != before_file.st_size or _stamp(_plain(child)) != _stamp(before_file):
                raise ValueError('A backup file changed during verification.')
            total += count
            checksum = digest.hexdigest()
            if relative == 'manifest.json':
                found_manifest = True
                if checksum != manifest_sha256:
                    raise ValueError('The backup manifest differs from the producer receipt.')
            add('file', relative, count, checksum)
            observed[child] = (False, _stamp(before_file), checksum)
            native_pins[child] = _stamp(before_file) + (native_before,)
        if _stamp(_plain(path, directory=True)) != _stamp(before):
            raise ValueError('The backup directory changed during verification.')
        observed[path] = (True, _stamp(before), tuple(sorted(names)))

    walk(root, 0)
    # Re-attest earlier entries after later files have been scanned. Directory
    # timestamps alone do not reveal in-place edits to an already hashed file.
    for path, (is_directory, stamp, expected) in observed.items():
        check()
        try:
            if _stamp(_plain(path, directory=is_directory)) != stamp:
                raise ValueError('The backup tree changed during verification.')
            if is_directory:
                names = []
                with _close_stage_resource(os.scandir(path), label='Backup receipt directory scanner') as entries:
                    for entry in entries:
                        check()
                        if len(names) >= len(expected):
                            raise ValueError('The backup tree changed during verification.')
                        names.append(entry.name)
                if tuple(sorted(names)) != expected:
                    raise ValueError('The backup tree changed during verification.')
                continue
            # Windows can retain a timestamp across rapid same-size writes.
            # A second bounded content check must therefore attest bytes too.
            digest, count = sha256(), 0
            with _open_pinned(path, stamp) as stream:
                if (_stamp(os.fstat(stream.fileno())) != stamp
                        or stream_change_time(stream) != native_pins[path][-1]):
                    raise ValueError('The backup tree changed during verification.')
                while block := stream.read(min(1024 * 1024, stamp[3] - count + 1)):
                    check()
                    count += len(block)
                    if count > stamp[3]:
                        raise ValueError('The backup tree changed during verification.')
                    digest.update(block)
                if (_stamp(os.fstat(stream.fileno())) != stamp
                        or stream_change_time(stream) != native_pins[path][-1]):
                    raise ValueError('The backup tree changed during verification.')
            if (count != stamp[3] or digest.hexdigest() != expected
                    or _stamp(_plain(path)) != stamp):
                raise ValueError('The backup tree changed during verification.')
        except (InterruptedError, TimeoutError):
            raise
        except OSError:
            raise ValueError('The backup tree changed during verification.') from None
    check()
    if not found_manifest:
        raise ValueError('A completed backup manifest is required.')
    _final_pins(observed, native_pins)
    return BackupReceipt(manifest_sha256, aggregate.hexdigest(), total, files, directories)


def verify_backup_receipt(directory, receipt, *, max_bytes, max_files, cancelled=lambda: False):
    expected = receipt if isinstance(receipt, BackupReceipt) else BackupReceipt.from_dict(receipt)
    actual = capture_backup_receipt(directory, expected.manifest_sha256,
        max_bytes=max_bytes, max_files=max_files, cancelled=cancelled)
    if actual != expected:
        raise ValueError('A completed backup changed; its database and sources must be reviewed before resuming.')
    return actual
