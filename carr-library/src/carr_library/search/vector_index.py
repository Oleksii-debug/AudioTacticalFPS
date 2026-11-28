"""Pinned optional sqlite-vec execution through the current owned process family.

Only numeric candidate IDs/distances cross the child boundary. A native error,
hard timeout or cancellation is never converted to lexical success. Source
authorization and quotations remain in the parent LibraryApp operation.
"""
from base64 import b64decode, b64encode
from contextlib import ExitStack
from hashlib import sha256
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import struct
import sys
from tempfile import TemporaryDirectory, TemporaryFile, gettempdir
import time

from ..audio.jobs import checked_directory, file_identity, regular_file, verified_reader

VERSION = '0.1.9'
CONTRACT = 'sqlite-vec/0.1.9:cosine-f32le384:knn-plus-one:scalar-cutoff-tie:id-asc/1'
DIMENSIONS = 384
MAX_CANDIDATES = 2048
MAX_REQUEST = 32 * 1024
MAX_REPLY = 256 * 1024
MAX_LOG = 32 * 1024
_PACK = struct.Struct('<384f')
_HEX = re.compile('[0-9a-f]{64}\Z')


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(',', ':'), allow_nan=False).encode('ascii')


def _hash(value):
    if type(value) is not str or not _HEX.fullmatch(value):
        raise ValueError('An exact index SHA256 identity is required.')
    return value


def pack_vector(values):
    values = tuple(values)
    if (len(values) != DIMENSIONS or any(type(v) not in (int, float) or not math.isfinite(v)
                                         for v in values)
            or not math.isclose(math.hypot(*values), 1.0, rel_tol=1e-5, abs_tol=1e-5)):
        raise ValueError('A finite unit 384-dimensional vector is required.')
    raw = _PACK.pack(*values)
    rounded = _PACK.unpack(raw)
    if (not all(map(math.isfinite, rounded))
            or not math.isclose(math.hypot(*rounded), 1.0, rel_tol=1e-5, abs_tol=1e-5)):
        raise ValueError('The native float32 vector is invalid.')
    return raw


def _file_digest(path, check):
    info = regular_file(path)
    if info.st_nlink != 1 or not 0 < info.st_size <= 64 * 1024 * 1024:
        raise ValueError('The selected native vector runtime must be a bounded unlinked file.')
    digest = sha256()
    with verified_reader(path, expected_identity=file_identity(info)) as stream:
        while True:
            check()
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    check()
    return digest.hexdigest()


def runtime_identity(*, check=lambda: None):
    """Bind the installed optional runtime; never acquire or download it."""
    check()
    if importlib.metadata.version('sqlite-vec') != VERSION:
        raise ValueError('Install the explicitly selected sqlite-vec 0.1.9 extra.')
    import sqlite_vec
    module = Path(sqlite_vec.__file__).absolute()
    root = checked_directory(module.parent)
    if module.parent != root or module.name != '__init__.py':
        raise ValueError('The native vector Python package origin is not canonical.')
    base = Path(sqlite_vec.loadable_path()).absolute()
    if base.parent != root:
        raise ValueError('The native vector library is outside its installed package.')
    suffix = '.dll' if os.name == 'nt' else ('.dylib' if sys.platform == 'darwin' else '.so')
    choices = (base,) if base.suffix == suffix else (base, Path(str(base) + suffix))
    existing = [path for path in choices if path.exists()]
    if len(existing) != 1:
        raise ValueError('Choose one installed native vector library.')
    binary = existing[0]
    result = dict(version=VERSION, contract=CONTRACT,
                  python_sha256=_file_digest(module, check),
                  binary_sha256=_file_digest(binary, check))
    check()
    return result


def load_extension(db, *, expected=None, check=lambda: None):
    before = runtime_identity(check=check)
    if expected is not None and before != expected:
        raise ValueError('The selected vector runtime changed; prepare the scope again.')
    import sqlite_vec
    db.enable_load_extension(True)
    try:
        sqlite_vec.load(db)
    finally:
        db.enable_load_extension(False)
    actual = db.execute('SELECT vec_version()').fetchone()
    if actual is None or tuple(actual) not in ((VERSION,), ('v' + VERSION,)):
        raise ValueError('The loaded native vector version differs from its package.')
    if runtime_identity(check=check) != before:
        raise ValueError('The native vector runtime changed while it was loaded.')
    check()
    return before


