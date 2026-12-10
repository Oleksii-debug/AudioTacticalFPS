"""Actual SQLite/source preservation at the fixed maintenance leaf.

These portable fixtures author V5 only in an already completed private backup.
Native Windows migration requires separate installed evidence; these are source checks.
"""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp, open_existing_library
from carr_library.audio.jobs import replace_json_file
from carr_library import library_backup as backup
from carr_library.ingest.restore import RestoreError
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security import academic_migration as migration
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.updates import UpdateCancelled
from carr_library.storage.revisions import Storage, _expected_signature, _schema_signature
from carr_library.storage.schema_identity import expected_schema_fingerprint, schema_fingerprint
from tests.storage.backup_compat_fixture import academic_v5_snapshot


def version(path):
    with closing(sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)) as db:
        return db.execute('PRAGMA user_version').fetchone()[0]


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob('*') if p.is_file()}


def legacy(tmp_path, *, many=False):
    seed = LibraryApp(tmp_path / 'current-seed')
    workspace = seed.create_workspace('Exact preserved library')
    source = ('\f'.join('Field ' + str(i) + ': ' + 'x' * 128 for i in range(1000))
              if many else 'Immutable Україна — Slovensko.\fSecond exact field.')
    result = seed.add_text(workspace, 'Unchanged source', source)
    assert result['state'] == 'complete' and result['verified'] is True, result
    with seed.write(workspace) as db:
        reference = AcademicLibrary(db, workspace).create(
            title='Existing reference — Дослідження', authors=('Original author',),
            year='1998', publisher='Archive press', volume='2', pages='7-15',
            notes='Keep separate private notes.', reading_status='reading',
            progress=37, rating=4, tags=('retained',))
    authored = tmp_path / 'authored-complete-copy'
    backup.create_backup(seed, authored)
    manifest = json.loads((authored / 'manifest.json').read_bytes())
    academic_v5_snapshot(authored, manifest)
    raw = json_bytes(manifest)
    (authored / 'manifest.json').write_bytes(raw)
    checksum = sha256(raw).hexdigest()
    assert backup.verify_backup(authored, checksum)['schema_version'] == 5
    root = backup.restore_backup(authored, tmp_path / 'restored-v5', checksum)
    assert version(root / 'library.sqlite') == 5
    app = open_existing_library(root, _maintenance_schema=5)
    snapshot = tmp_path / 'preserved-source-v5'
    receipt = backup.create_backup(app, snapshot, source_schema_version=5)
    before = files(app.assets_dir)
    with exclusive_writer(app.root):
        plan = migration.prepare(app, snapshot, receipt, migration.binding(app))
    return SimpleNamespace(app=app, workspace=workspace, source=source,
                           snapshot=snapshot, receipt=receipt, plan=plan,
                           originals=before, reference=reference)


def no_storage(*args, **kwargs):
    raise AssertionError('Unexpected or replaced data must not enter Storage.')


def test_exact_current_edition_roundtrip_preserves_every_typed_catalog_row_and_original(tmp_path):
    item = legacy(tmp_path)
    archive_before = files(item.snapshot)
    with exclusive_writer(item.app.root):
        assert migration.verified_archive(item.snapshot, item.receipt) == item.plan['catalog']
        migration.migrate(item.app, item.plan)
        assert version(item.app.database) == 6
        assert migration.catalog(item.app.database, required=6) == item.plan['catalog']
        with closing(sqlite3.connect(item.app.database)) as db:
            assert schema_fingerprint(db) == expected_schema_fingerprint(6)
            columns = {row[1] for row in db.execute('PRAGMA table_info(academic_reference)')}
            assert 'edition' in columns and 'edition_id' in columns
            assert db.execute('SELECT edition,notes FROM academic_reference WHERE id=?',
                              (item.reference.id,)).fetchone() == ('', item.reference.notes)
        assert files(item.app.assets_dir) == item.originals
        migration.inverse(item.app, item.plan)
        assert version(item.app.database) == 5
        assert migration.catalog(item.app.database, required=5) == item.plan['catalog']
        with closing(sqlite3.connect(item.app.database)) as db:
            assert _schema_signature(db) == _expected_signature(5)
            assert 'edition' not in {row[1] for row in db.execute(
                'PRAGMA table_info(academic_reference)')}
    assert files(item.snapshot) == archive_before
    assert files(item.app.assets_dir) == item.originals


