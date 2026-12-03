"""Adapt the existing local-file and publication contracts for resource records.

The broker owns only policy and transient lease metadata. This module does not
introduce a second job store or weaken the existing local path checks.
"""
import os
from pathlib import Path
import stat
import sys
import tempfile
import time

from ..audio import jobs
from ..audio.model_manifest import local_path as _asset_path

MAX_JSON_BYTES = 32 * 1024 * 1024


def local_path(value, *, root=None, exists=False):
    path = _asset_path(value, must_exist=exists)
    ancestor = path if path.is_dir() else path.parent
    while not os.path.lexists(ancestor):
        ancestor = ancestor.parent
    jobs.checked_directory(ancestor)
    if os.path.lexists(path):
        regular(path, directory=path.is_dir())
    if root is not None and not path.is_relative_to(jobs.checked_directory(root)):
        raise ValueError('The resource record is outside the selected directory.')
    return path


def regular(path, *, directory=False):
    path = Path(path)
    if directory:
        return jobs.checked_directory(path).lstat()
    info = jobs.regular_file(path)
    if sys.platform == 'win32' and (info.st_dev, info.st_ino, info.st_nlink) == (0, 0, 0):
        # CPython can fall back to directory-entry attributes when its Windows
        # metadata open conflicts with another handle. Those zero identities
        # are unverified, not proof of an alias or an absent file. Reuse the
        # shared, non-following attribute handle before applying the same checks.
        descriptor = jobs._windows_descriptor(path, 0x80)  # FILE_READ_ATTRIBUTES
        with jobs._close_stage_resource(descriptor, label='Resource metadata descriptor', close=os.close):
            info = os.fstat(descriptor)
            if (not stat.S_ISREG(info.st_mode)
                    or getattr(info, 'st_file_attributes', 0) & 0x400):
                raise ValueError('Expected a regular local resource file without reparse points.')
    if info.st_nlink != 1:
        raise ValueError('Resource records must not have hard-link aliases.')
    return info


def read_json(path, *, limit=MAX_JSON_BYTES):
    if type(limit) is not int or not 1 <= limit <= MAX_JSON_BYTES:
        raise ValueError('Invalid resource record size limit.')
    path = local_path(path, exists=True)
    regular(path)
    return jobs.read_json(path, limit=limit)


def sync_directory(path):
    return jobs._sync_directory(jobs.checked_directory(path))


def _record_identity(path):
    """Bind retries to the original record, including its absence."""
    try:
        info = regular(path)
    except FileNotFoundError:
        return None
    return (*jobs.file_identity(info), info.st_mode, info.st_nlink)


def _replace_state(stage, destination, *, expected_stage_identity=None,
                   expected_parent_identity=None, expected_target_identity=...):
    """Use the canonical JSON publisher and retry only unchanged records."""
    initial_stage = _record_identity(stage)
    initial_target = _record_identity(destination)
    if initial_stage is None:
        raise FileNotFoundError(stage)
    if expected_stage_identity is not None and initial_stage != expected_stage_identity:
        raise ValueError('Resource publication stage changed before replacement.')
    if expected_target_identity is not ... and initial_target != expected_target_identity:
        raise ValueError('Resource publication target changed before replacement.')
    delays = iter((0.01, 0.02, 0.04, 0.08, 0.16, 0.32))
    while True:
        if (_record_identity(stage) != initial_stage
                or _record_identity(destination) != initial_target):
            raise ValueError('Resource record changed before publication retry.')
        try:
            jobs.replace_json_file(stage, destination, expected_stage_identity=initial_stage,
                                   expected_parent_identity=expected_parent_identity,
                                   expected_target_identity=initial_target)
            return
        except PermissionError as exc:
            delay = next(delays, None)
            if getattr(exc, 'winerror', None) not in (5, 32, 33) or delay is None:
                raise
            time.sleep(delay)


def atomic_json(path, value, *, replace=False, expected_target_identity=...):
    path = local_path(path)
    parent = jobs.checked_directory(path.parent, create=True)
    if os.path.lexists(path):
        regular(path)
        if not replace:
            raise FileExistsError(path)
    target_identity = _record_identity(path) if replace else None
    if expected_target_identity is not ... and target_identity != expected_target_identity:
        raise ValueError('Resource publication target changed after reservation selection.')
    raw = jobs._json_bytes(value)
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('The resource record exceeds its JSON budget.')
    parent_info = parent.lstat()
    parent_identity = (parent_info.st_dev, parent_info.st_ino)
    descriptor, name = tempfile.mkstemp(prefix='.pending-', dir=parent)
    stage = Path(name)
    owner = None
    primary = None
    try:
        # Retain descriptor ownership even if constructing the stream fails.
        with jobs._close_stage_resource(descriptor, label='Staging descriptor', close=os.close):
            info = os.fstat(descriptor)
            owner = (info.st_dev, info.st_ino)
            with jobs._close_stage_resource(os.fdopen(descriptor, 'wb', closefd=False),
                    label='Staging stream') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        admitted = jobs._admit_json_stage(stage, owner, raw)
        if replace:
            _replace_state(stage, path, expected_stage_identity=admitted,
                           expected_parent_identity=parent_identity,
                           expected_target_identity=target_identity)
            sync_directory(parent)
        else:
            jobs.publish_noreplace(stage, path, expected_stage_identity=admitted,
                                   expected_parent_identity=parent_identity)
    except BaseException as error:
        primary = error
        raise
    finally:
        jobs._finish_owned_stage(stage, owner, parent_identity, primary)
    return path
