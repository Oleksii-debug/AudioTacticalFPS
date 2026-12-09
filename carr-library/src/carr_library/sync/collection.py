"""Verified keep-both collections of complete, separately usable snapshots.

Members remain ordinary LibraryApp folders. Global revision and citation IDs
stay in their original databases; no conflicting record is rewritten.
"""
from contextlib import ExitStack, closing
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import shutil
from uuid import uuid4
from tempfile import TemporaryDirectory

from ..data_paths import guard_data_directory
from ..native_file_metadata import stream_change_time
from .archive import (cancelled_check, hash_file, local_path, read_json,
                      _identity, _open_regular)
from .service import (STATE, _atomic_json, _copy_verified_tree, _label, _token,
                      _verify_restored_copy)

MANIFEST = 'snapshot-collection.json'
INCOMPLETE = '.restore-incomplete'
_KIND = 'carr-snapshot-collection'


def _canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


@dataclass(frozen=True)
class SnapshotSource:
    folder: Path
    token: str


@dataclass(frozen=True)
class LibrarySummary:
    id: str
    name: str
    archived: bool
    content_sha256: str
    editions: int
    evidence: int


@dataclass(frozen=True)
class SnapshotSummary:
    token: str
    backup_checksum: str
    label: str
    encrypted: bool
    schema_version: int
    warnings: tuple[str, ...]
    libraries: tuple[LibrarySummary, ...]


@dataclass(frozen=True)
class LibraryConflict:
    workspace: str
    first_name: str
    second_name: str
    database_content_differs: bool


@dataclass(frozen=True)
class MergeReview:
    sources: tuple[SnapshotSource, ...]
    members: tuple[SnapshotSummary, ...]
    conflicts: tuple[LibraryConflict, ...]

    @property
    def sha256(self):
        value = asdict(self)
        for source in value['sources']:
            source['folder'] = str(source['folder'])
        return sha256(_canonical(value)).hexdigest()


class CollectionPublishedError(RuntimeError):
    """Output exists; final storage or cleanup needs explicit review."""
    def __init__(self, receipt):
        self.receipt = receipt
        super().__init__('The collection exists, but final storage cleanup needs review.')


def sources(values):
    if not isinstance(values, (tuple, list)) or len(values) != 2:
        raise ValueError('Choose two independently verified snapshot codes.')
    result = []
    for value in values:
        if type(value) is not SnapshotSource:
            raise ValueError('Use explicit snapshot folders and transfer codes.')
        result.append(SnapshotSource(local_path(value.folder), _token(value.token)))
    return tuple(result)


def _credentials(passwords):
    if passwords is None:
        return (None, None)
    if (not isinstance(passwords, (tuple, list)) or len(passwords) != 2
            or any(value is not None and (not isinstance(value, str) or not value)
                   for value in passwords)):
        raise ValueError('Enter each snapshot password only for this operation.')
    return tuple(passwords)


