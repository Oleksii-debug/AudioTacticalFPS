"""Portable definitions of supplied transcription jobs and retained inputs.

The definition, original provenance and content hashes survive a library move.
Old absolute source locations are inert metadata. A supervisor binds a fresh
execution; backup validation never executes or imports the private runtime.
"""
from datetime import datetime
from pathlib import PurePosixPath
import re
import unicodedata

from .audio.jobs import checked_directory, regular_file, file_identity
from .audio.model_manifest import _read_json_snapshot, digest_file, local_path
from .audio.paths import filename_component
from .transcription_receipt import validate_settings

DIRECTORY = 'transcription-jobs'
SCHEMA = 'carr-supplied-transcription-job/1'
MAX_INPUTS = 1000
MAX_ENTRIES = 20000
MAX_JOB_BYTES = 32 * 1024**3
MAX_JSON_BYTES = 16 * 1024**2
MAX_LOG_BYTES = 16 * 1024**2
EXTENSIONS = frozenset(('.mp3', '.wav', '.m4a', '.mp4', '.ogg', '.opus', '.flac',
                        '.aac', '.wma', '.webm', '.mkv', '.3gp', '.amr', '.m4b'))
JOB_ID = re.compile('[0-9a-f]{32}\\Z')
_CONTENT_HASH = re.compile('[0-9a-f]{64}\\Z')


def validate_termination(value, *, state, exit_code):
    """Validate bounded supervisor facts without retaining child output.

    The observation says when the exit code was obtained, not why a native
    process exited. In particular, a negative code is not an OOM diagnosis,
    and an exit first observed after cleanup need not have been caused by it.
    """
    reasons = {
        'prelaunch_error': ('prelaunch',),
        'launch_error': ('launch',),
        'supervisor_error': ('running',),
        'finalization_error': ('finalizing',),
        'deadline_exceeded': ('running',),
        'diagnostic_limit': ('running',),
        'worker_exit': ('running',),
        'worker_stopped': ('running',),
        'cancel_requested': ('prelaunch', 'launch', 'running', 'finalizing'),
    }
    if (type(value) is not dict or set(value) != {'phase', 'reason', 'exit_observation'}
            or any(type(item) is not str for item in value.values())
            or value['reason'] not in reasons or value['phase'] not in reasons[value['reason']]
            or value['exit_observation'] not in ('unavailable', 'before_cleanup', 'after_cleanup')):
        raise ValueError('Invalid transcription termination diagnostics.')
    cancelled = value['reason'] in ('cancel_requested', 'worker_stopped')
    if state != ('cancelled' if cancelled else 'failed'):
        raise ValueError('Transcription termination does not match its terminal state.')
    if exit_code is not None and (type(exit_code) is not int or not -(2**31) <= exit_code <= 2**32 - 1):
        raise ValueError('Invalid observed transcription exit code.')
    if (exit_code is None) != (value['exit_observation'] == 'unavailable'):
        raise ValueError('Transcription exit code does not match its observation.')
    if value['phase'] in ('prelaunch', 'launch') and exit_code is not None:
        raise ValueError('A transcription exit was not observed before launch completed.')
    if value['reason'] in ('worker_exit', 'worker_stopped'):
        if (value['exit_observation'] != 'before_cleanup' or exit_code in (None, 0)
                or value['reason'] == 'worker_stopped' and exit_code != 130):
            raise ValueError('Invalid observed transcription worker termination.')
    return value


def check_cancelled(cancelled):
    if cancelled():
        raise InterruptedError('Transcription stopped. Retained inputs and sealed checkpoints remain available.')


def content_hash(value):
    if type(value) is not str or not _CONTENT_HASH.fullmatch(value):
        raise ValueError('Invalid transcription content identity.')
    return value


def relative_path(value):
    if (type(value) is not str or not value or len(value) > 4096 or '\\' in value
            or any(part in ('', '.', '..') for part in value.split('/'))):
        raise ValueError('Invalid transcription artifact path.')
    result = PurePosixPath(value)
    if result.is_absolute() or len(result.parts) > 12:
        raise ValueError('Invalid transcription artifact path.')
    for part in result.parts:
        filename_component(part)
    return result


def regular(path):
    info = regular_file(local_path(path))
    if info.st_nlink != 1:
        raise ValueError('Transcription files must not have hard-link aliases.')
    return info


def _require_unicode(value, message):
    """Reject escaped surrogates before accepting portable UTF-8 metadata."""
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise ValueError(message) from None


def admit_input_path(path, aliases, directories):
    """Admit one owned input without portable file/directory or spelling conflicts."""
    alias = tuple(unicodedata.normalize('NFC', part).casefold() for part in path.parts)
    if alias in aliases:
        raise ValueError('Duplicate transcription input path.')
    if alias in directories:
        raise ValueError('Transcription input paths collide as files and directories.')
    for depth in range(1, len(alias)):
        prefix, spelling = alias[:depth], path.parts[:depth]
        if prefix in aliases:
            raise ValueError('Transcription input paths collide as files and directories.')
        if directories.setdefault(prefix, spelling) != spelling:
            raise ValueError('Transcription input directory paths have ambiguous spellings.')
    aliases.add(alias)


