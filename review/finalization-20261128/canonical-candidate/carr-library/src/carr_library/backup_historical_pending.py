"""Read-only retention of released pending-import evidence.

This decoder never restores active requests, resumes a journal or grants an OCR
review. The enclosing original manifest supplies all names, sizes and hashes.
Only explicit current-owner adoption may prepare a separate current request.
"""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sqlite3
from tempfile import TemporaryDirectory
import time

from .audio.jobs import file_identity, regular_file, verified_reader
from .backup_files import local_path, regular, sync_directory
from .backup_legacy_state import _inventory, validate_state
from .ingest.pipeline import canonical, digest
from .ingest.retained_assets import SUFFIXES
from .ingest.historical_identity import HistoricalImportBudget, record_budget, source_limit as import_source_limit
from .ingest.historical_scan import (
    batch_shape, validate_scan_metadata, validate_scan_relations, reference as scan_reference,
)
from .ingest.historical_text import HistoricalTextProfile
from .ingest.streamed_text import _decoded, _original_fragments

MAX_JOURNAL = 512 * 1024**2
MAX_FILES = 25_000
MAX_TOTAL = 8 * 1024**3
MAX_JOBS = 10_000
MAX_CHECKPOINTS = 100_000
MAX_PAYLOAD = 16 * 1024**2
MAX_METADATA = 128 * 1024**2
MAX_REQUEST = 64_000
MAX_REVIEWS = 1_000_000
MAX_BATCH = 16 * 1024**2
MAX_BATCHES = 1_000
MAX_ROWS = 10_000
FIELDS = {'title', 'authors', 'language', 'edition', 'volume', 'collections', 'work_id', 'edition_id'}
STATES = ('queued', 'running', 'complete', 'duplicate', 'rejected', 'failed', 'quarantined', 'excluded')
_BATCH_KEYS = {'version', 'batch_id', 'data_dir', 'workspace', 'created', 'updated',
               'state', 'collections', 'recursive', 'config', 'rows', 'counts', 'total'}
_ROW_KEYS = {'row_id', 'work_id', 'edition_id', 'request_id', 'source', 'file', 'title',
             'state', 'message', 'manifest', 'duplicate_of', 'result'}
_ID = re.compile(r'[0-9a-f]{32}\Z')
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_REQUEST_REQUIRED = {'version', 'request_id', 'data_dir', 'workspace', 'source',
                     'metadata', 'config', 'state'}
_REQUEST_OPTIONAL = {'asset_sha256', 'job', 'expected_manifest', 'result',
                     'attempt', 'publication_candidate', 'publication_watermark'}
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

def source_limit(mime):
    return 4 * 1024**3 if mime in ('text/plain', 'application/pdf') else 64 * 1024**2


def _manifest(value):
    if (not isinstance(value, dict) or set(value) != {'sha256', 'mime', 'size'}
            or not _hash(value['sha256']) or value['mime'] not in SUFFIXES
            or type(value['size']) is not int or not 0 < value['size'] <= source_limit(value['mime'])):
        raise ValueError('Invalid pending source manifest.')
    return value

def _config(value):
    from .extract.page_ocr import config_from_dict
    try:
        config_from_dict(value)
    except (TypeError, KeyError, ValueError) as exc:
        raise ValueError('Invalid pending extraction configuration.') from exc
    if any(type(value[key]) is not int for key in ('dpi', 'timeout', 'max_pixels')):
        raise ValueError('Invalid pending extraction resource limits.')

def _workspace(db, workspace):
    if not _text(workspace, 200) or db is not None and db.execute('SELECT 1 FROM workspace_meta WHERE workspace=?', (workspace,)).fetchone() is None:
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
    if db is None:
        return
    for collection in value['collections']:
        if db.execute('SELECT 1 FROM catalog_collection WHERE workspace=? AND id=?', (workspace, collection)).fetchone() is None:
            raise ValueError('Pending import collection belongs to another workspace.')
    edition = db.execute('SELECT work,asset FROM catalog_edition WHERE workspace=? AND id=?',
                         (workspace, value['edition_id'])).fetchone()
    if edition is not None and edition['work'] != value['work_id']:
        raise ValueError('Pending edition/work identity differs from the catalog.')

