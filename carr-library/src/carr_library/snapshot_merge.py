"""Reviewed additive merge of authenticated complete-library snapshots.

Fixed V6 producer contracts distinguish immutable source/evidence identity from
editable metadata. This is not arbitrary SQLite introspection or a SQL union.
Revisions use Storage's canonical publisher; only database-local page rowids
are regenerated. Citation identities and locators remain unchanged. Managed
sidecars remain complete producer units. Both input trees are read-only; final
publication uses the existing checksum-verified restore into a fresh root.

This two-way merge does not infer deletion or choose the latest timestamp.
Missing records are additions. Every differing editable record needs an explicit
choice; incompatible immutable identities refuse the entire operation.
"""
from contextlib import closing
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sqlite3
from tempfile import TemporaryDirectory

from . import library_backup as backup
from .backup_files import local_path
from .ingest.restore import RestoreError
from .pending_backup import _copy as _copy_verified
from .storage.revisions import CURRENT_SCHEMA_VERSION, Page, Storage
from .storage.schema_identity import expected_schema_fingerprint

MAX_RECORDS = 250000
MAX_RECORD_BYTES = 128 * 1024**2


@dataclass(frozen=True)
class Snapshot:
    folder: str
    manifest_sha256: str


@dataclass(frozen=True)
class Conflict:
    identity: str
    kind: str
    key: tuple
    first: str
    second: str
    immutable: bool = False


@dataclass(frozen=True)
class MergePlan:
    first: Snapshot
    second: Snapshot
    conflicts: tuple[Conflict, ...]
    additions: tuple[tuple[str, int, int], ...]
    sha256: str

    @property
    def blocked(self):
        return any(row.immutable for row in self.conflicts)


@dataclass(frozen=True)
class _Record:
    """One released producer's persistent identity and immutable value columns."""
    name: str
    columns: tuple[str, ...]
    key: tuple[str, ...]
    immutable: tuple[str, ...] = ()

    def values(self, row, names):
        return tuple(row[self.columns.index(name)] for name in names)

    def identity(self, row):
        return self.values(row, self.key)


def _record(name, columns, key, immutable=''):
    return _Record(name, tuple(columns.split()), tuple(key.split()), tuple(immutable.split()))


# Only these released producers may enter the new catalog. Unknown schemas are
# refused. Work authors form one ordered value; revisions use Page publication.
_RECORDS = (
    _record('workspace', 'id', 'id'),
    _record('workspace_meta', 'workspace name description archived', 'workspace'),
    _record('catalog_asset', 'digest mime size', 'digest', 'mime size'),
    _record('catalog_edition', 'workspace id work asset language edition volume',
            'workspace id', 'work asset'),
    _record('catalog_collection', 'workspace id name archived', 'workspace id'),
    _record('catalog_membership', 'workspace collection edition', 'workspace collection edition'),
    _record('active', 'workspace edition revision', 'workspace edition'),
    _record('source_metadata', 'workspace edition revision author title volume edition_label',
            'workspace edition revision', 'author title volume edition_label'),
    _record('source_page_review',
            'workspace edition revision physical raw_sha256 render_sha256 renderer reviewer active',
            'workspace edition revision physical', 'raw_sha256 render_sha256 renderer reviewer'),
    _record('research_topic', 'workspace id parent name position archived', 'workspace id'),
    _record('research_evidence', 'workspace topic id payload checksum note',
            'workspace topic id', 'payload checksum'),
    _record('research_saved_query', 'workspace topic id name query field result_limit archived',
            'workspace topic id'),
    _record('research_tag', 'workspace id name', 'workspace id'),
    _record('research_evidence_tag', 'workspace topic evidence tag', 'workspace topic evidence tag'),
    _record('academic_reference',
            'workspace id title authors item_type year container_title publisher volume issue pages '
            'doi isbn url abstract notes tags reading_status priority rating progress archived '
            'edition_id created_utc updated_utc search_text edition',
            'workspace id', 'created_utc'),
    _record('import_publication', 'revision request_id attempt sha256',
            'revision', 'request_id attempt sha256'),
)
_BY_NAME = {row.name: row for row in _RECORDS}
_WORK = _record('work', 'workspace id title authors', 'workspace id')
_REVISION = _record('revision', 'id workspace edition asset config pages',
                    'id', 'workspace edition asset config pages')
