"""Authenticated inert history from explicitly reviewed snapshot merges.

These records never become live notes, settings, credentials or job authority.
The canonical complete backup owns this producer like the existing historical
backup producer; every retained byte remains checked on backup and restore.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from .backup_files import local_path, optional_present, regular, sync_directory
from .audio.jobs import file_identity, verified_reader, sha256_file, _close_stage_resource
from .ingest.bundle import _unique_object

DIRECTORY = 'state/merge-history'
MAX_ARCHIVES = 1000
MAX_ENTRIES = 100000
MAX_MANIFEST = 8 * 1024**2
MAX_FILE = 32 * 1024**3
MAX_TOTAL = 128 * 1024**3
_HASH = re.compile(r'[0-9a-f]{64}\Z')


def check_stop(cancelled):
    if cancelled():
        raise InterruptedError('Backup merge cancelled.')


def _settle_read_stop(cancelled, primary, label):
    """Observe Stop after a reader closes, without replacing active control flow."""
    if primary is not None and isinstance(
            primary, (KeyboardInterrupt, SystemExit, GeneratorExit, InterruptedError)):
        return
    try:
        check_stop(cancelled)
    except BaseException as cancellation:
        if primary is not None and cancellation is not primary:
            for note in getattr(primary, '__notes__', ()):
                if note not in getattr(cancellation, '__notes__', ()):
                    cancellation.add_note(note)
            cancellation.add_note(f'{label} also failed: {type(primary).__name__}.')
        raise


@contextmanager
def _stop_after_close(manager, cancelled, label):
    """Settle cancellation after an owned reader or inventory closes."""
    primary = None
    try:
        with manager as resource:
            yield resource
    except BaseException as error:
        primary = error
        raise
    finally:
        _settle_read_stop(cancelled, primary, label)


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def is_state_path(value):
    return isinstance(value, str) and bool(re.fullmatch(
        r'state/merge-history/[0-9a-f]{64}/(?:manifest\.json|files/[0-9a-f]{64})', value))


def copy_checked(source, target, entry, *, cancelled=lambda: False):
    """Copy an admitted regular payload into an absent owned private name."""
    check_stop(cancelled)
    source = local_path(source, exists=True)
    before = regular(source)
    if before.st_nlink != 1 or before.st_size != entry['size_bytes']:
        raise ValueError('Merge input ownership or size changed.')
    target = local_path(target)
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    digest, count = sha256(), 0
    with _stop_after_close(
            verified_reader(source, expected_identity=file_identity(before)),
            cancelled, 'Merge history source copy') as incoming, target.open('xb') as outgoing:
        while True:
            check_stop(cancelled)
            block = incoming.read(min(1024**2, before.st_size - count + 1))
            if not block:
                break
            count += len(block)
            if count > before.st_size:
                raise ValueError('Merge input grew during copying.')
            outgoing.write(block)
            digest.update(block)
        if count != before.st_size or digest.hexdigest() != entry['sha256']:
            raise ValueError('Merge input content changed.')
        outgoing.flush()
        os.fsync(outgoing.fileno())


def _validate_manifest(value, *, cancelled=lambda: False):
    check_stop(cancelled)
    if (type(value) is not dict or set(value) != {'kind', 'version', 'review_sha256', 'inputs', 'decisions', 'entries'}
            or value['kind'] != 'carr-backup-merge-history' or type(value['version']) is not int
            or value['version'] != 1 or not isinstance(value['review_sha256'], str)
            or not _HASH.fullmatch(value['review_sha256'])
            or type(value['inputs']) is not list or len(value['inputs']) != 2
            or any(not isinstance(item, str) or not _HASH.fullmatch(item) for item in value['inputs'])
            or type(value['decisions']) is not dict or len(value['decisions']) > MAX_ENTRIES
            or type(value['entries']) is not list or not 1 <= len(value['entries']) <= MAX_ENTRIES):
        raise ValueError('Invalid authenticated merge history manifest.')
    for key, choice in value['decisions'].items():
        check_stop(cancelled)
        if not isinstance(key, str) or not _HASH.fullmatch(key) or choice not in ('first', 'second'):
            raise ValueError('Invalid authenticated merge history manifest.')
    total, names = 0, set()
    for row in value['entries']:
        check_stop(cancelled)
        if (type(row) is not dict or set(row) != {'label', 'source', 'kind', 'sha256', 'size_bytes'}
                or not isinstance(row['label'], str) or not 1 <= len(row['label']) <= 2048
                or '\x00' in row['label'] or row['source'] not in ('first', 'second')
                or row['kind'] not in ('catalog', 'component', 'source-manifest')
                or type(row['size_bytes']) is not int or not 0 <= row['size_bytes'] <= MAX_FILE
                or not isinstance(row['sha256'], str) or not _HASH.fullmatch(row['sha256'])):
            raise ValueError('Invalid authenticated merge history member.')
        identity = row['source'], row['kind'], row['label']
        if identity in names:
            raise ValueError('Duplicate authenticated merge history member.')
        names.add(identity)
        total += row['size_bytes']
        if total > MAX_TOTAL:
            raise ValueError('Merge history exceeds its byte budget.')
    check_stop(cancelled)
    return value


def _archives(root, cancelled):
    check_stop(cancelled)
    base = Path(root) / DIRECTORY
    if not optional_present(base):
        return ()
    local_path(base, exists=True)
    regular(base, directory=True)
    result = []
    with _stop_after_close(os.scandir(base), cancelled, 'Merge history archive inventory') as rows:
        for row in rows:
            check_stop(cancelled)
            if len(result) >= MAX_ARCHIVES or not _HASH.fullmatch(row.name):
                raise ValueError('Invalid or excessive merge history archive inventory.')
            path = base / row.name
            regular(path, directory=True)
            result.append(path)
    return tuple(sorted(result))


def state_paths(root, *, cancelled=lambda: False):
    result = []
    for archive in _archives(root, cancelled):
        check_stop(cancelled)
        names = set()
        with _stop_after_close(os.scandir(archive), cancelled, 'Merge history archive child inventory') as children:
            for child in children:
                check_stop(cancelled)
                if child.name not in {'manifest.json', 'files'} or child.name in names:
                    raise ValueError('Incomplete or unexpected merge history archive.')
                names.add(child.name)
        check_stop(cancelled)
        if names != {'manifest.json', 'files'}:
            raise ValueError('Incomplete or unexpected merge history archive.')
        manifest_path = archive / 'manifest.json'
        before = regular(manifest_path)
        if before.st_nlink != 1 or not 0 < before.st_size <= MAX_MANIFEST:
            raise ValueError('Merge history manifest exceeds its bound.')
        with _stop_after_close(
                verified_reader(manifest_path, expected_identity=file_identity(before)),
                cancelled, 'Merge history manifest read') as stream:
            raw = stream.read(before.st_size + 1)
        if len(raw) != before.st_size or sha256(raw).hexdigest() != archive.name:
            raise ValueError('Merge history manifest identity differs.')
        value = _validate_manifest(json.loads(raw, object_pairs_hook=_unique_object,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite merge history.'))),
            cancelled=cancelled)
        files = archive / 'files'
        regular(files, directory=True)
        expected = {}
        for row in value['entries']:
            check_stop(cancelled)
            previous = expected.setdefault(row['sha256'], row['size_bytes'])
            if previous != row['size_bytes']:
                raise ValueError('Merge history content identity has contradictory sizes.')
        check_stop(cancelled)
        observed = set()
        with _stop_after_close(os.scandir(files), cancelled, 'Merge history payload inventory') as members:
            for member in members:
                check_stop(cancelled)
                if member.name not in expected or member.name in observed:
                    raise ValueError('Merge history payload inventory differs.')
                observed.add(member.name)
                path = files / member.name
                info = regular(path)
                if info.st_nlink != 1 or info.st_size != expected[member.name]:
                    raise ValueError('Merge history payload ownership or size differs.')
                result.append(path)
        check_stop(cancelled)
        if observed != set(expected):
            raise ValueError('Merge history payload is missing.')
        result.append(manifest_path)
    check_stop(cancelled)
    return tuple(sorted(result))


def validate_state_tree(root, *, cancelled=lambda: False):
    for path in state_paths(root, cancelled=cancelled):
        check_stop(cancelled)
        if path.name != 'manifest.json':
            info = regular(path)
            if sha256_file(path, cancelled=cancelled, expected_identity=file_identity(info)) != path.name:
                raise ValueError('Merge history payload checksum differs.')
    check_stop(cancelled)


def write_history(root, inputs, review_sha256, decisions, members, *, cancelled=lambda: False):
    """Publish only inside the caller's private, not-yet-admitted merged tree.

    members are (label, source, kind, bytes-or-Path, optional checked entry).
    The complete backup's ordinary immutable history validation admits the result.
    """
    from tempfile import TemporaryDirectory
    from .file_publication import publish_directory_no_replace
    base = Path(root) / DIRECTORY
    base.mkdir(parents=True, mode=0o700, exist_ok=True)
    with _close_stage_resource(TemporaryDirectory(prefix='.merge-history-', dir=Path(root).parent),
            label='Merge history private staging directory', close=lambda value: value.cleanup()) as temporary:
        stage = Path(temporary.name) / 'archive'
        (stage / 'files').mkdir(parents=True, mode=0o700)
        entries = []
        for label, source, kind, data, expected in members:
            check_stop(cancelled)
            if len(entries) >= MAX_ENTRIES:
                raise ValueError('Merge history exceeds its member budget.')
            if isinstance(data, bytes):
                entry = {'size_bytes': len(data), 'sha256': sha256(data).hexdigest()}
            else:
                if expected is None:
                    raise ValueError('Merge history file lacks an admitted identity.')
                entry = {key: expected[key] for key in ('size_bytes', 'sha256')}
            row = dict(entry, label=label, source=source, kind=kind)
            target = stage / 'files' / entry['sha256']
            if not optional_present(target):
                if isinstance(data, bytes):
                    with target.open('xb') as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                else:
                    copy_checked(data, target, entry, cancelled=cancelled)
            entries.append(row)
        value = _validate_manifest(dict(kind='carr-backup-merge-history', version=1,
            review_sha256=review_sha256, inputs=list(inputs), decisions=decisions, entries=entries),
            cancelled=cancelled)
        raw = canonical(value)
        if len(raw) > MAX_MANIFEST:
            raise ValueError('Merge history manifest exceeds its byte budget.')
        with (stage / 'manifest.json').open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        identity = sha256(raw).hexdigest()
        target = base / identity
        check_stop(cancelled)
        publish_directory_no_replace(stage, target)
        check_stop(cancelled)
        sync_directory(base)
    validate_state_tree(root, cancelled=cancelled)
    return identity


def stage_record(directory, label, source, kind, value):
    """Keep one losing logical record on disk, not a growing in-memory list."""
    raw = canonical(value)
    digest = sha256(raw).hexdigest()
    path = Path(directory) / digest
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not optional_present(path):
        with path.open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    return label, source, kind, path, {'size_bytes': len(raw), 'sha256': digest}
