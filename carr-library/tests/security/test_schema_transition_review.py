"""Real TUF plan review on the genuine V5 bridge source lineage.

All keys/targets/build identities are explicit synthetic fixtures. The selected
library is created by this source's actual canonical-V5 LibraryApp. Nothing
installs B or qualifies migration/rollback.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest
from tuf.api.exceptions import DownloadError, RepositoryError
from tuf.api.metadata import TargetFile

from carr_library.application import LibraryApp
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.schema_transition import (
    ApplicationTargetReview, DESTINATION_FINGERPRINT, LocalSchemaTransitionReviewer,
    MIGRATION, PLAN_KIND, REVIEW_PROTOCOL, SOURCE_FINGERPRINT, SchemaTransitionReview)
from carr_library.security.updates import (
    LocalRepositoryClient, Release, VerifiedPackage, require_verified_package)
from carr_library.storage import revisions
from .conftest import Repository, bundle


BRIDGE_SOURCE = '5' * 40
PLAN_TARGET = 'transition.json'


def publish_plan(repository, plan=None, *, raw=None, custom=None):
    raw = json_bytes(plan) if raw is None else raw
    target = TargetFile.from_data(PLAN_TARGET, raw)
    target.unrecognized_fields['custom'] = (
        {'schema': 1, 'kind': PLAN_KIND} if custom is None else custom)
    repository.md['targets'].signed.targets[PLAN_TARGET] = target
    (repository.root / 'targets' / (target.hashes['sha256'] + '.' + PLAN_TARGET)).write_bytes(raw)
    repository.flush()
    return target


def tree_bytes(root):
    return {str(path.relative_to(root)): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


@pytest.fixture
def transition(tmp_path, repository):
    assert revisions.CURRENT_SCHEMA_VERSION == 5
    assert set(revisions.SCHEMAS) == {1, 2, 3, 4, 5}
    app = LibraryApp(tmp_path / 'genuine-v5')
    workspace = app.create_workspace('Bridge review')
    app.add_text(workspace, 'Exact retained source', 'Immutable source. Незмінне джерело.')
    with app.write(workspace) as db:
        edition_id, = db.execute('SELECT id FROM catalog_edition').fetchone()
        reference = AcademicLibrary(db, workspace).create(
            title='Retained reference', notes='Keep this private note', edition_id=edition_id)
    policy = repository.policy(current_build=2)
    payload = bundle()
    target = repository.publish(payload, build=3, custom={'data_schema': 6})
    plan = dict(
        schema=1, kind=PLAN_KIND, migration=MIGRATION,
        product=policy.product, channel=policy.channel,
        bridge=dict(review_protocol=REVIEW_PROTOCOL, build=2, source_commit=BRIDGE_SOURCE),
        source=dict(schema=5, fingerprint=SOURCE_FINGERPRINT),
        destination=dict(schema=6, fingerprint=DESTINATION_FINGERPRINT),
        application=dict(target=repository.target_path, length=target.length,
                         sha256=target.hashes['sha256'], version='0.3.0', build=3,
                         source_commit='3' * 40),
        notes='Explicit fixed schema transition; synthetic publisher only.')
    plan_info = publish_plan(repository, plan)
    cache = tmp_path / 'review-cache'
    reviewer = LocalSchemaTransitionReviewer(cache, policy, bridge_source_commit=BRIDGE_SOURCE)
    return SimpleNamespace(app=app, workspace=workspace, reference=reference,
        repository=repository, policy=policy, payload=payload, plan=plan,
        plan_info=plan_info, cache=cache, reviewer=reviewer)


def test_actual_tuf_review_preserves_v5_and_has_no_update_authority(transition, tmp_path):
    data = transition
    before = tree_bytes(data.app.root)
    result = data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert type(result) is SchemaTransitionReview
    assert type(result.application) is ApplicationTargetReview
    assert not isinstance(result, (Release, VerifiedPackage))
    assert not isinstance(result.application, (Release, VerifiedPackage))
    with pytest.raises(TrustError):
        require_verified_package(result)
    with pytest.raises(TrustError):
        require_verified_package(result.application)
    assert result.plan_sha256 == data.plan_info.hashes['sha256']
    assert result.library.database_sha256 == sha256(data.app.database.read_bytes()).hexdigest()
    assert result.library.schema == 5 and result.destination_schema == 6
    assert result.library.fingerprint == SOURCE_FINGERPRINT
    assert result.application.sha256 == data.plan['application']['sha256']
    assert result.application.build == 3 and result.bridge_build == 2
    assert data.reviewer.policy is data.policy and data.policy.data_schema == 5
    assert tree_bytes(data.app.root) == before
    with data.app.read(data.workspace) as db:
        assert AcademicLibrary(db, data.workspace).get(data.reference.id) == data.reference
    assert list((data.cache / 'downloads').iterdir()) == []
    assert not list(data.cache.glob('.transition-review-*'))
    ordinary = LocalRepositoryClient(tmp_path / 'ordinary-cache', data.policy)
    with pytest.raises(TrustError, match='unsupported data migration'):
        ordinary.check(data.repository.root, data.repository.target_path)
    with pytest.raises(TrustError, match='Unsupported signed release description'):
        ordinary.check(data.repository.root, PLAN_TARGET)


@pytest.mark.parametrize(('path', 'value'), (
    (('schema',), True),
    (('kind',), 'carr-application'),
    (('migration',), 'arbitrary-sql'),
    (('product',), 'other'),
    (('channel',), 'preview'),
    (('bridge', 'review_protocol'), True),
    (('bridge', 'build'), True),
    (('bridge', 'build'), 1),
    (('bridge', 'source_commit'), '0' * 40),
    (('source', 'schema'), 5.0),
    (('source', 'fingerprint'), '0' * 64),
    (('destination', 'schema'), 5),
    (('destination', 'fingerprint'), '0' * 64),
    (('application', 'target'), '../escape.zip'),
    (('application', 'sha256'), '0' * 64),
    (('application', 'length'), True),
    (('application', 'build'), 99),
    (('application', 'source_commit'), '0' * 40),
    (('application', 'version'), 'other'),
    (('notes',), 'invalid\u007fcontrol'),
    (('notes',), 'invalid\ud800text'),
))
def test_signed_wrong_transition_or_target_is_rejected_without_data_writes(transition, path, value):
    data = transition
    plan = deepcopy(data.plan)
    destination = plan
    for key in path[:-1]:
        destination = destination[key]
    destination[path[-1]] = value
    publish_plan(data.repository, plan)
    before = tree_bytes(data.app.root)
    with pytest.raises(TrustError):
        data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert tree_bytes(data.app.root) == before
    assert data.policy.data_schema == 5


@pytest.mark.parametrize('case', ('duplicate', 'extra-command', 'metadata-bool', 'oversized'))
def test_signed_plan_envelope_is_bounded_and_exact(transition, case):
    data = transition
    if case == 'duplicate':
        raw = json_bytes(data.plan).replace(b'"schema":1,', b'"schema":1,"schema":1,', 1)
        assert raw != json_bytes(data.plan)
        publish_plan(data.repository, raw=raw)
    elif case == 'extra-command':
        publish_plan(data.repository, {**data.plan, 'command': 'never-execute'})
    elif case == 'metadata-bool':
        publish_plan(data.repository, data.plan, custom={'schema': True, 'kind': PLAN_KIND})
    else:
        publish_plan(data.repository, raw=b' ' * (16 * 1024 + 1))
    before = tree_bytes(data.app.root)
    with pytest.raises(TrustError):
        data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert tree_bytes(data.app.root) == before


def test_signed_nonadvancing_application_is_not_a_transition(transition):
    data = transition
    data.repository.publish(data.payload, build=2, custom={'data_schema': 6})
    plan = deepcopy(data.plan)
    plan['application'].update(build=2, version='0.2.0', source_commit='2' * 40)
    publish_plan(data.repository, plan)
    with pytest.raises(TrustError, match='advance'):
        data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)


def test_unknown_publisher_and_tampered_plan_cannot_supply_review(transition, tmp_path):
    data = transition
    alien = Repository(tmp_path / 'alien')
    alien.publish(data.payload, build=3, custom={'data_schema': 6})
    publish_plan(alien, data.plan)
    before = tree_bytes(data.app.root)
    with pytest.raises((TrustError, RepositoryError, DownloadError)):
        data.reviewer.review(alien.root, PLAN_TARGET, data.app.root)
    path = data.repository.root / 'targets' / (data.plan_info.hashes['sha256'] + '.' + PLAN_TARGET)
    path.write_bytes(b'x' * data.plan_info.length)
    with pytest.raises((TrustError, RepositoryError, DownloadError)):
        data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert tree_bytes(data.app.root) == before


def test_review_does_not_construct_app_or_open_original_with_storage(transition, monkeypatch):
    data = transition

    def forbidden(*args, **kwargs):
        raise AssertionError('Review must not invoke an upgrading constructor')

    monkeypatch.setattr(LibraryApp, '__init__', forbidden)
    monkeypatch.setattr(revisions.Storage, '__init__', forbidden)
    before = tree_bytes(data.app.root)
    result = data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert result.library.schema == 5 and tree_bytes(data.app.root) == before


@pytest.mark.parametrize('change', ('v6', 'unknown-v5-layout'))
def test_selected_noncanonical_database_is_refused_unchanged(transition, change):
    data = transition
    with sqlite3.connect(data.app.database) as db:
        if change == 'v6':
            db.execute("ALTER TABLE academic_reference ADD COLUMN edition TEXT NOT NULL DEFAULT '' CHECK(length(edition)<=4000)")
            db.execute('PRAGMA user_version=6')
        else:
            db.execute('CREATE TABLE unknown_layout(value TEXT)')
    before = tree_bytes(data.app.root)
    with pytest.raises(TrustError, match='exact released schema5'):
        data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert tree_bytes(data.app.root) == before


@pytest.mark.parametrize('suffix', ('-wal', '-shm', '-journal'))
def test_pending_database_sidecars_are_not_opened_or_removed(transition, suffix):
    data = transition
    Path(str(data.app.database) + suffix).write_bytes(b'held source state')
    before = tree_bytes(data.app.root)
    with pytest.raises(TrustError, match='Close active database work'):
        data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert tree_bytes(data.app.root) == before


def test_replaced_live_database_invalidates_observation(transition, monkeypatch):
    data = transition
    original = LocalRepositoryClient._updater

    def updater_with_change(client, *args):
        updater = original(client, *args)
        download = updater.download_target

        def changed(*args, **kwargs):
            result = download(*args, **kwargs)
            replacement = data.app.root / 'replacement.sqlite'
            replacement.write_bytes(data.app.database.read_bytes())
            os.replace(replacement, data.app.database)
            return result

        updater.download_target = changed
        return updater

    monkeypatch.setattr(LocalRepositoryClient, '_updater', updater_with_change)
    with pytest.raises(TrustError, match='changed during transition review'):
        data.reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)


def test_current_v6_host_cannot_relabel_itself_as_bridge(transition, monkeypatch, tmp_path):
    data = transition
    monkeypatch.setattr(revisions, 'CURRENT_SCHEMA_VERSION', 6)
    cache = tmp_path / 'not-created'
    with pytest.raises(TrustError, match='genuine canonical schema-5 bridge'):
        LocalSchemaTransitionReviewer(cache, data.policy, bridge_source_commit=BRIDGE_SOURCE)
    assert not cache.exists()


def test_policy6_and_library_nested_cache_are_refused(transition):
    data = transition
    with pytest.raises(TrustError, match='genuine canonical schema-5 bridge'):
        LocalSchemaTransitionReviewer(data.cache, replace(data.policy, data_schema=6),
                                      bridge_source_commit=BRIDGE_SOURCE)
    nested = data.app.root / 'review-cache'
    reviewer = LocalSchemaTransitionReviewer(nested, data.policy, bridge_source_commit=BRIDGE_SOURCE)
    before = tree_bytes(data.app.root)
    with pytest.raises(TrustError, match='must be separate'):
        reviewer.review(data.repository.root, PLAN_TARGET, data.app.root)
    assert not nested.exists() and tree_bytes(data.app.root) == before
