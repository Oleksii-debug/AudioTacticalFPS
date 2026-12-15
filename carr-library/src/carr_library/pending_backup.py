"""Bounded, identity-preserving snapshots of the legacy import journals.

The caller holds ``exclusive_writer(app.root)`` during ``snapshot_pending``.
The directory is a component of the enclosing manifest-bound library backup,
not a standalone source of trust. Restore validates against the already checked
``stage/library.sqlite``. It never opens an external path recorded by a backup.

Only source locations and the data-directory binding change during restore.
Jobs, checkpoints, reviews, workspaces, editions and extraction identities stay
byte-for-byte intact. Missing original bytes fail the snapshot explicitly.
"""
from collections import Counter
from contextlib import contextmanager, ExitStack
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
from .backup_files import optional_present
import re
import sqlite3
import time

from .catalog.intake import MAX_BYTES, classify
from .backup_files import local_path, regular, sync_directory
from .extract.page_ocr import Config
from .ingest.batch_scan import planned_snapshot
from .ingest.batches import MAX_BATCH, MAX_BATCHES, MAX_ROWS, STATES, _BATCH_KEYS, _BATCH_V2_KEYS, _ROW_KEYS
from .ingest.pipeline import canonical, digest
from .ingest.retained_assets import SUFFIXES
from .ingest.source_profiles import (profile_from_value, profile_from_config,
                                    inspect_source, is_large, PdfProfile, MAX_TEXT_FRAGMENTS)
from .backup_capacity import capacity, pending_capacity, LARGE_SOURCE_PROFILE
from .audio.jobs import verified_reader, file_identity, _close_stage_resource
from .audio.media_conversion import _cancellation_queries
from .native_file_metadata import identity_timestamp_ns
from .ingest.worker import FIELDS, MAX_REQUEST, MAX_REVIEWS
from .storage.schema_identity import expected_schema_fingerprint, schema_fingerprint

MAX_JOURNAL = 512 * 1024**2
MAX_FILES = 25_000
MAX_SCAN_ENTRIES = 50_000
MAX_TOTAL = 8 * 1024**3
MAX_JOBS = 10_000
MAX_CHECKPOINTS = 100_000
MAX_PAYLOAD = 16 * 1024**2
_ID = re.compile(r'[0-9a-f]{32}\Z')
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_REQUEST_REQUIRED = {'version', 'request_id', 'data_dir', 'workspace', 'source',
                     'metadata', 'config', 'state'}
_REQUEST_OPTIONAL = {'asset_sha256', 'job', 'expected_manifest', 'result',
                     'attempt', 'publication_candidate', 'publication_watermark', 'source_profile'}
_JOB_STATES = {'pending', 'cancelled', 'failed', 'quarantined', 'complete', 'superseded', 'conflict'}
_REQUEST_STATES = _JOB_STATES | {'running', 'timed_out'}
_SCHEMA = '''
CREATE TABLE job(id TEXT PRIMARY KEY, workspace TEXT NOT NULL,
  edition TEXT NOT NULL, asset TEXT NOT NULL, config TEXT NOT NULL,
  count INTEGER NOT NULL, expected_active TEXT, state TEXT NOT NULL,
  error TEXT);
CREATE TABLE checkpoint(job TEXT NOT NULL REFERENCES job(id),
  ordinal INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
  PRIMARY KEY(job,ordinal));
'''


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Pending import backup cancelled.')


def _text(value, limit=32768, *, empty=False):
    return isinstance(value, str) and len(value) <= limit and '\x00' not in value and (empty or bool(value))


def _hash(value):
    return isinstance(value, str) and bool(_HASH.fullmatch(value))


def _id(value):
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def _source(value):
    """Validate a saved location without accessing it, including Windows paths."""
    if not _text(value) or value.startswith(('//', '\\\\')):
        raise ValueError('Invalid local pending source path.')
    path = PureWindowsPath(value) if PureWindowsPath(value).drive else PurePosixPath(value)
    if not path.is_absolute() or '..' in path.parts or any(ord(c) < 32 for c in value):
        raise ValueError('Invalid local pending source path.')
    return value


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate pending journal JSON key.')
        value[key] = item
    return value


def _decode(raw, *, newline=True):
    try:
        value = json.loads(raw, object_pairs_hook=_unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite JSON.')))
        if (canonical(value) + ('\n' if newline else '')).encode('utf-8') != raw:
            raise ValueError('Pending journal JSON is not canonical.')
    except (UnicodeError, TypeError, RecursionError) as exc:
        raise ValueError('Invalid pending journal JSON.') from exc
    return value


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, identity_timestamp_ns(info))


def _read(path, maximum, *, cancelled=lambda: False):
    _check(cancelled)
    path = local_path(path, exists=True)
    before = regular(path)
    if not 0 < before.st_size <= maximum:
        raise ValueError('Pending import file exceeds its size budget.')
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError('Pending import file changed during read.')
        _check(cancelled)
        raw = stream.read(before.st_size + 1)
        _check(cancelled)
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError('Pending import file changed during read.')
        # Keep the final Stop probe inside the verified read lease. A
        # non-cancelling callback can still replace or rewrite this record.
        _check(cancelled)
    if len(raw) != before.st_size or _stamp(regular(path)) != _stamp(before):
        raise ValueError('Pending import file changed during read.')
    return raw


