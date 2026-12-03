"""Read-only data projections shared unchanged by genuine V5 A and V6 B.

These observations are not publisher approval, a writer lease or publication
authority. They never construct Storage/LibraryApp, migrate or modify a file.
The caller supplies stable private paths and owns any required writer lease.
"""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import struct

from ..storage import revisions
from ..storage.schema_identity import expected_schema_fingerprint, schema_fingerprint
from ._files import TrustError, directory, file_info, json_bytes, snapshot_reader


SOURCE_FINGERPRINT = 'c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220'
DESTINATION_FINGERPRINT = '0b51b7397dd908ac4123065a7bf6046d659a5cf93cd5e4d511313d248d545fcf'
MAX_DATABASE = 512 * 1024**2
MAX_PAYLOAD_FILES = 200000
MAX_PAYLOAD_BYTES = 137 * 1024**3
MAX_PAYLOAD_DEPTH = 64


def file_snapshot(path, maximum, check):
    before = file_info(path)
    if not 0 <= before.st_size <= maximum:
        raise TrustError('A staged file exceeds its byte allowance.')
    checksum = sha256()
    with snapshot_reader(path, before) as stream:
        remaining = before.st_size
        while remaining:
            check()
            block = stream.read(min(1024 * 1024, remaining))
            if not block:
                raise TrustError('A staged file changed while hashing.')
            checksum.update(block)
            remaining -= len(block)
        if stream.read(1):
            raise TrustError('A staged file grew while hashing.')
    check()
    return {'bytes': before.st_size, 'sha256': checksum.hexdigest()}


def payload_snapshot(root, check):
    """Hash every non-catalog staged byte, including unknown retained sidecars."""
    root = directory(root)
    checksum, files, directories, total = sha256(), 0, 0, 0
    for folder, child_directories, names in os.walk(root, followlinks=False):
        check()
        folder = directory(folder)
        child_directories.sort()
        for name in child_directories:
            child = directory(folder / name)
            relative = child.relative_to(root)
            if len(relative.parts) > MAX_PAYLOAD_DEPTH:
                raise TrustError('The staged data tree exceeds its depth allowance.')
            directories += 1
            if directories + files > 2 * MAX_PAYLOAD_FILES:
                raise TrustError('The staged data tree exceeds its path allowance.')
            checksum.update(json_bytes(['directory', relative.as_posix()]))
        for name in sorted(names):
            child = folder / name
            relative = child.relative_to(root).as_posix()
            if relative == 'library.sqlite':
                continue
            identity = file_snapshot(child, MAX_PAYLOAD_BYTES - total, check)
            # Established writer/shortcut guards may establish/remove these
            # exact empty mutex files. No other sidecar is omitted.
            if relative in ('.carr-ingest-writer.lock', 'keyboard-shortcuts.json.lock') and identity['bytes'] == 0:
                continue
            files += 1
            total += identity['bytes']
            if files > MAX_PAYLOAD_FILES or directories + files > 2 * MAX_PAYLOAD_FILES:
                raise TrustError('The staged data tree exceeds its file allowance.')
            checksum.update(json_bytes(['file', relative, identity]))
    return dict(sha256=checksum.hexdigest(), files=files, directories=directories, bytes=total)


def _legacy_layout():
    if expected_schema_fingerprint(5) != SOURCE_FINGERPRINT:
        raise TrustError('The unchanged canonical V5 projection is required.')
    # Derive the projection from the unchanged canonical V5 DDL, never from an
    # arbitrary input database or its declared numeric user_version.
    with closing(sqlite3.connect(':memory:')) as reference:
        reference.executescript(revisions.SCHEMAS[5])
        return tuple((name, tuple(row[1] for row in reference.execute(
            'PRAGMA table_info("' + name + '")')))
            for name, in reference.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"))


def _row_hash(values):
    digest = sha256()
    for value in values:
        if value is None:
            digest.update(b'N')
            continue
        if type(value) is str:
            kind, raw = b'T', value.encode('utf-8')
        elif type(value) is bytes:
            kind, raw = b'B', value
        elif type(value) is int:
            kind, raw = b'I', str(value).encode('ascii')
        elif type(value) is float:
            kind, raw = b'F', struct.pack('!d', value)
        else:
            raise TrustError('Unsupported stored SQLite value.')
        digest.update(kind + len(raw).to_bytes(8, 'big'))
        digest.update(raw)
    return digest.digest()


def catalog_snapshot(root, version, check, *, require_empty_edition=True):
    """Read exact V5/V6 and hash the complete original V5 row projection.

    No Storage/LibraryApp is constructed. The strict migration default requires
    empty new edition data. An explicitly committed recovery observation may
    set require_empty_edition=False to retain later legitimate V6 user edits.
    The caller owns stable private paths; a checked archive supplies semantic
    validation of the pre-migration source and sidecars.
    """
    if type(require_empty_edition) is not bool:
        raise TrustError('Choose an explicit boolean edition observation policy.')
    if type(version) is not int or version not in (5, 6):
        raise TrustError('Only the fixed schema5/schema6 snapshot may be observed.')
    root = directory(root)
    path = root / 'library.sqlite'
    if any(os.path.lexists(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal')):
        raise TrustError('The staged catalog must be a standalone database.')
    before = file_snapshot(path, MAX_DATABASE, check)
    if before['bytes'] < 100:
        raise TrustError('The staged catalog has no complete SQLite header.')
    with snapshot_reader(path, file_info(path)) as stream:
        header = stream.read(20)
    if header[:16] != b'SQLite format 3\x00' or header[18:20] != b'\x01\x01':
        raise TrustError('Only a standalone rollback-journal catalog may be observed.')
    expected = {5: SOURCE_FINGERPRINT, 6: DESTINATION_FINGERPRINT}[version]
    digest, rows = sha256(), []
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True,
                                     isolation_level=None, timeout=0)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')

            def progress():
                try:
                    check()
                except TimeoutError:
                    return 1
                return 0

            db.set_progress_handler(progress, 1000)
            if (db.execute('PRAGMA user_version').fetchone()[0] != version
                    or schema_fingerprint(db) != expected
                    or db.execute('PRAGMA journal_mode').fetchone()[0] != 'delete'
                    or db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]
                    or db.execute('PRAGMA foreign_key_check').fetchone()):
                raise TrustError('The staged catalog does not match the exact healthy canonical schema.')
            if version == 6 and require_empty_edition and db.execute(
                    "SELECT 1 FROM academic_reference WHERE edition<>'' LIMIT 1").fetchone():
                raise TrustError('This fixed migration may only add empty publication-edition values.')
            for name, columns in _legacy_layout():
                check()
                selected = ','.join('"' + column + '"' for column in columns)
                digest.update(json_bytes(['table', name, columns]))
                count = 0
                for row in db.execute('SELECT ' + selected + ' FROM "' + name + '" ORDER BY ' + selected):
                    check()
                    digest.update(_row_hash(row))
                    count += 1
                digest.update(json_bytes(['rows', count]))
                rows.append([name, count])
            db.set_progress_handler(None, 0)
            db.rollback()
    except sqlite3.Error as error:
        check()
        raise TrustError('The staged catalog could not be validated safely.') from error
    if file_snapshot(path, MAX_DATABASE, check) != before:
        raise TrustError('The staged catalog changed during its read-only observation.')
    if any(os.path.lexists(str(path) + suffix) for suffix in ('-wal', '-shm', '-journal')):
        raise TrustError('The staged catalog acquired unexpected SQLite sidecars.')
    return dict(schema=version, fingerprint=expected, **before,
                legacy_sha256=digest.hexdigest(), legacy_rows=rows)


