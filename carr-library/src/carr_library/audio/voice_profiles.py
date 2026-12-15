"""Consented local reference profiles over the existing installed voice registry.

This owner prepares immutable reference versions and admits explicit bindings to
already installed voices. It contains no training or new-engine-voice protocol.
Portable records never activate a model, executable, voice or microphone.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import unicodedata
from uuid import uuid4

from filelock import FileLock, Timeout

from ..backup_files import optional_present
from ..progress import without_progress_observers
from .cleanup import AudioCleanupPending
from .ffmpeg import measure_peak
from .jobs import (_discard_owned_stage, _json_bytes, atomic_json, checked_directory, file_identity,
                   publish_new, regular_file, sha256_file, verified_reader)
from .model_manifest import _read_json_snapshot

DIRECTORY = 'state/studio/voice-profiles'
ACTIVATIONS = 'state/audio/voice-activations.json'
MAX_STATE_BYTES = 4 * 1024**2
MAX_REFERENCE_BYTES = 512 * 1024**2
MAX_REFERENCE_SECONDS = 1200
MAX_PROFILES = 256
MAX_VERSIONS = 1024
MAX_SNAPSHOT_BYTES = 32 * 1024**3
_ID = re.compile(r'[0-9a-f]{32}\Z')
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_REFERENCE = re.compile(r'[0-9a-f]{32}\.wav\Z')
_LANGUAGE = re.compile(r'[a-z]{2,3}(?:-[a-z0-9]{2,8})*\Z')
ENGINE_ID = 'managed-profile'


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Voice reference operation cancelled.')


def _text(value, limit=128):
    if (type(value) is not str or not value.strip() or len(value) > limit
            or any(unicodedata.category(char) in ('Cc', 'Cs') for char in value)):
        raise ValueError('Use a nonempty, bounded plain-text voice profile value.')
    value.encode('utf-8')
    normalized = unicodedata.normalize('NFC', value.strip())
    if len(normalized) > limit:
        raise ValueError('The normalized voice profile value exceeds its limit.')
    return normalized


def _languages(values, *, output=False):
    maximum, kind = (1024, 'output') if output else (32, 'reference')
    if type(values) not in (list, tuple) or not 1 <= len(values) <= maximum:
        raise ValueError(f'Choose between one and {maximum} explicit {kind} languages.')
    if any(type(value) is not str or len(value) > 64 or not value.isascii()
           for value in values):
        raise ValueError('Use explicit language codes such as uk or en-US.')
    result = tuple(value.lower().replace('_', '-') for value in values)
    if (len(set(result)) != len(result)
            or any(len(value) > 64 or not _LANGUAGE.fullmatch(value) for value in result)):
        raise ValueError('Use distinct explicit language codes such as uk or en-US.')
    return result


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _time(value):
    if (type(value) is not str or len(value) != 25 or not value.endswith('+00:00')
            or datetime.fromisoformat(value).tzinfo is None):
        raise ValueError('Invalid voice review time.')
    return value


def _hash(value):
    if type(value) is not str or not _HASH.fullmatch(value):
        raise ValueError('Invalid voice reference checksum.')
    return value


def _identity(value):
    raw = _json_bytes(value)
    if len(raw) > MAX_STATE_BYTES:
        raise ValueError('Voice profile identity exceeds its metadata budget.')
    return sha256(raw).hexdigest()


def _binding_identity(row, languages):
    return _identity(row if languages == row['languages'] else {'reference': row, 'output_languages': languages})


def _regular(path):
    info = regular_file(path)
    if info.st_nlink != 1:
        raise ValueError('Voice references and metadata cannot have hard-link aliases.')
    return info


def _consent(value):
    if (type(value) is not dict
            or set(value) != {'authority', 'statement', 'local_synthesis', 'protected_export'}
            or value['authority'] not in ('self', 'authorized')
            or value['local_synthesis'] is not True
            or type(value['protected_export']) is not bool
            or _text(value['statement'], 2000) != value['statement']):
        raise ValueError('Explicit speaker authority, source rights and local-use consent are required.')
    return deepcopy(value)


def _audio(value):
    fields = {'peak', 'clipped', 'frames', 'sample_rate', 'channels', 'duration_seconds'}
    if (type(value) is not dict or set(value) != fields
            or type(value['peak']) not in (int, float)
            or not 0 <= value['peak'] <= 1 or type(value['clipped']) is not bool
            or type(value['frames']) is not int or value['frames'] < 1
            or type(value['sample_rate']) is not int or not 8000 <= value['sample_rate'] <= 192000
            or type(value['channels']) is not int or value['channels'] not in (1, 2)
            or type(value['duration_seconds']) not in (int, float)
            or not 0 < value['duration_seconds'] <= MAX_REFERENCE_SECONDS
            or value['frames'] > MAX_REFERENCE_SECONDS * value['sample_rate']
            or value['duration_seconds'] != value['frames'] / value['sample_rate']
            or value['clipped'] != (value['peak'] >= 32767 / 32768)):
        raise ValueError('Invalid measured reference audio.')
    return deepcopy(value)


def quality_warnings(audio):
    audio = _audio(audio)
    result = []
    if audio['peak'] == 0:
        result.append('silent_reference')
    elif audio['peak'] < .01:
        result.append('quiet_reference')
    if audio['clipped']:
        result.append('clipped_reference')
    if audio['duration_seconds'] < 3:
        result.append('short_reference')
    if audio['channels'] != 1:
        result.append('stereo_reference')
    return tuple(result)


def validate_version(value):
    fields = {'version', 'name', 'speaker', 'languages', 'reference', 'audio', 'source',
              'consent', 'listened', 'accepted_warnings', 'created_utc'}
    if (type(value) is not dict or set(value) != fields or type(value['version']) is not int
            or not 1 <= value['version'] <= 1_000_000
            or _text(value['name']) != value['name'] or _text(value['speaker']) != value['speaker']
            or list(_languages(value['languages'])) != value['languages']
            or value['listened'] is not True):
        raise ValueError('Invalid immutable voice reference version.')
    reference = value['reference']
    if (type(reference) is not dict or set(reference) != {'filename', 'sha256', 'size_bytes'}
            or type(reference['filename']) is not str or not _REFERENCE.fullmatch(reference['filename'])
            or type(reference['size_bytes']) is not int or not 1 <= reference['size_bytes'] <= MAX_REFERENCE_BYTES):
        raise ValueError('Invalid owned voice reference.')
    _hash(reference['sha256'])
    audio = _audio(value['audio'])
    if audio['peak'] == 0:
        raise ValueError('A silent recording cannot be accepted as a voice reference.')
    if (type(value['accepted_warnings']) is not list
            or value['accepted_warnings'] != list(quality_warnings(audio))):
        raise ValueError('The measured reference warnings require an explicit listening review.')
    source = value['source']
    if type(source) is not dict or source.get('kind') not in ('file', 'recording'):
        raise ValueError('Invalid voice reference provenance.')
    expected = {'kind', 'name'} if source['kind'] == 'file' else {'kind', 'name', 'recording_id', 'receipt_sha256'}
    if set(source) != expected or _text(source['name'], 255) != source['name']:
        raise ValueError('Invalid passive reference source label.')
    if source['kind'] == 'recording':
        if type(source['recording_id']) is not str or not _ID.fullmatch(source['recording_id']):
            raise ValueError('Invalid captured recording identity.')
        _hash(source['receipt_sha256'])
    _consent(value['consent'])
    _time(value['created_utc'])
    return deepcopy(value)


def validate_catalog(value):
    if (type(value) is not dict or set(value) != {'kind', 'schema', 'revision', 'profiles'}
            or value['kind'] != 'managed-voice-references' or type(value['schema']) is not int
            or value['schema'] != 1 or type(value['revision']) is not int
            or not 0 <= value['revision'] <= 1_000_000_000
            or type(value['profiles']) is not list or len(value['profiles']) > MAX_PROFILES):
        raise ValueError('Unsupported managed voice reference catalog.')
    ids, references, total, versions = set(), set(), 0, 0
    for profile in value['profiles']:
        fields = {'id', 'state', 'versions', 'last_version', 'revocation', 'pending_delete'}
        if (type(profile) is not dict or set(profile) != fields
                or type(profile['id']) is not str or not _ID.fullmatch(profile['id'])
                or profile['id'] in ids or profile['state'] not in ('prepared', 'revoked', 'deleted')
                or type(profile['versions']) is not list
                or type(profile['last_version']) is not int or not 1 <= profile['last_version'] <= 1_000_000
                or type(profile['pending_delete']) is not list):
            raise ValueError('Invalid managed voice profile or tombstone.')
        ids.add(profile['id'])
        previous = 0
        for row in profile['versions']:
            validate_version(row)
            if row['version'] <= previous:
                raise ValueError('Voice reference versions cannot repeat or move backwards.')
            previous = row['version']
            ref = row['reference']
            if ref['filename'] in references:
                raise ValueError('Voice versions cannot alias an owned reference file.')
            references.add(ref['filename'])
            total += ref['size_bytes']
            versions += 1
        if profile['state'] == 'deleted':
            if profile['versions'] or profile['revocation'] is not None:
                raise ValueError('Deleted profiles retain only their identity and pending owned-copy cleanup.')
        elif not previous or previous != profile['last_version'] or profile['pending_delete']:
            raise ValueError('The current voice version or cleanup state is inconsistent.')
        if profile['state'] == 'revoked':
            revocation = profile['revocation']
            if (type(revocation) is not dict or set(revocation) != {'reason', 'created_utc'}
                    or _text(revocation['reason'], 1000) != revocation['reason']):
                raise ValueError('Invalid voice revocation record.')
            _time(revocation['created_utc'])
        elif profile['revocation'] is not None:
            raise ValueError('An unrevoked profile contains revocation authority.')
        for ref in profile['pending_delete']:
            if (type(ref) is not dict or set(ref) != {'filename', 'sha256', 'size_bytes'}
                    or type(ref['filename']) is not str or not _REFERENCE.fullmatch(ref['filename'])
                    or ref['filename'] in references or type(ref['size_bytes']) is not int
                    or not 1 <= ref['size_bytes'] <= MAX_REFERENCE_BYTES):
                raise ValueError('Invalid pending owned-copy cleanup.')
            _hash(ref['sha256'])
            references.add(ref['filename'])
            total += ref['size_bytes']
            versions += 1
        if versions > MAX_VERSIONS or total > MAX_SNAPSHOT_BYTES:
            raise ValueError('Voice references exceed their version or byte allowance.')
    if len(_json_bytes(value)) > MAX_STATE_BYTES:
        raise ValueError('Voice profile metadata exceeds its byte allowance.')
    return deepcopy(value)


@dataclass(frozen=True)
class ReferenceReview:
    path: Path
    identity: tuple
    sha256: str
    size_bytes: int
    audio: dict
    source: dict

    @property
    def warnings(self):
        return quality_warnings(self.audio)


@dataclass(frozen=True)
class ProfileSnapshot:
    revision: int
    profiles: tuple
    sha256: str | None

    def profile(self, identity):
        if type(identity) is not str or not _ID.fullmatch(identity):
            raise ValueError('Choose a saved managed voice profile.')
        for row in self.profiles:
            if row['id'] == identity:
                return deepcopy(row)
        raise ValueError('The managed voice profile does not exist.')


class VoiceProfileStore:
    """One typed sidecar; local bindings remain outside every portable allowlist."""
    def __init__(self, library_root):
        self.library_root = checked_directory(library_root)
        info = self.library_root.stat()
        self.root_identity = info.st_dev, info.st_ino
        self.root = self.library_root / DIRECTORY
        self.path = self.root / 'profiles.json'
        self.activation_path = self.library_root / ACTIVATIONS

    def _root(self):
        info = checked_directory(self.library_root).stat()
        if (info.st_dev, info.st_ino) != self.root_identity:
            raise ValueError('The selected library directory changed.')
        if optional_present(self.root):
            checked_directory(self.root)

    def snapshot(self):
        self._root()
        if not optional_present(self.path):
            return ProfileSnapshot(0, (), None)
        _regular(self.path)
        value, digest = _read_json_snapshot(self.path, max_bytes=MAX_STATE_BYTES)
        value = validate_catalog(value)
        return ProfileSnapshot(value['revision'], tuple(value['profiles']), digest)

    @contextmanager
    def writer(self, *, create=True, cancelled=lambda: False):
        self._root()
        _cancel(cancelled)
        if not optional_present(self.root):
            if not create:
                yield
                return
            checked_directory(self.root, create=True)
        path = self.root / '.profiles.lock'
        if optional_present(path) and _regular(path).st_size > 1:
            raise ValueError('The voice profile lock is not a bounded lock file.')
        lock = FileLock(path, timeout=0, mode=0o600, thread_local=False)
        try:
            lock.acquire()
        except Timeout as exc:
            raise RuntimeError('A voice reference operation is active; retry after it finishes.') from exc
        transferred = False
        try:
            self._root()
            if _regular(path).st_size > 1:
                raise ValueError('The voice profile lock changed.')
            _cancel(cancelled)
            yield
        except AudioCleanupPending as exc:
            # The actual installed-engine owner still lives. Preserve this same
            # profile authority until its existing native cleanup is confirmed.
            transferred = True
            exc.cleanup_owner.add_quiescent_callback(lock.release)
            raise
        finally:
            if not transferred:
                lock.release()

    def _save(self, before, profiles):
        self._root()
        if self.snapshot().sha256 != before.sha256:
            raise ValueError('Voice profiles changed after review; refresh before saving.')
        value = validate_catalog(dict(kind='managed-voice-references', schema=1,
            revision=before.revision + 1, profiles=list(profiles)))
        atomic_json(self.path, value)
        return ProfileSnapshot(value['revision'], tuple(value['profiles']), _identity(value))

    def _expected(self, revision):
        snapshot = self.snapshot()
        if type(revision) is not int or revision != snapshot.revision:
            raise ValueError('Voice profiles changed after review; refresh before acting.')
        return snapshot

    def inspect_reference(self, value, *, cancelled=lambda: False):
        self._root()
        _cancel(cancelled)
        path = Path(value).absolute()
        info = _regular(path)
        if not 0 < info.st_size <= MAX_REFERENCE_BYTES:
            raise ValueError('Reference PCM exceeds its byte allowance.')
        identity = file_identity(info)
        with verified_reader(path, expected_identity=identity):
            audio = _audio(measure_peak(path, cancelled=cancelled, expected_identity=identity))
            digest = sha256_file(path, cancelled=cancelled, expected_identity=identity)
            if file_identity(_regular(path)) != identity:
                raise RuntimeError('The reference changed during voice review.')
        _cancel(cancelled)
        return ReferenceReview(path, identity, digest, info.st_size, audio,
            dict(kind='file', name=_text(path.name, 255)))

    def inspect_recording(self, identity, *, cancelled=lambda: False):
        from .recording import RecordingService
        _cancel(cancelled)
        if not isinstance(identity, str) or _ID.fullmatch(identity) is None:
            raise ValueError('Invalid recording identity.')
        service = RecordingService(self.library_root)
        receipt = service.root / (identity + '.json')
        with verified_reader(receipt):
            saved, receipt_sha = _read_json_snapshot(receipt, max_bytes=65536)
            record = service.get(identity, cancelled=cancelled)
            if saved != {key: value for key, value in record.items() if key != 'path'}:
                raise ValueError('The recording receipt changed during voice reference review.')
            review = self.inspect_reference(record['path'], cancelled=cancelled)
            if (review.sha256 != record['audio']['sha256']
                    or review.size_bytes != record['audio']['size_bytes']):
                raise ValueError('The recording audio changed during voice reference review.')
            _cancel(cancelled)
            _, current_sha = _read_json_snapshot(receipt, max_bytes=65536)
            if current_sha != receipt_sha:
                raise ValueError('The recording receipt changed during voice reference review.')
        return replace(review, source=dict(kind='recording', name=_text(record['title'], 255),
            recording_id=identity, receipt_sha256=receipt_sha))

    def _fresh(self, review, cancelled):
        if not isinstance(review, ReferenceReview):
            raise TypeError('Use a current measured reference review.')
        current = (self.inspect_recording(review.source['recording_id'], cancelled=cancelled)
                   if review.source.get('kind') == 'recording'
                   else self.inspect_reference(review.path, cancelled=cancelled))
        if current != review:
            raise ValueError('The selected reference or recording receipt changed after review.')
        return current

    def prepare(self, review, *, name, speaker, languages, consent, listened,
                accept_warnings=False, expected_revision, profile_id=None, cancelled=lambda: False):
        name, speaker, languages = _text(name), _text(speaker), _languages(languages)
        consent = _consent(consent)
        if listened is not True or type(accept_warnings) is not bool:
            raise ValueError('Listen to the reference and explicitly complete its quality review.')
        with self.writer(cancelled=cancelled):
            before = self._expected(expected_revision)
            current = self._fresh(review, cancelled)
            if current.warnings and not accept_warnings:
                raise ValueError('Review and explicitly accept the measured reference warnings.')
            if current.audio['peak'] == 0:
                raise ValueError('A silent recording cannot be accepted as a voice reference.')
            if profile_id is None:
                profile_id = uuid4().hex
                profile = dict(id=profile_id, state='prepared', versions=[], last_version=1,
                               revocation=None, pending_delete=[])
            else:
                profile = before.profile(profile_id)
                if profile['state'] != 'prepared':
                    raise ValueError('A revoked or deleted profile cannot receive a new version.')
                profile['last_version'] += 1
            for row in before.profiles:
                if (row['id'] != profile_id and row['state'] != 'deleted'
                        and row['versions'][-1]['name'].casefold() == name.casefold()):
                    raise ValueError('Choose a distinct managed voice profile name.')
            filename = uuid4().hex + '.wav'
            target = self.root / filename
            reference = dict(filename=filename, sha256=current.sha256, size_bytes=current.size_bytes)
            row = validate_version(dict(version=profile['last_version'], name=name, speaker=speaker,
                languages=list(languages), reference=reference, audio=current.audio, source=current.source,
                consent=consent, listened=True, accepted_warnings=list(current.warnings), created_utc=_utc()))
            profile['versions'].append(row)
            profiles = [profile if item['id'] == profile_id else item for item in before.profiles]
            if not any(item['id'] == profile_id for item in before.profiles):
                profiles.append(profile)
            validate_catalog(dict(kind='managed-voice-references', schema=1,
                revision=before.revision + 1, profiles=profiles))
            self.reserve_reference(current.size_bytes, cancelled=cancelled)
            publication = None
            try:
                publication = publish_new(current.path, target, cancelled=cancelled,
                                          expected_identity=current.identity)
                self._verified_version(row, cancelled)
                _cancel(cancelled)
                saved = self._save(before, profiles)
            except BaseException:
                # A publication error can follow the durable JSON replacement.
                # Never remove a copy that the current committed catalog owns.
                try:
                    retained = any(version['reference']['filename'] == filename
                        for item in self.snapshot().profiles for version in item['versions'])
                    if publication is not None and not retained and optional_present(target):
                        owner, parent_identity = publication
                        info = _regular(target)
                        if ((info.st_dev, info.st_ino) == owner
                                and sha256_file(target, expected_identity=file_identity(info)) == current.sha256):
                            _discard_owned_stage(target, owner, parent_identity)
                except (OSError, ValueError, RuntimeError):
                    pass
                raise
            return dict(profile=saved.profile(profile_id), revision=saved.revision, state='saved',
                        cloning='NOT_CONFIGURED')

    def reserve_reference(self, size, *, cancelled=lambda: False):
        """Bound actual owned bytes, including inert crash or pending-delete copies."""
        if type(size) is not int or not 0 < size <= MAX_REFERENCE_BYTES:
            raise ValueError('The reference exceeds its byte allowance.')
        _cancel(cancelled)
        self._root()
        total = 0
        with os.scandir(self.root) as entries:
            for count, entry in enumerate(entries, 1):
                _cancel(cancelled)
                if count > MAX_VERSIONS + 64:
                    raise ValueError('Reference storage contains too many retained or incomplete copies.')
                total += _regular(self.root / entry.name).st_size
                if total + size + MAX_STATE_BYTES > MAX_SNAPSHOT_BYTES:
                    raise ValueError('Reference storage exceeds its total byte allowance.')
        _cancel(cancelled)
        self._root()
        if shutil.disk_usage(self.root).free < size + MAX_STATE_BYTES:
            raise ValueError('There is not enough free disk for this reference and its metadata.')
        _cancel(cancelled)

    def _verified_version(self, row, cancelled):
        validate_version(row)
        path = self.root / row['reference']['filename']
        current = self.inspect_reference(path, cancelled=cancelled)
        if (current.sha256 != row['reference']['sha256']
                or current.size_bytes != row['reference']['size_bytes'] or current.audio != row['audio']):
            raise ValueError('The owned voice reference differs from its reviewed bytes.')
        return current

    def reference(self, identity, *, version=None, cancelled=lambda: False):
        with self.writer(create=False, cancelled=cancelled):
            profile = self.snapshot().profile(identity)
            if profile['state'] == 'deleted':
                raise ValueError('The managed voice profile was deleted.')
            version = profile['last_version'] if version is None else version
            if type(version) is not int or not 1 <= version <= 1_000_000:
                raise ValueError('Choose a retained voice reference version.')
            row = next((item for item in profile['versions'] if item['version'] == version), None)
            if row is None:
                raise ValueError('Choose a retained voice reference version.')
            return self._verified_version(row, cancelled)

    def _bindings(self):
        self._root()
        if not optional_present(self.activation_path):
            return {}
        _regular(self.activation_path)
        value, _ = _read_json_snapshot(self.activation_path, max_bytes=MAX_STATE_BYTES)
        if (type(value) is not dict
                or set(value) != {'schema', 'library_root', 'library_identity', 'bindings'}
                or type(value['schema']) is not int or value['schema'] != 1
                or value['library_root'] != str(self.library_root)
                or value['library_identity'] != list(self.root_identity)
                or type(value['bindings']) is not dict or len(value['bindings']) > MAX_PROFILES):
            raise ValueError('Voice bindings belong to another local library; bind again locally.')
        for identity, row in value['bindings'].items():
            fields = {'version', 'record_sha256', 'voice_id', 'engine_sha256', 'languages', 'reviewed_utc'}
            if (type(identity) is not str or not _ID.fullmatch(identity) or type(row) is not dict
                    or set(row) != fields or type(row['version']) is not int
                    or not 1 <= row['version'] <= 1_000_000 or type(row['voice_id']) is not str
                    or not 1 <= len(row['voice_id']) <= 4096 or ':' not in row['voice_id']
                    or row['voice_id'].startswith(ENGINE_ID + ':')
                    or list(_languages(row['languages'], output=True)) != row['languages']):
                raise ValueError('Invalid local installed-voice binding.')
            _hash(row['record_sha256']); _hash(row['engine_sha256']); _time(row['reviewed_utc'])
        return deepcopy(value['bindings'])

    def _save_bindings(self, bindings, *, cancelled=lambda: False, before_publish=lambda: None):
        _cancel(cancelled)
        self._root()
        value = dict(schema=1, library_root=str(self.library_root),
                     library_identity=list(self.root_identity), bindings=bindings)
        if len(bindings) > MAX_PROFILES or len(_json_bytes(value)) > MAX_STATE_BYTES:
            raise ValueError('Local voice bindings exceed their metadata allowance.')
        _cancel(cancelled)
        checked_directory(self.activation_path.parent, create=True)
        if optional_present(self.activation_path):
            _regular(self.activation_path)
        self._root()
        _cancel(cancelled)
        before_publish()
        atomic_json(self.activation_path, value)

    @staticmethod
    def _voice(registry, voice_id, languages, cancelled):
        from .engines import VoiceRegistry
        if not isinstance(registry, VoiceRegistry) or str(voice_id).startswith(ENGINE_ID + ':'):
            raise ValueError('Choose an already installed voice from the existing voice registry.')
        managed = registry.engines.get(ENGINE_ID)
        if isinstance(managed, ManagedVoiceEngine):
            if managed.registry is registry:
                raise ValueError('A managed voice registry cannot contain itself.')
            registry = managed.registry
        rows = registry.voices(refresh=True, cancelled=cancelled)
        matches = [row for row in rows if row.id == voice_id and row.available]
        if len(matches) != 1:
            raise ValueError('The selected installed voice is no longer available.')
        voice = matches[0]
        if type(voice.languages) not in (tuple, list) or not 1 <= len(voice.languages) <= 1024:
            raise ValueError('Invalid installed voice language catalogue.')
        advertised = set()
        for value in voice.languages:
            _cancel(cancelled)
            if type(value) is not str or len(value) > 64 or not value.isascii():
                raise ValueError('Invalid installed voice language declaration.')
            advertised.update(_languages([value], output=True))
        if not set(languages).issubset(advertised):
            raise ValueError('The installed voice does not advertise every selected language; no substitute was used.')
        return voice

    def bind(self, identity, registry, voice_id, *, expected_revision, consent_confirmed,
             reference_reviewed, listened_languages, output_languages=None, cancelled=lambda: False):
        if consent_confirmed is not True or reference_reviewed is not True:
            raise ValueError('Confirm current speaker consent and listen to this reference before binding locally.')
        with self.writer(cancelled=cancelled):
            before = self._expected(expected_revision)
            profile = before.profile(identity)
            if profile['state'] != 'prepared':
                raise ValueError('A revoked or deleted profile cannot be used.')
            row = profile['versions'][-1]
            targets = row['languages'] if output_languages is None else list(_languages(output_languages, output=True))
            if not listened_languages or list(_languages(listened_languages, output=True)) != targets:
                raise ValueError('Explicitly review the installed voice in each selected output language.')
            review = self._verified_version(row, cancelled)
            # Installed-engine enumeration and identity review can be slow.
            # Keep the reviewed reference bound to this entire operation.
            from ..native_file_metadata import stream_change_time
            with verified_reader(review.path, expected_identity=review.identity) as reference:
                reference_change_time = stream_change_time(reference)
                self._voice(registry, voice_id, targets, cancelled)
                engine_identity = registry.cache_identity(voice_id, cancelled=cancelled)
                bindings = self._bindings()
                bindings[identity] = dict(version=row['version'], record_sha256=_binding_identity(row, targets),
                    voice_id=voice_id, engine_sha256=_identity(engine_identity),
                    languages=targets, reviewed_utc=_utc())
                if self.snapshot().sha256 != before.sha256:
                    raise ValueError('The voice reference changed during installed-voice review.')
                _cancel(cancelled)
            # Check the reviewed digest even if a same-size rewrite happened
            # after measurement and before the outer reader was opened.
            if sha256_file(review.path, expected_identity=review.identity,
                           expected_change_time=reference_change_time) != review.sha256:
                raise ValueError('The voice reference changed during installed-voice review.')

            def publication_cancelled():
                _cancel(cancelled)
                if self.snapshot().sha256 != before.sha256:
                    raise ValueError('The voice reference changed during installed-voice review.')
                # _save_bindings calls this again immediately before atomic_json.
                # Preserve native change-time admission after each Stop observer,
                # without hashing the entire PCM repeatedly.
                with verified_reader(review.path, expected_identity=review.identity,
                                     expected_change_time=reference_change_time):
                    pass
                return False

            def final_authority():
                # The last Stop observer has already run. Revalidate the
                # carrier without another caller observer, then the reference
                # and profile authority after the potentially slow review.
                self._voice(registry, voice_id, targets, lambda: False)
                if _identity(registry.cache_identity(voice_id, cancelled=lambda: False)) != bindings[identity]['engine_sha256']:
                    raise ValueError('The installed voice changed during review; review and bind again.')
                if self.snapshot().sha256 != before.sha256:
                    raise ValueError('The voice reference changed during installed-voice review.')
                with verified_reader(review.path, expected_identity=review.identity,
                                     expected_change_time=reference_change_time):
                    pass

            self._save_bindings(bindings, cancelled=publication_cancelled, before_publish=final_authority)
            return dict(profile=profile, revision=before.revision, state='bound',
                        voice_id=f'{ENGINE_ID}:{identity}:{row["version"]}', cloning='NOT_CONFIGURED')

    def revoke(self, identity, *, expected_revision, reason, cancelled=lambda: False):
        reason = _text(reason, 1000)
        with self.writer(cancelled=cancelled):
            before = self._expected(expected_revision)
            profile = before.profile(identity)
            if profile['state'] != 'prepared':
                raise ValueError('Only a currently prepared profile can be revoked.')
            profile['state'] = 'revoked'
            profile['revocation'] = dict(reason=reason, created_utc=_utc())
            _cancel(cancelled)
            saved = self._save(before, [profile if row['id'] == identity else row for row in before.profiles])
            return dict(profile=saved.profile(identity), revision=saved.revision, state='revoked')

    def delete(self, identity, *, expected_revision, cancelled=lambda: False):
        with self.writer(cancelled=cancelled):
            before = self._expected(expected_revision)
            profile = before.profile(identity)
            if profile['state'] != 'deleted':
                profile['pending_delete'] = [row['reference'] for row in profile['versions']]
                profile.update(state='deleted', versions=[], revocation=None)
                _cancel(cancelled)
                before = self._save(before, [profile if row['id'] == identity else row for row in before.profiles])
            pending, errors = [], []
            for ref in profile['pending_delete']:
                path = self.root / ref['filename']
                try:
                    # Revocation is already durable. Stop preserves the tombstone
                    # and leaves remaining owned-copy cleanup explicitly pending.
                    _cancel(cancelled)
                    if optional_present(path):
                        from ..native_file_metadata import stream_change_time
                        self._root()
                        parent = checked_directory(self.root).lstat()
                        parent_identity = (parent.st_dev, parent.st_ino)
                        info = _regular(path)
                        reference_identity = file_identity(info)
                        with verified_reader(path, expected_identity=reference_identity) as stream:
                            change_time = stream_change_time(stream)
                        if (info.st_size != ref['size_bytes']
                                or sha256_file(path, cancelled=cancelled, expected_identity=reference_identity,
                                    expected_change_time=change_time) != ref['sha256']):
                            raise ValueError('An owned reference changed before deletion.')
                        # Hashing calls the Stop observer once more after its reader
                        # closes. Bind final deletion to the very object and change
                        # time admitted above, without another caller observer.
                        self._root()
                        with verified_reader(path, expected_identity=reference_identity,
                                             expected_change_time=change_time):
                            pass
                        _discard_owned_stage(path, reference_identity[:2], parent_identity)
                        self._root()
                        current_parent = checked_directory(self.root).lstat()
                        if ((current_parent.st_dev, current_parent.st_ino) != parent_identity
                                or optional_present(path)):
                            raise ValueError('An owned reference changed before deletion.')
                except (OSError, ValueError, RuntimeError, InterruptedError) as exc:
                    pending.append(ref)
                    errors.append(type(exc).__name__)
            profile['pending_delete'] = pending
            try:
                saved = self._save(before, [profile if row['id'] == identity else row for row in before.profiles])
            except (OSError, ValueError, RuntimeError) as exc:
                return dict(state='deleted', revision=before.revision,
                    pending_files=len(before.profile(identity)['pending_delete']),
                    cleanup_errors=[*errors, type(exc).__name__])
            return dict(state='deleted', revision=saved.revision,
                        pending_files=len(pending), cleanup_errors=errors)

    @staticmethod
    def cloning_capability():
        return dict(state='NOT_CONFIGURED',
            reason='No reviewed callable owner-engine profile-creation protocol is configured. '
                   'References can be saved and bound to already installed voices.')


class ManagedVoiceEngine:
    """An existing-registry alias; it never implements or substitutes inference."""
    id = ENGINE_ID

    def __init__(self, store, registry):
        self.store, self.registry = store, registry

    @contextmanager
    def _admitted(self, voice_id, cancelled, *, publish=None):
        from .engines import EngineUnavailable
        from .media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, None)
        pieces = voice_id.split(':') if type(voice_id) is str else ()
        if (len(pieces) != 3 or pieces[0] != self.id or not _ID.fullmatch(pieces[1])
                or not 1 <= len(pieces[2]) <= 7
                or not pieces[2].isascii() or not pieces[2].isdigit()):
            raise ValueError('Choose a managed voice profile from the voice registry.')
        with self.store.writer(create=False, cancelled=cancelled):
            snapshot = self.store.snapshot()
            profile = snapshot.profile(pieces[1])
            if profile['state'] != 'prepared' or pieces[2] != str(profile['last_version']):
                raise EngineUnavailable('The managed voice profile is revoked, deleted or superseded.')
            row = profile['versions'][-1]
            binding = self.store._bindings().get(profile['id'])
            if (binding is None or binding['version'] != row['version']
                    or binding['record_sha256'] != _binding_identity(row, binding['languages'])):
                raise EngineUnavailable('Review and bind this reference version to an installed voice locally.')
            review = self.store._verified_version(row, cancelled)
            installed = self.store._voice(self.registry, binding['voice_id'], binding['languages'], cancelled)
            identity = self.registry.cache_identity(binding['voice_id'], cancelled=cancelled)
            if _identity(identity) != binding['engine_sha256']:
                raise EngineUnavailable('The installed voice changed; review its current identity and bind again.')
            def final_authority():
                # No caller-supplied observer may run between these checks
                # and the publication fence. Revalidate actual reference bytes
                # as well as the current installed carrier and consent records.
                with without_progress_observers():
                    _cancel(content_cancelled)
                    # Cache identity alone need not include the current advertised
                    # language set or availability (e.g. installed SAPI/eSpeak).
                    try:
                        self.store._voice(self.registry, binding['voice_id'],
                                          binding['languages'], content_cancelled)
                    except ValueError as exc:
                        # A previously admitted carrier that is no longer valid
                        # is unavailable at runtime, not an invalid user request.
                        raise EngineUnavailable('The installed voice catalogue changed during use.') from exc
                    if _identity(self.registry.cache_identity(
                            binding['voice_id'], cancelled=content_cancelled)) != binding['engine_sha256']:
                        raise EngineUnavailable('The installed voice changed during use.')
                    if sha256_file(review.path, expected_identity=review.identity,
                                   cancelled=content_cancelled) != review.sha256:
                        raise EngineUnavailable('The managed voice reference changed during use.')
                    if (self.store.snapshot().sha256 != snapshot.sha256
                            or self.store._bindings().get(profile['id']) != binding):
                        raise EngineUnavailable('The managed voice authority changed during use.')
                    _cancel(content_cancelled)

            with verified_reader(review.path, expected_identity=review.identity):
                _cancel(cancelled)
                yield profile, row, binding, installed, identity
                _cancel(cancelled)
                if publish is None:
                    final_authority()
            if publish is not None:
                # The shared publisher invokes the same fence before its
                # writable flush and immediately before the atomic rename.
                # Keep the writer lock held through both observations.
                publish(final_authority)

    def voices(self, *, cancelled=lambda: False):
        result = []
        _cancel(cancelled)
        snapshot = self.store.snapshot()
        _cancel(cancelled)
        bindings = self.store._bindings()
        _cancel(cancelled)
        for profile in snapshot.profiles:
            _cancel(cancelled)
            if profile['state'] != 'prepared' or profile['id'] not in bindings:
                continue
            voice_id = f'{self.id}:{profile["id"]}:{profile["last_version"]}'
            try:
                with self._admitted(voice_id, cancelled) as (_, row, binding, voice, _):
                    candidate = replace(voice, id=voice_id, engine=self.id,
                        name=row['name'] + ' v' + str(row['version']) + ' — installed ' + voice.name,
                        languages=tuple(binding['languages']), revision=binding['record_sha256'])
                result.append(candidate)
            except InterruptedError:
                raise
            except (OSError, ValueError, RuntimeError):
                # Invalid profiles are never advertised as usable. Direct old
                # identifiers still run the same fresh admission and refuse.
                continue
        _cancel(cancelled)
        return tuple(result)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        with self._admitted(voice, cancelled) as (profile, row, binding, _, identity):
            return dict(installed_voice=identity, managed_profile=profile['id'],
                version=row['version'], reference_sha256=row['reference']['sha256'],
                review_sha256=binding['record_sha256'], mode='explicit-installed-voice-binding')

    def segment_limit(self, voice, *, cancelled=lambda: False):
        with self._admitted(voice, cancelled) as (_, _, binding, _, _):
            return self.registry.segment_limit(binding['voice_id'], cancelled=cancelled)

    def synthesize_admitted(self, text, output, *, resource_lease, **settings):
        return self.synthesize(text, output, resource_lease=resource_lease, **settings)

    def synthesize(self, text, output, *, voice, language='en', cancelled=lambda: False,
                   resource_lease=None, **settings):
        _cancel(cancelled)
        if type(language) is not str or len(language) > 64 or not language.isascii():
            raise ValueError('Use an explicit language code such as uk or en-US.')
        normalized = _languages([language], output=True)[0]
        from .engines import _output, _wave_info, synthesize_with_resources
        from .jobs import _replacement_identity, publish_noreplace
        from .media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, None)
        from ..native_file_metadata import stream_change_time
        from tempfile import TemporaryDirectory

        _cancel(cancelled)
        output = _output(output)
        parent = checked_directory(output.parent).stat()
        stage = TemporaryDirectory(prefix='.managed-voice-', dir=output.parent)
        retained = False
        primary = None
        try:
            ready = Path(stage.name) / 'speech.wav'
            output_identity = None
            output_digest = None
            output_change_time = None

            def publish(final_authority):
                def publication_cancelled():
                    # Stop observers can alter consent, reference or carrier
                    # after the admission context yielded the private PCM.
                    _cancel(cancelled)
                    final_authority()
                    # Check output last: carrier review may itself do work.
                    with verified_reader(ready, expected_identity=output_identity[:5]) as stream:
                        if (stream_change_time(stream) != output_change_time
                                or sha256_file(ready, expected_identity=output_identity[:5],
                                               cancelled=content_cancelled) != output_digest):
                            raise ValueError('Managed voice output changed after validation.')
                    _cancel(content_cancelled)
                    return False

                # Publish only the exact stage admitted by the PCM check,
                # not a replacement supplied during final voice review or Stop.
                if output_identity is None or output_digest is None:
                    raise RuntimeError('The managed voice output was not validated.')
                if not os.path.samestat(parent, checked_directory(output.parent).stat()):
                    raise RuntimeError('The selected voice output directory changed during synthesis.')
                publish_noreplace(ready, output, cancelled=publication_cancelled,
                    expected_stage_identity=output_identity,
                    expected_parent_identity=(parent.st_dev, parent.st_ino))

            with self._admitted(voice, cancelled, publish=publish) as (_, _, binding, _, _):
                _cancel(cancelled)
                if normalized not in binding['languages']:
                    raise ValueError('This profile has no reviewed binding for that language; no fallback was used.')
                synthesize_with_resources(self.registry, text, ready, resource_lease=resource_lease,
                    voice=binding['voice_id'], language=language, cancelled=cancelled, **settings)
                info = regular_file(ready)
                with verified_reader(ready, expected_identity=file_identity(info)) as stream:
                    output_change_time = stream_change_time(stream)
                    _wave_info(ready, cancelled=cancelled)
                    output_identity = _replacement_identity(info)
                    output_digest = sha256_file(ready, cancelled=cancelled,
                                                expected_identity=output_identity[:5])
            return output
        except AudioCleanupPending as exc:
            retained = True
            exc.cleanup_owner.add_quiescent_callback(stage.cleanup)
            raise
        except BaseException as exc:
            primary = exc
            raise
        finally:
            if not retained:
                try:
                    stage.cleanup()
                except Exception:
                    if primary is None:
                        raise
                    # Keep the original refusal or Stop even if private scratch
                    # could not be removed. Do not expose its path.
                    primary.add_note('Managed voice private scratch cleanup failed; local cleanup is still required.')
