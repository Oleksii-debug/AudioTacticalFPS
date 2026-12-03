"""Review one explicitly signed schema transition without authorizing mutation.

This module belongs to a genuine canonical-V5 bridge source lineage. It does
not make a V6 application into that bridge, change ordinary application target
admission, download B, create a recovery backup, migrate data, or activate an
update. The result is a display/review value, never a VerifiedPackage.

The caller supplies the bridge source commit from trusted build context.
That value is a requirement comparison, not proof of an installed program.
A future coordinator must independently verify installation ownership, refresh
publisher approval and recheck the data under leases before any mutation.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, replace
from hashlib import sha256
import io
import os
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from ..backup_capacity import capacity
from ..storage import revisions
from ..storage.schema_identity import expected_schema_fingerprint, schema_fingerprint
from ._files import TrustError, directory, file_info, json_value, locked, read_bytes
from .updates import LocalRepositoryClient, UpdatePolicy, _cancel, _release, relative_path


REVIEW_PROTOCOL = 1
MIGRATION = 'academic-edition-v5-v6'
PLAN_KIND = 'carr-schema-transition-plan'
MAX_PLAN_BYTES = 16 * 1024
MAX_DATABASE_BYTES = 512 * 1024**2
SOURCE_FINGERPRINT = 'c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220'
DESTINATION_FINGERPRINT = '0b51b7397dd908ac4123065a7bf6046d659a5cf93cd5e4d511313d248d545fcf'


@dataclass(frozen=True)
class LibrarySchemaObservation:
    """Observed bytes/schema, not a lock, backup receipt or restore authority."""
    root: Path
    schema: int
    fingerprint: str
    database_bytes: int
    database_sha256: str
    file_identity: tuple[int, ...]


@dataclass(frozen=True)
class ApplicationTargetReview:
    """Signed target fields for display; deliberately not an ordinary Release."""
    target: str
    length: int
    sha256: str
    version: str
    build: int
    source_commit: str
    data_schema: int
    notes: str


@dataclass(frozen=True)
class SchemaTransitionReview:
    """Reviewable signed plan; no application or database mutation capability."""
    plan_target: str
    plan_sha256: str
    product: str
    channel: str
    migration: str
    bridge_source_commit: str
    bridge_build: int
    source_schema: int
    source_fingerprint: str
    destination_schema: int
    destination_fingerprint: str
    application: ApplicationTargetReview
    library: LibrarySchemaObservation
    notes: str
    capacity_profile: str | None = None


def _exact_object(value, fields, name):
    if type(value) is not dict or set(value) != set(fields):
        raise TrustError('Unsupported ' + name + '.')
    return value


def _notes(value):
    if (type(value) is not str or len(value) > 4096
            or any((ord(c) < 32 and c not in '\n\t') or 0x7F <= ord(c) <= 0x9F
                   or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise TrustError('Invalid signed transition notes.')
    return value


def _require_bridge(policy, source_commit):
    if (type(policy) is not UpdatePolicy or policy.data_schema != 5
            or type(revisions.CURRENT_SCHEMA_VERSION) is not int or revisions.CURRENT_SCHEMA_VERSION != 5
            or set(revisions.SCHEMAS) != {1, 2, 3, 4, 5}
            or expected_schema_fingerprint(5) != SOURCE_FINGERPRINT):
        raise TrustError('Transition review requires the genuine canonical schema-5 bridge.')
    if type(source_commit) is not str or not re.fullmatch('[0-9a-f]{40}', source_commit):
        raise TrustError('Exact trusted bridge build source is required.')
    from tuf import __version__
    if __version__ != '7.0.1':
        raise TrustError('Transition review requires the reviewed TUF 7.0.1 implementation.')


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink)


def _database_identity(root, *, capacity_profile=None):
    limits = capacity(capacity_profile)
    path = root / 'library.sqlite'
    if any(os.path.lexists(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal')):
        raise TrustError('Close active database work before reviewing a schema transition.')
    info = file_info(path)
    if not 0 < info.st_size <= limits['database']:
        raise TrustError('Transition review database exceeds its byte budget.')
    return _stamp(info)


def _observe_library(root, snapshot, cancelled, *, capacity_profile=None):
    """Read original bytes only; SQLite examines an independent private copy."""
    path = root / 'library.sqlite'
    before = _database_identity(root, capacity_profile=capacity_profile)
    flags = (os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    fd = os.open(path, flags)
    digest = sha256()
    with os.fdopen(fd, 'rb') as source, snapshot.open('xb') as output:
        if _stamp(os.fstat(source.fileno())) != before:
            raise TrustError('The library changed while opening its observation.')
        remaining = before[2]
        while remaining:
            _cancel(cancelled)
            block = source.read(min(1024 * 1024, remaining))
            if not block:
                raise TrustError('The library changed while reading its observation.')
            output.write(block)
            digest.update(block)
            remaining -= len(block)
        if source.read(1) or _stamp(os.fstat(source.fileno())) != before:
            raise TrustError('The library changed while reading its observation.')
    if _database_identity(root, capacity_profile=capacity_profile) != before:
        raise TrustError('The library changed while taking its observation.')
    try:
        with closing(sqlite3.connect(snapshot.as_uri() + '?mode=ro', uri=True,
                                     isolation_level=None, timeout=0)) as db:
            db.set_progress_handler(lambda: int(cancelled()), 1000)
            db.execute('PRAGMA query_only=ON')
            if (db.execute('PRAGMA user_version').fetchone()[0] != 5
                    or schema_fingerprint(db) != SOURCE_FINGERPRINT):
                raise TrustError('The selected library is not the exact released schema5.')
            if (db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]
                    or db.execute('PRAGMA foreign_key_check').fetchone()):
                raise TrustError('The selected library failed its SQLite integrity observation.')
    except sqlite3.Error as error:
        _cancel(cancelled)
        raise TrustError('The selected library cannot be observed safely.') from error
    _cancel(cancelled)
    return LibrarySchemaObservation(root, 5, SOURCE_FINGERPRINT, before[2],
                                    digest.hexdigest(), before)


def _parse_plan(raw, policy, source_commit):
    value = _exact_object(json_value(raw, maximum=MAX_PLAN_BYTES),
        ('schema', 'kind', 'migration', 'product', 'channel', 'bridge',
         'source', 'destination', 'application', 'notes'), 'signed transition plan')
    if (type(value['schema']) is not int or value['schema'] != 1
            or value['kind'] != PLAN_KIND or value['migration'] != MIGRATION
            or (value['product'], value['channel']) != (policy.product, policy.channel)):
        raise TrustError('The signed plan is not this fixed product transition.')
    bridge = _exact_object(value['bridge'], ('review_protocol', 'build', 'source_commit'),
                           'bridge requirement')
    if (type(bridge['review_protocol']) is not int or bridge['review_protocol'] != REVIEW_PROTOCOL
            or type(bridge['build']) is not int or bridge['build'] != policy.current_build
            or type(bridge['source_commit']) is not str or bridge['source_commit'] != source_commit):
        raise TrustError('The signed transition requires a different bridge build or protocol.')
    for key, version, fingerprint in (('source', 5, SOURCE_FINGERPRINT),
                                      ('destination', 6, DESTINATION_FINGERPRINT)):
        description = _exact_object(value[key], ('schema', 'fingerprint'), key + ' schema')
        if (type(description['schema']) is not int or description['schema'] != version
                or type(description['fingerprint']) is not str
                or description['fingerprint'] != fingerprint):
            raise TrustError('Only the exact released schema5 to reviewed schema6 transition is supported.')
    application = _exact_object(value['application'],
        ('target', 'length', 'sha256', 'version', 'build', 'source_commit'), 'application target binding')
    relative_path(application['target'])
    _notes(value['notes'])
    return value


def _authenticated_plan(updater, target, work, policy, bridge_source_commit, cancelled):
    """Read fixed plan and B identity from one already refreshed TUF snapshot."""
    info = updater.get_targetinfo(target)
    if info is None:
        raise TrustError('No trusted transition plan exists at the requested target.')
    custom = _exact_object(info.custom, ('schema', 'kind'), 'transition target metadata')
    digest = info.hashes.get('sha256')
    if (type(custom['schema']) is not int or custom['schema'] != 1
            or custom['kind'] != PLAN_KIND or type(info.length) is not int
            or not 0 < info.length <= MAX_PLAN_BYTES
            or type(digest) is not str or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise TrustError('Invalid signed transition target identity or byte budget.')
    _cancel(cancelled)
    path = work / 'plan.json'
    updater.download_target(info, str(path))
    _cancel(cancelled)
    raw = read_bytes(path, MAX_PLAN_BYTES)
    info.verify_length_and_hashes(io.BytesIO(raw))
    plan = _parse_plan(raw, policy, bridge_source_commit)
    application = plan['application']
    if application['target'] == target:
        raise TrustError('Transition plan and application must be distinct targets.')
    app_info = updater.get_targetinfo(application['target'])
    if app_info is None:
        raise TrustError('The transition application is absent from the trusted snapshot.')
    # This immutable value is local to validation. Neither ordinary
    # client's schema5 policy is ever replaced or widened.
    release = _release(app_info, replace(policy, data_schema=6))
    for key, expected in (
            ('target', release.target), ('length', release.length),
            ('sha256', release.sha256), ('version', release.version),
            ('build', release.build), ('source_commit', release.source_commit)):
        if type(application[key]) is not type(expected) or application[key] != expected:
            raise TrustError('The signed transition does not bind the exact application target.')
    app_review = ApplicationTargetReview(release.target, release.length, release.sha256,
        release.version, release.build, release.source_commit, release.data_schema,
        _notes(release.notes))
    return plan, release, app_review, digest, app_info


class LocalSchemaTransitionReviewer:
    """Refresh real TUF and return an observation, with no execute/apply API."""
    def __init__(self, cache, policy: UpdatePolicy, *, bridge_source_commit, capacity_profile=None):
        _require_bridge(policy, bridge_source_commit)
        self.cache = Path(cache).absolute()
        self.policy = policy
        capacity(capacity_profile)
        self.bridge_source_commit = bridge_source_commit
        self.capacity_profile = capacity_profile

    def review(self, repository, target, data_root, *, cancelled=lambda: False):
        _cancel(cancelled)
        _require_bridge(self.policy, self.bridge_source_commit)
        relative_path(target)
        root = directory(data_root)
        if self.cache.is_relative_to(root) or root.is_relative_to(self.cache):
            raise TrustError('Transition review cache and library must be separate.')
        cache = directory(self.cache, create=True)
        before = _database_identity(root, capacity_profile=self.capacity_profile)
        if shutil.disk_usage(cache).free < before[2] + MAX_PLAN_BYTES + 16 * 1024**2:
            raise TrustError('Not enough space for the independent schema observation.')
        client = LocalRepositoryClient(cache, self.policy)
        with locked(cache), TemporaryDirectory(prefix='.transition-review-', dir=cache) as temporary:
            work = Path(temporary)
            observation = _observe_library(root, work / 'schema.sqlite', cancelled,
                                           capacity_profile=self.capacity_profile)
            updater = client._updater(repository, cancelled)
            _cancel(cancelled)
            updater.refresh()
            _cancel(cancelled)
            plan, _, app_review, digest, _ = _authenticated_plan(
                updater, target, work, self.policy, self.bridge_source_commit, cancelled)
            _cancel(cancelled)
            if _database_identity(root, capacity_profile=self.capacity_profile) != observation.file_identity:
                raise TrustError('The library changed during transition review; review it again.')
            result = SchemaTransitionReview(target, digest, self.policy.product, self.policy.channel,
                MIGRATION, self.bridge_source_commit, self.policy.current_build,
                5, SOURCE_FINGERPRINT, 6, DESTINATION_FINGERPRINT,
                app_review, observation, plan['notes'], self.capacity_profile)
        return result