def test_frozen_populated_v5_rows_survive_the_current_column_and_inverse(tmp_path):
    from tests.storage.test_res11_bibliographic_edition_compat import (
        _library, _legacy_rows, _FINGERPRINTS,
    )
    root = tmp_path / 'actual-frozen-v5'
    database = _library(root, 5)
    with closing(sqlite3.connect(database)) as db:
        assert schema_fingerprint(db) == _FINGERPRINTS[5]
        before = _legacy_rows(db)
    app = open_existing_library(root, _maintenance_schema=5)
    snapshot = tmp_path / 'frozen-preserved-snapshot'
    receipt = backup.create_backup(app, snapshot, source_schema_version=5)
    archive_before = files(snapshot)
    with exclusive_writer(root):
        plan = migration.prepare(app, snapshot, receipt, migration.binding(app))
        migration.migrate(app, plan)
        with closing(sqlite3.connect(database)) as db:
            assert _legacy_rows(db) == before
            assert db.execute('SELECT edition FROM academic_reference').fetchall() == [('',)]
        migration.inverse(app, plan)
        with closing(sqlite3.connect(database)) as db:
            assert schema_fingerprint(db) == _FINGERPRINTS[5]
            assert _legacy_rows(db) == before
    assert files(snapshot) == archive_before


def test_new_edition_bytes_are_never_dropped_by_an_automatic_inverse(tmp_path):
    item = legacy(tmp_path)
    with exclusive_writer(item.app.root):
        migration.migrate(item.app, item.plan)
    # Alter only the additive field, so refusal cannot rely on a changed V5 row.
    with closing(sqlite3.connect(item.app.database)) as db:
        db.execute('UPDATE academic_reference SET edition=? WHERE id=?',
                   ('Друге, виправлене', item.reference.id))
        db.commit()
    changed, archive = item.app.database.read_bytes(), files(item.snapshot)
    with pytest.raises(TrustError, match='publication-edition data'):
        migration.catalog(item.app.database, required=6)
    with exclusive_writer(item.app.root):
        with pytest.raises((TrustError, ValueError), match='publication-edition|search index'):
            migration.inverse(item.app, item.plan)
    assert item.app.database.read_bytes() == changed
    assert files(item.snapshot) == archive and version(item.app.database) == 6
    with closing(sqlite3.connect(item.app.database)) as db:
        assert db.execute('SELECT edition FROM academic_reference').fetchall() == [('Друге, виправлене',)]


def test_the_historical_descriptor_v6_is_not_the_current_academic_transition(tmp_path):
    item = legacy(tmp_path)
    with closing(sqlite3.connect(item.app.database)) as db:
        db.execute('CREATE INDEX page_descriptor_inventory ON page(revision,ordinal,physical,printed,verified,digest)')
        db.execute('PRAGMA user_version=6')
        db.commit()
    changed = item.app.database.read_bytes()
    with exclusive_writer(item.app.root):
        with pytest.raises(ValueError, match='schema'):
            migration.recover_observed(item.app, item.plan)
    assert item.app.database.read_bytes() == changed


def test_preserved_snapshot_and_passive_restore_keep_v5_until_explicit_normal_open(tmp_path):
    item = legacy(tmp_path)
    before = item.app.database.read_bytes()
    manifest = backup.verify_backup(item.snapshot, item.receipt)
    assert manifest['schema_version'] == 5
    assert manifest['schema_fingerprint'] == expected_schema_fingerprint(5)
    restored = backup.restore_backup(item.snapshot, tmp_path / 'passive-v5', item.receipt)
    assert version(restored / 'library.sqlite') == 5
    assert item.app.database.read_bytes() == before
    assert (restored / 'library.sqlite').read_bytes() == (item.snapshot / 'library.sqlite').read_bytes()
    current = LibraryApp(restored)
    assert version(current.database) == 6
    assert migration.catalog(current.database, required=6) == item.plan['catalog']
    assert files(current.assets_dir) == item.originals


