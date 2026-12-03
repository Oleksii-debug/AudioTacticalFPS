"""Explicit local capacity selection does not alter the signed migration plan."""
from hashlib import sha256

import pytest

from carr_library.backup_capacity import LARGE_SOURCE_PROFILE
from carr_library.security.schema_transition import LocalSchemaTransitionReviewer
from carr_library.security._files import TrustError
from carr_library.security.updates import LocalRepositoryClient, require_verified_package
from .test_schema_transition_review import BRIDGE_SOURCE, PLAN_TARGET, transition


def test_real_tuf_review_binds_explicit_capacity_without_new_publisher_authority(transition, tmp_path):
    data = transition
    before = sha256(data.app.database.read_bytes()).hexdigest()
    selected = LocalSchemaTransitionReviewer(tmp_path / 'large-review-cache', data.policy,
        bridge_source_commit=BRIDGE_SOURCE, capacity_profile=LARGE_SOURCE_PROFILE)
    large = selected.review(data.repository.root, PLAN_TARGET, data.app.root)
    ordinary = data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert large.capacity_profile == LARGE_SOURCE_PROFILE and ordinary.capacity_profile is None
    assert large.plan_sha256 == ordinary.plan_sha256 == data.plan_info.hashes['sha256']
    assert large.application == ordinary.application and large.library == ordinary.library
    assert large.library.schema == 5 and large.destination_schema == 6
    assert data.policy.data_schema == selected.policy.data_schema == 5
    assert sha256(data.app.database.read_bytes()).hexdigest() == before
    with pytest.raises(TrustError):
        require_verified_package(large)
    with pytest.raises(TrustError, match='unsupported data migration'):
        LocalRepositoryClient(tmp_path / 'ordinary-updater', data.policy).check(
            data.repository.root, data.repository.target_path)


def test_invalid_local_capacity_selection_fails_before_cache_or_library_io(transition, tmp_path):
    data = transition
    before = sha256(data.app.database.read_bytes()).hexdigest()
    cache = tmp_path / 'never-created'
    for value in (True, {}, '', 'large-source-v2'):
        with pytest.raises(ValueError, match='explicit large-source-v1'):
            LocalSchemaTransitionReviewer(cache, data.policy,
                bridge_source_commit=BRIDGE_SOURCE, capacity_profile=value)
        assert not cache.exists()
    assert sha256(data.app.database.read_bytes()).hexdigest() == before
