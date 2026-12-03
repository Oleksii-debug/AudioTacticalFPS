"""Typed, inert retention of the alternate canonical state-folder backups.

No runtime reads these files as active assistant jobs, providers or projects.
The complete original manifest remains hash-bound to the archive directory.
Original filenames live in that manifest; stored payload names are their hashes,
so historical path depth, suffixes and settings cannot activate another service.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from .backup_files import local_path, regular, sync_directory, optional_present
from .native_file_metadata import stream_change_time
from .backup_legacy_state import (
    MAX_STATE_FILES, MAX_STATE_BYTES, MAX_TYPED_ARCHIVE_BYTES,
    validate_state, verify_state, _inventory, _stamp, _open_state_file,
)
from .ingest.bundle import _unique_object
from .audio.legacy_playlist_state import (
    NAME as LEGACY_QUEUE, ASSET as LEGACY_QUEUE_ASSET,
    MAX_FILE_BYTES as MAX_QUEUE_FILE, MAX_TOTAL_BYTES as MAX_QUEUE_BYTES,
    MAX_STATE_BYTES as MAX_QUEUE_METADATA,
)

DIRECTORY = 'state/historical-backups'
MAX_ARCHIVES = 1000
MAX_MANIFEST = 8 * 1024 * 1024
_HASH = re.compile('[0-9a-f]{64}')
_BASE = {'version', 'kind', 'schema_version', 'schema_fingerprint', 'database', 'assets'}
_CORE = frozenset({'library.sqlite', 'originals', 'manifest.json', 'pending'})
_ROOT_FILES = frozenset({'reading-state.json', 'keybindings.json', 'keyboard-shortcuts.json',
                         'evidence-drafts.json', 'ocr-language-presets.json', 'progress-preferences.json'})
_ROOT_DIRECTORIES = frozenset({'state', 'narration-projects', 'reading-copies'})
_GENERATED_MEDIA = re.compile(r'state/studio/cache/[0-9a-f]{64}(?:-[0-9a-f]{10})?'
                              r'\.(?:wav|flac|mp3|ogg|opus|m4a|m4b|aiff|wma)\Z')


def manifest_layout(value):
    """Identify only disjoint, exact canonical historical field envelopes."""
    if not isinstance(value, dict) or type(value.get('version')) is not int:
        return None
    extra = set(value) - _BASE
    if not _BASE <= set(value):
        return None
    version = value['version']
    if (version == 3 and extra == {'state', 'generated_audio_included'}
            or version == 4 and extra == {'state', 'generated_audio_included', 'pending'}):
        return 'state'
    if version == 5 and extra == {'state', 'generated_audio_included', 'pending', 'reading_state'}:
        return 'state-reading'
    if version == 4 and extra in ({'sidecars', 'generated_audio_included'},
                                  {'sidecars', 'generated_audio_included', 'pending'}):
        return 'root'
    return None


def root_entries(manifest):
    """Return source-relative names without rewriting the authenticated manifest."""
    layout = manifest_layout(manifest)
    if layout == 'root':
        return manifest['sidecars']
    if layout in ('state', 'state-reading'):
        entries = [dict(item, filename='state/' + item['filename']) for item in manifest['state']]
        if layout == 'state-reading':
            entries.append(manifest['reading_state'])
        return entries
    raise ValueError('Unsupported historical state manifest.')


def source_inventory(manifest):
    # Existing v3/v4 archives keep their original state-relative hashed names.
    # Newly supported root/v5 archives use full root-relative names, avoiding a
    # collision between state/reading-state.json and root reading-state.json.
    if manifest_layout(manifest) == 'state':
        return 'state', manifest['state'], ()
    return '', root_entries(manifest), _CORE


def validate_manifest(manifest, *, max_files=MAX_STATE_FILES, max_bytes=MAX_TYPED_ARCHIVE_BYTES):
    layout = manifest_layout(manifest)
    if (layout is None or manifest['kind'] != 'carr-library'
            or type(manifest['schema_version']) is not int or manifest['schema_version'] not in (3, 4, 5)
            or type(manifest['generated_audio_included']) is not bool):
        raise ValueError('Unsupported historical state manifest.')
    if layout in ('state', 'state-reading'):
        validate_state(manifest['state'])
    if layout == 'state-reading':
        reading = manifest['reading_state']
        if (not isinstance(reading, dict) or reading.get('filename') != 'reading-state.json'
                or type(reading.get('size_bytes')) is not int or reading['size_bytes'] <= 0):
            raise ValueError('Invalid historical reading-state manifest.')
    entries = root_entries(manifest)
    validate_state(entries, max_files=max_files, max_bytes=max_bytes)
    from . import legacy_transcription_schema as transcription
    # Normalize root-relative names before applying the flag, including older
    # state lists. Inert archival retention cannot override an explicit cache
    # exclusion in the authenticated original manifest.
    if not manifest['generated_audio_included'] and any(
            transcription.is_cache_file(item['filename']) for item in entries):
        raise ValueError('Transcription cache requires explicit manifest inclusion.')
    if layout == 'root':
        metadata_bytes = media_bytes = input_bytes = queue_candidates = 0
        has_queue = any(item['filename'] == LEGACY_QUEUE for item in entries)
        for item in entries:
            name = item['filename']
            parts = name.split('/')
            asr = name.startswith(transcription.PREFIX)
            if asr:
                maximum = transcription.limit(name)
                if (not maximum or not (0 if transcription.allows_empty(name) else 1)
                        <= item['size_bytes'] <= maximum):
                    raise ValueError('Unsupported historical transcription file.')
            if (len(name) > 1024 or len(parts) > (12 if asr else 8)
                    or item['size_bytes'] == 0 and not (asr and transcription.allows_empty(name))
                    or not (name in _ROOT_FILES or len(parts) > 1 and parts[0] in _ROOT_DIRECTORIES)):
                raise ValueError('Unsupported historical root-sidecar namespace.')
            if name.startswith('state/studio/cache/') and not manifest['generated_audio_included']:
                raise ValueError('Historical generated audio requires explicit manifest inclusion.')
            if asr and transcription.is_input(name):
                input_bytes += item['size_bytes']
            elif _GENERATED_MEDIA.fullmatch(name):
                media_bytes += item['size_bytes']
            elif has_queue and LEGACY_QUEUE_ASSET.fullmatch(name) and item['size_bytes'] <= MAX_QUEUE_FILE:
                # Only a preliminary envelope allowance. The content pass below
                # grants it exclusively to exact validated queue references.
                queue_candidates += item['size_bytes']
            else:
                metadata_bytes += item['size_bytes']
            if name == LEGACY_QUEUE and not 0 < item['size_bytes'] <= MAX_QUEUE_METADATA:
                raise ValueError('Historical queue metadata exceeds its byte budget.')
        if (metadata_bytes > 512 * 1024**2 or media_bytes > 32 * 1024**3
                or input_bytes > transcription.MAX_INPUT_BYTES
                or metadata_bytes + queue_candidates > 512 * 1024**2 + MAX_QUEUE_BYTES):
            raise ValueError('Historical common-format sidecars exceed their byte budgets.')
    # None was a documented empty pending component only in legacy v5.
    if 'pending' in manifest and manifest['pending'] is None and layout != 'state-reading':
        raise ValueError('Missing historical pending-import component.')
    return layout


def is_state_path(value):
    return isinstance(value, str) and bool(re.fullmatch(
        r'state/historical-backups/[0-9a-f]{64}/(?:manifest\.json|files/[0-9a-f]{64})', value))


def _file_key(name):
    return sha256(name.encode('utf-8')).hexdigest()


def _payload_entries(manifest):
    _, entries, _ = source_inventory(manifest)
    return [dict(filename=_file_key(item['filename']), size_bytes=item['size_bytes'],
                 sha256=item['sha256']) for item in entries]


def _manifest(path, digest):
    before = regular(path)
    if not 0 < before.st_size <= MAX_MANIFEST:
        raise ValueError('Historical state manifest exceeds its size budget.')
    with _open_state_file(path, _stamp(before)) as stream:
        native_before = stream_change_time(stream)
        raw = stream.read(before.st_size + 1)
        if (stream_change_time(stream) != native_before
                or _stamp(os.fstat(stream.fileno())) != _stamp(before)):
            raise ValueError('Historical state manifest changed during read.')
    if (len(raw) != before.st_size or _stamp(regular(path)) != _stamp(before)
            or sha256(raw).hexdigest() != digest):
        raise ValueError('Historical state manifest checksum mismatch.')
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite state.')))
    except (UnicodeError, RecursionError) as exc:
        raise ValueError('Invalid historical state manifest.') from exc
    validate_manifest(value)
    # This is inert provenance, not an executable replay. The enclosing original
    # restore already validated the catalog/pending components before retention.
    return raw, value


def _check_cancelled(cancelled):
    if cancelled():
        raise InterruptedError('Historical backup verification cancelled.')


def state_paths(root, *, cancelled=lambda: False):
    _check_cancelled(cancelled)
    base = Path(root) / DIRECTORY
    if not optional_present(base):
        _check_cancelled(cancelled)
        return ()
    local_path(base, exists=True)
    regular(base, directory=True)
    archives, result, selected = 0, [], []
    with os.scandir(base) as children:
        for entry in children:
            _check_cancelled(cancelled)
            if len(selected) >= MAX_ARCHIVES:
                raise ValueError('Too many historical recovery archives.')
            selected.append(Path(entry.path))
    for archive in sorted(selected):
        _check_cancelled(cancelled)
        archives += 1
        if archives > MAX_ARCHIVES or not _HASH.fullmatch(archive.name):
            raise ValueError('Invalid historical backup namespace or archive count.')
        regular(archive, directory=True)
        names = set()
        with os.scandir(archive) as children:
            for entry in children:
                _check_cancelled(cancelled)
                names.add(entry.name)
                if len(names) > 2:
                    raise ValueError('Historical backup has unexpected files.')
        if names != {'manifest.json', 'files'}:
            raise ValueError('Historical backup has unexpected files.')
        regular(archive / 'files', directory=True)
        _check_cancelled(cancelled)
        _, manifest = _manifest(archive / 'manifest.json', archive.name)
        _check_cancelled(cancelled)
        entries = _payload_entries(manifest)
        _inventory(archive / 'files', entries, cancelled)
        result.append(archive / 'manifest.json')
        for entry in entries:
            _check_cancelled(cancelled)
            result.append(archive / 'files' / entry['filename'])
    _check_cancelled(cancelled)
    return tuple(sorted(result))


def validate_state_tree(root, *, cancelled=lambda: False):
    paths = state_paths(root, cancelled=cancelled)
    for path in paths:
        _check_cancelled(cancelled)
        if path.name == 'manifest.json':
            _, manifest = _manifest(path, path.parent.name)
            _check_cancelled(cancelled)
            verify_state(path.parent / 'files', None, _payload_entries(manifest), cancelled=cancelled,
                         max_bytes=MAX_TYPED_ARCHIVE_BYTES)
            _validate_transcription(path.parent / 'files', manifest, stored=True, cancelled=cancelled)
            _validate_queue(path.parent / 'files', manifest, stored=True, cancelled=cancelled)
    _check_cancelled(cancelled)


def retain_state(source, stage, manifest, expected_manifest_sha256, *, cancelled=lambda: False):
    """Retain original bytes as registered recovery data in a private stage."""
    _check_cancelled(cancelled)
    source = local_path(source, exists=True)
    raw, stored = _manifest(source / 'manifest.json', expected_manifest_sha256)
    _check_cancelled(cancelled)
    if stored != manifest:
        raise ValueError('Historical state manifest changed during restoration.')
    archive = Path(stage) / DIRECTORY / expected_manifest_sha256
    archive.mkdir(parents=True, mode=0o700)
    with (archive / 'manifest.json').open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    subdirectory, entries, ignored = source_inventory(manifest)
    verify_state(source / subdirectory, archive / 'files', entries,
                 cancelled=cancelled, destination_name=_file_key, ignored=ignored,
                 max_bytes=MAX_TYPED_ARCHIVE_BYTES)
    _validate_transcription(archive / 'files', manifest, stored=True, cancelled=cancelled)
    _validate_queue(archive / 'files', manifest, stored=True, cancelled=cancelled)
    sync_directory(archive)
    _check_cancelled(cancelled)
    prefix = (Path(DIRECTORY) / expected_manifest_sha256).as_posix()
    return [dict(path=prefix + '/manifest.json', size_bytes=len(raw), sha256=expected_manifest_sha256),
            *[dict(path=prefix + '/files/' + entry['filename'],
                   size_bytes=entry['size_bytes'], sha256=entry['sha256'])
              for entry in _payload_entries(manifest)]]


def _validate_transcription(source, manifest, *, stored, cancelled):
    from .legacy_transcription import validate_historical
    subdirectory, entries, _ = source_inventory(manifest)
    normalized = [dict(row, filename=('state/' if subdirectory else '') + row['filename'])
                  for row in entries]
    def resolve(name):
        original = name.removeprefix('state/') if subdirectory else name
        return Path(source) / (_file_key(original) if stored else original)
    validate_historical(normalized, resolve, cancelled=cancelled)


def verify_source(source, manifest, *, cancelled=lambda: False):
    """Read-only exact historical content and typed ASR cross-reference checks."""
    _check_cancelled(cancelled)
    subdirectory, entries, ignored = source_inventory(manifest)
    source = Path(source) / subdirectory
    verify_state(source, None, entries, cancelled=cancelled, ignored=ignored,
                 max_bytes=MAX_TYPED_ARCHIVE_BYTES)
    _validate_transcription(source, manifest, stored=False, cancelled=cancelled)
    _validate_queue(source, manifest, stored=False, cancelled=cancelled)
    _check_cancelled(cancelled)


def _validate_queue(source, manifest, *, stored, cancelled):
    from .audio.legacy_playlist_state import validate_historical
    subdirectory, entries, _ = source_inventory(manifest)
    normalized = [dict(row, filename=('state/' if subdirectory else '') + row['filename'])
                  for row in entries]
    def resolve(name):
        original = name.removeprefix('state/') if subdirectory else name
        return Path(source) / (_file_key(original) if stored else original)
    selected = validate_historical(normalized, resolve, cancelled=cancelled)
    if manifest_layout(manifest) == 'root':
        from . import legacy_transcription_schema as transcription
        metadata = 0
        for row in normalized:
            name = row['filename']
            if (name in selected or _GENERATED_MEDIA.fullmatch(name)
                    or name.startswith(transcription.PREFIX) and transcription.is_input(name)):
                continue
            metadata += row['size_bytes']
        if metadata > 512 * 1024**2:
            raise ValueError('Unreferenced historical input files exceed the metadata byte budget.')
