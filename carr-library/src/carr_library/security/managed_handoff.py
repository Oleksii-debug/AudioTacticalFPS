"""Explicit external handoff for authenticated managed Inno upgrades.

Download and review remain nonactivating. A separately configured host outside
the installation owns this handoff, both protected stores, the same installation
lease, native Jobs, real library backup and retained A/B transaction context.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import time

from .. import installation_lease as leases
from ._files import TrustError, atomic_write, directory, file_info, json_bytes, json_value, locked, read_bytes, sync_directory
from .anchors import Anchor
from .handoff import _external_runtime
from .installation import (
    ActivationCleanupError, UpdateTransaction, WindowsBundleAdapter, _HEALTH_PROGRAM, _run_owned,
)
from .managed_context import ManagedContextStore, protected_activation_journal
from .managed_setup import ManagedAdmission, revalidate_managed_admission
from .updates import Release, _cancel


_HEALTH_PROOF = object()


class ManagedRecoveryRequired(ActivationCleanupError):
    """The protected managed transaction remains authoritative; retain its veto."""


def _release(value):
    return Release(**value['release'])


def _stamp(path):
    info = leases.plain(path)
    return info.st_dev, info.st_ino


class _HeldLease:
    def __init__(self, root):
        self.root = root
        self.identity = _stamp(root / leases.LEASE)
        self.context = self.handle = None

    def acquire(self):
        if self.context is not None:
            raise TrustError('The managed installation lease is already held.')
        context = leases.installation_lease(self.root, exclusive=True)
        handle = context.__enter__()
        try:
            if _stamp(self.root / leases.LEASE) != self.identity:
                raise TrustError('The managed installation lease inode changed.')
        except BaseException:
            context.__exit__(None, None, None)
            raise
        self.context, self.handle = context, handle

    def release(self):
        if self.context is None:
            return
        context = self.context
        try:
            context.__exit__(None, None, None)
        except BaseException as error:
            raise ManagedRecoveryRequired('Managed lease release is unconfirmed; retain the owner veto.') from error
        self.context = self.handle = None

    @property
    def owner(self):
        self.require()
        return (os.getpid(), self.handle) if os.name == 'nt' else None

    def require(self):
        if self.context is None or _stamp(self.root / leases.LEASE) != self.identity:
            raise ManagedRecoveryRequired('The exact managed installation lease is not held.')


@dataclass(frozen=True)
class _Health:
    flow: object
    checkpoint: object
    release: Release
    _proof: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if (type(self._proof) is not tuple or len(self._proof) != 4
                or self._proof[0] is not _HEALTH_PROOF
                or self._proof[1] is not self.flow
                or self._proof[2] is not self.checkpoint
                or self._proof[3] != self.release):
            raise TrustError('Use the actual owned managed health result.')


class _CommitAnchor:
    """The existing transaction may commit only the fully verified managed result."""
    def __init__(self, flow):
        self.flow = flow

    def load(self):
        self.flow.host._external()
        return self.flow.host.contexts.active.load()

    def compare_and_set(self, expected, replacement, *, guard=lambda: None):
        flow = self.flow
        value, side = flow.current()
        proof = flow.health_proof
        if (side != 'A' or value['phase'] != 'wrappers-complete'
                or expected != Anchor.decode(json_bytes(value['active_before']))
                or type(replacement) is not Anchor
                or (replacement.sequence, replacement.digest) !=
                   (value['after']['build'], value['after']['package_sha256'])
                or replacement.max_utc < expected.max_utc
                or type(proof) is not _Health or proof.flow is not flow
                or proof.checkpoint is not flow.checkpoint or proof.release != _release(value)):
            raise TrustError('Managed activation lacks its owned wrapper and health completion.')
        proof.__post_init__()
        def admitted():
            flow.guard()
            flow.verify_side('B')
            flow.compare_wrappers('B')
            guard()
        admitted()
        flow.host.contexts.active.compare_and_set(expected, replacement, guard=admitted)


class _ManagedTransaction(UpdateTransaction):
    def _write(self, record, phase):
        if phase == 'prepared':
            # Bind the actual create_backup result before the compatibility
            # journal can claim readiness. Recovery never authenticates a
            # backup digest learned only from that mutable journal.
            self.adapter.flow.checkpoint = self.adapter.flow.session.publish_backup(
                self.adapter.flow.checkpoint, record)
        super()._write(record, phase)


class _Flow:
    def __init__(self, host, session, admission=None, *, cancelled=lambda: False):
        self.host, self.session, self.admission, self.cancelled = host, session, admission, cancelled
        self.lease = _HeldLease(host.root)
        self.checkpoint = self.before = self.plan = self.after = None
        self.transaction = None
        self.health_proof = None

    def current(self):
        if self.checkpoint is None:
            raise TrustError('The managed transaction has no protected checkpoint.')
        return self.session._validate(self.checkpoint)

    def guard(self):
        self.lease.require()
        value, _ = self.current()
        expected = json_bytes(value['veto'])
        if read_bytes(self.host.root / leases.BOOTSTRAP_OWNER, 16384) != expected:
            raise ManagedRecoveryRequired('The protected managed owner veto is missing or changed.')
        self.host._external()
        return value

    @contextmanager
    def idle(self):
        self.host._external()
        self.lease.acquire()
        try:
            leases.require_clean_bootstrap(self.host.root)
            _cancel(self.cancelled)
            yield
        finally:
            self.lease.release()

    def context(self, operation):
        return self.session.wrapper_context(self.checkpoint, operation)

    def _record_veto(self):
        self.lease.require()
        value, _ = self.current()
        path = self.host.root / leases.BOOTSTRAP_OWNER
        leases.require_clean_bootstrap(self.host.root)
        raw = json_bytes(value['veto'])
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0), 0o600)
        with os.fdopen(descriptor, 'wb') as target:
            target.write(raw)
            target.flush()
            os.fsync(target.fileno())
        sync_directory(self.host.root)
        self.guard()

    def _expected_journal(self, value, phase):
        return protected_activation_journal(value, phase)

    def _journal_plan(self, value, terminal):
        """Permit only this protected journal, or an authenticated prior terminal."""
        path = self.host.work / 'activation.json'
        existing = read_bytes(path, 16384) if os.path.lexists(path) else None
        if value['backup'] is None:
            if existing is None:
                return path, None, None
            if json_value(existing, maximum=16384) != value['journal_before']:
                raise ManagedRecoveryRequired('A foreign activation journal will not be replaced.')
            return path, existing, None
        expected = self._expected_journal(value, terminal)
        if existing is not None:
            current = json_value(existing, maximum=16384)
            if (current != value['journal_before'] and (
                    type(current) is not dict
                    or current.get('phase') not in
                       ('prepared', 'old-moved', 'new-active', 'health-checked', 'complete', 'rolled-back')
                    or dict(current, phase=terminal) != expected)):
                raise ManagedRecoveryRequired('Activation journal differs from its protected managed transaction.')
        replacement = json_bytes(expected)
        if len(replacement) > 16384:
            raise ManagedRecoveryRequired('Protected terminal activation journal exceeds the existing bound.')
        return path, existing, replacement

    def _finish_terminal(self, outcome):
        value, side = self.current()
        terminal = 'complete' if outcome == 'committed' else 'rolled-back'
        path, existing, replacement = self._journal_plan(value, terminal)
        if value['phase'] != outcome:
            self.checkpoint = self.session._advance(self.checkpoint, outcome)
        if replacement is not None:
            current = read_bytes(path, 16384) if os.path.lexists(path) else None
            if current != existing:
                raise ManagedRecoveryRequired('The activation journal changed before terminal reconciliation.')
            if current != replacement:
                atomic_write(path, replacement)
            if read_bytes(path, 16384) != replacement:
                raise ManagedRecoveryRequired('Terminal activation-journal publication is incomplete.')
        self._clear_veto()

    def _clear_veto(self):
        self.lease.require()
        value, side = self.current()
        if value['phase'] not in ('committed', 'aborted'):
            raise TrustError('Only a protected terminal transaction can release its owner veto.')
        expected = json_bytes(value['veto'])
        path = self.host.root / leases.BOOTSTRAP_OWNER
        if not os.path.lexists(path):
            # Terminal state was published only after child cleanup and health.
            # A prior successful unlink can outlive a failed result write.
            return
        before = file_info(path)
        if read_bytes(path, 16384) != expected:
            raise ManagedRecoveryRequired('A foreign owner veto will not be cleared.')
        current = file_info(path)
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns):
            raise ManagedRecoveryRequired('The managed owner veto changed before release.')
        path.unlink()
        sync_directory(self.host.root)

    def _snapshot(self, side):
        value, _ = self.current()
        raw = value['preimage' if side == 'A' else 'postimage']
        if raw is None:
            raise ManagedRecoveryRequired('No protected complete wrapper postimage exists.')
        retained = self.session._transaction_root(value) / ('wrappers-a' if side == 'A' else 'wrappers-b')
        return self.host.wrappers.reopen_wrapper_snapshot(
            self.context('verify'), json_bytes(raw), retained)

    def compare_wrappers(self, side):
        self.lease.require()
        snapshot = self._snapshot(side)
        self.host.wrappers.compare_wrapper_snapshot(
            snapshot, context=self.context('verify'), lease_owner=self.lease.owner)
        return snapshot

    def verify_side(self, side, *, program=None):
        self.lease.require()
        value, _ = self.current()
        identity = value['before' if side == 'A' else 'after']
        program = self.host.program if program is None else Path(program)
        allowed = {self.host.program}
        if side == 'A':
            allowed.add(self.host.root / ('.carr-previous-' + value['transaction']))
        if program not in allowed:
            raise TrustError('Managed payload verification is outside its protected transaction paths.')
        self.host.maintenance.bundle(program, identity['bundle_sha256'], allow_installed=True)
        if side == 'A':
            snapshot = self.before if self.before is not None else self._snapshot('A')
            raw = self.host.wrappers.snapshot_file(snapshot, 'owner')
        else:
            snapshot = self.after if self.after is not None else self._snapshot('B')
            raw = self.host.wrappers.snapshot_file(snapshot, 'owner')
        record = json_value(raw, maximum=self.host.maintenance.MAX_MANIFEST)
        actual_files, actual_directories = self.host.maintenance.inventory(program)
        if (record['bundle_sha256'] != identity['bundle_sha256']
                or actual_files != record['files'] or actual_directories != record['directories']):
            raise TrustError('Managed payload differs from its protected owned installation snapshot.')

    def health(self, side):
        self.lease.require()
        value, _ = self.current()
        identity = value['before' if side == 'A' else 'after']
        self.verify_side(side)
        self.compare_wrappers(side)
        python = self.host.program / '.venv' / 'Scripts' / 'python.exe'
        file_info(python)
        result = _run_owned(
            [str(python), '-I', '-B', '-X', 'utf8', '-c', _HEALTH_PROGRAM,
             str(self.host.program), identity['version']],
            cwd=self.host.program, env=WindowsBundleAdapter._environment(),
            timeout=min(180, self.host.timeout))
        self.verify_side(side)
        self.compare_wrappers(side)
        if result.returncode:
            raise TrustError('The managed application failed its actual installed health check.')
        return True

    def reopen(self):
        self.checkpoint = self.session.recover()
        if self.checkpoint is None:
            return None
        value, side = self.current()
        self.before = self._snapshot('A') if side == 'A' else None
        self.after = self._snapshot('B') if value['postimage'] is not None else None
        if value['plan'] is not None:
            self.plan = self.host.wrappers.reopen_wrapper_preparation(
                self.context('verify'), json_bytes(value['plan']),
                self.session._transaction_root(value) / 'preparation')
        return value, side

    def recover_owned(self):
        """Recover using protected paths and snapshots, never journal claims."""
        with locked(self.host.work, '.update.lock'):
            return self._recover_locked()

    def _recover_locked(self):
        self.lease.acquire()
        try:
            current = self.reopen()
            if current is None:
                return 'nothing-to-recover'
            value, side = current
            # Refuse foreign coordination bytes before any payload/wrapper move.
            # A crash before the compatibility journal write may leave exactly
            # the protected prior terminal journal, or no journal at all.
            self._journal_plan(value, 'complete' if side == 'B' else 'rolled-back')
            if side == 'B':
                if value['phase'] not in ('wrappers-complete', 'committed'):
                    raise ManagedRecoveryRequired('Committed B has no complete protected wrapper receipt; retain B and the veto.')
                self.health('B')
                self._finish_terminal('committed')
                return 'complete'
            if value['phase'] == 'aborted':
                self.health('A')
                self._finish_terminal('aborted')
                return 'rolled-back'
            if value['phase'] in ('bootstrap-started', 'finalization-started'):
                raise ManagedRecoveryRequired('Native child cleanup has no protected completion; preserve the veto and both program trees.')
            veto = self.host.root / leases.BOOTSTRAP_OWNER
            if value['phase'] == 'prepared' and not os.path.lexists(veto):
                # Publication precedes veto creation, and no payload mutation
                # can precede the later protected backup-ready epoch.
                previous = self.host.root / ('.carr-previous-' + value['transaction'])
                if os.path.lexists(previous):
                    raise ManagedRecoveryRequired('Unexpected retained app exists before mutation admission.')
                self.health('A')
                self._finish_terminal('aborted')
                return 'rolled-back'
            self.guard()
            previous = self.host.root / ('.carr-previous-' + value['transaction'])
            failed = self.host.work / ('failed-' + value['transaction'])
            if os.path.lexists(previous):
                self.verify_side('A', program=previous)
                if os.path.lexists(self.host.program):
                    directory(self.host.program)
                    if os.path.lexists(failed):
                        raise ManagedRecoveryRequired('The retained failed program already exists; preserve both trees.')
                    os.rename(self.host.program, failed)
                os.rename(previous, self.host.program)
                sync_directory(self.host.root)
            else:
                self.verify_side('A')
            # A partial prepare can restore only protected A or exact planned B.
            # Unknown partial Inno results are refused by the native adapter.
            if self.after is not None or self.plan is not None:
                self.host.wrappers.restore_wrappers(
                    self.context('restore'), self.before, self.after or self.plan,
                    lease_owner=self.lease.owner, cancelled=self.cancelled)
            else:
                self.compare_wrappers('A')
            self.health('A')
            self._finish_terminal('aborted')
            return 'rolled-back'
        finally:
            self.lease.release()


class _ManagedPayload(WindowsBundleAdapter):
    def __init__(self, flow):
        self.flow = flow
        host = flow.host
        super().__init__(host.maintenance.verifier.verify, timeout=host.timeout)

    def verify(self, root):
        flow, host = self.flow, self.flow.host
        root = Path(root).absolute()
        if root == host.program:
            if flow.checkpoint is None:
                identity = flow.admission.installed.setup
                record = host.maintenance.owned(host.root, identity.bundle_manifest_sha256,
                                                identity.setup_sha256)
                host.maintenance.bundle(root, identity.bundle_manifest_sha256, allow_installed=True)
                files, directories = host.maintenance.inventory(root)
                if files != record['files'] or directories != record['directories']:
                    raise TrustError('Managed A contains changed or foreign program files.')
            else:
                flow.verify_side('A', program=root)
            return
        if root.parent == host.root and root.name.startswith('.carr-previous-'):
            flow.verify_side('A', program=root)
            return
        if root.parent != host.work or not root.name.startswith('stage-'):
            raise TrustError('Managed staging is outside the owned transaction workspace.')
        identity = flow.admission.incoming.setup
        host.maintenance.bundle(root / 'bundle', identity.bundle_manifest_sha256)
        for name, digest in identity.files:
            if host.maintenance.sha(root.joinpath(*name.split('/'))) != digest:
                raise TrustError('Managed stage differs from the authenticated package.')

    def verify_rollback_current(self, root):
        if Path(root).absolute() != self.flow.host.program:
            raise TrustError('Managed rollback belongs to the original application directory.')
        self.flow.verify_side('A')

    def prepare(self, root, release):
        flow, host = self.flow, self.flow.host
        flow.lease.require()
        root = Path(root).absolute()
        if release != flow.admission.incoming.package.release:
            raise TrustError('Managed staging release differs from the exact admitted package.')
        token = root.name.removeprefix('stage-')
        reservation = flow.session.reserve(flow.admission, transaction=token)
        retained = flow.session.reservation_root(reservation)
        flow.before = host.wrappers.capture_wrapper_snapshot(
            flow.admission, host.root, retained / 'wrappers-a',
            lease_owner=flow.lease.owner, cancelled=flow.cancelled)
        flow.checkpoint = flow.session.begin(reservation, flow.before)
        flow._record_veto()
        package = retained / 'package'
        os.rename(root, package)
        os.rename(package / 'bundle', root)
        sync_directory(host.work)
        host.maintenance.bundle(root, flow.admission.incoming.setup.bundle_manifest_sha256)

    def activate(self, root, release):
        flow, host = self.flow, self.flow.host
        value = flow.guard()
        if value['phase'] != 'backup-ready' or root != host.program or release != _release(value):
            raise TrustError('Managed bootstrap lacks its exact protected backup and release.')
        _cancel(flow.cancelled)
        flow.checkpoint = flow.session._advance(flow.checkpoint, 'bootstrap-started')
        requested_cancel = flow.session.cancelled
        flow.session.cancelled = lambda: False
        try:
            try:
                host.maintenance._bootstrap(root)
            except host.maintenance.BootstrapCleanupError as error:
                raise ManagedRecoveryRequired(
                    'Managed bootstrap child cleanup is unconfirmed; retain all trees and the veto.') from error
            except Exception:
                # The configured, reviewed bootstrap finally either confirms
                # every Job/handle cleanup or raises BootstrapCleanupError.
                try:
                    flow.checkpoint = flow.session._advance(flow.checkpoint, 'bootstrap-stopped')
                except BaseException as publication_error:
                    raise ManagedRecoveryRequired(
                        'Confirmed bootstrap cleanup has no protected successor; retain both trees and the veto.') from publication_error
                raise
            try:
                flow.checkpoint = flow.session._advance(flow.checkpoint, 'payload-bootstrapped')
            except BaseException as publication_error:
                raise ManagedRecoveryRequired(
                    'Successful bootstrap has no protected cleanup successor; retain both trees and the veto.') from publication_error
        finally:
            flow.session.cancelled = requested_cancel
        _cancel(flow.cancelled)
        flow.guard()
        if not (root / '.venv' / '.installation-complete').is_file():
            raise TrustError('Managed offline bootstrap did not publish installation completion.')
        host.maintenance.bundle(root, value['after']['bundle_sha256'], allow_installed=True)
        package = flow.session._transaction_root(value) / 'package'
        flow.plan = host.wrappers.plan_managed_wrappers(
            flow.context('verify'), flow.before, package,
            flow.session._transaction_root(value) / 'preparation',
            lease_owner=flow.lease.owner, cancelled=flow.cancelled)
        flow.checkpoint = flow.session.publish_preparation(flow.checkpoint, flow.plan)
        host.wrappers.prepare_managed_wrappers(
            flow.context('prepare'), flow.plan, flow.before,
            lease_owner=flow.lease.owner, cancelled=flow.cancelled)
        flow.guard()
        # The durable exact veto exists before the host releases its lease. Inno
        # owns the same inode through its wrapper writes; no handle inheritance
        # or caller PID is used as activation/recovery authority.
        _cancel(flow.cancelled)
        flow.checkpoint = flow.session.begin_finalization(flow.checkpoint)
        requested_cancel = flow.session.cancelled
        # Do not abandon the evidence needed for safe rollback while an owned
        # native finalizer is between launch and confirmed cleanup. Cancellation
        # is checked again once the real postimage is protected.
        flow.session.cancelled = lambda: False
        uncertain = False
        try:
            flow.lease.release()
            try:
                _, flow.after = host.wrappers.finalize_wrappers(
                    flow.context('finalize'), flow.plan, flow.before, package / 'ResonanceSetup.exe',
                    cancelled=lambda: False)
            except ActivationCleanupError:
                uncertain = True
                raise
            except Exception as error:
                raise ManagedRecoveryRequired(
                    'Native finalization has no protected complete result; retain B, A and the owner veto.') from error
            finally:
                if not uncertain:
                    try:
                        flow.lease.acquire()
                    except BaseException as error:
                        raise ManagedRecoveryRequired(
                            'The host could not reacquire the exact installation lease after Inno cleanup.') from error
            flow.guard()
            flow.checkpoint = flow.session.publish_postimage(flow.checkpoint, flow.after)
        except ActivationCleanupError:
            raise
        except Exception as error:
            raise ManagedRecoveryRequired(
                'Native finalization completed but its protected result is incomplete; retain all recovery material.') from error
        finally:
            flow.session.cancelled = requested_cancel
        _cancel(flow.cancelled)

    def health(self, root, release):
        flow = self.flow
        value = flow.guard()
        if root != flow.host.program or release != _release(value) or value['phase'] != 'wrappers-complete':
            raise TrustError('Managed health is outside its protected completed-wrapper boundary.')
        flow.health('B')
        flow.health_proof = _Health(flow, flow.checkpoint, release,
                                   (_HEALTH_PROOF, flow, flow.checkpoint, release))
        return True


class ManagedUpdateHandoff:
    """The separately configured, explicitly invoked managed-update host."""
    def __init__(self, app, root, work, policy, active, pending, wrappers, *,
                 timeout=900, clock=time.time):
        if not 1 <= timeout <= 1800:
            raise TrustError('Invalid managed update timeout.')
        self.app, self.policy, self.active, self.pending = app, policy, active, pending
        self.root, self.work = directory(root), directory(work, create=True)
        self.program = self.root / 'app'
        self.wrappers, self.maintenance = wrappers, wrappers.maintenance
        self.timeout, self.clock, self._completed = timeout, clock, None
        self._configured = (app, policy, active, pending, wrappers, self.maintenance,
                            self.maintenance.verifier.verify, self.maintenance._bootstrap)
        self.contexts = ManagedContextStore(self.root, self.work, policy, active, pending,
                                           wrappers, data=app.root)
        self._context_owner = self.contexts
        self._external()

    @property
    def active_anchor(self):
        self._external()
        return self.contexts.active

    @property
    def pending_anchor(self):
        self._external()
        return self.contexts.pending

    def _external(self):
        if self.contexts is not self._context_owner:
            raise TrustError('Managed handoff owner or trusted configuration changed.')
        self.contexts._check()
        current = (self.app, self.policy, self.active, self.pending, self.wrappers, self.maintenance)
        if any(actual is not expected for actual, expected in zip(current, self._configured[:6])):
            raise TrustError('Managed handoff owner or trusted configuration changed.')
        if (self.maintenance.verifier.verify is not self._configured[6]
                or self.maintenance._bootstrap is not self._configured[7]
                or self.root != self.contexts.root or self.work != self.contexts.work
                or self.program != self.contexts.root / 'app' or self.app.root != self.contexts.data
                or self.wrappers.maintenance is not self.maintenance):
            raise TrustError('Managed handoff owner or trusted configuration changed.')
        _external_runtime(self.root, self.work, self.app.root, self.maintenance.verifier.verify)
        for module_path in (Path(__file__), Path(self.maintenance.__file__)):
            for path in (module_path.absolute(), module_path.resolve(strict=True)):
                if any(path.is_relative_to(root) for root in (self.root, self.work, self.app.root)):
                    raise TrustError('Managed helper code must remain outside replaceable roots.')
        import inspect
        path = Path(inspect.getfile(type(self.wrappers))).resolve(strict=True)
        if any(path.is_relative_to(root) for root in (self.root, self.work, self.app.root)):
            raise TrustError('The native wrapper adapter must remain outside replaceable roots.')

    def apply(self, admission, *, cancelled=lambda: False):
        self._external()
        self._completed = None
        admission = revalidate_managed_admission(admission, cancelled=cancelled)
        if admission.installed._store is not self.contexts.active or admission.installed.policy is not self.policy:
            raise TrustError('Managed activation does not belong to this configured owner.')
        with self.contexts.session(cancelled=cancelled) as session:
            flow = _Flow(self, session, admission, cancelled=cancelled)
            adapter = _ManagedPayload(flow)
            transaction = _ManagedTransaction(
                self.app, self.program, self.work, self.policy, _CommitAnchor(flow),
                adapter, idle_lease=flow.idle, clock=self.clock)
            flow.transaction = transaction
            try:
                result = transaction.apply(admission.incoming.package, cancelled=cancelled)
            except ActivationCleanupError:
                raise
            except Exception as error:
                if flow.checkpoint is not None:
                    current = self.contexts.active.load()
                    if ((current.sequence, current.digest) ==
                            (admission.incoming.setup.build, admission.incoming.package.release.sha256)):
                        raise ManagedRecoveryRequired('Managed B is already committed; preserve it and recover forward.') from error
                    try:
                        # Cleanup must not interpret a late requested cancel as
                        # permission to abandon or relabel a committed update.
                        session.cancelled = lambda: False
                        flow.cancelled = lambda: False
                        flow.recover_owned()
                    except BaseException as recovery_error:
                        raise ManagedRecoveryRequired('Managed rollback is incomplete; preserve both program trees, snapshots, backup and owner veto.') from recovery_error
                raise
            session.cancelled = lambda: False
            flow.cancelled = lambda: False
            if flow.recover_owned() != 'complete':
                raise ManagedRecoveryRequired('The committed managed update has not completed its protected finalization.')
            self._completed = admission.incoming.package.release
            return dict(result, profile='managed-inno', restart='not-requested',
                        transaction_context_sha256=flow.checkpoint.anchor.digest)

    def recover(self, *, cancelled=lambda: False):
        self._external()
        self._completed = None
        with self.contexts.session(cancelled=cancelled) as session:
            flow = _Flow(self, session, cancelled=cancelled)
            result = flow.recover_owned()
            if result == 'complete':
                value, _ = flow.current()
                self._completed = _release(value)
            return result

    def restart(self):
        """A separate explicit action after fresh protected B and wrapper checks."""
        self._external()
        if os.name != 'nt' or self._completed is None:
            raise TrustError('Restart requires a completed native managed update or recovery.')
        with self.contexts.session() as session:
            flow = _Flow(self, session)
            flow.lease.acquire()
            try:
                current = flow.reopen()
                if current is None:
                    raise TrustError('Managed restart has no protected completed transaction.')
                value, side = current
                if side != 'B' or value['phase'] != 'committed' or _release(value) != self._completed:
                    raise TrustError('Protected managed state changed before restart.')
                leases.require_clean_bootstrap(self.root)
                flow.verify_side('B')
                flow.compare_wrappers('B')
                executable = self.program / 'ResearchLibrary.exe'
                leases.plain(executable)
            finally:
                flow.lease.release()
            # The native launcher acquires its ordinary shared application lease
            # and lifetime Job; the host neither detaches it nor bypasses a veto.
            with leases.installation_lease(self.root):
                leases.require_clean_bootstrap(self.root)
                if self.contexts.active.load().digest != value['after']['package_sha256']:
                    raise TrustError('Protected active build changed before launcher start.')
                process = subprocess.Popen([str(executable)], cwd=self.program,
                                           env=WindowsBundleAdapter._environment(), close_fds=True)
            return {'status': 'restart-requested', 'pid': process.pid,
                    'source_commit': value['after']['source_commit']}
