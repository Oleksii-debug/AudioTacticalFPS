"""Independent historical backup and native SQLite failure checks for schema V6.

Old rows use a fixed pre-V6 column list and index, not the current reference
serializer. Process exits exercise real DELETE/WAL recovery at the commit
boundary; these are source checks, not installed Windows or power-loss claims.
"""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library import pending_backup
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security._files import TrustError
from carr_library.security.updates import UpdatePolicy, _release
from carr_library.storage import revisions
from carr_library.storage.revisions import Storage
from carr_library.storage.schema_identity import expected_schema_fingerprint, schema_fingerprint


_helpers = runpy.run_path(str(Path(__file__).with_name('test_academic_migration.py')))
_source_rows, _v3_library = (_helpers[name] for name in ('source_rows', 'v3_library'))
_FINGERPRINTS = {
    4: 'cd1006b2764a3c494aaced5ed9a0515ab3884eda7bed4f5e081d190e4474c409',
    5: 'c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220',
}
_LEGACY_REFERENCE = dict(
    workspace='a', id='old-reading-record', title='Existing reference',
    authors='["Original author"]', item_type='book', year='1998',
    container_title='', publisher='Archive press', volume='2', issue='',
    pages='7-15', doi='10.1234/old', isbn='', url='',
    abstract='Original abstract.', notes='Preserve separate notes.',
    tags='["retained"]', reading_status='reading', priority='high', rating=4,
    progress=37, archived=0, edition_id='edition',
    created_utc='2026-01-02T03:04:05.000000Z',
    updated_utc='2026-01-03T03:04:05.000000Z',
    search_text='\n'.join((
        'existing reference', '1998', '', 'archive press', '2', '', '7-15',
        '10.1234/old', '', '', 'original abstract.', 'preserve separate notes.',
        'original author', 'retained')),
)
_LEGACY_COLUMNS = ','.join(_LEGACY_REFERENCE)


def _library(root, version):
    path = _v3_library(root)
    with closing(Storage(path, schema_version=version)) as storage:
        with storage.transaction():
            storage.db.execute(
                f'INSERT INTO academic_reference ({_LEGACY_COLUMNS}) '
                f'VALUES ({",".join("?" for _ in _LEGACY_REFERENCE)})',
                tuple(_LEGACY_REFERENCE.values()))
        storage.check()
    return path


def _legacy_rows(db):
    return tuple(tuple(row) for row in db.execute(
        f'SELECT {_LEGACY_COLUMNS} FROM academic_reference ORDER BY workspace,id'))


def _archive(path, directory, version):
    """Build an actual old layout without asking the current app to migrate it."""
    directory.mkdir()
    shutil.copyfile(path, directory / 'library.sqlite')
    shutil.copytree(path.parent / 'originals', directory / 'originals')
    database = directory / 'library.sqlite'
    data = _helpers['DATA']
    asset = _helpers['ASSET']
    manifest = dict(version=2, kind='carr-library', schema_version=version,
        schema_fingerprint=_FINGERPRINTS[version],
        database=dict(filename='library.sqlite', size_bytes=database.stat().st_size,
                      sha256=sha256(database.read_bytes()).hexdigest()),
        assets=[dict(filename=asset + '.txt', sha256=asset, mime='text/plain',
                     size_bytes=len(data))])
    raw = (json.dumps(manifest, sort_keys=True) + '\n').encode('utf-8')
    (directory / 'manifest.json').write_bytes(raw)
    return sha256(raw).hexdigest()


def _files(directory):
    return {path.relative_to(directory).as_posix(): path.read_bytes()
            for path in directory.rglob('*') if path.is_file()}