def validate_definition(value, *, identity=None, cancelled=lambda: False):
    check_cancelled(cancelled)
    keys = {'schema', 'id', 'title', 'created', 'settings', 'runtime_manifest_sha256',
            'model_sha256', 'inputs', 'source_provenance'}
    if (type(value) is not dict or set(value) != keys or value['schema'] != SCHEMA
            or type(value['id']) is not str or not JOB_ID.fullmatch(value['id'])
            or identity is not None and value['id'] != identity):
        raise ValueError('Invalid supplied-transcription job definition.')
    if (type(value['title']) is not str or not value['title'].strip() or len(value['title']) > 200
            or any(ord(c) < 32 for c in value['title'])):
        raise ValueError('Invalid transcription job title.')
    _require_unicode(value['title'], 'Invalid transcription job title.')
    if type(value['created']) is not str or len(value['created']) > 64:
        raise ValueError('Invalid transcription creation timestamp.')
    _require_unicode(value['created'], 'Invalid transcription creation timestamp.')
    try:
        if datetime.fromisoformat(value['created']).utcoffset() is None:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('Invalid transcription creation timestamp.') from None
    if validate_settings(value['settings']) != value['settings']:
        raise ValueError('The transcription definition must capture every setting.')
    content_hash(value['runtime_manifest_sha256'])
    content_hash(value['model_sha256'])
    inputs, provenance = value['inputs'], value['source_provenance']
    if (type(inputs) is not list or not 1 <= len(inputs) <= MAX_INPUTS
            or type(provenance) is not list or len(provenance) != len(inputs)):
        raise ValueError('Invalid transcription input inventory.')
    aliases, directories, total = set(), {}, 0
    for row, origin in zip(inputs, provenance):
        check_cancelled(cancelled)
        if type(row) is not dict or set(row) != {'path', 'root', 'relative', 'bytes', 'sha256'}:
            raise ValueError('Invalid transcription input entry.')
        path, root, relative = relative_path(row['path']), relative_path(row['root']), relative_path(row['relative'])
        if (len(root.parts) != 2 or root.parts[0] != 'inputs'
                or not re.fullmatch('root-[0-9]{1,4}', root.parts[1]) or path != root / relative
                or path.suffix.lower() not in EXTENSIONS):
            raise ValueError('A transcription input is outside its owned source folder.')
        admit_input_path(path, aliases, directories)
        if type(row['bytes']) is not int or not 0 < row['bytes'] <= MAX_JOB_BYTES:
            raise ValueError('Invalid transcription input size.')
        total += row['bytes']
        content_hash(row['sha256'])
        origin_keys = {'path', 'root', 'relative', 'bytes', 'sha256'}
        if (type(origin) is not dict or set(origin) not in (origin_keys, origin_keys | {'media_conversion'})
                or type(origin['bytes']) is not int
                or origin['bytes'] != row['bytes'] or origin['sha256'] != row['sha256']
                or origin['relative'] != row['relative']):
            raise ValueError('Transcription source provenance does not match the retained input.')
        # The existing reader validates foreign-platform provenance without
        # opening a path. The snapshot only ever reads the owned relative copy.
        from .reader.narration import _original_path
        for name in ('path', 'root'):
            if type(origin[name]) is not str:
                raise ValueError('Invalid original transcription source location.')
            _require_unicode(origin[name], 'Invalid original transcription source location.')
            _original_path(origin[name])
        if 'media_conversion' in origin:
            from .transcription_media import validate_media_provenance
            validate_media_provenance(origin['media_conversion'], row)
    if total > MAX_JOB_BYTES:
        raise ValueError('Transcription inputs exceed the retained byte budget.')
    check_cancelled(cancelled)
    return value


def read_definition(job, *, cancelled=lambda: False):
    check_cancelled(cancelled)
    job = checked_directory(job)
    check_cancelled(cancelled)
    definition_path = job / 'job.json'
    definition_identity = file_identity(regular(definition_path))
    check_cancelled(cancelled)
    value, checksum = _read_json_snapshot(definition_path, max_bytes=MAX_JSON_BYTES)
    check_cancelled(cancelled)
    current = file_identity(regular(definition_path))
    check_cancelled(cancelled)
    if current != definition_identity:
        raise ValueError('The transcription definition changed during verification.')
    validate_definition(value, identity=job.name, cancelled=cancelled)
    observed = []
    for row, origin in zip(value['inputs'], value['source_provenance']):
        check_cancelled(cancelled)
        path = job.joinpath(*relative_path(row['path']).parts)
        info = regular(path)
        identity = file_identity(info)
        check_cancelled(cancelled)
        if info.st_size != row['bytes']:
            raise ValueError('A retained transcription input failed its content check.')
        actual = digest_file(path, cancelled=cancelled, max_bytes=row['bytes'])
        check_cancelled(cancelled)
        if actual != row['sha256']:
            raise ValueError('A retained transcription input failed its content check.')
        current = file_identity(regular(path))
        check_cancelled(cancelled)
        if current != identity:
            raise ValueError('A retained transcription input changed during verification.')
        # The receipt is inert, but its declared PCM geometry must still
        # describe the hash-verified owned bytes, even after converter removal.
        if 'media_conversion' in origin:
            from .transcription_media import verify_retained_pcm
            verify_retained_pcm(path, origin['media_conversion'], expected_identity=identity)
            check_cancelled(cancelled)
        observed.append((path, identity))
    check_cancelled(cancelled)
    actual = digest_file(definition_path, cancelled=cancelled, max_bytes=MAX_JSON_BYTES)
    check_cancelled(cancelled)
    if actual != checksum:
        raise ValueError('The transcription definition changed during verification.')
    # Detect persistent replacements of an earlier input while later inputs
    # or the definition were being checked. This is not a filesystem lock.
    for path, identity in observed:
        check_cancelled(cancelled)
        current = file_identity(regular(path))
        check_cancelled(cancelled)
        if current != identity:
            raise ValueError('A retained transcription input changed during verification.')
    current = file_identity(regular(definition_path))
    check_cancelled(cancelled)
    if current != definition_identity:
        raise ValueError('The transcription definition changed during verification.')
    check_cancelled(cancelled)
    return value