def _rows(rows, maximum):
    result, seen = [], set()
    for row in rows:
        if (not isinstance(row, (list, tuple)) or len(row) != 2
                or type(row[0]) is not int or row[0] < 1 or row[0] in seen
                or type(row[1]) not in (int, float) or not math.isfinite(row[1])
                or not -1e-5 <= row[1] <= 2.00001):
            raise ValueError('Invalid native candidate identity or distance.')
        seen.add(row[0])
        result.append((row[0], float(row[1])))
        if len(result) > maximum:
            raise ValueError('Native candidate output exceeds its limit.')
    if result != sorted(result, key=lambda row: (row[1], row[0])):
        raise ValueError('Native candidate order changed.')
    return tuple(result)


def _limits(timeout):
    try:
        import resource
    except ImportError:
        return
    # Windows is bounded by the actual current Job/process owner and deadline;
    # these additional POSIX limits are not claimed on Windows.
    for key, value in ((resource.RLIMIT_AS, 3 * 1024**3),
                       (resource.RLIMIT_CPU, max(1, math.ceil(timeout)))):
        _, hard = resource.getrlimit(key)
        limit = value if hard == resource.RLIM_INFINITY else min(value, hard)
        resource.setrlimit(key, (limit, limit))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _child(request):
    if (type(request) is not dict or set(request) != {
            'schema', 'database', 'identity', 'generation', 'native', 'query', 'limit', 'timeout'}
            or request['schema'] != 'carr-native-index-request/1'
            or type(request['database']) is not str
            or type(request['identity']) is not list or len(request['identity']) != 5
            or any(type(n) is not int for n in request['identity'])
            or type(request['limit']) is not int or not 1 <= request['limit'] <= MAX_CANDIDATES
            or type(request['timeout']) not in (int, float)
            or not 0 < request['timeout'] <= 60):
        raise ValueError('Invalid native index request.')
    _hash(request['generation'])
    query = b64decode(request['query'].encode('ascii'), validate=True)
    if len(query) != _PACK.size or pack_vector(_PACK.unpack(query)) != query:
        raise ValueError('Invalid native query vector.')
    path = Path(request['database'])
    if not path.is_absolute() or checked_directory(path.parent) != path.parent:
        raise ValueError('A canonical local index path is required.')
    if regular_file(path).st_nlink != 1:
        raise ValueError('Linked indexes cannot be queried.')
    deadline = time.monotonic() + request['timeout']
    _limits(request['timeout'])
    stopped = False

    def check():
        nonlocal stopped
        stopped = stopped or time.monotonic() >= deadline
        if stopped:
            raise TimeoutError('Native index query timed out.')

    def interrupt():
        nonlocal stopped
        stopped = stopped or time.monotonic() >= deadline
        return int(stopped)

    # Hold the exact completed file through extension loading and native scans.
    with verified_reader(path, expected_identity=tuple(request['identity'])):
        db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=0,
                             isolation_level=None)
        try:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * 1024 * 1024)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 64 * 1024)
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA cache_size=-2048')
            db.execute('PRAGMA mmap_size=0')
            load_extension(db, expected=request['native'], check=check)
            db.execute('PRAGMA query_only=ON')
            db.set_progress_handler(interrupt, 1000)
            db.execute('BEGIN')
            state = db.execute('SELECT generation,complete,windows,native FROM index_state WHERE id=1').fetchone()
            if (state is None or state[0] != request['generation'] or state[1] != 1
                    or type(state[2]) is not int or not 0 <= state[2] <= 4_000_000
                    or state[3] != canonical(request['native']).decode('ascii')):
                raise ValueError('The native index generation is incomplete or has changed.')
            count = state[2]
            if (db.execute('SELECT count(*) FROM vector_window').fetchone()[0] != count
                    or db.execute('SELECT count(*) FROM vectors').fetchone()[0] != count):
                raise ValueError('The vector index coverage is incomplete.')
            if not count:
                rows = ()
            else:
                cap = request['limit']
                # sqlite-vec 0.1.9 does not define a global rowid tie order at
                # a truncated KNN boundary. Query one extra row, and repair
                # only an actual cutoff tie using the same native cosine and
                # identical stored/query float32 bytes over the full scope.
                rows = _rows(sorted(db.execute(
                    'SELECT rowid,distance FROM vectors WHERE embedding MATCH ? AND k=? '
                    'ORDER BY distance', (query, min(count, cap + 1))),
                    key=lambda row: (row[1], row[0])), cap + 1)
                check()
                if len(rows) != min(count, cap + 1):
                    raise ValueError('The native nearest-neighbor coverage is incomplete.')
                if len(rows) > cap and rows[cap - 1][1] == rows[cap][1]:
                    rows = _rows(db.execute(
                        'SELECT rowid,vec_distance_cosine(embedding,?) AS distance '
                        'FROM vectors ORDER BY distance,rowid LIMIT ?', (query, cap)), cap)
                else:
                    rows = rows[:cap]
                if len(rows) != min(count, cap):
                    raise ValueError('The native candidate pool is incomplete.')
            check()
            if runtime_identity(check=check) != request['native']:
                raise ValueError('The native runtime changed during query.')
            result = dict(schema='carr-native-index-result/1', generation=request['generation'],
                          rows=rows, pool_sha256=sha256(canonical(rows)).hexdigest())
            return result
        except sqlite3.Error:
            # 0.1.9 can translate SQLITE_INTERRUPT to 'chunks iter error'.
            # The latched deadline has priority over generic native failure.
            check()
            raise
        finally:
            db.set_progress_handler(None, 0)
            if db.in_transaction:
                db.rollback()
            db.close()