def _write(path, raw, *, cancelled=lambda: False):
    _check(cancelled)
    path = local_path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _close_stage_resource(path.open('xb'), label='Pending record stage') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    entry = {'filename': path.name, 'size_bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
    _verify_written(path, entry, cancelled)
    return entry


def _copy(source, target, entry, cancelled):
    """Bounded stable copy, with the expected size and hash checked before use."""
    _check(cancelled)
    source = local_path(source, exists=True)
    before = regular(source)
    if before.st_size != entry['size_bytes']:
        raise ValueError('Pending import backup size mismatch.')
    target = local_path(target)
    hashed, size = sha256(), 0
    _check(cancelled)
    with verified_reader(source, expected_identity=file_identity(before)) as read:
        if _stamp(os.fstat(read.fileno())) != _stamp(before):
            raise ValueError('Pending import backup changed during read.')
        _check(cancelled)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        _check(cancelled)
        with _close_stage_resource(target.open('xb'), label='Pending copy stage') as write:
            while True:
                _check(cancelled)
                block = read.read(min(1024 * 1024, entry['size_bytes'] - size + 1))
                _check(cancelled)
                if not block:
                    break
                size += len(block)
                if size > entry['size_bytes']:
                    raise ValueError('Pending import backup grew during read.')
                hashed.update(block)
                write.write(block)
            _check(cancelled)
            write.flush()
            os.fsync(write.fileno())
            _check(cancelled)
            if _stamp(os.fstat(read.fileno())) != _stamp(before):
                raise ValueError('Pending import backup changed during read.')
    if (_stamp(regular(source)) != _stamp(before) or size != entry['size_bytes']
            or hashed.hexdigest() != entry['sha256']):
        raise ValueError('Pending import backup checksum mismatch.')
    _verify_written(target, entry, cancelled)


def _verify_written(path, expected, cancelled):
    """Check actual closed stage bytes, not just the input to write()."""
    _check(cancelled)
    if regular(path).st_size != expected['size_bytes']:
        raise ValueError('Written pending import size mismatch.')
    actual = _entry(path, path.name, cancelled)
    if (actual['size_bytes'], actual['sha256']) != (expected['size_bytes'], expected['sha256']):
        raise ValueError('Written pending import checksum mismatch.')
    # _entry already checked Stop inside its verified read lease. Do not
    # dispatch another callback after accepting the actual stage digest.


def _entry(path, name, cancelled):
    _check(cancelled)
    before = regular(path)
    hashed, size = sha256(), 0
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError('Pending import file changed during hashing.')
        while True:
            _check(cancelled)
            block = stream.read(min(1024 * 1024, before.st_size - size + 1))
            _check(cancelled)
            if not block:
                break
            size += len(block)
            if size > before.st_size:
                raise ValueError('Pending import file grew during hashing.')
            hashed.update(block)
        # Settle the final callback before the shared reader checks identity
        # and native change time; never return a digest after a later probe.
        _check(cancelled)
    if _stamp(regular(path)) != _stamp(before) or size != before.st_size:
        raise ValueError('Pending import file changed during hashing.')
    return {'filename': name, 'size_bytes': size, 'sha256': hashed.hexdigest()}


def _manifest(value, profile=None):
    if (not isinstance(value, dict) or set(value) != {'sha256', 'mime', 'size'}
            or not _hash(value['sha256']) or not isinstance(value['mime'], str)
            or value['mime'] not in SUFFIXES
            or type(value['size']) is not int
            or not 0 < value['size'] <= (profile.maximum_bytes if profile is not None else MAX_BYTES)
            or profile is not None and value['mime'] != profile.mime):
        raise ValueError('Invalid pending source manifest.')
    return value


def _config(value):
    # Canonical V5 archives predate the two optional verified-pack fields.
    # Validate their exact old shape while preserving its stored identity.
    from .ingest.publication_identity import validate_configuration
    validate_configuration(value)


def _pending_db(db):
    """Use the shared cleanup owner with SQLite's additional error family."""
    return _close_stage_resource(db, label='Pending SQLite connection',
                                 close_errors=(OSError, sqlite3.Error))


def _catalog(path, *, limits=None):
    limits = limits or capacity()
    path = local_path(path, exists=True)
    if not 0 < regular(path).st_size <= limits['database']:
        raise ValueError('Invalid catalog for pending import recovery.')
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (3, 4, 5, 6) or schema_fingerprint(db) != expected_schema_fingerprint(version):
            raise ValueError('Pending imports require the canonical catalog schema.')
    except BaseException:
        with _pending_db(db):
            raise
    return db


def _workspace(db, workspace):
    if not _text(workspace, 200) or db.execute('SELECT 1 FROM workspace_meta WHERE workspace=?', (workspace,)).fetchone() is None:
        raise ValueError('Pending import belongs to a foreign workspace.')


def _metadata(value, db, workspace):
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError('Invalid pending request metadata.')
    for key in ('work_id', 'edition_id'):
        if not _text(value[key], 200):
            raise ValueError('Invalid pending bibliographic identity.')
    if not _text(value['title'], 4000, empty=True):
        raise ValueError('Invalid pending title.')
    for key in ('language', 'edition', 'volume'):
        if value[key] is not None and not _text(value[key], 4000, empty=True):
            raise ValueError('Invalid pending metadata text.')
    for key in ('authors', 'collections'):
        items = value[key]
        if (not isinstance(items, list) or len(items) > 128
                or any(not _text(item, 4000 if key == 'authors' else 200) for item in items)):
            raise ValueError('Invalid pending metadata sequence.')
    if len(set(value['collections'])) != len(value['collections']):
        raise ValueError('Duplicate pending collection.')
    for collection in value['collections']:
        if db.execute('SELECT 1 FROM catalog_collection WHERE workspace=? AND id=?', (workspace, collection)).fetchone() is None:
            raise ValueError('Pending import collection belongs to another workspace.')
    edition = db.execute('SELECT work,asset FROM catalog_edition WHERE workspace=? AND id=?',
                         (workspace, value['edition_id'])).fetchone()
    if edition is not None and edition['work'] != value['work_id']:
        raise ValueError('Pending edition/work identity differs from the catalog.')


def _result(value, workspace, edition, db, *, complete=False, asset=None, request_id=None):
    if value is None and not complete:
        return
    if not isinstance(value, dict) or len(canonical(value).encode('utf-8')) > MAX_REQUEST:
        raise ValueError('Invalid pending import result.')
    if value.get('workspace', workspace) != workspace or value.get('edition', edition) != edition:
        raise ValueError('Pending result has a foreign workspace or edition.')
    if complete:
        revision = value.get('id')
        if value.get('state') != 'complete' or not _hash(revision):
            raise ValueError('Invalid complete import result.')
        if not _hash(asset) or value.get('asset', asset) != asset:
            raise ValueError('Complete import result source differs from its saved request.')
        if db.execute('SELECT 1 FROM revision JOIN sealed ON sealed.revision=revision.id '
                      'WHERE revision.id=? AND workspace=? AND edition=? AND asset=?',
                      (revision, workspace, edition, asset)).fetchone() is None:
            raise ValueError('Import completion has no matching sealed source publication.')
        # V3/V4 predate the immutable receipt table. Receiptless historical
        # revisions are still admissible, but a recorded request owns its seal.
        if db.execute('PRAGMA user_version').fetchone()[0] >= 5:
            receipt = db.execute('SELECT request_id FROM import_publication WHERE revision=?',
                                 (revision,)).fetchone()
            if receipt is not None and receipt[0] != request_id:
                raise ValueError('Import completion has a foreign publication receipt.')


def _request(record, request_id, data_dir, db):
    if (not isinstance(record, dict) or not _REQUEST_REQUIRED <= set(record)
            or set(record) - _REQUEST_REQUIRED - _REQUEST_OPTIONAL
            or type(record['version']) is not int or record['version'] not in (1, 2, 3)
            or ('source_profile' in record) != (record['version'] >= 2)
            or record['request_id'] != request_id or not _id(request_id)
            or record['data_dir'] != data_dir or not isinstance(record['state'], str)
            or record['state'] not in _REQUEST_STATES):
        raise ValueError('Invalid pending request schema or data-directory binding.')
    _source(record['source'])
    _workspace(db, record['workspace'])
    _metadata(record['metadata'], db, record['workspace'])
    _config(record['config'])
    profile = profile_from_value(record['source_profile']) if record['version'] >= 2 else None
    if profile is not None and is_large(profile) != (record['version'] == 3):
        raise ValueError('Pending source profile differs from its request version.')
    if 'expected_manifest' in record:
        _manifest(record['expected_manifest'], profile)
    # Legacy bounded watermarks are inert compatibility data, never proof.
    boundary = record.get('publication_watermark')
    if boundary is not None and (type(boundary) is not int or not 0 <= boundary < 2 ** 63):
        raise ValueError('Invalid pending request publication boundary.')
    for key in ('asset_sha256', 'job'):
        if key in record and not _hash(record[key]):
            raise ValueError('Invalid pending request journal identity.')
    if ('asset_sha256' in record and 'expected_manifest' in record
            and record['asset_sha256'] != record['expected_manifest']['sha256']):
        raise ValueError('Pending request source identity changed.')
    if 'attempt' in record and not _id(record['attempt']):
        raise ValueError('Invalid pending import attempt identity.')
    candidate = record.get('publication_candidate')
    if candidate is not None:
        if (not isinstance(candidate, dict)
                or set(candidate) != {'attempt', 'revision', 'sha256', 'completed', 'manifest'}
                or not _id(candidate['attempt']) or candidate['attempt'] != record.get('attempt')
                or not _hash(candidate['revision']) or not _hash(candidate['sha256'])
                or type(candidate['completed']) is not int or candidate['completed'] < 1):
            raise ValueError('Invalid pending import publication candidate.')
        manifest = _manifest(candidate['manifest'], profile)
        if (manifest['sha256'] != record.get('asset_sha256')
                or (record.get('expected_manifest') is not None
                    and manifest != record['expected_manifest'])
                or (record.get('job') is not None and candidate['revision'] != record['job'])):
            raise ValueError('Pending publication candidate has a foreign source or journal identity.')
    _result(record.get('result'), record['workspace'], record['metadata']['edition_id'], db,
            complete=record['state'] == 'complete', asset=record.get('asset_sha256'),
             request_id=request_id)


def _batch(record, batch_id, data_dir, db, *, requests=None):
    if (not isinstance(record, dict)
            or set(record) != (_BATCH_KEYS if record.get('version') == 1 else _BATCH_V2_KEYS)
            or type(record['version']) is not int or record['version'] not in (1, 2)
            or record['batch_id'] != batch_id or not _id(batch_id) or record['data_dir'] != data_dir
            or record['state'] not in ('queued', 'running', 'paused', 'attention', 'complete')
            or type(record['recursive']) is not bool
            or not _text(record['created'], 64) or not _text(record['updated'], 64)
            or not isinstance(record['rows'], list) or len(record['rows']) > MAX_ROWS
            or not isinstance(record['collections'], list) or len(record['collections']) > 128
            or any(not _text(item, 200) for item in record['collections'])
            or len(set(record['collections'])) != len(record['collections'])):
        raise ValueError('Invalid pending batch schema or data-directory binding.')
    _workspace(db, record['workspace'])
    _config(record['config'])
    if record['version'] == 2:
        from .ingest.scan_pages import validate_batch_scan
        validate_batch_scan(record['scan'], batch_id=batch_id, recursive=record['recursive'])
    seen = {key: set() for key in ('row_id', 'work_id', 'edition_id', 'request_id')}
    sources = {}
    for row in record['rows']:
        if (not isinstance(row, dict) or set(row) != _ROW_KEYS or row['state'] not in STATES
                or not _text(row['file']) or not _text(row['title'], 4000, empty=True)
                or not _text(row['message'], 4000, empty=True)):
            raise ValueError('Invalid pending batch row.')
        for key, known in seen.items():
            if not _id(row[key]) or row[key] in known:
                raise ValueError('Duplicate pending batch identity.')
            known.add(row[key])
        # Rejected selections are inert audit records and can describe a path
        # that the scanner explicitly refused. They are never read or rebound.
        if row['manifest'] is None:
            if row['state'] != 'rejected' or not _text(row['source']):
                raise ValueError('A pending source is missing its planned identity.')
        else:
            _source(row['source'])
            _manifest(row['manifest'])
            if row['source'] in sources and sources[row['source']] != row['manifest']:
                raise ValueError('Conflicting pending source location in one batch.')
            sources[row['source']] = row['manifest']
        _metadata(dict(title=row['title'], authors=[], language=None, edition=None, volume=None,
                       collections=record['collections'], work_id=row['work_id'], edition_id=row['edition_id']),
                  db, record['workspace'])
        result = row['result']
        if row['state'] == 'complete' and isinstance(result, dict) and 'id' not in result:
            # Older batch summaries may omit the revision. Do not select an
            # arbitrary sealed publication or rewrite the historical row.
            # Only the exact separately validated completed request, with its
            # immutable receipt, can supply the missing revision authority.
            request = (requests or {}).get(row['request_id'])
            authority = request.get('result') if isinstance(request, dict) else None
            if (not isinstance(authority, dict) or request.get('state') != 'complete'
                    or authority.get('state') != 'complete' or not _hash(authority.get('id'))
                    or request.get('workspace') != record['workspace']
                    or request.get('metadata', {}).get('edition_id') != row['edition_id']
                    or request.get('asset_sha256') != row['manifest']['sha256']
                    or db.execute('PRAGMA user_version').fetchone()[0] < 5
                    or db.execute('SELECT 1 FROM import_publication WHERE revision=? AND request_id=?',
                                  (authority['id'], row['request_id'])).fetchone() is None):
                raise ValueError('Minimal completed batch result has no exact request receipt.')
            result = dict(result, id=authority['id'])
        _result(result, record['workspace'], row['edition_id'], db,
                complete=row['state'] == 'complete',
                asset=row['manifest']['sha256'] if row['manifest'] is not None else None,
                request_id=row['request_id'])
    for row in record['rows']:
        duplicate = row['duplicate_of']
        if duplicate is None:
            continue
        if not _text(duplicate) or row['manifest'] is None:
            raise ValueError('Invalid pending duplicate binding.')
        if duplicate.startswith('existing:'):
            if duplicate != 'existing:' + row['manifest']['sha256'] or db.execute(
                    'SELECT 1 FROM catalog_edition WHERE workspace=? AND asset=?',
                    (record['workspace'], row['manifest']['sha256'])).fetchone() is None:
                raise ValueError('Pending duplicate belongs to another workspace.')
        elif sources.get(duplicate) != row['manifest']:
            raise ValueError('Pending duplicate no longer identifies its planned source.')
    counts = dict.fromkeys(STATES, 0)
    counts.update(Counter(row['state'] for row in record['rows']))
    if (type(record['total']) is not int or record['total'] != len(record['rows'])
            or record['counts'] != counts or any(type(v) is not int for v in record['counts'].values())):
        raise ValueError('Pending batch summary differs from its rows.')


def _journal_schema(db):
    def signature(connection):
        return [(row[0], row[1], row[2], ' '.join(row[3].split()) if row[3] else None)
                for row in connection.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
    with _pending_db(sqlite3.connect(':memory:')) as expected:
        expected.executescript(_SCHEMA)
        if signature(db) != signature(expected) or db.execute('PRAGMA user_version').fetchone()[0] != 0:
            raise ValueError('Pending import journal has an unsupported schema.')
    if db.execute('PRAGMA quick_check').fetchall() != [('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Pending import journal integrity failed.')


def _recover_live_journal(path, cancelled, *, limits):
    """Let SQLite recover only the live journal under all snapshot guards.

    A forcibly stopped worker can leave a hot rollback journal, or a WAL that
    needs recovery before even SELECT can run.  mode=rw opens only the
    existing application-owned database; query_only still refuses SQL writes.
    The enclosing snapshot owns the application writer and every existing
    request/batch guard.  Archive verification never calls this helper and
    remains strictly read-only in _journal.
    """
    _check(cancelled)
    path = local_path(path, exists=True)
    if not 0 < regular(path).st_size <= limits['journal']:
        raise ValueError('Pending import journal exceeds its byte budget.')
    for suffix in ('-wal', '-shm', '-journal'):
        sidecar = Path(str(path) + suffix)
        if optional_present(sidecar):
            local_path(sidecar, exists=True)
    deadline = time.monotonic() + (3600 if limits['journal'] > MAX_JOURNAL else 60)
    try:
        with _pending_db(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True,
                                     isolation_level=None, timeout=0)) as db:
            db.set_progress_handler(
                lambda: int(cancelled() or time.monotonic() >= deadline), 10_000)
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA query_only=ON')
            _check(cancelled)
            # SQLite itself rolls back only the interrupted transaction, or
            # reads the last committed WAL frame. Never discard its sidecars.
            db.execute('SELECT name FROM sqlite_master LIMIT 1').fetchone()
    except sqlite3.Error:
        _check(cancelled)
        raise
    _check(cancelled)


def _journal(path, catalog, cancelled, *, limits=None):
    """Read-only validation; never CREATE tables in an imported database."""
    limits = limits or capacity()
    path = local_path(path, exists=True)
    if not 0 < regular(path).st_size <= limits['journal']:
        raise ValueError('Pending import journal exceeds its byte budget.')
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
    try:
        deadline = time.monotonic() + (3600 if limits['journal'] > MAX_JOURNAL else 60)
        db.set_progress_handler(lambda: int(cancelled() or time.monotonic() > deadline), 10_000)
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        _journal_schema(db)
        if (db.execute('SELECT count(*) FROM job').fetchone()[0] > MAX_JOBS
                or db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] > limits['checkpoints']):
            raise ValueError('Pending import journal exceeds its row budget.')
        db.row_factory = sqlite3.Row
        jobs = {}
        for item in db.execute('SELECT * FROM job ORDER BY id'):
            _check(cancelled)
            row = dict(item)
            if (not _hash(row['id']) or not _hash(row['asset']) or not _text(row['edition'], 200)
                    or not _text(row['config'], 128_000) or type(row['count']) is not int
                    or not 1 <= row['count'] <= MAX_TEXT_FRAGMENTS or row['state'] not in _JOB_STATES
                    or (row['error'] is not None and not _text(row['error'], 4000, empty=True))):
                raise ValueError('Invalid pending journal job.')
            _workspace(catalog, row['workspace'])
            settings = _decode(row['config'].encode('utf-8'), newline=False)
            if not isinstance(settings, dict) or settings.get('kind') not in ('logical_segment', 'physical_page'):
                raise ValueError('Invalid pending journal extraction identity.')
            profile = profile_from_config(settings)
            if is_large(profile) and limits['journal'] == MAX_JOURNAL:
                raise ValueError('Large-source journals need the explicit backup capacity profile.')
            if profile is not None and row['count'] > profile.maximum_records:
                raise ValueError('The saved source exceeds its selected record allowance.')
            if settings['kind'] == 'logical_segment':
                if profile is None and settings != {'adapter': 'strict-utf8-v1', 'kind': 'logical_segment'}:
                    raise ValueError('Unsupported pending text extraction identity.')
                if profile is None and row['count'] > 1000:
                    raise ValueError('Legacy pending text exceeds its segment limit.')
            else:
                if row['count'] > 1000:
                    raise ValueError('Pending PDF exceeds its page limit.')
                if profile is not None:
                    if not isinstance(profile, PdfProfile):
                        raise ValueError('A PDF journal cannot use a text source profile.')
                else:
                    required = {'adapter', 'kind', 'config', 'pypdf', 'pdfium'}
                    if (set(settings) not in (required, required | {'runtime_identity'})
                            or settings['adapter'] != 'page_ocr-v1'
                            or not _text(settings['pypdf'], 128) or not _text(settings['pdfium'], 128)):
                        raise ValueError('Unsupported pending PDF extraction identity.')
                    _config(settings['config'])
                    if 'runtime_identity' in settings and not isinstance(settings['runtime_identity'], dict):
                        raise ValueError('Invalid pending PDF runtime identity.')
            if row['id'] != digest(canonical([row['workspace'], row['edition'], row['asset'], row['config']])):
                raise ValueError('Pending journal job identity mismatch.')
            if row['expected_active'] is not None and (not _hash(row['expected_active']) or catalog.execute(
                    'SELECT 1 FROM revision WHERE id=? AND workspace=? AND edition=?',
                    (row['expected_active'], row['workspace'], row['edition'])).fetchone() is None):
                raise ValueError('Pending job expected revision has a foreign identity.')
            publication = catalog.execute('SELECT * FROM revision WHERE id=?', (row['id'],)).fetchone()
            if publication is not None and (publication['workspace'], publication['edition'], publication['asset'], publication['config']) != (
                    row['workspace'], row['edition'], row['asset'], row['config']):
                raise ValueError('Pending job differs from its published identity.')
            completed, payload_bytes = 0, 0
            for completed, checkpoint in enumerate(db.execute('SELECT job,ordinal,CASE WHEN '
                    'length(CAST(payload AS BLOB))<=? THEN payload ELSE NULL END AS payload,digest '
                    'FROM checkpoint WHERE job=? ORDER BY ordinal', (MAX_PAYLOAD, row['id'])), 1):
                _check(cancelled)
                _checkpoint(checkpoint, row, completed, settings['kind'])
                payload_bytes += len(checkpoint['payload'].encode('utf-8'))
                if isinstance(profile, PdfProfile) and payload_bytes > profile.maximum_checkpoint_bytes:
                    raise ValueError('PDF checkpoints exceed the aggregate selected profile.')
                if publication is not None:
                    payload = _decode(checkpoint['payload'].encode('utf-8'), newline=False)
                    stored = catalog.execute('SELECT * FROM page WHERE revision=? AND ordinal=?', (row['id'], completed)).fetchone()
                    if stored is None or (stored['raw'], stored['digest'], stored['physical'], stored['printed'], stored['verified']) != (
                            payload['raw_text'], digest(payload['raw_text']), payload['physical_index'], None, 0):
                        raise ValueError('Pending checkpoint differs from the immutable published page.')
            if completed > row['count']:
                raise ValueError('Pending checkpoint count exceeds the planned source.')
            if row['state'] in ('complete', 'superseded') and publication is None:
                raise ValueError('Completed import journal has no publication.')
            if publication is not None and (completed != row['count'] or catalog.execute(
                    'SELECT 1 FROM sealed WHERE revision=?', (row['id'],)).fetchone() is None
                    or catalog.execute('SELECT count(*) FROM page WHERE revision=?', (row['id'],)).fetchone()[0] != completed):
                raise ValueError('Published pending import has incomplete checkpoints.')
            jobs[row['id']] = row
        return db, jobs
    except sqlite3.Error:
        # SQLite's progress handler reports interruption as OperationalError.
        # Determine the primary cancellation before closing the connection.
        with _pending_db(db):
            _check(cancelled)
            raise
    except BaseException:
        with _pending_db(db):
            raise


def _checkpoint(checkpoint, job, ordinal, kind):
    raw = checkpoint['payload']
    if (type(checkpoint['ordinal']) is not int or checkpoint['ordinal'] != ordinal
            or not isinstance(raw, str) or len(raw.encode('utf-8')) > MAX_PAYLOAD
            or not _hash(checkpoint['digest']) or digest(raw) != checkpoint['digest']):
        raise ValueError('Pending checkpoint integrity failure.')
    value = _decode(raw.encode('utf-8'), newline=False)
    fields = {'physical_index', 'printed_label', 'printed_label_verified', 'raw_text', 'status', 'blocks', 'warnings', 'provenance'}
    if (not isinstance(value, dict) or set(value) != fields
            or value['physical_index'] != (ordinal if kind == 'physical_page' else None)
            or (kind == 'physical_page' and type(value['physical_index']) is not int)
            or value['printed_label'] is not None or value['printed_label_verified'] is not False
            or not _text(value['raw_text'], MAX_PAYLOAD, empty=True)
            or value['status'] not in ('candidate', 'blank', 'review_required')
            or not isinstance(value['blocks'], list) or not isinstance(value['warnings'], list)
            or not isinstance(value['provenance'], dict) or value['provenance'].get('asset_sha256') != job['asset']):
        raise ValueError('Pending checkpoint source or locator identity mismatch.')


def pending_roots(root, *, cancelled=lambda: False):
    root = Path(root)
    names = ('imports.sqlite', 'import-requests', 'import-batches')
    roots = []
    for name in names:
        _check(cancelled)
        if optional_present(root / name):
            roots.append(name)
    # Stop can dispatch an import operation after an earlier root was checked.
    _check(cancelled)
    if tuple(name for name in names if optional_present(root / name)) != tuple(roots):
        raise ValueError('Pending import roots changed during discovery; retry.')
    return tuple(roots)


def _inventory(root, *, cancelled=lambda: False):
    """Settle the bounded inventory after all caller Stop callbacks."""
    found = _scan_inventory(root, cancelled=cancelled)
    # The last probe can dispatch a writer after discovery. Reuse the same
    # bounded scanner without dispatching callbacks in the settlement pass.
    if _scan_inventory(root, cancelled=lambda: False) != found:
        raise ValueError('Pending import inventory changed during discovery; retry.')
    return found


def _scan_inventory(root, *, cancelled):
    """Bound and cancel discovery, including names skipped as transient."""
    found = {}
    scanned = 0

    def entries(directory, children):
        nonlocal scanned
        for child in children:
            _check(cancelled)
            scanned += 1
            if scanned > MAX_SCAN_ENTRIES:
                raise ValueError('Too many pending import directory entries.')
            yield directory / child.name

    for name in ('import-requests', 'import-batches'):
        _check(cancelled)
        directory = root / name
        if not optional_present(directory):
            continue
        local_path(directory, exists=True)
        regular(directory, directory=True)
        with _close_stage_resource(os.scandir(directory), label='Pending live inventory') as children:
            for path in entries(directory, children):
                if path.name == 'reviews' and name == 'import-requests':
                    regular(path, directory=True)
                    with _close_stage_resource(os.scandir(path), label='Pending live inventory') as reviews:
                        for review in entries(path, reviews):
                            info = regular(review)
                            if re.fullmatch('[0-9a-f]{32}\\.tmp', review.name):
                                continue
                            if not re.fullmatch('[0-9a-f]{32}\\.json', review.name):
                                raise ValueError('Unrecognized pending review journal file.')
                            found[review.relative_to(root).as_posix()] = _stamp(info)
                            if len(found) > MAX_FILES:
                                raise ValueError('Too many pending import sidecars.')
                    continue
                info = regular(path)
                if re.fullmatch('[0-9a-f]{32}(?:-[0-9a-f]{32})?\\.tmp|[0-9a-f]{32}\\.lock', path.name):
                    continue
                if not re.fullmatch('[0-9a-f]{32}\\.json', path.name):
                    raise ValueError('Unrecognized pending import journal file.')
                found[path.relative_to(root).as_posix()] = _stamp(info)
                if len(found) > MAX_FILES:
                    raise ValueError('Too many pending import sidecars.')
    _check(cancelled)
    return found


def _records(root, data_dir, db, names, *, cancelled=lambda: False, expected_files=None):
    requests, batches, reviews = {}, {}, {}
    # Validate the request sidecars before their dependent batch summaries.
    # All records still undergo the same manifest-bound read and validation.
    for name in sorted(names, key=lambda item: (item.startswith('import-batches/'), item)):
        _check(cancelled)
        if name == 'imports.sqlite' or name.startswith('originals/'):
            continue
        path = root / name
        batch = name.startswith('import-batches/')
        review = name.startswith('import-requests/reviews/')
        maximum = MAX_BATCH if batch else MAX_REVIEWS if review else MAX_REQUEST
        raw = _read(path, maximum, cancelled=cancelled)
        _check(cancelled)
        if expected_files is not None:
            # Parse only the exact manifest-bound bytes. A prior hash pass and
            # matching path metadata cannot authorize a different second read.
            expected = expected_files[name]
            if len(raw) != expected['size_bytes'] or sha256(raw).hexdigest() != expected['sha256']:
                raise ValueError('Pending import record checksum mismatch during validation.')
        _check(cancelled)
        value = _decode(raw)
        _check(cancelled)
        if batch:
            _batch(value, path.stem, data_dir, db, requests=requests)
            batches[path.stem] = value
        elif review:
            reviews[path.stem] = value
        else:
            _request(value, path.stem, data_dir, db)
            requests[path.stem] = value
    _check(cancelled)
    if len(batches) > MAX_BATCHES:
        raise ValueError('Too many pending import batches.')
    return requests, batches, reviews


def _relations(requests, batches, reviews, jobs, journal, *, cancelled=lambda: False):
    _check(cancelled)
    from .ingest.scan_pages import validate_scan_relations
    validate_scan_relations(batches, check=lambda: _check(cancelled))
    for request in requests.values():
        _check(cancelled)
        if 'job' in request:
            job = jobs.get(request['job'])
            if job is None or (job['workspace'], job['edition'], job['asset']) != (
                    request['workspace'], request['metadata']['edition_id'], request.get('asset_sha256')):
                raise ValueError('Pending request has a foreign journal job.')
            profile = profile_from_config(job['config'])
            expected = profile_from_value(request['source_profile']) if request['version'] >= 2 else None
            if profile != expected:
                raise ValueError('Pending request source profile differs from its exact journal.')
    for batch in batches.values():
        _check(cancelled)
        for row in batch['rows']:
            _check(cancelled)
            request = requests.get(row['request_id'])
            if request is None:
                if row['state'] in ('running', 'complete', 'quarantined'):
                    raise ValueError('Pending batch is missing its prepared import request.')
                continue
            expected = dict(workspace=batch['workspace'], source=row['source'], config=batch['config'],
                            expected_manifest=row['manifest'], metadata=dict(title=row['title'], authors=[], language=None,
                            edition=None, volume=None, collections=batch['collections'], work_id=row['work_id'], edition_id=row['edition_id']))
            if any(request.get(key) != value for key, value in expected.items()):
                raise ValueError('Pending request differs from its batch identity.')
    review_fields = {'request_id', 'workspace', 'job', 'edition', 'asset_sha256', 'physical',
                     'raw_sha256', 'checkpoint_sha256', 'renderer', 'render_sha256', 'reviewer'}
    for request_id, records in reviews.items():
        _check(cancelled)
        request = requests.get(request_id)
        if not isinstance(records, dict) or len(records) > 1000 or request is None or journal is None:
            raise ValueError('Pending reviews have no matching import request.')
        job = jobs.get(request.get('job'))
        if job is None:
            raise ValueError('Pending review has no matching journal job.')
        for key, review in records.items():
            _check(cancelled)
            if (not isinstance(review, dict) or set(review) != review_fields
                    or type(review['physical']) is not int or not 1 <= review['physical'] <= job['count']
                    or key != str(review['physical'])
                    or (review['request_id'], review['workspace'], review['job'], review['edition'], review['asset_sha256']) != (
                        request_id, job['workspace'], job['id'], job['edition'], job['asset'])
                    or not all(_hash(review[field]) for field in ('raw_sha256', 'checkpoint_sha256', 'render_sha256'))
                    or not _text(review['renderer'], 4000) or not _text(review['reviewer'], 512)):
                raise ValueError('Invalid pending review attestation identity.')
            checkpoint = journal.execute('SELECT payload,digest FROM checkpoint WHERE job=? AND ordinal=?',
                                         (job['id'], review['physical'])).fetchone()
            if checkpoint is None:
                raise ValueError('Pending review is missing its extracted checkpoint.')
            payload = _decode(checkpoint['payload'].encode('utf-8'), newline=False)
            if (checkpoint['digest'] != review['checkpoint_sha256']
                    or digest(payload['raw_text']) != review['raw_sha256']
                    or payload['physical_index'] != review['physical'] or payload['status'] != 'review_required'):
                raise ValueError('Pending review differs from its extracted checkpoint.')
    _check(cancelled)


def _references(requests, batches, *, cancelled=lambda: False):
    _check(cancelled)
    for identity, request in sorted(requests.items()):
        _check(cancelled)
        yield ('import-requests/' + identity + '.json', None, request['source'], request.get('expected_manifest'),
               request.get('asset_sha256'), profile_from_value(request['source_profile']) if request['version'] >= 2 else None)
    for identity, batch in sorted(batches.items()):
        _check(cancelled)
        for row in batch['rows']:
            _check(cancelled)
            if row['manifest'] is not None:
                yield 'import-batches/' + identity + '.json', row['row_id'], row['source'], row['manifest'], None, None
    _check(cancelled)


def _source_checkpoints(asset, original, jobs, journal, cancelled):
    """A TXT checkpoint is verifiable against original bytes without parsing."""
    _check(cancelled)
    segments = None
    for job in jobs.values():
        _check(cancelled)
        if job['asset'] != asset['sha256']:
            continue
        kind = json.loads(job['config'])['kind']
        if (asset['mime'], kind) not in (('text/plain', 'logical_segment'), ('application/pdf', 'physical_page')):
            raise ValueError('Pending journal MIME differs from the source format.')
        if kind == 'logical_segment':
            profile = profile_from_config(job['config'])
            if profile is not None:
                from .ingest.streamed_ingest import checked_checkpoint, MAX_RECORD_BYTES
                plan = inspect_source(original, profile, expected_digest=asset['sha256'],
                                    expected_size=asset['size_bytes'], cancelled=cancelled)
                if len(plan.fragments) != job['count']:
                    raise ValueError('Pending streamed source count differs from its journal.')
                for checkpoint in journal.execute('SELECT ordinal,CASE WHEN length(CAST(payload AS BLOB))<=? '
                        'THEN payload ELSE NULL END AS payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal',
                        (MAX_RECORD_BYTES, job['id'])):
                    _check(cancelled)
                    checked_checkpoint(checkpoint, job['asset'], plan.fragments[checkpoint['ordinal'] - 1],
                                       checkpoint['ordinal'])
                continue
            if segments is None:
                raw = _read(original, MAX_BYTES, cancelled=cancelled)
                _check(cancelled)
                if len(raw) != asset['size_bytes'] or sha256(raw).hexdigest() != asset['sha256']:
                    raise ValueError('Pending text source checksum mismatch.')
                segments = raw.decode('utf-8-sig').split('\f')
            if len(segments) != job['count'] or not any(item.strip() for item in segments):
                raise ValueError('Pending text source count differs from its journal.')
            for checkpoint in journal.execute('SELECT ordinal,payload FROM checkpoint WHERE job=? ORDER BY ordinal', (job['id'],)):
                _check(cancelled)
                payload = json.loads(checkpoint['payload'])
                if (payload['raw_text'] != segments[checkpoint['ordinal'] - 1]
                        or payload['provenance'] != {'asset_sha256': job['asset'], 'method': 'strict_utf8'}
                        or payload['status'] != 'candidate' or payload['blocks'] != [] or payload['warnings'] != []):
                    raise ValueError('Pending text checkpoint differs from the exact original bytes.')
    _check(cancelled)


@contextmanager
def _pending_guards(app, cancelled):
    """Borrow no lock: acquire the actual existing batch/request guards.

    The caller already owns the application writer. All acquisitions are
    nonblocking; a running import that owns its request lock causes a clear
    retry, not a root/request lock-order wait. New records are detected by the
    inventory recheck, while existing committed records cannot be replaced.
    """
    from filelock import FileLock, Timeout
    from .ingest.worker import request_lock
    root = local_path(app.root, exists=True)
    before = _inventory(root, cancelled=cancelled)
    batches = sorted(Path(name).stem for name in before if name.startswith('import-batches/'))
    requests = sorted({Path(name).stem for name in before if name.startswith('import-requests/')})
    with ExitStack() as stack:
        for identity in batches:
            _check(cancelled)
            path = root / 'import-batches' / (identity + '.lock')
            if optional_present(path):
                local_path(path, exists=True)
                regular(path)
            try:
                stack.enter_context(FileLock(path, mode=0o600).acquire(timeout=0))
            except Timeout as exc:
                raise ValueError('An import batch is running; pause it before a complete backup.') from exc
        for identity in requests:
            _check(cancelled)
            try:
                stack.enter_context(request_lock(root, identity))
            except ValueError as exc:
                raise ValueError('An import request is running; pause it before a complete backup.') from exc
        if _inventory(root, cancelled=cancelled) != before:
            raise ValueError('Pending import state changed before snapshot; retry with imports idle.')
        yield


def snapshot_pending(app, target, *, capacity_profile=None, cancelled=lambda: False, expected_roots=None):
    """Snapshot under the caller's root guard and the existing import guards."""
    _check(cancelled)
    with _pending_guards(app, cancelled):
        roots = pending_roots(app.root, cancelled=cancelled)
        if expected_roots is not None and roots != expected_roots:
            raise ValueError('Pending import roots changed before snapshot.')
        result = _snapshot_pending(app, target, capacity_profile=capacity_profile, cancelled=cancelled)
        if pending_roots(app.root, cancelled=cancelled) != roots:
            raise ValueError('Pending import roots changed during snapshot.')
        return result


def _snapshot_pending(app, target, *, capacity_profile=None, cancelled=lambda: False):
    """Create a self-contained component under the caller's root writer guard."""
    limits = capacity(capacity_profile)
    _check(cancelled)
    root = local_path(app.root, exists=True)
    target = local_path(target)
    before = _inventory(root, cancelled=cancelled)
    sidecar_bytes = 0
    for name, stamp in before.items():
        _check(cancelled)
        maximum = MAX_BATCH if name.startswith('import-batches/') else MAX_REVIEWS if '/reviews/' in name else MAX_REQUEST
        size = stamp[4]
        if not 0 < size <= maximum:
            raise ValueError('Pending import file exceeds its size budget.')
        sidecar_bytes += size
        if sidecar_bytes > limits['pending']:
            raise ValueError('Pending import backup exceeds its total byte budget.')
    target.mkdir(mode=0o700)
    catalog_path = target.parent / 'library.sqlite'
    if not catalog_path.exists():
        catalog_path = app.database
    journal = None
    files, assets, bindings, profiles = [], {}, [], {}
    with ExitStack() as journal_owner:
        with _pending_db(_catalog(catalog_path, limits=limits)) as catalog:
            jobs = {}
            journal_path = root / 'imports.sqlite'
            if optional_present(journal_path):
                _recover_live_journal(journal_path, cancelled, limits=limits)
                source_db, _ = _journal(journal_path, catalog, cancelled, limits=limits)
                with ExitStack() as owners:
                    owners.enter_context(_pending_db(source_db))
                    page_size = source_db.execute('PRAGMA page_size').fetchone()[0]
                    backup = owners.enter_context(_pending_db(sqlite3.connect(target / 'imports.sqlite')))
                    def progress(status, remaining, total):
                        _check(cancelled)
                        if total * page_size > limits['pending'] - sidecar_bytes:
                            raise ValueError('Pending import backup exceeds its total byte budget.')
                        if total * page_size > limits['journal']:
                            raise ValueError('Pending journal exceeds its backup budget.')
                    progress(sqlite3.SQLITE_OK, 0, source_db.execute('PRAGMA page_count').fetchone()[0])
                    source_db.backup(backup, pages=256, progress=progress)
                    # Online backup copies the source header's WAL flag. Make
                    # the independent snapshot self-contained before read-only
                    # validation, so it cannot create unlisted WAL/SHM files.
                    if backup.execute('PRAGMA journal_mode=DELETE').fetchone()[0] != 'delete':
                        raise ValueError('Pending journal snapshot is not self-contained.')
                journal, jobs = _journal(target / 'imports.sqlite', catalog, cancelled, limits=limits)
                journal_owner.enter_context(_pending_db(journal))
                entry = _entry(target / 'imports.sqlite', 'imports.sqlite', cancelled)
                if entry['size_bytes'] + sidecar_bytes > limits['pending']:
                    raise ValueError('Pending import backup exceeds its total byte budget.')
                files.append(entry)
            for name, stamp in sorted(before.items()):
                _check(cancelled)
                maximum = MAX_BATCH if name.startswith('import-batches/') else MAX_REVIEWS if '/reviews/' in name else MAX_REQUEST
                raw = _read(root / name, maximum, cancelled=cancelled)
                if _stamp(regular(root / name)) != stamp:
                    raise ValueError('Pending import state changed during backup; retry after pausing imports.')
                entry = _write(target / name, raw, cancelled=cancelled)
                entry['filename'] = name
                files.append(entry)
            requests, batches, reviews = _records(target, str(root), catalog, before, cancelled=cancelled,
                                                   expected_files={entry['filename']: entry for entry in files})
            _relations(requests, batches, reviews, jobs, journal, cancelled=cancelled)

            def retain(expected=None, known=None, source=None, profile=None):
                wanted = known or (expected['sha256'] if expected else None)
                if wanted in assets:
                    entry = assets[wanted]
                    if expected is not None and (entry['sha256'], entry['mime'], entry['size_bytes']) != (
                            expected['sha256'], expected['mime'], expected['size']):
                        raise ValueError('Pending source manifests disagree.')
                    if profile is not None:
                        if entry['mime'] != profile.mime or entry['size_bytes'] > profile.maximum_bytes:
                            raise ValueError('Pending streamed source exceeds its selected profile.')
                        _remember_profile(profiles, wanted, profile)
                    return wanted
                retained = None
                if wanted is not None:
                    candidates = [root / 'originals' / (wanted + suffix) for suffix in SUFFIXES.values()]
                    if any(optional_present(path) for path in candidates):
                        retained = (app.assets.resolve(wanted, profile=profile, cancelled=cancelled)
                                    if profile is not None else app.assets.resolve(wanted))
                try:
                    selected = local_path(retained or source, exists=True) if retained or source else None
                    incoming = (inspect_source(selected, profile, cancelled=cancelled) if profile is not None else
                                planned_snapshot(selected)) if selected is not None else None
                except FileNotFoundError as exc:
                    raise ValueError('Pending import source bytes are missing; restore the selected original before a complete backup.') from exc
                if incoming is None:
                    raise ValueError('Pending import retained source bytes are missing; a complete backup cannot be created.')
                if wanted is not None and incoming.digest != wanted or expected is not None and incoming.manifest() != expected:
                    raise ValueError('Pending import source changed after planning; original pinned bytes are required.')
                name = incoming.digest + SUFFIXES[incoming.mime]
                if sum(item['size_bytes'] for item in files) + incoming.size > limits['pending']:
                    raise ValueError('Pending import backup exceeds its total byte budget.')
                if profile is not None:
                    entry = dict(filename=name, size_bytes=incoming.size, sha256=incoming.digest)
                    _copy(selected, target / 'originals' / name, entry, cancelled)
                    _remember_profile(profiles, incoming.digest, profile)
                else:
                    entry = _write(target / 'originals' / name, incoming.data, cancelled=cancelled)
                entry['filename'] = name
                entry['mime'] = incoming.mime
                assets[incoming.digest] = entry
                files.append({key: value for key, value in dict(entry, filename='originals/' + name).items() if key != 'mime'})
                if sum(item['size_bytes'] for item in files) > limits['pending']:
                    raise ValueError('Pending import backup exceeds its total byte budget.')
                return incoming.digest

            for job in jobs.values():
                retain(known=job['asset'], profile=profile_from_config(job['config']))
            for name, row_id, source, expected, known, profile in _references(requests, batches, cancelled=cancelled):
                _check(cancelled)
                asset_hash = retain(expected, known, source, profile)
                bindings.append(dict(filename=name, row_id=row_id, source=source, asset_sha256=asset_hash))
            for asset in assets.values():
                _check(cancelled)
                _source_checkpoints(asset, target / 'originals' / asset['filename'], jobs, journal, cancelled)
        if _inventory(root, cancelled=cancelled) != before:
            raise ValueError('Pending import state changed during backup; retry after pausing imports.')
        # Windows creation time does not identify content changes, and a writer
        # can restore the last-write timestamp after a same-sized edit. Check
        # actual copied request/batch/review bytes before accepting the snapshot.
        for entry in files:
            if entry['filename'] in before and _entry(root / entry['filename'], entry['filename'], cancelled) != entry:
                raise ValueError('Pending import state changed during backup; retry after pausing imports.')
    result = dict(version=1, data_dir=str(root), files=sorted(files, key=lambda item: item['filename']),
                  assets=sorted(assets.values(), key=lambda item: item['filename']), sources=bindings)
    scan_pages = _scan_manifest(batches)
    if scan_pages:
        result.update(version=2, scan_pages=scan_pages)
    if profiles:
        result.update(version=3, scan_pages=scan_pages, source_profiles=_profile_manifest(profiles))
    if capacity_profile is not None:
        result.update(version=4, capacity_profile=capacity_profile, scan_pages=scan_pages,
                      source_profiles=_profile_manifest(profiles))
    validate_pending(result, cancelled=cancelled)
    sync_directory(target)
    return result


def _component_name(name):
    # Retained originals follow the canonical format registry, including the
    # accepted HTML/EML/XML/Office formats. Do not freeze an older four-format
    # subset here and make otherwise valid queued imports impossible to back up.
    suffixes = '|'.join(re.escape(value) for value in sorted(set(SUFFIXES.values())))
    return isinstance(name, str) and bool(re.fullmatch(
        r'imports\.sqlite|import-requests/(?:reviews/)?[0-9a-f]{32}\.json|'
        r'import-batches/[0-9a-f]{32}\.json|originals/[0-9a-f]{64}(?:' + suffixes + ')', name))


def _scan_manifest(batches):
    """Make omitted undiscovered inputs explicit; a cursor never copies a root."""
    return [dict(batch_id=identity, page=batch['scan']['page'],
                 has_continuation=batch['scan']['next_cursor'] is not None,
                 next_batch=batch['scan']['next_batch'],
                 unscanned_sources='external_not_included', restore_traversal='inactive')
            for identity, batch in sorted(batches.items()) if batch['version'] == 2]


def _remember_profile(profiles, asset, profile):
    previous = profiles.get(asset)
    if previous is None or profile.maximum_bytes > previous.maximum_bytes:
        profiles[asset] = profile


def _profile_manifest(profiles):
    return [dict(sha256=asset, profile=profile.to_dict()) for asset, profile in sorted(profiles.items())]


def _manifest_profiles(metadata, *, cancelled=lambda: False):
    _check(cancelled)
    rows = metadata.get('source_profiles', [])
    if not isinstance(rows, list) or len(rows) > MAX_FILES:
        raise ValueError('Invalid streamed pending-source profile inventory.')
    profiles = {}
    for row in rows:
        _check(cancelled)
        if (not isinstance(row, dict) or set(row) != {'sha256', 'profile'}
                or not _hash(row['sha256']) or row['sha256'] in profiles):
            raise ValueError('Invalid streamed pending-source profile entry.')
        profiles[row['sha256']] = profile_from_value(row['profile'])
    if _profile_manifest(profiles) != rows:
        raise ValueError('Streamed pending-source profiles are not canonical.')
    _check(cancelled)
    return profiles


def validate_pending(metadata, *, cancelled=lambda: False):
    """Validate enclosing manifest fields before touching component paths."""
    _check(cancelled)
    base_keys = {'version', 'data_dir', 'files', 'assets', 'sources'}
    if (not isinstance(metadata, dict)
            or type(metadata.get('version')) is not int or metadata['version'] not in (1, 2, 3, 4)
            or set(metadata) != (base_keys if metadata['version'] == 1 else base_keys | {'scan_pages'}
                                if metadata['version'] == 2 else base_keys | {'scan_pages', 'source_profiles'}
                                if metadata['version'] == 3 else base_keys | {'scan_pages', 'source_profiles', 'capacity_profile'})
            or any(not isinstance(metadata[key], list) for key in ('files', 'assets', 'sources'))
            or any(len(metadata[key]) > MAX_FILES for key in ('files', 'assets', 'sources'))):
        raise ValueError('Invalid pending import backup manifest.')
    _source(metadata['data_dir'])
    limits = pending_capacity(metadata)
    profiles = _manifest_profiles(metadata, cancelled=cancelled)
    if ((metadata['version'] != 4 and bool(profiles) != (metadata['version'] == 3))
            or any(is_large(profile) for profile in profiles.values()) and metadata['version'] != 4):
        raise ValueError('Streamed pending-source profiles require their versioned manifest.')
    if metadata['version'] >= 2:
        summaries = metadata['scan_pages']
        if (not isinstance(summaries, list) or len(summaries) > MAX_BATCHES
                or metadata['version'] == 2 and not summaries):
            raise ValueError('Invalid saved scan-page backup summary.')
        seen = set()
        for row in summaries:
            _check(cancelled)
            if (not isinstance(row, dict) or set(row) != {'batch_id', 'page', 'has_continuation',
                    'next_batch', 'unscanned_sources', 'restore_traversal'}
                    or not _id(row['batch_id']) or row['batch_id'] in seen
                    or type(row['page']) is not int or not 1 <= row['page'] <= MAX_BATCHES
                    or type(row['has_continuation']) is not bool
                    or row['next_batch'] is not None and (not _id(row['next_batch']) or not row['has_continuation'])
                    or row['unscanned_sources'] != 'external_not_included'
                    or row['restore_traversal'] != 'inactive'):
                raise ValueError('Invalid saved scan-page backup summary.')
            seen.add(row['batch_id'])
    files, total = {}, 0
    for item in metadata['files']:
        _check(cancelled)
        if (not isinstance(item, dict) or set(item) != {'filename', 'size_bytes', 'sha256'}
                or not _component_name(item['filename']) or item['filename'] in files
                or not _hash(item['sha256']) or type(item['size_bytes']) is not int or item['size_bytes'] <= 0):
            raise ValueError('Invalid pending import file manifest.')
        name = item['filename']
        profile = profiles.get(Path(name).stem) if name.startswith('originals/') else None
        limit = limits['journal'] if name == 'imports.sqlite' else (
            profile.maximum_bytes if profile is not None else MAX_BYTES) if name.startswith('originals/') else (
            MAX_BATCH if name.startswith('import-batches/') else MAX_REVIEWS if '/reviews/' in name else MAX_REQUEST)
        if item['size_bytes'] > limit:
            raise ValueError('Pending import file exceeds its byte budget.')
        files[name] = item
        total += item['size_bytes']
    if total > limits['pending']:
        raise ValueError('Pending import backup exceeds its total byte budget.')
    assets = {}
    for item in metadata['assets']:
        _check(cancelled)
        profile = (profiles.get(item.get('sha256')) if isinstance(item, dict)
                   and isinstance(item.get('sha256'), str) else None)
        if (not isinstance(item, dict) or set(item) != {'filename', 'size_bytes', 'sha256', 'mime'}
                or not _hash(item['sha256']) or not isinstance(item['mime'], str)
                or item['mime'] not in SUFFIXES
                or item['filename'] != item['sha256'] + SUFFIXES[item['mime']]
                or item['sha256'] in assets or type(item['size_bytes']) is not int
                or not 0 < item['size_bytes'] <= (profile.maximum_bytes if profile is not None else MAX_BYTES)
                or profile is not None and item['mime'] != profile.mime):
            raise ValueError('Invalid pending original manifest.')
        expected = dict(filename='originals/' + item['filename'], size_bytes=item['size_bytes'], sha256=item['sha256'])
        if files.get(expected['filename']) != expected:
            raise ValueError('Pending original is missing from its component manifest.')
        assets[item['sha256']] = item
    if not set(profiles) <= set(assets):
        raise ValueError('Streamed source profile has no retained pending original.')
    if {name for name in files if name.startswith('originals/')} != {'originals/' + item['filename'] for item in assets.values()}:
        raise ValueError('Unlisted pending original bytes.')
    bindings = set()
    for item in metadata['sources']:
        _check(cancelled)
        if (not isinstance(item, dict) or set(item) != {'filename', 'row_id', 'source', 'asset_sha256'}
                or not isinstance(item['filename'], str) or not _hash(item['asset_sha256'])
                or item['filename'] not in files or item['asset_sha256'] not in assets
                or not (re.fullmatch(r'import-requests/[0-9a-f]{32}\.json', item['filename']) and item['row_id'] is None
                        or re.fullmatch(r'import-batches/[0-9a-f]{32}\.json', item['filename']) and _id(item['row_id']))):
            raise ValueError('Invalid pending source binding.')
        identity = item['filename'], item['row_id']
        if identity in bindings:
            raise ValueError('Duplicate pending source binding.')
        bindings.add(identity)
        _source(item['source'])
    _check(cancelled)


def _component_file_stamp(path, before=None):
    """Bind the whole verified inventory to native write freshness on Windows."""
    before = regular(path) if before is None else before
    native = None
    if os.name == 'nt':
        from .native_file_metadata import stream_change_time
        with verified_reader(path, expected_identity=file_identity(before)) as stream:
            native = stream_change_time(stream)
    return _stamp(before), native


def _component_inventory(source, *, cancelled=lambda: False, restored_paths=None):
    names, pending, count = {}, [source], 0
    if restored_paths is not None:
        # A restored component is embedded in the full library. Traverse only
        # its three reserved roots, not unrelated catalog or sidecar files.
        pending = []
        allowed = ('imports.sqlite', 'import-requests', 'import-batches')
        present = set()
        for name in allowed:
            _check(cancelled)
            path = source / name
            if not optional_present(path):
                continue
            present.add(name)
            count += 1
            if name == 'imports.sqlite':
                names[name] = _component_file_stamp(path)
            else:
                regular(path, directory=True)
                pending.append(path)
        if present != set(restored_paths):
            raise ValueError('Restored pending import root inventory mismatch.')
    while pending:
        _check(cancelled)
        directory = pending.pop()
        with _close_stage_resource(os.scandir(directory), label='Pending component inventory') as children:
            for entry in children:
                _check(cancelled)
                count += 1
                if count > MAX_FILES + 4:
                    raise ValueError('Too many pending import backup files.')
                path = Path(entry.path)
                relative = path.relative_to(source).as_posix()
                if entry.is_dir(follow_symlinks=False):
                    regular(path, directory=True)
                    if relative not in ('originals', 'import-requests', 'import-requests/reviews', 'import-batches'):
                        raise ValueError('Unexpected directory in pending import backup.')
                    pending.append(path)
                else:
                    info = regular(path)
                    if not _component_name(relative):
                        raise ValueError('Unexpected file in pending import backup.')
                    names[relative] = _component_file_stamp(path, info)
    _check(cancelled)
    return names


@contextmanager
def _pending_journal_lease(root, inventory):
    """Keep the Windows journal immutable across final member admission.

    NTFS change timestamps can coincide for rapid writes. The existing
    verified_reader denies write/delete sharing while retaining one handle.
    Hold only the journal (not thousands of archived originals); other
    members retain their existing content and native timestamp checks.
    """
    if os.name == 'nt' and 'imports.sqlite' in inventory:
        path = root / 'imports.sqlite'
        with verified_reader(path, expected_identity=file_identity(regular(path))):
            yield
    else:
        yield


def _needs_final_pending_digest():
    """Windows file timestamps alone cannot establish final content identity."""
    return os.name == 'nt'


@contextmanager
def _admitted_published_pending(root, records, *, restored_paths=None, cancelled=lambda: False,
                                content_cancelled=None):
    """Retain the journal lease and settled inventory through an outer commit."""
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    actual = _component_inventory(root, cancelled=cancelled, restored_paths=restored_paths)
    if set(actual) != {item['filename'] for item in records}:
        raise ValueError('Published pending import inventory mismatch.')
    with _pending_journal_lease(root, actual):
        for item in records:
            _check(cancelled)
            if _entry(root / item['filename'], item['filename'], cancelled) != item:
                raise ValueError('Published pending import digest mismatch.')
        # A Stop callback can dispatch a writer. Settle the inventory only after
        # the last such callback, without invoking it between individual members.
        def settle():
            _check(content_cancelled)
            # NTFS change times can coincide even for different bytes. The
            # journal remains protected by its native lease; other members
            # need a final content check after the last external callback.
            # Stream one file at a time: do not retain thousands of handles.
            if _needs_final_pending_digest():
                for item in records:
                    name = item['filename']
                    if name != 'imports.sqlite' and _entry(root / name, name, content_cancelled) != item:
                        raise ValueError('Published pending import changed during verification.')
            if _component_inventory(root, restored_paths=restored_paths,
                                    cancelled=content_cancelled) != actual:
                raise ValueError('Published pending import changed during verification.')
            _check(content_cancelled)

        _check(cancelled)
        yield settle


def verify_published_pending(root, records, *, restored_paths=None, cancelled=lambda: False,
                             content_cancelled=None):
    """Check exact final pending bytes before the enclosing commit marker."""
    with _admitted_published_pending(root, records, restored_paths=restored_paths, cancelled=cancelled,
                                    content_cancelled=content_cancelled) as settle:
        settle()


def _validated_contents(source, catalog_path, metadata, *, journal_path, cancelled):
    """One relational/source validator for restore and read-only verification."""
    limits = pending_capacity(metadata)
    names = {entry['filename'] for entry in metadata['files']}
    journal = None
    with ExitStack() as journal_owner:
        with _pending_db(_catalog(catalog_path, limits=limits)) as catalog:
            jobs = {}
            if 'imports.sqlite' in names:
                journal, jobs = _journal(journal_path, catalog, cancelled, limits=limits)
                journal_owner.enter_context(_pending_db(journal))
            requests, batches, reviews = _records(source, metadata['data_dir'], catalog, names, cancelled=cancelled,
                                                   expected_files={entry['filename']: entry for entry in metadata['files']})
            _relations(requests, batches, reviews, jobs, journal, cancelled=cancelled)
            summaries = _scan_manifest(batches)
            if (metadata.get('scan_pages', []) != summaries
                    or metadata['version'] not in (3, 4) and bool(summaries) != (metadata['version'] == 2)):
                raise ValueError('Scan-page backup summary differs from its saved batches.')
            assets = {entry['sha256']: entry for entry in metadata['assets']}
            bindings = {(entry['filename'], entry['row_id']): entry for entry in metadata['sources']}
            expected_bindings, referenced = set(), {job['asset'] for job in jobs.values()}
            required_profiles = {}
            for job in jobs.values():
                profile = profile_from_config(job['config'])
                if profile is not None:
                    _remember_profile(required_profiles, job['asset'], profile)
            for name, row_id, old_source, expected, known, profile in _references(requests, batches, cancelled=cancelled):
                _check(cancelled)
                identity = name, row_id
                expected_bindings.add(identity)
                binding = bindings.get(identity)
                if binding is None or binding['source'] != old_source:
                    raise ValueError('Pending source binding differs from its original request.')
                asset = assets[binding['asset_sha256']]
                if profile is not None:
                    if asset['mime'] != profile.mime or asset['size_bytes'] > profile.maximum_bytes:
                        raise ValueError('Pending source exceeds its archived streamed profile.')
                    _remember_profile(required_profiles, asset['sha256'], profile)
                if (known is not None and asset['sha256'] != known or expected is not None and
                        (asset['sha256'], asset['mime'], asset['size_bytes']) !=
                        (expected['sha256'], expected['mime'], expected['size'])):
                    raise ValueError('Pending source binding would retarget an import.')
                referenced.add(asset['sha256'])
            if set(bindings) != expected_bindings or referenced != set(assets):
                raise ValueError('Pending backup contains missing or unreferenced original bytes.')
            if metadata.get('source_profiles', []) != _profile_manifest(required_profiles):
                raise ValueError('Streamed source profiles differ from their saved job/request authorities.')
            for asset in assets.values():
                _check(cancelled)
                path = source / 'originals' / asset['filename']
                profile = required_profiles.get(asset['sha256'])
                if profile is not None:
                    inspect_source(path, profile, expected_digest=asset['sha256'],
                                 expected_size=asset['size_bytes'], cancelled=cancelled)
                else:
                    raw = _read(path, MAX_BYTES, cancelled=cancelled)
                    if (classify(raw, Path(asset['filename']).suffix) != asset['mime']
                            or sha256(raw).hexdigest() != asset['sha256']):
                        raise ValueError('Pending original MIME or checksum mismatch.')
                _source_checkpoints(asset, path, jobs, journal, cancelled)
            return requests, batches, assets, bindings


def verify_pending(source, stage, metadata, *, cancelled=lambda: False):
    """Verify a component without copying its original assets or changing it.

    The caller supplies a private stage containing its verified library.sqlite.
    Only imports.sqlite is copied before SQLite sees it. Even a WAL-mode header
    must never cause SQLite to create journal files beside the source backup.
    Original bytes use their archived format/profile bounds. Only explicitly
    versioned streamed UTF-8 sources may exceed the legacy 64 MiB contract.
    """
    _check(cancelled)
    validate_pending(metadata, cancelled=cancelled)
    source = local_path(source, exists=True)
    regular(source, directory=True)
    stage = local_path(stage, exists=True)
    regular(stage, directory=True)
    before = _component_inventory(source, cancelled=cancelled)
    if set(before) != {entry['filename'] for entry in metadata['files']}:
        raise ValueError('Pending import backup has missing or unlisted files.')
    with _pending_journal_lease(source, before):
        verified = stage / '.pending-import-verify'
        verified.mkdir(mode=0o700)
        import shutil
        with _close_stage_resource(verified, label='Pending verification stage', close=shutil.rmtree):
            for entry in metadata['files']:
                _check(cancelled)
                name = entry['filename']
                if name == 'imports.sqlite':
                    _copy(source / name, verified / name, entry, cancelled)
                elif _entry(source / name, name, cancelled) != entry:
                    raise ValueError('Pending import backup checksum mismatch.')
            _validated_contents(source, stage / 'library.sqlite', metadata,
                                journal_path=verified / 'imports.sqlite', cancelled=cancelled)
            _check(cancelled)
            if _component_inventory(source) != before:
                raise ValueError('Pending import backup changed during verification.')

def restore_pending(source, stage, new_root, metadata, *, cancelled=lambda: False,
                    include_publication_files=False):
    """Restore into a private staging root; return extra assets and root paths.

    stage/library.sqlite is already the enclosing verified catalog. Source paths
    inside saved records are data, never opened. Only explicit locations rebind;
    status, job/checkpoint identity, review and publication evidence are retained.
    """
    _check(cancelled)
    validate_pending(metadata, cancelled=cancelled)
    source = local_path(source, exists=True)
    regular(source, directory=True)
    stage = local_path(stage, exists=True)
    regular(stage, directory=True)
    new_root = local_path(new_root)
    before = _component_inventory(source, cancelled=cancelled)
    if set(before) != {entry['filename'] for entry in metadata['files']}:
        raise ValueError('Pending import backup has missing or unlisted files.')
    with _pending_journal_lease(source, before):
        verified = stage / '.pending-import-restore'
        _check(cancelled)
        verified.mkdir(mode=0o700)
        for entry in metadata['files']:
            _copy(source / entry['filename'], verified / entry['filename'], entry, cancelled)
        requests, batches, assets, bindings = _validated_contents(
            verified, stage / 'library.sqlite', metadata,
            journal_path=verified / 'imports.sqlite', cancelled=cancelled)
        _check(cancelled)
        if _component_inventory(source) != before:
            raise ValueError('Pending import backup changed during restore.')

    publication_files = []
    for request_id, request in requests.items():
        _check(cancelled)
        binding = bindings['import-requests/' + request_id + '.json', None]
        request['data_dir'] = str(new_root)
        request['source'] = str(new_root / 'originals' / assets[binding['asset_sha256']]['filename'])
        # Process ownership is bound to the original launch and absolute roots.
        # A restored request must obtain a fresh attempt before it can run.
        request.pop('attempt', None)
        request.pop('publication_candidate', None)
        request.pop('publication_watermark', None)
        _check(cancelled)
        name = 'import-requests/' + request_id + '.json'
        receipt = _write(stage / name, (canonical(request) + '\n').encode('utf-8'), cancelled=cancelled)
        publication_files.append(dict(receipt, filename=name))
    for batch_id, batch in batches.items():
        _check(cancelled)
        batch['data_dir'] = str(new_root)
        if batch['version'] == 2:
            # Saved source locations/cursors are history, never permission to
            # traverse external roots on a different machine or library root.
            batch['scan']['resumable'] = False
        rebased = {}
        for row in batch['rows']:
            _check(cancelled)
            if row['manifest'] is None:
                continue
            binding = bindings['import-batches/' + batch_id + '.json', row['row_id']]
            replacement = str(new_root / 'originals' / assets[binding['asset_sha256']]['filename'])
            rebased[row['source']] = replacement
            row['source'] = replacement
        for row in batch['rows']:
            _check(cancelled)
            if row['duplicate_of'] in rebased:
                row['duplicate_of'] = rebased[row['duplicate_of']]
        _check(cancelled)
        name = 'import-batches/' + batch_id + '.json'
        receipt = _write(stage / name, (canonical(batch) + '\n').encode('utf-8'), cancelled=cancelled)
        publication_files.append(dict(receipt, filename=name))
    by_name = {entry['filename']: entry for entry in metadata['files']}
    for name in sorted(before):
        if name == 'imports.sqlite' or name.startswith('import-requests/reviews/'):
            _copy(verified / name, stage / name, by_name[name], cancelled)
            publication_files.append(by_name[name])
    _check(cancelled)
    (stage / 'originals').mkdir(mode=0o700, exist_ok=True)
    added = []
    for asset in metadata['assets']:
        _check(cancelled)
        target = stage / 'originals' / asset['filename']
        if optional_present(target):
            actual = _entry(target, asset['filename'], cancelled)
            if (actual['size_bytes'], actual['sha256']) != (asset['size_bytes'], asset['sha256']):
                raise ValueError('Pending original conflicts with a catalog original.')
        else:
            _copy(verified / 'originals' / asset['filename'], target, asset, cancelled)
            added.append(dict(asset))
    _check(cancelled)
    import shutil
    shutil.rmtree(verified)
    _check(cancelled)
    sync_directory(stage)
    _check(cancelled)
    report = {'assets': added, 'paths': [name for name in ('imports.sqlite', 'import-requests', 'import-batches')
                                        if (stage / name).exists()]}
    if include_publication_files:
        report['publication_files'] = publication_files
    return report
