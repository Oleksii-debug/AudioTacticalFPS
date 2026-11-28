"""Durable private queues over the existing isolated import requests.

The queue stores bounded metadata, never document bytes. Atomic replacements
and a per-batch process lock coordinate the application's cooperating writers;
as with retained originals, the private directory must not be replaced by an
untrusted process while an operation is running.
"""
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
from uuid import uuid4

from filelock import FileLock, Timeout

from ..catalog.intake import MAX_BYTES
from ..catalog.streaming_pdf import valid_original_size
from ..catalog.membership import Catalog
from ..extract.page_ocr import Config
from ..extract.document_formats import MIME_SUFFIXES
from .pipeline import canonical
from .worker import load_request, prepare_request


MAX_BATCH = 16 * 1024 * 1024
MAX_ROWS = 10_000
MAX_BATCHES = 1_000
STATES = ('queued', 'running', 'complete', 'duplicate', 'rejected', 'failed', 'quarantined', 'excluded')
_ID = re.compile('[0-9a-f]{32}')
_MIMES = frozenset(MIME_SUFFIXES)
_BATCH_KEYS = {'version', 'batch_id', 'data_dir', 'workspace', 'created', 'updated',
               'state', 'collections', 'recursive', 'config', 'rows', 'counts', 'total'}
_ROW_KEYS = {'row_id', 'work_id', 'edition_id', 'request_id', 'source', 'file', 'title',
             'state', 'message', 'manifest', 'duplicate_of', 'result'}


_BATCH_KEYS_V2 = _BATCH_KEYS | {'scan'}


def batch_schema(record):
    return (isinstance(record, dict) and type(record.get('version')) is int
            and record['version'] in (1, 2)
            and set(record) == (_BATCH_KEYS if record['version'] == 1 else _BATCH_KEYS_V2))


def validate_batch_scan(record):
    """Passive validation shared by live batches and typed backups."""
    if record['version'] == 1:
        return
    from .batch_scan import validate_scan_cursor
    scan = record['scan']
    keys = {'roots', 'cursor', 'next_batch_id', 'previous_batch_id',
            'request_sha256', 'review_required', 'unscanned_sources'}
    if (not isinstance(scan, dict) or set(scan) not in (
            keys, keys | {'published_successor'})
            or not isinstance(scan['roots'], list)
            or type(scan['review_required']) is not bool
            or scan['unscanned_sources'] != 'external_not_copied'
            or not isinstance(scan['request_sha256'], str)
            or not re.fullmatch('[0-9a-f]{64}', scan['request_sha256'])):
        raise ValueError('Invalid import scan continuation metadata.')
    for key in ('next_batch_id', 'previous_batch_id'):
        value = scan[key]
        if value is not None and (not isinstance(value, str) or not _ID.fullmatch(value)
                                  or value == record['batch_id']):
            raise ValueError('Invalid continued import batch identity.')
    if (scan['cursor'] is None) != (scan['next_batch_id'] is None):
        raise ValueError('Import scan completion differs from its next page.')
    validate_scan_cursor(scan['roots'], record['recursive'], scan['cursor'])
    # Absence is the unchanged legacy/unacknowledged state, never evidence of
    # publication. Only an explicitly acknowledged child is required to exist.
    if 'published_successor' in scan:
        acknowledgement = scan['published_successor']
        expected = _scan_request(record['workspace'], scan['roots'], record['recursive'],
                                 record['collections'], record['config'], scan['cursor'],
                                 record['batch_id'])
        if (scan['next_batch_id'] is None or not isinstance(acknowledgement, dict)
                or set(acknowledgement) != {'version', 'batch_id', 'request_sha256'}
                or type(acknowledgement['version']) is not int
                or acknowledgement != {'version': 1, 'batch_id': scan['next_batch_id'],
                                       'request_sha256': expected}):
            raise ValueError('Invalid published import scan successor acknowledgement.')


