"""Typed passive voice data in the current complete-library backup.

No installed executable, engine registration, transfer action or live lease is
restored. Positive review/activation is made dormant in the verified private
restore stage. Revoked and deleted records keep their refusal state.
"""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import re

from ..backup_files import optional_present
from ..operations._locks import NativeLock
from ..operations._state import local_path, regular, atomic_json
from . import jobs
from .voice_profiles import (DIRECTORY, MAX_STATE_BYTES, MAX_REFERENCES, MAX_PROFILES,
    MAX_VERSIONS, MAX_REFERENCE_BYTES, MAX_DEPOT_BYTES, MAX_ALL_FILES,
    MAX_TOTAL_BYTES, DATA_CODE_SUFFIXES, VoiceProfileStore, _ID, _VOICE, _VERSION, _check, _decode,
    _decode_reference, _decode_profile, _hash_file, _identity, _stamp,
    _tree, _tree_stamps, _same_tree, validate_index, reference_audio)

MAX_FILES = MAX_ALL_FILES
MAX_SNAPSHOT_BYTES = MAX_TOTAL_BYTES
INDEX = DIRECTORY + '/index.json'
_LEASE = re.compile(r'(?:[0-9a-f]{64}|reference-[0-9a-f]{32})\.lock\Z')
_PENDING = re.compile(r'\.pending-[A-Za-z0-9_-]{1,100}\Z')


def _parts(relative):
    if type(relative) is not str or '\\' in relative or '\x00' in relative:
        return ()
    parts = PurePosixPath(relative).parts
    if '/'.join(parts) != relative or parts[:1] != (DIRECTORY,):
        return ()
    return parts[1:]


def _data_name(name):
    from .voice_profiles import _filename
    try:
        _filename(name)
    except (ValueError, TypeError):
        return False
    return (Path(name).suffix.casefold() not in DATA_CODE_SUFFIXES
            and not name.startswith('.package-request-'))


def is_state_path(relative):
    parts = _parts(relative)
    if parts == ('index.json',):
        return True
    if (len(parts) == 3 and parts[0] == 'references' and _ID.fullmatch(parts[1])
            and parts[2] in ('reference.json', 'reference.wav')):
        return True
    return bool(len(parts) >= 4 and parts[0] == 'profiles'
        and _VOICE.fullmatch(parts[1]) and _VERSION.fullmatch(parts[2])
        and all(_data_name(part) for part in parts[3:]))


def state_limit(relative):
    if not is_state_path(relative):
        raise ValueError('Unsupported managed voice backup path.')
    parts = _parts(relative)
    if parts == ('index.json',) or parts[0] == 'profiles' and parts[-1] == 'profile.json':
        return MAX_STATE_BYTES
    if parts[0] == 'references':
        return 128 * 1024 if parts[-1] == 'reference.json' else MAX_REFERENCE_BYTES
    return MAX_DEPOT_BYTES


def allows_empty(relative):
    # Explicit interrupted data and the package owner's one-byte native lock
    # remain passive. A complete receipt must still prove exact bytes below.
    return is_state_path(relative) and relative != INDEX


def _namespace(root, cancelled):
    _check(cancelled)
    root = local_path(root, exists=True)
    regular(root, directory=True)
    with os.scandir(root) as entries:
        for count, entry in enumerate(entries, 1):
            if count > 100000:
                raise ValueError('Library root exceeds the voice namespace inventory allowance.')
            if entry.name.casefold() == DIRECTORY and entry.name != DIRECTORY:
                raise ValueError('Use the exact reserved managed voice namespace.')
    directory = root / DIRECTORY
    if not optional_present(directory):
        return None
    regular(local_path(directory, root=root, exists=True), directory=True)
    return directory


def _children(directory, limit, cancelled):
    result = []
    with os.scandir(directory) as entries:
        for entry in entries:
            _check(cancelled)
            if len(result) >= limit:
                raise ValueError('Managed voice directory exceeds its entry allowance.')
            path = local_path(directory / entry.name, root=directory, exists=True)
            result.append(path)
    return tuple(sorted(result))


def _lock(path):
    if optional_present(path) and regular(path).st_size not in (0, 1):
        raise ValueError('Managed voice lock must be an ordinary bounded lock file.')