def _result(value, workspace, edition, db, *, complete=False, asset=None):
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
        if db is not None and db.execute('SELECT 1 FROM revision JOIN sealed ON sealed.revision=revision.id '
                      'WHERE revision.id=? AND workspace=? AND edition=? AND asset=?',
                      (revision, workspace, edition, asset)).fetchone() is None:
            raise ValueError('Import completion has no matching sealed source publication.')

def _request(record, request_id, data_dir, db):
    if (not isinstance(record, dict) or not _REQUEST_REQUIRED <= set(record)
            or set(record) - _REQUEST_REQUIRED - _REQUEST_OPTIONAL - {'import_budget'}
            or type(record['version']) is not int or record['version'] not in (1, 2)
            or record['request_id'] != request_id or not _id(request_id)
            or record['data_dir'] != data_dir or record['state'] not in _REQUEST_STATES):
        raise ValueError('Invalid pending request schema or data-directory binding.')
    import_budget = record_budget(record)
    _source(record['source'])
    _workspace(db, record['workspace'])
    _metadata(record['metadata'], db, record['workspace'])
    _config(record['config'])
    if 'expected_manifest' in record:
        expected = _manifest(record['expected_manifest'])
        if expected['size'] > import_source_limit(expected['mime'], import_budget):
            raise ValueError('Pending source exceeds its exact reviewed import budget.')
    # Earlier requests may retain this scalar. It is accepted only for backup
    # compatibility; import completion is authorized solely by the DB receipt.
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
        manifest = _manifest(candidate['manifest'])
        if manifest['size'] > import_source_limit(manifest['mime'], import_budget):
            raise ValueError('Pending candidate exceeds its reviewed import budget.')
        if (manifest['sha256'] != record.get('asset_sha256')
                or (record.get('expected_manifest') is not None
                    and manifest != record['expected_manifest'])
                or (record.get('job') is not None and candidate['revision'] != record['job'])):
            raise ValueError('Pending publication candidate has a foreign source or journal identity.')
    _result(record.get('result'), record['workspace'], record['metadata']['edition_id'], db,
            complete=record['state'] == 'complete', asset=record.get('asset_sha256'))

def _batch(record, batch_id, data_dir, db):
    if (not batch_shape(record, _BATCH_KEYS)
            or record['batch_id'] != batch_id or not _id(batch_id) or record['data_dir'] != data_dir
            or record['state'] not in ('queued', 'running', 'paused', 'attention', 'complete')
            or type(record['recursive']) is not bool
            or not _text(record['created'], 64) or not _text(record['updated'], 64)
            or not isinstance(record['rows'], list) or len(record['rows']) > MAX_ROWS
            or not isinstance(record['collections'], list) or len(record['collections']) > 128
            or any(not _text(item, 200) for item in record['collections'])
            or len(set(record['collections'])) != len(record['collections'])):
        raise ValueError('Invalid pending batch schema or data-directory binding.')
    import_budget = HistoricalImportBudget.from_dict(record['import_budget']) if record['version'] == 3 else None
    _workspace(db, record['workspace'])
    _config(record['config'])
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
            expected = _manifest(row['manifest'])
            if expected['size'] > import_source_limit(expected['mime'], import_budget):
                raise ValueError('Pending source exceeds the saved page resource budget.')
            if row['source'] in sources and sources[row['source']] != row['manifest']:
                raise ValueError('Conflicting pending source location in one batch.')
            sources[row['source']] = row['manifest']
        _metadata(dict(title=row['title'], authors=[], language=None, edition=None, volume=None,
                       collections=record['collections'], work_id=row['work_id'], edition_id=row['edition_id']),
                  db, record['workspace'])
        _result(row['result'], record['workspace'], row['edition_id'], db,
                complete=row['state'] == 'complete',
                asset=row['manifest']['sha256'] if row['manifest'] is not None else None)
    for row in record['rows']:
        duplicate = row['duplicate_of']
        if duplicate is None:
            continue
        if not _text(duplicate) or row['manifest'] is None:
            raise ValueError('Invalid pending duplicate binding.')
        if duplicate.startswith('existing:'):
            if duplicate != 'existing:' + row['manifest']['sha256'] or db is not None and db.execute(
                    'SELECT 1 FROM catalog_edition WHERE workspace=? AND asset=?',
                    (record['workspace'], row['manifest']['sha256'])).fetchone() is None:
                raise ValueError('Pending duplicate belongs to another workspace.')
        elif record['version'] in (2, 3) and scan_reference(duplicate) is not None:
            pass  # The exact earlier page/row/scope is checked in _relations.
        elif sources.get(duplicate) != row['manifest']:
            raise ValueError('Pending duplicate no longer identifies its planned source.')
    counts = dict.fromkeys(STATES, 0)
    counts.update(Counter(row['state'] for row in record['rows']))
    if (type(record['total']) is not int or record['total'] != len(record['rows'])
            or record['counts'] != counts or any(type(v) is not int for v in record['counts'].values())):
        raise ValueError('Pending batch summary differs from its rows.')
    validate_scan_metadata(record)