@pytest.mark.parametrize('version', (4, 5))
def test_populated_historical_backup_is_verified_unchanged_then_migrated(tmp_path, version):
    path = _library(tmp_path / 'old', version)
    with closing(Storage(path, schema_version=version)) as old:
        assert schema_fingerprint(old.db) == _FINGERPRINTS[version]
        assert expected_schema_fingerprint(version) == _FINGERPRINTS[version]
        references, sources = _legacy_rows(old.db), _source_rows(old.db)
    archive = tmp_path / 'backup'
    digest = _archive(path, archive, version)
    archive_bytes = _files(archive)
    assert verify_backup(archive, digest)['schema_version'] == version
    target = restore_backup(archive, tmp_path / 'restored', digest)
    # Restoration validates the original version; application opening performs
    # the explicit live migration afterwards, leaving the trusted archive exact.
    assert (target / 'library.sqlite').read_bytes() == archive_bytes['library.sqlite']
    with closing(sqlite3.connect(target / 'library.sqlite')) as restored:
        assert restored.execute('PRAGMA user_version').fetchone()[0] == version
        assert _legacy_rows(restored) == references
    app = LibraryApp(target)
    with app.read() as current:
        assert current.execute('PRAGMA user_version').fetchone()[0] == 6
        assert schema_fingerprint(current) == expected_schema_fingerprint(6)
        assert _legacy_rows(current) == references
        assert _source_rows(current) == sources
        reference = AcademicLibrary(current, 'a').get('old-reading-record')
        assert reference.edition == ''
        assert reference.edition_id == 'edition'
        assert reference.notes == _LEGACY_REFERENCE['notes']
    evidence, = app.evidence('a', 'topic')
    assert evidence.anchor.quote == _helpers['RAW'][:12]
    assert evidence.anchor.identity.revision == 'old'
    assert _files(archive) == archive_bytes
    with closing(Storage(target / 'library.sqlite', schema_version=6)) as reopened:
        reopened.check()
        assert _legacy_rows(reopened.db) == references


@pytest.mark.parametrize('version', (4, 5))
def test_corrupt_legacy_search_index_cannot_be_legitimized_by_upgrade_or_backup(tmp_path, version):
    path = _library(tmp_path / 'old', version)
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE academic_reference SET search_text=search_text||' altered'")
        db.commit()
    before = path.read_bytes()
    with pytest.raises(ValueError, match='search index'):
        Storage(path, schema_version=6)
    assert path.read_bytes() == before
    archive = tmp_path / 'backup'
    digest = _archive(path, archive, version)
    archive_bytes = _files(archive)
    with pytest.raises(ValueError, match='search index'):
        verify_backup(archive, digest)
    with pytest.raises(ValueError, match='search index'):
        restore_backup(archive, tmp_path / 'rejected', digest)
    assert not (tmp_path / 'rejected').exists()
    assert _files(archive) == archive_bytes
    with closing(sqlite3.connect(path)) as unchanged:
        assert unchanged.execute('PRAGMA user_version').fetchone()[0] == version
        assert 'edition' not in {row[1] for row in unchanged.execute('PRAGMA table_info(academic_reference)')}


@pytest.mark.parametrize(('version', 'failure'), ((4, 'ddl'), (5, 'final_validation')))
def test_additive_migration_error_rolls_back_old_metadata_and_schema(tmp_path, monkeypatch, version, failure):
    path = _library(tmp_path / 'old', version)
    before = path.read_bytes()
    if failure == 'ddl':
        monkeypatch.setattr(revisions, 'ACADEMIC_EDITION_SCHEMA',
                            revisions.ACADEMIC_EDITION_SCHEMA + '\nSELECT absent_edition_migration();\n')
        error = sqlite3.OperationalError
    else:
        original = Storage._check
        def reject(storage):
            original(storage)
            if storage.schema_version == 6:
                raise ValueError('Synthetic final V6 validation failure.')
        monkeypatch.setattr(Storage, '_check', reject)
        error = ValueError
    with pytest.raises(error):
        Storage(path, schema_version=6)
    assert path.read_bytes() == before
    with closing(Storage(path, schema_version=version)) as old:
        old.check()
        assert schema_fingerprint(old.db) == _FINGERPRINTS[version]
        assert _legacy_rows(old.db) == (tuple(_LEGACY_REFERENCE.values()),)


