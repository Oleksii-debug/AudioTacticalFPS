"""Exact released V5 identity, real migration rollback and native process exit."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.storage import revisions
from carr_library.storage.revisions import Storage, _expected_signature, _schema_signature
from carr_library.storage.schema_identity import expected_schema_fingerprint, schema_fingerprint


# Literal accepted DDL from canonical c9cdacd; independent of the production
# constant being tested. The previous draft below is deliberately incompatible.
_CANONICAL_IMPORT_PUBLICATION_SCHEMA = '''
CREATE TABLE import_publication(
 revision TEXT PRIMARY KEY NOT NULL REFERENCES sealed(revision),
 request_id TEXT NOT NULL CHECK(length(request_id)=32 AND request_id NOT GLOB '*[^0-9a-f]*'),
 attempt TEXT NOT NULL CHECK(length(attempt)=32 AND attempt NOT GLOB '*[^0-9a-f]*'),
 sha256 TEXT NOT NULL CHECK(length(sha256)=64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
 UNIQUE(request_id,attempt)
);
CREATE TRIGGER import_publication_no_update BEFORE UPDATE ON import_publication
BEGIN SELECT RAISE(ABORT,'immutable import publication'); END;
CREATE TRIGGER import_publication_no_delete BEFORE DELETE ON import_publication
BEGIN SELECT RAISE(ABORT,'immutable import publication'); END;
CREATE TRIGGER import_publication_no_replace BEFORE INSERT ON import_publication
WHEN EXISTS(SELECT 1 FROM import_publication WHERE revision=NEW.revision)
BEGIN SELECT RAISE(ABORT,'import publication already exists'); END;
'''
_OLD_DRAFT_PUBLICATION_SCHEMA = '''
CREATE TABLE publication_receipt(
 request_id TEXT NOT NULL CHECK(length(request_id)=32 AND request_id NOT GLOB '*[^0-9a-f]*'),
 attempt_id TEXT NOT NULL CHECK(length(attempt_id)=32 AND attempt_id NOT GLOB '*[^0-9a-f]*'),
 workspace TEXT NOT NULL, edition TEXT NOT NULL, revision TEXT NOT NULL UNIQUE,
 asset TEXT NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
 PRIMARY KEY(request_id,attempt_id),
 FOREIGN KEY(workspace,edition,asset) REFERENCES catalog_edition(workspace,id,asset),
 FOREIGN KEY(workspace,edition,revision) REFERENCES revision(workspace,edition,id)
   DEFERRABLE INITIALLY DEFERRED,
 FOREIGN KEY(revision) REFERENCES sealed(revision) DEFERRABLE INITIALLY DEFERRED
);
CREATE TRIGGER publication_receipt_bi BEFORE INSERT ON publication_receipt
 WHEN EXISTS(SELECT 1 FROM sealed WHERE revision=new.revision)
 BEGIN SELECT RAISE(ABORT,'receipt requires a new publication'); END;
CREATE TRIGGER publication_receipt_bu BEFORE UPDATE ON publication_receipt
 BEGIN SELECT RAISE(ABORT,'immutable publication receipt'); END;
CREATE TRIGGER publication_receipt_bd BEFORE DELETE ON publication_receipt
 BEGIN SELECT RAISE(ABORT,'immutable publication receipt'); END;
'''
_CANONICAL_V5_FINGERPRINT = 'c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220'


_helpers = runpy.run_path(str(Path(__file__).with_name('test_academic_migration.py')))
source_rows, v3_library = (_helpers[name] for name in ('source_rows', 'v3_library'))


def previous_library(root, version):
    path = v3_library(root)
    if version == 4:
        with closing(Storage(path, schema_version=4)):
            pass
    return path


def test_released_v4_schema_fingerprint_remains_exact():
    # Captured from ed633f3 before this V5 receipt implementation.
    assert expected_schema_fingerprint(4) == 'cd1006b2764a3c494aaced5ed9a0515ab3884eda7bed4f5e081d190e4474c409'


def test_canonical_v5_schema_signature_and_fingerprint_remain_exact():
    assert revisions.IMPORT_PUBLICATION_SCHEMA == _CANONICAL_IMPORT_PUBLICATION_SCHEMA
    assert expected_schema_fingerprint(5) == _CANONICAL_V5_FINGERPRINT
    with closing(sqlite3.connect(':memory:')) as reference:
        reference.executescript(revisions.SCHEMA_V4 + _CANONICAL_IMPORT_PUBLICATION_SCHEMA
                                + '\nPRAGMA user_version=5;\n')
        assert _schema_signature(reference) == _expected_signature(5)
        assert schema_fingerprint(reference) == _CANONICAL_V5_FINGERPRINT


@pytest.mark.parametrize('opener', ('explicit_storage', 'detected_storage', 'application'))
def test_incompatible_draft_v5_is_rejected_without_changing_database_bytes(tmp_path, opener):
    path = previous_library(tmp_path / 'library', 4)
    with closing(sqlite3.connect(path)) as db:
        before_sources = source_rows(db)
        # Reproduce the exact earlier eight-column V5 layout with retained V4
        # library data. Version 5 alone grants no permission to relabel it.
        db.executescript(_OLD_DRAFT_PUBLICATION_SCHEMA + '\nPRAGMA user_version=5;\n')
        assert [row[1] for row in db.execute('PRAGMA table_info(publication_receipt)')] == [
            'request_id', 'attempt_id', 'workspace', 'edition', 'revision', 'asset', 'payload', 'digest']
        old_signature = _schema_signature(db)
        assert schema_fingerprint(db) != _CANONICAL_V5_FINGERPRINT
    before = path.read_bytes()
    with pytest.raises(ValueError, match='schema'):
        if opener == 'application':
            LibraryApp(path.parent)
        elif opener == 'explicit_storage':
            with closing(Storage(path, schema_version=5)):
                pass
        else:
            with closing(Storage(path)):
                pass
    assert path.read_bytes() == before
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
        assert _schema_signature(db) == old_signature
        assert source_rows(db) == before_sources
        assert db.execute('SELECT count(*) FROM publication_receipt').fetchone()[0] == 0
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='import_publication'").fetchone()


@pytest.mark.parametrize('version', (3, 4))
def test_app_migrates_exact_old_schema_without_manufacturing_receipts(tmp_path, version):
    path = previous_library(tmp_path / 'library', version)
    with closing(Storage(path, schema_version=version)) as old:
        before = source_rows(old.db)
    app = LibraryApp(path.parent)
    with app.read() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
        assert _schema_signature(db) == _expected_signature(5)
        assert source_rows(db) == before
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    assert app.evidence('a', 'topic')[0].anchor.identity.revision == 'old'
    with closing(Storage(path, schema_version=5)) as reopened:
        reopened.check()
        assert source_rows(reopened.db) == before


@pytest.mark.parametrize('version', (3, 4))
@pytest.mark.parametrize('damage', ('extra_table', 'missing_trigger', 'damaged_evidence'))
def test_invalid_prior_schema_or_data_is_not_legitimized_by_migration(tmp_path, version, damage):
    path = previous_library(tmp_path / 'library', version)
    with closing(sqlite3.connect(path)) as db:
        if damage == 'extra_table':
            db.execute('CREATE TABLE unknown_extension(value TEXT)')
        elif damage == 'missing_trigger':
            db.execute('DROP TRIGGER revision_bu')
        else:
            db.execute('UPDATE research_evidence SET note=?', (b'Invalid binary note',))
        db.commit()
    before = path.read_bytes()
    with pytest.raises(ValueError):
        Storage(path, schema_version=5)
    assert path.read_bytes() == before
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == version
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='import_publication'").fetchone()


@pytest.mark.parametrize('version', (3, 4))
@pytest.mark.parametrize('failure', ('ddl', 'final_validation'))
def test_migration_failure_rolls_back_the_entire_chain(tmp_path, monkeypatch, version, failure):
    path = previous_library(tmp_path / 'library', version)
    before = path.read_bytes()
    if failure == 'ddl':
        monkeypatch.setattr(revisions, 'IMPORT_PUBLICATION_SCHEMA',
            revisions.IMPORT_PUBLICATION_SCHEMA + '\nSELECT absent_receipt_migration();\n')
        expected = sqlite3.OperationalError
    else:
        check = Storage._check
        def reject(storage):
            check(storage)
            if storage.schema_version == 5:
                raise ValueError('Final receipt validation failed.')
        monkeypatch.setattr(Storage, '_check', reject)
        expected = ValueError
    with pytest.raises(expected):
        Storage(path, schema_version=5)
    assert path.read_bytes() == before
    with closing(Storage(path, schema_version=version)) as old:
        old.check()
        assert _schema_signature(old.db) == _expected_signature(version)


@pytest.mark.parametrize('version', (3, 4))
@pytest.mark.parametrize('mode', ('DELETE', 'WAL'))
@pytest.mark.parametrize('committed', (False, True))
def test_native_exit_during_receipt_migration(tmp_path, version, mode, committed):
    path = previous_library(tmp_path / 'library', version)
    with closing(Storage(path, schema_version=version)) as old:
        assert old.db.execute('PRAGMA journal_mode=' + mode).fetchone()[0] == mode.lower()
        before = source_rows(old.db)
    source_root = Path(revisions.__file__).resolve().parents[2]
    script = '\n'.join([
        'import os,sqlite3,sys',
        'from carr_library.storage import revisions',
        'connect=sqlite3.connect',
        'class ExitConnection(sqlite3.Connection):',
        '    def commit(self):',
        "        if self.in_transaction and self.execute('PRAGMA user_version').fetchone()[0] == 5:",
        "            assert self.execute(\"SELECT 1 FROM sqlite_master WHERE name='import_publication'\").fetchone()",
        "            if sys.argv[2] == '1': super().commit()",
        '            os._exit(73)',
        '        return super().commit()',
        'def guarded_connect(*args, **kwargs):',
        "    kwargs['factory']=ExitConnection",
        '    return connect(*args, **kwargs)',
        'revisions.sqlite3.connect=guarded_connect',
        'revisions.Storage(sys.argv[1],schema_version=5)',
    ])
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(source_root), str(source_root.parent))))
    result = subprocess.run([sys.executable, '-B', '-c', script, str(path), str(int(committed))],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 73, (result.stdout, result.stderr)
    expected = 5 if committed else version
    with closing(Storage(path, schema_version=expected)) as recovered:
        recovered.check()
        assert _schema_signature(recovered.db) == _expected_signature(expected)
        assert source_rows(recovered.db) == before
    with closing(Storage(path, schema_version=5)) as upgraded:
        upgraded.check()
        assert source_rows(upgraded.db) == before
        assert upgraded.db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0



def _maintenance_original_bytes(root):
    return {path.name: path.read_bytes() for path in (root / 'originals').iterdir()}


@pytest.mark.parametrize('version', (3, 4))
@pytest.mark.parametrize('opener', ('storage', 'application'))
def test_existing_schema_admission_refuses_populated_old_library_without_migration(
        tmp_path, version, opener):
    path = previous_library(tmp_path / 'library', version)
    before = path.read_bytes()
    originals = _maintenance_original_bytes(path.parent)
    with closing(sqlite3.connect(path)) as db:
        rows = source_rows(db)
    with pytest.raises(ValueError, match='required current schema'):
        if opener == 'application':
            LibraryApp(path.parent, require_current_schema=True)
        else:
            with closing(Storage(path, schema_version=5, require_existing_schema=True)):
                pass
    assert path.read_bytes() == before
    assert _maintenance_original_bytes(path.parent) == originals
    with closing(Storage(path, schema_version=version)) as old:
        old.check()
        assert old.schema_version == version
        assert source_rows(old.db) == rows


@pytest.mark.parametrize('opener', ('storage', 'application'))
def test_existing_schema_admission_never_creates_missing_database(tmp_path, opener):
    root = tmp_path / 'existing-library'
    root.mkdir()
    (root / 'originals').mkdir()
    path = root / 'library.sqlite'
    with pytest.raises(sqlite3.OperationalError, match='unable to open'):
        if opener == 'application':
            LibraryApp(root, require_current_schema=True)
        else:
            with closing(Storage(path, schema_version=5, require_existing_schema=True)):
                pass
    assert not path.exists()
    assert list((root / 'originals').iterdir()) == []


@pytest.mark.parametrize('missing', ('root', 'originals'))
def test_restricted_application_does_not_provision_missing_library_namespace(tmp_path, missing):
    root = tmp_path / 'not-provisioned'
    if missing == 'originals':
        root.mkdir()
    before = set(tmp_path.rglob('*'))
    with pytest.raises((ValueError, FileNotFoundError)):
        LibraryApp(root, require_current_schema=True)
    assert set(tmp_path.rglob('*')) == before
    assert not (root / 'library.sqlite').exists()


@pytest.mark.parametrize('kind', ('empty', 'unversioned'))
def test_existing_schema_admission_does_not_initialize_an_existing_file(tmp_path, kind):
    path = tmp_path / 'existing.sqlite'
    if kind == 'empty':
        path.touch()
    else:
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE untouched(value TEXT)')
            db.execute("INSERT INTO untouched VALUES('original')")
            db.commit()
    before = path.read_bytes()
    with pytest.raises(ValueError, match='required current schema'):
        Storage(path, schema_version=5, require_existing_schema=True)
    assert path.read_bytes() == before


def test_restricted_current_library_keeps_real_backup_and_historical_source_behavior(tmp_path):
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    path = previous_library(tmp_path / 'library', 4)
    ordinary = LibraryApp(path.parent)
    original_evidence = ordinary.evidence('a', 'topic')
    originals = _maintenance_original_bytes(path.parent)
    # The default constructor above still performs the ordinary supported migration.
    with ordinary.read() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
        rows = source_rows(db)
    app = LibraryApp(path.parent, require_current_schema=True)
    assert app.evidence('a', 'topic') == original_evidence
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    verify_backup(backup, digest)
    restored = LibraryApp(restore_backup(backup, tmp_path / 'restored', digest),
                          require_current_schema=True)
    assert restored.evidence('a', 'topic') == original_evidence
    with restored.read() as db:
        assert source_rows(db) == rows
    assert _maintenance_original_bytes(path.parent) == originals
    assert _maintenance_original_bytes(restored.root) == originals


@pytest.mark.parametrize('damage', ('schema', 'data'))
def test_restricted_current_library_preserves_full_integrity_validation(tmp_path, damage):
    path = previous_library(tmp_path / 'library', 4)
    LibraryApp(path.parent)
    with closing(sqlite3.connect(path)) as db:
        if damage == 'schema':
            db.execute('DROP TRIGGER revision_bu')
        else:
            db.execute('UPDATE research_evidence SET note=?', (b'Invalid binary note',))
        db.commit()
    before = path.read_bytes()
    with pytest.raises(ValueError):
        LibraryApp(path.parent, require_current_schema=True)
    assert path.read_bytes() == before


def test_restricted_application_rechecks_replacement_inside_actual_writer_boundary(
        tmp_path, monkeypatch):
    from contextlib import contextmanager
    import carr_library.application as application
    path = previous_library(tmp_path / 'library', 4)
    LibraryApp(path.parent)
    replacement = previous_library(tmp_path / 'replacement', 4)
    old_bytes = replacement.read_bytes()
    originals = _maintenance_original_bytes(path.parent)
    entered = []
    original_writer = application.exclusive_writer

    @contextmanager
    def replace_after_real_admission(root, **kwargs):
        with original_writer(root, **kwargs) as held:
            entered.append(root)
            os.replace(replacement, path)
            yield held

    monkeypatch.setattr(application, 'exclusive_writer', replace_after_real_admission)
    with pytest.raises(ValueError, match='required current schema'):
        LibraryApp(path.parent, require_current_schema=True)
    assert entered == [path.parent.resolve()]
    assert path.read_bytes() == old_bytes
    assert _maintenance_original_bytes(path.parent) == originals
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 4


@pytest.mark.parametrize('change', ('remove', 'replace'))
def test_existing_schema_decision_is_bound_to_the_actual_connection(
        tmp_path, monkeypatch, change):
    path = previous_library(tmp_path / 'library', 4)
    LibraryApp(path.parent)
    replacement = previous_library(tmp_path / 'replacement', 4)
    replacement_bytes = replacement.read_bytes()
    connect = sqlite3.connect
    selected = path.absolute().as_uri() + '?mode=rw'
    calls = []

    def mutate_at_connect(database, *args, **kwargs):
        if database == selected:
            calls.append(database)
            assert kwargs.get('uri') is True
            if change == 'remove':
                path.unlink()
            else:
                os.replace(replacement, path)
        return connect(database, *args, **kwargs)

    monkeypatch.setattr(revisions.sqlite3, 'connect', mutate_at_connect)
    expected = sqlite3.OperationalError if change == 'remove' else ValueError
    with pytest.raises(expected):
        Storage(path, schema_version=5, require_existing_schema=True)
    assert calls == [selected]
    if change == 'remove':
        assert not path.exists()
    else:
        assert path.read_bytes() == replacement_bytes
        with closing(connect(path)) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == 4


@pytest.mark.parametrize('value', (1, 'yes'))
def test_existing_schema_admission_requires_explicit_boolean_before_side_effects(tmp_path, value):
    path = tmp_path / 'not-created.sqlite'
    with pytest.raises(ValueError, match='boolean'):
        Storage(path, schema_version=5, require_existing_schema=value)
    with pytest.raises(ValueError, match='boolean'):
        LibraryApp(tmp_path / 'not-created-library', require_current_schema=value)
    assert list(tmp_path.iterdir()) == []


def test_existing_schema_admission_requires_an_explicit_expected_schema(tmp_path):
    path = tmp_path / 'not-created.sqlite'
    with pytest.raises(ValueError, match='explicit schema version'):
        Storage(path, require_existing_schema=True)
    assert not path.exists()
