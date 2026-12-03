"""wx-independent review controller for explicitly configured owner clients."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import time
from types import MappingProxyType

from ..delivery_contract import EntitlementBoundary, IntegrationContext
from ._files import TrustError, read_bytes
from .boundary import ClientEntitlementProvider, ClientUpdateProvider
from .entitlements import MAX_ENVELOPE, EntitlementStore, private_status
from .updates import Release


def _text(message, **values):
    return message.format(**values) if values else message


def _date(value, translate=_text):
    return translate('No expiry') if value is None else datetime.fromtimestamp(value, timezone.utc).isoformat()


@dataclass(frozen=True)
class GrantReview:
    raw: bytes
    digest: str
    terms_digest: str
    description: str


class TrustController:
    def __init__(self, *, entitlement=None, refresh=None, updates=None, target=None, terms=None,
                 context=None, automatic_refresh=False):
        if (entitlement is not None or updates is not None) and type(context) is not IntegrationContext:
            raise TrustError('Configured clients require an explicit installation context.')
        if type(automatic_refresh) is not bool or (automatic_refresh and refresh is None):
            raise TrustError('Automatic renewal requires an explicitly configured renewal provider.')
        if refresh is not None and (entitlement is None or refresh.store is not entitlement):
            raise TrustError('Renewal must use this exact entitlement store.')
        if updates is not None and (context.product_id, context.channel) != (updates.policy.product, updates.policy.channel):
            raise TrustError('The update client belongs to another product or channel.')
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

    def status_text(self, *, translate=_text):
        t = translate
        status = self.entitlement.status() if self.entitlement is not None else private_status()
        lines = [t(status.message)]
        if self.entitlement is not None:
            lines.extend([t('Grant sequence: {value}', value=status.sequence),
                          t('Valid until: {value}', value=_date(status.expires_at, t))])
        if self.refresh is not None:
            lines.append(t(self.refresh.message))
        if self._notice is not None:
            lines.append(t(self._notice))
        lines.append(t('Signed offline update checks are available.' if self.updates is not None
                     else 'No signed update source has been configured for this installation.'))
        lines.append(t('Updates and renewal never remove access to reading, export, backups, recovery or prior outputs.'))
        return '\n\n'.join(lines)

    def preview_file(self, path, *, translate=_text):
        t = translate
        if self.entitlement is None:
            raise TrustError('This private installation has no managed entitlement authority.')
        raw = read_bytes(path, MAX_ENVELOPE)
        review = self.entitlement.preview(raw)
        terms = self.terms.get(review['terms_sha256'])
        if terms is None:
            raise TrustError('The signed file refers to terms that are not available for review. Ask the owner for the matching terms document.')
        description = '\n'.join((
            t('Product: {value}', value=review['product']), t('Profile: {value}', value=review['profile']),
            t('Grant sequence: {value}', value=review['sequence']),
            t('Features: {value}', value=', '.join(review['features']) or t('None')),
            t('Valid until: {value}', value=_date(review['expires_at'], t)),
            t('Offline grace until: {value}', value=_date(review['offline_until'], t)),
            t('Revoked: {value}', value=t('Yes') if review['revoked'] else t('No')),
            t('Owner policy: {value}', value=review['policy_version']),
            t('Terms identity: {value}', value=review['terms_sha256']),
            '', t('Terms supplied by the owner:'), terms,
            '', t('Reading, export, backups, recovery and prior outputs remain available.')))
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

    def check_renewal(self, *, cancelled=lambda: False, translate=_text):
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
        return self.status_text(translate=translate)

    def check_repository(self, repository, *, cancelled=lambda: False):
        if self.updates is None:
            raise TrustError('No independently trusted update repository is configured.')
        return ClientUpdateProvider(self.context, self.updates, repository, self.target).check_release(
            self.context, cancelled=cancelled)

    def download_review(self, repository, release, *, cancelled=lambda: False):
        if self.updates is None:
            raise TrustError('No independently trusted update repository is configured.')
        if type(release) is not Release:
            raise TrustError('A complete release review is required.')
        return self.updates.download(repository, self.target, reviewed_sha256=release.sha256,
                                     reviewed_release=release, cancelled=cancelled)


def release_text(release, *, translate=_text):
    t = translate
    return '\n'.join((
        t('Product: {value}', value=release.product), t('Channel: {value}', value=release.channel),
        t('Version: {version}; build {build}', version=release.version, build=release.build),
        t('Source commit: {value}', value=release.source_commit), t('Data schema: {value}', value=release.data_schema),
        t('Target: {value}', value=release.target), t('Bytes: {value}', value=release.length),
        t('Package SHA256: {value}', value=release.sha256), '', release.notes,
        '', t('This action prepares the verified package. It does not interrupt open work or replace the running application.')))