def query_native(path, *, generation, native, vector, limit, budget):
    """Hard-bound one native query using the existing native family owner."""
    from ..audio.capture_process import start_owned_process, stop_owned_process
    _hash(generation)
    if type(limit) is not int or not 1 <= limit <= MAX_CANDIDATES:
        raise ValueError('Invalid native candidate budget.')
    budget.check()
    path = Path(path).absolute()
    parent = checked_directory(path.parent)
    info = regular_file(path)
    if parent != path.parent or info.st_nlink != 1:
        raise ValueError('A private local completed index is required.')
    before = file_identity(info)
    request = dict(schema='carr-native-index-request/1', database=str(path),
                   identity=before, generation=generation, native=native,
                   query=b64encode(pack_vector(vector)).decode('ascii'),
                   limit=limit, timeout=min(60.0, budget.remaining()))
    raw = canonical(request)
    if len(raw) > MAX_REQUEST:
        raise ValueError('Native index request exceeds its bound.')
    with verified_reader(path, expected_identity=before), ExitStack() as owned:
        temporary = owned.enter_context(TemporaryDirectory(prefix='carr-index-query-', dir=checked_directory(Path(gettempdir()))))
        request_path = Path(temporary) / 'request.json'
        with request_path.open('xb') as target:
            target.write(raw)
        input_stream = owned.enter_context(request_path.open('rb'))
        output = owned.enter_context(TemporaryFile())
        errors = owned.enter_context(TemporaryFile())
        package_root = Path(__file__).resolve().parents[2]
        roots = [str(package_root)]
        if (package_root.parent / 'bootstrap/vendor/cairn_extractors/hasher.py').is_file():
            roots.append(str(package_root.parent))
        bootstrap = ("import sys,runpy; sys.path[:0]=sys.argv[1:]; "
                     "runpy.run_module('carr_library.search.vector_index',run_name='__main__')")
        process = start_owned_process(
            [sys.executable, '-I', '-B', '-X', 'utf8', '-c', bootstrap, *roots],
            stdin_file=input_stream, stdout=output, stderr=errors,
            env=dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8'))
        owned.callback(stop_owned_process, process)
        while process.poll() is None:
            budget.check()
            if (os.fstat(output.fileno()).st_size > MAX_REPLY
                    or os.fstat(errors.fileno()).st_size > MAX_LOG):
                raise ValueError('Native index worker output exceeds its bound.')
            time.sleep(.02)
        stop_owned_process(process)
        budget.check()
        if (os.fstat(output.fileno()).st_size > MAX_REPLY
                or os.fstat(errors.fileno()).st_size > MAX_LOG):
            raise ValueError('Native index worker output exceeds its bound.')
        output.seek(0)
        raw_reply = output.read(MAX_REPLY + 1)
        reply = json.loads(raw_reply)
        if process.returncode != 0:
            if (type(reply) is dict and reply.get('kind') == 'TimeoutError'):
                raise TimeoutError('Native index query timed out.')
            raise RuntimeError('The selected native index query failed; no fallback was published.')
        if (type(reply) is not dict or set(reply) != {
                'schema', 'generation', 'rows', 'pool_sha256'}
                or reply['schema'] != 'carr-native-index-result/1'
                or reply['generation'] != generation):
            raise ValueError('Invalid native index worker reply.')
        rows = _rows(reply['rows'], limit)
        if sha256(canonical(rows)).hexdigest() != _hash(reply['pool_sha256']):
            raise ValueError('The native candidate pool changed.')
        budget.check()
        return rows, reply['pool_sha256']


def main():
    try:
        raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
        if len(raw) > MAX_REQUEST:
            raise ValueError('Native index request exceeds its bound.')
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate native request field.')
                result[key] = value
            return result
        request = json.loads(raw, object_pairs_hook=unique)
        result = _child(request)
        sys.stdout.buffer.write(canonical(result) + b'\n')
        return 0
    except Exception as exc:
        sys.stdout.buffer.write(canonical(dict(schema='carr-native-index-error/1',
            kind=type(exc).__name__, message=str(exc)[:512])) + b'\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