_SPECS = (*_RECORDS, _WORK, _REVISION)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _digest(value):
    return sha256(_json(value)).hexdigest()


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Snapshot merge cancelled before completion.')


def _summary(value):
    text = _json(value).decode('utf-8')
    return text if len(text) <= 3000 else text[:3000] + '\n… SHA256: ' + _digest(value)


def _identity(kind, key):
    return kind + ':' + _digest(key)


def _component(path):
    """Coupled job control, checkpoints and assets never mix file by file."""
    # Each canonical reader session contains its full draft/history/cursor and
    # inert voice presentation; choose those exact bytes as one released unit.
    if backup.is_session_path(path):
        return path
    parts = PurePosixPath(path).parts
    if parts[0] in ('audio-projects', 'transcription-jobs', 'media-conversion-jobs'):
        return '/'.join(parts[:2])
    if parts[0] in ('narration-projects', 'narration-imports'):
        return parts[0] + '/' + parts[1].split('.')[0]
    if parts[:2] == ('state', 'assistant'):
        if parts[2] == 'templates':
            return path
        return 'state/assistant/' + parts[2].split('.')[0]
    if parts[:2] == ('state', 'translation'):
        return path
    if parts[:2] == ('state', 'historical-backups'):
        return '/'.join(parts[:3])
    if parts[:3] == ('state', 'studio', 'recordings'):
        return ('/'.join(parts[:3]) + '/' + parts[3].split('.')[0]
                if not parts[3].startswith('.') else '/'.join(parts[:4]))
    # Cross-file catalogs, including revocations and archive links, stay atomic.
    for prefix in ('state/studio/voice-profiles', 'state/transcription-imports', 'state/audio/books'):
        if path.startswith(prefix + '/'):
            return prefix
    if path in backup._SIMPLE_SIDECARS or len(parts) == 1 or path == 'state/operations/resources.json':
        return path
    raise RestoreError('The snapshot contains a producer without a reviewed merge adapter.')


@dataclass
class _Captured:
    snapshot: Snapshot
    manifest: dict
    records: dict
    components: dict


def _capture(snapshot, stage, cancelled):
    if not isinstance(snapshot, Snapshot):
        raise RestoreError('Choose two complete snapshots and independently saved manifest checksums.')
    source = local_path(snapshot.folder, exists=True)
    stage.mkdir(mode=0o700)
    manifest = backup._read_manifest(source, snapshot.manifest_sha256, cancelled=cancelled)
    if CURRENT_SCHEMA_VERSION != 6 or manifest['schema_version'] != 6 or backup._legacy_state_layout(manifest):
        raise RestoreError('Snapshot merge requires current V6 complete backups. Restore and back up older copies separately first.')
    backup._verify_contents(source, stage, manifest,
        expected_manifest_sha256=snapshot.manifest_sha256, cancelled=cancelled,
        content_cancelled=cancelled)
    records, count, size = {}, 0, 0

    def retain(kind, key, row):
        nonlocal count, size
        _check(cancelled)
        count += 1
        size += len(_json(row))
        if count > MAX_RECORDS or size > MAX_RECORD_BYTES:
            raise RestoreError('Snapshot merge exceeds its reviewed record or text budget; neither input was changed.')
        records.setdefault(kind, {})[key] = row

    with closing(sqlite3.connect((stage / backup.DATABASE).as_uri() + '?mode=ro', uri=True)) as db:
        for spec in _RECORDS:
            _check(cancelled)
            # Names come solely from fixed, reviewed V6 producer contracts.
            for row in db.execute('SELECT ' + ','.join(spec.columns) + ' FROM ' + spec.name):
                retain(spec.name, spec.identity(row), tuple(row))
        for ws, ident, title in db.execute('SELECT workspace,id,title FROM catalog_work'):
            authors = tuple(tuple(row) for row in db.execute(
                'SELECT position,name FROM catalog_author WHERE workspace=? AND work=? ORDER BY position', (ws, ident)))
            retain('work', (ws, ident), (ws, ident, title, authors))
        for row in db.execute('SELECT id,workspace,edition,asset,config FROM revision'):
            pages = []
            for page in db.execute('SELECT ordinal,physical,printed,verified,raw,digest FROM page WHERE revision=? ORDER BY ordinal', (row[0],)):
                _check(cancelled)
                count += 1
                size += len(_json(tuple(page)))
                if count > MAX_RECORDS or size > MAX_RECORD_BYTES:
                    raise RestoreError('Snapshot merge exceeds its reviewed page or text budget; neither input was changed.')
                pages.append(tuple(page))
            retain('revision', (row[0],), (*row, tuple(pages)))
    components = {}
    for entry in backup._manifest_sidecars(manifest):
        _check(cancelled)
        components.setdefault(_component(entry['path']), []).append(entry)
    components = {key: tuple(sorted(value, key=lambda row: row['path'])) for key, value in components.items()}
    return _Captured(Snapshot(str(source), snapshot.manifest_sha256), manifest, records, components)


