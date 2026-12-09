"""Portable cooperative allowances; runtime leases and engine paths stay local."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from ..backup_files import optional_present
from ..native_file_metadata import path_change_time
import re
import time

from ._state import local_path, regular
from .models import ResourceLimits, ResourceStateError

FILENAME = 'state/operations/resources.json'
MAX_BYTES = 32768
MAX_SNAPSHOT_BYTES = MAX_BYTES
MAX_FILES = 1
_TRANSIENT = re.compile(r'\.(?:pending|checkpoint)-[A-Za-z0-9_-]{1,100}\Z')


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Resource policy snapshot cancelled.')


def _unique(pairs):
    value = {}
    for key, child in pairs:
        if key in value:
            raise ValueError('Duplicate resource policy field.')
        value[key] = child
    return value


def _constant(_):
    raise ValueError('Resource allowances must be finite JSON values.')


def decode_policy(raw):
    if not isinstance(raw, (str, bytes)):
        raise ValueError('Resource policy must be JSON text.')
    # UTF-8 needs at least one byte per code point. Reject oversized text
    # before allocating its encoded copy, then enforce the actual byte limit.
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Resource policy exceeds its byte budget.')
    if isinstance(raw, str):
        try:
            raw = raw.encode('utf-8')
        except UnicodeError as exc:
            raise ValueError('Invalid resource policy JSON.') from exc
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Resource policy exceeds its byte budget.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique, parse_constant=_constant)
    except (RecursionError, UnicodeError) as exc:
        raise ValueError('Invalid resource policy JSON.') from exc
    if type(value) is not dict or set(value) != {'schema', 'limits'} or value['schema'] != 'carr-resource-policy/1':
        raise ValueError('Unsupported portable resource policy.')
    return ResourceLimits.from_dict(value['limits'])


def is_state_path(value):
    return value == FILENAME


def state_limit(value):
    if not is_state_path(value):
        raise ValueError('Unsupported resource policy path.')
    return MAX_BYTES


def _state_inventory(root, *, cancelled=lambda: False):
    from ..audio.jobs import _close_stage_resource, file_identity
    _check(cancelled)
    root = local_path(root, exists=True)
    directory = root / 'state' / 'operations'
    _check(cancelled)
    if not optional_present(directory):
        return ()
    local_path(directory, root=root, exists=True)
    regular(directory, directory=True)
    paths = []
    scanner = os.scandir(directory)
    entries = scanner.__enter__()
    # Preserve the primary Stop/admission/iteration error if closing the
    # scanner also fails. Native scandir never suppresses exceptions; retain
    # its context protocol for the existing instrumented inventory tests.
    with _close_stage_resource(scanner, label='Resource policy directory scanner',
                               close=lambda resource: resource.__exit__(None, None, None)):
        for index, entry in enumerate(entries):
            _check(cancelled)
            if index >= 256:
                raise ValueError('Resource policy directory exceeds its entry budget.')
            path = local_path(directory / entry.name, root=root, exists=True)
            info = regular(path)
            if entry.name == 'resources.json':
                if not 0 < info.st_size <= MAX_BYTES:
                    raise ValueError('Resource policy exceeds its byte budget.')
                identity = file_identity(info)
                changed = path_change_time(path)
                if file_identity(regular(path)) != identity:
                    raise ResourceStateError('Resource allowances changed during inspection.')
                paths.append((path, identity, changed))
            elif not _TRANSIENT.fullmatch(entry.name):
                raise ValueError('Unregistered durable state in the resource policy directory.')
    return tuple(paths)


def _require_inventory(root, expected):
    # No caller callbacks after the final Stop probe. Transient files may
    # come and go, but an absent or replaced durable policy is not the
    # inventory that was just approved.
    if _state_inventory(root) != expected:
        raise ResourceStateError('Resource allowances changed during inspection; retry.')


def state_paths(root, *, cancelled=lambda: False):
    inventory = _state_inventory(root, cancelled=cancelled)
    _check(cancelled)
    _require_inventory(root, inventory)
    return tuple(path for path, _, _ in inventory)


def _admit_state(root, *, cancelled):
    paths = state_paths(root, cancelled=cancelled)
    inventory = _state_inventory(root)
    _check(cancelled)
    if tuple(path for path, _, _ in inventory) != paths:
        raise ResourceStateError('Resource allowances changed during inspection; retry.')
    _require_inventory(root, inventory)
    return inventory


def _read_admitted_policy(path, identity, changed):
    from ..audio.jobs import verified_reader
    with verified_reader(path, expected_identity=identity,
                         expected_change_time=changed) as stream:
        raw = stream.read(identity[2] + 1)
    if len(raw) != identity[2]:
        raise ResourceStateError('Resource allowances changed during inspection; retry.')
    return raw


def validate_state_tree(db, root, *, cancelled=lambda: False):
    """Pure data validation: no coordinator, model, provider or native lock."""
    inventory = _admit_state(root, cancelled=cancelled)
    accepted = []
    for path, identity, changed in inventory:
        _check(cancelled)
        raw = _read_admitted_policy(path, identity, changed)
        _check(cancelled)
        decode_policy(raw)
        accepted.append(raw)
    _check(cancelled)
    # The policy is at most 32 KiB. Re-read its actual bytes, not just its
    # timestamps, after every caller callback and before reporting success.
    _require_inventory(root, inventory)
    for (path, identity, changed), raw in zip(inventory, accepted):
        if _read_admitted_policy(path, identity, changed) != raw:
            raise ResourceStateError('Resource allowances changed during inspection; retry.')
    _require_inventory(root, inventory)


@contextmanager
def snapshot_guard(root, *, cancelled=lambda: False):
    """The caller holds the library writer; reuse the broker's short gate."""
    _check(cancelled)
    root = local_path(root, exists=True)
    inventory = _admit_state(root, cancelled=cancelled)
    if not inventory:
        yield
        return
    # Snapshot preparation may establish transient coordinator files. Verification
    # never calls this guard. No lease is adopted, revoked or copied.
    from .broker import ResourceBroker
    broker = ResourceBroker.for_app(root, cancelled=cancelled)
    with broker._gate(time.monotonic(), cancelled):
        _check(cancelled)
        _require_inventory(root, inventory)
        yield