@pytest.mark.parametrize('version', (4, 5))
@pytest.mark.parametrize('journal', ('DELETE', 'WAL'))
@pytest.mark.parametrize('committed', (False, True))
def test_native_exit_at_v6_commit_keeps_exact_old_or_complete_new_schema(
        tmp_path, version, journal, committed):
    path = _library(tmp_path / 'old', version)
    with closing(Storage(path, schema_version=version)) as old:
        assert old.db.execute('PRAGMA journal_mode=' + journal).fetchone()[0] == journal.lower()
        references, sources = _legacy_rows(old.db), _source_rows(old.db)
    source_root = Path(revisions.__file__).resolve().parents[2]
    script = '\n'.join((
        'import os,sqlite3,sys',
        'from carr_library.storage import revisions',
        'connect=sqlite3.connect',
        'class ExitConnection(sqlite3.Connection):',
        '    def commit(self):',
        "        if self.in_transaction and self.execute('PRAGMA user_version').fetchone()[0] == 6:",
        "            assert tuple(self.execute('SELECT edition,edition_id FROM academic_reference').fetchone()) == ('', 'edition')",
        "            if sys.argv[2] == '1': super().commit()",
        '            os._exit(73)',
        '        return super().commit()',
        'def guarded_connect(*args, **kwargs):',
        "    kwargs['factory']=ExitConnection",
        '    return connect(*args, **kwargs)',
        'revisions.sqlite3.connect=guarded_connect',
        'revisions.Storage(sys.argv[1],schema_version=6)',
    ))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(source_root), str(source_root.parent))),
               PYTHONDONTWRITEBYTECODE='1')
    result = subprocess.run([sys.executable, '-B', '-c', script, str(path), str(int(committed))],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 73, (result.returncode, result.stdout, result.stderr)
    expected = 6 if committed else version
    with closing(Storage(path, schema_version=expected)) as recovered:
        recovered.check()
        assert schema_fingerprint(recovered.db) == expected_schema_fingerprint(expected)
        assert _legacy_rows(recovered.db) == references
        assert _source_rows(recovered.db) == sources
        has_edition = 'edition' in {row[1] for row in recovered.db.execute('PRAGMA table_info(academic_reference)')}
        assert has_edition is committed
    with closing(Storage(path, schema_version=6)) as retried:
        retried.check()
        assert _legacy_rows(retried.db) == references
        assert _source_rows(retried.db) == sources
        assert retried.db.execute('SELECT edition,edition_id FROM academic_reference').fetchone()[:] == ('', 'edition')
        assert retried.db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0


@pytest.mark.parametrize('version', (4, 5, 6))
def test_pending_catalog_admission_preserves_exact_version_and_readonly_snapshot(tmp_path, version):
    path = _library(tmp_path / 'catalog', version)
    before = path.read_bytes()
    with closing(pending_backup._catalog(path)) as catalog:
        assert catalog.in_transaction
        assert catalog.execute('PRAGMA query_only').fetchone()[0] == 1
        assert catalog.execute('PRAGMA user_version').fetchone()[0] == version
        assert schema_fingerprint(catalog) == expected_schema_fingerprint(version)
        assert _legacy_rows(catalog) == (tuple(_LEGACY_REFERENCE.values()),)
        with pytest.raises(sqlite3.OperationalError, match='readonly'):
            catalog.execute("UPDATE academic_reference SET notes='unexpected mutation'")
    assert path.read_bytes() == before


@pytest.mark.parametrize('damage', ('relabelled_old', 'unknown_extension'))
def test_pending_catalog_does_not_trust_v6_number_without_exact_schema(tmp_path, damage):
    path = _library(tmp_path / 'catalog', 5 if damage == 'relabelled_old' else 6)
    with closing(sqlite3.connect(path)) as db:
        if damage == 'relabelled_old':
            db.execute('PRAGMA user_version=6')
        else:
            db.execute('CREATE TABLE unknown_extension(value TEXT)')
    before = path.read_bytes()
    with pytest.raises(ValueError, match='canonical catalog schema'):
        pending_backup._catalog(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize(('installed_schema', 'release_schema'), ((5, 6), (6, 5)))
def test_updater_still_requires_exact_schema_and_does_not_infer_migration_authority(
        installed_schema, release_schema):
    # Exercise the actual metadata admission boundary. These inputs deliberately
    # do not impersonate a publisher signature or an approved update package.
    bootstrap = b'synthetic-independent-root'
    policy = UpdatePolicy('carr-test', 'stable', bootstrap, sha256(bootstrap).hexdigest(),
                          current_build=1, data_schema=installed_schema)
    fields = dict(schema=1, kind='carr-application', product='carr-test', channel='stable',
                  version='2.0', build=2, source_commit='a' * 40, data_schema=release_schema,
                  notes='Synthetic schema admission test.')
    target = SimpleNamespace(custom=fields, path='release.zip', length=1, hashes={'sha256': 'b' * 64})
    with pytest.raises(TrustError, match='unsupported data migration'):
        _release(target, policy)
    target.custom = {**fields, 'data_schema': installed_schema}
    assert _release(target, policy).data_schema == installed_schema