def validate_saved_scan_successor(parent, child):
    """Check two validated saved pages without inspecting external sources."""
    if (not batch_schema(parent) or not batch_schema(child)
            or parent['version'] != 2 or child['version'] != 2):
        raise ValueError('The saved continuation belongs to another import scan.')
    validate_batch_scan(parent)
    validate_batch_scan(child)
    scan = parent['scan']
    expected = _scan_request(parent['workspace'], scan['roots'], parent['recursive'],
                             parent['collections'], parent['config'], scan['cursor'],
                             parent['batch_id'])
    if (scan['cursor'] is None or child['batch_id'] != scan['next_batch_id']
            or child['workspace'] != parent['workspace']
            or child['data_dir'] != parent['data_dir']
            or child['scan']['previous_batch_id'] != parent['batch_id']
            or child['scan']['request_sha256'] != expected
            or child['scan']['roots'] != scan['roots']
            or child['recursive'] != parent['recursive']
            or child['collections'] != parent['collections']
            or child['config'] != parent['config']):
        raise ValueError('The saved continuation belongs to another import scan.')


def _scan_request(workspace, roots, recursive, collections, settings, cursor, previous):
    from hashlib import sha256
    return sha256(canonical([workspace, list(roots), recursive, list(collections),
                             settings, cursor, previous]).encode('utf-8')).hexdigest()


def _text(value, limit, *, empty=True):
    return (isinstance(value, str) and len(value) <= limit and '\x00' not in value
            and (empty or bool(value)))