def _compare(first, second):
    conflicts, additions = [], []
    for spec in _SPECS:
        a, b = first.records.get(spec.name, {}), second.records.get(spec.name, {})
        additions.append((spec.name, len(a.keys() - b.keys()), len(b.keys() - a.keys())))
        for key in sorted(a.keys() & b.keys()):
            if a[key] != b[key]:
                immutable = spec.values(a[key], spec.immutable) != spec.values(b[key], spec.immutable)
                conflicts.append(Conflict(_identity(spec.name, key), spec.name, key,
                    _summary(dict(zip(spec.columns, a[key]))),
                    _summary(dict(zip(spec.columns, b[key]))), immutable))
    # V6 also binds one request/attempt pair to one immutable publication.
    # Distinct revision primary keys must not hide this producer identity.
    spec = _BY_NAME['import_publication']
    a, b = ({spec.values(row, ('request_id', 'attempt')): row
             for row in captured.records.get(spec.name, {}).values()}
            for captured in (first, second))
    for key in sorted(a.keys() & b.keys()):
        if spec.identity(a[key]) != spec.identity(b[key]):
            conflicts.append(Conflict(_identity(spec.name, key), spec.name, key,
                _summary(dict(zip(spec.columns, a[key]))),
                _summary(dict(zip(spec.columns, b[key]))), True))
    a, b = first.components, second.components
    additions.append(('managed_components', len(a.keys() - b.keys()), len(b.keys() - a.keys())))
    for key in sorted(a.keys() & b.keys()):
        if a[key] != b[key]:
            conflicts.append(Conflict(_identity('component', (key,)), 'component', (key,), _summary(a[key]), _summary(b[key])))
    a, b = first.manifest.get('pending'), second.manifest.get('pending')
    if a is not None and b is not None and a != b:
        conflicts.append(Conflict(_identity('pending_imports', ()), 'pending_imports', (), _summary(a), _summary(b)))
    payload = dict(version=1, first=asdict(first.snapshot), second=asdict(second.snapshot),
                   conflicts=[asdict(row) for row in conflicts], additions=additions)
    return MergePlan(first.snapshot, second.snapshot, tuple(conflicts), tuple(additions), _digest(payload))


def preview_merge(first, second, *, cancelled=lambda: False):
    """Authenticate both complete graphs without creating a result root."""
    _check(cancelled)
    with TemporaryDirectory(prefix='carr-merge-preview-') as temporary:
        stage = Path(temporary)
        a = _capture(first, stage / 'first', cancelled)
        b = _capture(second, stage / 'second', cancelled)
        _check(cancelled)
        return _compare(a, b)


def _selected(first, second, kind, choices):
    result = dict(first)
    for key, value in second.items():
        if key not in result or (result[key] != value and choices[_identity(kind, key)] == 'second'):
            result[key] = value
    return result


def _insert(storage, spec, records, cancelled):
    statement = 'INSERT INTO ' + spec.name + '(' + ','.join(spec.columns) + ') VALUES(' + ','.join('?' for _ in spec.columns) + ')'
    for row in records.values():
        _check(cancelled)
        storage.db.execute(statement, row)