def state_paths(root, *, cancelled=lambda: False):
    root = local_path(root, exists=True)
    directory = _namespace(root, cancelled)
    if directory is None:
        return ()
    store = VoiceProfileStore(root)
    snapshot = store.snapshot()
    refs = {row['id']: row for row in snapshot.references}
    profiles = {(row['id'], row['version']): row for row in snapshot.profiles}
    paths, seen, total = [], set(), 0

    def add(path):
        nonlocal total
        relative = path.relative_to(root).as_posix()
        if not is_state_path(relative):
            raise ValueError('Unknown or executable content in the managed voice namespace.')
        key = relative.casefold()
        if key in seen:
            raise ValueError('Managed voice backup has colliding paths.')
        info = regular(path)
        if not (0 if allows_empty(relative) else 1) <= info.st_size <= state_limit(relative):
            raise ValueError('Managed voice data exceeds its file allowance.')
        total += info.st_size
        if len(paths) >= MAX_FILES or total > MAX_SNAPSHOT_BYTES:
            raise ValueError('Managed voice backup exceeds its file or byte allowance.')
        seen.add(key)
        paths.append(path)

    for child in _children(directory, MAX_REFERENCES + MAX_PROFILES + 64, cancelled):
        name = child.name
        if name == 'index.json':
            add(child)
        elif name in ('.voices.lock', '.transfer.lock'):
            _lock(child)
        elif _PENDING.fullmatch(name):
            if regular(child).st_size > MAX_STATE_BYTES:
                raise ValueError('An interrupted voice metadata stage exceeds its allowance.')
            # Exact atomic_json scratch: index.json remains the only authority.
        elif name == 'leases':
            regular(child, directory=True)
            for lease in _children(child, MAX_REFERENCES + MAX_PROFILES * MAX_VERSIONS, cancelled):
                if not _LEASE.fullmatch(lease.name):
                    raise ValueError('Unknown managed voice lease file.')
                _lock(lease)
        elif name == 'transfer':
            regular(child, directory=True)
            if _children(child, 2, cancelled):
                raise ValueError('A protected voice transfer retains private data. Finish or review it before backup.')
        elif name == 'references':
            regular(child, directory=True)
            for reference in _children(child, MAX_REFERENCES, cancelled):
                if reference.name not in refs:
                    raise ValueError('Unregistered retained voice reference.')
                regular(reference, directory=True)
                for path in _children(reference, 2, cancelled):
                    add(path)
        elif name == 'profiles':
            regular(child, directory=True)
            for voice in _children(child, MAX_PROFILES, cancelled):
                if voice.name not in {key[0] for key in profiles}:
                    raise ValueError('Unregistered managed voice name.')
                regular(voice, directory=True)
                for version in _children(voice, MAX_VERSIONS, cancelled):
                    if (voice.name, version.name) not in profiles:
                        raise ValueError('Unregistered managed voice version.')
                    regular(version, directory=True)
                    pending, entries_seen = [version], 0
                    while pending:
                        parent = pending.pop()
                        for path in _children(parent, MAX_FILES, cancelled):
                            entries_seen += 1
                            if entries_seen > MAX_FILES * 2 + 64 or not _data_name(path.name):
                                raise ValueError('Managed voice data exceeds its typed directory allowance.')
                            if path.is_dir():
                                regular(path, directory=True)
                                pending.append(path)
                            else:
                                add(path)
        else:
            raise ValueError('Unknown managed voice state. It was retained for explicit review.')
    if paths and root / INDEX not in paths:
        raise ValueError('Managed voice data has no typed index.')
    _check(cancelled)
    store.current()
    if store.snapshot().token != snapshot.token:
        raise ValueError('Managed voice index changed during backup enumeration.')
    return tuple(sorted(paths))


def _binding(root, paths):
    """Bounded metadata for the full allowed inventory, without external callbacks."""
    result = {}
    for path in paths:
        result[path.relative_to(root).as_posix()] = ('file', _stamp(path))
        parent = path.parent
        while parent != root:
            key = parent.relative_to(root).as_posix()
            result[key] = ('directory', *_identity(regular(parent, directory=True)))
            parent = parent.parent
    return result


def validate_state_tree(db, root, *, cancelled=lambda: False):
    """Validate data only; never register or execute a restored runtime."""
    root = local_path(root, exists=True)
    paths = state_paths(root, cancelled=cancelled)
    if not paths:
        return
    store = VoiceProfileStore(root)
    snapshot = store.snapshot()
    binding = _binding(root, paths)
    available = {path.relative_to(root).as_posix() for path in paths}
    for row in snapshot.references:
        _check(cancelled)
        prefix = DIRECTORY + '/references/' + row['id'] + '/'
        record, audio = root / (prefix + 'reference.json'), root / (prefix + 'reference.wav')
        complete = prefix + 'reference.json' in available and prefix + 'reference.wav' in available
        required = row['reviewed'] and not row['revoked']
        if required and not complete:
            raise ValueError('A reviewed voice reference is missing its retained original.')
        if prefix + 'reference.json' not in available:
            continue  # An indexed interrupted import is passive recovery data.
        raw = jobs.read_json_bytes(record, limit=128 * 1024)
        if not raw and not required:
            continue
        value = _decode_reference(raw)
        if value['id'] != row['id'] or sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('Retained voice reference metadata differs from its index.')
        if complete:
            if _hash_file(audio, cancelled, MAX_REFERENCE_BYTES) != (
                    value['audio_sha256'], value['audio_bytes']):
                if required:
                    raise ValueError('Reviewed voice reference bytes changed.')
                continue  # Explicit unreviewed/revoked interrupted copy stays inert.
            if reference_audio(audio, cancelled=cancelled) != value['audio']:
                raise ValueError('Retained reference geometry differs from its receipt.')
    for row in snapshot.profiles:
        _check(cancelled)
        directory = store.root / 'profiles' / row['id'] / row['version']
        complete = row['state'] in ('active', 'candidate', 'dormant')
        if not os.path.lexists(directory):
            if complete:
                raise ValueError('A prepared voice version is missing its data.')
            continue
        files = _tree(directory, cancelled)
        raw_path = directory / 'profile.json'
        if 'profile.json' not in files:
            if complete:
                raise ValueError('A prepared voice version is missing its immutable receipt.')
            continue
        raw = jobs.read_json_bytes(raw_path, limit=MAX_STATE_BYTES)
        if row['receipt_sha256'] is None:
            # Preparation could publish the receipt then lose its index update.
            # It remains waiting-input; validate metadata without activating it.
            if raw:
                _decode_profile(raw)
            continue
        if sha256(raw).hexdigest() != row['receipt_sha256']:
            raise ValueError('Retained prepared voice receipt changed.')
        receipt = _decode_profile(raw)
        expected_profile = {key: row[key] for key in receipt['profile']}
        expected_profile['runtime_id'] = receipt['profile']['runtime_id']
        if receipt['profile'] != expected_profile:
            raise ValueError('Retained profile metadata differs from its typed index.')
        expected_files = {**receipt['files'], 'profile.json': {
            'sha256': row['receipt_sha256'], 'size_bytes': len(raw)}}
        if complete and files != expected_files or not complete and any(
                name not in expected_files or entry != expected_files[name] for name, entry in files.items()):
            raise ValueError('Retained voice version differs from its exact file receipt.')
    _check(cancelled)
    store.current()
    if store.snapshot().token != snapshot.token:
        raise ValueError('Voice admissions changed during passive verification.')
    if _binding(root, paths) != binding:
        raise ValueError('Voice backup data changed during passive verification.')


