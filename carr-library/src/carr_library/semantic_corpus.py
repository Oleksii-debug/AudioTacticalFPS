"""Durable coverage for the existing private semantic-cache owner.

The corpus file is derived data, never source or citation authority. Current
coverage is independent from the opportunistic embedding LRU. Only one selected
scope per workspace is active; an explicit new build replaces its coverage and
keeps reusable, exact-key vectors within the declared disk/entry budget.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from itertools import islice
import json
import math
import os
from pathlib import Path
import sqlite3
from unicodedata import normalize
from uuid import uuid4

from .data_paths import guard_data_directory
from .semantic_cache import (
    DIMENSIONS, MAX_BATCH, _PACK, _digest, _local_directory, _regular, _vector,
)

CONTRACT = 'carr-corpus-minilm128-window1-f64/1'
SCHEMA = 'carr-semantic-corpus/1'
_APPLICATION_ID = 0x43415249
_MAX_RECORD_BYTES = 2 * 1024**2
_FILTERS = ('collection', 'title', 'author', 'language', 'edition')
_SCHEMA = (
    'CREATE TABLE manifest (id INTEGER PRIMARY KEY CHECK(id=1), record TEXT NOT NULL, checksum TEXT NOT NULL)',
    'CREATE TABLE vector (identity TEXT PRIMARY KEY NOT NULL, value BLOB NOT NULL, checksum TEXT NOT NULL)',
    'CREATE TABLE source (page INTEGER PRIMARY KEY, edition TEXT NOT NULL, revision TEXT NOT NULL, '
    'asset TEXT NOT NULL, ordinal INTEGER NOT NULL, physical INTEGER, printed TEXT, verified INTEGER NOT NULL, '
    'length INTEGER NOT NULL, digest TEXT NOT NULL, work TEXT NOT NULL, lexical_digest TEXT NOT NULL, '
    'covered INTEGER NOT NULL, windows INTEGER NOT NULL)',
    'CREATE TABLE window (identity TEXT PRIMARY KEY NOT NULL, page INTEGER NOT NULL REFERENCES source(page), '
    'start INTEGER NOT NULL, end INTEGER NOT NULL, span_digest TEXT NOT NULL, vector TEXT NOT NULL REFERENCES vector(identity), '
    'UNIQUE(page,start))',
    'CREATE INDEX source_order ON source(edition,ordinal,page)',
    'CREATE INDEX window_source ON window(page,start)',
    'CREATE INDEX window_vector ON window(vector)',
    """CREATE VIRTUAL TABLE source_text USING fts5(text,
        tokenize="unicode61 remove_diacritics 0 categories 'L* N* Co M*'")""",
)


@dataclass(frozen=True)
class CorpusBudget:
    max_entries: int = 1_000_000
    max_bytes: int = 1024**3
    max_results: int = 10_000
    max_result_characters: int = 16_000_000

    def __post_init__(self):
        bounds = (
            (self.max_entries, 1, 4_000_000),
            (self.max_bytes, 1024**2, 64 * 1024**3),
            (self.max_results, 1, 10_000),
            (self.max_result_characters, 1, 64_000_000),
        )
        if any(type(value) is not int or not low <= value <= high for value, low, high in bounds):
            raise ValueError('Choose explicit bounded corpus-index storage and result budgets.')


def canonical(value):
    try:
        raw = json.dumps(value, ensure_ascii=True, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode('ascii')
    except (TypeError, ValueError, RecursionError, UnicodeError) as error:
        raise ValueError('Invalid corpus-index metadata.') from error
    if len(raw) > 16384:
        raise ValueError('Corpus-index metadata exceeds its bound.')
    return raw


def scope_value(value):
    if type(value) is not dict or set(value) != set(_FILTERS):
        raise ValueError('A complete current catalog filter scope is required.')
    for item in value.values():
        if item is not None and (type(item) is not str or not item or len(item) > 1024 or '\0' in item):
            raise ValueError('Invalid corpus-index filter.')
    return {key: value[key] for key in _FILTERS}


def window_identity(workspace, edition, revision, page, digest, start, end):
    return 'window-v1:' + sha256(repr((workspace, edition, revision, str(page),
                                     digest, start, end)).encode()).hexdigest()


def vector_identity(model, locator, span_digest):
    _digest(model); _digest(span_digest)
    payload = json.dumps([model, 'source', locator, span_digest], ensure_ascii=True,
                         separators=(',', ':')).encode('ascii')
    return sha256(payload).hexdigest()


def _signature(db):
    return tuple(tuple(row) for row in db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"))


@lru_cache(maxsize=1)
def _expected_signature():
    db = sqlite3.connect(':memory:')
    try:
        for statement in _SCHEMA:
            db.execute(statement)
        return _signature(db)
    finally:
        db.close()


def _position(value):
    if value is None:
        return None
    if (type(value) is not list or len(value) != 4
            or type(value[0]) is not str or not value[0] or len(value[0]) > 256
            or any(type(item) is not int or item < 1 for item in value[1:3])
            or (value[3] is not None and (type(value[3]) is not int or value[3] < 0))):
        raise ValueError('Invalid committed corpus-index position.')
    return value


class CorpusIndex:
    """One bounded SQLite derivative, using the current cache file guards.

    Public service callers supply current authorization and hold the existing
    resource broker's workspace device. No live connection crosses a call or
    inference batch. Vector writes alone never advance the committed cursor.
    """
    def __init__(self, library_root, workspace, model, *, budget=None, check=lambda: None):
        if type(workspace) is not str or not workspace or len(workspace) > 256 or '\0' in workspace:
            raise ValueError('Choose an exact corpus workspace.')
        self.workspace, self.model = workspace, _digest(model)
        self.budget = budget if budget is not None else CorpusBudget()
        if type(self.budget) is not CorpusBudget or not callable(check):
            raise ValueError('A validated corpus-index budget and control callback are required.')
        self.check = check
        self.directory = guard_data_directory(Path(library_root) / 'semantic-cache',
                                              purpose='semantic corpus index')
        if '..' in self.directory.parts:
            raise ValueError('Corpus-index paths cannot traverse parents.')
        self.path = self.directory / (
            'corpus-v1-' + sha256(workspace.encode('utf-8')).hexdigest() + '-' + self.model + '.sqlite')
        self.available = True
        self._pending = frozenset()

    def _path_check(self, identity=None):
        _local_directory(self.directory.parent)
        _local_directory(self.directory)
        for suffix in ('', '-journal', '-wal', '-shm'):
            _regular(Path(str(self.path) + suffix), self.budget.max_bytes)
        info = self.path.lstat()
        current = (info.st_dev, info.st_ino, self.directory.stat().st_dev, self.directory.stat().st_ino)
        if identity is not None and current != identity:
            raise ValueError('The current corpus-index file or directory changed.')
        self.check()
        return current

    @contextmanager
    def open(self, *, create=False, write=False):
        self.check()
        _local_directory(self.directory.parent)
        if create:
            self.directory.mkdir(mode=0o700, exist_ok=True)
        _local_directory(self.directory)
        for suffix in ('', '-journal', '-wal', '-shm'):
            _regular(Path(str(self.path) + suffix), self.budget.max_bytes)
        if create:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        bound = self._path_check()
        db = sqlite3.connect(self.path.as_uri() + ('?mode=rw' if write else '?mode=ro'),
                             uri=True, timeout=0, isolation_level=None)
        control = []
        def progress():
            try:
                self.check()
                return 0
            except BaseException as error:
                control.append(error)
                return 1
        try:
            db.row_factory = sqlite3.Row
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX_RECORD_BYTES)
            db.set_progress_handler(progress, 1000)
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA cache_size=-4096')
            db.execute('PRAGMA mmap_size=0')
            db.execute('PRAGMA temp_store=FILE')
            if db.execute('PRAGMA journal_mode').fetchone()[0] != 'delete':
                raise ValueError('Unexpected corpus-index journal mode.')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            app_id = db.execute('PRAGMA application_id').fetchone()[0]
            actual = _signature(db)
            if not actual and not version and not app_id and create and write:
                db.execute('BEGIN IMMEDIATE')
                for statement in _SCHEMA:
                    db.execute(statement)
                db.execute('PRAGMA application_id=' + str(_APPLICATION_ID))
                db.execute('PRAGMA user_version=1')
                db.commit()
            elif actual != _expected_signature() or version != 1 or app_id != _APPLICATION_ID:
                raise ValueError('Unrecognized corpus-index schema; preserve it for review.')
            if write:
                db.execute('PRAGMA synchronous=FULL')
                page_size = db.execute('PRAGMA page_size').fetchone()[0]
                maximum = self.budget.max_bytes // page_size
                if db.execute('PRAGMA max_page_count=' + str(maximum)).fetchone()[0] > maximum:
                    raise ValueError('The corpus index exceeds its declared disk budget.')
            else:
                db.execute('PRAGMA query_only=ON')
                db.execute('BEGIN')
            self._path_check(bound)
            yield db
            self._path_check(bound)
        except sqlite3.OperationalError:
            if control:
                raise control[0]
            raise
        finally:
            db.set_progress_handler(None, 0)
            if db.in_transaction:
                db.rollback()
            db.close()

    def _read_manifest(self, db):
        rows = db.execute('SELECT id,record,checksum FROM manifest LIMIT 2').fetchall()
        if not rows:
            return None
        if len(rows) != 1 or rows[0][0] != 1 or type(rows[0][1]) is not str:
            raise ValueError('Invalid corpus-index generation record.')
        raw = rows[0][1].encode('ascii', 'strict')
        if len(raw) > 16384 or sha256(raw).hexdigest() != rows[0][2]:
            raise ValueError('The corpus-index generation checksum differs.')
        def pairs(values):
            result = {}
            for key, value in values:
                if key in result:
                    raise ValueError('Duplicate corpus-index generation field.')
                result[key] = value
            return result
        try:
            record = json.loads(raw, object_pairs_hook=pairs)
        except RecursionError as error:
            raise ValueError('Corpus-index metadata exceeds its nesting bound.') from error
        fields = {'schema', 'contract', 'workspace', 'model', 'scope', 'binding', 'snapshot',
                  'generation', 'position', 'scope_editions', 'expected_sources', 'missing_editions',
                  'indexed_sources', 'indexed_windows', 'complete', 'blocked'}
        if (type(record) is not dict or set(record) != fields or record['schema'] != SCHEMA
                or record['contract'] != CONTRACT or record['workspace'] != self.workspace
                or record['model'] != self.model or type(record['complete']) is not bool
                or type(record['blocked']) is not str or len(record['blocked']) > 512):
            raise ValueError('Invalid corpus-index generation identity.')
        scope_value(record['scope'])
        for key in ('binding', 'snapshot', 'generation'):
            _digest(record[key])
        _position(record['position'])
        for key in ('scope_editions', 'expected_sources', 'missing_editions', 'indexed_sources', 'indexed_windows'):
            if type(record[key]) is not int or not 0 <= record[key] <= 2**63 - 1:
                raise ValueError('Invalid corpus-index coverage count.')
        if (record['indexed_sources'] > record['expected_sources']
                or record['indexed_windows'] > self.budget.max_entries
                or record['missing_editions'] > record['scope_editions']
                or record['complete'] and (record['blocked'] or record['missing_editions']
                    or record['indexed_sources'] != record['expected_sources'])):
            raise ValueError('Invalid complete corpus-index coverage.')
        if canonical(record) != raw:
            raise ValueError('Noncanonical corpus-index generation record.')
        return record

    @staticmethod
    def _write_manifest(db, record):
        raw = canonical(record)
        db.execute('INSERT OR REPLACE INTO manifest VALUES(1,?,?)',
                   (raw.decode('ascii'), sha256(raw).hexdigest()))

    def manifest(self):
        _local_directory(self.directory.parent)
        if os.path.lexists(self.directory):
            _local_directory(self.directory)
        if not os.path.lexists(self.path):
            return None
        with self.open() as db:
            return self._read_manifest(db)

    def prepare(self, descriptor, *, reset=False):
        """An explicit authorized indexing operation may start/rebuild coverage."""
        if type(reset) is not bool:
            raise ValueError('Corpus rebuild must be explicit.')
        with self.open(create=True, write=True) as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                prior = self._read_manifest(db)
            except ValueError:
                # open() has already admitted the exact derived schema. Only
                # this explicit build may discard an invalid coverage record;
                # status and retrieval continue to refuse that damaged record.
                prior = None
            unchanged = prior is not None and all(prior[key] == descriptor[key] for key in
                ('scope', 'binding', 'snapshot', 'scope_editions', 'expected_sources', 'missing_editions'))
            if unchanged and not reset:
                self._trim_unbound(db)
                db.commit()
                return prior
            # Only recognized derived rows are replaced. Unrecognized schemas
            # are refused by open(); source databases and originals are untouched.
            db.execute('DELETE FROM window')
            db.execute('DELETE FROM source')
            db.execute('DELETE FROM source_text')
            record = dict(schema=SCHEMA, contract=CONTRACT, workspace=self.workspace, model=self.model,
                **descriptor, generation=sha256(canonical([descriptor, uuid4().hex])).hexdigest(),
                position=None, indexed_sources=0, indexed_windows=0, complete=False, blocked='')
            self._write_manifest(db, record)
            self._trim_unbound(db)
            db.commit()
            return record

    def _trim_unbound(self, db):
        remove = max(0, db.execute('SELECT count(*) FROM vector').fetchone()[0] - self.budget.max_entries)
        if remove:
            db.execute('DELETE FROM vector WHERE identity IN (SELECT v.identity FROM vector v '
                'WHERE NOT EXISTS(SELECT 1 FROM window w WHERE w.vector=v.identity) '
                'ORDER BY v.identity LIMIT ?)', (remove,))
        if db.execute('SELECT count(*) FROM vector').fetchone()[0] > self.budget.max_entries:
            raise ValueError('Current covered vectors exceed the configured entry budget.')
        self.check()

    def _decoded_vector(self, identity, value, checksum):
        _digest(identity)
        if (type(value) is not bytes or len(value) != _PACK.size
                or sha256((self.model + identity).encode('ascii') + value).hexdigest() != checksum):
            raise ValueError('A covered semantic vector is missing or corrupt; rebuild the selected index.')
        return _vector(_PACK.unpack(value))

    def get_many(self, identities):
        keys = tuple(dict.fromkeys(_digest(key) for key in islice(identities, MAX_BATCH + 1)))
        if len(keys) > MAX_BATCH:
            raise ValueError('Corpus-vector lookup batch exceeds its bound.')
        self._pending = frozenset(keys)
        if not keys:
            return {}
        result = {}
        with self.open() as db:
            rows = db.execute('SELECT identity,value,checksum FROM vector WHERE identity IN ('
                              + ','.join('?' for _ in keys) + ')', keys)
            try:
                for row in rows:
                    self.check()
                    try:
                        result[row[0]] = self._decoded_vector(*tuple(row))
                    except ValueError:
                        # A new explicit build can recompute a corrupt vector.
                        # This never advances coverage or admits a completed query.
                        pass
            finally:
                rows.close()
        return result

    def put_many(self, vectors):
        if type(vectors) is not dict or len(vectors) > MAX_BATCH:
            raise ValueError('Corpus-vector write batch exceeds its bound.')
        if not vectors:
            return True
        rows = []
        for key, value in vectors.items():
            self.check(); _digest(key)
            packed = _PACK.pack(*_vector(value))
            rows.append((key, packed, sha256((self.model + key).encode('ascii') + packed).hexdigest()))
        with self.open(write=True) as db:
            db.execute('BEGIN IMMEDIATE')
            keys = tuple(row[0] for row in rows)
            if self._pending and not set(keys) <= self._pending:
                raise ValueError('Corpus vector writes must belong to the current bounded lookup batch.')
            protected = tuple(sorted(self._pending or keys))
            present = db.execute('SELECT count(*) FROM vector WHERE identity IN ('
                                 + ','.join('?' for _ in keys) + ')', keys).fetchone()[0]
            count = db.execute('SELECT count(*) FROM vector').fetchone()[0]
            remove = max(0, count + len(rows) - present - self.budget.max_entries)
            if remove:
                db.execute('DELETE FROM vector WHERE identity IN (SELECT v.identity FROM vector v '
                    'WHERE NOT EXISTS(SELECT 1 FROM window w WHERE w.vector=v.identity) '
                    'AND v.identity NOT IN (' + ','.join('?' for _ in protected) + ') ORDER BY v.identity LIMIT ?)',
                    (*protected, remove))
            if db.execute('SELECT count(*) FROM vector').fetchone()[0] + len(rows) - present > self.budget.max_entries:
                raise ValueError('The selected corpus exceeds its configured vector-entry budget.')
            db.executemany('INSERT INTO vector VALUES(?,?,?) ON CONFLICT(identity) DO UPDATE SET '
                           'value=excluded.value,checksum=excluded.checksum', rows)
            self.check()
            db.commit()
        return True

    def commit(self, previous, pages, *, position, complete=False, blocked=''):
        """Atomically bind already validated vectors and the durable scan cursor.

        pages contain a current raw page and only this batch's contiguous spans.
        Inference and authorization occur outside this derivative transaction.
        """
        if type(pages) is not list or len(pages) > MAX_BATCH or type(complete) is not bool:
            raise ValueError('Invalid corpus commit batch.')
        _position(position)
        if type(blocked) is not str or len(blocked) > 512:
            raise ValueError('Invalid blocked-index observation.')
        with self.open(write=True) as db:
            db.execute('BEGIN IMMEDIATE')
            current = self._read_manifest(db)
            if current != previous:
                raise ValueError('The corpus-index checkpoint changed; resume its current generation.')
            added_sources = added_windows = 0
            for item in pages:
                self.check()
                row, raw, spans = item
                page, workspace, edition, revision, asset, ordinal, physical, printed, verified, length, digest, work = row
                if (workspace != self.workspace or type(raw) is not str or len(raw) != length
                        or len(raw) > 200_000 or sha256(raw.encode('utf-8')).hexdigest() != digest):
                    raise ValueError('The indexed source does not bind the current raw page.')
                lexical_text = normalize('NFC', raw)
                lexical_digest = sha256(lexical_text.encode('utf-8')).hexdigest()
                expected = (page, edition, revision, asset, ordinal, physical, printed, verified,
                            length, digest, work, lexical_digest)
                prior = db.execute('SELECT * FROM source WHERE page=?', (page,)).fetchone()
                if prior is None:
                    if spans and spans[0][0] != 0:
                        raise ValueError('A new source must start at its first exact raw window.')
                    db.execute('INSERT INTO source VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (*expected, 0, 0))
                    db.execute('INSERT INTO source_text(rowid,text) VALUES(?,?)', (page, lexical_text))
                    covered, count = 0, 0
                else:
                    if tuple(prior)[:12] != expected:
                        raise ValueError('The committed source identity changed.')
                    covered, count = prior['covered'], prior['windows']
                was_complete = prior is not None and covered == length
                for start, end in spans:
                    if type(start) is not int or type(end) is not int or start != covered or not start < end <= length:
                        raise ValueError('Corpus window coverage must be contiguous and nonoverlapping.')
                    identity = window_identity(workspace, edition, revision, page, digest, start, end)
                    span_digest = sha256(raw[start:end].encode('utf-8')).hexdigest()
                    locator = (workspace, edition, revision, identity)
                    vector = vector_identity(self.model, locator, span_digest)
                    value = db.execute('SELECT identity,value,checksum FROM vector WHERE identity=?', (vector,)).fetchone()
                    if value is None:
                        raise ValueError('An indexed window has no committed vector.')
                    self._decoded_vector(*tuple(value))
                    db.execute('INSERT INTO window VALUES(?,?,?,?,?,?)',
                               (identity, page, start, end, span_digest, vector))
                    covered, count = end, count + 1
                    added_windows += 1
                if covered == length and not was_complete:
                    added_sources += 1
                db.execute('UPDATE source SET covered=?,windows=? WHERE page=?', (covered, count, page))
            record = dict(current, position=position, complete=complete, blocked=blocked,
                indexed_sources=current['indexed_sources'] + added_sources,
                indexed_windows=current['indexed_windows'] + added_windows)
            if record['indexed_windows'] > self.budget.max_entries:
                raise ValueError('The corpus exceeds its configured covered-vector budget.')
            if complete:
                if (blocked or record['missing_editions']
                        or record['indexed_sources'] != record['expected_sources']):
                    raise ValueError('Incomplete source coverage cannot be published as a complete index.')
                self.audit(db, record)
                db.execute("INSERT INTO source_text(source_text) VALUES('integrity-check')")
            self._write_manifest(db, record)
            self.check()
            db.commit()
            return record

    def audit(self, db, record, *, consume=None, partial=False):
        """Check committed coverage and checksums with bounded per-page memory.

        A partial build may contain exactly one unfinished final source. Vector
        residency alone proves nothing: every covered window, source and cursor
        must agree. The consumer runs only after that source has been checked.
        """
        source_count = finished = window_count = unfinished = 0
        last = None
        total = db.execute('SELECT count(*) FROM source').fetchone()[0]
        if db.execute('SELECT count(*) FROM source_text').fetchone()[0] != total:
            raise ValueError('The corpus lexical/source inventory is incomplete.')
        rows = db.execute('SELECT * FROM source ORDER BY edition COLLATE BINARY,ordinal,page')
        try:
            for source in rows:
                self.check()
                if (unfinished or type(source['page']) is not int or source['page'] < 1
                        or type(source['ordinal']) is not int or source['ordinal'] < 1
                        or type(source['length']) is not int or not 0 <= source['length'] <= 200_000
                        or type(source['covered']) is not int or not 0 <= source['covered'] <= source['length']
                        or (not partial and source['covered'] != source['length'])
                        or type(source['windows']) is not int or not 0 <= source['windows'] <= 500):
                    raise ValueError('The corpus has incomplete source coverage.')
                for key in ('asset', 'digest', 'lexical_digest'):
                    _digest(source[key])
                for key in ('edition', 'revision', 'work'):
                    if type(source[key]) is not str or not source[key] or len(source[key]) > 256:
                        raise ValueError('Invalid indexed source locator.')
                lexical = db.execute('SELECT text FROM source_text WHERE rowid=?',
                                     (source['page'],)).fetchone()
                if (lexical is None or type(lexical[0]) is not str or len(lexical[0]) > 200_000
                        or sha256(lexical[0].encode('utf-8')).hexdigest() != source['lexical_digest']):
                    raise ValueError('The corpus lexical text checksum differs; rebuild the selected index.')
                spans, end = [], 0
                cursor = db.execute('SELECT w.identity,w.start,w.end,w.span_digest,w.vector,v.value,v.checksum '
                    'FROM window w LEFT JOIN vector v ON v.identity=w.vector WHERE w.page=? ORDER BY w.start',
                    (source['page'],))
                try:
                    for item in cursor:
                        self.check()
                        identity, start, finish, span_digest, key, value, checksum = tuple(item)
                        if (type(start) is not int or type(finish) is not int
                                or start != end or not start < finish <= source['length'] or len(spans) >= 500):
                            raise ValueError('The indexed raw windows are incomplete or overlapping.')
                        expected = window_identity(self.workspace, source['edition'], source['revision'],
                            source['page'], source['digest'], start, finish)
                        locator = (self.workspace, source['edition'], source['revision'], expected)
                        if identity != expected or key != vector_identity(self.model, locator, span_digest):
                            raise ValueError('The indexed vector lost its exact raw-span binding.')
                        vector = self._decoded_vector(key, value, checksum)
                        spans.append((identity, start, finish, key, vector))
                        end = finish
                finally:
                    cursor.close()
                if end != source['covered'] or len(spans) != source['windows']:
                    raise ValueError('The committed source tail differs from its exact windows.')
                complete = source['covered'] == source['length']
                finished += int(complete)
                unfinished += int(not complete)
                last = [source['edition'], source['ordinal'], source['page'],
                        None if complete else source['covered']]
                if consume is not None:
                    consume(source, spans)
                source_count += 1
                window_count += len(spans)
        finally:
            rows.close()
        if (source_count != total or finished != record['indexed_sources']
                or (not partial and source_count != record['expected_sources'])
                or source_count > record['expected_sources']
                or window_count != record['indexed_windows']
                or db.execute('SELECT count(*) FROM window').fetchone()[0] != window_count
                or last != record['position']):
            raise ValueError('The current corpus coverage/vector counts or cursor differ.')
        self.check()
        return source_count, window_count
