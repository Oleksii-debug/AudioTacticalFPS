"""The sole supported managed data transition: V5 plus the additive V6 bibliographic edition field.

The caller owns the existing library idle/writer and installation leases.
No source path is retargeted, no research row is rewritten, and no callback or
SQL migration is accepted from a package, configuration or recovery journal.
"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import os
import sqlite3
import stat

from ..audio.jobs import verified_reader, _open_json_file
from ..backup_files import local_path, regular
from ..storage.revisions import Storage, CURRENT_SCHEMA_VERSION, _expected_signature
from ..storage.schema_identity import expected_schema_fingerprint, schema_fingerprint
from ._files import TrustError
from .updates import _cancel

NAME = 'v5-to-v6-academic-edition'
_FIELDS = {'name', 'from_schema', 'to_schema', 'from_fingerprint', 'to_fingerprint',
           'root_identity', 'database_identity', 'originals_identity', 'catalog'}
_CATALOG_FIELDS = {'sha256', 'tables', 'rows'}


def _native(info):
    return [info.st_dev, info.st_ino]


def _digest(value):
    return (type(value) is str and len(value) == 64
            and all(ch in '0123456789abcdef' for ch in value))


def _identity(value):
    return (type(value) is list and len(value) == 2
            and all(type(number) is int and 0 <= number < 2**128 for number in value))


def binding(app, expected=None):
    """Fresh lexical paths and actual native identities, without a user callback."""
    root = local_path(app.root, exists=True)
    database = local_path(app.database, root=root, exists=True)
    originals = local_path(app.assets_dir, root=root, exists=True)
    if database != root / 'library.sqlite' or originals != root / 'originals':
        raise TrustError('Managed migration requires the existing canonical library paths.')
    # Reuse the canonical database/journal namespace guard after callbacks and
    # immediately before any Storage owner can perform native hot recovery.
    app._check_database_paths()
    captured = getattr(app, '_maintenance_schema_binding', None)
    actual = (5, tuple(_native(regular(root, directory=True))),
              tuple(_native(regular(database))),
              tuple(_native(regular(originals, directory=True))))
    if (captured is None and expected is None) or (captured is not None and captured != actual):
        raise TrustError('The reviewed maintenance library root, database or originals changed.')
    value = dict(root_identity=list(actual[1]), database_identity=list(actual[2]),
                 originals_identity=list(actual[3]))
    if expected is not None and any(value[key] != expected[key] for key in value):
        raise TrustError('The managed migration belongs to another native library identity.')
    return value


def validate(value):
    if (CURRENT_SCHEMA_VERSION != 6 or type(value) is not dict or set(value) != _FIELDS
            or value['name'] != NAME or type(value['from_schema']) is not int
            or type(value['to_schema']) is not int
            or (value['from_schema'], value['to_schema']) != (5, 6)
            or value['from_fingerprint'] != expected_schema_fingerprint(5)
            or value['to_fingerprint'] != expected_schema_fingerprint(6)
            or any(not _identity(value[key]) for key in
                   ('root_identity', 'database_identity', 'originals_identity'))):
        raise TrustError('Unsupported or retargeted managed schema transition.')
    catalog = value['catalog']
    if (type(catalog) is not dict or set(catalog) != _CATALOG_FIELDS
            or not _digest(catalog['sha256'])
            or type(catalog['tables']) is not int or not 0 < catalog['tables'] <= 256
            or type(catalog['rows']) is not int or not 0 <= catalog['rows'] < 2**63):
        raise TrustError('Invalid managed logical-catalog proof.')
    return value


def _header(app, expected):
    binding(app, expected)
    with verified_reader(app.database) as stream:
        raw = stream.read(100)
        if (len(raw) != 100 or raw[:16] != b'SQLite format 3\x00'
                or int.from_bytes(raw[60:64], 'big') not in (5, 6)):
            raise TrustError('Only an existing V5 or V6 SQLite catalog may enter managed recovery.')
    binding(app, expected)


def recover_observed(app, expected, *, required=None):
    """Recover SQLite's own hot journal under the caller's existing owners.

    Header admission precedes the observed-schema Storage constructor so an
    empty/unversioned or older database can never be initialized or upgraded.
    """
    if required is not None and (type(required) is not int or required not in (5, 6)):
        raise TrustError('Only the exact managed source or target schema may be recovered.')
    _header(app, expected)
    # SQLite may restore the previous header from its own hot journal. Observe
    # that result on an existing-only connection before the Storage admission:
    # an unexpected recovered schema must never be initialized or upgraded.
    path = local_path(app.database, exists=True)
    # This existing mutable-snapshot reader shares native SQLite writes and
    # renames. It supplies an independent retained identity, not write exclusion.
    with _open_json_file(path) as held:
        def same_database():
            binding(app, expected)
            named = regular(local_path(app.database, exists=True))
            opened = os.fstat(held.fileno())
            if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                    or getattr(opened, 'st_file_attributes', 0) & 0x400
                    or _native(opened) != _native(named)):
                raise TrustError('The recovered catalog differs from its retained native file.')

        same_database()
        with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True,
                                     isolation_level=None, timeout=5)) as db:
            db.execute('PRAGMA query_only=ON')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version not in (5, 6) or (required is not None and version != required):
                raise TrustError('The observed catalog is not the selected managed source schema.')
        same_database()
        with closing(Storage(app.database, schema_version=version, require_existing_schema=True)) as storage:
            storage.check()
        same_database()
    return version


def _quoted(value):
    return '"' + value.replace('"', '""') + '"'


def _field(digest, value):
    # Typed, length-prefixed chunks preserve NULL, storage class, Unicode and
    # binary values without encoding an entire large text field a second time.
    if value is None:
        digest.update(b'N')
        return
    if type(value) is int:
        tag, pieces = b'I', (str(value).encode('ascii'),)
    elif type(value) is float:
        tag, pieces = b'F', (value.hex().encode('ascii'),)
    elif type(value) is str:
        tag = b'T'
        pieces = (value[offset:offset + 65536].encode('utf-8')
                  for offset in range(0, len(value), 65536))
    elif type(value) is bytes:
        tag = b'B'
        pieces = (memoryview(value)[offset:offset + 65536]
                  for offset in range(0, len(value), 65536))
    else:
        raise TrustError('Unsupported SQLite storage class in the logical-catalog proof.')
    digest.update(tag)
    for piece in pieces:
        digest.update(len(piece).to_bytes(8, 'big'))
        digest.update(piece)
    digest.update(b'\x00' * 8)


def catalog(path, *, required, cancelled=None):
    """Hash all actual stored table rows in their native key order, read-only.

    FTS shadow tables are included; virtual views of those same stored bytes are
    excluded. Rowid and WITHOUT ROWID primary-key order avoid content sorters.
    The exact V5/V6 schema identity controls every interpolated identifier.
    """
    if type(required) is not int or required not in (5, 6):
        raise TrustError('Only exact V5 and V6 catalogs have a managed logical proof.')
    path = local_path(path, exists=True)
    before = regular(path)
    digest = sha256(b'carr-managed-logical-catalog/1\x00')
    rows = 0
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True,
                                 isolation_level=None, timeout=5)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        if (db.execute('PRAGMA user_version').fetchone()[0] != required
                or schema_fingerprint(db) != expected_schema_fingerprint(required)):
            raise TrustError('The catalog schema differs from its exact managed proof.')
        tables = [(name, sql) for kind, name, _, sql in _expected_signature(5)
                  if kind == 'table' and not sql.lstrip().upper().startswith('CREATE VIRTUAL TABLE')]
        if not 0 < len(tables) <= 256:
            raise TrustError('The fixed managed catalog table inventory is invalid.')
        for name, sql in tables:
            if cancelled is not None:
                _cancel(cancelled)
            _field(digest, name)
            columns = db.execute('PRAGMA table_info(' + _quoted(name) + ')').fetchall()
            if 'WITHOUT ROWID' in sql.upper():
                primary = [row[1] for row in sorted(columns, key=lambda row: row[5]) if row[5]]
                if not primary:
                    raise TrustError('A stored table has no stable native key.')
                selected, order = '*', ','.join(_quoted(column) for column in primary)
            else:
                selected, order = 'rowid,*', 'rowid'
            if required == 6 and name == 'academic_reference':
                # The sole new column must still contain its migration default.
                # Hash every original stored field in the same V5 native order.
                if db.execute("SELECT 1 FROM academic_reference WHERE typeof(edition)<>'text' OR edition<>'' LIMIT 1").fetchone():
                    raise TrustError('New publication-edition data prevents automatic schema reversal.')
                fields = [_quoted(row[1]) for row in columns if row[1] != 'edition']
                selected = ('rowid,' if 'WITHOUT ROWID' not in sql.upper() else '') + ','.join(fields)
            with closing(db.execute('SELECT ' + selected + ' FROM ' + _quoted(name)
                                    + ' ORDER BY ' + order)) as cursor:
                for row in cursor:
                    if cancelled is not None:
                        _cancel(cancelled)
                    digest.update(b'R' + len(row).to_bytes(4, 'big'))
                    for field in row:
                        _field(digest, field)
                    rows += 1
            digest.update(b'E')
        # Observe Stop even when it arrived during the final table or field.
        # No caller callback follows the final schema and file identity checks.
        if cancelled is not None:
            _cancel(cancelled)
        if (db.execute('PRAGMA user_version').fetchone()[0] != required
                or schema_fingerprint(db) != expected_schema_fingerprint(required)):
            raise TrustError('The catalog schema changed while proving its rows.')
    after = regular(local_path(path, exists=True))
    if (_native(before) != _native(after) or before.st_nlink != after.st_nlink
            or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns):
        raise TrustError('The catalog file changed while proving its logical contents.')
    return dict(sha256=digest.hexdigest(), tables=len(tables), rows=rows)


def verified_archive(archive, expected_sha256, *, cancelled=lambda: False):
    from ..library_backup import verify_backup
    manifest = verify_backup(archive, expected_sha256, cancelled=cancelled)
    if (manifest['schema_version'] != 5
            or manifest['schema_fingerprint'] != expected_schema_fingerprint(5)):
        raise TrustError('Managed migration requires its complete, verified V5 snapshot.')
    return catalog(Path(archive) / 'library.sqlite', required=5, cancelled=cancelled)


def prepare(app, archive, expected_sha256, captured, *, cancelled=lambda: False):
    frozen = verified_archive(archive, expected_sha256, cancelled=cancelled)
    _cancel(cancelled)
    binding(app, captured)
    if catalog(app.database, required=5, cancelled=cancelled) != frozen:
        raise TrustError('The live V5 catalog differs from its verified pre-update snapshot.')
    binding(app, captured)
    return validate(dict(name=NAME, from_schema=5, to_schema=6,
                         from_fingerprint=expected_schema_fingerprint(5),
                         to_fingerprint=expected_schema_fingerprint(6),
                         **captured, catalog=frozen))


def require_live(app, plan, *, required):
    """No caller callback after the final cancellation/anchor guard."""
    validate(plan)
    binding(app, plan)
    if catalog(app.database, required=required) != plan['catalog']:
        raise TrustError('The logical catalog changed outside the academic-edition migration.')
    binding(app, plan)


def migrate(app, plan, *, cancelled=lambda: False):
    _cancel(cancelled)
    require_live(app, plan, required=5)
    # Reuse the existing transaction, full V5/V6 checks and rollback.
    # Cancellation is checked around this existing SQLite operation.
    with closing(Storage(app.database, schema_version=6)) as storage:
        storage.check()
    _cancel(cancelled)
    require_live(app, plan, required=6)


def inverse(app, plan):
    """Remove only the still-empty edition field before the old program is restored."""
    validate(plan)
    version = recover_observed(app, plan)
    require_live(app, plan, required=version)
    if version == 6:
        with closing(Storage(app.database, schema_version=6, require_existing_schema=True)) as storage:
            with storage.transaction():
                storage._check()
                storage.db.execute('ALTER TABLE academic_reference DROP COLUMN edition')
                storage.db.execute('PRAGMA user_version=5')
                storage.schema_version = 5
                storage._check()
    require_live(app, plan, required=5)
