"""Cross-process cooperative admission over existing job stores and native locks.

Reservations are estimates declared by trusted adapters. No process is killed,
no PID is taken as proof of liveness, and elapsed time never revokes a live lock.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
import os
from pathlib import Path
import re
import shutil
import threading
import time
from uuid import uuid4

from ..audio.jobs import _close_stage_resource
from ._state import atomic_json, local_path, read_json, regular, sync_directory
from ._locks import NativeLock
from .thermal import ThermalError, ThermalMonitor
from .models import (ResourceLimits, ResourceRequest, ResourceError, ResourceCancelled,
                     ResourceTimeout, ResourceUnavailable, ResourceConflict, ResourceStateError,
                     _seconds, _token)


_IDENTITY = re.compile(r'[0-9a-f]{32}')
# V1 receipts were generated exclusively by uuid4 (version nibble 4).
# V2 reserves nibble 8 and encodes a bounded slot in the first three digits;
# the remaining random generation bits still identify a unique operation.
_SLOT_GENERATION = re.compile(r'([0-9a-f]{3})[0-9a-f]{9}8[0-9a-f]{19}')
_SLOT_LEAF = re.compile(r'slot-([0-9a-f]{3})\.lock')
_MAX_SLOTS = 4096
_POLL_SECONDS = .05
# Keep the pre-upgrade UUID inventory bound. The new protocol adds at most
# one retained native leaf and one live generation receipt per bounded slot.
_MAX_RECORDS = 8192
_MAX_RECORD_BYTES = 32768
_PROCESS_ID, _PROCESS_TOKEN = os.getpid(), uuid4().hex
# Nested current-owner snapshot validation may borrow only this thread's gate.
_GATES = threading.local()
# Synchronous adapters may borrow only the innermost reservation in their own
# execution context and thread; a copied context cannot authorize another thread.
_ACTIVE_LEASE = ContextVar('carr_active_resource_lease', default=None)


def current_cpu_allowance():
    """Return the active checked lease's CPU slots, or None without a lease."""
    active = _ACTIVE_LEASE.get()
    if active is None:
        return None
    lease, thread = active
    if thread != threading.get_ident():
        raise ResourceStateError('A resource reservation cannot authorize another thread.')
    lease.checkpoint()
    return lease.request.cpu_slots


def _process_token():
    global _PROCESS_ID, _PROCESS_TOKEN
    if _PROCESS_ID != os.getpid():
        _PROCESS_ID, _PROCESS_TOKEN = os.getpid(), uuid4().hex
    return _PROCESS_TOKEN


def _read(path):
    if regular(path).st_size > _MAX_RECORD_BYTES:
        raise ResourceStateError('Resource policy or lease exceeds its bounded record size.')
    try:
        return read_json(path, limit=_MAX_RECORD_BYTES)
    except (ValueError, UnicodeError) as exc:
        raise ResourceStateError('Resource policy or lease is invalid; admission stopped.') from exc


def _admit_disk_directories(disks, identities):
    """Reject a changed selected directory, including replacement on the same volume."""
    for (path, _), identity in zip(disks, identities):
        try:
            info = regular(local_path(path, exists=True), directory=True)
        except (OSError, ValueError) as exc:
            raise ResourceStateError('The selected disk directory changed during admission.') from exc
        if (info.st_dev, info.st_ino) != identity:
            raise ResourceStateError('The selected disk directory changed during admission.')


def _slot_generation(slot):
    if type(slot) is not int or not 0 <= slot < _MAX_SLOTS:
        raise ResourceStateError('Invalid native reservation slot.')
    raw = uuid4().hex
    return f'{slot:03x}' + raw[3:12] + '8' + raw[13:]


def _slot_path(root, slot):
    return root / f'slot-{slot:03x}.lock'


def _slot_identity(path):
    info = regular(path)
    if info.st_size != 0:
        raise ResourceStateError('A retained reservation slot contains unexpected data.')
    return [info.st_dev, info.st_ino]