def _journal_schema(db):
    def signature(connection):
        return [(row[0], row[1], row[2], ' '.join(row[3].split()) if row[3] else None)
                for row in connection.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
    with closing(sqlite3.connect(':memory:')) as expected:
        expected.executescript(_SCHEMA)
        if signature(db) != signature(expected) or db.execute('PRAGMA user_version').fetchone()[0] != 0:
            raise ValueError('Pending import journal has an unsupported schema.')
    if db.execute('PRAGMA quick_check').fetchall() != [('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Pending import journal integrity failed.')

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


def _relations(requests, batches, reviews, jobs, journal, *, cancelled=lambda: False):
    _check(cancelled)
    validate_scan_relations(batches)
    _check(cancelled)
    for request in requests.values():
        _check(cancelled)
        if 'job' in request:
            job = jobs.get(request['job'])
            if job is None or (job['workspace'], job['edition'], job['asset']) != (
                    request['workspace'], request['metadata']['edition_id'], request.get('asset_sha256')):
                raise ValueError('Pending request has a foreign journal job.')
            if request['version'] == 2 and job['count'] > HistoricalImportBudget.from_dict(request['import_budget']).segments:
                raise ValueError('Pending job exceeds its frozen source segment allowance.')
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
            expected['import_budget'] = batch.get('import_budget')
            if any(request.get(key) != value for key, value in expected.items()):
                raise ValueError('Pending request differs from its batch identity.')
    review_fields = {'request_id', 'workspace', 'job', 'edition', 'asset_sha256', 'physical',
                     'raw_sha256', 'checkpoint_sha256', 'renderer', 'render_sha256', 'reviewer'}
    for request_id, records in reviews.items():
        _check(cancelled)
        request = requests.get(request_id)
        if not isinstance(records, dict) or len(records) > 2**31 - 1 or request is None or journal is None:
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
        yield 'import-requests/' + identity + '.json', None, request['source'], request.get('expected_manifest'), request.get('asset_sha256')
    for identity, batch in sorted(batches.items()):
        _check(cancelled)
        for row in batch['rows']:
            _check(cancelled)
            if row['manifest'] is not None:
                yield 'import-batches/' + identity + '.json', row['row_id'], row['source'], row['manifest'], None
    _check(cancelled)

def _component_name(name):
    suffixes = '|'.join(re.escape(suffix) for suffix in sorted(set(SUFFIXES.values())))
    return isinstance(name, str) and bool(re.fullmatch(
        r'imports\.sqlite|import-requests/(?:reviews/)?[0-9a-f]{32}\.json|'
        r'import-batches/[0-9a-f]{32}\.json|originals/[0-9a-f]{64}(?:' + suffixes + ')', name))

def validate_pending(metadata, *, cancelled=lambda: False):
    """Validate enclosing manifest fields before touching component paths."""
    _check(cancelled)
    if (not isinstance(metadata, dict) or set(metadata) != {'version', 'data_dir', 'files', 'assets', 'sources'}
            or type(metadata['version']) is not int or metadata['version'] != 1
            or any(not isinstance(metadata[key], list) for key in ('files', 'assets', 'sources'))
            or any(len(metadata[key]) > MAX_FILES for key in ('files', 'assets', 'sources'))):
        raise ValueError('Invalid pending import backup manifest.')
    _source(metadata['data_dir'])
    files, total = {}, 0
    for item in metadata['files']:
        _check(cancelled)
        if (not isinstance(item, dict) or set(item) != {'filename', 'size_bytes', 'sha256'}
                or not _component_name(item['filename']) or item['filename'] in files
                or not _hash(item['sha256']) or type(item['size_bytes']) is not int or item['size_bytes'] <= 0):
            raise ValueError('Invalid pending import file manifest.')
        name = item['filename']
        original_mime = next((mime for mime, suffix in SUFFIXES.items() if name.endswith(suffix)), None)
        limit = MAX_JOURNAL if name == 'imports.sqlite' else source_limit(original_mime) if name.startswith('originals/') else (
            MAX_BATCH if name.startswith('import-batches/') else MAX_REVIEWS if '/reviews/' in name else MAX_REQUEST)
        if item['size_bytes'] > limit:
            raise ValueError('Pending import file exceeds its byte budget.')
        files[name] = item
        total += item['size_bytes']
    if total > MAX_TOTAL:
        raise ValueError('Pending import backup exceeds its total byte budget.')
    assets = {}
    for item in metadata['assets']:
        _check(cancelled)
        if (not isinstance(item, dict) or set(item) != {'filename', 'size_bytes', 'sha256', 'mime'}
                or not _hash(item['sha256']) or not isinstance(item['mime'], str)
                or item['mime'] not in SUFFIXES
                or item['filename'] != item['sha256'] + SUFFIXES[item['mime']]
                or item['sha256'] in assets or type(item['size_bytes']) is not int or not 0 < item['size_bytes'] <= source_limit(item['mime'])):
            raise ValueError('Invalid pending original manifest.')
        expected = dict(filename='originals/' + item['filename'], size_bytes=item['size_bytes'], sha256=item['sha256'])
        if files.get(expected['filename']) != expected:
            raise ValueError('Pending original is missing from its component manifest.')
        assets[item['sha256']] = item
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


def _reserve_metadata(memory, size, records):
    memory[0] += size
    memory[1] += records
    if memory[0] > MAX_METADATA or memory[1] > MAX_FILES + MAX_JOBS:
        raise ValueError('Historical import metadata exceeds its finite memory allowance.')


def _journal(path, catalog, cancelled, *, memory):
    """Read-only validation; never CREATE tables in an imported database."""
    path = local_path(path, exists=True)
    if not 0 < regular(path).st_size <= MAX_JOURNAL:
        raise ValueError('Pending import journal exceeds its byte budget.')
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
    # Bound one actual SQLite record before it can be materialized as Python
    # strings. The fixed checkpoint decoder limit remains independent of the
    # selected whole-journal allowance; row header/key overhead is finite.
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_PAYLOAD + 1024*1024)
    deadline = time.monotonic() + 600
    db.set_progress_handler(lambda: int(cancelled() or time.monotonic() > deadline), 10_000)
    try:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        _journal_schema(db)
        if (db.execute('SELECT count(*) FROM job').fetchone()[0] > MAX_JOBS
                or db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] > MAX_CHECKPOINTS):
            raise ValueError('Pending import journal exceeds its row budget.')
        if db.execute('SELECT 1 FROM job WHERE length(CAST(config AS BLOB)) > ? '
                'OR length(CAST(error AS BLOB)) > ? LIMIT 1',
                (4*128_000, 4*4000)).fetchone() is not None:
            raise ValueError('Pending job text exceeds its fixed record allowance.')
        if db.execute('SELECT 1 FROM checkpoint WHERE length(CAST(payload AS BLOB)) > ? LIMIT 1',
                (MAX_PAYLOAD,)).fetchone() is not None:
            raise ValueError('Pending checkpoint exceeds its fixed payload allowance.')
        db.row_factory = sqlite3.Row
        jobs = {}
        for item in db.execute('SELECT * FROM job ORDER BY id'):
            _check(cancelled)
            row = dict(item)
            _reserve_metadata(memory, sum(len(value.encode('utf-8')) for value in row.values()
                if isinstance(value, str)), 1)
            if (not _hash(row['id']) or not _hash(row['asset']) or not _text(row['edition'], 200)
                    or not _text(row['config'], 128_000) or type(row['count']) is not int
                    or not 1 <= row['count'] <= 2**31 - 1 or row['state'] not in _JOB_STATES
                    or (row['error'] is not None and not _text(row['error'], 4000, empty=True))):
                raise ValueError('Invalid pending journal job.')
            _workspace(catalog, row['workspace'])
            settings = _decode(row['config'].encode('utf-8'), newline=False)
            if not isinstance(settings, dict) or settings.get('kind') not in ('logical_segment', 'physical_page'):
                raise ValueError('Invalid pending journal extraction identity.')
            if settings['kind'] == 'logical_segment':
                if settings != {'adapter': 'strict-utf8-v1', 'kind': 'logical_segment'}:
                    raise ValueError('Unsupported pending text extraction identity.')
            else:
                if settings.get('adapter') == 'raster_ocr-v1':
                    required = {'adapter', 'kind', 'config', 'format', 'pillow',
                                'normalization', 'frame_inventory_sha256'}
                    if (set(settings) not in (required, required | {'runtime_identity'})
                            or settings.get('format') not in ('JPEG', 'PNG', 'TIFF')
                            or not _text(settings.get('pillow'), 128)
                            or settings.get('normalization') != 'pillow-exif-rgb-white-v1'
                            or not _hash(settings.get('frame_inventory_sha256'))):
                        raise ValueError('Unsupported pending raster extraction identity.')
                else:
                    required = {'adapter', 'kind', 'config', 'pypdf', 'pdfium'}
                    if (set(settings) not in (required, required | {'runtime_identity'})
                            or settings['adapter'] != 'page_ocr-v1'
                            or not _text(settings['pypdf'], 128) or not _text(settings['pdfium'], 128)):
                        raise ValueError('Unsupported pending PDF extraction identity.')
                _config(settings['config'])
                if 'runtime_identity' in settings and not isinstance(settings['runtime_identity'], dict):
                    raise ValueError('Invalid pending physical-page runtime identity.')
            if row['id'] != digest(canonical([row['workspace'], row['edition'], row['asset'], row['config']])):
                raise ValueError('Pending journal job identity mismatch.')
            if row['expected_active'] is not None and (not _hash(row['expected_active']) or catalog is not None and catalog.execute(
                    'SELECT 1 FROM revision WHERE id=? AND workspace=? AND edition=?',
                    (row['expected_active'], row['workspace'], row['edition'])).fetchone() is None):
                raise ValueError('Pending job expected revision has a foreign identity.')
            publication = (catalog.execute('SELECT * FROM revision WHERE id=?', (row['id'],)).fetchone()
                           if catalog is not None else None)
            if publication is not None and (publication['workspace'], publication['edition'], publication['asset'], publication['config']) != (
                    row['workspace'], row['edition'], row['asset'], row['config']):
                raise ValueError('Pending job differs from its published identity.')
            completed = 0
            for completed, checkpoint in enumerate(db.execute('SELECT * FROM checkpoint WHERE job=? ORDER BY ordinal', (row['id'],)), 1):
                _check(cancelled)
                _checkpoint(checkpoint, row, completed, settings['kind'])
                if publication is not None:
                    payload = _decode(checkpoint['payload'].encode('utf-8'), newline=False)
                    stored = catalog.execute('SELECT * FROM page WHERE revision=? AND ordinal=?', (row['id'], completed)).fetchone()
                    if stored is None or (stored['raw'], stored['digest'], stored['physical'], stored['printed'], stored['verified']) != (
                            payload['raw_text'], digest(payload['raw_text']), payload['physical_index'], None, 0):
                        raise ValueError('Pending checkpoint differs from the immutable published page.')
            if completed > row['count']:
                raise ValueError('Pending checkpoint count exceeds the planned source.')
            if catalog is not None and row['state'] in ('complete', 'superseded') and publication is None:
                raise ValueError('Completed import journal has no publication.')
            if publication is not None and (completed != row['count'] or catalog.execute(
                    'SELECT 1 FROM sealed WHERE revision=?', (row['id'],)).fetchone() is None
                    or catalog.execute('SELECT count(*) FROM page WHERE revision=?', (row['id'],)).fetchone()[0] != completed):
                raise ValueError('Published pending import has incomplete checkpoints.')
            jobs[row['id']] = row
        return db, jobs
    except BaseException:
        db.close()
        raise