def _libraries(root, cancelled):
    """Stream actual scoped relational content, excluding derived FTS pages.

    Canonical restore has validated this schema and its originals. All
    workspace-owned tables, immutable pages, seals and referenced asset
    manifests participate. Global sidecars remain separate in both members,
    even when these database-content digests agree.
    """
    result = []
    with closing(sqlite3.connect((root / 'library.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        db.set_progress_handler(lambda: int(bool(cancelled())), 1000)
        try:
            names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            tables = []
            for name in sorted(names):
                columns = tuple(row[1] for row in db.execute('PRAGMA table_info("' + name + '")'))
                if 'workspace' in columns:
                    tables.append((name, columns))
            for identity, name, archived in db.execute(
                    'SELECT workspace,name,archived FROM workspace_meta ORDER BY workspace'):
                cancelled_check(cancelled)
                digest = sha256()
                for table, columns in tables:
                    order = ','.join('"' + column + '"' for column in columns)
                    digest.update(_canonical([table, columns]))
                    for row in db.execute('SELECT * FROM "' + table + '" WHERE workspace=? ORDER BY ' + order,
                                          (identity,)):
                        cancelled_check(cancelled)
                        digest.update(_canonical(row))
                for table, query in (
                        ('page', 'SELECT p.* FROM page p JOIN revision r ON r.id=p.revision '
                         'WHERE r.workspace=? ORDER BY p.id'),
                        ('sealed', 'SELECT s.* FROM sealed s JOIN revision r ON r.id=s.revision '
                         'WHERE r.workspace=? ORDER BY s.revision'),
                        ('import_publication', 'SELECT p.* FROM import_publication p JOIN revision r '
                         'ON r.id=p.revision WHERE r.workspace=? ORDER BY p.revision'),
                        ('catalog_asset', 'SELECT a.* FROM catalog_asset a WHERE a.digest IN '
                         '(SELECT asset FROM catalog_edition WHERE workspace=?) ORDER BY a.digest')):
                    if table not in names:
                        continue
                    digest.update(_canonical(table))
                    for row in db.execute(query, (identity,)):
                        cancelled_check(cancelled)
                        digest.update(_canonical(row))
                result.append(LibrarySummary(identity, name, bool(archived), digest.hexdigest(),
                    db.execute('SELECT count(*) FROM catalog_edition WHERE workspace=?', (identity,)).fetchone()[0],
                    db.execute('SELECT count(*) FROM research_evidence WHERE workspace=?', (identity,)).fetchone()[0]))
        except sqlite3.OperationalError:
            cancelled_check(cancelled)
            raise
        finally:
            db.set_progress_handler(None, 0)
            db.rollback()
    return tuple(result)


def _review(source_values, opened, cancelled):
    unique = {}
    for source, (root, metadata, summary) in zip(source_values, opened):
        item = SnapshotSummary(source.token, metadata['backup_checksum'], metadata['label'],
            summary['encrypted'], summary['schema_version'], tuple(summary['warnings']),
            _libraries(root, cancelled))
        if source.token in unique and unique[source.token] != item:
            raise ValueError('The same transfer code returned different verified content.')
        unique.setdefault(source.token, item)
    members = tuple(unique.values())
    conflicts = []
    if len(members) == 2:
        first = {item.id: item for item in members[0].libraries}
        for other in members[1].libraries:
            if other.id in first:
                item = first[other.id]
                conflicts.append(LibraryConflict(item.id, item.name, other.name,
                    item.content_sha256 != other.content_sha256))
    return MergeReview(source_values, members, tuple(conflicts))


def preview_merge(service, source_values, *, passwords=None, cancelled=lambda: False,
                  content_cancelled=None, on_status=None):
    source_values, passwords = sources(source_values), _credentials(passwords)
    try:
        with service._operation(), ExitStack() as stack:
            opened = [stack.enter_context(service._opened(source.folder, source.token, password,
                cancelled, on_status, content_cancelled=content_cancelled))
                for source, password in zip(source_values, passwords)]
            result = _review(source_values, opened, cancelled)
            cancelled_check(cancelled)
            return result
    finally:
        passwords = None


def _destination(service, source_values, value):
    destination = local_path(guard_data_directory(value, purpose='merged snapshot collection'))
    for other in (service.root, service.cache_root,
                  *(service._vault_path(source.folder) for source in source_values)):
        if destination.is_relative_to(other) or other.is_relative_to(destination):
            raise ValueError('Choose a new collection folder outside the current library and snapshot folders.')
    if os.path.lexists(destination):
        raise FileExistsError('The collection destination already exists.')
    local_path(destination.parent, exists=True, directory=True)
    return destination


def _pin_json(path, value, pins):
    digest = _atomic_json(path, value)
    stream, before = _open_regular(path)
    with stream:
        pins[path] = (_identity(before), stream_change_time(stream), digest)


def merge_snapshots(service, review, new_destination, *, keep_both=False, passwords=None,
                    cancelled=lambda: False, content_cancelled=None, on_status=None):
    if type(review) is not MergeReview:
        raise ValueError('Verify the two snapshots before merging.')
    source_values, passwords = sources(review.sources), _credentials(passwords)
    if type(keep_both) is not bool or (review.conflicts and not keep_both):
        raise ValueError('Explicitly choose Keep both for shared library identities, or cancel.')
    claimed = published = durable = False
    receipt, root_identity = None, None
    claim_value = {'kind': 'carr-collection-incomplete', 'nonce': uuid4().hex}

    def owned_claim():
        local_path(destination, exists=True, directory=True)
        info = destination.lstat()
        if ((info.st_dev, info.st_ino) != root_identity
                or read_json(destination / INCOMPLETE) != claim_value):
            raise ValueError('The owned incomplete collection changed.')

    try:
        with service._operation():
            destination = _destination(service, source_values, new_destination)
            from .vault import _publish_directory, _sync_directory
            def claim_committed():
                nonlocal claimed, root_identity
                claimed = True
                info = destination.lstat()
                root_identity = (info.st_dev, info.st_ino)
            with TemporaryDirectory(prefix='.carr-collection-', dir=destination.parent) as stage:
                claim = Path(stage) / 'claim'
                claim.mkdir(mode=0o700)
                (claim / 'members').mkdir(mode=0o700)
                claim_pins = {}
                _pin_json(claim / INCOMPLETE, claim_value, claim_pins)
                _sync_directory(claim / 'members')
                _sync_directory(claim)
                cancelled_check(cancelled)
                _publish_directory(claim, destination, _committed=claim_committed)
                # The durable incomplete marker reserves a non-runnable root.
                # This also makes the final pending-import parent real without
                # weakening canonical restore's destination checks.
                prepared = destination
                directories, pins = {'members'}, {}
                _pin_json(prepared / INCOMPLETE, claim_value, pins)
                with ExitStack() as opened_stack:
                    opened = [opened_stack.enter_context(service._opened(source.folder, source.token,
                        password, cancelled, on_status,
                        pending_destination=destination / 'members' / source.token,
                        content_cancelled=content_cancelled))
                        for source, password in zip(source_values, passwords)]
                    fresh = _review(source_values, opened, cancelled)
                    if fresh != review:
                        raise ValueError('The verified snapshot preview changed. Verify both codes again.')
                    copied = set()
                    for source, (verified, metadata, _) in zip(source_values, opened):
                        if source.token in copied:
                            continue
                        copied.add(source.token)
                        cancelled_check(cancelled)
                        owned_claim()
                        member = prepared / 'members' / source.token
                        child_dirs, child_pins = _copy_verified_tree(verified, member, cancelled)
                        prefix = 'members/' + source.token
                        directories.add(prefix)
                        directories.update(prefix + '/' + part for part in child_dirs)
                        pins.update(child_pins)
                        _pin_json(member / STATE, {'kind': 'carr-portable-state', 'version': 1,
                            'family_id': metadata['family_id'], 'vaults': {
                                service._vault_key(source.folder): {'head': source.token, 'label': metadata['label']}}}, pins)
                        _sync_directory(member)
                manifest = {'kind': _KIND, 'version': 1, 'review_sha256': review.sha256,
                    'resolution': 'keep-both', 'members': [asdict(member) for member in review.members],
                    'conflicts': [asdict(conflict) for conflict in review.conflicts]}
                _pin_json(prepared / MANIFEST, manifest, pins)
                _sync_directory(prepared / 'members')
                _sync_directory(prepared)
                receipt = {'destination': str(destination), 'verified': True,
                    'review_sha256': review.sha256, 'members': len(review.members),
                    'conflicts': len(review.conflicts), 'status': 'complete',
                    'durability_confirmed': True}
                if on_status is not None:
                    on_status('Publishing the verified keep-both library collection.')
                cancelled_check(cancelled)
                owned_claim()
                _verify_restored_copy(prepared, directories, pins,
                                      content_cancelled if content_cancelled is not None else cancelled)
                owned_claim()
                if content_cancelled is not None:
                    cancelled_check(content_cancelled)
                (prepared / INCOMPLETE).unlink()
                published = True
                _sync_directory(prepared)
                _sync_directory(prepared.parent)
                durable = True
            return receipt
    except Exception as error:
        if published:
            receipt.update(status='attention', durability_confirmed=durable)
            raise CollectionPublishedError(receipt) from error
        if claimed:
            try:
                owned_claim()
                shutil.rmtree(destination)
            except Exception:
                # A changed root is not ours to delete. An interrupted or
                # uncleaned claim retains the standard unopenable marker.
                error.add_note('Incomplete collection cleanup was not confirmed; inspect the destination.')
        raise
    finally:
        passwords = None


@dataclass(frozen=True)
class CollectionMember:
    token: str
    label: str
    root: Path
    libraries: tuple[LibrarySummary, ...]
    root_identity: tuple
    database_identity: tuple


@dataclass(frozen=True)
class Collection:
    root: Path
    manifest_sha256: str
    members: tuple[CollectionMember, ...]
    conflicts: tuple[LibraryConflict, ...]


def is_collection(path):
    return os.path.lexists(Path(path) / MANIFEST)


def open_collection(path):
    """Read the local selector without initializing any database.

    Members remain editable. The creation receipt records provenance, not
    authority to execute a restored job or authenticate a quotation.
    """
    root = local_path(path, exists=True, directory=True)
    if os.path.lexists(root / INCOMPLETE):
        raise ValueError('This collection is incomplete. Create it again in a new folder.')
    manifest_path = root / MANIFEST
    value = read_json(manifest_path, max_bytes=8 * 1024 * 1024)
    if (type(value) is not dict or set(value) != {
            'kind', 'version', 'review_sha256', 'resolution', 'members', 'conflicts'}
            or value['kind'] != _KIND or type(value['version']) is not int or value['version'] != 1
            or value['resolution'] != 'keep-both' or type(value['members']) is not list
            or not 1 <= len(value['members']) <= 2 or type(value['conflicts']) is not list):
        raise ValueError('Unsupported snapshot collection.')
    _token(value['review_sha256'])
    digest = sha256(_canonical(value)).hexdigest()
    if hash_file(manifest_path) != digest:
        raise ValueError('The snapshot collection receipt changed or is not canonical.')
    result = []
    for member in value['members']:
        if (type(member) is not dict or set(member) != {
                'token', 'backup_checksum', 'label', 'encrypted', 'schema_version', 'warnings', 'libraries'}
                or type(member['encrypted']) is not bool or type(member['libraries']) is not list
                or type(member['schema_version']) is not int or member['schema_version'] < 1
                or type(member['warnings']) is not list
                or any(not isinstance(item, str) or len(item) > 4000 for item in member['warnings'])):
            raise ValueError('Unsupported collection member.')
        token = _token(member['token'])
        _token(member['backup_checksum']); _label(member['label'])
        libraries = []
        for item in member['libraries']:
            if (type(item) is not dict or set(item) != {
                    'id', 'name', 'archived', 'content_sha256', 'editions', 'evidence'}
                    or not isinstance(item['id'], str) or not 1 <= len(item['id']) <= 512
                    or not isinstance(item['name'], str) or not 1 <= len(item['name']) <= 512
                    or '\x00' in item['id'] or '\x00' in item['name']
                    or type(item['archived']) is not bool
                    or any(type(item[key]) is not int or item[key] < 0 for key in ('editions', 'evidence'))):
                raise ValueError('Unsupported library identity in the collection.')
            _token(item['content_sha256'])
            libraries.append(LibrarySummary(**item))
        if len({item.id for item in libraries}) != len(libraries):
            raise ValueError('The collection repeats a library identity within one member.')
        member_root = local_path(root / 'members' / token, exists=True, directory=True)
        database = local_path(member_root / 'library.sqlite', exists=True)
        info = member_root.lstat()
        result.append(CollectionMember(token, member['label'], member_root, tuple(libraries),
                                       (info.st_dev, info.st_ino), _identity(database.lstat())))
    if len({member.token for member in result}) != len(result):
        raise ValueError('The collection repeats a snapshot token.')
    expected_conflicts = []
    if len(result) == 2:
        first = {item.id: item for item in result[0].libraries}
        for other in result[1].libraries:
            if other.id in first:
                original = first[other.id]
                expected_conflicts.append(LibraryConflict(other.id, original.name, other.name,
                    original.content_sha256 != other.content_sha256))
    if value['conflicts'] != [asdict(item) for item in expected_conflicts]:
        raise ValueError('The collection conflict receipt is inconsistent.')
    return Collection(root, digest, tuple(result), tuple(expected_conflicts))


def selected_member(collection, index):
    if type(collection) is not Collection or type(index) is not int or not 0 <= index < len(collection.members):
        raise ValueError('Select one library member explicitly.')
    current = open_collection(collection.root)
    if current != collection:
        raise ValueError('The collection or selected library changed. Open the selector again.')
    return current.members[index].root