@contextmanager
def snapshot_guard(root, *, cancelled=lambda: False):
    """Caller owns the library writer; retain native identities through publication."""
    root = local_path(root, exists=True)
    root_identity = _identity(regular(root, directory=True))
    directory = _namespace(root, cancelled)
    if directory is None:
        def absent():
            if (_identity(regular(local_path(root, exists=True), directory=True)) != root_identity
                    or _namespace(root, lambda: False) is not None):
                raise ValueError('Managed voice namespace changed during backup.')
        yield absent
        absent()
        return
    store = VoiceProfileStore(root)
    snapshot = store.snapshot()
    with ExitStack() as held:
        for name in ('.voices.lock', '.transfer.lock'):
            path = directory / name
            _lock(path)
            lock = NativeLock(path)
            if not lock.acquire():
                raise RuntimeError('Voice maintenance or protected transfer is active. Retry when idle.')
            held.callback(lock.release)
        for row in sorted(snapshot.references, key=lambda row: row['id']):
            held.enter_context(store.reference_lock(row['id']))
        for row in sorted(snapshot.profiles, key=lambda row: (row['id'], row['version'])):
            held.enter_context(store.profile_lock(row['id'], row['version']))
        before = state_paths(root, cancelled=cancelled)
        binding = _binding(root, before)
        def check():
            # No external observer follows the fresh native ChangeTime/ctime
            # admission. The complete-backup owner calls this before publication.
            store.current()
            if (store.snapshot().token != snapshot.token
                    or state_paths(root, cancelled=lambda: False) != before
                    or _binding(root, before) != binding):
                raise ValueError('Managed voice data changed during its backup.')
        check()
        yield check
        _check(cancelled)
        check()


def prepare_restored_inventory(stage, entries, *, cancelled=lambda: False):
    """Rewrite only verified private staging; restored positive consent is inert."""
    entries = tuple(entries)
    selected = [row for row in entries if row['path'] == INDEX]
    if not selected:
        return entries
    if len(selected) != 1:
        raise ValueError('The restored managed voice index must be unique.')
    stage = local_path(stage, exists=True)
    store = VoiceProfileStore(stage)
    path = store.root / 'index.json'
    raw = jobs.read_json_bytes(path, limit=MAX_STATE_BYTES)
    if (len(raw) != selected[0]['size_bytes']
            or sha256(raw).hexdigest() != selected[0]['sha256']):
        raise ValueError('Staged voice metadata differs from the verified backup.')
    paths = state_paths(stage, cancelled=cancelled)
    binding = _binding(stage, paths)
    validate_state_tree(None, stage, cancelled=cancelled)
    value = validate_index(_decode(raw))
    restored = {**value, 'revision': value['revision'] + 1,
        'references': [{**row, 'reviewed': False, 'dormant': True} for row in value['references']],
        'profiles': [{**row, 'reviewed': False,
            'state': 'dormant' if row['state'] in ('active', 'candidate', 'dormant') else row['state']}
            for row in value['profiles']]}
    validate_index(restored)
    identity = _stamp(path)
    _check(cancelled)
    store.current()
    if _stamp(path) != identity or _binding(stage, paths) != binding:
        raise ValueError('Staged voice metadata changed before passive restore.')
    atomic_json(path, restored, replace=True)
    updated = jobs.read_json_bytes(path, limit=MAX_STATE_BYTES)
    replacement = dict(path=INDEX, size_bytes=len(updated), sha256=sha256(updated).hexdigest())
    return tuple(replacement if row['path'] == INDEX else row for row in entries)
