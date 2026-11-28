"""Shared local admission for CARR-managed prepared voice packages.

The installed owner remains the only package catalogue/store. This file holds
only local consent pointers, maintenance state and managed-ID tombstones. The
same guard covers registered and explicit-manifest Dordiai callers. It does not
control another program, an external NVDA process or an already exported copy.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import threading

from .cleanup import retained_state_lock
from .jobs import atomic_json, checked_directory, regular_file
from .model_manifest import ModelManifestError, _read_json_snapshot

MAX_STATE_BYTES = 20 * 1024 * 1024
MAX_PACKAGES = 4096
MAX_OWNER_MANIFEST = 2 * 1024 * 1024
PACKAGE_ID = re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?\Z')
SHA256 = re.compile(r'[0-9a-f]{64}\Z')
_LOCAL = threading.local()
_STATE_FIELDS = {'schema', 'runtime_root', 'runtime_identity', 'generation', 'phase',
                 'admitted_manifest_sha256', 'known_ids', 'bindings', 'maintenance'}


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + '\n').encode('utf-8')


def digest(value):
    return hashlib.sha256(json_bytes(value)).hexdigest()


def _sha(value):
    if type(value) is not str or not SHA256.fullmatch(value):
        raise ValueError('An exact SHA-256 identity is required.')
    return value


def package_identity(value):
    if (type(value) is not dict or set(value) != {'engine', 'id', 'version', 'manifest_sha256'}
            or value['engine'] != 'holos'
            or type(value['id']) is not str or not PACKAGE_ID.fullmatch(value['id'])
            or type(value['version']) is not str or len(value['version']) > 128
            or not VERSION.fullmatch(value['version'])):
        raise ValueError('Choose one exact prepared Holos package identity.')
    _sha(value['manifest_sha256'])
    return dict(value)


def package_key(package):
    return digest(package_identity(package))


def _directory_identity(path):
    info = checked_directory(path).stat()
    return [info.st_dev, info.st_ino]


def runtime_key(root):
    root = checked_directory(root)
    return hashlib.sha256(os.path.normcase(str(root)).encode('utf-8')).hexdigest()


def _state_home():
    # A local per-user boundary, not portable library state or runtime content.
    # No environment variable can choose a separate package catalogue.
    home = checked_directory(Path.home())
    base = home / '.carr-library' / 'runtime-ownership'
    checked_directory(base, create=True)
    if os.name == 'posix':
        info = base.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError('Runtime ownership state must be private to this local user.')
        os.chmod(base, 0o700)
    return base



def _reference_location(root, root_identity, reference_id):
    root = checked_directory(root)
    if list(root_identity) != _directory_identity(root):
        raise ValueError('The consent library directory changed.')
    if type(reference_id) is not str or not re.fullmatch('[0-9a-f]{32}', reference_id):
        raise ValueError('Invalid consent reference identity.')
    identity = {'library_root': os.path.normcase(str(root)), 'library_root_identity': list(root_identity),
                'reference_id': reference_id}
    base = _state_home()
    if base.is_relative_to(root) or root.is_relative_to(base):
        raise ValueError('Local admission epochs must remain outside portable library state.')
    return checked_directory(base / 'references' / digest(identity), create=True), identity


def _epoch(directory, identity):
    path = directory / 'admission.json'
    if not os.path.lexists(path):
        return None
    if regular_file(path).st_nlink != 1:
        raise ValueError('A local admission epoch cannot be aliased.')
    value, _ = _read_json_snapshot(path, max_bytes=16384)
    if (type(value) is not dict or set(value) != {'schema', 'identity', 'generation', 'document_sha256'}
            or type(value['schema']) is not int or value['schema'] != 1 or value['identity'] != identity
            or type(value['generation']) is not int or value['generation'] < 1):
        raise ValueError('Invalid local reference admission epoch.')
    if value['document_sha256'] is not None:
        _sha(value['document_sha256'])
    return value


def _publish_epoch(root, root_identity, reference_id, document_sha256):
    directory, identity = _reference_location(root, root_identity, reference_id)
    with retained_state_lock(directory, 'reference-admission'):
        previous = _epoch(directory, identity)
        value = {'schema': 1, 'identity': identity,
                 'generation': 1 if previous is None else previous['generation'] + 1,
                 'document_sha256': None if document_sha256 is None else _sha(document_sha256)}
        atomic_json(directory / 'admission.json', value)
        if _epoch(directory, identity) != value:
            raise RuntimeError('Local reference admission publication could not be verified.')


def invalidate_reference_admission(root, root_identity, reference_id):
    """Deny a previously bound reference before changing its durable consent.

    This acquires no runtime lock. A later explicit held writing authorization
    alone may publish a new SHA, so replaying old portable JSON cannot restore
    a locally invalidated grant.
    """
    _publish_epoch(root, root_identity, reference_id, None)


def reference_admitted(token):
    directory, identity = _reference_location(token.root, token.root_identity, token.reference_id)
    value = _epoch(directory, identity)
    return value is not None and value['document_sha256'] == token.document_sha256


def _bind_reference_epoch(token):
    if token.action in ('bind', 'install', 'activate'):
        token.assert_active(token.action, token.package)
        _publish_epoch(token.root, token.root_identity, token.reference_id, token.document_sha256)
    else:
        invalidate_reference_admission(token.root, token.root_identity, token.reference_id)


def _pointer(value):
    expected = {'package', 'library_root', 'library_root_identity', 'reference_id', 'document_sha256'}
    if type(value) is not dict or set(value) != expected:
        raise ValueError('Invalid local voice consent pointer.')
    package_identity(value['package'])
    root = value['library_root']
    if (type(root) is not str or not root or len(root) > 4096 or not Path(root).is_absolute()
            or root.startswith(('\\\\', '//')) or '\x00' in root):
        raise ValueError('A consent pointer must select an explicit local library.')
    identity = value['library_root_identity']
    if (type(identity) is not list or len(identity) != 2
            or any(type(item) is not int or item < 0 for item in identity)):
        raise ValueError('Invalid consent library identity.')
    if type(value['reference_id']) is not str or not re.fullmatch('[0-9a-f]{32}', value['reference_id']):
        raise ValueError('Invalid consent reference identity.')
    _sha(value['document_sha256'])
    return value


def _state(value, root):
    if (type(value) is not dict or set(value) != _STATE_FIELDS or type(value['schema']) is not int
            or value['schema'] != 1 or value['runtime_root'] != str(root)
            or value['runtime_identity'] != _directory_identity(root)
            or type(value['generation']) is not int or value['generation'] < 0
            or value['phase'] not in ('NEW', 'READY', 'PENDING')
            or type(value['known_ids']) is not list or len(value['known_ids']) > MAX_PACKAGES
            or type(value['bindings']) is not dict or len(value['bindings']) > MAX_PACKAGES):
        raise ValueError('The local runtime ownership state is invalid or belongs to another installation.')
    if any(type(name) is not str or not PACKAGE_ID.fullmatch(name) for name in value['known_ids']):
        raise ValueError('Invalid managed voice tombstone.')
    if value['known_ids'] != sorted(set(value['known_ids'])):
        raise ValueError('Managed voice tombstones must be unique and ordered.')
    if value['admitted_manifest_sha256'] is not None:
        _sha(value['admitted_manifest_sha256'])
    if value['phase'] == 'NEW' and (value['bindings'] or value['known_ids'] or value['admitted_manifest_sha256'] is not None):
        raise ValueError('Uninitialized runtime state cannot carry admission authority.')
    if value['phase'] == 'READY' and value['admitted_manifest_sha256'] is None:
        raise ValueError('A ready runtime requires its exact reviewed manifest.')
    if (value['phase'] == 'PENDING') != (type(value['maintenance']) is dict):
        raise ValueError('Pending maintenance requires retained ownership metadata.')
    if value['phase'] != 'PENDING' and value['maintenance'] is not None:
        raise ValueError('Unexpected maintenance metadata.')
    owners = {}
    for key, pointer in value['bindings'].items():
        _pointer(pointer)
        if key != package_key(pointer['package']) or pointer['package']['id'] not in value['known_ids']:
            raise ValueError('The consent pointer does not match the managed package.')
        owner = (pointer['library_root'], tuple(pointer['library_root_identity']), pointer['reference_id'])
        previous = owners.setdefault(pointer['package']['id'], owner)
        if previous != owner:
            raise ValueError('One installed package ID cannot belong to different consent references.')
    return value


class RuntimeLease:
    """Only runtime_lock creates a live native lock scope."""
    def __init__(self, root, directory):
        self.root, self.directory = root, directory
        self.root_identity = _directory_identity(root)
        self.key = runtime_key(root)
        self.path = directory / 'state.json'
        self.active = True

    def check(self):
        if not self.active or _directory_identity(self.root) != self.root_identity:
            raise RuntimeError('The retained runtime directory changed.')
        checked_directory(self.directory)

    def read(self):
        self.check()
        if not os.path.lexists(self.path):
            return {'schema': 1, 'runtime_root': str(self.root), 'runtime_identity': self.root_identity,
                    'generation': 0, 'phase': 'NEW', 'admitted_manifest_sha256': None,
                    'known_ids': [], 'bindings': {}, 'maintenance': None}
        if regular_file(self.path).st_nlink != 1:
            raise ValueError('Runtime ownership state cannot have a hard-link alias.')
        value, _ = _read_json_snapshot(self.path, max_bytes=MAX_STATE_BYTES)
        return _state(value, self.root)

    def save(self, previous, value):
        self.check()
        if self.read() != previous:
            raise RuntimeError('Runtime maintenance changed; review the current state.')
        result = deepcopy(value)
        result['generation'] = previous['generation'] + 1
        _state(result, self.root)
        if len(json_bytes(result)) > MAX_STATE_BYTES:
            raise ValueError('The retained runtime state exceeds its byte budget.')
        atomic_json(self.path, result)
        if self.read() != result:
            raise RuntimeError('Runtime state publication could not be verified.')
        return result


@contextmanager
def runtime_lock(engine):
    root = checked_directory(engine.runtime_root)
    key = runtime_key(root)
    base = _state_home()
    if base.is_relative_to(engine.manifest.root) or engine.manifest.root.is_relative_to(base):
        raise ValueError('Runtime ownership state must be outside the admitted installation.')
    directory = checked_directory(base / key, create=True)
    with retained_state_lock(directory, 'voice-runtime'):
        lease = RuntimeLease(root, directory)
        try:
            yield lease
        finally:
            lease.active = False


def owner_snapshot(engine, state):
    """Read exact owner metadata without importing its code into the host."""
    root = engine.references / 'packages'
    active, inactive, documents, known = {}, {}, {}, set(state['known_ids'])
    marker = root / '.carr-managed-voices.json'
    if os.path.lexists(root):
        checked_directory(root)
        # Directory names retain managed identity even if an index was removed.
        with os.scandir(root) as entries:
            count = 0
            for item in entries:
                count += 1
                if count > MAX_PACKAGES + 32:
                    raise ValueError('The package owner directory exceeds its entry budget.')
                if PACKAGE_ID.fullmatch(item.name):
                    checked_directory(root / item.name)
                    known.add(item.name)
        if os.path.lexists(marker):
            if regular_file(marker).st_nlink != 1:
                raise ValueError('A managed-ID marker cannot be aliased.')
            value, _ = _read_json_snapshot(marker, max_bytes=MAX_OWNER_MANIFEST)
            if (type(value) is not dict or set(value) != {'schema', 'runtime_root_sha256', 'managed_ids'}
                    or type(value['schema']) is not int or value['schema'] != 1
                    or value['runtime_root_sha256'] != runtime_key(engine.runtime_root)
                    or type(value['managed_ids']) is not list
                    or value['managed_ids'] != sorted(set(value['managed_ids']))
                    or any(type(item) is not str or not PACKAGE_ID.fullmatch(item) for item in value['managed_ids'])):
                raise ValueError('Invalid retained managed voice identities.')
            known.update(value['managed_ids'])
        index = root / 'voice-packages.json'
        if os.path.lexists(index):
            if regular_file(index).st_nlink != 1:
                raise ValueError('The package index cannot be aliased.')
            value, _ = _read_json_snapshot(index, max_bytes=MAX_OWNER_MANIFEST)
            version = value.get('format_version') if type(value) is dict else None
            expected = {'format_version', 'active'} | ({'inactive'} if version == 2 else set())
            if (type(version) is not int or version not in (1, 2) or set(value) != expected
                    or type(value['active']) is not dict
                    or (version == 2 and type(value['inactive']) is not dict)):
                raise ValueError('Unsupported installed package index.')
            active, inactive = value['active'], value.get('inactive', {})
            if set(active) & set(inactive):
                raise ValueError('An owner package cannot be both active and inactive.')
            for identity, selected in {**active, **inactive}.items():
                if (type(identity) is not str or not PACKAGE_ID.fullmatch(identity)
                        or type(selected) is not str or len(selected) > 128 or not VERSION.fullmatch(selected)):
                    raise ValueError('Invalid installed package identity.')
                known.add(identity)
            for identity, selected in active.items():
                path = root / identity / selected / 'voice-package.json'
                if regular_file(path).st_nlink != 1:
                    raise ValueError('An installed package manifest cannot be aliased.')
                document, actual = _read_json_snapshot(path, max_bytes=MAX_OWNER_MANIFEST)
                engine_value = document.get('engine') if type(document) is dict else None
                if (type(document) is not dict or document.get('format') != 'dordiai-voice-package'
                        or type(document.get('format_version')) is not int or document['format_version'] != 1
                        or document.get('id') != identity or document.get('version') != selected
                        or type(engine_value) is not dict or set(engine_value) != {'id', 'compatibility_version'}
                        or type(engine_value['id']) is not str
                        or type(engine_value['compatibility_version']) is not int
                        or engine_value['compatibility_version'] != 1
                        or hashlib.sha256(json_bytes(document)).hexdigest() != actual):
                    raise ValueError('The active package metadata does not match its exact owner identity.')
                documents[identity] = {'engine': engine_value['id'], 'id': identity,
                                       'version': selected, 'manifest_sha256': actual}
    if len(known) > MAX_PACKAGES:
        raise ValueError('The retained managed package identity budget is full.')
    return {'active': dict(active), 'inactive': dict(inactive),
            'packages': documents, 'known_ids': sorted(known)}


def retain_managed_id(engine, lease, state, identity):
    if type(identity) is not str or not PACKAGE_ID.fullmatch(identity):
        raise ValueError('Invalid managed package identity.')
    known = sorted(set(owner_snapshot(engine, state)['known_ids']) | {identity})
    if len(known) > MAX_PACKAGES:
        raise ValueError('The managed package identity budget is full.')
    root = checked_directory(engine.references / 'packages', create=True)
    marker = root / '.carr-managed-voices.json'
    if os.path.lexists(marker) and regular_file(marker).st_nlink != 1:
        raise ValueError('The managed-ID marker cannot be aliased.')
    atomic_json(marker, {'schema': 1, 'runtime_root_sha256': lease.key, 'managed_ids': known})
    value = deepcopy(state)
    value['known_ids'] = known
    return lease.save(state, value)


def consent_pointer(token, package):
    from .voice_references import ReferenceAuthorization
    if type(token) is not ReferenceAuthorization or not token.writing:
        raise TypeError('A service-issued held writing consent is required.')
    token.assert_active(token.action, package)
    return {'package': package_identity(package), 'library_root': str(token.root),
            'library_root_identity': list(token.root_identity), 'reference_id': token.reference_id,
            'document_sha256': token.document_sha256}


def bind_pointer(engine, lease, state, token, package):
    pointer = consent_pointer(token, package)
    if lease.directory.is_relative_to(token.root) or token.root.is_relative_to(lease.directory):
        raise ValueError('Local runtime admission must remain outside portable library state.')
    binding = token.record['package_binding']
    if binding is None or binding['package'] != package or binding['runtime_root_sha256'] != lease.key:
        raise PermissionError('The host binding does not authorize this exact runtime package.')
    owner = (pointer['library_root'], pointer['library_root_identity'], pointer['reference_id'])
    for old in state['bindings'].values():
        if old['package']['id'] == package['id']:
            previous = (old['library_root'], old['library_root_identity'], old['reference_id'])
            if previous != owner:
                raise PermissionError('This runtime package ID already belongs to another consent reference.')
    value = deepcopy(state)
    value['known_ids'] = sorted(set(value['known_ids']) | {package['id']})
    # Version switches change the consent SHA. Older pointers deliberately remain
    # stale until an explicit local switch binds that exact prepared version.
    value['bindings'][package_key(package)] = pointer
    result = lease.save(state, value)
    _bind_reference_epoch(token)
    return result


class _Access:
    def __init__(self, engine, lease, snapshot, tokens, allowed, cancelled):
        self.engine, self.lease, self.snapshot = engine, lease, snapshot
        self.tokens, self.allowed_ids, self._cancelled = tuple(tokens), frozenset(allowed), cancelled
        self.known_ids = frozenset(snapshot[1]['known_ids'])

    def allowed(self, identity):
        return identity not in self.known_ids or identity in self.allowed_ids

    def require(self, voice):
        if voice is None:
            return
        prefix = 'dordiai-voices:'
        if type(voice) is not str or not voice.startswith(prefix):
            raise ValueError('Choose an exact installed Dordiai voice.')
        if not self.allowed(voice[len(prefix):]):
            from .voice_references import ReferenceAuthorizationError
            raise ReferenceAuthorizationError('This managed voice has no current local consent admission.')

    def cancelled(self):
        if self._cancelled():
            return True
        self.lease.check()
        for token in self.tokens:
            token.verify_current()
        return False


def _ready(engine, state):
    if state['phase'] == 'PENDING':
        raise ModelManifestError('Voice package maintenance requires explicit complete runtime review and readmission.')
    if state['phase'] == 'READY' and state['admitted_manifest_sha256'] != engine.manifest.manifest_sha256:
        raise ModelManifestError('This runtime manifest is no longer the explicitly admitted version.')


@contextmanager
def runtime_access(engine, *, voice=None, cancelled=lambda: False):
    """Consent first, then runtime; retain both until the native family settles."""
    if cancelled():
        raise InterruptedError('Voice operation cancelled.')
    key = runtime_key(engine.runtime_root)
    held = getattr(_LOCAL, 'access', {})
    existing = held.get(key)
    if existing is not None and existing[0] == os.getpid():
        access = existing[1]
        if access.engine.manifest.manifest_sha256 != engine.manifest.manifest_sha256:
            raise ModelManifestError('Nested voice work selected another runtime manifest.')
        access.require(voice)
        if cancelled() or access.cancelled():
            raise InterruptedError('Voice operation cancelled.')
        yield access
        return
    if cancelled():
        raise InterruptedError('Voice operation cancelled.')
    with runtime_lock(engine) as lease:
        state = lease.read()
        _ready(engine, state)
        inventory = owner_snapshot(engine, state)
        snapshot = (state, inventory)
    groups = {}
    allowed = set()
    for identity, package in inventory['packages'].items():
        if package['engine'] != 'holos':
            continue
        pointer = state['bindings'].get(package_key(package))
        if pointer is None or pointer['package'] != package:
            continue
        root = pointer['library_root']
        group = groups.setdefault(root, {'identity': pointer['library_root_identity'], 'requests': []})
        if group['identity'] != pointer['library_root_identity']:
            raise ValueError('Conflicting consent library identities.')
        group['requests'].append({'reference_id': pointer['reference_id'], 'action': 'synthesize',
                                  'expected_sha256': pointer['document_sha256'], 'package': package})
    with ExitStack() as stack:
        tokens = []
        if groups:
            from .voice_references import authorize_reference_group
            for root in sorted(groups, key=os.path.normcase):
                group = groups[root]
                authorization = stack.enter_context(authorize_reference_group(
                    root, group['requests'], expected_root_identity=group['identity'], cancelled=cancelled))
                for token in authorization['authorizations']:
                    if (token.record['package_binding']['runtime_root_sha256'] != key
                            or not reference_admitted(token)):
                        continue
                    tokens.append(token)
                    allowed.add(token.package['id'])
        lease = stack.enter_context(runtime_lock(engine))
        if (lease.read(), owner_snapshot(engine, lease.read())) != snapshot:
            raise RuntimeError('Voice runtime admission changed while consent was being checked; retry.')
        access = _Access(engine, lease, snapshot, tokens, allowed, cancelled)
        access.require(voice)
        if access.cancelled():
            raise InterruptedError('Voice operation cancelled.')
        prior = getattr(_LOCAL, 'access', {})
        _LOCAL.access = {**prior, key: (os.getpid(), access)}
        try:
            yield access
            lease.check()
            if (lease.read(), owner_snapshot(engine, lease.read())) != snapshot:
                raise RuntimeError('The retained runtime admission changed during the operation.')
        finally:
            _LOCAL.access = prior