def _key(name):
    return sha256(name.encode('utf-8')).hexdigest()


def payload_entries(metadata):
    validate_pending(metadata)
    return [dict(row, filename=_key(row['filename'])) for row in metadata['files']]


def _read_file(path, entry, cancelled, *, target=None, capture=False):
    """One held, nonblocking original descriptor; no callback after its proof."""
    before = regular_file(path)
    identity = file_identity(before)
    if before.st_nlink != 1 or before.st_size != entry['size_bytes']:
        raise ValueError('Historical pending file size or ownership changed.')
    hashed, count, result = sha256(), 0, bytearray()
    from contextlib import nullcontext
    with verified_reader(path, expected_identity=identity) as incoming:
        with (target.open('xb') if target is not None else nullcontext()) as output:
            while block := incoming.read(min(1024 * 1024, entry['size_bytes'] + 1 - count)):
                _check(cancelled)
                count += len(block)
                if count > entry['size_bytes']:
                    raise ValueError('Historical pending file grew during verification.')
                hashed.update(block)
                if capture:
                    result.extend(block)
                if output is not None:
                    output.write(block)
            _check(cancelled)
            if count != entry['size_bytes'] or hashed.hexdigest() != entry['sha256']:
                raise ValueError('Historical pending file checksum mismatch.')
            if output is not None:
                output.flush()
                os.fsync(output.fileno())
    return bytes(result), identity


