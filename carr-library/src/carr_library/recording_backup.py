"""Typed retained recordings in the existing complete-library sidecar format.

Relative receipts/final WAVs and exact bounded crash-stage WAVs are admitted.
Unreceipted finals and stages remain inert originals; no device or external runtime is
opened while validating a snapshot or restoring it.
"""
from contextlib import contextmanager
import os
from pathlib import Path, PurePosixPath
import re

from .backup_files import local_path, regular, optional_present
from .durable_state import read_json, state_lock
from .audio.recording import (RecordingService, RecordingOptions, validate_recording_receipt,
                              verify_recording_segments, is_recording_stage_name, MAX_RECORDING_SEGMENTS)

DIRECTORY = 'state/studio/recordings'
PREFIX = DIRECTORY + '/'
_NAME = re.compile(r'[0-9a-f]{32}\.(wav|json)\Z')
_PENDING = re.compile(r'\.pending-recording-[A-Za-z0-9_-]+\Z')
MAX_RECORDINGS = 10000
MAX_FILES = 30000
MAX_SNAPSHOT_BYTES = 32 * 1024**3
MAX_BYTES = 2 * 1024**3
JSON_LIMIT = 64 * 1024
_METADATA_STAGE = re.compile(r'\.pending-[a-z0-9_]{8}\Z')


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Recording snapshot verification cancelled.')


def _parts(relative):
    if type(relative) is not str or '\\' in relative or '\x00' in relative:
        return ()
    parts = PurePosixPath(relative).parts
    if '/'.join(parts) != relative or parts[:3] != ('state', 'studio', 'recordings'):
        return ()
    return parts[3:]


def state_path(relative):
    parts = _parts(relative)
    return bool(len(parts) == 1 and _NAME.fullmatch(parts[0])
                or len(parts) == 2 and _PENDING.fullmatch(parts[0]) and is_recording_stage_name(parts[1]))


def state_limit(relative):
    if not state_path(relative):
        raise ValueError('Unsupported recording backup path.')
    return JSON_LIMIT if relative.endswith('.json') else MAX_BYTES


def allows_empty(relative):
    return state_path(relative) and relative.endswith('.wav')


def state_paths(root, *, cancelled=lambda: False):
    root = local_path(root, exists=True)
    directory = root / DIRECTORY
    if not optional_present(directory):
        return ()
    local_path(directory, root=root, exists=True)
    regular(directory, directory=True)
    result, entries_seen, total, identities = [], 0, 0, set()
    with os.scandir(directory) as entries:
        for entry in entries:
            _cancel(cancelled)
            entries_seen += 1
            if entries_seen > MAX_FILES + MAX_RECORDINGS + 1:
                raise ValueError('The recording inventory exceeds its entry allowance.')
            path = local_path(entry.path, root=directory, exists=True)
            if _PENDING.fullmatch(entry.name):
                regular(path, directory=True)
                with os.scandir(path) as children:
                    for stage_count, child in enumerate(children, 1):
                        _cancel(cancelled)
                        entries_seen += 1
                        if (entries_seen > MAX_FILES + MAX_RECORDINGS + 1
                                or stage_count > MAX_RECORDING_SEGMENTS + 2
                                or not is_recording_stage_name(child.name)):
                            raise ValueError('An unfinished recording contains an unsupported artifact.')
                        candidate = local_path(child.path, root=directory, exists=True)
                        info = regular(candidate)
                        if not 0 <= info.st_size <= MAX_BYTES:
                            raise ValueError('An unfinished recording exceeds its byte allowance.')
                        total += info.st_size
                        result.append(candidate)
                identities.add(entry.name)
            else:
                info = regular(path)
                if entry.name == '.recording.lock':
                    if info.st_size > 1:
                        raise ValueError('The recording lock is not a bounded lock file.')
                    continue
                if _METADATA_STAGE.fullmatch(entry.name):
                    if info.st_size > JSON_LIMIT:
                        raise ValueError('A pending recording receipt exceeds its byte allowance.')
                    continue  # No audio is stored in this exact transient JSON stage.
                relative = path.relative_to(root).as_posix()
                if not state_path(relative):
                    raise ValueError('The recording namespace contains an unregistered file.')
                if not (0 if allows_empty(relative) else 1) <= info.st_size <= state_limit(relative):
                    raise ValueError('A saved recording exceeds its file allowance.')
                total += info.st_size
                result.append(path)
                identities.add(entry.name.rsplit('.', 1)[0])
            if len(result) > MAX_FILES or len(identities) > MAX_RECORDINGS or total > MAX_SNAPSHOT_BYTES:
                raise ValueError('Saved recordings exceed the snapshot count or byte allowance.')
    _cancel(cancelled)
    return tuple(sorted(result))

@contextmanager
def snapshot_guard(library_root, *, cancelled=lambda: False):
    _cancel(cancelled)
    directory = Path(library_root) / DIRECTORY
    if not optional_present(directory):
        yield
        return
    regular(local_path(directory, root=library_root, exists=True), directory=True)
    with state_lock(directory, 'recording'):
        _cancel(cancelled)
        yield


def validate_state_tree(library_root, *, cancelled=lambda: False):
    directory = local_path(library_root, exists=True) / DIRECTORY
    paths = state_paths(library_root, cancelled=cancelled)
    names = {path.name: path for path in paths if path.parent == directory}
    receipts = {}
    for path in paths:
        if cancelled():
            raise InterruptedError('Recording snapshot validation was cancelled.')
        if path.parent != directory or path.suffix != '.json':
            continue
        value = validate_recording_receipt(read_json(path), recording_id=path.stem)
        output = names.get(value['filename'])
        if output is None:
            raise ValueError('A recording receipt lost its retained original WAV.')
        if RecordingService._audio(output, RecordingOptions(**value['limits']), cancelled) != value['audio']:
            raise ValueError('A recording receipt differs from its retained original PCM.')
        verify_recording_segments(output, value, cancelled=cancelled)
        receipts[value['id']] = value
    # Validate each edge once, then walk the parent graph with a shared memo.
    parents = {}
    for identity, value in receipts.items():
        if value.get('retake') is None:
            continue
        relation = value['retake']
        previous = receipts.get(relation['previous_id'])
        if (previous is None or previous['audio']['sha256'] != relation['previous_sha256']
                or relation['origin_id'] != (previous.get('retake') or {}).get('origin_id', previous['id'])):
            raise ValueError('A recording retake lost its retained original identity.')
        parents[identity] = previous['id']
    checked = set()
    for identity in receipts:
        branch = set()
        while identity not in checked:
            if cancelled():
                raise InterruptedError('Recording retake validation was cancelled.')
            if identity in branch:
                raise ValueError('Recording retakes contain a cycle.')
            branch.add(identity)
            if identity not in parents:
                break
            identity = parents[identity]
        checked.update(branch)
    # A final canonical WAV without a receipt is retained byte-for-byte as an
    # unverified original. It is not decoded, activated, or declared successful.
    return tuple(receipts)
