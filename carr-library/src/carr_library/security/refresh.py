"""One cancellable background renewal at a time, with durable bounded backoff.

There is no built-in endpoint. An owner adapter resolves its OS-vault credential
reference, enforces its HTTPS/redirect policy and bounded network timeout, and
returns signed bytes. Requests contain no library paths, documents or searches.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import os
import random
import secrets
import threading
import time
from typing import Protocol

from .credentials import validate_profile_id, validate_reference
from ..delivery_contract import Capability, ProviderCapabilities, Readiness, provider_status
from ._files import BusyError, TrustError, atomic_write, json_bytes, json_value, locked, read_bytes
from .entitlements import EntitlementStore, ReviewRequired


@dataclass(frozen=True)
class RefreshRequest:
    product: str
    subject: str
    device: str | None
    entitlement_id: str
    after_sequence: int
    nonce: str
    credential_profile_id: str
    credential_reference: str
    timeout_seconds: float


class AuthorityTransport(Protocol):
    """Explicit owner infrastructure; declarations do not establish qualification."""
    def describe(self) -> ProviderCapabilities: ...
    def renew(self, request: RefreshRequest, cancelled: threading.Event) -> bytes: ...


class RefreshWorker:
    def __init__(self, store: EntitlementStore, transport: AuthorityTransport,
                 credential_reference: str, *, profile_id: str, clock=time.time, jitter=random.random,
                 timeout_seconds=20.0):
        validate_profile_id(profile_id)
        validate_reference(credential_reference, profile_id)
        self._check_provider(transport)
        if type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= 60:
            raise TrustError('Invalid authority timeout.')
        self.store, self.transport = store, transport
        self.profile_id = profile_id
        self.credential_reference, self.clock, self.jitter = credential_reference, clock, jitter
        self.timeout_seconds = float(timeout_seconds)
        self.path = store.root / 'refresh-schedule.json'
        self._guard = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._checking = False
        self._cancel = None
        self._last = 'Automatic renewal has not run.'
        self._schedule = self._load()
        self._schedule_dirty = False
        if self._schedule['review']:
            self._last = 'Renewal requires explicit review. The last verified entitlement is retained.'

    @staticmethod
    def _check_provider(provider):
        status = provider_status(provider, family='entitlement')
        if status.state != Readiness.DECLARED or Capability.SIGNED_RENEWAL not in status.capabilities:
            raise TrustError('An explicitly configured signed-renewal provider is required.')

    def _load(self):
        if not os.path.lexists(self.path):
            return {'version': 1, 'failures': 0, 'next_attempt': 0, 'review': False}
        value = json_value(read_bytes(self.path, 2048), maximum=2048)
        if (type(value) is not dict or set(value) != {'version', 'failures', 'next_attempt', 'review'}
                or type(value['version']) is not int or value['version'] != 1
                or type(value['failures']) is not int or not 0 <= value['failures'] <= 32
                or type(value['next_attempt']) is not int or not 0 <= value['next_attempt'] <= 4102444800
                or type(value['review']) is not bool):
            raise TrustError('Invalid renewal schedule. Review client settings.')
        return value

    @property
    def message(self):
        with self._guard:
            return self._last

    @property
    def running(self):
        with self._guard:
            return self._checking or (self._thread is not None and self._thread.is_alive())

    def _reload_schedule(self):
        # The active-operation lease serializes admission and schedule commits.
        # A second worker may have advanced durable backoff or review since
        # this instance was created. Never discard an unsaved local guard.
        was_review = self._schedule['review']
        durable = self._load()
        if not self._schedule_dirty or durable == self._schedule:
            self._schedule = durable
            self._schedule_dirty = False
        else:
            local = self._schedule
            self._schedule = {'version': 1,
                'failures': max(local['failures'], durable['failures']),
                'next_attempt': max(local['next_attempt'], durable['next_attempt']),
                'review': local['review'] or durable['review']}
        if self._schedule['review'] != was_review:
            with self._guard:
                self._last = ('Renewal requires explicit review. The last verified entitlement is retained.'
                              if self._schedule['review'] else
                              'Renewal review acknowledged by another client. The last verified entitlement is retained.')

    def _save(self, value):
        with locked(self.store.root, '.refresh.lock'):
            atomic_write(self.path, json_bytes(value))
        self._schedule = value
        self._schedule_dirty = False

    def _now(self):
        try:
            value = self.clock()
            if type(value) not in (int, float) or not 0 <= value <= 4102444800:
                raise ValueError('Invalid UTC clock.')
            return int(value)
        except Exception:
            raise TrustError('The renewal UTC clock is unavailable or invalid.') from None

    def _next_attempt(self, delay):
        value = self._now() + delay
        if not 0 <= value <= 4102444800:
            raise TrustError('The renewal schedule exceeds the supported UTC range.')
        return value

    def _retry_delay(self, count):
        try:
            sample = self.jitter()
            if type(sample) not in (int, float) or not -float('inf') < sample < float('inf'):
                raise ValueError('Invalid retry jitter.')
            jitter = min(1.0, max(0.0, sample))
        except Exception:
            raise TrustError('The renewal retry timing is unavailable or invalid.') from None
        delay = min(3600, 60 * 2 ** min(count - 1, 6))
        return min(3600, int(delay * (0.8 + 0.4 * jitter)))

    def tick(self, *, manual=False, cancelled=lambda: False):
        """Admit one due renewal from a background host or existing user job.

        Local vault/file/signature checks can block, so GUI callbacks must use
        IdleRenewalHost or the application's existing job executor.
        """
        if type(manual) is not bool:
            raise TrustError('Manual renewal admission must be explicit.')
        with self._guard:
            if self._stop.is_set() or cancelled() or self._checking or (self._thread is not None and self._thread.is_alive()):
                return False
            # Publish cancellation authority before any potentially blocking
            # provider/vault admission, not only after those checks finish.
            admission = threading.Event()
            self._cancel = admission
            self._checking = True
        lease = ExitStack()
        transferred = False
        try:
            try:
                lease.enter_context(locked(self.store.root, '.refresh-active.lock'))
            except BusyError:
                return False
            if self._stop.is_set() or admission.is_set() or cancelled():
                return False
            self._check_provider(self.transport)
            if self._stop.is_set() or admission.is_set() or cancelled():
                return False
            self._reload_schedule()
            if self._stop.is_set() or admission.is_set() or cancelled():
                return False
            grant = self.store.current()
            if (self._stop.is_set() or admission.is_set() or cancelled()
                    or grant is None or not grant.needs_refresh):
                return False
            now = self._now()
            due = self._schedule['next_attempt'] or grant.issued_at + grant.refresh_interval
            if self._schedule['review'] or (not manual and now < due):
                return False
            request = RefreshRequest(grant.product, grant.subject, grant.device,
                                     grant.entitlement_id, grant.sequence, secrets.token_hex(16),
                                     self.profile_id, self.credential_reference, self.timeout_seconds)
            with self._guard:
                # Reuse the same cancellation event throughout admission and
                # execution: a cancelled local check cannot grant a late connection.
                if self._stop.is_set() or admission.is_set() or cancelled():
                    return False
                self._thread = threading.Thread(target=self._run_with_lease, args=(request, admission, lease),
                                                name='carr-entitlement-refresh', daemon=True)
                self._last = 'Checking the configured authority in the background.'
                try:
                    self._thread.start()
                except Exception:
                    admission.set()
                    self._thread = None
                    self._last = 'Automatic renewal could not start. The last verified entitlement is retained.'
                    raise TrustError(self._last) from None
                transferred = True
                return True
        finally:
            try:
                if not transferred:
                    lease.close()
            finally:
                with self._guard:
                    self._checking = False

    def _run_with_lease(self, request, cancelled, lease):
        # Keep the OS lock through even an uncooperative transport, protected
        # state publication and schedule save. close() only cancels; it does
        # not transfer the lock while the operation can still finish.
        with lease:
            self._run(request, cancelled)

    def _run(self, request, cancelled):
        deadline = time.monotonic() + request.timeout_seconds
        def guard():
            if self._stop.is_set() or cancelled.is_set():
                raise InterruptedError('Renewal was cancelled before protected publication.')
            if time.monotonic() >= deadline:
                raise TimeoutError('The authority exceeded its time budget.')
        # Persist an uncertainty barrier before any authority request. If the
        # process dies or outcome persistence fails, other workers must not
        # silently retry with an unknown outcome (including changed terms).
        previous = self._schedule.copy()
        pending = {'version': 1, 'failures': previous['failures'],
                   'next_attempt': 0, 'review': True}
        try:
            guard()
        except (InterruptedError, TimeoutError):
            return
        try:
            self._save(pending)
        except (TrustError, OSError):
            with self._guard:
                self._last = 'Renewal was not sent because its safety state could not be saved.'
            return
        acceptance_started = False
        try:
            guard()
            raw = self.transport.renew(request, cancelled)
            guard()
            acceptance_started = True
            grant = self.store.accept(raw, expected_nonce=request.nonce, guard=guard)
        except ReviewRequired:
            value = {'version': 1, 'failures': min(32, previous['failures'] + 1),
                     'next_attempt': 0, 'review': True}
            message = 'The authority response needs explicit review. The last verified entitlement is retained.'
        except Exception:
            # A failed accept can have advanced the protected anchor already.
            # Do not retry (or restore a cancelled schedule) unless the prior
            # sequence is still readable. Recovery may publish a pending grant.
            uncertain = False
            if acceptance_started:
                try:
                    current = self.store.current()
                    uncertain = current is None or current.sequence != request.after_sequence
                except Exception:
                    uncertain = True
            if uncertain:
                value = pending
                message = 'Renewal publication requires explicit review. Check the protected entitlement before retrying.'
            elif self._stop.is_set() or cancelled.is_set():
                value = previous
                message = 'Renewal was cancelled. The last verified entitlement is retained.'
            else:
                # Transport exceptions may contain credentials; retain only a
                # fixed diagnostic. Compute backoff from the pre-request state.
                count = min(32, previous['failures'] + 1)
                try:
                    value = {'version': 1, 'failures': count,
                             'next_attempt': self._next_attempt(self._retry_delay(count)),
                             'review': False}
                    message = 'Renewal is temporarily unavailable. A bounded retry is scheduled; the last verified entitlement is retained.'
                except TrustError:
                    value = pending
                    message = 'Renewal timing is invalid. Review client settings; the last verified entitlement is retained.'
        else:
            # The signed grant may already be committed. A clock failure here
            # is a scheduling problem, not a failed or cancelled renewal.
            try:
                value = {'version': 1, 'failures': 0,
                         'next_attempt': self._next_attempt(grant.refresh_interval or 0),
                         'review': False}
                message = 'The signed entitlement was refreshed without changing accepted terms.'
            except TrustError:
                value = pending
                message = 'The signed entitlement was refreshed, but renewal timing is invalid. Review client settings.'
        try:
            self._save(value)
        except (TrustError, OSError):
            # The durable pre-request review barrier remains unless the outcome
            # was already atomically published. Never reopen local admission
            # on an ambiguous write; a host must explicitly review/recover.
            self._schedule = pending
            self._schedule_dirty = True
            message = 'Renewal finished, but its outcome could not be saved. Review client settings.'
        with self._guard:
            self._last = message

    def acknowledge_review(self):
        """After the host has explicitly imported a reviewed replacement."""
        with self._guard:
            if self._checking or (self._thread is not None and self._thread.is_alive()):
                raise TrustError('Wait for the current renewal to finish.')
            self._checking = True
        try:
            with locked(self.store.root, '.refresh-active.lock'):
                grant = self.store.current()
                self._save({'version': 1, 'failures': 0,
                            'next_attempt': self._next_attempt(grant.refresh_interval if grant and grant.refresh_interval else 0),
                            'review': False})
                with self._guard:
                    self._last = 'Renewal review acknowledged. The last verified entitlement is retained.'
        finally:
            with self._guard:
                self._checking = False

    def close(self, timeout=0.25):
        self._stop.set()
        self.cancel_current()
        thread = self._thread
        # Admission may have published a Thread before start() settles.
        # Never join an unstarted thread (or the current worker). The stop
        # event already bars any subsequent transport or protected publication.
        if thread is not None and thread is not threading.current_thread() and thread.is_alive():
            thread.join(max(0, min(1.0, timeout)))
        # An uncooperative owner transport cannot block shutdown or cause a
        # second thread storm. It remains one daemon, and late replies are ignored.

    def cancel_current(self):
        # Event publication is atomic; cancellation never waits for a vault call.
        cancelled = self._cancel
        if cancelled is not None:
            cancelled.set()


class IdleRenewalHost:
    """Opt-in idle admission with no vault, crypto or network work on the UI.

    The host supplies an idle signal; this scheduler owns no library/job lock
    and never changes user data. RefreshWorker remains the sole renewal worker.
    """
    def __init__(self, worker: RefreshWorker, *, enabled=False, interval=60.0):
        if not isinstance(worker, RefreshWorker) or type(enabled) is not bool:
            raise TrustError('An explicitly configured renewal worker is required.')
        if type(interval) not in (int, float) or not 0.01 <= interval <= 3600:
            raise TrustError('Invalid idle renewal interval.')
        self.worker, self.enabled, self.interval = worker, enabled, float(interval)
        self._stop, self._wake, self._idle = threading.Event(), threading.Event(), threading.Event()
        self._guard = threading.Lock()
        self._thread = None

    def start(self):
        with self._guard:
            if not self.enabled or self._stop.is_set() or self._thread is not None:
                return False
            self._thread = threading.Thread(target=self._run, name='carr-entitlement-idle', daemon=True)
            try:
                self._thread.start()
            except Exception:
                self._thread = None
                raise TrustError('Automatic renewal scheduler could not start.') from None
            return True

    def set_idle(self, idle):
        if type(idle) is not bool:
            raise TrustError('The host idle state must be explicit.')
        if idle:
            was_idle = self._idle.is_set()
            self._idle.set()
            if not was_idle:
                self._wake.set()
        else:
            self._idle.clear()

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(self.interval)
            self._wake.clear()
            if self._stop.is_set():
                return
            if self._idle.is_set():
                try:
                    self.worker.tick(cancelled=lambda: self._stop.is_set() or not self._idle.is_set())
                except Exception:
                    # Provider/vault diagnostics can include credentials.
                    with self.worker._guard:
                        self.worker._last = 'Automatic renewal needs attention. The last verified permission is retained.'

    def close(self, timeout=0.25):
        started = time.monotonic()
        budget = max(0, min(1.0, timeout))
        self._stop.set()
        self._wake.set()
        self.worker.close(0)
        thread = self._thread
        if thread is not None and thread is not threading.current_thread() and thread.is_alive():
            thread.join(budget)
        self.worker.close(max(0, budget - (time.monotonic() - started)))