def _validate_record(value, identity, *, slot=None):
    expected = {'schema', 'id', 'operation_id', 'owner_pid', 'owner_token',
                'created', 'request', 'disk_volumes'}
    schema = 'carr-resource-lease/1'
    if slot is not None:
        expected |= {'slot', 'lock_identity'}
        schema = 'carr-resource-lease/2'
    if (not isinstance(value, dict) or set(value) != expected
            or value['schema'] != schema or value['id'] != identity
            or type(value['owner_pid']) is not int or value['owner_pid'] < 1
            or not isinstance(value['owner_token'], str) or not _IDENTITY.fullmatch(value['owner_token'])
            or type(value['created']) not in (int, float) or not 0 < value['created'] < 10 ** 12):
        raise ResourceStateError('Invalid live resource reservation identity.')
    if slot is not None and (type(value['slot']) is not int or value['slot'] != slot
            or not isinstance(value['lock_identity'], list) or len(value['lock_identity']) != 2
            or any(type(part) is not int or part < 0 for part in value['lock_identity'])):
        raise ResourceStateError('Invalid retained reservation slot identity.')
    try:
        _token(value['operation_id'], 'operation identity')
        request = ResourceRequest.from_dict(value['request'])
        if any(not path.is_absolute() for path, _ in request.disks):
            raise ValueError('A saved disk directory must be absolute.')
        if (not isinstance(value['disk_volumes'], list)
                or len(value['disk_volumes']) != len(request.disks)
                or any(not isinstance(volume, str) or not re.fullmatch(r'[0-9]+', volume)
                       for volume in value['disk_volumes'])):
            raise ValueError('Invalid disk volume binding.')
    except ValueError as exc:
        raise ResourceStateError('Invalid live resource reservation request.') from exc
    return value


def _check_stop(cancelled):
    if cancelled():
        raise ResourceCancelled('Resource admission was cancelled before starting heavy work.')


class ResourceLease:
    def __init__(self, broker, record, lock, cancelled, run_timeout):
        self.broker, self.record, self._lock = broker, record, lock
        self.id, self.operation_id = record['id'], record['operation_id']
        self.request = ResourceRequest.from_dict(record['request'])
        self._cancelled, self._stopped = cancelled, False
        self._started, self._timeout = time.monotonic(), run_timeout
        self._pid, self._released = os.getpid(), False
        self.cleanup_pending = False
        self._thermal_monitor = None

    def cancelled(self):
        """A stop signal only. Resources stay held until the worker is cleaned up."""
        if self._released or self._pid != os.getpid():
            return True
        self._stopped = self._stopped or bool(self._cancelled())
        return self.observed_cancelled()

    def observed_cancelled(self):
        """Read owned Stop/deadline/thermal state without reentering the caller."""
        if self._released or self._pid != os.getpid():
            return True
        thermal_stop = self._thermal_monitor is not None and self._thermal_monitor.fault() is not None
        return self._stopped or thermal_stop or (self._timeout is not None and time.monotonic() - self._started >= self._timeout)

    def checkpoint(self):
        if self._pid != os.getpid() or self._released or not self._lock.held:
            raise ResourceStateError('This resource reservation is not held by the current process.')
        self._stopped = self._stopped or bool(self._cancelled())
        if self._stopped:
            raise ResourceCancelled('Operation cancelled; finish native worker cleanup before leaving the reservation.')
        if self._thermal_monitor is not None:
            failure = self._thermal_monitor.fault()
            if failure is not None:
                raise ResourceCancelled(failure)
        if self._timeout is not None and time.monotonic() - self._started >= self._timeout:
            raise ResourceTimeout('Operation exceeded its cooperative execution time allowance.')

    def release(self):
        if self._released:
            return
        if self._pid != os.getpid():
            raise ResourceStateError('A child process cannot release its parent reservation.')
        if self._thermal_monitor is not None:
            self._thermal_monitor.close()
        attempted = False

        def release_once(lock):
            nonlocal attempted
            if attempted:
                return
            attempted = True
            try:
                lock.release()
            finally:
                if not lock.held:
                    self._released = True

        with _close_stage_resource(self._lock, label='Resource reservation lock', close=release_once):
            try:
                with self.broker._gate(time.monotonic() + 5, lambda: False):
                    path = self.broker.leases_root / (self.id + '.json')
                    if os.path.lexists(path):
                        value = _read(path)
                        if value != self.record:
                            raise ResourceStateError('Reservation identity changed before release.')
                        path.unlink()
                        sync_directory(path.parent)
                    # Other callers must not observe a live lock after its
                    # corresponding record has been removed.
                    release_once(self._lock)
            except ResourceTimeout:
                # Closing the native lock is sufficient to release ownership.
                # The next admission reaps the now-unlocked stale metadata.
                self.cleanup_pending = True


