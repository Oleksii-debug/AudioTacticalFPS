"""Protected transaction contexts for explicitly reviewed managed updates.

The active build and this pending-context anchor are independently provisioned.
Context records and retained snapshots are inert until the pending anchor binds
their exact bytes. A mutable journal, an installer PID or a checksum supplied by
a caller never grants recovery or wrapper-write authority.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from hashlib import sha256
import os
from pathlib import Path
import re
import uuid

from .. import installation_lease as leases
from ._files import (
    TrustError, atomic_write, directory, file_info, json_bytes, json_value,
    locked, read_bytes, sync_directory,
)
from .anchors import Anchor, WindowsVaultAnchor
from .managed_setup import (
    ManagedAdmission, _inspect, _installed_snapshot, _policy, revalidate_managed_admission,
)
from .updates import _cancel


_MAX_DESCRIPTOR = 1024**2
_MAX_RECORD = 4 * 1024**2
_PHASES = frozenset(('prepared', 'backup-ready', 'bootstrap-started', 'bootstrap-stopped', 'payload-bootstrapped', 'payload-ready', 'finalization-started', 'wrappers-complete', 'committed', 'aborted'))
_TERMINAL = frozenset(('committed', 'aborted'))
_PROOF = object()


def _digest(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
        raise TrustError('Invalid protected managed-context digest.')
    return value


def _directory_identity(path):
    path = directory(path)
    info = path.stat()
    return str(path), info.st_dev, info.st_ino


def _lease_identity(root):
    info = leases.plain(root / leases.LEASE)
    return info.st_dev, info.st_ino


def _store_reference(store):
    if isinstance(store, WindowsVaultAnchor):
        return (store.product, store.profile_id, store.reference, store.binding)
    # A non-vault implementation is an explicitly supplied owner/test boundary,
    # never a local-file or automatic provisioning fallback.
    return type(store).__module__, type(store).__qualname__


def _policy_identity(policy):
    return {name: getattr(policy, name) for name in (
        'product', 'channel', 'bootstrap_sha256', 'data_schema',
        'max_package_bytes', 'max_unpacked_bytes', 'max_files')}


def _package_identity(setup, checksum, length):
    return dict(package_sha256=_digest(checksum), package_bytes=length,
                product=setup.product, channel=setup.channel, version=setup.version,
                build=setup.build, source_commit=setup.source_commit,
                data_schema=setup.data_schema, bundle_sha256=setup.bundle_manifest_sha256,
                setup_sha256=setup.setup_sha256, setup_bytes=setup.setup_bytes,
                helpers=dict(setup.helpers))


def protected_activation_journal(value, phase):
    """Derive the existing transaction format only from authenticated context."""
    backup = value['backup']
    if backup is None:
        raise TrustError('The protected transaction has no actual backup receipt.')
    token = value['transaction']
    return dict(version=1, phase=phase, program=str(Path(value['owner']['root'][0]) / 'app'),
                data=value['owner']['data'][0], transaction=token, stage='stage-' + token,
                previous='.carr-previous-' + token, failed='failed-' + token,
                backup=backup['name'], backup_sha256=backup['sha256'],
                before=value['active_before'], release=value['release'])


def _canonical_descriptor(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= _MAX_DESCRIPTOR:
        raise TrustError('Managed wrapper descriptor exceeds its byte budget.')
    value = json_value(raw, maximum=_MAX_DESCRIPTOR)
    if type(value) is not dict or json_bytes(value) != raw:
        raise TrustError('Managed wrapper descriptors must be canonical objects.')
    return value


def _copy_snapshot(snapshot, path, expected_size, cancelled):
    """Create one durable, exclusive retained file from a verified open snapshot."""
    directory(path.parent)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                         | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0), 0o600)
    with os.fdopen(descriptor, 'wb') as target:
        snapshot.seek(0)
        copied = 0
        while block := snapshot.read(min(65536, expected_size + 1 - copied)):
            _cancel(cancelled)
            copied += len(block)
            if copied > expected_size:
                raise TrustError('Retained managed snapshot exceeded its authenticated length.')
            target.write(block)
        if copied != expected_size:
            raise TrustError('Retained managed snapshot length changed.')
        target.flush()
        os.fsync(target.fileno())
    sync_directory(path.parent)


@dataclass(frozen=True)
class ManagedPackageView:
    package_sha256: str
    build: int
    bundle_sha256: str
    setup_sha256: str
    setup_bytes: int
    helpers: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ManagedWrapperView:
    adapter: object = field(repr=False, compare=False)
    operation: str
    phase: str
    active_side: str
    root: Path
    root_identity: tuple[int, int]
    work: Path
    transaction: str
    generation: int
    context_sha256: str
    prepared_sha256: str
    preimage_digest: str
    preparation_digest: str | None
    postimage_digest: str | None
    a: ManagedPackageView
    b: ManagedPackageView
    preimage_descriptor: bytes
    plan_descriptor: bytes | None
    postimage_descriptor: bytes | None
    veto_bytes: bytes


@dataclass(frozen=True)
class ManagedWrapperContext:
    """An exact live session capability, not a serializable authorization token."""
    _session: object = field(repr=False, compare=False)
    _checkpoint: object = field(repr=False, compare=False)
    operation: str
    _proof: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if (type(self._proof) is not tuple or len(self._proof) != 4
                or self._proof[0] is not _PROOF
                or self._proof[1] is not self._session
                or self._proof[2] is not self._checkpoint
                or self._proof[3] != self.operation
                or self.operation not in ('prepare', 'finalize', 'restore', 'verify')):
            raise TrustError('Use the live protected managed-context capability.')


@dataclass(frozen=True)
class _Checkpoint:
    session: object = field(repr=False, compare=False)
    anchor: Anchor
    raw: bytes = field(repr=False)
    _proof: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if (type(self.anchor) is not Anchor or type(self.raw) is not bytes
                or type(self._proof) is not tuple or len(self._proof) != 4
                or self._proof[0] is not _PROOF or self._proof[1] is not self.session
                or self._proof[2:] != (self.anchor, self.raw)):
            raise TrustError('Use the freshly authenticated managed checkpoint.')


@dataclass(frozen=True)
class _Reservation:
    session: object = field(repr=False, compare=False)
    admission: ManagedAdmission = field(repr=False, compare=False)
    previous: Anchor
    raw: bytes = field(repr=False)
    _proof: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if (type(self.admission) is not ManagedAdmission or type(self.previous) is not Anchor
                or type(self.raw) is not bytes or type(self._proof) is not tuple
                or len(self._proof) != 5 or self._proof[0] is not _PROOF
                or self._proof[1] is not self.session or self._proof[2] is not self.admission
                or self._proof[3:] != (self.previous, self.raw)):
            raise TrustError('Use the exact reviewed managed reservation.')
        self.admission.__post_init__()


class ManagedContextStore:
    """An owner-configured pair of existing protected stores and private workspace.

    The installation root remains stable while its app subdirectory is replaced.
    The handoff holds the native installation lease separately, including a
    durable veto before any lease transfer to the owned Inno process.
    """
    def __init__(self, root, work, policy, active, pending, wrappers, *, data):
        _policy(policy)
        if active is pending:
            raise TrustError('Managed transaction state needs a distinct protected anchor.')
        if isinstance(active, WindowsVaultAnchor) and isinstance(pending, WindowsVaultAnchor):
            if ((active.profile_id, active.reference) == (pending.profile_id, pending.reference)
                    or active.product == pending.product):
                raise TrustError('Active and pending protected anchors must use distinct owner namespaces.')
        self.root, self.work, self.data = directory(root), directory(work, create=True), directory(data)
        if (any(first.is_relative_to(second) or second.is_relative_to(first)
                for first, second in ((self.root, self.work), (self.root, self.data), (self.work, self.data)))
                or self.root.stat().st_dev != self.work.stat().st_dev):
            raise TrustError('Managed workspace must be separate on the same local filesystem.')
        self.policy, self.active, self.pending, self.wrappers = policy, active, pending, wrappers
        self._objects = policy, active, pending, wrappers
        self._references = _store_reference(active), _store_reference(pending)
        self._backends = tuple(store.vault if isinstance(store, WindowsVaultAnchor) else None
                               for store in (active, pending))
        self._roots = (_directory_identity(self.root), _directory_identity(self.work),
                       _directory_identity(self.data))
        self._lease = _lease_identity(self.root)
        self._binding = dict(schema='carr-managed-context-owner/1',
                             root=list(self._roots[0]), work=list(self._roots[1]), data=list(self._roots[2]),
                             lease=list(self._lease), policy=_policy_identity(policy),
                             active_reference=list(self._references[0]),
                             pending_reference=list(self._references[1]))
        self._binding_bytes = json_bytes(self._binding)

    def _check(self):
        if (json_bytes(self._binding) != self._binding_bytes
                or self.policy is not self._objects[0] or self.active is not self._objects[1]
                or self.pending is not self._objects[2] or self.wrappers is not self._objects[3]
                or self._references != (_store_reference(self.active), _store_reference(self.pending))
                or any(expected is not (store.vault if isinstance(store, WindowsVaultAnchor) else None)
                       for expected, store in zip(self._backends, (self.active, self.pending)))
                or self._roots != (_directory_identity(self.root), _directory_identity(self.work),
                                   _directory_identity(self.data))
                or self._lease != _lease_identity(self.root)
                or self._binding['policy'] != _policy_identity(self.policy)):
            raise TrustError('Managed context owner, configuration or root identity changed.')

    @contextmanager
    def session(self, *, cancelled=lambda: False):
        self._check()
        with locked(self.work, '.managed-update.lock'):
            self._check()
            session = _ManagedSession(self, cancelled)
            try:
                yield session
            finally:
                session._alive = False


class _ManagedSession:
    def __init__(self, owner, cancelled):
        self.owner, self.cancelled, self._alive = owner, cancelled, True
        self._proof_owner = owner
        self._authenticated = set()

    def _check(self):
        if not self._alive or self.owner is not self._proof_owner:
            raise TrustError('Managed context session is no longer owned.')
        self.owner._check()
        _cancel(self.cancelled)

    def _pending(self):
        self._check()
        value = self.owner.pending.load()
        if type(value) is not Anchor or (value.sequence == 0 and value.digest is not None):
            raise TrustError('A separately provisioned pending-context anchor is required.')
        return value

    def _active(self):
        self._check()
        value = self.owner.active.load()
        if type(value) is not Anchor or value.sequence <= 0:
            raise TrustError('An independently provisioned active managed build is required.')
        return value

    def _record_path(self, anchor):
        return self.owner.work / ('managed-context-' + str(anchor.sequence) + '-' + anchor.digest + '.json')

    def _checkpoint(self, anchor, raw):
        return _Checkpoint(self, anchor, raw, (_PROOF, self, anchor, raw))

    def _validate(self, checkpoint):
        self._check()
        if type(checkpoint) is not _Checkpoint:
            raise TrustError('A protected managed checkpoint is required.')
        checkpoint.__post_init__()
        if checkpoint.session is not self or self._pending() != checkpoint.anchor:
            raise TrustError('Managed transaction context changed or belongs to another session.')
        raw = read_bytes(self._record_path(checkpoint.anchor), _MAX_RECORD)
        if raw != checkpoint.raw or sha256(raw).hexdigest() != checkpoint.anchor.digest:
            raise TrustError('Protected managed transaction bytes changed.')
        value = json_value(raw, maximum=_MAX_RECORD)
        keys = {'schema', 'owner', 'epoch', 'generation', 'transaction', 'phase', 'previous',
                'active_before', 'active_terminal', 'before', 'after', 'preimage', 'plan',
                'postimage', 'prepared_sha256', 'veto', 'release', 'backup', 'journal_before'}
        if (type(value) is not dict or set(value) != keys
                or value['schema'] != 'carr-managed-transaction/1'
                or value['owner'] != self.owner._binding
                or type(value['epoch']) is not int or value['epoch'] != checkpoint.anchor.sequence
                or type(value['generation']) is not int
                or not 1 <= value['generation'] <= value['epoch']
                or type(value['transaction']) is not str
                or not re.fullmatch('[0-9a-f]{32}', value['transaction'])
                or value['phase'] not in _PHASES or json_bytes(value) != raw):
            raise TrustError('Protected managed context does not match this configured owner.')
        previous = Anchor.decode(json_bytes(value['previous']))
        before = Anchor.decode(json_bytes(value['active_before']))
        if previous.sequence + 1 != value['epoch']:
            raise TrustError('Managed context epoch does not follow its protected predecessor.')
        if value['phase'] == 'prepared':
            if value['generation'] != value['epoch'] or value['prepared_sha256'] is not None:
                raise TrustError('Invalid managed preparation generation.')
        else:
            _digest(value['prepared_sha256'])
        for label in ('before', 'after'):
            identity = value[label]
            expected = {'package_sha256', 'package_bytes', 'product', 'channel', 'version', 'build',
                        'source_commit', 'data_schema', 'bundle_sha256', 'setup_sha256',
                        'setup_bytes', 'helpers'}
            if (type(identity) is not dict or set(identity) != expected
                    or type(identity['build']) is not int or type(identity['package_bytes']) is not int
                    or not 0 < identity['package_bytes'] <= self.owner.policy.max_package_bytes
                    or (identity['product'], identity['channel'], identity['data_schema'])
                       != (self.owner.policy.product, self.owner.policy.channel,
                           self.owner.policy.data_schema)):
                raise TrustError('Invalid protected managed package identity.')
            for name in ('package_sha256', 'bundle_sha256', 'setup_sha256'):
                _digest(identity[name])
        if ((before.sequence, before.digest) !=
                (value['before']['build'], value['before']['package_sha256'])
                or value['after']['build'] <= before.sequence):
            raise TrustError('Managed context does not advance the independently anchored build.')
        release = value['release']
        from .updates import Release, relative_path
        if type(release) is not dict or set(release) != set(Release.__dataclass_fields__):
            raise TrustError('Invalid protected managed release.')
        relative_path(release['target'])
        if ((release['product'], release['channel'], release['version'], release['build'],
             release['source_commit'], release['data_schema'], release['length'], release['sha256'])
                != tuple(value['after'][name] for name in
                         ('product', 'channel', 'version', 'build', 'source_commit',
                          'data_schema', 'package_bytes', 'package_sha256'))
                or type(release['notes']) is not str or len(release['notes']) > 4096):
            raise TrustError('Protected release differs from the admitted managed package.')
        if (value['journal_before'] is not None
                and (type(value['journal_before']) is not dict
                     or len(json_bytes(value['journal_before'])) > 16384)):
            raise TrustError('Invalid protected prior activation journal.')
        backup = value['backup']
        if value['phase'] not in ('prepared', 'aborted') and backup is None:
            raise TrustError('Managed mutation requires its protected real-backup receipt.')
        if backup is not None:
            if (type(backup) is not dict or set(backup) != {'name', 'sha256'}
                    or backup['name'] != 'backup-' + value['transaction']):
                raise TrustError('Protected managed backup path changed.')
            _digest(backup['sha256'])
        _canonical_descriptor(json_bytes(value['preimage']))
        for name in ('plan', 'postimage'):
            if value[name] is not None:
                _canonical_descriptor(json_bytes(value[name]))
        if (value['phase'] in ('payload-ready', 'finalization-started', 'wrappers-complete', 'committed') and value['plan'] is None
                or value['phase'] in ('wrappers-complete', 'committed') and value['postimage'] is None):
            raise TrustError('Managed context lacks its protected wrapper preparation or result.')
        expected_veto = {'schema': 'carr-managed-update-owner/1', 'transaction': value['transaction'],
                         'generation': value['generation'], 'program': str(self.owner.root / 'app')}
        if value['veto'] != expected_veto:
            raise TrustError('Managed context owner veto does not match the transaction.')
        active = self._active()
        if active == before:
            side = 'A'
        elif ((active.sequence, active.digest) ==
              (value['after']['build'], value['after']['package_sha256'])
              and active.max_utc >= before.max_utc):
            side = 'B'
        else:
            raise TrustError('Protected active build differs from both authenticated transaction sides.')
        if value['phase'] in _TERMINAL:
            terminal = Anchor.decode(json_bytes(value['active_terminal']))
            if terminal != active or (value['phase'] == 'committed') != (side == 'B'):
                raise TrustError('Managed terminal context differs from protected active state.')
        elif value['active_terminal'] is not None:
            raise TrustError('Unfinished managed context cannot claim a terminal active anchor.')
        if self._pending() != checkpoint.anchor or self._active() != active:
            raise TrustError('Protected managed state changed during context validation.')
        return value, side

    def current(self):
        """Read only the exact file selected by the live protected pending anchor."""
        anchor = self._pending()
        if anchor.sequence == 0:
            return None
        raw = read_bytes(self._record_path(anchor), _MAX_RECORD)
        if sha256(raw).hexdigest() != anchor.digest:
            raise TrustError('Protected managed context is missing or was substituted.')
        checkpoint = self._checkpoint(anchor, raw)
        self._validate(checkpoint)
        return checkpoint

    def _transaction_root(self, value):
        return self.owner.work / ('managed-' + value['transaction'])

    def _authenticate_packages(self, value, active_side):
        """Recovery authentication is confined to this already protected context."""
        transaction_root = directory(self._transaction_root(value))
        for label in (('before', 'after') if active_side == 'A' else ('after',)):
            identity = value[label]
            path = transaction_root / (label + '.zip')
            info = file_info(path)
            if info.st_size != identity['package_bytes']:
                raise TrustError('Retained managed transaction package length changed.')
            pin = Anchor(identity['build'], identity['package_sha256'], 0)
            with _installed_snapshot(path, pin, self.owner.policy, self.cancelled) as snapshot:
                setup = _inspect(snapshot, self.owner.policy, self.cancelled)
            if _package_identity(setup, pin.digest, info.st_size) != identity:
                raise TrustError('Retained managed package differs from its protected transaction identity.')

    def recover(self):
        checkpoint = self.current()
        if checkpoint is None:
            return None
        value, side = self._validate(checkpoint)
        self._authenticate_packages(value, side)
        self._validate(checkpoint)
        self._authenticated.add(checkpoint.anchor)
        return checkpoint

    def reserve(self, admission, *, transaction=None):
        """Retain A/B without granting writes to the installed program or wrappers."""
        self._check()
        fresh = revalidate_managed_admission(admission, cancelled=self.cancelled)
        if fresh.installed._store is not self.owner.active or fresh.installed.policy is not self.owner.policy:
            raise TrustError('Managed reservation belongs to another active owner or policy.')
        latest = self.current()
        journal_before = None
        if latest is not None:
            old, _ = self._validate(latest)
            if old['phase'] not in _TERMINAL:
                raise TrustError('Recover the previous managed transaction before another update.')
            journal_before = (protected_activation_journal(
                old, 'complete' if old['phase'] == 'committed' else 'rolled-back')
                if old['backup'] is not None else old['journal_before'])
        journal_path = self.owner.work / 'activation.json'
        if os.path.lexists(journal_path):
            if json_value(read_bytes(journal_path, 16384), maximum=16384) != journal_before:
                raise TrustError('Recover or retain the foreign activation journal before managed admission.')
        previous = self._pending()
        if previous.sequence >= 2**53 - 9:
            raise TrustError('Managed transaction epoch space is exhausted; owner review is required.')
        before = fresh.installed.anchor
        if self._active() != before:
            raise TrustError('Protected managed build changed before reservation.')
        token = uuid.uuid4().hex if transaction is None else transaction
        if type(token) is not str or not re.fullmatch('[0-9a-f]{32}', token):
            raise TrustError('Invalid managed transaction identity.')
        root = self.owner.work / ('managed-' + token)
        root.mkdir(mode=0o700)
        sync_directory(self.owner.work)
        identities = {}
        for label, path, setup, pin in (
                ('before', fresh.installed.path, fresh.installed.setup, before),
                ('after', fresh.incoming.package.path, fresh.incoming.setup,
                 Anchor(fresh.incoming.setup.build, fresh.incoming.package.release.sha256, 0))):
            size = file_info(path).st_size
            if label == 'after' and size != fresh.incoming.package.release.length:
                raise TrustError('Incoming managed package length changed.')
            with _installed_snapshot(path, pin, self.owner.policy, self.cancelled) as snapshot:
                actual = _inspect(snapshot, self.owner.policy, self.cancelled)
                if actual != setup:
                    raise TrustError('Managed retained package differs from the reviewed layout.')
                _copy_snapshot(snapshot, root / (label + '.zip'), size, self.cancelled)
            identities[label] = _package_identity(setup, pin.digest, size)
        raw = json_bytes(dict(transaction=token, generation=previous.sequence + 1,
                              active_before=json_value(before.encode()),
                              release=asdict(fresh.incoming.package.release), journal_before=journal_before,
                              before=identities['before'], after=identities['after']))
        if self._pending() != previous or self._active() != before:
            raise TrustError('Managed protected state changed while retaining packages.')
        return _Reservation(self, fresh, previous, raw, (_PROOF, self, fresh, previous, raw))

    def reservation_root(self, reservation):
        self._check_reservation(reservation)
        value = json_value(reservation.raw, maximum=65536)
        return directory(self.owner.work / ('managed-' + value['transaction']))

    def _check_reservation(self, reservation):
        self._check()
        if type(reservation) is not _Reservation:
            raise TrustError('An exact managed reservation is required.')
        reservation.__post_init__()
        if reservation.session is not self or reservation.previous != self._pending():
            raise TrustError('Managed reservation is stale or belongs to another owner.')

    def _snapshot(self, snapshot, value, side):
        from .managed_wrappers import require_wrapper_snapshot
        raw = require_wrapper_snapshot(snapshot)
        identity = snapshot.identity
        expected = value['before' if side == 'A' else 'after']
        expected_dir = self._transaction_root(value) / ('wrappers-a' if side == 'A' else 'wrappers-b')
        if (snapshot.adapter is not self.owner.wrappers or identity.side != side or identity.root != self.owner.root
                or tuple(identity.root_identity) != self.owner._roots[0][1:]
                or identity.retained_dir != expected_dir
                or (identity.package_sha256, identity.build, identity.bundle_sha256, identity.setup_sha256)
                != (expected['package_sha256'], expected['build'], expected['bundle_sha256'],
                    expected['setup_sha256'])):
            raise TrustError('Managed wrapper snapshot belongs to another installation or package.')
        return _canonical_descriptor(raw)

    def begin(self, reservation, before_snapshot):
        self._check_reservation(reservation)
        reserved = json_value(reservation.raw, maximum=65536)
        if self._active() != Anchor.decode(json_bytes(reserved['active_before'])):
            raise TrustError('Protected installed identity changed before managed context publication.')
        value = dict(schema='carr-managed-transaction/1', owner=self.owner._binding,
                     epoch=reservation.previous.sequence + 1, generation=reserved['generation'],
                     transaction=reserved['transaction'], phase='prepared',
                     previous=json_value(reservation.previous.encode()),
                     active_before=reserved['active_before'], active_terminal=None,
                     release=reserved['release'], backup=None, journal_before=reserved['journal_before'],
                     before=reserved['before'], after=reserved['after'], preimage=None,
                     plan=None, postimage=None, prepared_sha256=None,
                     veto=dict(schema='carr-managed-update-owner/1',
                               transaction=reserved['transaction'], generation=reserved['generation'],
                               program=str(self.owner.root / 'app')))
        value['preimage'] = self._snapshot(before_snapshot, value, 'A')
        self._authenticate_packages(value, 'A')
        checkpoint = self._publish(reservation.previous, value,
                                   expected_active=Anchor.decode(json_bytes(reserved['active_before'])))
        self._authenticated.add(checkpoint.anchor)
        return checkpoint

    def _publish(self, previous, value, *, expected_active):
        self._check()
        raw = json_bytes(value)
        if len(raw) > _MAX_RECORD:
            raise TrustError('Managed protected context exceeds its byte budget.')
        replacement = Anchor(previous.sequence + 1, sha256(raw).hexdigest(),
                             max(previous.max_utc, expected_active.max_utc))
        target = self._record_path(replacement)
        # Atomic publication and directory fsync precede protected CAS. Reuse
        # only the exact bytes of an inert orphan after a prior CAS refusal;
        # never overwrite a foreign generation or reset protected state.
        if os.path.lexists(target):
            if read_bytes(target, _MAX_RECORD) != raw:
                raise TrustError('A managed context generation already exists with different bytes.')
        else:
            atomic_write(target, raw)
        def guard():
            self._check()
            if self._pending() != previous or self._active() != expected_active:
                raise TrustError('Managed protected state changed before context CAS.')
            if read_bytes(target, _MAX_RECORD) != raw:
                raise TrustError('Managed context changed before its protected publication.')
        guard()
        self.owner.pending.compare_and_set(previous, replacement, guard=guard)
        checkpoint = self._checkpoint(replacement, raw)
        self._validate(checkpoint)
        return checkpoint

    def wrapper_context(self, checkpoint, operation):
        self._validate(checkpoint)
        if checkpoint.anchor not in self._authenticated:
            raise TrustError('Authenticate retained transaction packages before wrapper admission.')
        return ManagedWrapperContext(self, checkpoint, operation,
                                     (_PROOF, self, checkpoint, operation))

    def publish_preparation(self, checkpoint, preparation):
        from .managed_wrappers import require_wrapper_preparation
        value, side = self._validate(checkpoint)
        raw = require_wrapper_preparation(preparation)
        identity = preparation.identity
        expected = value['after']
        if (value['phase'] != 'payload-bootstrapped' or side != 'A'
                or preparation.adapter is not self.owner.wrappers
                or identity.root != self.owner.root
                or tuple(identity.root_identity) != self.owner._roots[0][1:]
                or identity.retained_dir != self._transaction_root(value) / 'preparation'
                or (identity.package_sha256, identity.build, identity.bundle_sha256, identity.setup_sha256)
                   != (expected['package_sha256'], expected['build'], expected['bundle_sha256'],
                       expected['setup_sha256'])
                or identity.transaction != value['transaction']
                or identity.generation != value['generation']
                or identity.context_sha256 != checkpoint.anchor.digest
                or identity.preimage_digest != sha256(json_bytes(value['preimage'])).hexdigest()):
            raise TrustError('Wrapper preparation does not belong to the exact protected transaction.')
        return self._advance(checkpoint, 'payload-ready', plan=raw)

    def begin_finalization(self, checkpoint):
        return self._advance(checkpoint, 'finalization-started')

    def publish_postimage(self, checkpoint, after_snapshot):
        value, side = self._validate(checkpoint)
        if value['phase'] != 'finalization-started' or side != 'A':
            raise TrustError('A completed wrapper child requires the protected preparation phase.')
        postimage = self._snapshot(after_snapshot, value, 'B')
        identity = after_snapshot.identity
        if (identity.transaction != value['transaction']
                or identity.generation != value['generation']
                or identity.context_sha256 != checkpoint.anchor.digest
                or identity.preimage_digest != sha256(json_bytes(value['preimage'])).hexdigest()
                or identity.preparation_digest != sha256(json_bytes(value['plan'])).hexdigest()):
            raise TrustError('Wrapper result is not from this exact owned finalization.')
        return self._advance(checkpoint, 'wrappers-complete', postimage=json_bytes(postimage))

    def publish_backup(self, checkpoint, record):
        value, side = self._validate(checkpoint)
        if (value['phase'] != 'prepared' or side != 'A'
                or record['transaction'] != value['transaction']
                or record['program'] != str(self.owner.root / 'app')
                or record['data'] != str(self.owner.data)
                or record['before'] != value['active_before']
                or record['release'] != value['release']
                or any(record[key] != prefix + value['transaction'] for key, prefix in
                       (('stage', 'stage-'), ('previous', '.carr-previous-'),
                        ('failed', 'failed-'), ('backup', 'backup-')))):
            raise TrustError('The real backup does not belong to the admitted managed transaction.')
        from ..library_backup import verify_backup
        verify_backup(self.owner.work / record['backup'], record['backup_sha256'],
                      cancelled=self.cancelled)
        return self._advance(checkpoint, 'backup-ready',
                             backup={'name': record['backup'], 'sha256': _digest(record['backup_sha256'])})

    def _advance(self, checkpoint, phase, *, plan=None, postimage=None, backup=None):
        expected_active = self._active()
        value, side = self._validate(checkpoint)
        if checkpoint.anchor not in self._authenticated:
            raise TrustError('Authenticate retained transaction packages before context transition.')
        allowed = {'prepared': {'backup-ready', 'aborted'},
                   'backup-ready': {'bootstrap-started', 'aborted'},
                   'bootstrap-started': {'payload-bootstrapped', 'bootstrap-stopped'},
                   'bootstrap-stopped': {'aborted'},
                   'payload-bootstrapped': {'payload-ready', 'aborted'},
                   'payload-ready': {'finalization-started', 'aborted'},
                   'finalization-started': {'wrappers-complete'},
                   'wrappers-complete': {'committed', 'aborted'}}
        if phase not in allowed.get(value['phase'], set()):
            raise TrustError('Invalid or repeated protected managed transition.')
        if (phase == 'committed') != (side == 'B'):
            raise TrustError('Managed context completion does not match the protected active build.')
        updated = dict(value, phase=phase, epoch=checkpoint.anchor.sequence + 1,
                       previous=json_value(checkpoint.anchor.encode()),
                       prepared_sha256=value['prepared_sha256'] or checkpoint.anchor.digest)
        if backup is not None:
            updated['backup'] = backup
        if plan is not None:
            updated['plan'] = _canonical_descriptor(plan)
        if postimage is not None:
            updated['postimage'] = _canonical_descriptor(postimage)
        if phase in _TERMINAL:
            updated['active_terminal'] = json_value(expected_active.encode())
        result = self._publish(checkpoint.anchor, updated, expected_active=expected_active)
        self._authenticated.add(result.anchor)
        return result


def revalidate_wrapper_context(context, descriptor_digest):
    """Authenticate exact wrapper bytes and phase afresh before adapter operations."""
    if type(context) is not ManagedWrapperContext:
        raise TrustError('A live protected managed-wrapper context is required.')
    context.__post_init__()
    session = context._session
    if type(session) is not _ManagedSession:
        raise TrustError('Invalid managed-wrapper context session.')
    if context._checkpoint.anchor not in session._authenticated:
        raise TrustError('Managed wrapper context lacks retained package authentication.')
    expected_active = session._active()
    value, side = session._validate(context._checkpoint)
    raw = {name: json_bytes(value[name]) if value[name] is not None else None
           for name in ('preimage', 'plan', 'postimage')}
    accepted = {sha256(item).hexdigest() for item in raw.values() if item is not None}
    if _digest(descriptor_digest) not in accepted:
        raise TrustError('Wrapper descriptor is not bound to the current protected context.')
    if (context.operation in ('prepare', 'finalize')
            and (raw['plan'] is None or descriptor_digest != sha256(raw['plan']).hexdigest())):
        raise TrustError('Wrapper writes require the exact protected preparation descriptor.')
    operation, phase = context.operation, value['phase']
    if (operation == 'prepare' and (side != 'A' or phase != 'payload-ready')
            or operation == 'finalize' and (side != 'A' or phase != 'finalization-started')
            or operation == 'restore' and (side != 'A' or phase in _TERMINAL or phase in ('bootstrap-started', 'finalization-started'))
            or operation == 'verify' and side == 'B' and raw['postimage'] is None):
        raise TrustError('This protected managed phase cannot authorize the wrapper operation.')
    veto = json_bytes(value['veto'])
    if operation != 'verify':
        if read_bytes(session.owner.root / 'bootstrap-owner.json', 16384) != veto:
            raise TrustError('The exact managed update veto is missing or changed.')
    session._validate(context._checkpoint)
    if session._active() != expected_active:
        raise TrustError('Protected managed active state changed during wrapper admission.')
    def package(identity):
        return ManagedPackageView(identity['package_sha256'], identity['build'],
                                  identity['bundle_sha256'], identity['setup_sha256'],
                                  identity['setup_bytes'], tuple(sorted(identity['helpers'].items())))
    return ManagedWrapperView(
        session.owner.wrappers, operation, phase, side, session.owner.root, session.owner._roots[0][1:],
        session._transaction_root(value), value['transaction'], value['generation'],
        context._checkpoint.anchor.digest, value['prepared_sha256'] or context._checkpoint.anchor.digest,
        sha256(raw['preimage']).hexdigest(),
        sha256(raw['plan']).hexdigest() if raw['plan'] is not None else None,
        sha256(raw['postimage']).hexdigest() if raw['postimage'] is not None else None,
        package(value['before']), package(value['after']), raw['preimage'], raw['plan'],
        raw['postimage'], veto)
