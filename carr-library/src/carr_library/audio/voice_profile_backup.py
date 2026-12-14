"""Typed backup of inert voice reference versions and revocation tombstones.

Machine-local installed-voice bindings are never included. Uncommitted complete
reference copies are retained as inert recovery inputs; deleted owned copies
are excluded even if their post-revocation cleanup could not finish.
"""
from contextlib import contextmanager
import os
from pathlib import PurePosixPath
import re

from ..backup_files import optional_present
from .jobs import _close_stage_resource, checked_directory
from .voice_profiles import (DIRECTORY, MAX_REFERENCE_BYTES, MAX_SNAPSHOT_BYTES,
    MAX_STATE_BYTES, MAX_VERSIONS, VoiceProfileStore, _cancel, _regular)

MAX_FILES = MAX_VERSIONS + 1
_REFERENCE = re.compile(r'[0-9a-f]{32}\.wav\Z')
_TRANSIENT = re.compile(r'\.(?:checkpoint|publish)-[a-z0-9_]{8}\Z')


def is_state_path(relative):
    if type(relative) is not str or '\\' in relative:
        return False
    parts = PurePosixPath(relative).parts
    return ('/'.join(parts) == relative and parts[:3] == ('state', 'studio', 'voice-profiles')
            and len(parts) == 4 and (parts[3] == 'profiles.json' or _REFERENCE.fullmatch(parts[3]) is not None))


def state_limit(relative):
    if not is_state_path(relative):
        raise ValueError('Unsupported voice profile backup path.')
    return MAX_STATE_BYTES if relative.endswith('/profiles.json') else MAX_REFERENCE_BYTES


def _inventory(store, snapshot, cancelled):
    _cancel(cancelled)
    present = optional_present(store.root)
    _cancel(cancelled)
    if not present:
        if snapshot.sha256 is not None:
            raise ValueError('The voice profile catalog disappeared during backup admission.')
        return ()
    checked_directory(store.root)
    _cancel(cancelled)
    deleted = {ref['filename'] for row in snapshot.profiles for ref in row['pending_delete']}
    result, total = [], 0
    with _close_stage_resource(os.scandir(store.root), label='Voice profile directory scanner') as entries:
        _cancel(cancelled)
        for count, entry in enumerate(entries, 1):
            _cancel(cancelled)
            if count > 2 * MAX_FILES + 2:
                raise ValueError('Voice profile storage exceeds its entry allowance.')
            path = store.root / entry.name
            info = _regular(path)
            _cancel(cancelled)
            if entry.name == '.profiles.lock':
                if info.st_size > 1:
                    raise ValueError('The voice profile lock exceeds its allowance.')
                continue
            if _TRANSIENT.fullmatch(entry.name):
                limit = MAX_STATE_BYTES if entry.name.startswith('.checkpoint-') else MAX_REFERENCE_BYTES
                if info.st_size > limit:
                    raise ValueError('Uncommitted reference staging exceeds its allowance.')
                continue
            relative = path.relative_to(store.library_root).as_posix()
            if not is_state_path(relative) or not 0 < info.st_size <= state_limit(relative):
                raise ValueError('Voice profile storage contains an unsupported or oversized file.')
            if entry.name in deleted:
                continue
            total += info.st_size
            result.append(path)
            if total > MAX_SNAPSHOT_BYTES or len(result) > MAX_FILES:
                raise ValueError('Voice profile backup exceeds its file or byte allowance.')
    _cancel(cancelled)
    if (store.root / 'profiles.json' in result) != (snapshot.sha256 is not None):
        raise ValueError('The voice profile catalog changed during backup admission.')
    return tuple(sorted(result))


def _unchanged(store, snapshot, cancelled):
    _cancel(cancelled)
    current = store.snapshot()
    _cancel(cancelled)
    if current != snapshot:
        raise ValueError('The voice profile catalog changed during backup admission.')


def state_paths(root, *, cancelled=lambda: False):
    _cancel(cancelled)
    store = VoiceProfileStore(root)
    snapshot = store.snapshot()
    paths = _inventory(store, snapshot, cancelled)
    _unchanged(store, snapshot, cancelled)
    return paths


def validate_state_tree(db, root, *, cancelled=lambda: False):
    _cancel(cancelled)
    store = VoiceProfileStore(root)
    snapshot = store.snapshot()
    paths = _inventory(store, snapshot, cancelled)
    available = {path.name for path in paths}
    for profile in snapshot.profiles:
        for row in profile['versions']:
            _cancel(cancelled)
            if row['reference']['filename'] not in available:
                raise ValueError('A saved voice version is missing its exact owned reference.')
            store._verified_version(row, cancelled)
    _unchanged(store, snapshot, cancelled)


@contextmanager
def snapshot_guard(root, *, cancelled=lambda: False):
    _cancel(cancelled)
    store = VoiceProfileStore(root)
    with store.writer(create=False, cancelled=cancelled):
        _cancel(cancelled)
        yield