class ResourceBroker:
    def __init__(self, directory, *, limits=None, policy_path=None, cancelled=lambda: False,
                 _application_policy=False):
        if limits is not None and not isinstance(limits, ResourceLimits):
            raise TypeError('A typed resource policy is required.')
        self.root = local_path(directory)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        local_path(self.root, exists=True)
        self.leases_root = self.root / 'leases'
        self.leases_root.mkdir(mode=0o700, exist_ok=True)
        local_path(self.leases_root, exists=True)
        self.policy_path = local_path(policy_path or self.root / 'resources.json')
        if type(_application_policy) is not bool:
            raise TypeError('The application policy mode must be explicit.')
        if _application_policy and self.policy_path != (
                self.root.parent.parent / 'state' / 'operations' / 'resources.json'):
            raise ResourceConflict('Application resources require the canonical policy location.')
        binding = self.root / '.policy-location.json'
        if self.policy_path in (binding, self.root / '.admission.lock') or self.policy_path.is_relative_to(self.leases_root):
            raise ValueError('Resource policy must not replace coordinator or live-lease files.')
        self.policy_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._gate(time.monotonic() + 5, cancelled):
            location = ({'schema': 'carr-application-resource-policy/1',
                         'path': 'state/operations/resources.json'} if _application_policy else
                        {'schema': 'carr-resource-policy-location/1', 'path': str(self.policy_path)})
            binding_exists = os.path.lexists(binding)
            previous = _read(binding) if binding_exists else None
            if not binding_exists:
                atomic_json(binding, location)
            elif previous != location:
                # Runtime coordination is not part of typed backup. If an owner
                # copies a complete library directory, the application policy
                # remains relative to that library; never open the old root.
                # Migrate only the older exact application-policy shape while
                # no reservation in THIS coordinator holds a native lock.
                legacy = (type(previous) is dict
                          and set(previous) == {'schema', 'path'}
                          and previous['schema'] == 'carr-resource-policy-location/1'
                          and isinstance(previous['path'], str))
                legacy_path = Path(previous['path']) if legacy else None
                if (not _application_policy or not legacy
                        or not legacy_path.is_absolute()
                        or legacy_path.parts[-3:] != ('state', 'operations', 'resources.json')
                        or self._active(cancelled=cancelled)):
                    raise ResourceConflict('This runtime coordinator is already bound to another policy path.')
                _check_stop(cancelled)
                atomic_json(binding, location, replace=True)
            if not os.path.lexists(self.policy_path):
                atomic_json(self.policy_path, {'schema': 'carr-resource-policy/1',
                            'limits': (limits or ResourceLimits()).to_dict()})
            elif limits is not None and self.limits != limits:
                raise ResourceConflict('A different resource policy already exists. Use configure() explicitly.')
            self.limits

    @classmethod
    def for_app(cls, root, *, limits=None, cancelled=lambda: False):
        root = local_path(root, exists=True)
        regular(root, directory=True)
        return cls(root / 'runtime' / 'resources', limits=limits,
                   policy_path=root / 'state' / 'operations' / 'resources.json', cancelled=cancelled,
                   _application_policy=True)

    @property
    def limits(self):
        value = _read(self.policy_path)
        if (not isinstance(value, dict) or set(value) != {'schema', 'limits'}
                or value['schema'] != 'carr-resource-policy/1'):
            raise ResourceStateError('Unsupported saved resource policy.')
        try:
            return ResourceLimits.from_dict(value['limits'])
        except ValueError as exc:
            raise ResourceStateError('Saved resource limits are invalid.') from exc

    @contextmanager
    def _gate(self, deadline, cancelled):
        path = self.root / '.admission.lock'
        held = getattr(_GATES, 'held', None)
        if held is None:
            held = _GATES.held = {}
        key = str(path)
        previous = held.get(key)
        if previous is not None and key in getattr(_GATES, 'borrowable', ()):
            if cancelled():
                raise ResourceCancelled('Resource admission was cancelled before starting heavy work.')
            lock, pid, root_identity = previous
            current_root = regular(local_path(self.root, exists=True), directory=True)
            current = regular(local_path(path, exists=True))
            descriptor = lock.lock._context.lock_file_fd
            opened = os.fstat(descriptor) if descriptor is not None else None
            if (pid != os.getpid() or not lock.held
                    or (current_root.st_dev, current_root.st_ino) != root_identity
                    or opened is None
                    or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
                raise ResourceStateError('The retained admission root or native lock changed.')
            yield
            return
        # This one fixed gate is reused across admissions; never unlink it on release.
        lock = NativeLock(path, retain_path=True)
        attempted = False
        while True:
            if cancelled():
                raise ResourceCancelled('Resource admission was cancelled before starting heavy work.')
            if attempted and time.monotonic() >= deadline:
                raise ResourceTimeout('Timed out waiting for the shared resource coordinator.')
            attempted = True
            if lock.acquire():
                with _close_stage_resource(lock, label='Resource admission lock',
                                           close=lambda item: item.release()):
                    root_info = regular(local_path(self.root, exists=True), directory=True)
                    held[key] = (lock, os.getpid(), (root_info.st_dev, root_info.st_ino))
                    try:
                        if cancelled():
                            raise ResourceCancelled('Resource admission was cancelled before starting heavy work.')
                        yield
                    finally:
                        del held[key]
                return
            if time.monotonic() >= deadline:
                raise ResourceTimeout('Timed out waiting for the shared resource coordinator.')
            time.sleep(min(_POLL_SECONDS, max(0, deadline - time.monotonic())))

    @contextmanager
    def _maintenance_gate(self, deadline, cancelled):
        """Borrow only a newly acquired maintenance owner's native admission."""
        key = str(self.root / '.admission.lock')
        permitted = getattr(_GATES, 'borrowable', None)
        if permitted is None:
            permitted = _GATES.borrowable = set()
        if key in permitted:
            raise ResourceConflict('Another maintenance operation owns this admission gate.')
        with self._gate(deadline, cancelled):
            permitted.add(key)
            try:
                yield
            finally:
                permitted.remove(key)

    def _active(self, *, cancelled=lambda: False):
        """Called under the coordinator lock; native lock ownership is decisive."""
        _check_stop(cancelled)
        local_path(self.leases_root, exists=True)
        _check_stop(cancelled)
        identities, slots, generations = set(), {}, {}
        legacy_entries = 0
        with _close_stage_resource(os.scandir(self.leases_root),
                                   label='Resource lease inventory') as entries:
            for index, entry in enumerate(entries):
                _check_stop(cancelled)
                if index >= _MAX_RECORDS + 2 * _MAX_SLOTS:
                    raise ResourceStateError('Resource lease inventory exceeds its safety limit.')
                path = self.leases_root / entry.name
                try:
                    regular(path)
                except FileNotFoundError:
                    # A timed-out owner may release its native lock outside
                    # _gate; the lock leaf may then vanish during enumeration.
                    # Only tolerate that exact namespace, not missing JSON,
                    # pending files, denied paths or invalid directory roots.
                    if path.suffix != '.lock' or not _IDENTITY.fullmatch(path.stem):
                        raise
                    regular(self.leases_root, directory=True)
                _check_stop(cancelled)
                if entry.name.startswith('.pending-'):
                    legacy_entries += 1
                    if legacy_entries > _MAX_RECORDS:
                        raise ResourceStateError('Legacy resource inventory exceeds its safety limit.')
                    # All publications in this private namespace hold _gate.
                    path.unlink()
                    continue
                slot_leaf = _SLOT_LEAF.fullmatch(path.name)
                if slot_leaf:
                    slot = int(slot_leaf.group(1), 16)
                    slots[slot] = path
                    continue
                if path.suffix not in ('.json', '.lock') or not _IDENTITY.fullmatch(path.stem):
                    raise ResourceStateError('Unexpected resource lease namespace entry.')
                generation = _SLOT_GENERATION.fullmatch(path.stem)
                if generation:
                    if path.suffix != '.json':
                        raise ResourceStateError('A retained reservation generation has an unexpected native lock.')
                    slot = int(generation.group(1), 16)
                    if slot in generations:
                        raise ResourceStateError('Multiple generations claim the same native reservation slot.')
                    generations[slot] = path
                else:
                    legacy_entries += 1
                    if legacy_entries > _MAX_RECORDS:
                        raise ResourceStateError('Legacy resource inventory exceeds its safety limit.')
                    identities.add(path.stem)
        if not generations.keys() <= slots.keys():
            raise ResourceStateError('A retained resource reservation lost its native slot.')
        result = []
        # V2: a permanent bounded native leaf is never removed by release or
        # stale recovery. The separate generation receipt retains the unique
        # operation identity and binds the exact slot inode.
        for slot, slot_path in sorted(slots.items()):
            _check_stop(cancelled)
            receipt = generations.get(slot)
            value = None
            before = _slot_identity(slot_path)
            if receipt is not None:
                value = _validate_record(_read(receipt), receipt.stem, slot=slot)
                _check_stop(cancelled)
                if value['lock_identity'] != before:
                    raise ResourceStateError('A retained reservation slot was replaced.')
            # Recovery observes an existing slot; creating a new inode here
            # would destroy the evidence that the observed slot disappeared.
            probe = NativeLock(slot_path, retain_path=True, existing_only=True)
            try:
                acquired = probe.acquire()
            except FileNotFoundError as exc:
                raise ResourceStateError('A retained resource slot disappeared during recovery.') from exc
            if acquired:
                with _close_stage_resource(probe, label='Stale retained resource lock',
                                           close=lambda item: item.release()):
                    _check_stop(cancelled)
                    held = os.fstat(probe.lock._context.lock_file_fd)
                    if [held.st_dev, held.st_ino] != before or _slot_identity(slot_path) != before:
                        raise ResourceStateError('A retained reservation slot changed during recovery.')
                    if receipt is not None:
                        if _read(receipt) != value:
                            raise ResourceStateError('A stale reservation generation changed during recovery.')
                        _check_stop(cancelled)
                        receipt.unlink()
                continue
            _check_stop(cancelled)
            if value is None:
                raise ResourceStateError('A live retained reservation slot has no valid generation record.')
            if _slot_identity(slot_path) != before:
                raise ResourceStateError('A retained reservation slot changed during admission.')
            result.append(value)
        # V1 receipts do not bind a native inode. Never unlink either legacy
        # leaf during admission, including stale recovery. Retire only a
        # positively observed unlocked lock, retaining its original bytes.
        # A receipt without its lock is ambiguous and requires offline review.
        for identity in sorted(identities):
            _check_stop(cancelled)
            path = self.leases_root / (identity + '.json')
            lock_path = path.with_suffix('.lock')
            try:
                before = _slot_identity(lock_path)
            except FileNotFoundError:
                if os.path.lexists(path):
                    raise ResourceStateError('Legacy resource receipt has no native lock; stop old workers and resolve it offline.')
                continue
            probe = NativeLock(lock_path, retain_path=True, existing_only=True)
            try:
                acquired = probe.acquire()
            except FileNotFoundError as exc:
                raise ResourceStateError('A legacy resource lock disappeared during retirement.') from exc
            if acquired:
                with _close_stage_resource(probe, label='Retired legacy resource lock',
                                           close=lambda item: item.release()):
                    _check_stop(cancelled)
                    held = os.fstat(probe.lock._context.lock_file_fd)
                    if [held.st_dev, held.st_ino] != before or _slot_identity(lock_path) != before:
                        raise ResourceStateError('A legacy resource lock changed during retirement.')
                _check_stop(cancelled)
                if _slot_identity(lock_path) != before:
                    raise ResourceStateError('A legacy resource lock changed during release.')
                continue
            _check_stop(cancelled)
            if _slot_identity(lock_path) != before:
                raise ResourceStateError('A live legacy resource lock changed during admission.')
            if not os.path.lexists(path):
                raise ResourceStateError('A live resource lock has no valid reservation record.')
            value = _read(path)
            _validate_record(value, identity)
            if _slot_identity(lock_path) != before:
                raise ResourceStateError('A live legacy resource lock changed during validation.')
            result.append(value)
        _check_stop(cancelled)
        return result

    @staticmethod
    def _fits_policy(request, limits):
        for name in ('cpu_slots', 'memory_bytes', 'disk_bytes'):
            amount = request.total_disk_bytes if name == 'disk_bytes' else getattr(request, name)
            if amount > getattr(limits, name):
                raise ResourceUnavailable(f'Requested {name} exceeds the saved cooperative resource policy.')
        if request.gpu_device is not None:
            maximum = dict(limits.gpu_devices).get(request.gpu_device)
            if maximum is None:
                raise ResourceUnavailable('Selected GPU has no explicit configured capacity; no device fallback was performed.')
            if request.gpu_memory_bytes > maximum:
                raise ResourceUnavailable('Requested GPU memory exceeds its configured capacity.')

    @staticmethod
    def _usage(active):
        return {name: sum(ResourceRequest.from_dict(item['request']).total_disk_bytes
                          if name == 'disk_bytes' else item['request'][name] for item in active)
                for name in ('cpu_slots', 'memory_bytes', 'disk_bytes')}

    def _reason(self, request, volumes, active, limits):
        self._fits_policy(request, limits)
        if len(active) >= limits.max_leases:
            return 'active reservation slots'
        usage = self._usage(active)
        for name in usage:
            amount = request.total_disk_bytes if name == 'disk_bytes' else getattr(request, name)
            if usage[name] + amount > getattr(limits, name):
                return name
        devices = set(request.devices)
        for item in active:
            other = item['request']
            if request.gpu_device is not None and other['gpu_device'] == request.gpu_device:
                return 'exclusive GPU device'
            if devices.intersection(other['devices']):
                return 'exclusive audio or capture device'
        needed, representatives = {}, {}
        for (path, amount), volume in zip(request.disks, volumes):
            regular(local_path(path, exists=True), directory=True)
            if str(path.stat().st_dev) != volume:
                raise ResourceStateError('The selected disk volume changed during admission.')
            needed[volume] = needed.get(volume, 0) + amount
            representatives[volume] = path
        for volume, amount in needed.items():
            committed = sum(size for item in active
                            for (_, size), used_volume in zip(ResourceRequest.from_dict(item['request']).disks,
                                                              item['disk_volumes']) if used_volume == volume)
            if shutil.disk_usage(representatives[volume]).free < committed + amount + limits.min_free_disk_bytes:
                return 'actual free disk reserve'
        return None

    def configure(self, limits, *, timeout=5):
        if not isinstance(limits, ResourceLimits):
            raise TypeError('A typed resource policy is required.')
        deadline = time.monotonic() + _seconds(timeout, 'Policy wait timeout')
        with self._gate(deadline, lambda: False):
            active = self._active()
            if active and self.limits.thermal != limits.thermal:
                raise ResourceConflict('Thermal policy cannot change while reservations are active.')
            if len(active) > limits.max_leases or any(self._usage(active)[name] > getattr(limits, name)
                                                     for name in ('cpu_slots', 'memory_bytes', 'disk_bytes')):
                raise ResourceConflict('New resource limits would invalidate existing reservations.')
            for record in active:
                try:
                    self._fits_policy(ResourceRequest.from_dict(record['request']), limits)
                except ResourceUnavailable as exc:
                    raise ResourceConflict('New resource limits would invalidate an existing reservation.') from exc
            atomic_json(self.policy_path, {'schema': 'carr-resource-policy/1', 'limits': limits.to_dict()}, replace=True)
        return limits

    @contextmanager
    def reserve(self, request, *, operation_id, cancelled=lambda: False, timeout=60, run_timeout=None):
        if not isinstance(request, ResourceRequest) or not callable(cancelled):
            raise TypeError('Admission requires a typed request and a cancellation callback.')
        _token(operation_id, 'operation identity')
        timeout = _seconds(timeout, 'Admission wait timeout')
        run_timeout = _seconds(run_timeout, 'Execution timeout', allow_none=True)
        if cancelled():
            raise ResourceCancelled('Resource admission was cancelled before starting heavy work.')
        disks, volumes, disk_identities = [], [], []
        for incoming, amount in request.disks:
            path = local_path(incoming, exists=True)
            info = regular(path, directory=True)
            disks.append((path, amount))
            volumes.append(str(info.st_dev))
            disk_identities.append((info.st_dev, info.st_ino))
        if disks:
            offset = int(request.disk_path is not None)
            request = replace(request, disk_path=disks[0][0] if offset else None,
                              additional_disks=tuple(disks[offset:]))
        deadline, lease, attempted = time.monotonic() + timeout, None, False
        reason = 'shared resources'
        # Cover the admission gate exit too: a release error after publication
        # must not strand a reservation before the first checkpoint.
        with _close_stage_resource(None, label='Resource reservation',
                                   close=lambda _: lease.release() if lease is not None else None):
            while lease is None:
                if cancelled():
                    raise ResourceCancelled('Resource admission was cancelled while waiting.')
                if attempted and time.monotonic() >= deadline:
                    # The final polling sleep may cross the deadline. Keep the
                    # last observed cause without another admission attempt.
                    raise ResourceTimeout('Timed out waiting for ' + reason + '; heavy work was not started.')
                attempted = True
                with self._gate(deadline, cancelled):
                    limits, active = self.limits, self._active(cancelled=cancelled)
                    _check_stop(cancelled)
                    if any(item['operation_id'] == operation_id for item in active):
                        raise ResourceConflict('This operation already holds a resource reservation.')
                    _admit_disk_directories(disks, disk_identities)
                    reason = self._reason(request, volumes, active, limits)
                    # Do not introduce the V2 namespace while old workers own
                    # V1 reservations. Their final release still follows V1.
                    if reason is None and any(item['schema'] == 'carr-resource-lease/1' for item in active):
                        reason = 'legacy resource reservations to finish'
                    if reason is None:
                        used_slots = {item['slot'] for item in active if item['schema'] == 'carr-resource-lease/2'}
                        slot = next((index for index in range(limits.max_leases)
                                     if index not in used_slots), None)
                        if slot is None:
                            raise ResourceStateError('No unoccupied retained reservation slot.')
                        identity = _slot_generation(slot)
                        lock = NativeLock(_slot_path(self.leases_root, slot), retain_path=True)
                        if not lock.acquire():
                            raise ResourceConflict('Reservation slot is already locked.')
                        try:
                            held = os.fstat(lock.lock._context.lock_file_fd)
                            record = {'schema': 'carr-resource-lease/2', 'id': identity,
                                      'slot': slot, 'lock_identity': [held.st_dev, held.st_ino],
                                      'operation_id': operation_id, 'owner_pid': os.getpid(),
                                      'owner_token': _process_token(), 'created': time.time(),
                                      'request': request.to_dict(), 'disk_volumes': volumes}
                            if cancelled():
                                raise ResourceCancelled('Resource admission was cancelled before publication.')
                            _admit_disk_directories(disks, disk_identities)
                            atomic_json(self.leases_root / (identity + '.json'), record)
                            lease = ResourceLease(self, record, lock, cancelled, run_timeout)
                        except BaseException:
                            with _close_stage_resource(lock, label='Unpublished resource lock',
                                                       close=lambda item: item.release()):
                                raise
                if lease is None:
                    if cancelled():
                        raise ResourceCancelled('Resource admission was cancelled while waiting.')
                    if time.monotonic() >= deadline:
                        raise ResourceTimeout('Timed out waiting for ' + reason + '; heavy work was not started.')
                    time.sleep(min(_POLL_SECONDS, max(0, deadline - time.monotonic())))
            # The captured policy cannot be replaced while this lease is active.
            # Do not execute the hardware query while holding the admission gate.
            lease.checkpoint()
            if limits.thermal is not None:
                lease._thermal_monitor = ThermalMonitor(limits.thermal)
                try:
                    lease._thermal_monitor.start()
                except ThermalError as exc:
                    raise ResourceUnavailable(str(exc)) from exc
                lease.checkpoint()
            _admit_disk_directories(disks, disk_identities)
            token = _ACTIVE_LEASE.set((lease, threading.get_ident()))
            try:
                yield lease
            finally:
                _ACTIVE_LEASE.reset(token)

    def snapshot(self, *, timeout=5, cancelled=lambda: False):
        with self._gate(time.monotonic() + _seconds(timeout, 'Snapshot timeout'), cancelled):
            active, limits = self._active(cancelled=cancelled), self.limits
            _check_stop(cancelled)
            result = {'schema': 'carr-resource-snapshot/1', 'limits': limits.to_dict(),
                    'usage': self._usage(active), 'leases': active,
                    'gpu_devices_reserved': sorted(item['request']['gpu_device'] for item in active
                                                   if item['request']['gpu_device'] is not None),
                    'exclusive_devices': sorted(device for item in active for device in item['request']['devices']),
                    'measurement': 'declared cooperative reservations, not measured CPU/RAM/VRAM usage'}
        _check_stop(cancelled)
        return result

    def capabilities(self):
        return {'schema': 'carr-resource-capabilities/1',
                'coordination': 'native cross-process file locks', 'pid_based_reaping': False,
                'scope': 'cooperating callers using this same broker directory',
                'cpu_policy': 'declared slots; no affinity or operating-system CPU enforcement',
                'memory_policy': 'declared estimates; no physical RAM/VRAM measurement or memory sandbox',
                'disk_policy': 'declared peak bytes plus queried free bytes per selected filesystem',
                'devices': 'exclusive canonical IDs supplied by actual device adapters; no device enumeration',
                'crash_recovery': 'unlocked reservations reclaimed on the next admission or snapshot',
                'orphan_native_workers_managed': False, 'network_sandbox': False,
                'execution_cancellation': 'cooperative; live reservations are never expired or forcibly revoked',
                'thermal_policy': 'optional selected NVIDIA GPU driver telemetry; cooperative Stop on limit or missing/overdue observation; not CPU measurement or a hardware interlock',
                'configured_limits': self.limits.to_dict()}