def _text_checkpoints(path, asset, jobs, journal, cancelled):
    """Compare every retained strict-UTF-8 field and empty ordinal in one pass."""
    selected = [job for job in jobs.values() if job['asset'] == asset['sha256']]
    for job in selected:
        settings = json.loads(job['config'])
        if asset['mime'] == 'text/plain':
            if settings != {'adapter': 'strict-utf8-v1', 'kind': 'logical_segment'}:
                raise ValueError('Historical TXT journal extraction identity changed.')
        elif settings['kind'] != 'physical_page':
            raise ValueError('Historical original MIME differs from its journal.')
    if asset['mime'] != 'text/plain' or not selected:
        return
    profile = HistoricalTextProfile(asset['size_bytes'])
    before = regular_file(path)
    hashed, count, nonempty = sha256(), 0, False
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        for fragment in _original_fragments(_decoded(stream, profile, hashed, cancelled), profile, cancelled):
            count += 1
            nonempty = nonempty or bool(fragment.text.strip())
            for job in selected:
                _check(cancelled)
                if count > job['count']:
                    raise ValueError('Historical original has more fields than its saved journal.')
                row = journal.execute('SELECT payload FROM checkpoint WHERE job=? AND ordinal=?',
                                      (job['id'], count)).fetchone()
                if row is None:
                    continue
                payload = json.loads(row[0])
                if (payload['raw_text'] != fragment.text
                        or payload['provenance'] != {'asset_sha256': job['asset'], 'method': 'strict_utf8'}
                        or payload['status'] != 'candidate' or payload['blocks'] != [] or payload['warnings'] != []):
                    raise ValueError('Historical checkpoint differs from its complete original.')
        _check(cancelled)
        if (stream.tell() != asset['size_bytes'] or hashed.hexdigest() != asset['sha256']
                or not nonempty or any(job['count'] != count for job in selected)):
            raise ValueError('Historical original count or checksum differs from its journal.')


