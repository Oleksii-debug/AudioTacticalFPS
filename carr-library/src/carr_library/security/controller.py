"""wx-independent review controller for explicitly configured owner clients."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import time
from types import MappingProxyType

from ..delivery_contract import EntitlementBoundary, IntegrationContext
from ._files import TrustError, read_bytes
from .boundary import ClientEntitlementProvider, ClientUpdateProvider
from .entitlements import MAX_ENVELOPE, EntitlementStore, private_status


def _date(value):
    return 'No expiry' if value is None else datetime.fromtimestamp(value, timezone.utc).isoformat()


@dataclass(frozen=True)
class GrantReview:
    raw: bytes
    digest: str
    terms_digest: str
    description: str


class TrustController:
    def __init__(self, *, entitlement=None, refresh=None, updates=None, target=None, terms=None,
                 context=None, automatic_refresh=False, automatic_updates=False,
                 update_repository=None, update_interval=3600.0, update_timeout=20.0,
                 managed_handoff=None, installed_package=None):
        if (entitlement is not None or updates is not None) and type(context) is not IntegrationContext:
            raise TrustError('Configured clients require an explicit installation context.')
        if type(automatic_refresh) is not bool or (automatic_refresh and refresh is None):
            raise TrustError('Automatic renewal requires an explicitly configured renewal provider.')
        if refresh is not None and (entitlement is None or refresh.store is not entitlement):
            raise TrustError('Renewal must use this exact entitlement store.')
        if updates is not None and (context.product_id, context.channel) != (updates.policy.product, updates.policy.channel):
            raise TrustError('The update client belongs to another product or channel.')
        if type(automatic_updates) is not bool or (automatic_updates and update_repository is None):
            raise TrustError('Automatic update checks require an explicitly selected signed repository.')
        self.context, self.automatic_refresh = context, automatic_refresh
        self.entitlement, self.refresh, self.updates, self.target = entitlement, refresh, updates, target
        self.entitlement_provider = ClientEntitlementProvider(context, entitlement) if entitlement is not None else None
        self.entitlement_boundary = EntitlementBoundary(self.entitlement_provider)
        self._notice = None
        approved_terms = dict(terms or {})
        for digest, text in approved_terms.items():
            if (not isinstance(text, str) or len(text.encode('utf-8')) > 128 * 1024
                    or sha256(text.encode('utf-8')).hexdigest() != digest):
                raise TrustError('Owner-supplied terms do not match their pinned digest.')
        self.terms = MappingProxyType(approved_terms)
        if (updates is None) != (target is None):
            raise TrustError('Supply both the trusted update client and its target.')
        # The already configured external helper owns activation. A dialog,
        # downloaded pathname or background poll cannot select an updater.
        self._managed = None
        if managed_handoff is not None or installed_package is not None:
            from .managed_handoff import ManagedUpdateHandoff
            if (type(managed_handoff) is not ManagedUpdateHandoff
                    or updates is None or managed_handoff.policy is not updates.policy
                    or not isinstance(installed_package, Path)
                    or installed_package != installed_package.absolute()):
                raise TrustError('Managed activation requires this exact external owner, update policy and retained installed package.')
            self._managed = (managed_handoff, installed_package, updates, updates.policy,
                             managed_handoff.active_anchor, context)
        self.update_poll = None
        if update_repository is not None:
            from .polling import IdleUpdatePollHost
            self.update_poll = IdleUpdatePollHost(self, update_repository, enabled=automatic_updates,
                                                  interval=update_interval, timeout=update_timeout)

    @property
    def managed_update_available(self):
        return self._managed is not None

    def _managed_owner(self):
        if self._managed is None:
            raise TrustError('No external managed update host is configured.')
        handoff, retained, client, policy, anchor, context = self._managed
        if (self.updates is not client or client.policy is not policy
                or handoff.policy is not policy or handoff.active_anchor is not anchor
                or self.context is not context):
            raise TrustError('The configured managed update owner changed.')
        return handoff, retained

    def status_text(self):
        status = self.entitlement.status() if self.entitlement is not None else private_status()
        lines = [status.message]
        if self.entitlement is not None:
            lines.extend([f'Grant sequence: {status.sequence}', f'Valid until: {_date(status.expires_at)}'])
        if self.refresh is not None:
            lines.append(self.refresh.message)
        if self._notice is not None:
            lines.append(self._notice)
        lines.append('Signed offline update checks are available.' if self.updates is not None
                     else 'No signed update source has been configured for this installation.')
        if self.update_poll is not None:
            lines.append(self.update_poll.message)
        if self.managed_update_available:
            lines.append('An external managed update host is configured. Installation, recovery and restart require separate explicit actions.')
        from ..portable_entry import activation_status
        lines.append(activation_status())
        lines.append('Updates and renewal never remove access to reading, export, backups, recovery or prior outputs.')
        return '\n\n'.join(lines)

    def preview_file(self, path):
        if self.entitlement is None:
            raise TrustError('This private installation has no managed entitlement authority.')
        raw = read_bytes(path, MAX_ENVELOPE)
        review = self.entitlement.preview(raw)
        terms = self.terms.get(review['terms_sha256'])
        if terms is None:
            raise TrustError('The signed file refers to terms that are not available for review. Ask the owner for the matching terms document.')
        description = '\n'.join((
            f"Product: {review['product']}", f"Profile: {review['profile']}",
            f"Grant sequence: {review['sequence']}",
            f"Features: {', '.join(review['features']) or 'None'}",
            f"Valid until: {_date(review['expires_at'])}",
            f"Offline grace until: {_date(review['offline_until'])}",
            f"Revoked: {'Yes' if review['revoked'] else 'No'}",
            f"Owner policy: {review['policy_version']}",
            f"Terms identity: {review['terms_sha256']}",
            '', 'Terms supplied by the owner:', terms,
            '', 'Reading, export, backups, recovery and prior outputs remain available.'))
        return GrantReview(raw, review['sha256'], review['terms_sha256'], description)

    def import_review(self, review, *, accepted=False, cancelled=lambda: False):
        if self.entitlement is None or type(review) is not GrantReview or accepted is not True:
            raise TrustError('An explicit review and acceptance are required.')
        if self.terms.get(review.terms_digest) is None:
            raise TrustError('The reviewed terms are no longer configured.')
        def guard():
            if cancelled():
                raise InterruptedError('Permission import cancelled before protected publication.')
        result = self.entitlement.accept(review.raw, reviewed_digest=review.digest,
                                         accepted_terms=review.terms_digest, guard=guard)
        if self.refresh is not None:
            try:
                self.refresh.acknowledge_review()
                self._notice = None
            except Exception:
                # The signed grant is already durably committed. A retry-
                # schedule observer must not turn that success into a failure.
                self._notice = 'The signed permission was imported. Its automatic renewal schedule needs attention.'
        return result

    def check_renewal(self, *, cancelled=lambda: False):
        """Run only in the host's existing cancellable job executor."""
        if self.refresh is None:
            raise TrustError('No signed-renewal provider is configured.')
        if cancelled():
            raise InterruptedError('Renewal check cancelled.')
        deadline = time.monotonic() + self.refresh.timeout_seconds
        self.refresh.tick(manual=True, cancelled=lambda: cancelled() or time.monotonic() >= deadline)
        while self.refresh.running:
            if cancelled():
                self.refresh.cancel_current()
                raise InterruptedError('Renewal wait cancelled. Any already accepted permission remains available.')
            if time.monotonic() >= deadline:
                self.refresh.cancel_current()
                raise TrustError('Renewal wait exceeded its time budget. Any already accepted permission remains available.')
            time.sleep(.02)
        if cancelled():
            raise InterruptedError('Renewal check cancelled.')
        if time.monotonic() >= deadline:
            raise TrustError('Renewal wait exceeded its time budget. Any already accepted permission remains available.')
        return self.status_text()

    def check_repository(self, repository, *, cancelled=lambda: False):
        if self.updates is None:
            raise TrustError('No independently trusted update repository is configured.')
        return ClientUpdateProvider(self.context, self.updates, repository, self.target).check_release(
            self.context, cancelled=cancelled)

    def download_review(self, repository, release, *, cancelled=lambda: False):
        if self.updates is None:
            raise TrustError('No independently trusted update repository is configured.')
        return self.updates.download(repository, self.target, reviewed_sha256=release.sha256, cancelled=cancelled)

    def install_review(self, repository, release, *, accepted=False, cancelled=lambda: False):
        """Reacquire TUF authority in the external host after explicit review."""
        from .managed_setup import (
            admit_managed_update, authenticate_installed_package, review_managed_package,
        )
        from .updates import Release, _cancel
        handoff, retained = self._managed_owner()
        if accepted is not True:
            raise TrustError('Explicit acceptance of the reviewed managed update is required.')
        if (type(release) is not Release
                or (release.product, release.channel, release.target) !=
                   (self.updates.policy.product, self.updates.policy.channel, self.target)):
            raise TrustError('The reviewed release belongs to another configured update target.')
        _cancel(cancelled)
        package = self.download_review(repository, release, cancelled=cancelled)
        if package.release != release:
            raise TrustError('The signed release changed after the displayed review.')
        installed = authenticate_installed_package(retained, handoff.policy, handoff.active_anchor,
                                                   cancelled=cancelled)
        incoming = review_managed_package(package, handoff.policy, cancelled=cancelled)
        admission = admit_managed_update(installed, incoming, handoff.policy, handoff.active_anchor,
                                         reviewed_sha256=release.sha256, cancelled=cancelled)
        # A blocking vault or repository read must not permit an owner swap.
        if self._managed_owner()[0] is not handoff:
            raise TrustError('The configured managed update owner changed.')
        return handoff.apply(admission, cancelled=cancelled)

    def recover_update(self, *, accepted=False, cancelled=lambda: False):
        handoff, _ = self._managed_owner()
        if accepted is not True:
            raise TrustError('Explicit acceptance of managed update recovery is required.')
        # Committed-B recovery authenticates its protected retained B directly.
        # It must not require or reauthenticate the obsolete installed-A path.
        return handoff.recover(cancelled=cancelled)

    def restart_update(self, *, accepted=False):
        handoff, _ = self._managed_owner()
        if accepted is not True:
            raise TrustError('Explicit acceptance of the restart is required.')
        return handoff.restart()


def release_text(release):
    return '\n'.join((
        f'Product: {release.product}', f'Channel: {release.channel}',
        f'Version: {release.version}; build {release.build}',
        f'Source commit: {release.source_commit}', f'Bytes: {release.length}',
        f'Package SHA256: {release.sha256}', '', release.notes,
        '', 'This action prepares the verified package. It does not interrupt open work or replace the running application.'))