def _regular(path, *, missing=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing:
            return None
        raise
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('Import batch files must be regular private files.')
    return info


def _now():
    return datetime.now(timezone.utc).isoformat()


def _copy(value):
    return json.loads(canonical(value))


class ImportBatchStore:
    def __init__(self, app):
        self.app = app
        self.root = app.root

    def _directory(self):
        path = self.root / 'import-batches'
        path.mkdir(mode=0o700, exist_ok=True)
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError('Import batches require a local private directory.')
        return path

    def _path(self, batch_id):
        if not isinstance(batch_id, str) or not _ID.fullmatch(batch_id):
            raise ValueError('Invalid import batch identity.')
        return self._directory() / (batch_id + '.json')

    @contextmanager
    def _lock(self, batch_id):
        path = self._path(batch_id).with_suffix('.lock')
        _regular(path, missing=True)
        try:
            with FileLock(path, mode=0o600).acquire(timeout=0):
                yield
        except Timeout as exc:
            raise ValueError('This import batch is already running.') from exc

    def _authorize(self, workspace, collections=()):
        with self.app.read(workspace) as db:
            catalog = Catalog(db, workspace)
            for collection in collections:
                catalog._active_collection(collection)

    def _validate(self, record, batch_id):
        if (not batch_schema(record)
                or record['batch_id'] != batch_id or record['data_dir'] != str(self.root)
                or not _text(record['workspace'], 200, empty=False)
                or not _text(record['created'], 64, empty=False)
                or not _text(record['updated'], 64, empty=False)
                or record['state'] not in ('queued', 'running', 'paused', 'attention', 'complete')
                or type(record['recursive']) is not bool
                or not isinstance(record['collections'], list) or len(record['collections']) > 128
                or any(not _text(c, 200, empty=False) for c in record['collections'])
                or len(set(record['collections'])) != len(record['collections'])
                or not isinstance(record['config'], dict)
                or not isinstance(record['rows'], list) or len(record['rows']) > MAX_ROWS):
            raise ValueError('Invalid import batch schema or data-directory binding.')
        Config(**record['config'])
        validate_batch_scan(record)
        seen = {name: set() for name in ('row_id', 'work_id', 'edition_id', 'request_id')}
        for row in record['rows']:
            if (not isinstance(row, dict) or set(row) != _ROW_KEYS
                    or row['state'] not in STATES
                    or not _text(row['source'], 32768, empty=False)
                    or not Path(row['source']).is_absolute()
                    or not _text(row['file'], 32768, empty=False)
                    or not _text(row['title'], 4000)
                    or not _text(row['message'], 4000)
                    or (row['duplicate_of'] is not None and not _text(row['duplicate_of'], 32768))
                    or (row['result'] is not None and (not isinstance(row['result'], dict)
                        or len(canonical(row['result']).encode('utf-8')) > 64_000))):
                raise ValueError('Invalid import batch row.')
            for key, identities in seen.items():
                identity = row[key]
                if not isinstance(identity, str) or not _ID.fullmatch(identity) or identity in identities:
                    raise ValueError('Duplicate or invalid import batch row identity.')
                identities.add(identity)
            manifest = row['manifest']
            if manifest is None:
                if row['state'] != 'rejected':
                    raise ValueError('Import batch row is missing its planned manifest.')
            elif (not isinstance(manifest, dict) or set(manifest) != {'sha256', 'mime', 'size'}
                    or not isinstance(manifest['sha256'], str)
                    or not re.fullmatch('[0-9a-f]{64}', manifest['sha256'])
                    or manifest['mime'] not in _MIMES
                    or not valid_original_size(manifest['mime'], manifest['size'])):
                raise ValueError('Invalid import batch source manifest.')
        counts = dict.fromkeys(STATES, 0)
        counts.update(Counter(row['state'] for row in record['rows']))
        if (type(record['total']) is not int or record['total'] != len(record['rows'])
                or not isinstance(record['counts'], dict)
                or any(type(value) is not int for value in record['counts'].values())
                or record['counts'] != counts):
            raise ValueError('Import batch summary differs from its rows.')
        return record

    def _load(self, batch_id):
        path = self._path(batch_id)
        info = _regular(path)
        if info.st_size > MAX_BATCH:
            raise ValueError('Import batch journal exceeds its size limit.')
        with path.open('rb') as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                raise ValueError('Import batch journal changed during read.')
            raw = stream.read(MAX_BATCH + 1)
        if len(raw) > MAX_BATCH:
            raise ValueError('Import batch journal exceeds its size limit.')
        try:
            record = json.loads(raw)
            return self._validate(record, batch_id)
        except (KeyError, TypeError, UnicodeError, RecursionError) as exc:
            raise ValueError('Invalid import batch journal.') from exc

    @staticmethod
    def _refresh(record, *, paused=False):
        counts = dict.fromkeys(STATES, 0)
        counts.update(Counter(row['state'] for row in record['rows']))
        record.update(counts=counts, total=len(record['rows']), updated=_now())
        if counts['running']:
            state = 'running'
        elif counts['queued']:
            state = 'paused' if paused else 'queued'
        elif counts['failed'] or counts['quarantined'] or counts['rejected']:
            state = 'attention'
        else:
            state = 'complete'
        record['state'] = state

    def _store(self, record, *, create=False, paused=False):
        self._refresh(record, paused=paused)
        self._validate(record, record['batch_id'])
        raw = (canonical(record) + '\n').encode('utf-8')
        if len(raw) > MAX_BATCH:
            raise ValueError('Import batch journal exceeds its size limit.')
        path = self._path(record['batch_id'])
        existing = _regular(path, missing=True)
        if create and existing is not None:
            raise ValueError('Import batch identity already exists.')
        temporary = path.with_name(path.stem + '-' + uuid4().hex + '.tmp')
        try:
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            if create:
                from ..audio.jobs import publish_noreplace
                publish_noreplace(temporary, path)
            else:
                os.replace(temporary, path)
            if os.name != 'nt':
                directory = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)

    def plan(self, workspace, paths, *, collections=(), recursive=True,
             config=None, cancelled=lambda: False, paged=False):
        if type(paged) is not bool:
            raise ValueError('Invalid continued scan selection.')
        if paged:
            return self._plan_page(workspace, paths, collections=collections,
                                   recursive=recursive, config=config, cancelled=cancelled)
        from .batch_scan import MAX_EXISTING_ASSETS, scan_paths
        if (not isinstance(collections, (list, tuple)) or len(collections) > 128
                or type(recursive) is not bool or not callable(cancelled)):
            raise ValueError('Invalid import batch options.')
        collections = tuple(dict.fromkeys(collections))
        config = config or Config()
        settings = asdict(config)
        Config(**settings)
        self._authorize(workspace, collections)
        with self.app.read(workspace) as db:
            existing = tuple(row[0] for row in db.execute(
                'SELECT DISTINCT asset FROM catalog_edition WHERE workspace=? LIMIT ?',
                (workspace, MAX_EXISTING_ASSETS + 1)))
        rows = []
        for candidate in scan_paths(paths, recursive=recursive, existing_assets=existing,
                                    cancelled=cancelled):
            rows.append(dict(candidate, row_id=uuid4().hex, work_id=uuid4().hex,
                             edition_id=uuid4().hex, request_id=uuid4().hex, result=None))
            if len(rows) > MAX_ROWS:
                raise ValueError('Too many files in one import batch.')
        self._authorize(workspace, collections)
        record = dict(version=1, batch_id=uuid4().hex, data_dir=str(self.root),
                      workspace=workspace, created=_now(), updated=_now(), state='queued',
                      collections=list(collections), recursive=recursive, config=settings,
                      rows=rows, counts={}, total=len(rows))
        with self._lock(record['batch_id']):
            self._store(record, create=True, paused=bool(cancelled()))
        return _copy(record)


    def plan_page(self, workspace, paths, *, collections=(), recursive=True,
                  config=None, file_budget=5000, entry_budget=20000,
                  timeout=60.0, cancelled=lambda: False):
        """Review one bounded page using the existing version-2 scan contract."""
        return self._plan_page(workspace, paths, collections=collections,
            recursive=recursive, config=config, cancelled=cancelled,
            file_budget=file_budget, entry_budget=entry_budget, timeout=timeout)

    def _plan_page(self, workspace, paths, *, collections=(), recursive=True,
                   config=None, cancelled=lambda: False, cursor=None,
                   batch_id=None, previous=None, file_budget=None, entry_budget=None,
                   timeout=120.0):
        from .batch_scan import MAX_EXISTING_ASSETS, scan_paths_page
        if (not isinstance(collections, (list, tuple)) or len(collections) > 128
                or type(recursive) is not bool or not callable(cancelled)):
            raise ValueError('Invalid import batch options.')
        collections = tuple(dict.fromkeys(collections))
        settings = asdict(config or Config())
        Config(**settings)
        if cancelled():
            raise InterruptedError('Import scan cancelled.')
        self._authorize(workspace, collections)
        with self.app.read(workspace) as db:
            existing = tuple(row[0] for row in db.execute(
                'SELECT DISTINCT asset FROM catalog_edition WHERE workspace=? LIMIT ?',
                (workspace, MAX_EXISTING_ASSETS + 1)))
        page = scan_paths_page(paths, recursive=recursive, existing_assets=existing,
                               cursor=cursor, cancelled=cancelled, max_files=file_budget,
                               max_entries=entry_budget, timeout=timeout)
        rows = [dict(row, row_id=uuid4().hex, work_id=uuid4().hex,
                     edition_id=uuid4().hex, request_id=uuid4().hex, result=None)
                for row in page.rows]
        self._authorize(workspace, collections)
        if cancelled():
            raise InterruptedError('Import scan cancelled.')
        record = dict(version=2, batch_id=batch_id or uuid4().hex, data_dir=str(self.root),
                      workspace=workspace, created=_now(), updated=_now(), state='queued',
                      collections=list(collections), recursive=recursive, config=settings,
                      rows=rows, counts={}, total=len(rows),
                      scan=dict(roots=list(page.roots), cursor=page.cursor,
                          next_batch_id=uuid4().hex if page.cursor is not None else None,
                          previous_batch_id=previous,
                          request_sha256=_scan_request(workspace, page.roots, recursive,
                              collections, settings, cursor, previous),
                          review_required=False, unscanned_sources='external_not_copied'))
        with self._lock(record['batch_id']):
            self._store(record, create=True)
        return _copy(record)

    def continue_scan(self, workspace, batch_id, *, file_budget=None, entry_budget=None,
                      timeout=None, cancelled=lambda: False):
        """Publish one next page once; a lost reply reopens that same batch."""
        if not callable(cancelled):
            raise ValueError('A cancellation callback is required.')
        if cancelled():
            raise InterruptedError('Import scan cancelled.')
        self._authorize(workspace)
        with self._lock(batch_id):
            record = self.get(workspace, batch_id)
            self._authorize(workspace, record['collections'])
            if record['version'] != 2 or record['scan']['cursor'] is None:
                raise ValueError('This import scan is complete. Select new sources to start another scan.')
            scan = record['scan']
            next_id = scan['next_batch_id']
            try:
                following = self.get(workspace, next_id)
            except FileNotFoundError:
                following = None

            def acknowledge(child):
                validate_saved_scan_successor(record, child)
                # A prior no-replace publication may have committed before
                # directory synchronization failed. Reconfirm the saved child
                # before acknowledging it in the existing parent journal.
                from ..audio.jobs import _sync_directory
                _sync_directory(self._path(next_id).parent)
                if 'published_successor' not in scan:
                    scan['published_successor'] = {
                        'version': 1, 'batch_id': next_id,
                        'request_sha256': child['scan']['request_sha256']}
                    self._store(record, paused=record['state'] == 'paused')
                return _copy(child)

            if following is not None:
                validate_saved_scan_successor(record, following)
                if cancelled():
                    raise InterruptedError('Import scan cancelled.')
                # Reopening verified saved work does not reacquire external
                # scan authority, including after a backup restoration.
                return acknowledge(following)
            if 'published_successor' in scan:
                raise ValueError('The acknowledged published import scan successor is missing.')
            if scan['review_required']:
                raise ValueError('Unscanned external sources were not copied into this backup. '
                                 'Review and select the source folders again; saved files can still be imported.')
            bounds = {}
            if file_budget is not None:
                bounds['file_budget'] = file_budget
            if entry_budget is not None:
                bounds['entry_budget'] = entry_budget
            if timeout is not None:
                bounds['timeout'] = timeout
            following = self._plan_page(workspace, scan['roots'],
                collections=record['collections'], recursive=record['recursive'],
                config=Config(**record['config']), cancelled=cancelled,
                cursor=scan['cursor'], batch_id=next_id, previous=batch_id, **bounds)
            return acknowledge(following)

    def get(self, workspace, batch_id):
        self._authorize(workspace)
        record = self._load(batch_id)
        if record['workspace'] != workspace:
            raise ValueError('Import batch belongs to another library.')
        return self._reconcile(record)

    def _reconcile(self, record):
        """Refresh completed external resumes without guessing about live jobs.

        Reads observe atomic request replacements; they never rewrite the batch
        held by another running process. The next queue run persists the view.
        """
        changed = False
        size = len(canonical(record).encode('utf-8'))
        for row in record['rows']:
            if row['state'] in ('complete', 'duplicate', 'rejected', 'excluded'):
                continue
            try:
                request = load_request(self.root, row['request_id'])
            except FileNotFoundError:
                continue
            if request.get('state') != 'complete':
                continue
            expected = dict(workspace=record['workspace'], source=row['source'],
                            metadata=_copy(self._metadata(row, record)),
                            config=record['config'], expected_manifest=row['manifest'])
            result = request.get('result')
            if (any(request.get(key) != value for key, value in expected.items())
                    or not isinstance(result, dict) or result.get('state') != 'complete'
                    or result.get('edition') != row['edition_id']):
                raise ValueError('Completed import request differs from its batch identity.')
            replacement = dict(row)
            self._result(replacement, result)
            size += (len(canonical(replacement).encode('utf-8'))
                     - len(canonical(row).encode('utf-8')))
            if size > MAX_BATCH - 1024:
                raise ValueError('Import batch journal exceeds its size limit.')
            row.update(replacement)
            changed = True
        if changed:
            self._refresh(record)
            self._validate(record, record['batch_id'])
        return record

    def list(self, workspace):
        self._authorize(workspace)
        rows = []
        count = 0
        for path in self._directory().glob('*.json'):
            count += 1
            if count > MAX_BATCHES:
                raise ValueError('Too many saved import batches to list safely.')
            record = self._load(path.stem)
            if record['workspace'] == workspace:
                record = self._reconcile(record)
                rows.append({key: record[key] for key in
                             ('batch_id', 'created', 'updated', 'state', 'counts', 'total')})
        return tuple(sorted(rows, key=lambda row: (row['created'], row['batch_id']), reverse=True))

    def set_row(self, workspace, batch_id, row_id, *, included):
        if type(included) is not bool:
            raise ValueError('Import inclusion must be boolean.')
        self._authorize(workspace)
        with self._lock(batch_id):
            record = self.get(workspace, batch_id)
            self._authorize(workspace, record['collections'])
            row = next((row for row in record['rows'] if row['row_id'] == row_id), None)
            if row is None:
                raise ValueError('Unknown import batch row.')
            alternate = (included and row['state'] == 'duplicate'
                and row['duplicate_of'] is not None and not row['duplicate_of'].startswith('existing:')
                and any(other['source'] == row['duplicate_of'] and other['manifest'] == row['manifest']
                        for other in record['rows']))
            if ((row['state'] not in ('queued', 'excluded') and not alternate)
                    or row['result'] is not None):
                raise ValueError('Only imports that have never started can be selected or excluded.')
            try:
                load_request(self.root, row['request_id'])
            except FileNotFoundError:
                pass
            else:
                raise ValueError('This import request has already been prepared.')
            row['state'] = 'queued' if included else 'excluded'
            if included:
                row.update(duplicate_of=None, message='')
            self._store(record)
            return _copy(record)

    @staticmethod
    def _metadata(row, record):
        return dict(title=row['title'], authors=(), language=None, edition=None, volume=None,
                    collections=tuple(record['collections']), work_id=row['work_id'],
                    edition_id=row['edition_id'])

    @staticmethod
    def _result(row, result):
        row['result'] = result
        state = result.get('state')
        row['state'] = (state if state in ('complete', 'quarantined') else
                        'queued' if state == 'cancelled' else 'failed')
        row['message'] = str(result.get('message') or result.get('error') or '')[:4000]

    def run(self, workspace, batch_id, *, cancelled=lambda: False, timeout=120.0,
            retry_failed=False, progress=None):
        if (not callable(cancelled) or type(timeout) not in (int, float)
                or not math.isfinite(timeout) or not 0.1 <= timeout <= 600
                or type(retry_failed) is not bool or (progress is not None and not callable(progress))):
            raise ValueError('Invalid import batch execution options.')
        self._authorize(workspace)
        stopped = False
        def stop():
            nonlocal stopped
            stopped = stopped or bool(cancelled())
            return stopped
        def save(record):
            self._store(record, paused=stopped)
            if progress is not None:
                progress(_copy(record))
        with self._lock(batch_id):
            record = self.get(workspace, batch_id)
            self._authorize(workspace, record['collections'])
            config = Config(**record['config'])
            for row in record['rows']:
                if stop():
                    break
                if row['state'] in ('complete', 'duplicate', 'rejected', 'excluded'):
                    continue
                self._authorize(workspace, record['collections'])
                # A separate batch may have completed since this plan was made.
                # Our own stable edition must resume/reconcile instead of being
                # mistaken for a duplicate after a lost worker reply.
                with self.app.read(workspace) as db:
                    existing = db.execute('SELECT id FROM catalog_edition WHERE workspace=? AND asset=? '
                        'ORDER BY (id=?) DESC LIMIT 1',
                        (workspace, row['manifest']['sha256'], row['edition_id'])).fetchone()
                if existing is not None and existing[0] != row['edition_id']:
                    row.update(state='duplicate', duplicate_of='existing:' + row['manifest']['sha256'],
                               message='These source bytes are already in this library.')
                    save(record)
                    continue
                try:
                    request = prepare_request(self.root, workspace, row['source'],
                        self._metadata(row, record), config, request_id=row['request_id'],
                        expected_manifest=row['manifest'])
                except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
                    self._result(row, {'state': 'failed', 'message': str(exc)[:4000]})
                    save(record)
                    continue
                if request.get('state') == 'complete' and isinstance(request.get('result'), dict):
                    self._result(row, request['result'])
                    save(record)
                    continue
                if row['state'] in ('failed', 'quarantined') and not retry_failed:
                    continue
                if stop():
                    break
                row['state'], row['message'] = 'running', ''
                save(record)
                try:
                    result = self.app.resume_import(workspace, row['request_id'],
                                                     cancelled=stop, timeout=timeout)
                    self._result(row, result)
                    if result.get('state') == 'cancelled':
                        stopped = True
                except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
                    row['state'] = 'failed'
                    row['message'] = str(exc)[:4000]
                    row['result'] = {'state': 'failed', 'message': row['message']}
                save(record)
            save(record)
            return _copy(record)
