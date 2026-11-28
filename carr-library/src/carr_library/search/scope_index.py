"""Explicit resumable search indexes for one freshly authorized catalog scope.

This private derived database does not replace Storage, source retention or
citation authority. Existing source-order modes remain independent. Completed
generations are immutable; a changed scope/model/contract selects a different
generation and must be prepared explicitly before indexed retrieval.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

from ..audio.jobs import checked_directory, file_identity, regular_file, verified_reader
from ..catalog.membership import Catalog
from ..catalog.read_views import _selection
from ..ingest.writer_guard import exclusive_writer
from .pagination import (SearchPage, _scope_snapshot, _metadata_rows, _read_source,
                         query_binding, encode_cursor, MAX_CURSOR_BYTES)
from . import thematic

SCHEMA = 'carr-selected-scope-index/1'
CURSOR = 'carr-selected-index-cursor/1'
TOKENIZER = "unicode61 remove_diacritics 0 categories 'L* N* Co M*'"
RANKING = 'scope-bm25-v1;bounded-parent-rrf60-v1;stable-source-id-v1'
MAX_SOURCE_CHARACTERS = 200_000
MAX_BATCH_WINDOWS = 500
_HEX = re.compile('[0-9a-f]{64}\Z')
_APP_ID = 0x43415253
_CREATE = (
    'CREATE TABLE index_state (id INTEGER PRIMARY KEY CHECK(id=1), generation TEXT NOT NULL, '
    'descriptor TEXT NOT NULL, snapshot TEXT NOT NULL, editions INTEGER NOT NULL, '
    'position TEXT NOT NULL, pages INTEGER NOT NULL, windows INTEGER NOT NULL, '
    'complete INTEGER NOT NULL CHECK(complete IN(0,1)), chain TEXT NOT NULL, native TEXT NOT NULL, '
    'previous TEXT NOT NULL)',
    'CREATE TABLE source (id INTEGER PRIMARY KEY, edition TEXT NOT NULL, ordinal INTEGER NOT NULL, '
    'metadata TEXT NOT NULL, raw_sha256 TEXT NOT NULL, text TEXT NOT NULL)',
    'CREATE INDEX source_order ON source(edition COLLATE BINARY,ordinal,id)',
    'CREATE VIRTUAL TABLE search_fts USING fts5(text,content=source,content_rowid=id,'
    'tokenize="' + TOKENIZER + '")',
    'CREATE TABLE vector_window (id INTEGER PRIMARY KEY, source INTEGER NOT NULL, '
    'start INTEGER NOT NULL, end INTEGER NOT NULL, identity TEXT UNIQUE NOT NULL, '
    'vector_sha256 TEXT NOT NULL)',
    'CREATE INDEX vector_window_source ON vector_window(source,id)',
)
_VECTOR_CREATE = 'CREATE VIRTUAL TABLE vectors USING vec0(embedding float[384] distance_metric=cosine)'


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _digest(value):
    return sha256(_canonical(value).encode('ascii')).hexdigest()


@dataclass(frozen=True)
class IndexLimits:
    max_pages: int = 2_000_000
    max_windows: int = 4_000_000
    max_bytes: int = 8 * 1024**3
    max_generations: int = 16

    def __post_init__(self):
        if (type(self.max_pages) is not int or not 1 <= self.max_pages <= 2_000_000
                or type(self.max_windows) is not int or not 1 <= self.max_windows <= 4_000_000
                or type(self.max_bytes) is not int or not 4 * 1024**2 <= self.max_bytes <= 8 * 1024**3
                or type(self.max_generations) is not int or not 1 <= self.max_generations <= 16):
            raise ValueError('Invalid selected-scope index limits.')


@dataclass(frozen=True)
class IndexStatus:
    generation: str
    snapshot: str
    scope_editions: int
    indexed_pages: int
    indexed_windows: int
    complete: bool
    # Last fully committed source: (edition ID, ordinal, immutable page ID).
    # A page is never partially covered or advanced past an oversized window.
    position: tuple | None
    total_pages: int = 0

    @property
    def status(self):
        return 'complete' if self.complete else 'partial'


@dataclass(frozen=True)
class IndexReset:
    deleted_generations: int
    deleted_files: int
    deleted_bytes: int
    complete: bool = True

    @property
    def status(self):
        return 'complete'


def reset(app, *, budget, expected_root=None):
    """Explicitly retire only the known derived namespace for this data folder.

    Preflight the whole namespace before deletion. This is cooperative local
    ownership, not permission to follow unknown or linked content. Ordinary
    source/catalog files and the independent embedding cache are never targets.
    """
    budget.check()
    library = checked_directory(app.root)
    if library != app.root or app.database != library / 'library.sqlite':
        raise ValueError('The selected library directory binding changed.')
    info = library.stat()
    binding = str(library), info.st_dev, info.st_ino
    if expected_root is not None and expected_root != binding:
        raise ValueError('The data folder changed after index-reset confirmation.')
    app._search_index_integrity = {}
    namespace = library / 'search-index'
    try:
        namespace.lstat()
    except FileNotFoundError:
        budget.check()
        # The last caller callback precedes this fresh no-callback authority
        # check; it cannot create a new namespace and obtain a clear verdict.
        checked_directory(library)
        fresh = library.stat()
        if (app.root != library or app.database != library / 'library.sqlite'
                or (str(library), fresh.st_dev, fresh.st_ino) != binding):
            raise ValueError('The confirmed index-reset directory changed.')
        try:
            namespace.lstat()
        except FileNotFoundError:
            return IndexReset(0, 0, 0)
        raise ValueError('Derived-index content appeared during reset.')
    checked_directory(namespace)
    owner = namespace.stat()
    owner_identity = owner.st_dev, owner.st_ino

    def current_root():
        budget.check()
        checked_directory(library)
        checked_directory(namespace)
        root_now, index_now = library.stat(), namespace.stat()
        if (app.root != library or app.database != library / 'library.sqlite'
                or (str(library), root_now.st_dev, root_now.st_ino) != binding
                or (index_now.st_dev, index_now.st_ino) != owner_identity):
            raise ValueError('The confirmed index-reset directory changed.')

    def file_signature(path):
        with _held_index(path, immutable=False) as (_, stamp):
            return stamp

    def plan():
        current_root()
        generations = []
        with os.scandir(namespace) as entries:
            for entry in entries:
                budget.check()
                path = Path(entry.path)
                if entry.name == '.carr-ingest-writer.lock':
                    lock = regular_file(path)
                    if lock.st_nlink != 1 or lock.st_size:
                        raise ValueError('The derived-index writer lock changed.')
                    continue
                if not _HEX.fullmatch(entry.name) or len(generations) >= 16:
                    raise ValueError('Unknown or excess derived-index content was preserved.')
                checked_directory(path)
                directory = path.stat()
                files = {}
                with os.scandir(path) as leaves:
                    for leaf in leaves:
                        budget.check()
                        if leaf.name not in ('checkpoint.json', 'index.sqlite3-journal', 'index.sqlite3'):
                            raise ValueError('Unknown derived-index content was preserved.')
                        files[leaf.name] = file_signature(Path(leaf.path))
                generations.append((path, (directory.st_dev, directory.st_ino), files))
        return tuple(sorted(generations, key=lambda row: row[0].name))

    deleted_generations = deleted_files = deleted_bytes = 0
    with exclusive_writer(namespace):
        planned = plan()
        try:
            for offset, (directory, identity, files) in enumerate(planned):
                # Detect any changed/new content before touching the next
                # generation; no wildcard cleanup or recursive removal occurs.
                if plan() != planned[offset:]:
                    raise ValueError('The derived-index reset selection changed.')
                for name in ('checkpoint.json', 'index.sqlite3-journal', 'index.sqlite3'):
                    if name not in files:
                        continue
                    budget.check()
                    current_root()
                    checked_directory(directory)
                    now = directory.stat()
                    if (now.st_dev, now.st_ino) != identity:
                        raise ValueError('A selected index directory changed.')
                    path = directory / name
                    if file_signature(path) != files[name]:
                        raise ValueError('A selected derived-index file changed.')
                    path.unlink()
                    deleted_files += 1
                    deleted_bytes += files[name][0][2]
                current_root()
                checked_directory(directory)
                now = directory.stat()
                if (now.st_dev, now.st_ino) != identity:
                    raise ValueError('A selected index directory changed.')
                # rmdir refuses a late unknown file; it never deletes that file.
                directory.rmdir()
                deleted_generations += 1
            if plan():
                raise ValueError('New derived-index content appeared during reset.')
            current_root()
            # current_root contains the final caller cancellation callback.
            # Nothing after this fresh bounded scan calls external observers.
            with os.scandir(namespace) as remaining:
                for entry in remaining:
                    if entry.name != '.carr-ingest-writer.lock':
                        raise ValueError('Derived-index content appeared during reset.')
                    lock = regular_file(Path(entry.path))
                    if lock.st_nlink != 1 or lock.st_size:
                        raise ValueError('The derived-index writer lock changed.')
        except BaseException as error:
            error.add_note(f'Derived-index reset removed {deleted_generations} generations and '
                           f'{deleted_files} known files before stopping; remaining files were not declared cleared.')
            raise
    return IndexReset(deleted_generations, deleted_files, deleted_bytes)


@dataclass(frozen=True)
class IndexedSearchPage(SearchPage):
    exhaustion: str = 'matching_sources'
    candidate_limit: int | None = None


def _model(app, semantic, budget):
    if not semantic:
        return None, None
    from ..semantic import OfflineSemanticRanker, APPROVED_MANIFEST, verify_model_bundle
    from ..semantic_cache import model_identity
    from .vector_index import runtime_identity
    if type(app.semantic_ranker) is not OfflineSemanticRanker:
        raise ValueError('Select the approved local semantic model before preparing this scope.')
    budget.check()
    verify_model_bundle(app.semantic_ranker.directory)
    budget.check()
    return dict(identity=model_identity(APPROVED_MANIFEST),
                window='minilm-128-complete-raw-window-v2',
                vectors='unit-f64-to-f32le384-v1'), runtime_identity(check=budget.check)


def _capture(app, workspace, filters, semantic, model, native, budget, limits):
    with app._search_read(workspace, budget.remaining(), budget.stopped) as (db, _):
        _, selected, params = _selection(Catalog(db, workspace), **filters)
        snapshot, editions = _scope_snapshot(db, selected, params, budget.check)
        count = db.execute('WITH selected AS (' + selected + ') '
            'SELECT count(*) FROM selected s JOIN active_page p ON p.workspace=s.workspace '
            'AND p.edition=s.id AND p.asset=s.asset', params).fetchone()[0]
        budget.check()
        if type(count) is not int or not 0 <= count <= limits.max_pages:
            raise ValueError('The selected scope exceeds the explicit index source budget.')
        options = dict(filters=filters, semantic=semantic, model=model, native=native,
            schema=SCHEMA, tokenizer=TOKENIZER, unicode=unicodedata.unidata_version,
            sqlite=sqlite3.sqlite_version, ranking=RANKING)
        binding = query_binding(app.root, app.database, workspace, 'selected-scope-index', options)
        descriptor = dict(binding=binding, snapshot=snapshot, editions=editions,
                          expected_pages=count, options=options)
        return dict(descriptor=descriptor, generation=_digest(descriptor),
                    snapshot=snapshot, editions=editions, expected_pages=count,
                    native=native, semantic=semantic)


def _same_scope(app, workspace, filters, scope, budget, limits):
    fresh = _capture(app, workspace, filters, scope['semantic'],
        scope['descriptor']['options']['model'], scope['native'], budget, limits)
    if fresh != scope:
        raise ValueError('The selected search scope changed. Prepare its current generation again.')
    return fresh


def _namespace(app, *, create=False):
    root = checked_directory(app.root)
    if root != app.root:
        raise ValueError('The library root spelling or identity changed.')
    path = root / 'search-index'
    if not create and not path.exists():
        raise ValueError('Prepare the selected search scope before indexed retrieval.')
    path = checked_directory(path, create=create)
    return path


def _usage(root, limits, check):
    """Bound every retained generation, including SQLite rollback journals."""
    total, generations = 0, 0
    with os.scandir(root) as entries:
        for entry in entries:
            check()
            path = Path(entry.path)
            if entry.name == '.carr-ingest-writer.lock':
                info = regular_file(path)
                if info.st_nlink != 1 or info.st_size:
                    raise ValueError('The index writer lock changed.')
                continue
            if not _HEX.fullmatch(entry.name):
                raise ValueError('Unrecognized content in the private search-index namespace.')
            checked_directory(path)
            generations += 1
            if generations > limits.max_generations:
                raise ValueError('The retained search-index generation budget is exhausted.')
            with os.scandir(path) as files:
                for leaf in files:
                    check()
                    if leaf.name not in ('index.sqlite3', 'index.sqlite3-journal', 'checkpoint.json'):
                        raise ValueError('Unrecognized content in a retained search generation.')
                    info = regular_file(Path(leaf.path))
                    if info.st_nlink != 1 or info.st_size < 0:
                        raise ValueError('Linked search-index files are refused.')
                    total += info.st_size
                    if total > limits.max_bytes:
                        raise ValueError('The retained search-index byte budget is exhausted.')
    check()
    return total, generations


def _schema_rows(db):
    return tuple(tuple(row) for row in db.execute(
        'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name LIMIT 64'))


def _expected_schema(semantic, native, check):
    db = sqlite3.connect(':memory:')
    try:
        if semantic:
            from .vector_index import load_extension
            load_extension(db, expected=native, check=check)
        for statement in _CREATE:
            db.execute(statement)
        if semantic:
            db.execute(_VECTOR_CREATE)
        rows = _schema_rows(db)
        if len(rows) >= 64:
            raise ValueError('The expected index schema exceeds its metadata admission budget.')
        return rows
    finally:
        db.close()


def _status(row):
    position = json.loads(row['position'])
    if position is not None:
        if (type(position) is not list or len(position) != 3
                or type(position[0]) is not str or not position[0] or len(position[0]) > 256
                or any(type(n) is not int or n < 1 for n in position[1:])):
            raise ValueError('The committed index position is invalid.')
        position = tuple(position)
    return IndexStatus(row['generation'], row['snapshot'], row['editions'],
                       row['pages'], row['windows'], bool(row['complete']), position,
                       json.loads(row['descriptor'])['expected_pages'])


def _state(db, scope, limits):
    rows = db.execute('SELECT * FROM index_state LIMIT 2').fetchall()
    if len(rows) != 1:
        raise ValueError('The selected index state is missing or ambiguous.')
    row = dict(rows[0])
    if (row['id'] != 1 or row['generation'] != scope['generation']
            or row['descriptor'] != _canonical(scope['descriptor'])
            or row['snapshot'] != scope['snapshot'] or row['editions'] != scope['editions']
            or row['native'] != _canonical(scope['native'])
            or type(row['pages']) is not int or not 0 <= row['pages'] <= limits.max_pages
            or type(row['windows']) is not int or not 0 <= row['windows'] <= limits.max_windows
            or type(row['complete']) is not int or row['complete'] not in (0, 1)
            or type(row['chain']) is not str or not _HEX.fullmatch(row['chain'])
            or (not scope['semantic'] and row['windows'] != 0)):
        raise ValueError('The selected index generation or coverage changed.')
    pages = db.execute('SELECT count(*) FROM source').fetchone()[0]
    windows = db.execute('SELECT count(*),coalesce(max(id),0) FROM vector_window').fetchone()
    if (pages != row['pages'] or tuple(windows) != (row['windows'], row['windows'])
            or row['pages'] > scope['expected_pages']
            or (row['complete'] and row['pages'] != scope['expected_pages'])):
        raise ValueError('The selected index coverage is incomplete or damaged.')
    if scope['semantic'] and db.execute('SELECT count(*) FROM vectors').fetchone()[0] != row['windows']:
        raise ValueError('The selected native index coverage is incomplete.')
    status = _status(row)
    if (status.indexed_pages == 0) != (status.position is None):
        raise ValueError('The committed index position differs from its coverage.')
    if status.position is not None:
        last = db.execute('SELECT metadata FROM source '
            'ORDER BY edition COLLATE BINARY DESC,ordinal DESC,id DESC LIMIT 1').fetchone()
        if last is None:
            raise ValueError('The committed index source is absent.')
        metadata = json.loads(last[0])
        if (metadata[2], metadata[5], metadata[0]) != status.position:
            raise ValueError('The committed index position skipped a source.')
    return row, status


@contextmanager
def _opened(root, scope, limits, budget, *, write=False):
    folder = root / scope['generation']
    exists = folder.exists()
    if not exists and not write:
        raise ValueError('Prepare the current selected-scope generation before indexed retrieval.')
    used, generations = _usage(root, limits, budget.check)
    if not exists and generations >= limits.max_generations:
        raise ValueError('The retained search-index generation budget is exhausted.')
    checked_directory(folder, create=write)
    namespace_identity = (root.stat().st_dev, root.stat().st_ino)
    directory_identity = (folder.stat().st_dev, folder.stat().st_ino)
    path = folder / 'index.sqlite3'
    if not path.exists():
        if not write:
            raise ValueError('The selected search index is missing.')
        with path.open('xb'):
            pass
    before = regular_file(path)
    if before.st_nlink != 1:
        raise ValueError('Linked search-index files are refused.')
    if write:
        seal = _checkpoint(path)
        if seal is not None and seal['complete']:
            write = False
    db = None
    with ExitStack() as held:
        if not write:
            held.enter_context(verified_reader(path, expected_identity=file_identity(before)))
        try:
            db = sqlite3.connect(path.as_uri() + ('?mode=rw' if write else '?mode=ro'),
                uri=True, timeout=0, isolation_level=None)
            db.row_factory = sqlite3.Row
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * 1024 * 1024)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 64 * 1024)
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA cache_size=-2048')
            db.execute('PRAGMA mmap_size=0')
            db.set_progress_handler(lambda: int(budget.stopped()), 1000)
            if scope['semantic']:
                from .vector_index import load_extension
                load_extension(db, expected=scope['native'], check=budget.check)
            schema = _schema_rows(db)
            expected = _expected_schema(scope['semantic'], scope['native'], budget.check)
            if not schema and write:
                # An interrupted first initialization can leave an empty private
                # SQLite file. No foreign nonempty schema is ever overwritten.
                db.execute('PRAGMA journal_mode=DELETE')
                db.execute('PRAGMA synchronous=FULL')
                db.execute('BEGIN IMMEDIATE')
                for statement in _CREATE:
                    db.execute(statement)
                if scope['semantic']:
                    db.execute(_VECTOR_CREATE)
                db.execute('PRAGMA application_id=' + str(_APP_ID))
                db.execute('PRAGMA user_version=1')
                db.execute('INSERT INTO index_state VALUES(1,?,?,?,?,?,0,0,0,?,?,?)',
                    (scope['generation'], _canonical(scope['descriptor']), scope['snapshot'],
                     scope['editions'], 'null', _digest(['empty', scope['generation']]),
                     _canonical(scope['native']), 'null'))
                db.commit()
                schema = _schema_rows(db)
            if (schema != expected or db.execute('PRAGMA application_id').fetchone()[0] != _APP_ID
                    or db.execute('PRAGMA user_version').fetchone()[0] != 1):
                raise ValueError('The selected search-index schema is not the current contract.')
            if db.execute('PRAGMA journal_mode').fetchone()[0].lower() != 'delete':
                raise ValueError('The search index uses an unreviewed SQLite journal mode.')
            if write:
                db.execute('PRAGMA synchronous=FULL')
            else:
                db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN' if not write else 'BEGIN IMMEDIATE')
            budget.check()
            yield db, path
            budget.check()
        except sqlite3.Error:
            budget.check()
            raise
        finally:
            primary = sys.exc_info()[1]
            try:
                if db is not None:
                    db.set_progress_handler(None, 0)
                    if db.in_transaction:
                        db.rollback()
                    db.close()
                after = regular_file(path)
                checked_directory(root)
                checked_directory(folder)
                if ((after.st_dev, after.st_ino) != (before.st_dev, before.st_ino)
                        or (root.stat().st_dev, root.stat().st_ino) != namespace_identity
                        or (folder.stat().st_dev, folder.stat().st_ino) != directory_identity):
                    raise ValueError('The owned search-index path changed during the operation.')
                _usage(root, limits, lambda: None)
            except BaseException as cleanup:
                if primary is None:
                    raise
                if cleanup is not primary:
                    primary.add_note('Search-index cleanup/check also failed: ' + type(cleanup).__name__)



_CHECKPOINT = 'carr-selected-index-checkpoint/1'
_CHECKPOINT_FIELDS = {'schema', 'generation', 'descriptor_sha256', 'pages', 'windows',
                      'complete', 'position', 'chain', 'previous_sha256'}
_SEAL_FIELDS = _CHECKPOINT_FIELDS | {'database_sha256', 'database_bytes'}


def _coverage(row):
    return dict(schema=_CHECKPOINT, generation=row['generation'],
        descriptor_sha256=sha256(row['descriptor'].encode('ascii')).hexdigest(),
        pages=row['pages'], windows=row['windows'], complete=bool(row['complete']),
        position=json.loads(row['position']), chain=row['chain'],
        previous_sha256=_digest(json.loads(row['previous'])))


def _checkpoint(path):
    from ..audio.jobs import read_json
    target = path.parent / 'checkpoint.json'
    if not target.exists():
        return None
    value = read_json(target, limit=16 * 1024)
    if (type(value) is not dict or set(value) != _SEAL_FIELDS or value['schema'] != _CHECKPOINT
            or any(type(value[key]) is not str or not _HEX.fullmatch(value[key])
                   for key in ('generation', 'descriptor_sha256', 'chain', 'previous_sha256'))
            or type(value['pages']) is not int or not 0 <= value['pages'] <= 2_000_000
            or type(value['windows']) is not int or not 0 <= value['windows'] <= 4_000_000
            or type(value['complete']) is not bool
            or type(value['database_bytes']) is not int or not 0 < value['database_bytes'] <= 8 * 1024**3
            or (value['complete'] and (type(value['database_sha256']) is not str
                                       or not _HEX.fullmatch(value['database_sha256'])))
            or (not value['complete'] and value['database_sha256'] is not None)):
        raise ValueError('The independent index checkpoint seal is invalid.')
    position = value['position']
    if position is not None and (type(position) is not list or len(position) != 3
            or type(position[0]) is not str or not position[0] or len(position[0]) > 256
            or any(type(n) is not int or n < 1 for n in position[1:])):
        raise ValueError('The independent checkpoint source position is invalid.')
    if (value['pages'] == 0) != (position is None):
        raise ValueError('The independent checkpoint position differs from its source coverage.')
    return value


@contextmanager
def _held_index(path, *, immutable):
    """Keep an actual descriptor identity on both sides of index admission.

    A partial index's current SQLite writer owns a read/write descriptor, so
    its metadata reader shares that existing writer. Completed query files
    use the existing deny-write verified_reader. No Windows creation-time
    surrogate is used for write freshness.
    """
    from ..audio.jobs import _open_json_file
    from ..native_file_metadata import stream_change_time
    before = regular_file(path)
    if before.st_nlink != 1:
        raise ValueError('Linked search-index files are refused.')
    identity = file_identity(before)
    manager = (verified_reader(path, expected_identity=identity) if immutable
               else _open_json_file(path))
    with manager as stream:
        opened = os.fstat(stream.fileno())
        if opened.st_nlink != 1 or file_identity(opened) != identity:
            raise ValueError('The index changed while its descriptor was opened.')
        native = stream_change_time(stream)
        stamp = identity, native
        try:
            yield stream, stamp
        finally:
            primary = sys.exc_info()[1]
            try:
                if (file_identity(os.fstat(stream.fileno())) != identity
                        or file_identity(regular_file(path)) != identity
                        or stream_change_time(stream) != native):
                    raise ValueError('The held index changed during integrity admission.')
            except BaseException as changed:
                if primary is None:
                    raise
                if changed is not primary:
                    primary.add_note('Index descriptor recheck also failed: ' + type(changed).__name__)


def _file_hash(stream, expected_bytes, check):
    digest, total = sha256(), 0
    stream.seek(0)
    while True:
        check()
        block = stream.read(1024 * 1024)
        if not block:
            break
        total += len(block)
        if total > expected_bytes:
            raise ValueError('The index grew while its completion digest was checked.')
        digest.update(block)
    check()
    if total != expected_bytes:
        raise ValueError('The index was truncated while its completion digest was checked.')
    return digest.hexdigest()


def _remember(app, path, stamp, seal):
    memo = getattr(app, '_search_index_integrity', None)
    if type(memo) is not dict:
        memo = {}
        app._search_index_integrity = memo
    memo[str(path)] = (stamp, _digest(seal))
    while len(memo) > 16:
        del memo[next(iter(memo))]


def _verify_ordered_chain(index, scope, row, check, *, previous=None):
    """Stream source and native rows; no per-source N+1 query or full text list."""
    from .vector_index import pack_vector
    import struct
    index.execute("INSERT INTO search_fts(search_fts,rank) VALUES('integrity-check',1)")
    sources = index.execute('SELECT id,edition,ordinal,metadata,raw_sha256,text FROM source '
                            'ORDER BY edition COLLATE BINARY,ordinal,id')
    vector_rows = (index.execute('SELECT w.id,w.source,w.start,w.end,w.identity,w.vector_sha256,v.embedding '
        'FROM vector_window w JOIN vectors v ON v.rowid=w.id ORDER BY w.id')
        if scope['semantic'] else None)
    chain, pages, windows, position = _digest(['empty', scope['generation']]), 0, 0, None
    prefix_seen = previous is None
    tail = []
    try:
        pending = next(vector_rows, None) if vector_rows is not None else None
        if previous is not None and previous['pages'] == 0:
            if (previous['windows'] != 0 or previous['position'] is not None or previous['chain'] != chain):
                raise ValueError('The previous checkpoint is not the actual empty prefix.')
            prefix_seen = True
        for source in sources:
            check()
            identity, edition, ordinal, encoded, raw_hash, text = tuple(source)
            metadata = json.loads(encoded)
            if (type(metadata) is not list or len(metadata) != 12
                    or metadata[0] != identity or metadata[2] != edition or metadata[5] != ordinal
                    or type(raw_hash) is not str or not _HEX.fullmatch(raw_hash)
                    or metadata[10] != raw_hash or type(text) is not str or '\x00' in text
                    or type(metadata[9]) is not int or not 0 <= metadata[9] <= MAX_SOURCE_CHARACTERS):
                raise ValueError('The committed source chain contains an invalid source.')
            descriptors, end = [], 0
            while pending is not None and pending[1] == identity:
                check()
                number, _, start, stop, key, vector_hash, vector = tuple(pending)
                expected_key = 'window-v1:' + sha256(repr((metadata[1], metadata[2],
                    metadata[3], str(identity), raw_hash, start, stop)).encode()).hexdigest()
                if (number != windows + 1 or type(start) is not int or type(stop) is not int
                        or start != end or not 0 <= start < stop <= metadata[9]
                        or key != expected_key or type(vector) is not bytes or len(vector) != 1536
                        or sha256(vector).hexdigest() != vector_hash
                        or pack_vector(struct.unpack('<384f', vector)) != vector):
                    raise ValueError('The committed native window chain is damaged or incomplete.')
                windows += 1
                end = stop
                if len(descriptors) >= MAX_BATCH_WINDOWS:
                    raise ValueError('A committed source exceeds its semantic window budget.')
                descriptors.append((key, vector_hash))
                pending = next(vector_rows, None)
            if scope['semantic'] and end != metadata[9]:
                raise ValueError('The committed semantic source has incomplete window coverage.')
            chain = _digest([chain, metadata, sha256(text.encode('utf-8')).hexdigest(), descriptors])
            pages += 1
            position = [edition, ordinal, identity]
            if previous is not None:
                if pages == previous['pages']:
                    if (windows != previous['windows'] or chain != previous['chain']
                            or position != previous['position']):
                        raise ValueError('The retained checkpoint prefix has changed.')
                    prefix_seen = True
                elif pages > previous['pages']:
                    if len(tail) >= 500:
                        raise ValueError('More than one unsealed source checkpoint is present.')
                    tail.append(tuple(metadata))
        check()
        if (pending is not None or pages != row['pages'] or windows != row['windows']
                or chain != row['chain'] or position != json.loads(row['position'])
                or not prefix_seen):
            raise ValueError('The committed search coverage chain is damaged or incomplete.')
        return tuple(tail)
    finally:
        sources.close()
        if vector_rows is not None:
            vector_rows.close()


def _write_checkpoint(app, index, path, scope, row, budget):
    """Publish only a verified own commit or a completely validated successor."""
    from ..audio.jobs import atomic_json
    coverage = _coverage(row)
    with _held_index(path, immutable=False) as (stream, stamp):
        size = os.fstat(stream.fileno()).st_size
        checksum = _file_hash(stream, size, budget.check) if row['complete'] else None
        seal = dict(coverage, database_sha256=checksum, database_bytes=size)
        budget.check()
        atomic_json(path.parent / 'checkpoint.json', seal)
        if _checkpoint(path) != seal:
            raise ValueError('The independent checkpoint did not read back exactly.')
        _remember(app, path, stamp, seal)
    return seal


def _admit_checkpoint(app, index, path, scope, row, budget, limits, *, query=False):
    """Validate an independent seal or one fully checked interrupted successor."""
    seal = _checkpoint(path)
    coverage = _coverage(row)
    immutable = bool(seal and seal['complete'])
    if query and (seal is None or not seal['complete'] or not row['complete']):
        raise ValueError('The selected index has no completed integrity seal. Resume preparation.')
    if immutable and coverage != {key: seal[key] for key in _CHECKPOINT_FIELDS}:
        raise ValueError('The completed index differs from its independent seal.')
    previous = None
    if seal is None:
        if (row['pages'] or row['windows'] or row['complete']
                or json.loads(row['previous']) is not None):
            raise ValueError('A nonempty checkpoint lost its independent seal; no content was adopted.')
    elif coverage != {key: seal[key] for key in _CHECKPOINT_FIELDS}:
        previous = {key: seal[key] for key in _CHECKPOINT_FIELDS}
        if (seal['complete'] or json.loads(row['previous']) != previous
                or not 0 <= row['pages'] - seal['pages'] <= 500
                or not 0 <= row['windows'] - seal['windows'] <= MAX_BATCH_WINDOWS
                or (row['pages'] == seal['pages'] and not row['complete'])):
            raise ValueError('The index is not exactly one interrupted successor checkpoint.')
    tail = ()
    with _held_index(path, immutable=immutable) as (stream, stamp):
        memo = getattr(app, '_search_index_integrity', {})
        remembered = memo.get(str(path)) if type(memo) is dict else None
        if (seal is not None and previous is None
                and remembered == (stamp, _digest(seal))):
            return seal, tail
        if immutable:
            size = os.fstat(stream.fileno()).st_size
            if (size != seal['database_bytes']
                    or _file_hash(stream, size, budget.check) != seal['database_sha256']):
                raise ValueError('The completed index file failed its independent SHA256 seal.')
        else:
            tail = _verify_ordered_chain(index, scope, row, budget.check, previous=previous)
        budget.check()
        if seal is not None and previous is None:
            if _checkpoint(path) != seal:
                raise ValueError('The independent checkpoint changed during admission.')
            _remember(app, path, stamp, seal)
    # The caller revalidates any interrupted successor's actual current raw
    # sources before invoking _write_checkpoint. Unknown content is not sealed.
    return (None if seal is None or previous is not None else seal), tail


def _validate_recovered_tail(app, workspace, filters, scope, index, metadata, budget, limits):
    if not metadata:
        _same_scope(app, workspace, filters, scope, budget, limits)
        return
    from ..citations.anchors import Identity
    if sum(row[9] for row in metadata) > 5_000_000:
        raise ValueError('The interrupted checkpoint exceeds its original character budget.')
    _same_scope(app, workspace, filters, scope, budget, limits)
    with app._search_read(workspace, budget.remaining(), budget.stopped) as (db, _):
        _, selected, params = _selection(Catalog(db, workspace), **filters)
        current = _current_rows(db, selected, params, [row[0] for row in metadata], budget.check)
        checked_assets = {}
        for row in metadata:
            budget.check()
            if current[row[0]] != row:
                raise ValueError('An interrupted index source is no longer current.')
            raw, hit, _ = _read_source(db, row, workspace, budget.check)
            normalized = index.execute('SELECT text FROM source WHERE id=?', (row[0],)).fetchone()
            if normalized is None or normalized[0] != unicodedata.normalize('NFC', raw):
                raise ValueError('An interrupted index source differs from its raw original.')
            app._retained_source(db, workspace, Identity(workspace, hit['edition_id'],
                hit['asset_sha256'], hit['revision_id']), checked_assets=checked_assets,
                cancelled=budget.stopped)


def _reserve_write(index, path, root, limits, budget):
    used, _ = _usage(root, limits, budget.check)
    actual = regular_file(path).st_size
    other = max(0, used - actual)
    available = (limits.max_bytes - other) // 2
    if actual > available:
        raise ValueError('Insufficient bounded space for an atomic index checkpoint.')
    page_size = index.execute('PRAGMA page_size').fetchone()[0]
    maximum = available // page_size
    if index.execute('PRAGMA max_page_count=' + str(maximum)).fetchone()[0] > maximum:
        raise ValueError('The index file exceeds the selected disk budget.')


def _batch(app, workspace, filters, scope, position, page_budget, character_budget, budget):
    from ..citations.anchors import Identity
    from .semantic_windows import source_windows
    items, characters, window_count, more = [], 0, 0, False
    with app._search_read(workspace, budget.remaining(), budget.stopped) as (db, _):
        _, selected, params = _selection(Catalog(db, workspace), **filters)
        snapshot, _ = _scope_snapshot(db, selected, params, budget.check)
        if snapshot != scope['snapshot']:
            raise ValueError('The selected scope changed before the next checkpoint.')
        checked_assets = {}
        cursor = _metadata_rows(db, selected, params,
            (*position, None) if position is not None else None, page_budget)
        try:
            for row in cursor:
                budget.check()
                if len(items) >= page_budget:
                    more = True
                    break
                if type(row[9]) is not int or not 0 <= row[9] <= MAX_SOURCE_CHARACTERS:
                    raise ValueError('A source exceeds the explicit per-page index text budget.')
                if characters + row[9] > character_budget:
                    if not items:
                        raise ValueError('This source requires a larger bounded checkpoint character budget.')
                    more = True
                    break
                raw, hit, work = _read_source(db, row, workspace, budget.check)
                identity = Identity(workspace, hit['edition_id'], hit['asset_sha256'], hit['revision_id'])
                app._retained_source(db, workspace, identity, checked_assets=checked_assets,
                                     cancelled=budget.stopped)
                spans = (source_windows(app.semantic_ranker.tokenizer, raw,
                         max_windows=MAX_BATCH_WINDOWS, check=budget.check)
                         if scope['semantic'] and raw else ())
                if window_count + len(spans) > MAX_BATCH_WINDOWS:
                    more = True
                    break
                windows = []
                for start, end in spans:
                    locator = 'window-v1:' + sha256(repr((workspace, hit['edition_id'],
                        hit['revision_id'], str(hit['page_id']), hit['raw_text_sha256'],
                        start, end)).encode()).hexdigest()
                    windows.append(dict(start=start, end=end, identity=locator,
                        key=(workspace, hit['edition_id'], hit['revision_id'], locator)))
                items.append(dict(metadata=tuple(row), raw=raw, hit=hit, work=work,
                                  text=unicodedata.normalize('NFC', raw), windows=windows))
                characters += len(raw)
                window_count += len(spans)
        finally:
            cursor.close()
    return items, not more


def _current_rows(db, selected, params, identities, check):
    rows = {}
    ordered = sorted(set(identities))
    for start in range(0, len(ordered), 400):
        check()
        ids = ordered[start:start + 400]
        values = dict(params)
        values.update(('id' + str(i), value) for i, value in enumerate(ids))
        names = ','.join(':id' + str(i) for i in range(len(ids)))
        cursor = db.execute('WITH selected AS (' + selected + ') '
            'SELECT p.id,p.workspace,p.edition,p.revision,p.asset,p.ordinal,p.physical,'
            'p.printed,p.verified,length(p.raw),p.digest,s.work '
            'FROM selected s JOIN active_page p ON p.workspace=s.workspace '
            'AND p.edition=s.id AND p.asset=s.asset WHERE p.id IN (' + names + ')', values)
        try:
            for row in cursor:
                check()
                if row[0] in rows:
                    raise ValueError('Ambiguous selected source identity.')
                rows[row[0]] = tuple(row)
        finally:
            cursor.close()
    if set(rows) != set(ordered):
        raise ValueError('An indexed source left the current selected scope.')
    return rows


def _validate_items(app, workspace, filters, scope, items, budget, limits):
    from ..citations.anchors import Identity
    _same_scope(app, workspace, filters, scope, budget, limits)
    with app._search_read(workspace, budget.remaining(), budget.stopped) as (db, _):
        _, selected, params = _selection(Catalog(db, workspace), **filters)
        rows = _current_rows(db, selected, params, [item['metadata'][0] for item in items], budget.check)
        checked_assets = {}
        for item in items:
            budget.check()
            if rows[item['metadata'][0]] != item['metadata']:
                raise ValueError('An indexed source changed before checkpoint commit.')
            raw, hit, _ = _read_source(db, rows[item['metadata'][0]], workspace, budget.check)
            if raw != item['raw']:
                raise ValueError('The original source text changed before checkpoint commit.')
            identity = Identity(workspace, hit['edition_id'], hit['asset_sha256'], hit['revision_id'])
            app._retained_source(db, workspace, identity, checked_assets=checked_assets,
                                 cancelled=budget.stopped)


def prepare(app, workspace, *, semantic=False, filters, page_budget=32,
            character_budget=5_000_000, budget, on_progress=None, limits=None,
            expected_generation=None):
    limits = limits or IndexLimits()
    if (type(limits) is not IndexLimits or type(semantic) is not bool
            or type(page_budget) is not int or not 1 <= page_budget <= 500
            or type(character_budget) is not int or not 1 <= character_budget <= 5_000_000
            or (on_progress is not None and not callable(on_progress))
            or (expected_generation is not None and (type(expected_generation) is not str
                                                     or not _HEX.fullmatch(expected_generation)))):
        raise ValueError('Invalid selected-scope checkpoint operation.')
    budget.check()
    model, native = _model(app, semantic, budget)
    scope = _capture(app, workspace, filters, semantic, model, native, budget, limits)
    if expected_generation is not None and scope['generation'] != expected_generation:
        raise ValueError('The selected scope changed between checkpoints. Start its new preparation explicitly.')
    root = _namespace(app, create=True)
    items = []
    with exclusive_writer(root):
        with _opened(root, scope, limits, budget, write=True) as (index, path):
            row, status = _state(index, scope, limits)
            seal, recovered = _admit_checkpoint(app, index, path, scope, row, budget, limits)
            if seal is None:
                _validate_recovered_tail(app, workspace, filters, scope, index, recovered, budget, limits)
                seal = _write_checkpoint(app, index, path, scope, row, budget)
            # Inference occurs after the derived transaction is released.
            # The existing local namespace owner still prevents another
            # application writer from interleaving index checkpoints.
            index.rollback()
            if not status.complete:
                items, exhausted = _batch(app, workspace, filters, scope, status.position,
                    page_budget, character_budget, budget)
                windows = [(item, window) for item in items for window in item['windows']]
                if status.indexed_windows + len(windows) > limits.max_windows:
                    raise ValueError('The complete selected-scope window budget is exhausted.')
                if semantic and windows:
                    vectors = app.semantic_ranker.embed_current(
                        [(window['key'], item['raw'][window['start']:window['end']])
                         for item, window in windows],
                        cancelled=budget.stopped, timeout=budget.remaining(), cache=app.semantic_cache)
                    if len(vectors) != len(windows):
                        raise ValueError('The model returned incomplete checkpoint vectors.')
                    from .vector_index import pack_vector
                    for (_, window), vector in zip(windows, vectors, strict=True):
                        window['vector'] = pack_vector(vector)
                        window['vector_sha256'] = sha256(window['vector']).hexdigest()
                _validate_items(app, workspace, filters, scope, items, budget, limits)
                if _model(app, semantic, budget) != (model, native):
                    raise ValueError('The selected model or vector runtime changed before commit.')
                index.execute('BEGIN IMMEDIATE')
                current, _ = _state(index, scope, limits)
                if current != row:
                    raise ValueError('The selected index checkpoint changed concurrently.')
                second_seal, recovered = _admit_checkpoint(
                    app, index, path, scope, current, budget, limits)
                if recovered or second_seal != seal:
                    raise ValueError('The independent checkpoint changed during source preparation.')
                _reserve_write(index, path, root, limits, budget)
                chain = row['chain']
                next_window = status.indexed_windows
                for item in items:
                    budget.check()
                    source = item['metadata'][0]
                    index.execute('INSERT INTO source VALUES(?,?,?,?,?,?)',
                        (source, item['metadata'][2], item['metadata'][5], _canonical(item['metadata']),
                         item['hit']['raw_text_sha256'], item['text']))
                    index.execute('INSERT INTO search_fts(rowid,text) VALUES(?,?)', (source, item['text']))
                    for window in item['windows']:
                        next_window += 1
                        index.execute('INSERT INTO vector_window VALUES(?,?,?,?,?,?)',
                            (next_window, source, window['start'], window['end'],
                             window['identity'], window['vector_sha256']))
                        index.execute('INSERT INTO vectors(rowid,embedding) VALUES(?,?)',
                                      (next_window, window['vector']))
                    chain = _digest([chain, item['metadata'],
                        sha256(item['text'].encode('utf-8')).hexdigest(),
                        [(w['identity'], w['vector_sha256']) for w in item['windows']]])
                pages = status.indexed_pages + len(items)
                if exhausted and pages != scope['expected_pages']:
                    raise ValueError('The checkpoint did not cover every selected source.')
                position = ((items[-1]['metadata'][2], items[-1]['metadata'][5],
                             items[-1]['metadata'][0]) if items else status.position)
                if exhausted:
                    index.execute("INSERT INTO search_fts(search_fts,rank) VALUES('integrity-check',1)")
                previous = {key: seal[key] for key in _CHECKPOINT_FIELDS}
                index.execute('UPDATE index_state SET position=?,pages=?,windows=?,complete=?,chain=?,previous=? WHERE id=1',
                    (_canonical(position), pages, next_window, int(exhausted), chain, _canonical(previous)))
                committed, status = _state(index, scope, limits)
                budget.check()
                index.commit()
                # SQLite data/cursor commit is durable before independent seal
                # publication. An interrupted publication is exactly one
                # successor of the prior seal, and is fully revalidated on
                # resume before any new append.
                index.execute('BEGIN IMMEDIATE')
                after, _ = _state(index, scope, limits)
                if after != committed:
                    raise ValueError('The own committed checkpoint changed before sealing.')
                seal = _write_checkpoint(app, index, path, scope, committed, budget)
                index.rollback()
            _same_scope(app, workspace, filters, scope, budget, limits)
            if on_progress is not None:
                on_progress(status)
            budget.check()
            # Observer code may change the selected library or a just-indexed
            # retained original. Its original exception is never replaced;
            # a returning observer receives no authority exemption either.
            _validate_items(app, workspace, filters, scope, items, budget, limits)
        _same_scope(app, workspace, filters, scope, budget, limits)
    return status


def _decode(value):
    from base64 import b64decode
    if type(value) is not str or not 0 < len(value) <= MAX_CURSOR_BYTES * 2:
        raise ValueError('Invalid indexed-search continuation.')
    try:
        raw = b64decode(value.encode('ascii'), altchars=b'-_', validate=True)
        if len(raw) > MAX_CURSOR_BYTES:
            raise ValueError('oversized')
        def unique(pairs):
            result = {}
            for key, item in pairs:
                if key in result:
                    raise ValueError('duplicate')
                result[key] = item
            return result
        row = json.loads(raw, object_pairs_hook=unique)
        if (type(row) is not dict or set(row) != {
                'schema', 'binding', 'generation', 'index_identity', 'offset', 'pool', 'display'}
                or row['schema'] != CURSOR
                or any(type(row[key]) is not str or not _HEX.fullmatch(row[key])
                       for key in ('binding', 'generation'))
                or type(row['index_identity']) is not list or len(row['index_identity']) != 5
                or any(type(n) is not int for n in row['index_identity'])
                or type(row['offset']) is not int or not 0 <= row['offset'] <= 2_000_000
                or (row['pool'] is not None and (type(row['pool']) is not str
                                                or not _HEX.fullmatch(row['pool'])))):
            raise ValueError('shape')
        display = row['display']
        if display is not None and (type(display) is not list or len(display) != 5
                or any(type(v) is not str or not v or len(v) > 256 for v in display[:2])
                or any(type(v) is not int for v in display[2:])
                or display[2] < 1 or not 0 <= display[3] < display[4]):
            raise ValueError('display')
        return row
    except (ValueError, TypeError, UnicodeError, RecursionError, KeyError) as exc:
        raise ValueError('Invalid indexed-search continuation.') from exc


def _lexical(index, match, limit, offset, check):
    if not match:
        return ()
    rows = index.execute('SELECT rowid,bm25(search_fts) AS score FROM search_fts '
        'WHERE search_fts MATCH ? ORDER BY score,rowid LIMIT ? OFFSET ?', (match, limit, offset))
    result = []
    try:
        for row in rows:
            check()
            if (type(row[0]) is not int or row[0] < 1
                    or type(row[1]) not in (int, float) or not math.isfinite(row[1])):
                raise ValueError('Invalid scoped BM25 candidate.')
            result.append((row[0], float(row[1])))
    finally:
        rows.close()
    if len(result) > limit or len({row[0] for row in result}) != len(result):
        raise ValueError('Ambiguous scoped BM25 candidate pool.')
    return tuple(result)


def _index_metadata(index, identities, check):
    result = {}
    for identity in identities:
        check()
        row = index.execute('SELECT metadata,raw_sha256 FROM source WHERE id=?', (identity,)).fetchone()
        if row is None:
            raise ValueError('The indexed candidate source is missing.')
        metadata = json.loads(row[0])
        if (type(metadata) is not list or len(metadata) != 12 or metadata[0] != identity
                or metadata[10] != row[1] or type(row[1]) is not str or not _HEX.fullmatch(row[1])):
            raise ValueError('Invalid indexed candidate source metadata.')
        result[identity] = tuple(metadata)
    return result


def _semantic_pool(index, path, scope, vector, candidate_limit, threshold, budget):
    from .vector_index import query_native
    rows, native_digest = query_native(path, generation=scope['generation'],
        native=scope['native'], vector=vector, limit=candidate_limit, budget=budget)
    ranking, windows = [], {}
    for identity, distance in rows:
        budget.check()
        window = index.execute('SELECT source,start,end,identity,vector_sha256 '
                               'FROM vector_window WHERE id=?', (identity,)).fetchone()
        stored = index.execute('SELECT embedding FROM vectors WHERE rowid=?', (identity,)).fetchone()
        if (window is None or stored is None or type(stored[0]) is not bytes
                or len(stored[0]) != 384 * 4 or sha256(stored[0]).hexdigest() != window[4]
                or type(window[0]) is not int or window[0] < 1
                or type(window[1]) is not int or type(window[2]) is not int
                or not 0 <= window[1] < window[2] <= MAX_SOURCE_CHARACTERS
                or type(window[3]) is not str or not window[3].startswith('window-v1:')):
            raise ValueError('The native candidate window or vector has changed.')
        if 1.0 - distance >= threshold and window[0] not in windows:
            ranking.append(window[0])
            windows[window[0]] = tuple(window)
    return tuple(ranking), windows, native_digest


def search(app, workspace, query, *, mode='thematic', filters, cursor=None, limit=100,
           candidate_limit=2048, budget, result_mode=None, authorized_topic=None,
           on_status=None, limits=None):
    """Read a complete current index, then reauthorize/materialize current raw sources.

    Pure BM25 continues through every matching source. Semantic retrieval is
    explicitly a bounded candidate-union RRF ranking. Its exhaustion field
    denotes that pool, not exhaustive semantic matching of the entire corpus.
    """
    limits = limits or IndexLimits()
    if (type(limits) is not IndexLimits or mode not in ('thematic', 'semantic')
            or type(limit) is not int or not 1 <= limit <= 100
            or type(candidate_limit) is not int or not 1 <= candidate_limit <= 2048
            or result_mode not in (None, 'short', 'thematic')
            or (on_status is not None and not callable(on_status))):
        raise ValueError('Invalid indexed-search operation or candidate budget.')
    budget.check()
    groups = thematic._groups(query)
    if type(query) is not str or not query.strip():
        raise ValueError('Choose a nonblank indexed-search query.')
    match = ' AND '.join('(' + ' OR '.join(map(thematic._quote, group)) + ')' for group in groups)
    semantic = mode == 'semantic'
    model, native = _model(app, semantic, budget)
    scope = _capture(app, workspace, filters, semantic, model, native, budget, limits)
    root = _namespace(app)
    previous = _decode(cursor) if cursor is not None else None
    threshold = app.semantic_ranker.minimum_similarity if semantic else None
    options = dict(mode=mode, filters=filters, result_mode=result_mode, topic=authorized_topic,
        generation=scope['generation'], ranking=RANKING,
        candidate_limit=candidate_limit if semantic else None, threshold=threshold, limit=limit)
    binding = query_binding(app.root, app.database, workspace, query, options)
    if previous is not None and (previous['binding'] != binding
            or previous['generation'] != scope['generation']):
        raise ValueError('Indexed-search scope, model, query or ranking options changed.')
    offset = previous['offset'] if previous is not None else 0
    vector = None
    if semantic and groups:
        vectors = app.semantic_ranker.embed_current(query=query, cancelled=budget.stopped,
            timeout=budget.remaining(), cache=app.semantic_cache)
        if len(vectors) != 1:
            raise ValueError('The selected model returned an invalid query vector.')
        vector = vectors[0]
    with _opened(root, scope, limits, budget) as (index, path):
        current_state, status = _state(index, scope, limits)
        _admit_checkpoint(app, index, path, scope, current_state, budget, limits, query=True)
        if not status.complete:
            raise ValueError('The selected search index is incomplete. Continue preparation first.')
        identity = list(file_identity(regular_file(path)))
        if previous is not None and previous['index_identity'] != identity:
            raise ValueError('The completed index file changed. Start a new indexed search.')
        lexical = _lexical(index, match, candidate_limit if semantic else limit + 1,
                           0 if semantic else offset, budget.check)
        window_spans, native_digest, pool_digest = {}, None, None
        if semantic:
            semantic_ids = ()
            if groups:
                semantic_ids, window_spans, native_digest = _semantic_pool(
                    index, path, scope, vector, candidate_limit, threshold, budget)
            lexical_ids = [row[0] for row in lexical]
            candidate_ids = sorted(set(lexical_ids) | set(semantic_ids))
            from ._vendor.rifflux.rrf import rrf_fuse
            scores = rrf_fuse({'lexical': [str(value) for value in lexical_ids],
                               'semantic': [str(value) for value in semantic_ids]}, k=60)
            ranked = sorted(((int(key), value) for key, value in scores.items()),
                            key=lambda row: (-row[1], row[0]))
            pool_digest = _digest(dict(generation=scope['generation'], native=native_digest,
                lexical=lexical, semantic=semantic_ids, ranking=ranked, options=options))
            if previous is not None and previous['pool'] != pool_digest:
                raise ValueError('The ordered indexed candidate pool changed. Start a new search.')
            if offset > len(ranked):
                raise ValueError('The indexed candidate continuation is outside its pool.')
            chosen = [row[0] for row in ranked[offset:offset + limit]]
            more = offset + len(chosen) < len(ranked)
        else:
            if previous is not None and previous['pool'] is not None:
                raise ValueError('This is not a matching-source continuation.')
            if offset > scope['expected_pages']:
                raise ValueError('The indexed source continuation is outside its scope.')
            chosen = [row[0] for row in lexical[:limit]]
            candidate_ids = list(chosen)
            more = len(lexical) > limit
        metadata = _index_metadata(index, candidate_ids, budget.check)
        ordering = ('Whole selected-scope BM25, then immutable source ID; continuation visits all matching sources.'
            if not semantic else 'Whole-scope top-' + str(candidate_limit) +
            ' lexical and native-vector pools, parent-source RRF60; completion exhausts this candidate union only.')
        if on_status is not None:
            on_status(ordering)
        with app._search_read(workspace, budget.remaining(), budget.stopped) as (db, _):
            if authorized_topic is not None:
                from ..research.topic_tree import TopicTree
                TopicTree(db, workspace)._visible(authorized_topic)
            _, selected, params = _selection(Catalog(db, workspace), **filters)
            signature, editions = _scope_snapshot(db, selected, params, budget.check)
            if signature != scope['snapshot'] or editions != scope['editions']:
                raise ValueError('The selected scope changed during indexed ranking.')
            current = _current_rows(db, selected, params, candidate_ids, budget.check)
            if current != metadata:
                raise ValueError('An indexed candidate no longer has its current source identity.')
            # Validate every admitted ranking locator before publishing any
            # result. Only the requested <=100 raw sources are materialized.
            lexical_ids = {row[0] for row in lexical}
            hits = []
            for source in chosen:
                budget.check()
                raw, hit, _ = _read_source(db, current[source], workspace, budget.check)
                stored = index.execute('SELECT text FROM source WHERE id=?', (source,)).fetchone()
                if stored is None or unicodedata.normalize('NFC', raw) != stored[0]:
                    raise ValueError('The indexed text differs from the current source.')
                start, end = 0, len(raw)
                if semantic and source not in lexical_ids:
                    window = window_spans[source]
                    start, end = window[1:3]
                    expected_window = 'window-v1:' + sha256(repr((workspace, hit['edition_id'],
                        hit['revision_id'], str(source), hit['raw_text_sha256'], start, end)).encode()).hexdigest()
                    if window[3] != expected_window or not 0 <= start < end <= len(raw):
                        raise ValueError('The semantic window differs from its current raw source.')
                if not raw or not 0 <= start < end <= len(raw):
                    raise ValueError('The index returned an empty source result.')
                matched = tuple(variant for group in groups for variant in group
                    if source in lexical_ids and index.execute(
                        'SELECT 1 FROM search_fts WHERE rowid=? AND search_fts MATCH ?',
                        (source, thematic._quote(variant))).fetchone())
                hit.update(start=start, end=end, raw_quote=raw[start:end], matched_terms=matched,
                    reason=('Selected-scope top-' + str(candidate_limit) +
                        ' lexical/vector candidate fusion (RRF); not semantic verification.'
                        if semantic else 'Whole selected-scope BM25; not semantic verification.'))
                hits.append(hit)
            results, selections = app._materialize_search(db, workspace, hits, budget,
                query=query, mode=mode, collection=filters.get('collection'), result_mode=result_mode,
                previous_display=previous['display'] if previous else None)
        _same_scope(app, workspace, filters, scope, budget, limits)
        if _model(app, semantic, budget) != (model, native):
            raise ValueError('The selected model or vector runtime changed during retrieval.')
        next_cursor = None
        if more:
            display = previous['display'] if previous else None
            if results:
                last = selections[results[-1].ref]
                display = [last.edition, last.revision, last.ordinal, last.start, last.end]
            next_cursor = encode_cursor(dict(schema=CURSOR, binding=binding,
                generation=scope['generation'], index_identity=identity,
                offset=offset + len(chosen), pool=pool_digest, display=display))
        budget.check()
        return IndexedSearchPage(tuple(results), next_cursor, len(chosen), scope['editions'],
            ordering, 'candidate_pool' if semantic else 'matching_sources',
            candidate_limit if semantic else None), selections
