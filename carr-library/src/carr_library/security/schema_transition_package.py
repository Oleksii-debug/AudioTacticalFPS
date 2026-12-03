"""Authenticate a fixed transition's package without widening normal updates.

A review is display data. This separate downloader refreshes the real TUF
snapshot, requires the identical reviewed plan, application and library bytes,
and issues a distinct capability for later paired preparation. It does not
activate a program, migrate a database or authorize a live data replacement.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import shutil
from tempfile import mkdtemp

from ..backup_capacity import capacity
from ._files import TrustError, directory, file_info, locked, sync_directory
from .schema_transition import (
    DESTINATION_FINGERPRINT, MAX_PLAN_BYTES, MIGRATION, SOURCE_FINGERPRINT,
    LocalSchemaTransitionReviewer, SchemaTransitionReview, _authenticated_plan,
    _database_identity, _observe_library, _require_bridge)
from .updates import (
    LocalRepositoryClient, VerifiedPackage, _cancel, _verified_package,
    relative_path, require_verified_package)


_TRANSITION_VERIFIED = object()


@dataclass(frozen=True)
class VerifiedTransitionPackage:
    """Bound signed transition and package; not an ordinary admitted update."""
    review: SchemaTransitionReview
    package: VerifiedPackage
    _proof: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if (type(self.review) is not SchemaTransitionReview
                or type(self._proof) is not tuple or len(self._proof) != 3
                or self._proof[0] is not _TRANSITION_VERIFIED
                or self._proof[1] is not self.review or self._proof[2] is not self.package):
            raise TrustError('Obtain the transition package through its fresh TUF admission.')
        require_verified_package(self.package)
        capacity(self.review.capacity_profile)
        app, release = self.review.application, self.package.release
        if ((release.product, release.channel, release.target, release.length,
             release.sha256, release.version, release.build, release.source_commit,
             release.data_schema, release.notes) !=
            (self.review.product, self.review.channel, app.target, app.length,
             app.sha256, app.version, app.build, app.source_commit, 6, app.notes)
                or self.review.migration != MIGRATION
                or self.review.source_schema != 5 or self.review.destination_schema != 6
                or self.review.source_fingerprint != SOURCE_FINGERPRINT
                or self.review.destination_fingerprint != DESTINATION_FINGERPRINT):
            raise TrustError('The authenticated transition and application binding changed.')


def require_verified_transition_package(value):
    if type(value) is not VerifiedTransitionPackage:
        raise TrustError('A freshly authenticated transition-package capability is required.')
    value.__post_init__()
    return value


def _download(updater, info, release, downloads, temporary, cancelled):
    destination = downloads / (release.sha256 + '.zip')
    if os.path.lexists(destination):
        file_info(destination)
        if updater.find_cached_target(info, str(destination)):
            _cancel(cancelled)
            return _verified_package(release, destination)
        raise TrustError('Cached transition package is corrupt; keep it for reviewed cleanup.')
    if shutil.disk_usage(downloads).free < release.length + 16 * 1024**2:
        raise TrustError('Not enough free space for the authenticated transition package.')
    candidate = temporary / 'package.zip'
    updater.download_target(info, str(candidate))
    _cancel(cancelled)
    file_info(candidate)
    with candidate.open('r+b') as stream:
        info.verify_length_and_hashes(stream)
        os.fsync(stream.fileno())
    # The existing unpack() validates this exact capability and checks target
    # length and digest again before any package bytes become executable.
    failure = None
    try:
        os.link(candidate, destination)
    except BaseException as error:
        failure = error
    for label, action in (
            ('removing the cached package temporary', candidate.unlink),
            ('syncing the package directory', lambda: sync_directory(downloads))):
        try:
            action()
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note(label + ' also failed: ' + repr(error))
    if failure is not None:
        raise failure
    _cancel(cancelled)
    return _verified_package(release, destination)


def download_transition_package(reviewer, repository, reviewed, *, cancelled=lambda: False):
    """Reauthenticate the exact review in one snapshot, then download only B.

    Current file observations are not a writer lease. Paired preparation must
    still retain actual program/data ownership and compare these bytes again.
    """
    _cancel(cancelled)
    if type(reviewer) is not LocalSchemaTransitionReviewer or type(reviewed) is not SchemaTransitionReview:
        raise TrustError('Use the fixed bridge reviewer and an explicit transition review.')
    _require_bridge(reviewer.policy, reviewer.bridge_source_commit)
    relative_path(reviewed.plan_target)
    root = directory(reviewed.library.root)
    cache = Path(reviewer.cache).absolute()
    if cache.is_relative_to(root) or root.is_relative_to(cache):
        raise TrustError('Transition package cache and live library must be separate.')
    cache = directory(cache, create=True)
    before = _database_identity(root, capacity_profile=reviewer.capacity_profile)
    if shutil.disk_usage(cache).free < before[2] + MAX_PLAN_BYTES + 16 * 1024**2:
        raise TrustError('Not enough space to revalidate the reviewed library.')
    client = LocalRepositoryClient(cache, reviewer.policy)
    with locked(cache):
        temporary = Path(mkdtemp(prefix='.transition-package-', dir=cache))
        failure = result = None
        try:
            observation = _observe_library(root, temporary / 'schema.sqlite', cancelled,
                                           capacity_profile=reviewer.capacity_profile)
            updater = client._updater(repository, cancelled)
            updater.refresh()
            _cancel(cancelled)
            plan, release, app_review, digest, info = _authenticated_plan(
                updater, reviewed.plan_target, temporary, reviewer.policy,
                reviewer.bridge_source_commit, cancelled)
            fresh = SchemaTransitionReview(reviewed.plan_target, digest,
                reviewer.policy.product, reviewer.policy.channel, MIGRATION,
                reviewer.bridge_source_commit, reviewer.policy.current_build,
                5, SOURCE_FINGERPRINT, 6, DESTINATION_FINGERPRINT,
                app_review, observation, plan['notes'], reviewer.capacity_profile)
            if fresh != reviewed:
                raise TrustError('The transition or library changed after review; review it again.')
            package = _download(updater, info, release, client.downloads, temporary, cancelled)
            if _database_identity(root, capacity_profile=reviewer.capacity_profile) != observation.file_identity:
                raise TrustError('The library changed while downloading the transition package.')
            _cancel(cancelled)
            result = VerifiedTransitionPackage(fresh, package, (_TRANSITION_VERIFIED, fresh, package))
        except BaseException as error:
            failure = error
        try:
            shutil.rmtree(temporary)
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note('Transition download cleanup also failed: ' + repr(error))
        if failure is not None:
            raise failure
        return result
