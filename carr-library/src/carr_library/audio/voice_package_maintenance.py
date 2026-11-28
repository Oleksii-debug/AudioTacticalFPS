"""Consent-bound maintenance of the existing prepared Holos package owner.

The package API executes only in its already reviewed, separately installed
runtime. This service owns no embeddings and implements no cloning protocol.
Every mutation disables admission, retains a retry journal, and requires an
explicit complete manifest review/readmission. Protected transfers reuse CARR's
authenticated file envelope; an ordinary owner ZIP is never called protected.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
import hashlib
import json
import os
import re
from pathlib import Path
import stat
from tempfile import TemporaryDirectory

from .cleanup import AudioCleanupPending
from .jobs import (checked_directory, file_identity, regular_file, verified_reader,
                   publish_new, _sync_directory)
from .model_manifest import (LocalModelManifest, ModelManifestError, _local_inventory,
                             _read_json_snapshot, MAX_MODEL_FILES, MAX_MODEL_MANIFEST_BYTES,
                             digest_file, offline_environment)
from .voice_package_worker import OWNER_FILES, PROTOCOL, MAX_RESPONSE, MAX_PACKAGE
from .voice_runtime_guard import (runtime_lock, runtime_key, owner_snapshot, retain_managed_id,
                                  bind_pointer, package_identity, package_key, json_bytes, digest,
                                  reference_admitted)
from ..runtime_settings import EngineProfileStore
from ..ingest.writer_guard import exclusive_writer

MAX_TOTAL_BYTES = 64 * 1024**3
MAX_SOURCE_BYTES = MAX_PACKAGE + 16 * 1024**2
_RECEIPT_AUTHORITY = object()



class VoicePackageCommittedError(RuntimeError):
    """The exact result was committed before a later verification/cleanup error."""
    def __init__(self, message, result):
        super().__init__(message)
        self.result = result


class _CommittedOutcome:
    def __init__(self):
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        if error is None or self.result is None or isinstance(error, VoicePackageCommittedError):
            return False
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            error.result = self.result
            return False
        raise VoicePackageCommittedError(
            'The recorded voice-package change completed; a later verification or cleanup failed. '
            'Reload the current state before retrying.', self.result) from error


@dataclass(frozen=True)
class MutationReceipt:
    status: str
    action: str
    package: dict
    profile_id: str
    before_manifest_sha256: str
    runtime_root_sha256: str
    owner_state: str
    post_inventory_sha256: str
    reference_sha256: str
    _authority: object = field(default=None, repr=False, compare=False)
    _confirmed: bool = field(default=False, repr=False, compare=False)
    _certificate: str | None = field(default=None, repr=False, compare=False)

    def to_dict(self):
        return {name: deepcopy(getattr(self, name)) for name in self.__dataclass_fields__
                if not name.startswith('_')}


def is_confirmed_deactivation(receipt, package):
    return (type(receipt) is MutationReceipt and receipt._authority is _RECEIPT_AUTHORITY
            and receipt._confirmed is True and receipt._certificate == digest(receipt.to_dict())
            and receipt.status == 'WAITING_RUNTIME_REVIEW'
            and receipt.action in ('deactivate', 'delete')
            and receipt.owner_state == ('inactive' if receipt.action == 'deactivate' else 'deleted')
            and receipt.package == package_identity(package))


def _seal(receipt):
    return replace(receipt, _certificate=digest(receipt.to_dict()))


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Prepared voice maintenance cancelled.')


def _hash_file(path, *, cancelled=lambda: False, maximum=MAX_TOTAL_BYTES):
    info = regular_file(path)
    if info.st_nlink != 1 or info.st_size > maximum:
        raise ValueError('A local maintenance input is aliased or exceeds its byte budget.')
    result, count = hashlib.sha256(), 0
    with verified_reader(path, expected_identity=file_identity(info)) as stream:
        while True:
            _cancel(cancelled)
            block = stream.read(min(1024 * 1024, maximum - count + 1))
            if not block:
                break
            count += len(block)
            if count > maximum:
                raise ValueError('A local maintenance input exceeds its byte budget.')
            result.update(block)
    return result.hexdigest(), count


def _inventory(root, cancelled):
    files, total = {}, 0
    for path, info in _local_inventory(root, cancelled=cancelled):
        if stat.S_ISREG(info.st_mode):
            if len(files) >= MAX_MODEL_FILES + 1:
                raise ModelManifestError('The complete runtime inventory exceeds its file-count budget.')
            value, size = _hash_file(path, cancelled=cancelled, maximum=MAX_TOTAL_BYTES - total)
            total += size
            files[path.relative_to(root).as_posix()] = value
    return {'files': files, 'bytes': total, 'sha256': digest(files)}


@contextmanager
def _source(source, expected_sha256, passphrase, cancelled):
    """Retain original input and one bounded private plaintext archive."""
    path = Path(source)
    info = regular_file(path)
    if info.st_nlink != 1 or info.st_size > MAX_SOURCE_BYTES:
        raise ValueError('Choose one bounded ordinary local prepared package.')
    with verified_reader(path, expected_identity=file_identity(info)) as original:
        with TemporaryDirectory(prefix='carr-prepared-voice-') as temporary:
            private = Path(temporary) / 'source'
            hashed, count = hashlib.sha256(), 0
            with private.open('xb') as target:
                while True:
                    _cancel(cancelled)
                    block = original.read(min(1024 * 1024, MAX_SOURCE_BYTES - count + 1))
                    if not block:
                        break
                    count += len(block)
                    if count > MAX_SOURCE_BYTES:
                        raise ValueError('The prepared package exceeds its byte budget.')
                    hashed.update(block)
                    target.write(block)
                target.flush()
                os.fsync(target.fileno())
            source_sha = hashed.hexdigest()
            if expected_sha256 is not None and source_sha != expected_sha256:
                raise ValueError('The selected package changed after review.')
            if passphrase is None:
                yield private, source_sha, False
            else:
                from ..sync.crypto import decrypt_file
                plain = Path(temporary) / 'prepared.zip'
                def stopped():
                    if os.path.lexists(plain) and regular_file(plain).st_size > MAX_SOURCE_BYTES:
                        raise ValueError('The decrypted package exceeds its byte budget.')
                    return cancelled()
                def progress(completed, total):
                    if type(total) is not int or total > MAX_SOURCE_BYTES:
                        raise ValueError('The protected package exceeds its plaintext byte budget.')
                receipt = decrypt_file(private, plain, passphrase, cancelled=stopped, on_progress=progress)
                if receipt.encrypted or receipt.plaintext_size > MAX_SOURCE_BYTES:
                    raise ValueError('The protected package exceeds its plaintext byte budget.')
                _hash_file(plain, cancelled=cancelled, maximum=MAX_SOURCE_BYTES)
                yield plain, source_sha, True


def _owner_pins(engine):
    listed = dict(engine.manifest.files)
    for name, expected in OWNER_FILES.items():
        relative = (engine.runtime_root / name).relative_to(engine.manifest.root).as_posix()
        if listed.get(relative) != expected:
            raise ModelManifestError('This prepared package API requires the exact approved installed owner.')
        if _hash_file(engine.runtime_root / name, maximum=256 * 1024)[0] != expected:
            raise ModelManifestError('The installed package owner changed after review.')


def _call(engine, action, *, cancelled, **values):
    from .engines import _run
    _owner_pins(engine)
    request = {'schema': PROTOCOL, 'action': action, **values}
    raw_request = json_bytes(request)
    if len(raw_request) > 2 * 1024 * 1024:
        raise ValueError('The maintenance request exceeds its byte budget.')
    with ExitStack() as stack:
        # The same reviewed helper bytes and interpreter stay held until the
        # existing process-family owner has completed cleanup.
        for path in (engine.binary, *(engine.runtime_root / name for name in OWNER_FILES)):
            stack.enter_context(verified_reader(path, expected_identity=file_identity(regular_file(path))))
        raw = _run([engine.binary, '-I', '-B', '-u', Path(__file__).with_name('voice_package_worker.py'),
                    engine.runtime_root, engine.references], data=raw_request, cancelled=cancelled,
                   timeout=300, env=offline_environment(), cwd=engine.runtime_root)
        _owner_pins(engine)
    if not isinstance(raw, bytes) or len(raw) > MAX_RESPONSE:
        raise ValueError('The installed package owner exceeded its response budget.')
    def unique(items):
        result = {}
        for key, item in items:
            if key in result:
                raise ValueError('Duplicate package response field.')
            result[key] = item
        return result
    def invalid(_):
        raise ValueError('Nonfinite package response.')
    result = json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=invalid)
    fields = {'inspect': {'package', 'name', 'languages', 'styles'}, 'list': {'packages'},
              'export': {'package', 'archive_sha256', 'archive_bytes'}}
    expected = {'schema', 'action'} | fields.get(action, {'package'})
    if (type(result) is not dict or set(result) != expected
            or result['schema'] != PROTOCOL or result['action'] != action):
        raise ValueError('The installed package owner returned an unsupported result.')
    if action != 'list':
        package_identity(result['package'])
        if 'package' in values and result['package'] != values['package']:
            raise ValueError('The owner result belongs to another prepared package.')
    return result


def _journal(engine, state):
    value = state['maintenance']
    fields = {'schema', 'profile_id', 'library_root', 'library_identity', 'before_profile',
              'before_manifest', 'before_owner', 'package_id', 'proposal', 'published_manifests'}
    if (type(value) is not dict or set(value) != fields or value['schema'] != 1
            or type(value['schema']) is not int or type(value['before_manifest']) is not dict
            or set(value['before_manifest']) != {'path', 'sha256', 'document'}
            or type(value['before_owner']) is not dict
            or type(value['package_id']) is not str or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', value['package_id'])
            or type(value['profile_id']) is not str or not re.fullmatch('[0-9a-f]{32}', value['profile_id'])):
        raise ValueError('The retained maintenance journal is unsupported.')
    from ..runtime_settings import EngineProfile
    before_profile = EngineProfile.from_dict(value['before_profile'])
    if before_profile.id != value['profile_id'] or before_profile.engine != 'dordiai-voices':
        raise ValueError('The retained profile identity does not match its maintenance journal.')
    published = value['published_manifests']
    if type(published) is not dict or len(published) > 32:
        raise ValueError('The retained proposal history exceeds its bounded review budget.')
    for filename, proposal in published.items():
        if (type(proposal) is not dict or set(proposal) != {'sha256', 'profile_name'}
                or type(proposal['sha256']) is not str or not re.fullmatch('[0-9a-f]{64}', proposal['sha256'])
                or filename != 'carr-voice-' + proposal['sha256'] + '.json'):
            raise ValueError('Invalid retained versioned proposal identity.')
        EngineProfile.from_dict({**asdict(before_profile), 'name': proposal['profile_name'],
            'manifest_path': str(engine.manifest.root / filename), 'manifest_sha256': proposal['sha256']})
    original = value['before_manifest']
    if (original['path'] != before_profile.manifest_path or original['sha256'] != before_profile.manifest_sha256):
        raise ValueError('The retained baseline does not match the exact original profile.')
    if Path(original['path']).parent != engine.manifest.root:
        raise ValueError('The original manifest belongs to another installation.')
    document, actual = _read_json_snapshot(original['path'], max_bytes=MAX_MODEL_MANIFEST_BYTES)
    if actual != original['sha256'] or document != original['document']:
        raise ValueError('The original accepted manifest changed during maintenance.')
    return value


def _pending_inventory(engine, state, cancelled):
    journal = _journal(engine, state)
    original = journal['before_manifest']
    files = dict(original['document']['files'])
    files[Path(original['path']).name] = original['sha256']
    prefix = (engine.references / 'packages').relative_to(engine.manifest.root).as_posix() + '/'
    package_prefix = prefix + journal['package_id'] + '/'
    mutable = {prefix + name for name in ('voice-packages.json', '.voice-packages.lock', '.carr-managed-voices.json')}
    current = _inventory(engine.manifest.root, cancelled)
    proposal = journal['proposal']
    proposed_path = None
    if proposal is not None:
        if type(proposal) is not dict or set(proposal) != {'filename', 'manifest_sha256', 'inventory_sha256'}:
            raise ValueError('Invalid pending manifest proposal.')
        proposed_path = proposal['filename']
        if proposed_path != 'carr-voice-' + proposal['manifest_sha256'] + '.json':
            raise ValueError('Invalid versioned manifest proposal name.')
        if proposed_path in current['files'] and current['files'][proposed_path] != proposal['manifest_sha256']:
            raise ValueError('The pending reviewed manifest changed.')
    for filename, published in journal['published_manifests'].items():
        if filename in current['files'] and current['files'][filename] != published['sha256']:
            raise ValueError('A retained versioned manifest proposal changed.')
    def change_allowed(name):
        return (name in mutable or name.startswith(package_prefix)
                or name in journal['published_manifests'])
    for name in set(files) | set(current['files']):
        if not change_allowed(name) and files.get(name) != current['files'].get(name):
            raise ModelManifestError('A non-package runtime asset changed; this maintenance cannot resume.')
    observed = owner_snapshot(engine, state)
    before = journal['before_owner']
    for collection in ('active', 'inactive'):
        old = {key: value for key, value in before[collection].items() if key != journal['package_id']}
        now = {key: value for key, value in observed[collection].items() if key != journal['package_id']}
        if old != now:
            raise ValueError('An unrelated package changed during this maintenance.')
    return current


class VoicePackageService:
    def __init__(self, library_root):
        self.store = EngineProfileStore(library_root)
        self.root = self.store.library_root
        self.root_identity = list(self.store._root_identity)

    def _selected(self, profile_id):
        from .engines import DordiaiVoicesEngine
        profile = self.store.snapshot().profile(profile_id)
        if profile.engine != 'dordiai-voices':
            raise ValueError('Prepared Holos packages require the selected Dordiai runtime.')
        manifest = LocalModelManifest.load(profile.manifest_path, engine=profile.engine,
                                           expected_sha256=profile.manifest_sha256)
        engine = DordiaiVoicesEngine(manifest.path)
        if engine.manifest.manifest_sha256 != manifest.manifest_sha256:
            raise ValueError('The selected runtime manifest changed.')
        return profile, engine

    def _verify(self, profile, engine, lease, state, cancelled):
        self.store._root()
        if self.store.snapshot().profile(profile.id) != profile:
            raise ValueError('The selected local profile changed; select it again.')
        if lease.directory.is_relative_to(self.root) or self.root.is_relative_to(lease.directory):
            raise ValueError('Machine admission must be outside portable library state.')
        if state['phase'] == 'PENDING':
            journal = _journal(engine, state)
            if (journal['profile_id'] != profile.id or journal['library_root'] != str(self.root)
                    or journal['library_identity'] != self.root_identity):
                raise RuntimeError('Another explicit local maintenance owns this runtime.')
            from ..runtime_settings import EngineProfile
            original_profile = EngineProfile.from_dict(journal['before_profile'])
            accepted = profile == replace(original_profile, enabled=False)
            for filename, published in journal['published_manifests'].items():
                expected = replace(original_profile, name=published['profile_name'],
                    manifest_path=str(engine.manifest.root / filename),
                    manifest_sha256=published['sha256'], enabled=profile.enabled)
                if profile == expected and os.path.lexists(engine.manifest.root / filename):
                    accepted = True
            if not accepted:
                raise ValueError('The selected pending profile is neither its disabled original nor an exact published proposal.')
            current = _pending_inventory(engine, state, cancelled)
        else:
            if state['phase'] == 'READY' and state['admitted_manifest_sha256'] != engine.manifest.manifest_sha256:
                raise ModelManifestError('Select the current explicitly admitted runtime manifest.')
            self.store.inspect(profile.manifest_path, expected_sha256=profile.manifest_sha256,
                               engine='dordiai-voices', cancelled=cancelled)
            current = _inventory(engine.manifest.root, cancelled)
        _owner_pins(engine)
        return current

    def inspect(self, profile_id, source, *, passphrase=None, expected_source_sha256=None,
                cancelled=lambda: False):
        profile, engine = self._selected(profile_id)
        if Path(source).absolute().is_relative_to(engine.manifest.root):
            raise ValueError('Choose a package transfer outside the admitted runtime.')
        with _source(source, expected_source_sha256, passphrase, cancelled) as (path, source_sha, protected):
            with runtime_lock(engine) as lease:
                state = lease.read()
                self._verify(profile, engine, lease, state, cancelled)
                result = _call(engine, 'inspect', source=str(path), cancelled=cancelled)
                self._verify(profile, engine, lease, state, cancelled)
                return {'status': 'PREPARED_PACKAGE_INSPECTED',
                        **{key: result[key] for key in ('package', 'name', 'languages', 'styles')},
                        'source_sha256': source_sha, 'protected': protected}

    def list(self, profile_id, *, cancelled=lambda: False):
        profile, engine = self._selected(profile_id)
        with runtime_lock(engine) as lease:
            state = lease.read()
            self._verify(profile, engine, lease, state, cancelled)
            result = _call(engine, 'list', cancelled=cancelled)
            if type(result['packages']) is not list or len(result['packages']) > 4096:
                raise ValueError('The owner package list exceeds its budget.')
            rows = []
            for row in result['packages']:
                if (type(row) is not dict
                        or set(row) != {'id', 'version', 'name', 'state', 'active', 'versions'}
                        or type(row['active']) is not bool or type(row['versions']) is not list):
                    raise ValueError('Invalid administrative package metadata.')
                versions = list(row['versions'])
                # A failed owner deletion may leave only its inactive index.
                # Retained host pointers supply cleanup identity, never assets.
                if not any(item.get('version') == row['version'] for item in versions):
                    versions.extend(pointer['package'] for pointer in state['bindings'].values()
                                    if pointer['package']['id'] == row['id']
                                    and pointer['package']['version'] == row['version'])
                for package in versions:
                    if package.get('engine') != 'holos':
                        rows.append({'package': dict(package), 'name': row['name'],
                                     'state': 'UNSUPPORTED_ENGINE', 'locally_bound': False})
                        continue
                    package = package_identity(package)
                    rows.append({'package': package, 'name': row['name'],
                                 'state': row['state'] if package['version'] == row['version'] else 'stored-version',
                                 'locally_bound': package_key(package) in state['bindings']})
            self._verify(profile, engine, lease, state, cancelled)
            return {'status': 'MAINTENANCE_PENDING' if state['phase'] == 'PENDING' else 'PACKAGES_INSPECTED',
                    'runtime_root_sha256': lease.key,
                    'runtime_manifest_sha256': engine.manifest.manifest_sha256,
                    'packages': rows, 'maintenance': state['phase'] == 'PENDING'}

    def _begin(self, profile, engine, lease, state, token, package, cancelled):
        self._verify(profile, engine, lease, state, cancelled)
        token.assert_active(token.action, package)
        if state['phase'] == 'PENDING':
            if _journal(engine, state)['package_id'] != package['id']:
                raise RuntimeError('Finish or explicitly review the retained package maintenance first.')
            if profile.enabled:
                self.store.set_enabled(profile.id, False, cancelled=cancelled)
                profile = self.store.snapshot().profile(profile.id)
            return profile, state
        original, actual = _read_json_snapshot(engine.manifest.path, max_bytes=MAX_MODEL_MANIFEST_BYTES)
        if actual != profile.manifest_sha256:
            raise ValueError('The reviewed runtime manifest changed.')
        before_owner = owner_snapshot(engine, state)
        self.store.set_enabled(profile.id, False, cancelled=cancelled)
        disabled = self.store.snapshot().profile(profile.id)
        if disabled != replace(profile, enabled=False):
            raise ValueError('The local profile changed while maintenance was admitted.')
        value = deepcopy(state)
        value['phase'] = 'PENDING'
        value['maintenance'] = {'schema': 1, 'profile_id': profile.id,
            'library_root': str(self.root), 'library_identity': self.root_identity,
            'before_profile': asdict(profile),
            'before_manifest': {'path': str(engine.manifest.path), 'sha256': actual, 'document': original},
            'before_owner': before_owner, 'package_id': package['id'], 'proposal': None, 'published_manifests': {}}
        return disabled, lease.save(state, value)

    def _mutate(self, action, profile_id, reference_id, *, expected_reference_sha256,
                package, cancelled, source=None):
        with _CommittedOutcome() as outcome:
            from .voice_references import VoiceReferenceService
            package = package_identity(package)
            profile, engine = self._selected(profile_id)
            service = VoiceReferenceService(self.root, expected_root_identity=self.root_identity)
            with service.authorization(reference_id, action, expected_sha256=expected_reference_sha256,
                                       package=package, writing=True, cancelled=cancelled) as token:
                with runtime_lock(engine) as lease:
                    state = lease.read()
                    self._verify(profile, engine, lease, state, cancelled)
                    for pointer in state['bindings'].values():
                        if (pointer['package']['id'] == package['id']
                                and (pointer['library_root'], pointer['library_root_identity'], pointer['reference_id'])
                                != (str(token.root), list(token.root_identity), token.reference_id)):
                            raise PermissionError('This runtime package ID already belongs to another consent reference.')
                    if action == 'install':
                        inspected = _call(engine, 'inspect', source=str(source), cancelled=token.stopped)
                        if inspected['package'] != package:
                            raise ValueError('The actual package differs from the selected review.')
                    if action in ('deactivate', 'delete'):
                        binding = token.record['package_binding']
                        if binding is None or binding['runtime_root_sha256'] != lease.key:
                            raise PermissionError('Cleanup belongs to a different locally bound runtime.')
                    profile, state = self._begin(profile, engine, lease, state, token, package, cancelled)
                    # The host association is NOT runtime admission. It precedes the
                    # owner mutation so a crash cannot produce an unmanaged profile.
                    if action in ('install', 'activate'):
                        token.bind_package(package=package, profile_id=profile.id,
                                           runtime_manifest_sha256=engine.manifest.manifest_sha256,
                                           runtime_root_sha256=lease.key)
                    state = retain_managed_id(engine, lease, state, package['id'])
                    state = bind_pointer(engine, lease, state, token, package)
                    values = {'package': package}
                    if action == 'install':
                        values['source'] = str(source)
                    failure = False
                    try:
                        token.assert_active(action, package)
                        before_call = owner_snapshot(engine, state)
                        already_deleted = (action == 'delete' and package_key(package) in state['bindings']
                            and package['id'] not in before_call['active']
                            and package['id'] not in before_call['inactive']
                            and not os.path.lexists(engine.references / 'packages' / package['id']))
                        if already_deleted:
                            # Recovery after the owner removed its index but the
                            # response/host receipt was interrupted. Ask the actual
                            # owner for its current list, then verify absence again.
                            reply = _call(engine, 'list', cancelled=token.stopped)
                            if any(row['id'] == package['id'] for row in reply['packages']):
                                raise ValueError('The deleted package is still owned by the runtime.')
                        else:
                            _call(engine, action, cancelled=token.stopped, **values)
                    except (AudioCleanupPending, InterruptedError, KeyboardInterrupt, SystemExit):
                        raise
                    except Exception:
                        # No rollback assertion: the real owner may have durably
                        # deactivated or partially deleted the selected ID.
                        failure = True
                    current = self._verify(profile, engine, lease, state, cancelled)
                    observed = owner_snapshot(engine, state)
                    if action in ('install', 'activate'):
                        confirmed = (observed['active'].get(package['id']) == package['version']
                                     and observed['packages'].get(package['id']) == package)
                        owner_state = 'active' if confirmed else 'unconfirmed'
                    elif action == 'deactivate':
                        confirmed = (package['id'] not in observed['active']
                                     and observed['inactive'].get(package['id']) == package['version'])
                        owner_state = 'inactive' if confirmed else 'unconfirmed'
                    else:
                        confirmed = (package['id'] not in observed['active']
                                     and package['id'] not in observed['inactive']
                                     and not os.path.lexists(engine.references / 'packages' / package['id']))
                        owner_state = 'deleted' if confirmed else 'unconfirmed'
                    # A successful public response AND observed state are required.
                    confirmed = confirmed and not failure
                    receipt = _seal(MutationReceipt(
                        'WAITING_RUNTIME_REVIEW' if confirmed else 'INCOMPLETE_RETAINED',
                        action, deepcopy(package), profile.id,
                        state['maintenance']['before_manifest']['sha256'], lease.key, owner_state,
                        current['sha256'], token.document_sha256, _RECEIPT_AUTHORITY, confirmed))
                    if confirmed:
                        outcome.result = receipt
                    if confirmed and action in ('deactivate', 'delete') and token.record['state'] == 'revocation_pending':
                        token.complete_revocation(package=package, receipt=receipt)
                        state = bind_pointer(engine, lease, state, token, package)
                        receipt = _seal(replace(receipt, reference_sha256=token.document_sha256))
                        outcome.result = receipt
                    return receipt

    def install(self, profile_id, reference_id, *, expected_reference_sha256, source,
                expected_source_sha256, package, passphrase=None, cancelled=lambda: False):
        with _CommittedOutcome() as outcome:
            if type(expected_source_sha256) is not str or not re.fullmatch('[0-9a-f]{64}', expected_source_sha256):
                raise ValueError('Installation requires the exact previously inspected source digest.')
            _profile, selected_engine = self._selected(profile_id)
            if Path(source).absolute().is_relative_to(selected_engine.manifest.root):
                raise ValueError('Choose a package transfer outside the admitted runtime.')
            with _source(source, expected_source_sha256, passphrase, cancelled) as (path, _, _protected):
                result = self._mutate('install', profile_id, reference_id,
                    expected_reference_sha256=expected_reference_sha256, package=package,
                    source=path, cancelled=cancelled)
                if result._confirmed:
                    outcome.result = result
                return result

    def activate(self, profile_id, reference_id, *, expected_reference_sha256, package, cancelled=lambda: False):
        return self._mutate('activate', profile_id, reference_id,
            expected_reference_sha256=expected_reference_sha256, package=package, cancelled=cancelled)

    def deactivate(self, profile_id, reference_id, *, expected_reference_sha256, package, cancelled=lambda: False):
        return self._mutate('deactivate', profile_id, reference_id,
            expected_reference_sha256=expected_reference_sha256, package=package, cancelled=cancelled)

    def delete(self, profile_id, reference_id, *, expected_reference_sha256, package, cancelled=lambda: False):
        return self._mutate('delete', profile_id, reference_id,
            expected_reference_sha256=expected_reference_sha256, package=package, cancelled=cancelled)

    def export(self, profile_id, reference_id, *, expected_reference_sha256, package,
               destination, passphrase, cancelled=lambda: False):
        with _CommittedOutcome() as outcome:
            from .voice_references import VoiceReferenceService
            from ..sync.crypto import encrypt_file
            package = package_identity(package)
            profile, engine = self._selected(profile_id)
            target = Path(destination).absolute()
            if (target.is_relative_to(engine.manifest.root) or target.is_relative_to(self.root / 'state')):
                raise ValueError('Export outside the runtime and managed library state.')
            with VoiceReferenceService(self.root).authorization(reference_id, 'export',
                    expected_sha256=expected_reference_sha256, package=package, cancelled=cancelled) as token:
                with runtime_lock(engine) as lease:
                    state = lease.read()
                    self._verify(profile, engine, lease, state, cancelled)
                    pointer = state['bindings'].get(package_key(package))
                    if (pointer is None or pointer['document_sha256'] != token.document_sha256
                            or pointer['reference_id'] != token.reference_id
                            or pointer['library_root'] != str(token.root)
                            or pointer['library_root_identity'] != list(token.root_identity)
                            or token.record['package_binding']['runtime_root_sha256'] != lease.key
                            or not reference_admitted(token)):
                        raise PermissionError('Export requires this exact current local consent admission.')
                    with TemporaryDirectory(prefix='carr-voice-export-') as temporary:
                        archive = Path(temporary) / 'prepared.zip'
                        result = _call(engine, 'export', package=package, output=str(archive), cancelled=token.stopped)
                        actual, size = _hash_file(archive, cancelled=cancelled, maximum=MAX_SOURCE_BYTES)
                        if actual != result['archive_sha256'] or size != result['archive_bytes']:
                            raise ValueError('The actual prepared archive differs from its owner receipt.')
                        token.assert_active('export', package)
                        protected = encrypt_file(archive, destination, passphrase, cancelled=token.stopped)
                        result = {'status': 'PROTECTED_PACKAGE_EXPORTED', 'package': package,
                                  'path': str(protected.path), 'sha256': protected.sha256,
                                  'size': protected.size, 'plaintext_size': protected.plaintext_size,
                                  'protected': protected.encrypted, 'format_version': protected.format_version}
                        outcome.result = result
                        self._verify(profile, engine, lease, state, cancelled)
                        return result

    def _proposal(self, profile, engine, lease, state, cancelled):
        current = self._verify(profile, engine, lease, state, cancelled)
        if state['phase'] != 'PENDING':
            raise ValueError('No retained package maintenance requires readmission.')
        journal = _journal(engine, state)
        files = dict(current['files'])
        previous = journal['proposal']
        if previous is not None:
            without_previous = {key: value for key, value in files.items() if key != previous['filename']}
            if digest(without_previous) == previous['inventory_sha256']:
                files = without_previous
        if len(files) > MAX_MODEL_FILES:
            raise ValueError('The versioned complete manifest exceeds its existing file-count budget.')
        document = deepcopy(journal['before_manifest']['document'])
        document['files'] = files
        raw = json_bytes(document)
        if len(raw) > MAX_MODEL_MANIFEST_BYTES:
            raise ValueError('The proposed complete manifest exceeds its existing byte budget.')
        proposed_sha = hashlib.sha256(raw).hexdigest()
        filename = 'carr-voice-' + proposed_sha + '.json'
        if filename in files:
            raise ValueError('The proposed manifest collides with an existing inventoried file.')
        return {'status': 'RUNTIME_REVIEW_REQUIRED', 'profile_id': profile.id,
                'runtime_root_sha256': lease.key, 'before_manifest_sha256': journal['before_manifest']['sha256'],
                'proposed_manifest_sha256': proposed_sha, 'inventory_sha256': digest(files),
                'proposed_manifest': document, 'proposed_manifest_name': filename,
                'files': len(files), 'bytes': current['bytes']}

    def review(self, profile_id, *, cancelled=lambda: False):
        profile, engine = self._selected(profile_id)
        with runtime_lock(engine) as lease:
            state = lease.read()
            return self._proposal(profile, engine, lease, state, cancelled)

    def readmit(self, profile_id, *, expected_inventory_sha256, expected_manifest_sha256,
                name, cancelled=lambda: False):
        with _CommittedOutcome() as outcome:
            from .voice_references import authorize_reference_group
            from ..runtime_settings import _label
            name = _label(name)
            profile, engine = self._selected(profile_id)
            # The ordinary writer precedes consent and runtime locks. No package
            # mutation or inference occurs during this explicit manifest approval.
            with exclusive_writer(self.root, timeout=0):
                with runtime_lock(engine) as lease:
                    state = lease.read()
                    self._proposal(profile, engine, lease, state, cancelled)
                    observed = owner_snapshot(engine, state)
                    snapshot = (state, observed)
                groups = {}
                for package in observed['packages'].values():
                    if package['engine'] != 'holos':
                        # Preserve unrelated prepared engines as inert inventory;
                        # this CARR route never exposes them through Holos.
                        continue
                    pointer = state['bindings'].get(package_key(package))
                    if pointer is None:
                        raise PermissionError('Every active managed package requires an explicit local consent binding.')
                    group = groups.setdefault(pointer['library_root'], {'identity': pointer['library_root_identity'], 'requests': []})
                    if group['identity'] != pointer['library_root_identity']:
                        raise ValueError('Conflicting consent library identities.')
                    group['requests'].append({'reference_id': pointer['reference_id'], 'action': 'synthesize',
                        'expected_sha256': pointer['document_sha256'], 'package': package})
                with ExitStack() as stack:
                    tokens = []
                    for root in sorted(groups, key=os.path.normcase):
                        group = groups[root]
                        result = stack.enter_context(authorize_reference_group(root, group['requests'],
                            expected_root_identity=group['identity'], cancelled=cancelled))
                        if result['denied']:
                            raise PermissionError('An active prepared package no longer has current consent.')
                        for token in result['authorizations']:
                            if (token.record['package_binding']['runtime_root_sha256'] != runtime_key(engine.runtime_root)
                                    or not reference_admitted(token)):
                                raise PermissionError('The package requires a new explicit local consent admission.')
                            tokens.append(token)
                    lease = stack.enter_context(runtime_lock(engine))
                    state = lease.read()
                    if (state, owner_snapshot(engine, state)) != snapshot:
                        raise RuntimeError('The runtime changed while readmission was reviewed.')
                    proposal = self._proposal(profile, engine, lease, state, cancelled)
                    if (proposal['inventory_sha256'] != expected_inventory_sha256
                            or proposal['proposed_manifest_sha256'] != expected_manifest_sha256):
                        raise ValueError('The complete runtime proposal changed; review its current exact inventory.')
                    for token in tokens:
                        token.verify_current()
                    value = deepcopy(state)
                    value['maintenance']['published_manifests'][proposal['proposed_manifest_name']] = {
                        'sha256': expected_manifest_sha256, 'profile_name': name}
                    if len(value['maintenance']['published_manifests']) > 32:
                        raise ValueError('The retained proposal history is full; explicit maintenance review is required.')
                    value['maintenance']['proposal'] = {'filename': proposal['proposed_manifest_name'],
                        'manifest_sha256': expected_manifest_sha256, 'inventory_sha256': expected_inventory_sha256}
                    state = lease.save(state, value)
                    destination = engine.manifest.root / proposal['proposed_manifest_name']
                    raw = json_bytes(proposal['proposed_manifest'])
                    if os.path.lexists(destination):
                        if _hash_file(destination, maximum=MAX_MODEL_MANIFEST_BYTES)[0] != expected_manifest_sha256:
                            raise ValueError('The retained proposal path contains other bytes.')
                    else:
                        with TemporaryDirectory(prefix='carr-voice-manifest-') as temporary:
                            source = Path(temporary) / 'manifest.json'
                            with source.open('xb') as stream:
                                stream.write(raw)
                                stream.flush()
                                os.fsync(stream.fileno())
                            publish_new(source, destination, cancelled=cancelled,
                                        expected_identity=file_identity(regular_file(source)))
                    # Full verification occurs at the real existing manifest owner.
                    reviewed = self.store.inspect(destination, expected_sha256=expected_manifest_sha256,
                                                  engine='dordiai-voices', cancelled=cancelled)
                    if self._proposal(profile, engine, lease, state, cancelled)['inventory_sha256'] != expected_inventory_sha256:
                        raise ValueError('The inventory changed during reviewed manifest publication.')
                    for token in tokens:
                        token.verify_current()
                    current_profile = self.store.snapshot().profile(profile_id)
                    if current_profile != profile:
                        raise ValueError('The local profile changed during readmission; review it again.')
                    if current_profile.manifest_sha256 == expected_manifest_sha256 and current_profile.manifest_path == str(destination):
                        if not current_profile.enabled:
                            self.store.set_enabled(profile_id, True, cancelled=cancelled)
                        admitted = self.store.snapshot().profile(profile_id)
                    else:
                        admitted = self.store.replace_reviewed_manifest(profile_id, destination,
                            expected_profile=current_profile, expected_sha256=expected_manifest_sha256,
                            name=name, cancelled=cancelled)
                    if admitted.id != profile_id or reviewed.manifest.manifest_sha256 != expected_manifest_sha256:
                        raise ValueError('Readmission did not retain the selected profile identity.')
                    value = deepcopy(state)
                    value.update(phase='READY', admitted_manifest_sha256=expected_manifest_sha256, maintenance=None)
                    result = {'status': 'RUNTIME_READMITTED', 'profile_id': admitted.id,
                              'runtime_root_sha256': lease.key, 'runtime_manifest_sha256': expected_manifest_sha256,
                              'inventory_sha256': expected_inventory_sha256,
                              'manifest_path': str(destination), 'enabled': admitted.enabled,
                              'acoustic_quality': 'NOT_QUALIFIED', 'reference_to_holos': 'WAITING_INPUT'}
                    try:
                        lease.save(state, value)
                    except BaseException:
                        expected = deepcopy(value)
                        expected['generation'] = state['generation'] + 1
                        try:
                            if lease.read() == expected and self.store.snapshot().profile(profile_id) == admitted:
                                outcome.result = result
                        except BaseException:
                            # Unknown readback cannot establish a commit. Keep
                            # the original failure/signal observable.
                            pass
                        raise
                    outcome.result = result
                    return result
