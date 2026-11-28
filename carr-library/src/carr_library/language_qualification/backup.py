"""Typed passive language evidence in the existing complete library backup."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import os
import re

from ..audio import jobs as _files
from ..backup_files import optional_present
from .evidence import (EvidenceSnapshot, MAX_STATE_BYTES, RELATIVE_PATH, _check,
    atomic_bytes, encode, local_path, read_json_snapshot, regular, state_lock)

PREFIX = 'state/language-qualification'
FILENAME = 'state/' + RELATIVE_PATH
MAX_FILES = 1
MAX_SNAPSHOT_BYTES = MAX_STATE_BYTES
_TRANSIENT = re.compile(r'\.pending-[A-Za-z0-9_-]{1,100}\Z')


def is_state_path(value):
    return value == FILENAME


def state_limit(value):
    if not is_state_path(value):
        raise ValueError('Unknown file in the reserved language evidence namespace.')
    return MAX_STATE_BYTES


def _namespace(root, cancelled):
    state = root / 'state'
    _check(cancelled)
    if not optional_present(state):
        return None
    regular(local_path(state, root=root, exists=True), directory=True)
    # A case alias must not become an omitted namespace on a different platform.
    with os.scandir(state) as entries:
        for index, entry in enumerate(entries):
            _check(cancelled)
            if index >= 1024:
                raise ValueError('The private state directory exceeds its entry allowance.')
            if entry.name.casefold() == 'language-qualification' and entry.name != 'language-qualification':
                raise ValueError('Use the exact reserved language evidence namespace.')
    directory = state / 'language-qualification'
    if not optional_present(directory):
        return None
    regular(local_path(directory, root=root, exists=True), directory=True)
    return directory


def state_paths(root, *, cancelled=lambda: False):
    root = local_path(root, exists=True)
    directory = _namespace(root, cancelled)
    if directory is None:
        return ()
    paths = []
    with os.scandir(directory) as entries:
        for index, entry in enumerate(entries):
            _check(cancelled)
            if index >= 256:
                raise ValueError('Language evidence directory exceeds its entry allowance.')
            path = local_path(directory / entry.name, root=root, exists=True)
            info = regular(path)
            if entry.name == 'evidence.json':
                if not 0 < info.st_size <= MAX_STATE_BYTES:
                    raise ValueError('Language evidence exceeds its byte allowance.')
                paths.append(path)
            elif entry.name == '.language-evidence.lock':
                if info.st_size not in (0, 1):
                    raise ValueError('Invalid language evidence lock metadata.')
            elif not _TRANSIENT.fullmatch(entry.name) or info.st_size > MAX_STATE_BYTES:
                raise ValueError('Unknown file in the reserved language evidence namespace.')
    _check(cancelled)
    return tuple(paths)


def validate_state_tree(db, root, *, cancelled=lambda: False):
    """Read only typed passive data; no engine, model, lock or review is adopted."""
    for path in state_paths(root, cancelled=cancelled):
        value, _ = read_json_snapshot(path, max_bytes=MAX_STATE_BYTES)
        EvidenceSnapshot.from_dict(value, cancelled=cancelled)
    _check(cancelled)


@contextmanager
def snapshot_guard(root, *, cancelled=lambda: False):
    """The caller already holds the existing library writer, in that order."""
    root = local_path(root, exists=True)
    before = state_paths(root, cancelled=cancelled)
    directory = _namespace(root, cancelled)
    if directory is None:
        yield
        return
    with state_lock(directory, 'language-evidence'):
        if state_paths(root, cancelled=cancelled) != before:
            raise ValueError('Language evidence changed before its backup.')
        yield


def prepare_restored_state(state_root, *, cancelled=lambda: False):
    """Keep all observations/reviews; no restored positive assessment is active."""
    _check(cancelled)
    root = local_path(state_root, exists=True)
    regular(root, directory=True)
    path = root / RELATIVE_PATH
    if not optional_present(path):
        return False
    value, _ = read_json_snapshot(path, max_bytes=MAX_STATE_BYTES)
    snapshot = EvidenceSnapshot.from_dict(value, cancelled=cancelled)
    if snapshot.dormant_through == len(snapshot.reviews):
        return False
    restored = replace(snapshot, revision=snapshot.revision + 1,
                       dormant_through=len(snapshot.reviews))
    _check(cancelled)
    atomic_bytes(path, encode(restored.to_dict()), replace=True)
    return True


def prepare_restored_inventory(stage, entries, *, cancelled=lambda: False):
    """Rewrite only verified private staging bytes, retaining the input backup."""
    entries = tuple(entries)
    selected = [row for row in entries if row['path'] == FILENAME]
    if not selected:
        return entries
    if len(selected) != 1:
        raise ValueError('The restored language evidence entry must be unique.')
    _check(cancelled)
    stage = local_path(stage, exists=True)
    path = local_path(stage / FILENAME, root=stage, exists=True)
    regular(path)
    raw = _files.read_json_bytes(path, limit=MAX_STATE_BYTES)
    original = selected[0]
    if len(raw) != original['size_bytes'] or sha256(raw).hexdigest() != original['sha256']:
        raise ValueError('Staged language evidence differs from the verified backup.')
    validate_state_tree(None, stage, cancelled=cancelled)
    if not prepare_restored_state(stage / 'state', cancelled=cancelled):
        return entries
    raw = _files.read_json_bytes(path, limit=MAX_STATE_BYTES)
    replacement = dict(path=FILENAME, size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    _check(cancelled)
    return tuple(replacement if row['path'] == FILENAME else row for row in entries)