def _catalog(path, records, cancelled):
    with closing(Storage(path, schema_version=6)) as storage:
        with storage.transaction():
            # Defer FK ordering inside this private transaction only. FKs,
            # identity triggers, seals and schema invariants remain enabled.
            storage.db.execute('PRAGMA defer_foreign_keys=ON')
            for name in ('workspace', 'workspace_meta', 'catalog_asset'):
                _insert(storage, _BY_NAME[name], records.get(name, {}), cancelled)
            for ws, ident, title, authors in records.get('work', {}).values():
                _check(cancelled)
                storage.db.execute('INSERT INTO catalog_work(workspace,id,title) VALUES(?,?,?)', (ws, ident, title))
                storage.db.executemany('INSERT INTO catalog_author(workspace,work,position,name) VALUES(?,?,?,?)',
                    ((ws, ident, position, author) for position, author in authors))
            for name in ('catalog_edition', 'catalog_collection', 'catalog_membership'):
                _insert(storage, _BY_NAME[name], records.get(name, {}), cancelled)
            for ident, ws, edition, asset, config, pages in records.get('revision', {}).values():
                _check(cancelled)
                if tuple(page[0] for page in pages) != tuple(range(1, len(pages) + 1)):
                    raise RestoreError('Revision page order cannot be represented without changing its locators.')
                storage.stage_revision(ws, edition, ident, asset, config,
                    (Page(raw, physical, printed, bool(verified)) for _, physical, printed, verified, raw, _ in pages))
            # The canonical publisher selects each published revision. Restore
            # the reviewed active pointers and rebuild the disposable index.
            storage.db.execute('DELETE FROM indexed')
            storage.db.execute('DELETE FROM active')
            _insert(storage, _BY_NAME['active'], records.get('active', {}), cancelled)
            storage.db.execute('INSERT INTO indexed SELECT id,raw FROM active_page')
            for spec in _RECORDS:
                if spec.name in ('workspace', 'workspace_meta', 'catalog_asset', 'catalog_edition',
                                  'catalog_collection', 'catalog_membership', 'active'):
                    continue
                _insert(storage, spec, records.get(spec.name, {}), cancelled)
            _check(cancelled)
            storage._check()
        storage.check()