def test_missing_selector_refuses_v5_using_only_the_existing_read_only_reader(tmp_path, monkeypatch):
    item = legacy(tmp_path)
    before = item.app.database.read_bytes()
    actual, opened = sqlite3.connect, []
    def connect(path, *args, **kwargs):
        if str(path).startswith(item.app.database.as_uri()):
            assert str(path).endswith('?mode=ro')
            opened.append(str(path))
        return actual(path, *args, **kwargs)
    monkeypatch.setattr(sqlite3, 'connect', connect)
    with pytest.raises(ValueError, match='schema has changed'):
        open_existing_library(item.app.root)
    assert opened and item.app.database.read_bytes() == before
    monkeypatch.setattr(sqlite3, 'connect', lambda *a, **k: pytest.fail('Private binding opened SQL.'))
    selected = open_existing_library(item.app.root, _maintenance_schema=5)
    assert selected.database == item.app.database
    assert migration.binding(selected) == migration.binding(item.app)


@pytest.mark.parametrize('selected', [False, True, 0, 4, 6, '5'])
def test_only_explicit_integer_five_admits_the_preserved_source_route(tmp_path, selected):
    item = legacy(tmp_path)
    before = files(item.app.root)
    target = tmp_path / 'no-complete-backup'
    with pytest.raises(ValueError, match='explicit V5-to-V6'):
        open_existing_library(item.app.root, _maintenance_schema=selected)
    with pytest.raises(RestoreError, match='exact V5'):
        backup.create_backup(item.app, target, source_schema_version=selected)
    assert not target.exists() and files(item.app.root) == before


@pytest.mark.parametrize('old_version', [3, 4])
def test_preserved_source_backup_does_not_chain_upgrade_an_older_catalog(tmp_path, old_version):
    root = tmp_path / 'older-existing-library'
    (root / 'originals').mkdir(parents=True)
    database = root / 'library.sqlite'
    with closing(Storage(database, schema_version=old_version)) as storage:
        storage.check()
    app = open_existing_library(root, _maintenance_schema=5)
    before = database.read_bytes()
    with pytest.raises(RestoreError, match='exact observed source schema'):
        backup.create_backup(app, tmp_path / 'must-not-publish', source_schema_version=5)
    assert database.read_bytes() == before and version(database) == old_version
    assert not (tmp_path / 'must-not-publish').exists()


@pytest.mark.parametrize('change', ['catalog', 'originals'])
def test_equal_byte_foreign_native_identity_cannot_rebind_the_prepared_plan(tmp_path, change):
    item = legacy(tmp_path)
    with exclusive_writer(item.app.root):
        if change == 'catalog':
            other = tmp_path / 'equal-byte-catalog.sqlite'
            shutil.copyfile(item.app.database, other)
            os.replace(other, item.app.database)
        else:
            original = item.app.assets_dir
            moved = item.app.root / 'prior-originals'
            original.rename(moved)
            shutil.copytree(moved, original)
        with pytest.raises(TrustError, match='changed|another native'):
            migration.migrate(item.app, item.plan)
    assert version(item.app.database) == 5
    assert files(item.app.assets_dir) == item.originals


def test_a_post_migration_user_edit_is_not_overwritten_or_inverted(tmp_path):
    item = legacy(tmp_path)
    with exclusive_writer(item.app.root):
        migration.migrate(item.app, item.plan)
    item.app.rename_workspace(item.workspace, 'User edit after migration', 'Keep these new bytes.')
    changed = item.app.database.read_bytes()
    with exclusive_writer(item.app.root):
        with pytest.raises(TrustError, match='logical catalog changed'):
            migration.inverse(item.app, item.plan)
    assert version(item.app.database) == 6 and item.app.database.read_bytes() == changed
    with item.app.read(item.workspace) as db:
        assert db.execute('SELECT description FROM workspace_meta WHERE workspace=?',
                          (item.workspace,)).fetchone()[0] == 'Keep these new bytes.'
        assert 'edition' in {row[1] for row in db.execute(
            'PRAGMA table_info(academic_reference)')}
    assert files(item.app.assets_dir) == item.originals