@dataclass(frozen=True)
class PendingEvidence:
    requests: dict
    batches: dict
    jobs: dict
    checkpoints: dict
    assets: dict
    bindings: dict
    identities: dict
    root_identity: tuple


def recheck_component(source, metadata, evidence):
    """Callback-free final byte proof followed by the original identity sweep."""
    source = local_path(source, exists=True)
    info = regular(source, directory=True)
    if (info.st_dev, info.st_ino) != evidence.root_identity:
        raise ValueError('Historical pending root changed after verification.')
    entries = payload_entries(metadata)
    started = time.monotonic()
    def bounded():
        if time.monotonic() - started >= 600:
            raise TimeoutError('Historical pending evidence exceeded its verification deadline.')
        return False
    _inventory(source, entries, bounded)
    for entry in entries:
        path = local_path(source / entry['filename'], root=source, exists=True)
        expected = evidence.identities[entry['filename']]
        if file_identity(regular_file(path)) != expected:
            raise ValueError('Historical pending evidence changed after review.')
        try:
            _, identity = _read_file(path, entry, bounded)
        except (ValueError, RuntimeError) as exc:
            raise ValueError('Historical pending evidence changed after review.') from exc
        if identity != expected:
            raise ValueError('Historical pending evidence changed after review.')
    _inventory(source, entries, bounded)
    for name, identity in evidence.identities.items():
        if file_identity(regular_file(local_path(source / name, root=source, exists=True))) != identity:
            raise ValueError('Historical pending evidence changed after review.')
    info = regular(local_path(source, exists=True), directory=True)
    if (info.st_dev, info.st_ino) != evidence.root_identity:
        raise ValueError('Historical pending root changed after verification.')