def merge_snapshots(plan, choices, destination, *, confirmed=False, cancelled=lambda: False):
    """Revalidate a reviewed plan, combine typed records, restore a fresh root.

    Every editable conflict must map to exactly 'first' or 'second'. There is no
    default, timestamp winner, identity rewriting, overwrite, external execution
    or automatic opening of the result.
    """
    if not isinstance(plan, MergePlan) or confirmed is not True:
        raise RestoreError('Review the snapshot merge and explicitly confirm its fresh destination.')
    if type(choices) is not dict:
        raise RestoreError('Explicit choices for every conflict are required.')
    expected = {row.identity for row in plan.conflicts if not row.immutable}
    if plan.blocked or set(choices) != expected or any(value not in ('first', 'second') for value in choices.values()):
        raise RestoreError('Resolve every editable conflict; incompatible immutable identities cannot be merged.')
    choices = dict(choices)
    destination = backup._destination(destination, plan.first.folder)
    backup._destination(destination, plan.second.folder)
    _check(cancelled)
    with TemporaryDirectory(prefix='.carr-merge-', dir=destination.parent) as temporary:
        stage = Path(temporary)
        a = _capture(plan.first, stage / 'first', cancelled)
        b = _capture(plan.second, stage / 'second', cancelled)
        current = _compare(a, b)
        if current != plan:
            raise RestoreError('The snapshot comparison changed. Preview both inputs again before merging.')
        records = {spec.name: _selected(a.records.get(spec.name, {}), b.records.get(spec.name, {}), spec.name, choices)
                   for spec in _SPECS}
        composite = stage / 'composite'
        composite.mkdir(mode=0o700)
        # Current managed manifests declare this root even with zero sidecars.
        (composite / backup.SIDECARS).mkdir(mode=0o700)
        try:
            _catalog(composite / backup.DATABASE, records, cancelled)
        except (ValueError, sqlite3.Error) as exc:
            raise RestoreError('The selected records have incompatible references, names or topic ancestry. Choose compatible records or retain separate libraries.') from exc
        (composite / backup.ORIGINALS).mkdir(mode=0o700)
        assets = {}
        for captured in (a, b):
            for entry in captured.manifest['assets']:
                _check(cancelled)
                if entry['sha256'] in assets:
                    if assets[entry['sha256']] != entry:
                        raise RestoreError('The same original digest has conflicting immutable asset metadata.')
                    continue
                _copy_verified(Path(captured.snapshot.folder) / backup.ORIGINALS / entry['filename'],
                    composite / backup.ORIGINALS / entry['filename'], entry, cancelled)
                assets[entry['sha256']] = entry
        selected_components = dict(a.components)
        owners = {key: a for key in a.components}
        for key, value in b.components.items():
            if key not in selected_components or (selected_components[key] != value
                    and choices[_identity('component', (key,))] == 'second'):
                selected_components[key], owners[key] = value, b
        sidecars = []
        for key in sorted(selected_components):
            captured = owners[key]
            _, subdirectory = backup._sidecar_layout(captured.manifest)
            for entry in selected_components[key]:
                _check(cancelled)
                _copy_verified(Path(captured.snapshot.folder) / subdirectory / entry['path'],
                    composite / backup.SIDECARS / entry['path'], entry, cancelled)
                sidecars.append(entry)
        pending_owner = a if a.manifest.get('pending') is not None else b
        if a.manifest.get('pending') is not None and b.manifest.get('pending') is not None and a.manifest['pending'] != b.manifest['pending']:
            pending_owner = a if choices[_identity('pending_imports', ())] == 'first' else b
        pending = pending_owner.manifest.get('pending')
        if pending is not None:
            for entry in pending['files']:
                _copy_verified(Path(pending_owner.snapshot.folder) / backup.PENDING / entry['filename'],
                    composite / backup.PENDING / entry['filename'], entry, cancelled)
        profiles = {row.manifest.get('capacity_profile') for row in (a, b)} - {None}
        if len(profiles) > 1 or profiles and pending is not None and pending.get('capacity_profile') not in profiles:
            raise RestoreError('The selected pending component uses an incompatible backup capacity profile.')
        database = composite / backup.DATABASE
        manifest = dict(version=6 if profiles else 5 if pending is not None else 4,
            kind='carr-library', schema_version=6, schema_fingerprint=expected_schema_fingerprint(6),
            database=dict(filename=backup.DATABASE, size_bytes=database.stat().st_size,
                          sha256=backup._database_digest(database, cancelled)),
            assets=sorted(assets.values(), key=lambda row: row['sha256']),
            sidecars=sorted(sidecars, key=lambda row: row['path']))
        if pending is not None or profiles:
            manifest['pending'] = pending
        if profiles:
            manifest['capacity_profile'] = next(iter(profiles))
        raw = _json(manifest) + b'\n'
        backup._sync_file(composite / backup.MANIFEST, raw)
        checksum = sha256(raw).hexdigest()
        # Verify the combined graph, not merely each source in isolation.
        backup.verify_backup(composite, checksum, cancelled=cancelled, content_cancelled=cancelled)
        # Re-admit source bytes after composition. SQLite has never been opened
        # writable beside either input snapshot.
        for captured in (a, b):
            backup.verify_backup(captured.snapshot.folder, captured.snapshot.manifest_sha256,
                cancelled=cancelled, content_cancelled=cancelled)
        _check(cancelled)
        result = backup.restore_backup(composite, destination, checksum,
            cancelled=cancelled, content_cancelled=cancelled)
        return dict(version=1, restored=True, path=str(result), plan_sha256=plan.sha256,
            first_manifest_sha256=plan.first.manifest_sha256,
            second_manifest_sha256=plan.second.manifest_sha256,
            merged_manifest_sha256=checksum, choices=dict(sorted(choices.items())),
            decision_sha256=_digest(dict(plan_sha256=plan.sha256, choices=choices)),
            automatic_execution=False)