@pytest.mark.parametrize('phase', ['before', 'after'])
def test_cancellation_retains_the_exact_observed_side_for_owned_recovery(tmp_path, phase):
    item = legacy(tmp_path)
    archive = files(item.snapshot)
    observed = []
    def cancelled():
        current = version(item.app.database)
        observed.append(current)
        return phase == 'before' or current == 6
    with exclusive_writer(item.app.root):
        with pytest.raises(UpdateCancelled):
            migration.migrate(item.app, item.plan, cancelled=cancelled)
        expected = 5 if phase == 'before' else 6
        assert version(item.app.database) == expected
        assert observed == ([5] if phase == 'before' else [5, 6])
        assert migration.catalog(item.app.database, required=expected) == item.plan['catalog']
        migration.inverse(item.app, item.plan)
        assert version(item.app.database) == 5
    assert files(item.snapshot) == archive and files(item.app.assets_dir) == item.originals


@pytest.mark.parametrize('field,value', [
    ('name', 'arbitrary-sql; DROP TABLE workspace_meta'),
    ('from_schema', True),
    ('to_schema', '6'),
    ('from_fingerprint', '0' * 64),
    ('to_fingerprint', '0' * 64),
    ('catalog', {'sha256': '0' * 64, 'tables': True, 'rows': 0}),
])
def test_journal_fields_cannot_supply_another_transition(tmp_path, field, value):
    item = legacy(tmp_path)
    plan = dict(item.plan, **{field: value})
    before = item.app.database.read_bytes()
    with pytest.raises(TrustError):
        migration.validate(plan)
    assert item.app.database.read_bytes() == before


def empty_declared_five(tmp_path):
    root = tmp_path / 'empty-existing-file'
    (root / 'originals').mkdir(parents=True)
    database = root / 'library.sqlite'
    with closing(sqlite3.connect(database)) as db:
        db.execute('PRAGMA user_version=5')
    app = open_existing_library(root, _maintenance_schema=5)
    return app, migration.binding(app)


