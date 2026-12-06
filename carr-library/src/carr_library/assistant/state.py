"""Atomic JSON checkpoints; OS locks release on crash and are not backup data."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import stat
from threading import get_ident
from uuid import uuid4

from filelock import FileLock, Timeout
from .models import canonical, local_path
from .validation import decode_state_json, validate_job, validate_control
from ..ingest.writer_guard import WriterBusy, exclusive_writer
from ..audio.jobs import (
    _admit_json_stage, _close_stage_resource, _finish_owned_stage, _open_json_file,
    _replacement_identity, _sync_directory, read_json_bytes, replace_json_file,
)
from ..native_file_metadata import identity_timestamp_ns, stream_change_time

MAX_JOBS = 1000
MAX_JOB_BYTES = 64 * 1024 * 1024
MAX_CONTROL_BYTES = 1024


@dataclass
class _HeldGuard:
    path: Path
    process: int
    thread: int
    active: bool = True


_held_guards = ContextVar('carr_assistant_native_guards', default=())


@contextmanager
def _native_guard(path, *, snapshot=False):
    """A snapshot may borrow only this process/thread's actual live lock."""
    path = local_path(path, must_exist=False)
    regular(path, missing=True)
    current = _held_guards.get()
    if snapshot and any(held.active and held.path == path
                        and held.process == os.getpid()
                        and held.thread == get_ident() for held in current):
        yield
        return
    try:
        acquired = FileLock(path, mode=0o600).acquire(timeout=0)
    except Timeout as exc:
        raise RuntimeError('This assistant job is already running or its state is being saved. Retry after the active operation stops.') from exc
    with acquired:
        held = _HeldGuard(path, os.getpid(), get_ident())
        token = _held_guards.set((*current, held))
        try:
            yield
        finally:
            held.active = False
            _held_guards.reset(token)


def _job_guard(directory, identity, *, snapshot=False):
    if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{32}', identity):
        raise ValueError('Invalid assistant job identity.')
    return _native_guard(local_path(directory) / (identity + '.lock'), snapshot=snapshot)


def snapshot_job_guard(directory, identity):
    """Snapshot one job, borrowing a live same-thread execution lock if held."""
    return _job_guard(directory, identity, snapshot=True)


def state_write_guard(directory):
    """Short publication guard shared by job saves, controls and backups."""
    return _native_guard(local_path(directory) / '.state.lock')


class PublicationBusy(WriterBusy, RuntimeError):
    """A checkpoint publication is blocked by the shared native writer guard."""


@contextmanager
def _publication_guard(directory, writer_root):
    """One publication protocol: application writer, then assistant state lock."""
    try:
        with exclusive_writer(writer_root), state_write_guard(directory):
            yield
    except WriterBusy as exc:
        raise PublicationBusy(
            "This assistant state is being saved or another library writer is active. "
            "Retry after the active operation stops.") from exc


def now():
    return datetime.now(timezone.utc).isoformat()


def regular(path, *, missing=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing:
            return None
        raise
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Assistant state must use private regular files.')
    return info


def atomic_json(path, value):
    path = Path(path)
    local_path(path.parent)
    parent = path.parent.stat()
    parent_identity = (parent.st_dev, parent.st_ino)
    previous = regular(path, missing=True)
    target_identity = _replacement_identity(previous) if previous is not None else None
    payload = (canonical(value) + '\n').encode('utf-8')
    if len(payload) > MAX_JOB_BYTES:
        raise ValueError('Assistant checkpoint exceeds the storage budget.')
    temporary = path.with_name('.' + path.name + '.' + uuid4().hex + '.tmp')
    owner = None
    primary = None
    try:
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        # Retain descriptor ownership even when the stream cannot be allocated.
        with _close_stage_resource(fd, label='Assistant checkpoint descriptor', close=os.close):
            created = os.fstat(fd)
            owner = (created.st_dev, created.st_ino)
            with _close_stage_resource(os.fdopen(fd, 'wb', closefd=False),
                                       label='Assistant checkpoint stream') as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
        admitted = _admit_json_stage(temporary, owner, payload)
        replace_json_file(temporary, path, expected_stage_identity=admitted,
                          expected_parent_identity=parent_identity,
                          expected_target_identity=target_identity)
        _sync_directory(path.parent)
    except BaseException as error:
        primary = error
        raise
    finally:
        _finish_owned_stage(temporary, owner, parent_identity, primary)


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, identity_timestamp_ns(info),
            info.st_mode, info.st_nlink, getattr(info, 'st_file_attributes', 0))


