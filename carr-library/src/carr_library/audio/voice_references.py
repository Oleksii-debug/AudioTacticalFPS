"""Consent-bound local reference preparation over current PCM and recording owners.

This module stores consent assertions and verified reference copies, not engines,
embeddings or a replacement voice-package catalogue. Prepared PCM is not a
generated cloned voice. Machine-local runtime admission belongs to the existing
package-maintenance owner and is deliberately absent from portable state.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import mkdtemp
from uuid import uuid4

from .cleanup import AudioCleanupPending, retained_state_lock, wait_for_cleanup, pending_cleanup
from .ffmpeg import measure_peak, measure_silence, wav_info
from .jobs import (checked_directory, file_identity, regular_file, verified_reader,
                   sha256_file, publish_new, publish_noreplace,
                   _sync_directory)
from .recording import RecordingService
from ..durable_state import atomic_json, encode as _metadata_bytes
from ..ingest.writer_guard import exclusive_writer

DIRECTORY = 'state/audio/voice-references'
SCHEMA = 'carr-voice-reference-review/1'
MAX_REFERENCES = 256
MAX_REFERENCE_BYTES = 64 * 1024**2
MAX_TOTAL_REFERENCE_BYTES = 1024**3
MAX_DOCUMENT_BYTES = 128 * 1024
MAX_INTERVALS = 1000
_ID = re.compile(r'[0-9a-f]{32}\Z')
_SHA = re.compile(r'[0-9a-f]{64}\Z')
_PACKAGE_ID = re.compile(r'[a-z0-9][a-z0-9._-]{0,127}\Z')
_VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?\Z')
_TIME = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z')
_AUTHORITY = object()
_MUTATION = ContextVar('voice_reference_mutation', default=None)
USES = frozenset(('prepare', 'synthesize', 'export'))
_ACTIONS = frozenset(('preview', 'create', 'install', 'activate', 'bind',
                      'synthesize', 'export', 'deactivate', 'delete'))
_STATES = frozenset(('active', 'revocation_pending', 'revoked', 'deletion_pending', 'deleted'))


class ReferenceAuthorizationError(PermissionError):
    """Valid local state denies this use; corruption and I/O errors stay distinct."""


class VoiceReferenceCommittedError(RuntimeError):
    """A durable change succeeded before a later sync/cleanup failure."""
    def __init__(self, message, result):
        super().__init__(message)
        self.result = result



def _committed(result):
    outcome = _MUTATION.get()
    if outcome is not None:
        outcome['result'] = deepcopy(result)
    return result


def _mutation(method):
    """Preserve the last observed commit through outer writer/lock teardown."""
    @wraps(method)
    def changed(*args, **kwargs):
        outcome = {'result': None}
        marker = _MUTATION.set(outcome)
        try:
            return method(*args, **kwargs)
        except BaseException as exc:
            result = outcome['result']
            if result is not None:
                if isinstance(exc, VoiceReferenceCommittedError):
                    raise
                if isinstance(exc, Exception):
                    raise VoiceReferenceCommittedError(
                        'A reference change was saved before a later verification or cleanup failure.',
                        result) from exc
                exc.committed_result = result
            raise
        finally:
            _MUTATION.reset(marker)
            if outcome['result'] is not None:
                _committed(outcome['result'])
    return changed

def _cancel(cancelled):
    if not callable(cancelled):
        raise ValueError('A reference cancellation callback is required.')
    if cancelled():
        raise InterruptedError('Voice reference preparation cancelled.')


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _stamp(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _time(value):
    if type(value) is not str or _TIME.fullmatch(value) is None:
        raise ValueError('Use an explicit UTC time in YYYY-MM-DDTHH:MM:SSZ form.')
    try:
        result = datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except ValueError:
        raise ValueError('The consent time is not a valid UTC date.') from None
    if _stamp(result) != value:
        raise ValueError('The consent time is not canonical UTC.')
    return result


def _text(value, label, maximum):
    if (type(value) is not str or not value.strip() or value != value.strip()
            or len(value) > maximum or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in value)):
        raise ValueError('Use a nonempty, bounded ' + label + '.')
    value.encode('utf-8')
    return value


def _sha(value):
    if type(value) is not str or _SHA.fullmatch(value) is None:
        raise ValueError('An exact lowercase SHA256 is required.')
    return value


def _identity(value):
    if type(value) is not str or _ID.fullmatch(value) is None:
        raise ValueError('Choose a saved voice reference identity.')
    return value


def _present(path):
    try:
        Path(path).lstat()
    except FileNotFoundError:
        return False
    return True


def _regular(path):
    info = regular_file(path)
    if info.st_nlink != 1:
        raise ValueError('Voice reference data must not have hard-link aliases.')
    return info


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate voice reference metadata fields.')
        value[key] = item
    return value


def _decode(raw):
    def invalid(value):
        raise ValueError('Non-finite reference metadata is not supported.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique, parse_constant=invalid)


def validate_consent(value):
    fields = {'speaker', 'authority', 'rights_basis', 'uses', 'issued_utc', 'expires_utc', 'attested'}
    if type(value) is not dict or set(value) != fields:
        raise ValueError('Unsupported consent assertion fields.')
    _text(value['speaker'], 'speaker label', 128)
    _text(value['rights_basis'], 'rights statement', 2000)
    if value['authority'] not in ('self', 'authorized-representative') or value['attested'] is not True:
        raise ValueError('Explicit self or authorized-representative consent attestation is required.')
    uses = value['uses']
    if (type(uses) is not list or not uses or len(uses) > len(USES)
            or any(type(item) is not str or item not in USES for item in uses)
            or len(set(uses)) != len(uses) or 'prepare' not in uses):
        raise ValueError('Select explicit allowed uses including reference preparation.')
    issued = _time(value['issued_utc'])
    if value['expires_utc'] is not None and _time(value['expires_utc']) <= issued:
        raise ValueError('Consent expiry must be later than its issue time.')
    return deepcopy(value)


def package_identity(value):
    if type(value) is not dict or set(value) != {'engine', 'id', 'version', 'manifest_sha256'}:
        raise ValueError('An exact existing-owner package identity is required.')
    if value['engine'] not in ('holos', 'openvoice', 'omnivoice'):
        raise ValueError('Unsupported existing-owner voice package engine.')
    if (type(value['id']) is not str or _PACKAGE_ID.fullmatch(value['id']) is None
            or type(value['version']) is not str or len(value['version']) > 128
            or _VERSION.fullmatch(value['version']) is None):
        raise ValueError('Invalid existing-owner package id or version.')
    _sha(value['manifest_sha256'])
    return dict(value)


def _audio(value):
    fields = {'sha256', 'size_bytes', 'sample_rate', 'channels', 'frames', 'sample_width', 'duration_seconds'}
    if type(value) is not dict or set(value) != fields:
        raise ValueError('Unsupported reference PCM identity.')
    _sha(value['sha256'])
    if (type(value['size_bytes']) is not int or not 1 <= value['size_bytes'] <= MAX_REFERENCE_BYTES
            or type(value['sample_rate']) is not int or not 8000 <= value['sample_rate'] <= 192000
            or type(value['channels']) is not int or value['channels'] not in (1, 2)
            or type(value['frames']) is not int or value['frames'] < 1
            or type(value['sample_width']) is not int or value['sample_width'] != 2
            or type(value['duration_seconds']) not in (int, float)
            or value['duration_seconds'] != value['frames'] / value['sample_rate']
            or value['frames'] * value['channels'] * 2 > value['size_bytes']):
        raise ValueError('Invalid bounded reference PCM properties.')


def _inspection(value, audio):
    if type(value) is not dict or set(value) != {'peak', 'silence', 'warnings', 'quality'}:
        raise ValueError('Unsupported reference inspection metadata.')
    if value['quality'] != 'NOT_QUALIFIED':
        raise ValueError('PCM inspection cannot qualify a voice or speaker identity.')
    peak = value['peak']
    if (type(peak) is not dict
            or set(peak) != {'peak', 'clipped', 'frames', 'sample_rate', 'channels', 'duration_seconds'}
            or type(peak['peak']) not in (int, float) or not 0 <= peak['peak'] <= 1
            or type(peak['clipped']) is not bool or peak['clipped'] != (peak['peak'] >= 32767 / 32768)):
        raise ValueError('Invalid factual peak measurement.')
    for key in ('frames', 'sample_rate', 'channels', 'duration_seconds'):
        if peak[key] != audio[key]:
            raise ValueError('Peak measurement differs from the reference PCM identity.')
    silence = value['silence']
    fields = {'sha256', 'sample_rate', 'channels', 'frames', 'duration_seconds', 'criteria',
              'interval_count', 'retained_interval_count', 'omitted_interval_count',
              'qualifying_frames', 'max_intervals', 'intervals'}
    if type(silence) is not dict or set(silence) != fields:
        raise ValueError('Unsupported silence inspection metadata.')
    for key in ('sha256', 'sample_rate', 'channels', 'frames', 'duration_seconds'):
        if silence[key] != audio[key]:
            raise ValueError('Silence measurement differs from the reference PCM identity.')
    criteria = silence['criteria']
    if (type(criteria) is not dict or set(criteria) != {'threshold_dbfs', 'threshold_pcm16',
            'minimum_seconds', 'minimum_frames', 'channel_rule', 'frame_bounds'}
            or criteria['channel_rule'] != 'every-channel-at-or-below'
            or criteria['frame_bounds'] != 'start-inclusive-end-exclusive'):
        raise ValueError('Unsupported reference silence criteria.')
    from .ffmpeg import _silence_criteria, _silence_minimum_frames
    import math
    threshold, minimum, cap = _silence_criteria(criteria['threshold_dbfs'],
                                               criteria['minimum_seconds'], silence['max_intervals'])
    if (cap > MAX_INTERVALS or criteria['minimum_frames'] != _silence_minimum_frames(minimum, audio['sample_rate'])
            or criteria['threshold_pcm16'] != math.floor(32768 * 10 ** (threshold / 20))):
        raise ValueError('Reference silence criteria changed.')
    for key in ('interval_count', 'retained_interval_count', 'omitted_interval_count', 'qualifying_frames'):
        if type(silence[key]) is not int or silence[key] < 0:
            raise ValueError('Invalid silence inspection count.')
    rows = silence['intervals']
    if (type(rows) is not list or len(rows) > cap
            or len(rows) != silence['retained_interval_count']
            or silence['interval_count'] != len(rows) + silence['omitted_interval_count']
            or silence['interval_count'] > audio['frames']
            or silence['qualifying_frames'] > audio['frames']):
        raise ValueError('Inconsistent bounded silence inspection.')
    previous, retained_frames = -1, 0
    for row in rows:
        if (type(row) is not dict or set(row) != {'start_frame', 'end_frame', 'frames'}
                or any(type(row[key]) is not int for key in row)
                or not 0 <= row['start_frame'] < row['end_frame'] <= audio['frames']
                or row['start_frame'] <= previous or row['frames'] != row['end_frame'] - row['start_frame']
                or row['frames'] < criteria['minimum_frames']):
            raise ValueError('Invalid half-open reference silence interval.')
        previous = row['end_frame']
        retained_frames += row['frames']
    if retained_frames > silence['qualifying_frames']:
        raise ValueError('Silence inspection exceeds its total frame count.')
    expected = _warnings(peak, silence)
    if value['warnings'] != expected:
        raise ValueError('Reference review warnings changed.')


def _warnings(peak, silence):
    rows = []
    if peak['clipped']:
        rows.append('PCM reaches the integer peak; listen and review possible clipping.')
    if silence['interval_count']:
        rows.append('The selected silence criterion found intervals; listen and review their intended content.')
    rows.append('These measurements do not establish speaker consent, cloning quality or intelligibility.')
    return rows


def validate_record(value, *, identity=None):
    fields = {'schema', 'id', 'name', 'revision', 'created_utc', 'updated_utc', 'state',
              'origin', 'audio', 'inspection', 'consent', 'package_binding', 'revocation'}
    if type(value) is not dict or set(value) != fields or value['schema'] != SCHEMA:
        raise ValueError('Unsupported voice reference record.')
    _identity(value['id'])
    if identity is not None and value['id'] != identity:
        raise ValueError('Voice reference record identity differs from its directory.')
    _text(value['name'], 'reference name', 128)
    if type(value['revision']) is not int or not 1 <= value['revision'] <= 1000000:
        raise ValueError('Invalid voice reference revision.')
    created, updated = _time(value['created_utc']), _time(value['updated_utc'])
    if updated < created or value['state'] not in _STATES:
        raise ValueError('Invalid reference lifecycle state.')
    _audio(value['audio'])
    deleted = value['state'] in ('deletion_pending', 'deleted')
    if deleted:
        if value['name'] != 'Deleted reference' or any(value[key] is not None for key in ('origin', 'inspection', 'consent')):
            raise ValueError('Deleted reference tombstones must omit personal statements.')
    else:
        validate_consent(value['consent'])
        origin = value['origin']
        if type(origin) is not dict or origin.get('kind') not in ('import', 'recording'):
            raise ValueError('Unsupported prepared reference origin.')
        if origin['kind'] == 'import':
            if set(origin) != {'kind', 'filename', 'source_sha256'}:
                raise ValueError('Unsupported reference import provenance.')
            _text(origin['filename'], 'source filename', 255)
            if '/' in origin['filename'] or '\\' in origin['filename'] or ':' in origin['filename']:
                raise ValueError('Reference provenance must not select an external path.')
            _sha(origin['source_sha256'])
            if origin['source_sha256'] != value['audio']['sha256']:
                raise ValueError('The prepared reference differs from its original input bytes.')
        else:
            if set(origin) != {'kind', 'recording_id', 'receipt_sha256', 'source_sha256'}:
                raise ValueError('Unsupported recording reference provenance.')
            _identity(origin['recording_id'])
            _sha(origin['receipt_sha256'])
            _sha(origin['source_sha256'])
            if origin['source_sha256'] != value['audio']['sha256']:
                raise ValueError('The prepared reference differs from its recording receipt.')
        _inspection(value['inspection'], value['audio'])
    binding = value['package_binding']
    if binding is not None:
        if type(binding) is not dict or set(binding) != {'package', 'profile_id', 'runtime_manifest_sha256', 'runtime_root_sha256'}:
            raise ValueError('Unsupported package-to-consent binding.')
        package_identity(binding['package'])
        _identity(binding['profile_id'])
        _sha(binding['runtime_manifest_sha256'])
        _sha(binding['runtime_root_sha256'])
    revocation = value['revocation']
    if value['state'] == 'active':
        if revocation is not None:
            raise ValueError('An active reference must not hide a revocation request.')
    else:
        if type(revocation) is not dict or set(revocation) != {'requested_utc', 'completed_utc', 'reason'}:
            raise ValueError('Invalid reference revocation record.')
        requested = _time(revocation['requested_utc'])
        _text(revocation['reason'], 'revocation reason', 1024)
        if requested < created:
            raise ValueError('Revocation predates the retained reference.')
        if value['state'] == 'revocation_pending':
            if revocation['completed_utc'] is not None:
                raise ValueError('Pending runtime revocation cannot claim completion.')
        elif (revocation['completed_utc'] is None
              or _time(revocation['completed_utc']) < requested):
            raise ValueError('Completed revocation requires its actual completion time.')
    if len(_metadata_bytes(value)) > MAX_DOCUMENT_BYTES:
        raise ValueError('Voice reference metadata exceeds its byte budget.')
    return value


def _grant_current(record, action):
    if action in ('preview', 'deactivate', 'delete'):
        if action == 'preview' and record['state'] in ('deletion_pending', 'deleted'):
            raise ReferenceAuthorizationError('The retained reference is being deleted or has been deleted.')
        return
    if record['state'] != 'active':
        raise ReferenceAuthorizationError('The voice reference consent is not active.')
    consent = record['consent']
    now = _now()
    if _time(consent['issued_utc']) > now:
        raise ReferenceAuthorizationError('The consent assertion is not yet effective.')
    if consent['expires_utc'] is not None and now >= _time(consent['expires_utc']):
        raise ReferenceAuthorizationError('The voice reference consent has expired.')
    use = 'export' if action == 'export' else 'synthesize' if action in ('synthesize', 'activate') else 'prepare'
    if use not in consent['uses']:
        raise ReferenceAuthorizationError('The selected consent does not permit this use.')


class VoiceReferenceService:
    def __init__(self, library_root, *, expected_root_identity=None):
        if expected_root_identity is not None:
            if (not isinstance(expected_root_identity, (tuple, list)) or len(expected_root_identity) != 2
                    or any(type(value) is not int or value < 0 for value in expected_root_identity)):
                raise ValueError('Invalid trusted library root identity.')
            if not _present(library_root):
                raise ReferenceAuthorizationError('The trusted consent library is missing.')
        self.root = checked_directory(library_root)
        info = self.root.stat()
        self.root_identity = (info.st_dev, info.st_ino)
        if expected_root_identity is not None and tuple(expected_root_identity) != self.root_identity:
            raise ValueError('The trusted voice reference library identity changed.')
        self.directory = self.root / DIRECTORY

    def _root(self):
        root = checked_directory(self.root)
        info = root.stat()
        if (info.st_dev, info.st_ino) != self.root_identity:
            raise ValueError('The voice reference library was replaced.')

    def _path(self, identity):
        self._root()
        return self.directory / _identity(identity)

    @contextmanager
    def _lock(self, *, create=False):
        self._root()
        if not _present(self.directory):
            if not create:
                raise FileNotFoundError('No saved voice references exist in this library.')
            checked_directory(self.directory, create=True)
        checked_directory(self.directory)
        with retained_state_lock(self.directory, 'voice-references'):
            self._root()
            checked_directory(self.directory)
            yield

    def _load(self, identity):
        selected = self._path(identity)
        if not _present(selected):
            raise FileNotFoundError('The saved voice reference is missing.')
        directory = checked_directory(selected)
        path = directory / 'review.json'
        info = _regular(path)
        if info.st_size > MAX_DOCUMENT_BYTES:
            raise ValueError('Voice reference metadata exceeds its byte budget.')
        with verified_reader(path, expected_identity=file_identity(info)) as stream:
            raw = stream.read(MAX_DOCUMENT_BYTES + 1)
        if len(raw) > MAX_DOCUMENT_BYTES:
            raise ValueError('Voice reference metadata exceeds its byte budget.')
        record = validate_record(_decode(raw), identity=identity)
        return record, hashlib.sha256(raw).hexdigest(), file_identity(info)

    def _result(self, record, digest, *, verified=False):
        result = deepcopy(record)
        if record['state'] == 'active':
            try:
                _grant_current(record, 'bind')
            except ReferenceAuthorizationError:
                status = 'EXPIRED_OR_NOT_YET_EFFECTIVE'
            else:
                status = 'BOUND_PREPARED_PACKAGE' if record['package_binding'] else 'PREPARED_REFERENCE'
        else:
            status = record['state'].upper()
        path = self.directory / record['id'] / 'reference.wav'
        result.update(document_sha256=digest, status=status,
                      path=str(path) if record['state'] not in ('deletion_pending', 'deleted') else None,
                      audio_verified=bool(verified), runtime_admission='NOT_CHECKED',
                      cloning_quality='NOT_QUALIFIED',
                      preparation='REFERENCE_PREPARED_ONLY')
        return result

    def _verify_audio(self, record, cancelled):
        _cancel(cancelled)
        path = self._path(record['id']) / 'reference.wav'
        if record['state'] == 'deleted':
            if _present(path):
                raise ValueError('A deleted reference unexpectedly retained PCM.')
            return
        if record['state'] == 'deletion_pending' and not _present(path):
            return
        info = _regular(path)
        if info.st_size != record['audio']['size_bytes']:
            raise ValueError('The retained reference size differs from its receipt.')
        identity = file_identity(info)
        with verified_reader(path, expected_identity=identity):
            wave = wav_info(path)
            expected = record['audio']
            if (wave.rate != expected['sample_rate'] or wave.channels != expected['channels']
                    or wave.frames != expected['frames']
                    or sha256_file(path, cancelled=cancelled, expected_identity=identity) != expected['sha256']):
                raise ValueError('The retained reference differs from its verified PCM identity.')

    def get(self, identity, *, verify_audio=True, cancelled=lambda: False):
        if type(verify_audio) is not bool:
            raise ValueError('Choose an explicit reference verification mode.')
        with self._lock():
            record, digest, _ = self._load(identity)
            if verify_audio:
                self._verify_audio(record, cancelled)
            self._root()
            return self._result(record, digest, verified=verify_audio)

    def _records(self, cancelled):
        if not _present(self.directory):
            return ()
        checked_directory(self.directory)
        rows, entries = [], []
        with os.scandir(self.directory) as stream:
            for entry in stream:
                _cancel(cancelled)
                if len(entries) >= MAX_REFERENCES + 1:
                    raise ValueError('The voice reference count exceeds its budget.')
                entries.append(self.directory / entry.name)
        for path in sorted(entries):
            _cancel(cancelled)
            if path.name == '.voice-references.lock':
                if _regular(path).st_size > 1:
                    raise ValueError('Invalid voice reference lock metadata.')
                continue
            if _ID.fullmatch(path.name) is None:
                raise ValueError('Unfinished or unknown voice reference data needs explicit review.')
            checked_directory(path)
            if len(rows) >= MAX_REFERENCES:
                raise ValueError('The voice reference count exceeds its budget.')
            record, digest, _ = self._load(path.name)
            allowed = {'review.json'}
            audio_path = path / 'reference.wav'
            if record['state'] not in ('deletion_pending', 'deleted'):
                allowed.add('reference.wav')
            elif record['state'] == 'deletion_pending' and _present(audio_path):
                allowed.add('reference.wav')
            children = set()
            with os.scandir(path) as stream:
                for child in stream:
                    _cancel(cancelled)
                    if len(children) >= 2:
                        raise ValueError('Unexpected retained voice reference files.')
                    children.add(child.name)
            if children != allowed:
                raise ValueError('Unexpected or missing retained voice reference files.')
            rows.append((record, digest))
        total = sum(row['audio']['size_bytes'] for row, _ in rows if row['state'] != 'deleted')
        if total > MAX_TOTAL_REFERENCE_BYTES:
            raise ValueError('The retained reference byte budget is full.')
        return tuple(rows)

    def list(self, *, cancelled=lambda: False):
        self._root()
        if not _present(self.directory):
            return ()
        with self._lock():
            return tuple(self._result(row, digest) for row, digest in self._records(cancelled))

    @_mutation
    def _save(self, record, expected_sha256):
        self._root()
        current, digest, _ = self._load(record['id'])
        if digest != _sha(expected_sha256):
            raise ValueError('The voice reference changed; review its current revision.')
        validate_record(record, identity=current['id'])
        if record['revision'] != current['revision'] + 1:
            raise ValueError('A voice reference mutation must advance exactly one revision.')
        encoded = _metadata_bytes(record)
        desired = hashlib.sha256(encoded).hexdigest()
        path = self._path(record['id']) / 'review.json'
        if current['package_binding'] is not None or record['package_binding'] is not None:
            # Portable JSON is provenance, never a rollback of machine-local
            # admission. Rebinding explicitly refreshes this denial only after
            # the exact owner transition and reviewed current document agree.
            from .voice_runtime_guard import invalidate_reference_admission
            invalidate_reference_admission(self.root, self.root_identity, record['id'])
        try:
            atomic_json(path, record, replace=True)
        except Exception as exc:
            try:
                saved, actual, _ = self._load(record['id'])
            except Exception:
                raise exc
            if actual == desired:
                raise VoiceReferenceCommittedError(
                    'The reference change was saved; a later durability or cleanup operation failed.',
                    _committed(self._result(saved, actual))) from exc
            raise
        _committed(self._result(record, desired))
        saved, actual, _ = self._load(record['id'])
        if actual != desired:
            raise RuntimeError('Voice reference publication did not retain the reviewed document.')
        return _committed(self._result(saved, actual))

    @_mutation
    def _prepare(self, source, *, name, consent, origin, threshold_dbfs, minimum_seconds,
                 cancelled, on_status, source_guard=lambda: None):
        name = _text(name, 'reference name', 128)
        consent = validate_consent(consent)
        _grant_current({'state': 'active', 'consent': consent}, 'create')
        source = Path(source).absolute()
        source_info = _regular(source)
        if not 1 <= source_info.st_size <= MAX_REFERENCE_BYTES:
            raise ValueError('Choose reference PCM within the 64 MiB preparation limit.')
        source_identity = file_identity(source_info)
        _cancel(cancelled)
        stage = None
        with exclusive_writer(self.root, timeout=0):
            with self._lock(create=True):
                rows = self._records(cancelled)
                if len(rows) >= MAX_REFERENCES or source_info.st_size + sum(
                        row['audio']['size_bytes'] for row, _ in rows if row['state'] != 'deleted') > MAX_TOTAL_REFERENCE_BYTES:
                    raise ValueError('The retained reference count or byte budget is full.')
                identity = uuid4().hex
                destination = self._path(identity)
                if _present(destination):
                    raise FileExistsError('The prepared reference identity already exists.')
                try:
                    stage = Path(mkdtemp(prefix='.pending-reference-', dir=self.directory))
                    stage_identity = stage.stat().st_dev, stage.stat().st_ino
                    with verified_reader(source, expected_identity=source_identity):
                        on_status('Inspecting the explicitly selected local reference PCM.')
                        silence = measure_silence(source, threshold_dbfs=threshold_dbfs,
                            minimum_seconds=minimum_seconds, cancelled=cancelled, on_status=on_status,
                            max_intervals=MAX_INTERVALS, expected_identity=source_identity)
                        peak = measure_peak(source, cancelled=cancelled)
                        if origin.get('source_sha256') is not None and origin['source_sha256'] != silence['sha256']:
                            raise ValueError('The selected recording changed before reference preparation.')
                        origin = {**origin, 'source_sha256': silence['sha256']}
                        audio = {key: silence[key] for key in ('sha256', 'sample_rate', 'channels', 'frames', 'duration_seconds')}
                        audio.update(size_bytes=source_info.st_size, sample_width=2)
                        inspection = {'peak': peak, 'silence': silence,
                                      'warnings': _warnings(peak, silence), 'quality': 'NOT_QUALIFIED'}
                        now = _stamp(_now())
                        record = {'schema': SCHEMA, 'id': identity, 'name': name, 'revision': 1,
                                  'created_utc': now, 'updated_utc': now, 'state': 'active',
                                  'origin': origin, 'audio': audio, 'inspection': inspection,
                                  'consent': consent, 'package_binding': None, 'revocation': None}
                        validate_record(record)
                        publish_new(source, stage / 'reference.wav', expected_identity=source_identity,
                                    expected_sha256=silence['sha256'], cancelled=cancelled)
                        atomic_json(stage / 'review.json', record)
                    _cancel(cancelled)
                    _grant_current(record, 'create')
                    source_guard()
                    self._root()
                    try:
                        publish_noreplace(stage, destination, cancelled=cancelled)
                    except Exception as exc:
                        if not _present(stage) and _present(destination):
                            current = checked_directory(destination).stat()
                            if (current.st_dev, current.st_ino) == stage_identity:
                                saved, digest, _ = self._load(identity)
                                if saved == record:
                                    stage = None
                                    raise VoiceReferenceCommittedError(
                                        'The reference was prepared; a later directory durability operation failed.',
                                        _committed(self._result(saved, digest, verified=True))) from exc
                        raise
                    current = checked_directory(destination).stat()
                    if (current.st_dev, current.st_ino) != stage_identity:
                        raise RuntimeError('The published reference directory is not the owned private stage.')
                    stage = None
                    _committed(self._result(record, hashlib.sha256(_metadata_bytes(record)).hexdigest(), verified=True))
                    saved, digest, _ = self._load(identity)
                    if saved != record or digest != hashlib.sha256(_metadata_bytes(record)).hexdigest():
                        raise RuntimeError('The published reference differs from its reviewed document.')
                    return _committed(self._result(saved, digest, verified=True))
                finally:
                    if stage is not None and _present(stage):
                        current = checked_directory(stage).stat()
                        if (current.st_dev, current.st_ino) != stage_identity:
                            raise RuntimeError('The private reference stage changed identity; cleanup was refused.')
                        shutil.rmtree(stage)

    def prepare_import(self, path, *, name, consent, threshold_dbfs, minimum_seconds,
                       cancelled=lambda: False, on_status=lambda message: None):
        source = Path(path).absolute()
        return self._prepare(source, name=name, consent=consent,
            origin={'kind': 'import', 'filename': source.name}, threshold_dbfs=threshold_dbfs,
            minimum_seconds=minimum_seconds, cancelled=cancelled, on_status=on_status)

    def prepare_recording(self, recording_id, *, name, consent, threshold_dbfs, minimum_seconds,
                          cancelled=lambda: False, on_status=lambda message: None):
        service = RecordingService(self.root)
        identity = _identity(recording_id)
        receipt_path = service.root / (identity + '.json')
        receipt_identity = file_identity(_regular(receipt_path))
        result = None
        try:
            with verified_reader(receipt_path, expected_identity=receipt_identity) as stream:
                raw = stream.read(64 * 1024 + 1)
                if len(raw) > 64 * 1024:
                    raise ValueError('The selected recording receipt exceeds its byte allowance.')
                selected = service.get(identity, cancelled=cancelled)
                receipt = {key: value for key, value in selected.items() if key not in ('path', 'monitor')}
                if _decode(raw) != receipt:
                    raise ValueError('The selected recording receipt changed during preparation.')
                receipt_sha = hashlib.sha256(raw).hexdigest()
                origin = {'kind': 'recording', 'recording_id': identity,
                          'receipt_sha256': receipt_sha, 'source_sha256': selected['audio']['sha256']}
                def current_receipt():
                    if sha256_file(receipt_path, cancelled=cancelled,
                                   expected_identity=receipt_identity) != receipt_sha:
                        raise ValueError('The selected recording receipt changed before publication.')
                result = self._prepare(selected['path'], name=name, consent=consent, origin=origin,
                    threshold_dbfs=threshold_dbfs, minimum_seconds=minimum_seconds,
                    cancelled=cancelled, on_status=on_status, source_guard=current_receipt)
            return result
        except BaseException as exc:
            if result is not None:
                if isinstance(exc, Exception):
                    raise VoiceReferenceCommittedError(
                        'The reference was prepared; its original recording changed after publication.',
                        result) from exc
                exc.committed_result = result
            raise

    def review(self, identity, *, expected_sha256, threshold_dbfs, minimum_seconds,
               cancelled=lambda: False, on_status=lambda message: None):
        with self.authorization(identity, 'preview', expected_sha256=expected_sha256,
                                package=None, cancelled=cancelled) as grant:
            silence = measure_silence(grant.reference_path, threshold_dbfs=threshold_dbfs,
                minimum_seconds=minimum_seconds, cancelled=cancelled, on_status=on_status,
                max_intervals=MAX_INTERVALS, expected_sha256=grant.record['audio']['sha256'])
            peak = measure_peak(grant.reference_path, cancelled=cancelled)
            result = self._result(grant.record, grant.document_sha256, verified=True)
            result['inspection'] = {'peak': peak, 'silence': silence,
                                   'warnings': _warnings(peak, silence), 'quality': 'NOT_QUALIFIED'}
            result['inspection_is_saved'] = False
            return result

    def preview(self, identity, *, expected_sha256, cancelled=lambda: False,
                on_status=None, progress_hub=None):
        """Play only on explicit request; retain exact PCM and consent until close."""
        import time
        from .player import WavePlayer
        from .playback import PlaybackUnavailable

        def report(message):
            if on_status is not None:
                try:
                    on_status(message)
                except Exception:
                    pass  # A progress observer never owns the device lifetime.

        with self.authorization(identity, 'preview', expected_sha256=expected_sha256,
                                package=None, cancelled=cancelled) as grant:
            # The copied payload is private to this invocation. Playback never
            # reopens a user-selectable original after a separate approval step.
            stage = Path(mkdtemp(prefix='.pending-preview-', dir=self.directory))
            stage_identity = stage.stat().st_dev, stage.stat().st_ino
            holds = ExitStack()
            def cleanup_stage():
                if _present(stage):
                    current = checked_directory(stage).stat()
                    if (current.st_dev, current.st_ino) != stage_identity:
                        raise RuntimeError('The owned preview stage changed; cleanup was refused.')
                    shutil.rmtree(stage)
            holds.callback(cleanup_stage)
            player = None
            transferred = False
            try:
                target = stage / 'reference.wav'
                publish_new(grant.reference_path, target,
                            expected_sha256=grant.record['audio']['sha256'], cancelled=cancelled)
                holds.enter_context(verified_reader(target,
                                    expected_identity=file_identity(_regular(target))))
                if sha256_file(target, cancelled=cancelled) != grant.record['audio']['sha256']:
                    raise ValueError('The private preview differs from the authorized reference.')
                player = WavePlayer(progress_hub=progress_hub)
                status = 'UNAVAILABLE'
                observed = None
                if player.available:
                    grant.verify_current()
                    report('Playing the explicitly selected verified reference.')
                    try:
                        player.play(target)
                    except PlaybackUnavailable:
                        status = 'UNAVAILABLE'
                    else:
                        deadline = time.monotonic() + grant.record['audio']['duration_seconds'] + 30
                        while True:
                            observed = player.status()
                            if observed.state in ('completed', 'error', 'unavailable', 'closed'):
                                status = {'completed': 'COMPLETED', 'error': 'ERROR',
                                          'unavailable': 'UNAVAILABLE', 'closed': 'ERROR'}[observed.state]
                                break
                            if cancelled():
                                status = 'CANCELLED'
                                break
                            if time.monotonic() >= deadline:
                                status = 'TIMED_OUT'
                                break
                            time.sleep(.02)
                if observed is None:
                    observed = player.status()
                result = {'schema': 'carr-voice-reference-preview/1',
                          'id': identity, 'document_sha256': grant.document_sha256,
                          'audio_sha256': grant.record['audio']['sha256'],
                          'status': status, 'cleanup': 'CONFIRMED',
                          'cloning_quality': 'NOT_QUALIFIED',
                          'playback': {key: value for key, value in observed.to_dict().items()
                                       if key not in ('path', 'error')}}
                return result
            finally:
                try:
                    if player is not None:
                        try:
                            player.close()
                        except Exception as exc:
                            # Preserve this exact existing player and private
                            # media if its native device cannot confirm release.
                            def settle():
                                try:
                                    player.close()
                                except Exception:
                                    native = getattr(player, 'native', None)
                                    if native is None or not native.monitor_quiescent:
                                        raise
                                return True
                            saved_holds = holds.pop_all()
                            error = pending_cleanup(settle,
                                message='Reference preview cleanup is pending; the current player and verified input remain owned.',
                                callbacks=(saved_holds.close,))
                            transferred = True
                            raise error from exc
                finally:
                    if not transferred:
                        holds.close()

    @_mutation
    def renew_consent(self, identity, *, expected_sha256, consent, cancelled=lambda: False):
        consent = validate_consent(consent)
        _grant_current({'state': 'active', 'consent': consent}, 'create')
        with exclusive_writer(self.root, timeout=0):
            with self._lock():
                _cancel(cancelled)
                record, digest, _ = self._load(identity)
                if digest != _sha(expected_sha256):
                    raise ValueError('The voice reference changed; review its current revision.')
                if record['state'] != 'active':
                    raise ReferenceAuthorizationError('Revoked or pending references cannot be revived; prepare a new explicitly authorized reference.')
                self._verify_audio(record, cancelled)
                record['consent'] = consent
                record['revision'] += 1
                record['updated_utc'] = _stamp(_now())
                return self._save(record, digest)

    @_mutation
    def request_revocation(self, identity, *, expected_sha256, reason, cancelled=lambda: False):
        reason = _text(reason, 'revocation reason', 1024)
        with exclusive_writer(self.root, timeout=0):
            with self._lock():
                _cancel(cancelled)
                record, digest, _ = self._load(identity)
                if digest != _sha(expected_sha256):
                    raise ValueError('The voice reference changed; review its current revision.')
                if record['state'] != 'active':
                    return self._result(record, digest)
                now = _stamp(_now())
                bound = record['package_binding'] is not None
                record.update(state='revocation_pending' if bound else 'revoked',
                              revision=record['revision'] + 1, updated_utc=now,
                              revocation={'requested_utc': now, 'completed_utc': None if bound else now,
                                          'reason': reason})
                return self._save(record, digest)

    @_mutation
    def delete_reference(self, identity, *, expected_sha256, cancelled=lambda: False):
        with exclusive_writer(self.root, timeout=0):
            with self._lock():
                _cancel(cancelled)
                record, digest, _ = self._load(identity)
                if digest != _sha(expected_sha256):
                    raise ValueError('The voice reference changed; review its current revision.')
                if record['state'] == 'deleted':
                    return self._result(record, digest)
                if record['state'] not in ('revoked', 'deletion_pending'):
                    raise ReferenceAuthorizationError('Complete runtime revocation before deleting retained reference data.')
                if record['state'] == 'revoked':
                    record.update(state='deletion_pending', name='Deleted reference', origin=None,
                                  inspection=None, consent=None, revision=record['revision'] + 1,
                                  updated_utc=_stamp(_now()))
                    record['revocation']['reason'] = 'Reference data deleted by user.'
                    pending = self._save(record, digest)
                    digest = pending['document_sha256']
                path = self._path(identity) / 'reference.wav'
                if _present(path):
                    self._verify_audio(record, cancelled)
                    expected = file_identity(_regular(path))
                    _cancel(cancelled)
                    self._root()
                    if file_identity(_regular(path)) != expected:
                        raise RuntimeError('Reference PCM changed before deletion.')
                    path.unlink()
                    _sync_directory(path.parent)
                record.update(state='deleted', revision=record['revision'] + 1, updated_utc=_stamp(_now()))
                return self._save(record, digest)

    def authorization(self, reference_id, action, *, expected_sha256, package,
                      writing=False, cancelled=lambda: False):
        return ReferenceAuthorization(self, reference_id, action, expected_sha256=expected_sha256,
                                      package=package, writing=writing, cancelled=cancelled, _authority=_AUTHORITY)


class ReferenceAuthorization:
    """A held current consent snapshot; only the service issues this context."""
    def __init__(self, service, reference_id, action, *, expected_sha256, package,
                 writing, cancelled, _authority=None, _held_lock=None):
        if _authority is not _AUTHORITY or not isinstance(service, VoiceReferenceService):
            raise TypeError('Use the current voice reference service to request authorization.')
        if action not in _ACTIONS or type(writing) is not bool:
            raise ValueError('Unsupported explicit voice package action.')
        self.service = service
        self.root, self.root_identity = service.root, service.root_identity
        self.reference_id, self.action = _identity(reference_id), action
        self.document_sha256 = _sha(expected_sha256)
        self.package = None if package is None else package_identity(package)
        if action != 'preview' and self.package is None:
            raise ValueError('This action requires an exact existing-owner package.')
        self.writing, self._cancelled = writing, cancelled
        self._active, self._entered = False, False
        self._stack = None
        self._record = None
        self._last_committed = None
        self.reference_path = None
        self._held_lock = _held_lock
        if _held_lock is not None and (_held_lock is not _AUTHORITY or writing):
            raise ValueError('Only grouped readonly authorizations may borrow the namespace lock.')

    @property
    def record(self):
        if not self._active:
            raise RuntimeError('The consent authorization is not active.')
        return deepcopy(self._record)

    def _permission(self):
        _grant_current(self._record, self.action)
        binding = self._record['package_binding']
        if self.action in ('synthesize', 'export', 'deactivate', 'delete'):
            if binding is None or binding['package'] != self.package:
                raise ReferenceAuthorizationError('The selected package is not bound to this exact consent record.')
        elif binding is not None and self.package is not None:
            if any(binding['package'][key] != self.package[key] for key in ('engine', 'id')):
                raise ReferenceAuthorizationError('A reference cannot silently change to a different owner package.')

    def __enter__(self):
        if self._entered:
            raise RuntimeError('A consent authorization cannot be reused.')
        self._entered = True
        stack = self._stack = ExitStack()
        try:
            if self.writing:
                stack.enter_context(exclusive_writer(self.root, timeout=0))
            if self._held_lock is not _AUTHORITY:
                stack.enter_context(self.service._lock())
            record, digest, metadata_identity = self.service._load(self.reference_id)
            if digest != self.document_sha256:
                raise ReferenceAuthorizationError('The trusted consent snapshot changed; explicit local review is required.')
            self._record = record
            self._permission()
            if not self.writing:
                stack.enter_context(verified_reader(self.service._path(self.reference_id) / 'review.json',
                                                    expected_identity=metadata_identity))
            if record['state'] not in ('deletion_pending', 'deleted'):
                self.reference_path = self.service._path(self.reference_id) / 'reference.wav'
                stack.enter_context(verified_reader(self.reference_path,
                                                    expected_identity=file_identity(_regular(self.reference_path))))
                self.service._verify_audio(record, self._cancelled)
            self._active = True
            self.verify_current()
            return self
        except FileNotFoundError as exc:
            self._active = False
            stack.close()
            if self._record is not None:
                raise ValueError('The retained consent or PCM disappeared after validation.') from exc
            raise ReferenceAuthorizationError('The trusted local consent or reference is missing; explicit review is required.') from exc
        except BaseException:
            self._active = False
            stack.close()
            raise

    def verify_current(self, *, check_permission=True):
        if not self._active:
            raise RuntimeError('The consent authorization is not active.')
        if check_permission:
            _cancel(self._cancelled)
        self.service._root()
        current, digest, _ = self.service._load(self.reference_id)
        if digest != self.document_sha256 or current != self._record:
            raise ReferenceAuthorizationError('The held consent record changed; this operation is no longer admitted.')
        if check_permission:
            self._permission()
        return True

    def assert_active(self, action, package):
        if action != self.action or (None if package is None else package_identity(package)) != self.package:
            raise ReferenceAuthorizationError('The held consent does not authorize this package operation.')
        return self.verify_current()

    def stopped(self):
        try:
            if self._cancelled():
                return True
            if self._active:
                self._permission()
            return not self._active
        except ReferenceAuthorizationError:
            return True

    def _changed(self, record):
        if not self._active or not self.writing:
            raise ReferenceAuthorizationError('A held writing authorization is required.')
        self.verify_current()
        record['revision'] = self._record['revision'] + 1
        record['updated_utc'] = _stamp(_now())
        try:
            result = self.service._save(record, self.document_sha256)
        except VoiceReferenceCommittedError as exc:
            self._last_committed = exc.result
            raise
        self._last_committed = result
        self._record, self.document_sha256, _ = self.service._load(self.reference_id)
        return result

    def bind_package(self, *, package, profile_id, runtime_manifest_sha256, runtime_root_sha256):
        if self.action not in ('bind', 'install', 'activate'):
            raise ReferenceAuthorizationError('This authorization cannot change a package binding.')
        package = package_identity(package)
        self.assert_active(self.action, package)
        record = self.record
        record['package_binding'] = {'package': package, 'profile_id': _identity(profile_id),
            'runtime_manifest_sha256': _sha(runtime_manifest_sha256),
            'runtime_root_sha256': _sha(runtime_root_sha256)}
        return self._changed(record)

    def complete_revocation(self, *, package, receipt):
        from .voice_package_maintenance import is_confirmed_deactivation
        package = package_identity(package)
        if self.action not in ('deactivate', 'delete'):
            raise ReferenceAuthorizationError('Only actual package cleanup can complete runtime revocation.')
        self.assert_active(self.action, package)
        if (not is_confirmed_deactivation(receipt, package)
                or getattr(receipt, 'runtime_root_sha256', None) != self._record['package_binding']['runtime_root_sha256']):
            raise ReferenceAuthorizationError('Runtime deactivation and quiescence have not been confirmed.')
        record = self.record
        if record['state'] not in ('revocation_pending', 'revoked'):
            raise ReferenceAuthorizationError('Request revocation before confirming runtime deactivation.')
        if record['state'] == 'revoked':
            return self.service._result(record, self.document_sha256)
        record['state'] = 'revoked'
        record['revocation']['completed_utc'] = _stamp(_now())
        return self._changed(record)

    def __exit__(self, kind, error, traceback):
        if isinstance(error, AudioCleanupPending) and not self.writing:
            # The read-only lock is explicitly thread-independent. Retain its
            # exact readers until this existing cleanup owner confirms release.
            self._active = False
            held = self._stack.pop_all()
            error.cleanup_owner.add_quiescent_callback(held.close)
            return False
        try:
            try:
                if isinstance(error, AudioCleanupPending):
                    # Existing outer application writers are thread-local; preserve
                    # their same-thread release after the exact native owner settles.
                    wait_for_cleanup(error)
                if error is None:
                    # Time expiry after an already committed operation is not a
                    # retroactive failure. Callers check permission before commit.
                    self.verify_current(check_permission=False)
            finally:
                self._active = False
                suppressed = self._stack.__exit__(kind, error, traceback)
        except BaseException as exc:
            if self._last_committed is not None and not isinstance(exc, VoiceReferenceCommittedError):
                if isinstance(exc, Exception):
                    raise VoiceReferenceCommittedError(
                        'The reference binding changed before a later authorization cleanup failure.',
                        self._last_committed) from exc
                exc.committed_result = self._last_committed
            raise
        if error is not None and self._last_committed is not None and not isinstance(error, VoiceReferenceCommittedError):
            if isinstance(error, Exception):
                raise VoiceReferenceCommittedError(
                    'The reference binding changed before the package operation completed.',
                    self._last_committed) from error
            error.committed_result = self._last_committed
        return suppressed


def validate_authorization_snapshot(library_root, reference_id, expected_sha256, *,
                                    action, package, expected_root_identity=None,
                                    cancelled=lambda: False):
    """Return the held service-issued context for a machine-local trusted pointer.

    This helper does not create or refresh runtime admission. Restored records
    cannot make an old pointer current merely by existing in a portable backup.
    """
    service = VoiceReferenceService(library_root, expected_root_identity=expected_root_identity)
    return service.authorization(reference_id, action, expected_sha256=expected_sha256,
                                 package=package, cancelled=cancelled)


@contextmanager
def authorize_reference_group(library_root, requests, *, expected_root_identity=None,
                              cancelled=lambda: False):
    """Hold one namespace for a bounded set of independently checked read grants.

    Only a valid authorization denial is filterable. Malformed state, inaccessible
    files, a changed PCM identity and cancellation still fail the whole read.
    """
    if not isinstance(requests, (list, tuple)) or len(requests) > MAX_REFERENCES:
        raise ValueError('The consent group exceeds its reference-count allowance.')
    items = []
    for row in requests:
        if type(row) is not dict or set(row) != {'reference_id', 'action', 'expected_sha256', 'package'}:
            raise ValueError('Unsupported grouped reference authorization fields.')
        _identity(row['reference_id'])
        _sha(row['expected_sha256'])
        if row['action'] not in _ACTIONS:
            raise ValueError('Unsupported grouped reference action.')
        if row['action'] != 'preview':
            package_identity(row['package'])
        items.append(deepcopy(row))
    with ExitStack() as stack:
        granted, denied = [], []
        try:
            service = VoiceReferenceService(library_root, expected_root_identity=expected_root_identity)
            stack.enter_context(service._lock())
        except (FileNotFoundError, ReferenceAuthorizationError) as exc:
            denied = [{'reference_id': row['reference_id'], 'package': row['package'], 'reason': str(exc)}
                      for row in items]
        else:
            for row in items:
                _cancel(cancelled)
                token = ReferenceAuthorization(service, row['reference_id'], row['action'],
                    expected_sha256=row['expected_sha256'], package=row['package'],
                    writing=False, cancelled=cancelled, _authority=_AUTHORITY, _held_lock=_AUTHORITY)
                try:
                    granted.append(stack.enter_context(token))
                except ReferenceAuthorizationError as exc:
                    denied.append({'reference_id': row['reference_id'], 'package': row['package'],
                                   'reason': str(exc)})
        yield {'authorizations': tuple(granted), 'denied': tuple(denied)}