@pytest.mark.parametrize('recovered_version', [0, 7])
def test_unexpected_observed_schema_is_refused_without_initialization(tmp_path, monkeypatch, recovered_version):
    app, captured = empty_declared_five(tmp_path)
    original_header = migration._header
    changed = []
    def header_then_change(selected, expected):
        original_header(selected, expected)
        # A real same-file header transition after the initial read models the
        # value a recovered journal may expose; no Storage is fabricated.
        with closing(sqlite3.connect(selected.database)) as db:
            db.execute('PRAGMA user_version=' + str(recovered_version))
        changed.append(selected.database.read_bytes())
    monkeypatch.setattr(migration, '_header', header_then_change)
    monkeypatch.setattr(migration, 'Storage', no_storage)
    with exclusive_writer(app.root):
        with pytest.raises(TrustError, match='observed catalog'):
            migration.recover_observed(app, captured)
    assert changed and app.database.read_bytes() == changed[0]
    with closing(sqlite3.connect(app.database)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == recovered_version
        assert not db.execute('SELECT 1 FROM sqlite_master').fetchone()


def test_schema_change_before_exact_storage_admission_cannot_initialize_empty_database(tmp_path, monkeypatch):
    app, captured = empty_declared_five(tmp_path)
    actual = migration.Storage
    changed = []
    def selected_storage(path, **options):
        assert path == app.database
        assert options == {'schema_version': 5, 'require_existing_schema': True}
        with closing(sqlite3.connect(path)) as db:
            db.execute('PRAGMA user_version=0')
        changed.append(path.read_bytes())
        return actual(path, **options)
    monkeypatch.setattr(migration, 'Storage', selected_storage)
    with exclusive_writer(app.root):
        with pytest.raises(ValueError, match='initialization or migration is refused'):
            migration.recover_observed(app, captured)
    assert changed and app.database.read_bytes() == changed[0]
    with closing(sqlite3.connect(app.database)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 0
        assert not db.execute('SELECT 1 FROM sqlite_master').fetchone()


def test_named_replacement_after_observer_close_cannot_enter_storage(tmp_path, monkeypatch):
    item = legacy(tmp_path)
    original = item.app.database.read_bytes()
    before = item.app.database.stat()
    original_native = (before.st_dev, before.st_ino)
    foreign = item.app.database.with_name('foreign-equal-byte.sqlite')
    shutil.copyfile(item.app.database, foreign)
    copied = foreign.stat()
    foreign_native = (copied.st_dev, copied.st_ino)
    assert foreign_native != original_native and foreign.read_bytes() == original
    actual, actual_reader = sqlite3.connect, migration._open_json_file
    replaced, readers = [], []
    def retained_reader(path):
        stream = actual_reader(path)
        readers.append(stream)
        return stream
    class ReplacingConnection(sqlite3.Connection):
        def close(self):
            super().close()
            assert len(readers) == 1 and not readers[0].closed
            # The observer is closed, but the independent identity handle must
            # remain held. MoveFileExW/os.replace cannot replace that Windows
            # destination even with FILE_SHARE_DELETE. Reuse the existing
            # FileRenameInfoEx POSIX replacement so this is a real substitution
            # on both hosts, without closing or weakening the production pin.
            replace_json_file(foreign, item.app.database)
            held, named = os.fstat(readers[0].fileno()), item.app.database.stat()
            assert (held.st_dev, held.st_ino) == original_native
            assert (named.st_dev, named.st_ino) == foreign_native
            replaced.append(item.app.database.read_bytes())
    def connect(path, *args, **kwargs):
        if str(path) == item.app.database.as_uri() + '?mode=rw' and not replaced:
            kwargs['factory'] = ReplacingConnection
        return actual(path, *args, **kwargs)
    monkeypatch.setattr(sqlite3, 'connect', connect)
    monkeypatch.setattr(migration, '_open_json_file', retained_reader)
    monkeypatch.setattr(migration, 'Storage', no_storage)
    with exclusive_writer(item.app.root):
        with pytest.raises(TrustError, match='changed|retained native'):
            migration.recover_observed(item.app, item.plan)
    assert replaced == [original] and item.app.database.read_bytes() == original
    assert not foreign.exists()
    assert len(readers) == 1 and readers[0].closed


def test_observed_connection_is_closed_before_exact_current_storage_owner(tmp_path, monkeypatch):
    item = legacy(tmp_path)
    actual_connect, actual_storage = sqlite3.connect, migration.Storage
    observations, admissions = [], []
    class Observed(sqlite3.Connection):
        closed = False
        def close(self):
            super().close()
            self.closed = True
    def connect(path, *args, **kwargs):
        if str(path) == item.app.database.as_uri() + '?mode=rw' and not observations:
            kwargs['factory'] = Observed
            result = actual_connect(path, *args, **kwargs)
            observations.append(result)
            return result
        return actual_connect(path, *args, **kwargs)
    def storage(path, **options):
        assert len(observations) == 1 and observations[0].closed
        assert options == {'schema_version': 5, 'require_existing_schema': True}
        admissions.append(path)
        return actual_storage(path, **options)
    monkeypatch.setattr(sqlite3, 'connect', connect)
    monkeypatch.setattr(migration, 'Storage', storage)
    with exclusive_writer(item.app.root):
        assert migration.recover_observed(item.app, item.plan, required=5) == 5
    assert admissions == [item.app.database] and observations[0].closed


def test_catalog_cancellation_preserves_source_and_complete_backup(tmp_path):
    item = legacy(tmp_path)
    source, archive = item.app.database.read_bytes(), files(item.snapshot)
    with pytest.raises(UpdateCancelled):
        migration.catalog(item.app.database, required=5, cancelled=lambda: True)
    assert item.app.database.read_bytes() == source and files(item.snapshot) == archive


HOT_CHILD = r"""
import json, os, sqlite3, sys
from pathlib import Path
database, proof = map(Path, sys.argv[1:])
db = sqlite3.connect(database, isolation_level=None)
assert db.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
db.execute('PRAGMA cache_size=1')
db.execute('PRAGMA cache_spill=ON')
db.execute('BEGIN IMMEDIATE')
db.execute("ALTER TABLE academic_reference ADD COLUMN edition TEXT NOT NULL DEFAULT '' CHECK(length(edition)<=4000)")
# ADD COLUMN dirties too few pages to guarantee a hot journal by itself. A
# fixture-only, uncommitted old-field write forces real cache spill; SQLite must
# roll back both it and the actual additive DDL before the V5 proof is accepted.
db.execute('UPDATE workspace_meta SET description=?', ('x' * 65536,))
journal = Path(str(database) + '-journal')
assert db.in_transaction and journal.stat().st_size > 512
assert db.execute('PRAGMA user_version').fetchone()[0] == 5
assert 'edition' in {row[1] for row in db.execute('PRAGMA table_info(academic_reference)')}
with proof.open('x', encoding='utf-8') as stream:
    json.dump({'phase': 'actual-edition-executed-uncommitted', 'journal_bytes': journal.stat().st_size,
               'cache_size': db.execute('PRAGMA cache_size').fetchone()[0],
               'spill_fixture': 'uncommitted workspace description'}, stream)
    stream.flush()
    os.fsync(stream.fileno())
os._exit(73)
"""


def test_real_hot_journal_recovers_v5_without_initialization_or_upgrade(tmp_path, monkeypatch):
    item = legacy(tmp_path, many=True)
    proof = tmp_path / 'actual-hot-journal.json'
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', HOT_CHILD,
                             str(item.app.database), str(proof)],
                            cwd=tmp_path, capture_output=True, text=True,
                            encoding='utf-8', timeout=30)
    assert result.returncode == 73, (result.returncode, result.stdout, result.stderr)
    observed = json.loads(proof.read_bytes())
    assert observed['phase'] == 'actual-edition-executed-uncommitted'
    assert observed['spill_fixture'] == 'uncommitted workspace description'
    assert observed['cache_size'] == 1 and observed['journal_bytes'] > 512
    journal = Path(str(item.app.database) + '-journal')
    assert journal.stat().st_size == observed['journal_bytes']
    with closing(sqlite3.connect(item.app.database.as_uri() + '?mode=ro', uri=True)) as db:
        with pytest.raises(sqlite3.OperationalError) as stopped:
            db.execute('PRAGMA user_version').fetchone()
        assert stopped.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
    actual, entered = migration.Storage, []
    def existing(path, **options):
        assert options == {'schema_version': 5, 'require_existing_schema': True}
        entered.append(path)
        return actual(path, **options)
    monkeypatch.setattr(migration, 'Storage', existing)
    with exclusive_writer(item.app.root):
        assert migration.recover_observed(item.app, item.plan, required=5) == 5
        assert migration.catalog(item.app.database, required=5) == item.plan['catalog']
    assert entered == [item.app.database] and not journal.exists()
    assert files(item.app.assets_dir) == item.originals
    assert version(item.app.database) == 5