def read_bytes(path, *, maximum=MAX_JOB_BYTES):
    """Read one bounded private checkpoint, rejecting replacement during the read."""
    path = Path(path)
    local_path(path.parent)
    info = regular(path)
    if not 0 < info.st_size <= maximum:
        raise ValueError('Invalid assistant checkpoint size.')
    # Exact backup/approval reads still reject a replaced path, but their
    # read handle must not prevent the legitimate atomic state publisher.
    with _open_json_file(path) as stream:
        if _identity(os.fstat(stream.fileno())) != _identity(info):
            raise ValueError('Assistant checkpoint changed while opening.')
        native_before = stream_change_time(stream)
        raw = stream.read(maximum + 1)
        opened = os.fstat(stream.fileno())
        if stream_change_time(stream) != native_before:
            raise ValueError('Assistant checkpoint changed while reading.')
    if (len(raw) != info.st_size or _identity(opened) != _identity(info)
            or _identity(regular(path)) != _identity(info)):
        raise ValueError('Assistant checkpoint changed while reading.')
    return raw


def read_json(path, *, maximum=MAX_JOB_BYTES):
    """Decode a coherent live checkpoint without locking out its publisher.

    A reader may observe the complete previous version during an atomic save.
    Backup/approval callers retain read_bytes and its exact current-path check.
    """
    path = Path(path)
    local_path(path.parent)
    return decode_state_json(read_json_bytes(path, limit=maximum))


class JobStore:
    def __init__(self, directory, *, writer_root=None):
        self.directory = local_path(directory, must_exist=False)
        self.writer_root = local_path(writer_root) if writer_root is not None else self.directory
        if not self.directory.is_relative_to(self.writer_root):
            raise ValueError('Assistant state must remain inside its writer root.')
        if writer_root is None:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with exclusive_writer(self.writer_root):
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            local_path(self.directory)

    def path(self, identity):
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{32}', identity):
            raise ValueError('Invalid assistant job identity.')
        return self.directory / (identity + '.json')

    def load(self, identity):
        value = read_json(self.path(identity))
        if type(value) is not dict or value.get('id') != identity or value.get('schema') != 'carr-assistant-job/1':
            raise ValueError('Invalid assistant job checkpoint.')
        return validate_job(value, identity=identity)

    def save(self, value):
        # Only publication uses the application guard. Holding it while running
        # tools would deadlock the assistant's own complete-library backup step.
        validate_job(value)
        with _publication_guard(self.directory, self.writer_root):
            value['updated'] = now()
            atomic_json(self.path(value['id']), value)

    @contextmanager
    def lock(self, identity):
        # Execution stays non-reentrant; only its same-owner snapshot may borrow.
        with _job_guard(self.directory, identity):
            yield

    def control(self, identity, command=None):
        path = self.path(identity).with_suffix('.control.json')
        if command is not None:
            if command not in ('run', 'pause', 'cancel'):
                raise ValueError('Invalid assistant control.')
            with _publication_guard(self.directory, self.writer_root):
                # A control is never allowed to outlive a missing/invalid job.
                self.load(identity)
                atomic_json(path, {'command': command})
        if not path.exists():
            return 'run'
        try:
            value = read_json(path, maximum=MAX_CONTROL_BYTES)
        except FileNotFoundError:
            return 'run'  # A resume may clear the stop marker while we observe it.
        return validate_control(value)['command']

    def clear_control(self, identity):
        """Resume using the implicit running state, without a file on every poll."""
        path = self.path(identity).with_suffix('.control.json')
        with _publication_guard(self.directory, self.writer_root):
            self.load(identity)
            if regular(path, missing=True) is not None:
                path.unlink()
                _sync_directory(self.directory)

    def identities(self):
        identities = []
        with os.scandir(self.directory) as entries:
            for count, entry in enumerate(entries, 1):
                if count > MAX_JOBS * 4 + 16:
                    raise ValueError('Assistant checkpoint directory exceeds its entry budget.')
                match = re.fullmatch(r'([0-9a-f]{32})\.json', entry.name)
                if match:
                    identities.append(match[1])
                    if len(identities) > MAX_JOBS:
                        raise ValueError('Too many saved assistant jobs; review the checkpoint directory.')
        return tuple(sorted(identities))