def verify_component(source, metadata, *, stored=False, target=None, catalog=None,
                     cancelled=lambda: False):
    """Validate preserved evidence without writing to any active import owner.

    target, when supplied, is a newly created private historical payload directory.
    Its hashed names cannot be interpreted as current requests or original paths.
    The old catalog is optional only when checking already-retained inert history;
    an original backup's restore supplies its independently verified catalog.
    """
    validate_pending(metadata, cancelled=cancelled)
    source = local_path(source, exists=True)
    root_before = regular(source, directory=True)
    root_identity = (root_before.st_dev, root_before.st_ino)
    started = time.monotonic()
    def stopped():
        if cancelled():
            return True
        if time.monotonic() - started >= 600:
            raise TimeoutError('Historical pending evidence exceeded its verification deadline.')
        return False
    original_entries = metadata['files']
    entries = payload_entries(metadata) if stored else original_entries
    expected = _inventory(source, entries, stopped)
    if target is not None:
        target = local_path(target)
        target.mkdir(mode=0o700)
    identities, raw_records, memory = {}, {}, [0, 0]
    with TemporaryDirectory(prefix='carr-historical-pending-') as scratch:
        journal_path = Path(scratch) / 'imports.sqlite'
        for original, entry in zip(original_entries, entries):
            _check(stopped)
            name = original['filename']
            path = local_path(source / entry['filename'], root=source, exists=True)
            capture = name.startswith(('import-requests/', 'import-batches/'))
            if capture:
                _reserve_metadata(memory, entry['size_bytes'], 1)
            destination = target / _key(name) if target is not None else None
            if name == 'imports.sqlite' and destination is None:
                destination = journal_path
            raw, identity = _read_file(path, entry, stopped, target=destination, capture=capture)
            identities[entry['filename']] = identity
            if capture:
                raw_records[name] = raw
            if name == 'imports.sqlite' and target is not None:
                # The copied, authenticated archive journal is still private here.
                journal_path = target / _key(name)
        _check(stopped)
        if _inventory(source, entries, stopped) != expected:
            raise ValueError('Historical pending inventory changed during verification.')
        journal, jobs = None, {}
        try:
            if any(row['filename'] == 'imports.sqlite' for row in original_entries):
                journal, jobs = _journal(journal_path, catalog, stopped, memory=memory)
            requests, batches, reviews = {}, {}, {}
            for name, raw in raw_records.items():
                _check(stopped)
                value = _decode(raw)
                identity = PurePosixPath(name).stem
                if name.startswith('import-batches/'):
                    _batch(value, identity, metadata['data_dir'], catalog)
                    batches[identity] = value
                elif name.startswith('import-requests/reviews/'):
                    reviews[identity] = value
                else:
                    _request(value, identity, metadata['data_dir'], catalog)
                    requests[identity] = value
            if len(batches) > MAX_BATCHES:
                raise ValueError('Too many historical import batches.')
            _relations(requests, batches, reviews, jobs, journal, cancelled=stopped)
            assets = {entry['sha256']: entry for entry in metadata['assets']}
            bindings = {(entry['filename'], entry['row_id']): entry for entry in metadata['sources']}
            expected_bindings, referenced = set(), {job['asset'] for job in jobs.values()}
            for name, row_id, old_source, manifest, known in _references(requests, batches, cancelled=stopped):
                identity = name, row_id
                expected_bindings.add(identity)
                binding = bindings.get(identity)
                if binding is None or binding['source'] != old_source:
                    raise ValueError('Historical source binding differs from its saved request.')
                asset = assets[binding['asset_sha256']]
                if (known is not None and asset['sha256'] != known or manifest is not None and
                        (asset['sha256'], asset['mime'], asset['size_bytes']) !=
                        (manifest['sha256'], manifest['mime'], manifest['size'])):
                    raise ValueError('Historical source binding would retarget an import.')
                policy_record = requests[PurePosixPath(name).stem] if row_id is None else batches[PurePosixPath(name).stem]
                old_budget = (record_budget(policy_record) if row_id is None else
                              HistoricalImportBudget.from_dict(policy_record['import_budget'])
                              if policy_record['version'] == 3 else None)
                if asset['size_bytes'] > import_source_limit(asset['mime'], old_budget):
                    raise ValueError('Historical original exceeds its saved request policy.')
                referenced.add(asset['sha256'])
            if set(bindings) != expected_bindings or referenced != set(assets):
                raise ValueError('Historical pending originals are missing or unreferenced.')
            for asset in assets.values():
                _check(stopped)
                name = 'originals/' + asset['filename']
                path = source / (_key(name) if stored else name)
                _text_checkpoints(path, asset, jobs, journal, stopped)
            counts = {identity: journal.execute('SELECT count(*) FROM checkpoint WHERE job=?',
                                               (identity,)).fetchone()[0] for identity in jobs}
            _check(stopped)
            # All caller callbacks precede this final lexical-path and file sweep.
            # The old data is still evidence only; no active owner has been opened.
            for name, identity in identities.items():
                path = local_path(source / name, root=source, exists=True)
                if file_identity(regular_file(path)) != identity:
                    raise ValueError('Historical pending file changed after validation.')
            root_after = regular(local_path(source, exists=True), directory=True)
            if (root_after.st_dev, root_after.st_ino) != root_identity:
                raise ValueError('Historical pending root changed during validation.')
            if target is not None:
                sync_directory(target)
            return PendingEvidence(requests, batches, jobs, counts, assets, bindings, identities, root_identity)
        finally:
            if journal is not None:
                journal.close()
