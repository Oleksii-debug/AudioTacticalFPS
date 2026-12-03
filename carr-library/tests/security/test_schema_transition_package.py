"""Actual TUF reauthentication for the separate V5-to-V6 package route.

The publisher, payload and program identities are explicit synthetic fixtures.
No program is built, installed or activated by these source tests.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256

import pytest
from tuf.api.exceptions import DownloadError, RepositoryError

from carr_library.research.academic_library import AcademicLibrary
from carr_library.security._files import TrustError
from carr_library.security.schema_transition_package import (
    VerifiedTransitionPackage, download_transition_package,
    require_verified_transition_package)
from carr_library.security.updates import (
    LocalRepositoryClient, UpdateCancelled, require_verified_package)
from .conftest import Repository
from .test_managed_installation import managed, _assert_original
from .test_schema_transition_review import (
    PLAN_TARGET, publish_plan, transition, tree_bytes)


def reviewed(data):
    return data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)


def track_targets(monkeypatch):
    targets, snapshots = [], []
    original = LocalRepositoryClient._updater

    def observed(client, *args):
        updater = original(client, *args)
        snapshots.append(updater)
        download = updater.download_target

        def target(info, *args, **kwargs):
            targets.append(info.path)
            return download(info, *args, **kwargs)

        updater.download_target = target
        return updater

    monkeypatch.setattr(LocalRepositoryClient, '_updater', observed)
    return targets, snapshots


def test_fresh_plan_and_application_share_one_snapshot_and_preserve_live_v5(transition, monkeypatch):
    data = transition
    review = reviewed(data)
    before = tree_bytes(data.app.root)
    targets, snapshots = track_targets(monkeypatch)
    admitted = download_transition_package(data.reviewer, data.repository.root, review)
    assert type(admitted) is VerifiedTransitionPackage
    assert require_verified_transition_package(admitted) is admitted
    assert require_verified_package(admitted.package) is admitted.package
    assert admitted.review == review
    assert targets == [PLAN_TARGET, data.repository.target_path]
    assert len(snapshots) == 1
    assert admitted.package.path.read_bytes() == data.payload
    assert sha256(admitted.package.path.read_bytes()).hexdigest() == review.application.sha256
    assert data.reviewer.policy is data.policy and data.policy.data_schema == 5
    assert tree_bytes(data.app.root) == before
    assert not list(data.cache.glob('.transition-package-*'))
    with pytest.raises(TrustError, match='TUF-verified package'):
        require_verified_package(admitted)


def test_plan_is_reauthenticated_even_when_package_is_cached(transition, monkeypatch):
    data = transition
    review = reviewed(data)
    first = download_transition_package(data.reviewer, data.repository.root, review)
    targets, snapshots = track_targets(monkeypatch)
    second = download_transition_package(data.reviewer, data.repository.root, review)
    assert second.package.path == first.package.path
    assert targets == [PLAN_TARGET] and len(snapshots) == 1
    data.repository.advance()
    data.repository.md['targets'].signed.targets.pop(PLAN_TARGET)
    data.repository.flush()
    with pytest.raises(TrustError, match='No trusted transition plan'):
        download_transition_package(data.reviewer, data.repository.root, review)
    assert first.package.path.read_bytes() == data.payload


@pytest.mark.parametrize('change', ('plan', 'application', 'private-note', 'forged-review'))
def test_a_changed_review_never_downloads_application_bytes(transition, monkeypatch, change):
    data = transition
    review = reviewed(data)
    if change == 'plan':
        data.repository.advance()
        plan = deepcopy(data.plan)
        plan['notes'] += ' A different signed transition review.'
        publish_plan(data.repository, plan)
    elif change == 'application':
        data.repository.advance()
        target = data.repository.publish(data.payload, build=4, custom={'data_schema': 6})
        plan = deepcopy(data.plan)
        plan['application'].update(length=target.length, sha256=target.hashes['sha256'],
                                   build=4, version='0.4.0', source_commit='4' * 40)
        publish_plan(data.repository, plan)
    elif change == 'private-note':
        with data.app.write(data.workspace) as db:
            AcademicLibrary(db, data.workspace).update(
                data.reference.id, expected=data.reference, notes='New private note')
    else:
        review = replace(review, plan_sha256='0' * 64)
    before = tree_bytes(data.app.root)
    targets, _ = track_targets(monkeypatch)
    with pytest.raises(TrustError, match='changed after review'):
        download_transition_package(data.reviewer, data.repository.root, review)
    assert targets == [PLAN_TARGET]
    assert list((data.cache / 'downloads').iterdir()) == []
    assert tree_bytes(data.app.root) == before


@pytest.mark.parametrize('change', ('unknown-publisher', 'plan-bytes', 'application-bytes'))
def test_publisher_or_target_failure_cannot_issue_transition_authority(transition, tmp_path, change):
    data = transition
    review = reviewed(data)
    repository = data.repository.root
    if change == 'unknown-publisher':
        alien = Repository(tmp_path / 'alien')
        alien.publish(data.payload, build=3, custom={'data_schema': 6})
        publish_plan(alien, data.plan)
        repository = alien.root
    else:
        digest = review.plan_sha256 if change == 'plan-bytes' else review.application.sha256
        name = PLAN_TARGET if change == 'plan-bytes' else data.repository.target_path
        path = data.repository.root / 'targets' / (digest + '.' + name)
        path.write_bytes(b'x' * path.stat().st_size)
    before = tree_bytes(data.app.root)
    with pytest.raises((TrustError, RepositoryError, DownloadError)):
        download_transition_package(data.reviewer, repository, review)
    assert tree_bytes(data.app.root) == before
    assert list((data.cache / 'downloads').iterdir()) == []


def test_ordinary_v1_schema_equality_remains_strict_after_transition_download(transition, tmp_path):
    data = transition
    download_transition_package(data.reviewer, data.repository.root, reviewed(data))
    ordinary = LocalRepositoryClient(tmp_path / 'ordinary-client', data.policy)
    with pytest.raises(TrustError, match='unsupported data migration'):
        ordinary.check(data.repository.root, data.repository.target_path)
    with pytest.raises(TrustError, match='unsupported data migration'):
        ordinary.download(data.repository.root, data.repository.target_path,
                          reviewed_sha256=data.plan['application']['sha256'])
    assert list(ordinary.downloads.iterdir()) == []
    assert ordinary.policy is data.policy and data.policy.data_schema == 5


def test_plain_review_or_rebound_fields_cannot_supply_transition_authority(transition):
    data = transition
    review = reviewed(data)
    with pytest.raises(TrustError):
        require_verified_transition_package(review)
    admitted = download_transition_package(data.reviewer, data.repository.root, review)
    with pytest.raises(TrustError):
        VerifiedTransitionPackage(admitted.review, admitted.package)
    for other in (replace(admitted.review, notes='Different display'),
                  replace(admitted.review),
                  replace(admitted.review, destination_schema=6.0)):
        with pytest.raises(TrustError):
            replace(admitted, review=other)
    with pytest.raises(TrustError):
        require_verified_transition_package(admitted.package)


def test_corrupt_cached_package_is_retained_and_refused(transition):
    data = transition
    review = reviewed(data)
    admitted = download_transition_package(data.reviewer, data.repository.root, review)
    admitted.package.path.write_bytes(b'Corrupted retained download')
    with pytest.raises(TrustError, match='Cached transition package is corrupt'):
        download_transition_package(data.reviewer, data.repository.root, review)
    assert admitted.package.path.read_bytes() == b'Corrupted retained download'


def test_cancellation_after_actual_target_download_never_issues_a_capability(transition, monkeypatch):
    data = transition
    review = reviewed(data)
    original = LocalRepositoryClient._updater
    stopped = [False]

    def hooked(client, *args):
        updater = original(client, *args)
        download = updater.download_target

        def target(info, *args, **kwargs):
            result = download(info, *args, **kwargs)
            if info.path == data.repository.target_path:
                stopped[0] = True
            return result

        updater.download_target = target
        return updater

    monkeypatch.setattr(LocalRepositoryClient, '_updater', hooked)
    before = tree_bytes(data.app.root)
    with pytest.raises(UpdateCancelled):
        download_transition_package(data.reviewer, data.repository.root, review,
                                    cancelled=lambda: stopped[0])
    assert not list(data.cache.glob('.transition-package-*'))
    assert list((data.cache / 'downloads').iterdir()) == []
    assert tree_bytes(data.app.root) == before


def test_ordinary_managed_apply_rejects_the_inner_transition_package_before_staging(managed, tmp_path):
    # Use a separate synthetic publisher so the existing real managed fixture
    # and its ordinary schema5 repository remain untouched.
    independent = tmp_path / 'separate-transition'
    independent.mkdir()
    publisher = Repository(independent / 'publisher')
    data = transition.__wrapped__(independent, publisher)
    admitted = download_transition_package(data.reviewer, publisher.root, reviewed(data))
    before_data = tree_bytes(managed.app.root)
    before_work = tree_bytes(managed.tx.work)
    with pytest.raises(TrustError, match='product, channel or schema does not match'):
        managed.tx.apply(admitted.package)
    assert managed.adapter.started == 0
    assert not managed.tx.journal.exists()
    assert tree_bytes(managed.tx.work) == before_work
    assert tree_bytes(managed.app.root) == before_data
    _assert_original(managed)
