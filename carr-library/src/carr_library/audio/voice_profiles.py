"""Consented local voice references and versioned prepared profiles.

This store owns data and admissions, never an acoustic model implementation.
Prepared assets are passed to the explicitly reviewed installed runtime's fixed
public package API. A restored record is inert until a new explicit review.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import array
import ast
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import time
import uuid
import wave

from ..ingest.writer_guard import exclusive_writer
from ..native_file_metadata import stream_change_time
from ..operations._locks import NativeLock
from ..operations._state import local_path, regular, atomic_json
from . import jobs
from .dordiai_packages import (PROTOCOL, MAX_PACKAGE_BYTES, MAX_PACKAGE_FILES,
                                MAX_RESPONSE_BYTES, ENGINES, HELPERS)
from .model_manifest import LocalModelManifest, offline_environment

DIRECTORY = 'voice-profiles'
MAX_STATE_BYTES = 4 * 1024 * 1024
MAX_REFERENCES = 128
MAX_PROFILES = 64
MAX_VERSIONS = 16
MAX_REFERENCE_BYTES = 32 * 1024 * 1024
MAX_REFERENCE_SECONDS = 120
MAX_DEPOT_FILES = 8192
MAX_DEPOT_BYTES = 8 * 1024 ** 3
MAX_TOTAL_BYTES = 32 * 1024 ** 3
MAX_ALL_FILES = 65536
MAX_TEXT = 16000
# Same complete data-only suffix policy as the observed public package API.
DATA_CODE_SUFFIXES = frozenset(('.py', '.pyc', '.pyo', '.pyd', '.pth', '.exe',
    '.dll', '.bat', '.cmd', '.ps1', '.vbs', '.js', '.so', '.dylib', '.lnk', '.url', '.pickle', '.pkl'))
_ID = re.compile(r'[0-9a-f]{32}\Z')
_VOICE = re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
_VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?\Z')
_SHA = re.compile(r'[0-9a-f]{64}\Z')
_LANGUAGE = re.compile(r'[a-z]{2,3}(?:-[a-z0-9]{2,8})*\Z')
_STATES = frozenset(('waiting-input', 'candidate', 'active', 'revoked', 'dormant', 'deleted'))


class VoiceInputRequired(ValueError):
    """Genuine prepared assets or an explicitly reviewed runtime are missing."""


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Voice profile operation cancelled.')


def _matches(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _text(value, label, maximum=512):
    if (type(value) is not str or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 and char not in '\n\t' for char in value)
            or any(0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise ValueError('Invalid ' + label + '.')
    return value


def _identity(info):
    return (info.st_dev, info.st_ino)


def _encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True,
                       separators=(',', ':')) + '\n').encode('ascii')


def _token(value):
    return sha256(_encoded(value)).hexdigest()


def _filename(value):
    from .paths import filename_component
    filename_component(value)
    if value in ('.', '..'):
        raise ValueError('Invalid voice data filename.')
    return value


def _relative(value):
    if type(value) is not str or not value or '\\' in value or ':' in value:
        raise ValueError('Voice data uses simple relative paths.')
    parts = value.split('/')
    for part in parts:
        _filename(part)
    if Path(value).is_absolute():
        raise ValueError('Voice data cannot choose an absolute destination.')
    return parts


def _consent(value):
    fields = {'speaker', 'authority', 'source', 'license', 'permitted_use',
              'permission_confirmed', 'export_allowed'}
    if type(value) is not dict or set(value) != fields:
        raise ValueError('Record the complete explicit reference permission.')
    for key in fields - {'permission_confirmed', 'export_allowed'}:
        _text(value[key], key.replace('_', ' '), 4096)
    if value['permission_confirmed'] is not True or type(value['export_allowed']) is not bool:
        raise ValueError('Confirm permission before retaining a voice reference.')
    return dict(value)


def _hash_file(path, cancelled, maximum):
    path = local_path(path, exists=True)
    info = regular(path)
    if info.st_size > maximum:
        raise ValueError('Voice data exceeds its byte allowance.')
    return jobs.sha256_file(path, cancelled=cancelled), info.st_size



def _stamp(path):
    path = local_path(path, exists=True)
    before = jobs.file_identity(regular(path))
    with jobs._open_json_file(path) as stream:
        if jobs.file_identity(os.fstat(stream.fileno())) != before:
            raise ValueError('Voice authority changed while opening.')
        native = stream_change_time(stream)
        if jobs.file_identity(regular(path)) != before:
            raise ValueError('Voice authority changed while checking.')
        return before, native


def _size_tree(root, cancelled):
    if not os.path.lexists(root):
        return 0
    pending, total, count = [local_path(root, exists=True)], 0, 0
    while pending:
        directory = pending.pop()
        regular(directory, directory=True)
        with os.scandir(directory) as entries:
            for entry in entries:
                _check(cancelled)
                count += 1
                if count > MAX_ALL_FILES:
                    raise ValueError('Managed voice storage exceeds its entry allowance.')
                path = local_path(directory / entry.name, root=root, exists=True)
                if path.is_dir():
                    regular(path, directory=True)
                    pending.append(path)
                else:
                    total += regular(path).st_size
                    if total > MAX_TOTAL_BYTES:
                        raise ValueError('Managed voice storage exceeds its byte allowance.')
    return total


def _copy(source, target, cancelled, maximum):
    source = local_path(source, exists=True)
    info = regular(source)
    if info.st_size > maximum:
        raise ValueError('Voice data exceeds its copy allowance.')
    target = local_path(target)
    jobs.checked_directory(target.parent, create=True)
    digest, count = sha256(), 0
    with jobs.verified_reader(source, expected_identity=jobs.file_identity(info)) as incoming:
        with target.open('xb') as outgoing:
            while True:
                _check(cancelled)
                data = incoming.read(min(1024 * 1024, maximum - count + 1))
                if not data:
                    break
                count += len(data)
                if count > maximum:
                    raise ValueError('Voice data grew beyond its copy allowance.')
                digest.update(data)
                outgoing.write(data)
            outgoing.flush()
            os.fsync(outgoing.fileno())
    if count != info.st_size:
        raise ValueError('Voice data changed during its retained copy.')
    _check(cancelled)
    return {'sha256': digest.hexdigest(), 'size_bytes': count}


def _write(path, data):
    if type(data) is not bytes:
        raise TypeError('Voice data publication requires exact bytes.')
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())



def _tree_stamps(root):
    """Bounded native metadata only; never calls an external observer."""
    root = local_path(root, exists=True)
    pending = [root]
    result = {'': ('directory', *_identity(regular(root, directory=True)))}
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                if len(result) > MAX_DEPOT_FILES * 2 + 64:
                    raise ValueError('Voice directory metadata exceeds its entry allowance.')
                path = local_path(directory / entry.name, root=root, exists=True)
                name = path.relative_to(root).as_posix()
                if path.is_dir():
                    result[name] = ('directory', *_identity(regular(path, directory=True)))
                    pending.append(path)
                else:
                    result[name] = ('file', _stamp(path))
    return result


def _same_tree(root, binding):
    if _tree_stamps(root) != binding:
        raise ValueError('Managed voice data changed after verification.')


def _tree(root, cancelled, *, maximum=MAX_DEPOT_BYTES, files=MAX_DEPOT_FILES):
    root = local_path(root, exists=True)
    regular(root, directory=True)
    binding = _tree_stamps(root)
    pending, result, total, seen = [root], {}, 0, set()
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                _check(cancelled)
                path = local_path(directory / entry.name, root=root, exists=True)
                folded = path.relative_to(root).as_posix().casefold()
                if folded in seen:
                    raise ValueError('Voice data contains colliding names.')
                seen.add(folded)
                if len(seen) > files * 2 + 64:
                    raise ValueError('Voice directory entry allowance exceeded.')
                if path.is_dir():
                    regular(path, directory=True)
                    pending.append(path)
                    continue
                info = regular(path)
                if len(result) >= files or total + info.st_size > maximum:
                    raise ValueError('Voice depot exceeds its file or byte allowance.')
                digest, count = _hash_file(path, cancelled, maximum - total)
                total += count
                result[path.relative_to(root).as_posix()] = {
                    'sha256': digest, 'size_bytes': count}
    _check(cancelled)
    _same_tree(root, binding)
    return dict(sorted(result.items()))


def _remove_known(root, expected, cancelled):
    """Delete only an explicitly reviewed owned tree after process settlement."""
    root = local_path(root, exists=True)
    binding = _identity(regular(root, directory=True))
    identities = {name: _stamp(root.joinpath(*_relative(name))) for name in expected}
    if _tree(root, cancelled) != expected:
        raise ValueError('Voice data changed; retained files were not deleted.')
    for relative, entry in sorted(expected.items(), key=lambda row: len(row[0]), reverse=True):
        _check(cancelled)
        if _identity(regular(root, directory=True)) != binding:
            raise ValueError('Voice data directory changed before deletion.')
        path = local_path(root.joinpath(*_relative(relative)), root=root, exists=True)
        info = regular(path)
        if info.st_size != entry['size_bytes'] or _stamp(path) != identities[relative]:
            raise ValueError('Voice data changed before deletion.')
        # No observer is called between the fresh identity check and unlink.
        path.unlink()
    directories = []
    with os.scandir(root) as entries:
        pending = [Path(entry.path) for entry in entries]
    while pending:
        path = pending.pop()
        regular(path, directory=True)
        directories.append(path)
        with os.scandir(path) as entries:
            pending.extend(Path(entry.path) for entry in entries)
        if len(directories) > MAX_DEPOT_FILES:
            raise ValueError('Voice directories changed before deletion.')
    for path in sorted(directories, key=lambda item: len(item.parts), reverse=True):
        path.rmdir()
    root.rmdir()


def reference_audio(path, *, cancelled=lambda: False):
    """Measure finite PCM properties; these are not speaker/quality judgments."""
    info = regular(local_path(path, exists=True))
    if not 44 <= info.st_size <= MAX_REFERENCE_BYTES:
        raise ValueError('Choose a bounded PCM WAV reference.')
    with jobs.verified_reader(path, expected_identity=jobs.file_identity(info)) as stream:
        with wave.open(stream, 'rb') as audio:
            channels, width, rate, frames = (audio.getnchannels(), audio.getsampwidth(),
                audio.getframerate(), audio.getnframes())
            if (audio.getcomptype() != 'NONE' or channels not in (1, 2) or width != 2
                    or not 8000 <= rate <= 96000 or not 1 <= frames <= rate * MAX_REFERENCE_SECONDS):
                raise ValueError('Use 16-bit mono/stereo PCM at 8–96 kHz, at most 120 seconds.')
            count, peak, squares, clipped, zeros = 0, 0, 0, 0, 0
            while True:
                _check(cancelled)
                block = audio.readframes(16384)
                if not block:
                    break
                values = array.array('h')
                values.frombytes(block)
                if os.sys.byteorder != 'little':
                    values.byteswap()
                count += len(values)
                for value in values:
                    peak = max(peak, abs(value))
                    squares += value * value
                    clipped += abs(value) >= 32767
                    zeros += value == 0
            if count != frames * channels:
                raise ValueError('Reference PCM is truncated or changes its declared geometry.')
    _check(cancelled)
    return {'sample_rate': rate, 'channels': channels, 'sample_width': width,
            'frames': frames, 'duration_seconds': frames / rate, 'peak': peak,
            'rms': math.sqrt(squares / count), 'clipped_samples': clipped,
            'zero_samples': zeros}


def _npy(path, shape, cancelled):
    """Admit only the observed finite float profile shapes, never pickle."""
    with jobs.verified_reader(path) as stream:
        _check(cancelled)
        if stream.read(6) != b'\x93NUMPY':
            raise ValueError('Expected a real prepared NumPy profile.')
        major, minor = tuple(stream.read(2))
        if (major, minor) not in ((1, 0), (2, 0), (3, 0)):
            raise ValueError('Unsupported prepared NumPy format.')
        size = struct.unpack('<H' if major == 1 else '<I', stream.read(2 if major == 1 else 4))[0]
        if not 1 <= size <= 4096:
            raise ValueError('Prepared profile header exceeds its allowance.')
        header = ast.literal_eval(stream.read(size).decode('utf-8' if major == 3 else 'latin1'))
        if (type(header) is not dict or set(header) != {'descr', 'fortran_order', 'shape'}
                or header['shape'] != shape or header['fortran_order'] is not False
                or header['descr'] not in ('<f4', '<f8')):
            raise ValueError('The prepared profile has an unsupported dtype or shape.')
        count = math.prod(shape)
        code = 'f' if header['descr'] == '<f4' else 'd'
        raw = stream.read(count * struct.calcsize(code) + 1)
        if len(raw) != count * struct.calcsize(code):
            raise ValueError('Prepared profile payload length differs.')
        if not all(math.isfinite(value[0]) for value in struct.iter_unpack('<' + code, raw)):
            raise ValueError('Prepared profile contains nonfinite values.')
        _check(cancelled)


def validate_index(value):
    if (type(value) is not dict or set(value) != {'schema', 'revision', 'references', 'profiles'}
            or value['schema'] != 'carr.voice-profiles/1'
            or type(value['revision']) is not int or value['revision'] < 0
            or type(value['references']) is not list or len(value['references']) > MAX_REFERENCES
            or type(value['profiles']) is not list or len(value['profiles']) > MAX_PROFILES * MAX_VERSIONS):
        raise ValueError('Invalid managed voice index.')
    reference_ids = set()
    for row in value['references']:
        if (type(row) is not dict or set(row) !=
                {'id', 'sha256', 'reviewed', 'revoked', 'dormant'}
                or not _matches(_ID, row['id']) or not _matches(_SHA, row['sha256'])
                or any(type(row[key]) is not bool for key in ('reviewed', 'revoked', 'dormant'))
                or row['id'] in reference_ids):
            raise ValueError('Invalid managed reference admission.')
        reference_ids.add(row['id'])
    seen, counts, active = set(), {}, set()
    required = {'id', 'version', 'name', 'engine', 'languages', 'reference_id',
                'reference_sha256', 'runtime_id', 'runtime_sha256', 'license',
                'permitted_use', 'export_allowed', 'state', 'receipt_sha256',
                'reviewed', 'revocation_reason'}
    for row in value['profiles']:
        if type(row) is not dict or set(row) != required:
            raise ValueError('Invalid managed voice version.')
        key = (row['id'], row['version'])
        if (not _matches(_VOICE, row['id']) or not _matches(_VERSION, row['version']) or len(row['version']) > 80
                or key in seen or type(row['engine']) is not str or row['engine'] not in ENGINES
                or row['reference_id'] not in reference_ids
                or not _matches(_SHA, row['reference_sha256'])
                or not _matches(_ID, row['runtime_id'])
                or not _matches(_SHA, row['runtime_sha256'])
                or type(row['state']) is not str or row['state'] not in _STATES or type(row['reviewed']) is not bool
                or type(row['export_allowed']) is not bool
                or row['receipt_sha256'] is not None and not _matches(_SHA, row['receipt_sha256'])):
            raise ValueError('Invalid managed voice identity, state or binding.')
        for name in ('name', 'license', 'permitted_use'):
            _text(row[name], name, 4096 if name != 'name' else 128)
        if type(row['revocation_reason']) is not str or len(row['revocation_reason']) > 4096:
            raise ValueError('Invalid voice revocation record.')
        languages = row['languages']
        if (type(languages) is not list or not 1 <= len(languages) <= 135
                or any(type(code) is not str or not _LANGUAGE.fullmatch(code) for code in languages)
                or len(set(languages)) != len(languages)):
            raise ValueError('Invalid prepared voice languages.')
        if row['state'] in {'active', 'candidate', 'dormant'} and row['receipt_sha256'] is None:
            raise ValueError('A prepared voice requires its immutable receipt.')
        if row['state'] == 'active':
            if row['id'] in active or not row['reviewed']:
                raise ValueError('A voice has ambiguous or unreviewed activation.')
            active.add(row['id'])
        seen.add(key)
        counts[row['id']] = counts.get(row['id'], 0) + 1
    if len(counts) > MAX_PROFILES or max(counts.values(), default=0) > MAX_VERSIONS:
        raise ValueError('Managed voice version allowance exceeded.')
    return value


@dataclass(frozen=True)
class VoiceSnapshot:
    document: dict
    token: str

    @property
    def profiles(self):
        return tuple(dict(row) for row in self.document['profiles'])

    @property
    def references(self):
        return tuple(dict(row) for row in self.document['references'])


class VoiceProfileStore:
    def __init__(self, library_root):
        self.library = local_path(library_root, exists=True)
        self.library_identity = _identity(regular(self.library, directory=True))
        self.root = self.library / DIRECTORY
        self._root_identity = None
        if os.path.lexists(self.root):
            self._root_identity = _identity(regular(local_path(self.root, exists=True), directory=True))

    def current(self, *, create=False):
        if _identity(regular(local_path(self.library, exists=True), directory=True)) != self.library_identity:
            raise ValueError('The selected voice library changed. Reopen the manager.')
        if create:
            jobs.checked_directory(self.root, create=True)
        if os.path.lexists(self.root):
            actual = _identity(regular(local_path(self.root, root=self.library, exists=True), directory=True))
            if self._root_identity is None:
                self._root_identity = actual
            elif actual != self._root_identity:
                raise ValueError('The managed voice directory changed.')
        return self.root

    def snapshot(self):
        self.current()
        path = self.root / 'index.json'
        if not os.path.lexists(path):
            value = {'schema': 'carr.voice-profiles/1', 'revision': 0,
                     'references': [], 'profiles': []}
            return VoiceSnapshot(value, _token(value))
        regular(path)
        raw = jobs.read_json_bytes(path, limit=MAX_STATE_BYTES)
        value = validate_index(_decode(raw))
        self.current()
        return VoiceSnapshot(value, sha256(raw).hexdigest())

    @contextmanager
    def writer(self):
        self.current(create=True)
        with exclusive_writer(self.library, timeout=0):
            lock = NativeLock(self.root / '.voices.lock')
            if not lock.acquire():
                raise RuntimeError('Voice profiles are being changed; retry when idle.')
            try:
                self.current()
                yield
            finally:
                lock.release()

    def _save(self, previous, value):
        validate_index(value)
        if self.snapshot().token != previous.token:
            raise ValueError('Voice records changed; review the current selection.')
        value = {**value, 'revision': previous.document['revision'] + 1}
        if len(jobs._json_bytes(value)) > MAX_STATE_BYTES:
            raise ValueError('Voice index exceeds its metadata allowance.')
        self.current()
        atomic_json(self.root / 'index.json', value, replace=os.path.lexists(self.root / 'index.json'))
        return self.snapshot()

    def _reference(self, identity, snapshot=None, *, approved=False, allow_dormant=False,
                   cancelled=lambda: False):
        if type(identity) is not str or not _ID.fullmatch(identity):
            raise ValueError('Choose a managed reference.')
        snapshot = snapshot or self.snapshot()
        row = next((item for item in snapshot.references if item['id'] == identity), None)
        if row is None or row['revoked'] or row['dormant'] and not allow_dormant or approved and not row['reviewed']:
            raise ValueError('The reference needs current explicit consent and preview review.')
        directory = self.root / 'references' / identity
        binding = _tree_stamps(directory)
        data = jobs.read_json_bytes(directory / 'reference.json', limit=128 * 1024)
        if sha256(data).hexdigest() != row['sha256']:
            raise ValueError('The retained reference record changed.')
        value = _decode_reference(data)
        if value['id'] != identity:
            raise ValueError('The reference identity changed.')
        audio = directory / 'reference.wav'
        if _hash_file(audio, cancelled, MAX_REFERENCE_BYTES) != (
                value['audio_sha256'], value['audio_bytes']):
            raise ValueError('The retained reference audio changed.')
        if reference_audio(audio, cancelled=cancelled) != value['audio']:
            raise ValueError('The retained reference geometry changed.')
        self.current()
        if self.snapshot().token != snapshot.token:
            raise ValueError('The reference admission changed while checking.')
        _same_tree(directory, binding)
        return value, audio, row

    def import_reference(self, source, *, name, transcript, consent, cancelled=lambda: False):
        consent = _consent(consent)
        _text(name, 'reference name', 128)
        _text(transcript, 'exact reference transcript', MAX_TEXT)
        _check(cancelled)
        source = local_path(source, exists=True)
        # Keep an exact original through measurement/copy. A failed import has a
        # durable unreviewed row for explicit deletion, never an unindexed orphan.
        with jobs.verified_reader(source):
            measured = reference_audio(source, cancelled=cancelled)
            digest, size = _hash_file(source, cancelled, MAX_REFERENCE_BYTES)
            with self.writer():
                previous = self.snapshot()
                if _size_tree(self.root, cancelled) + size + 128 * 1024 > MAX_TOTAL_BYTES:
                    raise ValueError('Managed voice storage exceeds its byte allowance.')
                if len(previous.references) >= MAX_REFERENCES:
                    raise ValueError('The retained reference allowance is full.')
                identity = uuid.uuid4().hex
                directory = self.root / 'references' / identity
                value = {'schema': 'carr.voice-reference/1', 'id': identity, 'name': name,
                         'transcript': transcript, 'consent': consent, 'audio': measured,
                         'audio_sha256': digest, 'audio_bytes': size,
                         'recorded_at': datetime.now(timezone.utc).isoformat()}
                raw = _encoded(value)
                row = {'id': identity, 'sha256': sha256(raw).hexdigest(),
                       'reviewed': False, 'revoked': False, 'dormant': False}
                _check(cancelled)
                self._save(previous, {**previous.document, 'references': [*previous.references, row]})
                try:
                    jobs.checked_directory(directory, create=True)
                    _write(directory / 'reference.json', raw)
                    copied = _copy(source, directory / 'reference.wav', cancelled, MAX_REFERENCE_BYTES)
                    if copied != {'sha256': digest, 'size_bytes': size} or (
                            reference_audio(directory / 'reference.wav', cancelled=cancelled) != measured):
                        raise ValueError('Retained reference audio differs from the reviewed original.')
                    self.current()
                    return row
                except BaseException as error:
                    error.add_note('The unreviewed reference record is retained for explicit review or deletion: ' + identity)
                    raise

    def import_recording(self, recording_id, *, name, transcript, consent, cancelled=lambda: False):
        from .recording import RecordingService
        value = RecordingService(self.library).get(recording_id, cancelled=cancelled)
        return self.import_reference(value['path'], name=name, transcript=transcript,
                                     consent=consent, cancelled=cancelled)

    def review_reference(self, identity, expected_sha256, *, acknowledged, cancelled=lambda: False):
        if acknowledged is not True:
            raise ValueError('Listen to the selected sample and confirm its transcript and permission.')
        with self.writer():
            previous = self.snapshot()
            value, path, row = self._reference(identity, previous, allow_dormant=True, cancelled=cancelled)
            if row['sha256'] != expected_sha256:
                raise ValueError('The displayed reference changed; review it again.')
            updated = {**row, 'reviewed': True, 'dormant': False}
            binding = _tree_stamps(path.parent)
            _check(cancelled)
            _same_tree(path.parent, binding)
            self._save(previous, {**previous.document, 'references': [
                updated if item['id'] == identity else item for item in previous.references]})
            return updated

    def revoke_reference(self, identity, *, reason, cancelled=lambda: False):
        _text(reason, 'revocation reason', 4096)
        with self.writer():
            previous = self.snapshot()
            if identity not in {row['id'] for row in previous.references}:
                raise ValueError('Choose a retained reference.')
            _check(cancelled)
            return self._save(previous, {**previous.document,
                'references': [{**row, 'revoked': True, 'reviewed': False}
                               if row['id'] == identity else row for row in previous.references],
                'profiles': [{**row, 'state': 'revoked', 'reviewed': False,
                              'revocation_reason': reason}
                             if row['reference_id'] == identity and row['state'] != 'deleted'
                             else row for row in previous.profiles]})



    @contextmanager
    def reference_lock(self, identity):
        if not _matches(_ID, identity):
            raise ValueError('Choose a retained reference identity.')
        self.current(create=True)
        directory = self.root / 'leases'
        jobs.checked_directory(directory, create=True)
        lock = NativeLock(directory / ('reference-' + identity + '.lock'))
        if not lock.acquire():
            raise RuntimeError('The reference has an active preview owner. Stop it and retry.')
        try:
            self.current()
            yield
        finally:
            lock.release()

    @contextmanager
    def _transfer(self):
        """One bounded private transfer scope, excluded from portable backup."""
        self.current(create=True)
        parent = self.root / 'transfer'
        jobs.checked_directory(parent, create=True)
        lock = NativeLock(self.root / '.transfer.lock')
        if not lock.acquire():
            raise RuntimeError('A protected voice transfer is already active.')
        directory = None
        original = None
        try:
            directory = Path(tempfile.mkdtemp(prefix='.voice-transfer-', dir=parent))
            identity = _identity(regular(directory, directory=True))
            yield directory
        except BaseException as error:
            original = error
            raise
        finally:
            try:
                if directory is not None:
                    self.current()
                    if _identity(regular(local_path(directory, root=parent, exists=True), directory=True)) != identity:
                        raise ValueError('The private voice transfer directory changed; it was retained.')
                    _remove_known(directory, _tree(directory, lambda: False), lambda: False)
            except BaseException as cleanup_error:
                if original is None:
                    raise
                original.add_note('Private voice transfer cleanup refused: ' + type(cleanup_error).__name__)
            finally:
                lock.release()

    def reference_details(self, identity, *, cancelled=lambda: False):
        value, path, row = self._reference(identity, allow_dormant=True, cancelled=cancelled)
        return {'record': value, 'path': str(path), 'admission': row}

    def export_reference(self, identity, destination, passphrase, *,
                         acknowledged, cancelled=lambda: False):
        from ..sync.archive import INVENTORY, pack_directory
        from ..sync.crypto import encrypt_file
        if acknowledged is not True:
            raise ValueError('Explicitly confirm the selected private reference export.')
        with self.writer(), self.reference_lock(identity), self._transfer() as work:
            snapshot = self.snapshot()
            value, audio, row = self._reference(identity, snapshot, approved=True, cancelled=cancelled)
            if not value['consent']['export_allowed']:
                raise ValueError('This recorded permission does not allow reference export.')
            binding = _tree_stamps(audio.parent)
            def current():
                _check(cancelled)
                self.current()
                if self.snapshot().token != snapshot.token:
                    raise ValueError('The selected reference permission changed during export.')
                _same_tree(audio.parent, binding)
                return False
            payload = work / 'payload'
            payload.mkdir()
            _copy(audio, payload / 'reference.wav', current, MAX_REFERENCE_BYTES)
            raw = jobs.read_json_bytes(audio.parent / 'reference.json', limit=128 * 1024)
            _write(payload / 'reference.json', raw)
            _write(payload / INVENTORY, _encoded({
                'schema': 'carr.voice-reference-transfer/1',
                'reference_sha256': row['sha256'], 'audio_sha256': value['audio_sha256']}))
            archive = work / 'reference.zip'
            pack_directory(payload, archive, cancelled=current)
            return encrypt_file(archive, destination, passphrase, cancelled=current)

    def import_protected_reference(self, source, passphrase, *, expected_plaintext_sha256,
                                   name, consent, cancelled=lambda: False):
        from ..sync.archive import INVENTORY, unpack_archive, _preflight
        from ..sync.crypto import decrypt_file
        from zipfile import ZipFile, ZIP_STORED
        if not _matches(_SHA, expected_plaintext_sha256):
            raise ValueError('Review the exact plaintext archive digest before protected reference import.')
        _consent(consent)  # Imported records never create permission on this computer.
        source = local_path(source, exists=True)
        if regular(source).st_size > MAX_REFERENCE_BYTES + 2 * 1024 * 1024:
            raise ValueError('The protected reference exceeds its transfer allowance.')
        with self._transfer() as work:
            archive = work / 'reference.zip'
            decrypt_file(source, archive, passphrase, cancelled=cancelled)
            if _hash_file(archive, cancelled, MAX_REFERENCE_BYTES + 1024 * 1024)[0] != expected_plaintext_sha256:
                raise ValueError('The protected reference differs from the reviewed digest.')
            with jobs.verified_reader(archive) as stream:
                if _preflight(stream, os.fstat(stream.fileno()).st_size, cancelled) != 3:
                    raise ValueError('The protected reference requires exactly three data members.')
                with ZipFile(stream) as package:
                    members = package.infolist()
                    expected = {'reference.wav': MAX_REFERENCE_BYTES,
                                'reference.json': 128 * 1024, INVENTORY: 4096}
                    if len(members) != 3 or {item.filename for item in members} != set(expected):
                        raise ValueError('The protected reference contains unrelated files.')
                    for item in members:
                        if (item.compress_type != ZIP_STORED or item.file_size != item.compress_size
                                or not 1 <= item.file_size <= expected[item.filename]):
                            raise ValueError('The reference transfer is not a bounded data snapshot.')
            payload = work / 'payload'
            unpack_archive(archive, payload, cancelled=cancelled)
            raw = jobs.read_json_bytes(payload / 'reference.json', limit=128 * 1024)
            value = _decode_reference(raw)
            inventory = _decode(jobs.read_json_bytes(payload / INVENTORY, limit=4096))
            if inventory != {'schema': 'carr.voice-reference-transfer/1',
                    'reference_sha256': sha256(raw).hexdigest(), 'audio_sha256': value['audio_sha256']}:
                raise ValueError('The protected reference metadata changed.')
            if _hash_file(payload / 'reference.wav', cancelled, MAX_REFERENCE_BYTES) != (
                    value['audio_sha256'], value['audio_bytes']):
                raise ValueError('The protected reference audio changed.')
            return self.import_reference(payload / 'reference.wav', name=name,
                transcript=value['transcript'], consent=consent, cancelled=cancelled)


    def _profile(self, identity, version, snapshot=None):
        if (type(identity) is not str or not _VOICE.fullmatch(identity)
                or type(version) is not str or not _VERSION.fullmatch(version)):
            raise ValueError('Choose one named voice version.')
        previous = snapshot or self.snapshot()
        row = next((item for item in previous.profiles
                    if item['id'] == identity and item['version'] == version), None)
        if row is None:
            raise ValueError('The selected voice version is not retained.')
        return row

    def _version_path(self, identity, version):
        if not _VOICE.fullmatch(identity) or not _VERSION.fullmatch(version):
            raise ValueError('Invalid voice version path.')
        return self.root / 'profiles' / identity / version

    @contextmanager
    def profile_lock(self, identity, version):
        self.current(create=True)
        directory = self.root / 'leases'
        jobs.checked_directory(directory, create=True)
        name = sha256((identity + '\n' + version).encode('ascii')).hexdigest() + '.lock'
        lock = NativeLock(directory / name)
        if not lock.acquire():
            raise RuntimeError('This voice still has an active owner. Stop it and retry.')
        try:
            self.current()
            yield
        finally:
            lock.release()

    def _admission_binding(self, row):
        from ..runtime_settings import EngineProfileStore
        directory = self.root / 'references' / row['reference_id']
        runtime = EngineProfileStore(self.library)
        return (directory, _tree_stamps(directory), runtime.path, _stamp(runtime.path))

    def _same_admission(self, binding):
        directory, reference, path, runtime = binding
        self.current()
        _same_tree(directory, reference)
        if _stamp(path) != runtime:
            raise ValueError('The reviewed runtime registration changed.')

    def _runtime(self, row, cancelled):
        from ..runtime_settings import EngineProfileStore
        reviewed = EngineProfileStore(self.library).admit(
            row['runtime_id'], engine='dordiai-voices', cancelled=cancelled)
        if reviewed.manifest.manifest_sha256 != row['runtime_sha256']:
            raise ValueError('The reviewed voice runtime changed; create a newly reviewed version.')
        return reviewed

    def create_profile(self, *, runtime_id, reference_id, identity, name, version,
                       engine, languages, license, permitted_use, export_allowed=False,
                       cancelled=lambda: False):
        """Record a real pending version. Preparation is a separate explicit step."""
        from ..runtime_settings import EngineProfileStore
        if (type(identity) is not str or not _VOICE.fullmatch(identity)
                or type(version) is not str or not _VERSION.fullmatch(version)
                or engine not in ENGINES or type(export_allowed) is not bool):
            raise ValueError('Choose a supported named voice version.')
        for value, label, maximum in ((name, 'voice name', 128), (license, 'asset license', 4096),
                                      (permitted_use, 'permitted use', 4096)):
            _text(value, label, maximum)
        languages = list(languages)
        if not languages or len(languages) > 135 or any(
                type(code) is not str or not _LANGUAGE.fullmatch(code) for code in languages):
            raise ValueError('Choose exact supported language identifiers.')
        runtime_store = EngineProfileStore(self.library)
        reviewed = runtime_store.admit(
            runtime_id, engine='dordiai-voices', cancelled=cancelled)
        runtime_binding = _stamp(runtime_store.path)
        with self.writer():
            previous = self.snapshot()
            reference, _, reference_row = self._reference(
                reference_id, previous, approved=True, cancelled=cancelled)
            if export_allowed and not reference['consent']['export_allowed']:
                raise ValueError('The reference permission does not allow export.')
            if any(row['id'] == identity and row['version'] == version for row in previous.profiles):
                raise ValueError('That voice version already exists; use a new version.')
            row = {'id': identity, 'version': version, 'name': name, 'engine': engine,
                   'languages': languages, 'reference_id': reference_id,
                   'reference_sha256': reference_row['sha256'], 'runtime_id': runtime_id,
                   'runtime_sha256': reviewed.manifest.manifest_sha256,
                   'license': license, 'permitted_use': permitted_use,
                   'export_allowed': export_allowed, 'state': 'waiting-input',
                   'receipt_sha256': None, 'reviewed': False, 'revocation_reason': ''}
            reference_binding = _tree_stamps(self.root / 'references' / reference_id)
            _check(cancelled)
            self.current()
            _same_tree(self.root / 'references' / reference_id, reference_binding)
            if _stamp(runtime_store.path) != runtime_binding:
                raise ValueError('The selected runtime registration changed.')
            self._save(previous, {**previous.document, 'profiles': [*previous.profiles, row]})
            return row

    def _copy_baseline(self, manifest, directory, cancelled):
        worker = manifest.asset(manifest.settings.get('worker', 'nvda_worker.py'))
        references = worker.parent / 'models' / 'voices'
        relative = references.relative_to(manifest.root).as_posix() + '/'
        copied, total = 0, 0
        used = _size_tree(self.root, cancelled)
        jobs.checked_directory(directory, create=True)
        for name, digest in manifest.files:
            if not name.startswith(relative):
                continue
            tail = name[len(relative):]
            # Prepared profiles from another installation are not inherited.
            if tail.split('/')[0].casefold() == 'packages':
                continue
            if tail.split('/')[0].startswith('.'):
                raise ValueError('Review unfinished source reference-data maintenance first.')
            if Path(tail).suffix.casefold() in DATA_CODE_SUFFIXES:
                raise ValueError('The local reference snapshot must contain data only.')
            if copied >= MAX_DEPOT_FILES:
                raise ValueError('The local reference snapshot exceeds its file allowance.')
            record = _copy(manifest.asset(name), directory.joinpath(*_relative(tail)),
                           cancelled, MAX_DEPOT_BYTES - total)
            if record['sha256'] != digest:
                raise ValueError('The source reference inventory changed during its local copy.')
            copied += 1
            total += record['size_bytes']
            if used + total > MAX_TOTAL_BYTES:
                raise ValueError('Managed voice storage exceeds its byte allowance.')
        if not copied or not (directory / 'catalog.json').is_file():
            raise VoiceInputRequired('The reviewed runtime has no complete reference-data catalogue.')
        return total

    def prepare_profile(self, identity, version, *, prepared_assets=None,
                        package=None, expected_package_sha256=None,
                        cancelled=lambda: False):
        """Prepare genuine supplied assets, with no inference or invented vectors."""
        prepared_assets = {} if prepared_assets is None else dict(prepared_assets)
        with self.writer(), self.profile_lock(identity, version):
            previous = self.snapshot()
            row = self._profile(identity, version, previous)
            if row['state'] != 'waiting-input':
                raise ValueError('Only an unprepared version accepts new assets.')
            admission = self._admission_binding(row)
            reference, audio, reference_row = self._reference(
                row['reference_id'], previous, approved=True, cancelled=cancelled)
            if reference_row['sha256'] != row['reference_sha256']:
                raise ValueError('The selected reference review changed.')
            reviewed = self._runtime(row, cancelled)
            manifest = reviewed.manifest
            directory = self._version_path(identity, version)
            if os.path.lexists(directory):
                raise ValueError('A previous preparation retains private data. Delete that version before retrying.')
            if package is None and row['engine'] != 'omnivoice':
                required = 'holos_profile' if row['engine'] == 'holos' else 'target_embedding'
                if required not in prepared_assets:
                    raise VoiceInputRequired('WAITING_INPUT: select a genuine prepared ' + required + ' asset.')
            allowed = ({'holos_profile', 'target_embedding'} if row['engine'] == 'holos'
                       else {'target_embedding', 'english_embedding'} if row['engine'] == 'openvoice'
                       else set())
            if set(prepared_assets) - allowed:
                raise ValueError('This adapter does not accept those prepared asset roles.')
            jobs.checked_directory(directory, create=True)
            # This identity is administratively owned by the already committed
            # waiting-input row, including an interrupted preparation.
            prepared = directory / 'prepared'
            jobs.checked_directory(prepared, create=True)
            package_path = directory / 'voice.dordiai-voice'
            if package is None:
                roles = {}
                if row['engine'] == 'omnivoice':
                    _copy(audio, prepared / 'reference.wav', cancelled, MAX_REFERENCE_BYTES)
                    _write(prepared / 'reference.txt', reference['transcript'].encode('utf-8'))
                    roles = {'reference.wav': 'reference_audio', 'reference.txt': 'reference_text'}
                else:
                    for role, source in sorted(prepared_assets.items()):
                        shape = (1, 256) if role == 'holos_profile' else (1, 256, 1)
                        _npy(local_path(source, exists=True), shape, cancelled)
                        filename = role + '.npy'
                        _copy(source, prepared / filename, cancelled, 65536)
                        _npy(prepared / filename, shape, cancelled)
                        roles[filename] = role
                recipe = {'id': identity, 'name': row['name'], 'version': version,
                          'engine': {'id': row['engine'], 'compatibility_version': 1},
                          'languages': row['languages'], 'styles': ['neutral'],
                          'provenance': {'source': reference['consent']['source'],
                                         'license': row['license']},
                          'requires': [], 'roles': roles}
                response = self._package(manifest, 'prepare', {
                    'source': str(prepared), 'recipe': recipe, 'output': str(package_path)},
                    directory, cancelled)
            else:
                if not _matches(_SHA, expected_package_sha256):
                    raise ValueError('Review the exact selected package digest before import.')
                copied = _copy(package, package_path, cancelled, MAX_PACKAGE_BYTES)
                if copied['sha256'] != expected_package_sha256:
                    raise ValueError('The selected package changed after review.')
                response = self._package(manifest, 'inspect', {'package': str(package_path)},
                                         directory, cancelled)
            document = response['manifest']
            if (document['id'] != identity or document['version'] != version
                    or document['engine'] != {'id': row['engine'], 'compatibility_version': 1}
                    or document['name'] != row['name']
                    or document['languages'] != row['languages']
                    or document['styles'] != ['neutral']
                    or document['provenance']['license'] != row['license']):
                raise ValueError('The prepared package differs from the displayed version.')
            references = directory / 'references'
            self._copy_baseline(manifest, references, cancelled)
            self._package(manifest, 'install', {
                'package': str(package_path), 'references': str(references),
                'engine': row['engine']}, directory, cancelled)
            activated = self._package(manifest, 'activate', {
                'references': str(references), 'voice': identity, 'version': version,
                'engine': row['engine']}, directory, cancelled)
            if activated['manifest'] != document:
                raise ValueError('The installed activation differs from the exact package.')
            installed = references / 'packages' / identity / version
            _validate_profile_assets(installed, document, reference, cancelled)
            # The only prepared-data authority is the exact local package API
            # result plus the independently hashed retained directory.
            inventory = _tree(directory, cancelled)
            binding = _tree_stamps(directory)
            used = sum(item['size_bytes'] for item in inventory.values())
            if used > MAX_DEPOT_BYTES:
                raise ValueError('The prepared version exceeds its retained byte allowance.')
            manifest.verify(require_complete=True, cancelled=cancelled)
            _check(cancelled)
            self.current()
            if self.snapshot().token != previous.token:
                raise ValueError('Voice consent or version selection changed during preparation.')
            _same_tree(directory, binding)
            self._same_admission(admission)
            receipt = {'schema': 'carr.voice-profile/1', 'profile': {
                key: row[key] for key in row if key not in
                {'state', 'receipt_sha256', 'reviewed', 'revocation_reason'}},
                'package_manifest': document, 'files': inventory}
            raw = _encoded(receipt)
            if len(raw) > MAX_STATE_BYTES:
                raise ValueError('Prepared voice receipt exceeds its metadata allowance.')
            _write(directory / 'profile.json', raw)
            updated = {**row, 'receipt_sha256': sha256(raw).hexdigest(), 'state': 'candidate'}
            self._save(previous, {**previous.document, 'profiles': [
                updated if (item['id'], item['version']) == (identity, version) else item
                for item in previous.profiles]})
            return updated

    def _package(self, manifest, operation, arguments, work, cancelled):
        from .capture_process import run_process, wait_for_cleanup
        from .capture_types import AudioBudget, AudioCleanupPending
        worker = manifest.asset(manifest.settings.get('worker', 'nvda_worker.py'))
        runtime = worker.parent
        for name in HELPERS:
            manifest.asset((runtime / name).relative_to(manifest.root).as_posix())
        manifest.verify(require_complete=True, cancelled=cancelled)
        binary = manifest.asset(manifest.settings.get('python', 'python/python.exe'))
        request = {'protocol': PROTOCOL, 'operation': operation,
                   'runtime': str(runtime), 'arguments': arguments}
        request_path = work / ('.package-request-' + uuid.uuid4().hex + '.json')
        request_bytes = _encoded(request)
        _write(request_path, request_bytes)
        request_identity = _stamp(request_path)
        error, result = None, None
        readers = ExitStack()
        try:
            readers.enter_context(jobs.verified_reader(request_path,
                expected_identity=request_identity[0]))
            if operation in {'inspect', 'install'}:
                readers.enter_context(jobs.verified_reader(Path(arguments['package'])))
            if operation == 'prepare':
                for name in arguments['recipe']['roles']:
                    readers.enter_context(jobs.verified_reader(
                        Path(arguments['source']).joinpath(*_relative(name))))
            try:
                result = run_process([str(binary), '-I', '-B',
                    str(Path(__file__).with_name('dordiai_packages.py')), str(request_path),
                    sha256(request_bytes).hexdigest()],
                    budget=AudioBudget(timeout=600, max_output_bytes=MAX_DEPOT_BYTES,
                        max_log_bytes=MAX_RESPONSE_BYTES, max_staging_files=MAX_DEPOT_FILES * 2),
                    cancelled=cancelled, owned_tree=True, watch=(work,),
                    cwd=str(runtime), env=offline_environment())
            except AudioCleanupPending as pending:
                error = pending
                # Retain EVERY held input until the actual whole-family owner
                # reports quiescence. Cleanup observations cannot replace the
                # original failure or release private inputs prematurely.
                while not pending.cleanup_owner.quiescent_event.is_set():
                    try:
                        wait_for_cleanup(pending)
                    except BaseException as cleanup_error:
                        pending.add_note('Package cleanup observation: ' + type(cleanup_error).__name__)
                        if not pending.cleanup_owner.quiescent_event.is_set():
                            time.sleep(.05)
                raise
        except BaseException as caught:
            if error is None:
                error = caught
        finally:
            try:
                readers.close()
            except BaseException as close_error:
                if error is None:
                    error = close_error
                else:
                    error.add_note('Held package input changed during close: ' + type(close_error).__name__)
        try:
            manifest.verify(require_complete=True, cancelled=cancelled if error is None else lambda: False)
        except BaseException as caught:
            if error is None:
                error = caught
        try:
            self.current()
            request_path = local_path(request_path, root=self.root, exists=True)
            if _stamp(request_path) != request_identity:
                raise ValueError('The private package request changed; foreign content was retained.')
            # No observer is called between exact identity and unlink.
            request_path.unlink()
        except BaseException as cleanup_error:
            if error is None:
                error = cleanup_error
            else:
                error.add_note('Private request retained after cleanup refusal: ' + type(cleanup_error).__name__)
        if error is not None:
            raise error
        if len(result.stdout) > MAX_RESPONSE_BYTES:
            raise ValueError('The package worker response exceeded its allowance.')
        value = _decode(result.stdout)
        if (type(value) is not dict or value.get('protocol') != PROTOCOL
                or value.get('operation') != operation):
            raise ValueError('The package worker returned an unrelated result.')
        return value

    def verify_profile(self, identity, version, *, active=False, restored_runtime_id=None,
                       cancelled=lambda: False):
        previous = self.snapshot()
        row = self._profile(identity, version, previous)
        if restored_runtime_id is not None:
            if active or row['state'] != 'dormant' or not _matches(_ID, restored_runtime_id):
                raise ValueError('Only an inert restored version accepts a newly reviewed runtime binding.')
            row = {**row, 'runtime_id': restored_runtime_id}
        elif row['state'] not in ({'active'} if active else {'active', 'candidate'}):
            raise ValueError('The selected voice is unprepared, dormant, revoked or deleted.')
        admission = self._admission_binding(row)
        reference, _, reference_row = self._reference(
            row['reference_id'], previous, approved=True, cancelled=cancelled)
        if reference_row['sha256'] != row['reference_sha256']:
            raise ValueError('The selected profile has an obsolete reference admission.')
        directory = self._version_path(identity, version)
        binding = _tree_stamps(directory)
        raw = jobs.read_json_bytes(directory / 'profile.json', limit=MAX_STATE_BYTES)
        if sha256(raw).hexdigest() != row['receipt_sha256']:
            raise ValueError('The prepared voice receipt changed.')
        receipt = _decode_profile(raw)
        expected = {key: row[key] for key in row if key not in
                    {'state', 'receipt_sha256', 'reviewed', 'revocation_reason'}}
        # Explicit restore may bind the identical runtime manifest to a new
        # machine-local registration. The receipt retains its former ID only
        # as provenance; every asset and the runtime digest stay unchanged.
        recorded = dict(receipt['profile'])
        recorded['runtime_id'] = expected['runtime_id']
        if recorded != expected:
            raise ValueError('The prepared voice no longer matches its admission.')
        inventory = _tree(directory, cancelled)
        actual_receipt = inventory.pop('profile.json')
        if actual_receipt != {'sha256': row['receipt_sha256'], 'size_bytes': len(raw)}:
            raise ValueError('The prepared receipt changed during verification.')
        if inventory != receipt['files']:
            raise ValueError('Prepared voice files differ from their immutable version.')
        _validate_profile_assets(directory / 'references' / 'packages' / identity / version,
                                 receipt['package_manifest'], reference, cancelled)
        reviewed = self._runtime(row, cancelled)
        _check(cancelled)
        self.current()
        if self.snapshot().token != previous.token:
            raise ValueError('Voice admission changed during verification.')
        _same_tree(directory, binding)
        self._same_admission(admission)
        return row, receipt, reviewed

    def review_profile(self, identity, version, *, expected_receipt_sha256,
                       acknowledged, runtime_id=None, cancelled=lambda: False):
        if acknowledged is not True:
            raise ValueError('Confirm the displayed asset provenance, permissions and compatibility.')
        with self.writer(), self.profile_lock(identity, version):
            previous = self.snapshot()
            admission = self._admission_binding(self._profile(identity, version, previous))
            row, _, _ = self.verify_profile(identity, version,
                restored_runtime_id=runtime_id, cancelled=cancelled)
            if row['receipt_sha256'] != expected_receipt_sha256:
                raise ValueError('The displayed voice receipt changed.')
            updated = {**row, 'reviewed': True, 'state': 'candidate' if row['state'] == 'dormant' else row['state']}
            directory = self._version_path(identity, version)
            binding = _tree_stamps(directory)
            _check(cancelled)
            _same_tree(directory, binding)
            self._same_admission(admission)
            self._save(previous, {**previous.document, 'profiles': [
                updated if (item['id'], item['version']) == (identity, version) else item
                for item in previous.profiles]})
            return updated

    def activate(self, identity, version, *, expected_receipt_sha256, cancelled=lambda: False):
        with self.writer(), self.profile_lock(identity, version):
            previous = self.snapshot()
            admission = self._admission_binding(self._profile(identity, version, previous))
            row, receipt, reviewed = self.verify_profile(identity, version, cancelled=cancelled)
            if not row['reviewed'] or row['receipt_sha256'] != expected_receipt_sha256:
                raise ValueError('Review the exact prepared version before activation.')
            # Preparation called the observed install/activate APIs before
            # sealing this depot. Application activation changes only admission;
            # retained bytes are never rewritten while actors may read them.
            directory = self._version_path(identity, version)
            binding = _tree_stamps(directory)
            references = directory / 'references'
            active_index = jobs.read_json(references / 'packages' / 'voice-packages.json',
                                          limit=2 * 1024 * 1024)
            if active_index.get('active', {}).get(identity) != version:
                raise ValueError('The installed package version is not the admitted active version.')
            _check(cancelled)
            self.current()
            _same_tree(directory, binding)
            self._same_admission(admission)
            updated = {**row, 'state': 'active'}
            rows = []
            for item in previous.profiles:
                if (item['id'], item['version']) == (identity, version):
                    rows.append(updated)
                elif item['id'] == identity and item['state'] == 'active':
                    rows.append({**item, 'state': 'candidate'})
                else:
                    rows.append(item)
            self._save(previous, {**previous.document, 'profiles': rows})
            return updated

    def revoke(self, identity, version, *, reason, cancelled=lambda: False):
        """Publish revocation immediately; a running owner observes the index."""
        _text(reason, 'voice revocation reason', 4096)
        with self.writer():
            previous = self.snapshot()
            row = self._profile(identity, version, previous)
            if row['state'] == 'deleted':
                raise ValueError('The voice version has already been deleted.')
            updated = {**row, 'state': 'revoked', 'reviewed': False,
                       'revocation_reason': reason}
            _check(cancelled)
            self._save(previous, {**previous.document, 'profiles': [
                updated if (item['id'], item['version']) == (identity, version) else item
                for item in previous.profiles]})
            return updated

    def inspect_deletion(self, identity, version, *, cancelled=lambda: False):
        row = self._profile(identity, version)
        if row['state'] not in {'revoked', 'waiting-input', 'deleted'}:
            raise ValueError('Revoke a prepared voice before inspecting its deletion.')
        with self.profile_lock(identity, version):
            directory = self._version_path(identity, version)
            files = _tree(directory, cancelled) if os.path.lexists(directory) else {}
            return {'id': identity, 'version': version, 'files': len(files),
                    'bytes': sum(entry['size_bytes'] for entry in files.values()),
                    'tree_sha256': _token(files)}

    def delete(self, identity, version, *, acknowledged, expected_tree_sha256=None,
               cancelled=lambda: False):
        if acknowledged is not True:
            raise ValueError('Confirm deletion of this exact private voice version.')
        with self.writer(), self.profile_lock(identity, version):
            previous = self.snapshot()
            row = self._profile(identity, version, previous)
            if row['state'] not in {'revoked', 'waiting-input', 'deleted'}:
                raise ValueError('Revoke the selected voice version before deletion.')
            directory = self._version_path(identity, version)
            if os.path.lexists(directory):
                actual = _tree(directory, cancelled)
                if expected_tree_sha256 is not None:
                    if not _matches(_SHA, expected_tree_sha256) or _token(actual) != expected_tree_sha256:
                        raise ValueError('The explicitly reviewed private deletion inventory changed.')
                elif row['receipt_sha256'] is not None and 'profile.json' in actual:
                    raw = jobs.read_json_bytes(directory / 'profile.json', limit=MAX_STATE_BYTES)
                    if sha256(raw).hexdigest() != row['receipt_sha256']:
                        raise ValueError('The immutable deletion receipt changed.')
                    receipt = _decode_profile(raw)
                    expected = {**receipt['files'], 'profile.json': {
                        'sha256': row['receipt_sha256'], 'size_bytes': len(raw)}}
                    if any(name not in expected or entry != expected[name] for name, entry in actual.items()):
                        raise ValueError('Unexpected voice data was retained; inspect the exact deletion inventory.')
                elif actual:
                    raise ValueError('Review the exact incomplete deletion inventory before removing it.')
                _remove_known(directory, actual, cancelled)
            updated = {**row, 'state': 'deleted', 'reviewed': False}
            _check(cancelled)
            self._save(previous, {**previous.document, 'profiles': [
                updated if (item['id'], item['version']) == (identity, version) else item
                for item in previous.profiles]})
            return updated

    def inspect_reference_deletion(self, identity, *, cancelled=lambda: False):
        previous = self.snapshot()
        row = next((row for row in previous.references if row['id'] == identity), None)
        if row is None or not row['revoked']:
            raise ValueError('Revoke the exact retained reference before deletion.')
        if any(row['reference_id'] == identity and row['state'] != 'deleted' for row in previous.profiles):
            raise ValueError('Delete every bound profile version before deleting this reference.')
        directory = self.root / 'references' / identity
        files = _tree(directory, cancelled) if os.path.lexists(directory) else {}
        return {'id': identity, 'files': len(files),
                'bytes': sum(entry['size_bytes'] for entry in files.values()),
                'tree_sha256': _token(files)}

    def delete_reference(self, identity, *, acknowledged, expected_tree_sha256,
                         cancelled=lambda: False):
        if acknowledged is not True or not _matches(_SHA, expected_tree_sha256):
            raise ValueError('Review and confirm the exact reference deletion inventory.')
        with self.writer(), self.reference_lock(identity):
            previous = self.snapshot()
            selected = self.inspect_reference_deletion(identity, cancelled=cancelled)
            if selected['tree_sha256'] != expected_tree_sha256:
                raise ValueError('The retained reference deletion inventory changed.')
            directory = self.root / 'references' / identity
            if os.path.lexists(directory):
                files = _tree(directory, cancelled)
                if _token(files) != expected_tree_sha256:
                    raise ValueError('The exact reference changed before deletion.')
                _remove_known(directory, files, cancelled)
            _check(cancelled)
            self.current()
            if self.snapshot().token != previous.token:
                raise ValueError('Voice admissions changed during reference deletion.')
            return selected

    def export_profile(self, identity, version, destination, passphrase, *,
                       acknowledged, cancelled=lambda: False):
        from ..sync.crypto import encrypt_file
        if acknowledged is not True:
            raise ValueError('Explicitly confirm export of the selected private profile.')
        with self.profile_lock(identity, version), self._transfer():
            row, receipt, reviewed = self.verify_profile(identity, version, cancelled=cancelled)
            if not row['export_allowed']:
                raise ValueError('This voice permission does not allow export.')
            snapshot = self.snapshot()
            package = self._version_path(identity, version) / 'voice.dordiai-voice'
            expected = receipt['files']['voice.dordiai-voice']
            if _hash_file(package, cancelled, MAX_PACKAGE_BYTES) != (
                    expected['sha256'], expected['size_bytes']):
                raise ValueError('The exact custom export package changed.')
            def current():
                _check(cancelled)
                self.current()
                if self.snapshot().token != snapshot.token:
                    raise ValueError('Voice permission changed during export.')
                return False
            # Only the actual custom package is encrypted. Baseline reference
            # snapshots, model weights and runtime programs never enter it.
            return encrypt_file(package, destination, passphrase, cancelled=current)

    def import_protected_profile(self, source, passphrase, identity, version, *,
                                 expected_plaintext_sha256, cancelled=lambda: False):
        from ..sync.crypto import decrypt_file
        source = local_path(source, exists=True)
        if regular(source).st_size > MAX_PACKAGE_BYTES + 2 * 1024 * 1024:
            raise ValueError('The protected voice package exceeds its transfer allowance.')
        with self._transfer() as directory:
            package = directory / 'voice.dordiai-voice'
            decrypt_file(source, package, passphrase, cancelled=cancelled)
            return self.prepare_profile(identity, version, package=package,
                expected_package_sha256=expected_plaintext_sha256, cancelled=cancelled)

    def use(self, identity, version, *, cancelled=lambda: False):
        return VoiceUse(self, identity, version, cancelled)


def _decode(raw):
    def constant(value):
        raise ValueError('Voice metadata cannot contain nonfinite numbers.')
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=constant)


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate voice metadata field.')
        result[key] = value
    return result


def _decode_reference(raw):
    value = _decode(raw)
    fields = {'schema', 'id', 'name', 'transcript', 'consent', 'audio', 'audio_sha256',
              'audio_bytes', 'recorded_at'}
    if (type(value) is not dict or set(value) != fields or
            value['schema'] != 'carr.voice-reference/1' or not _matches(_ID, value['id'])
            or not _matches(_SHA, value['audio_sha256'])
            or type(value['audio_bytes']) is not int or not 44 <= value['audio_bytes'] <= MAX_REFERENCE_BYTES):
        raise ValueError('Invalid retained voice reference.')
    _consent(value['consent'])
    _text(value['name'], 'reference name', 128)
    _text(value['transcript'], 'reference transcript', MAX_TEXT)
    _text(value['recorded_at'], 'reference recording time', 128)
    audio = value['audio']
    if (type(audio) is not dict or set(audio) != {'sample_rate', 'channels', 'sample_width',
            'frames', 'duration_seconds', 'peak', 'rms', 'clipped_samples', 'zero_samples'}
            or any(type(audio[key]) is not int for key in
                   ('sample_rate', 'channels', 'sample_width', 'frames', 'peak',
                    'clipped_samples', 'zero_samples'))
            or not 8000 <= audio['sample_rate'] <= 96000
            or audio['channels'] not in (1, 2) or audio['sample_width'] != 2
            or not 1 <= audio['frames'] <= audio['sample_rate'] * MAX_REFERENCE_SECONDS
            or type(audio['duration_seconds']) not in (int, float)
            or audio['duration_seconds'] != audio['frames'] / audio['sample_rate']
            or type(audio['rms']) not in (int, float) or not math.isfinite(audio['rms'])
            or not 0 <= audio['rms'] <= 32768 or not 0 <= audio['peak'] <= 32768
            or any(not 0 <= audio[key] <= audio['frames'] * audio['channels']
                   for key in ('clipped_samples', 'zero_samples'))):
        raise ValueError('Invalid measured reference audio geometry.')
    return value


def _decode_profile(raw):
    value = _decode(raw)
    if (type(value) is not dict or set(value) != {'schema', 'profile', 'package_manifest', 'files'}
            or value['schema'] != 'carr.voice-profile/1'
            or type(value['profile']) is not dict or type(value['package_manifest']) is not dict
            or type(value['files']) is not dict or not 1 <= len(value['files']) <= MAX_DEPOT_FILES):
        raise ValueError('Invalid immutable voice profile receipt.')
    profile = value['profile']
    fields = {'id', 'version', 'name', 'engine', 'languages', 'reference_id',
              'reference_sha256', 'runtime_id', 'runtime_sha256', 'license',
              'permitted_use', 'export_allowed'}
    if set(profile) != fields:
        raise ValueError('Invalid immutable profile metadata.')
    validate_index({'schema': 'carr.voice-profiles/1', 'revision': 0,
        'references': [{'id': profile['reference_id'], 'sha256': profile['reference_sha256'],
                        'reviewed': False, 'revoked': False, 'dormant': True}],
        'profiles': [{**profile, 'state': 'dormant', 'receipt_sha256': '0' * 64,
                      'reviewed': False, 'revocation_reason': ''}]})
    document = value['package_manifest']
    required = {'format', 'format_version', 'id', 'name', 'version', 'engine',
                'languages', 'styles', 'provenance', 'requires', 'files'}
    if (set(document) != required or document['format'] != 'dordiai-voice-package'
            or type(document['format_version']) is not int or document['format_version'] != 1
            or document['id'] != profile['id'] or document['name'] != profile['name']
            or document['version'] != profile['version']
            or document['engine'] != {'id': profile['engine'], 'compatibility_version': 1}
            or document['languages'] != profile['languages'] or document['styles'] != ['neutral']
            or type(document['provenance']) is not dict
            or set(document['provenance']) != {'source', 'license'}
            or document['provenance']['license'] != profile['license']
            or type(document['requires']) is not list or len(document['requires']) > 64
            or type(document['files']) is not dict or not 1 <= len(document['files']) <= MAX_PACKAGE_FILES):
        raise ValueError('The retained package manifest differs from its immutable profile.')
    _text(document['provenance']['source'], 'package source', 4096)
    for item in document['requires']:
        if (type(item) is not dict or set(item) != {'id', 'version'}
                or not _matches(_VOICE, item['id']) or not _matches(_VERSION, item['version'])
                or len(item['version']) > 80):
            raise ValueError('Invalid retained package requirement.')
    package_bytes = 0
    for name, entry in document['files'].items():
        _relative(name)
        if (type(entry) is not dict or set(entry) != {'role', 'sha256', 'size_bytes'}
                or type(entry['role']) is not str or not 1 <= len(entry['role']) <= 80
                or not _matches(_SHA, entry['sha256'])
                or type(entry['size_bytes']) is not int or entry['size_bytes'] < 0):
            raise ValueError('Invalid retained package file.')
        package_bytes += entry['size_bytes']
    if package_bytes > MAX_PACKAGE_BYTES:
        raise ValueError('Retained custom package exceeds its byte allowance.')
    total = 0
    for name, entry in value['files'].items():
        _relative(name)
        if (name == 'profile.json' or type(entry) is not dict
                or set(entry) != {'sha256', 'size_bytes'}
                or not _matches(_SHA, entry['sha256'])
                or type(entry['size_bytes']) is not int or entry['size_bytes'] < 0):
            raise ValueError('Invalid retained voice file inventory.')
        total += entry['size_bytes']
    if total > MAX_DEPOT_BYTES:
        raise ValueError('The voice receipt exceeds its retained byte allowance.')
    return value


def _validate_profile_assets(directory, document, reference, cancelled):
    """Check the exact prepared format, without claiming speaker authenticity."""
    if (type(document) is not dict or document.get('engine', {}).get('id') not in ENGINES
            or type(document.get('files')) is not dict):
        raise ValueError('Invalid prepared package manifest.')
    roles = {}
    for name, entry in document['files'].items():
        if type(entry) is not dict or type(entry.get('role')) is not str:
            raise ValueError('Invalid prepared asset role.')
        role = entry['role']
        if role in roles:
            raise ValueError('Prepared asset roles must be unique.')
        path = local_path(directory.joinpath(*_relative(name)), root=directory, exists=True)
        if _hash_file(path, cancelled, MAX_PACKAGE_BYTES) != (entry['sha256'], entry['size_bytes']):
            raise ValueError('Installed custom data differs from the reviewed package.')
        roles[role] = path
    engine = document['engine']['id']
    required = {'holos': {'holos_profile'}, 'openvoice': {'target_embedding'},
                'omnivoice': {'reference_audio', 'reference_text'}}[engine]
    allowed = {'holos': {'holos_profile', 'target_embedding'},
               'openvoice': {'target_embedding', 'english_embedding'},
               'omnivoice': {'reference_audio', 'reference_text'}}[engine]
    if not required <= set(roles) or set(roles) - allowed:
        raise ValueError('The custom package contains unsupported or missing adapter roles.')
    for role, path in roles.items():
        if role.endswith('embedding') or role == 'holos_profile':
            _npy(path, (1, 256) if role == 'holos_profile' else (1, 256, 1), cancelled)
    if engine == 'omnivoice':
        if _hash_file(roles['reference_audio'], cancelled, MAX_REFERENCE_BYTES) != (
                reference['audio_sha256'], reference['audio_bytes']):
            raise ValueError('The OmniVoice package must contain this exact consented reference.')
        raw = jobs.read_json_bytes(roles['reference_text'], limit=MAX_TEXT * 4)
        if raw.decode('utf-8') != reference['transcript']:
            raise ValueError('The package transcript differs from the reviewed exact text.')


class VoiceUse:
    """One current profile lease, held until its actual owned child is settled.

    PCM checkpoints compare only small authority-file/native identities. Full
    runtime/depot/reference hashes are verified before use and at finalization.
    No whole-depot hashing occurs in the PCM polling loop.
    """
    def __init__(self, store, identity, version, cancelled):
        self.store, self.identity, self.version = store, identity, version
        self.external_cancelled = cancelled
        self._guard = None
        self._entered = False
        self.published = False

    def __enter__(self):
        from ..runtime_settings import EngineProfileStore
        self._guard = self.store.profile_lock(self.identity, self.version)
        self._guard.__enter__()
        try:
            self.row, self.receipt, self.reviewed = self.store.verify_profile(
                self.identity, self.version, active=True, cancelled=self.external_cancelled)
            self.index_path = self.store.root / 'index.json'
            self.runtime_store = EngineProfileStore(self.store.library)
            self.runtime_path = self.runtime_store.path
            self.receipt_path = self.store._version_path(self.identity, self.version) / 'profile.json'
            self.bindings = tuple((path, _stamp(path)) for path in
                                  (self.index_path, self.runtime_path, self.receipt_path))
            directory = self.store._version_path(self.identity, self.version)
            reference_directory = self.store.root / 'references' / self.row['reference_id']
            content = [directory.joinpath(*_relative(name)) for name in self.receipt['files']]
            content.extend((reference_directory / 'reference.wav', reference_directory / 'reference.json'))
            self.content_bindings = tuple((path, _stamp(path)) for path in content)
            self._entered = True
            self.verify_final()
            return self
        except BaseException:
            self._guard.__exit__(*sys.exc_info())
            self._guard = None
            raise

    @property
    def references(self):
        return self.store._version_path(self.identity, self.version) / 'references'

    def cancelled(self):
        _check(self.external_cancelled)
        self.store.current()
        for path, before in self.bindings:
            if _stamp(path) != before:
                raise InterruptedError('Voice consent, active version or runtime changed; synthesis stopped.')
        return False

    def publication_guard(self):
        # The external observer runs before every fresh authority/content check.
        # No returning callback sits between these checks and the caller's move.
        self.cancelled()
        for path, before in self.content_bindings:
            if _stamp(path) != before:
                raise ValueError('Prepared voice data changed before publication.')
        self.store.current()
        return False

    def verify_final(self):
        self.publication_guard()
        row, receipt, reviewed = self.store.verify_profile(
            self.identity, self.version, active=True, cancelled=self.cancelled)
        if row != self.row or receipt != self.receipt or (
                reviewed.manifest.manifest_sha256 != self.reviewed.manifest.manifest_sha256):
            raise ValueError('Voice authority changed before final publication.')
        self.publication_guard()

    def __exit__(self, kind, error, trace):
        try:
            if kind is None and not self.published:
                self.verify_final()
        finally:
            self._entered = False
            if self._guard is not None:
                self._guard.__exit__(kind, error, trace)
                self._guard = None


def _managed_identity(use):
    return {'adapter': 'carr-consented-voice/1', 'profile_id': use.identity,
            'version': use.version, 'receipt_sha256': use.row['receipt_sha256'],
            'reference_sha256': use.row['reference_sha256'],
            'runtime_sha256': use.reviewed.manifest.manifest_sha256,
            'engine': use.row['engine']}


class ManagedVoiceEngine:
    """Current registry adapter for one explicitly active private version."""
    def __init__(self, store, row):
        self.store, self.profile_id, self.version = store, row['id'], row['version']
        self.id = 'managed-' + row['id']
        self.voice = self.id + ':' + row['version']

    def _voice(self, voice):
        if voice != self.voice:
            raise ValueError('Select the exact active managed voice version.')

    def _adapter(self, use):
        from .engines import DordiaiVoicesEngine
        manifest = use.reviewed.manifest
        reference_model = None
        languages = list(use.row['languages'])
        if use.row['engine'] == 'omnivoice':
            reference_model = manifest.settings.get('reference_model')
            declared = manifest.settings.get('reference_languages')
            if (type(declared) is not list or not 1 <= len(declared) <= 135
                    or any(type(code) is not str or not _LANGUAGE.fullmatch(code) for code in declared)):
                raise VoiceInputRequired('WAITING_INPUT: review the exact OmniVoice backend and supported language metadata.')
            languages = [code for code in languages if code in declared]
            if not languages:
                raise VoiceInputRequired('The selected voice languages are not admitted by this OmniVoice installation.')
        adapter = DordiaiVoicesEngine(manifest.path, managed_references=use.references,
            reference_engine=use.row['engine'], reference_model=reference_model,
            managed_languages=languages)
        selected = tuple(voice for voice in adapter.voices(cancelled=use.cancelled)
                         if voice.id == 'dordiai-voices:' + self.profile_id)
        if len(selected) != 1:
            raise VoiceInputRequired('WAITING_INPUT: this exact package has no compatible installed engine resources.')
        return adapter, selected[0]

    def voices(self, *, cancelled=lambda: False):
        from dataclasses import replace
        with self.store.use(self.profile_id, self.version, cancelled=cancelled) as use:
            _, voice = self._adapter(use)
            return (replace(voice, id=self.voice, engine=self.id,
                name=use.row['name'] + ' — ' + self.version, license=use.row['license'],
                revision=use.row['receipt_sha256']),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        self._voice(voice)
        with self.store.use(self.profile_id, self.version, cancelled=cancelled) as use:
            return _managed_identity(use)

    def publication_guard(self, voice, identity, *, cancelled=lambda: False):
        self._voice(voice)
        with self.store.use(self.profile_id, self.version, cancelled=cancelled) as use:
            if _managed_identity(use) != identity:
                raise ValueError('The selected managed voice changed after cache admission.')
            return ManagedVoiceGuard(self, identity, use.bindings, use.content_bindings, cancelled)

    def synthesize(self, text, output, *, voice, cancelled=lambda: False, **settings):
        self._voice(voice)
        target = local_path(output)
        jobs.checked_directory(target.parent)
        if os.path.lexists(target):
            raise FileExistsError('Choose a new speech output.')
        with self.store.use(self.profile_id, self.version, cancelled=cancelled) as use:
            adapter, selected = self._adapter(use)
            with tempfile.TemporaryDirectory(prefix='.managed-speech-', dir=target.parent) as directory:
                staged = Path(directory) / 'speech.wav'
                adapter.synthesize(text, staged, voice=selected.id, cancelled=use.cancelled, **settings)
                # The existing synchronous worker has settled before the full
                # final depot/runtime check and the new destination publication.
                use.verify_final()
                jobs.publish_noreplace(staged, target, cancelled=use.publication_guard)
                use.published = True
            return target


class ManagedVoiceGuard:
    """Small live authority checks while production uses already cached PCM."""
    def __init__(self, engine, identity, bindings, content_bindings, cancelled):
        self.engine, self.identity = engine, dict(identity)
        self.bindings, self.content_bindings = bindings, content_bindings
        self.external_cancelled = cancelled

    def check(self):
        # Called after the render owner's returning observer. This method itself
        # invokes no external callback, including between multiple voice guards.
        self.engine.store.current()
        for path, before in self.bindings:
            if _stamp(path) != before:
                raise InterruptedError('Managed voice consent or version changed during production.')
        return False

    def final_check(self):
        self.check()
        for path, before in self.content_bindings:
            if _stamp(path) != before:
                raise ValueError('Managed voice data changed before production publication.')
        self.engine.store.current()
        return False

    def verify_final(self):
        def observed():
            _check(self.external_cancelled)
            return self.check()
        with self.engine.store.use(self.engine.profile_id, self.engine.version,
                                   cancelled=observed) as use:
            if _managed_identity(use) != self.identity:
                raise ValueError('Managed voice identity changed before production publication.')
            self.final_check()


def managed_engines(library_root):
    store = VoiceProfileStore(library_root)
    return tuple(ManagedVoiceEngine(store, row) for row in store.snapshot().profiles
                 if row['state'] == 'active')