@pytest.mark.parametrize('route,stop_at', [
    ('catalog', 'last-field'),
    ('prepare', 'first-field'),
    ('prepare', 'last-field'),
])
def test_stop_during_live_catalog_proof_preserves_source_and_snapshot(
        tmp_path, monkeypatch, route, stop_at):
    item = legacy(tmp_path)
    source = item.app.database.read_bytes()
    archive, originals = files(item.snapshot), files(item.app.assets_dir)
    actual_field, actual_catalog = migration._field, migration.catalog
    count, target, scanning = 0, None, False

    def field(digest, value):
        nonlocal count
        actual_field(digest, value)
        if scanning:
            count += 1

    def catalog(path, **options):
        nonlocal scanning
        scanning = Path(path) == item.app.database
        try:
            return actual_catalog(path, **options)
        finally:
            scanning = False

    monkeypatch.setattr(migration, '_field', field)
    monkeypatch.setattr(migration, 'catalog', catalog)
    # Determine the actual final hashed field of this complete V5 fixture.
    assert migration.catalog(item.app.database, required=5) == item.plan['catalog']
    assert count > 1
    target = 1 if stop_at == 'first-field' else count
    count = 0

    def cancelled():
        return count >= target

    with exclusive_writer(item.app.root):
        with pytest.raises(UpdateCancelled):
            if route == 'catalog':
                migration.catalog(item.app.database, required=5, cancelled=cancelled)
            else:
                migration.prepare(item.app, item.snapshot, item.receipt,
                                  migration.binding(item.app), cancelled=cancelled)
    assert count >= target
    assert item.app.database.read_bytes() == source
    assert files(item.snapshot) == archive
    assert files(item.app.assets_dir) == originals
    assert version(item.app.database) == 5
    # Retry without Stop using the same real library and completed snapshot.
    with exclusive_writer(item.app.root):
        assert migration.prepare(item.app, item.snapshot, item.receipt,
                                 migration.binding(item.app)) == item.plan
