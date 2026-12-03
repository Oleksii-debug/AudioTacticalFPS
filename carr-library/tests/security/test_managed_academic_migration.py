"""Real signed V5-to-V6 transactions and native SQLite crash cuts.

Portable setup/registry/protected-store boundaries reuse existing fixtures.
V5 is freshly restored from an authored historical snapshot, never downgraded
in place. Native Windows migration is separately qualified; no native result is inherited here.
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

import pytest

from carr_library.application import LibraryApp, open_existing_library
from carr_library.extract.page_ocr import Config
from carr_library.ingest.worker import prepare_request, load_request
from carr_library.library_backup import create_backup, verify_backup, restore_backup
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security import academic_migration as migration
from carr_library.security import maintenance as entry
from carr_library.security._files import TrustError, atomic_write, json_bytes
from carr_library.security.anchors import Anchor
from carr_library.security.managed_installation import ManagedUpdateTransaction
from carr_library.storage.revisions import Storage, _expected_signature, _schema_signature
from carr_library.storage.schema_identity import expected_schema_fingerprint
from tests.storage.backup_compat_fixture import academic_v5_snapshot
from .test_managed_maintenance_entry import configured, invoke, cli
from .test_managed_installation import FixtureRegistration, FixtureSetupAdapter, maintenance, managed

ROOT = Path(__file__).resolve().parents[2]
NAME = migration.NAME


class DiskAnchor:
    """Explicit private test substitute for the Windows protected vault."""
    def __init__(self, path, *, cut=None):
        self.path, self.cut = Path(path), cut

    def load(self):
        return Anchor.decode(self.path.read_bytes())

    def compare_and_set(self, expected, replacement, *, guard=lambda: None):
        assert self.load() == expected
        guard()
        assert self.load() == expected
        atomic_write(self.path, replacement.encode())
        if self.cut == 'anchor-committed':
            os._exit(73)


def version(path):
    with closing(sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)) as db:
        return db.execute('PRAGMA user_version').fetchone()[0]


def _historical(value, tmp_path, *, many=False):
    d = value.data
    with d.app.write(d.workspace) as db:
        reference = AcademicLibrary(db, d.workspace).create(
            title='Preserved reference', authors=('Original author',),
            year='1998', notes='Private source notes.')
        value.reference_id = reference.id
    # A real unstarted request exercises the complete pending graph. Its
    # default profile keeps this transition inside existing maintenance limits.
    queued = tmp_path / 'prepared-original.txt'
    queued.write_text('A genuine pending source — Україна Slovensko.', encoding='utf-8')
    metadata = dict(title='Prepared source', authors=(), language=None, edition=None,
                    volume=None, collections=(), work_id=None, edition_id=None)
    planned = prepare_request(d.app.root, d.workspace, queued, metadata, Config())
    assert planned['version'] == 1 and planned['state'] == 'pending'
    value.pending_request_id = planned['request_id']
    if many:
        source = tmp_path / 'many-original-fields.txt'
        fields = tuple('Field ' + str(i) + ': ' + 'x'*128 for i in range(1000))
        source.write_text('\f'.join(fields), encoding='utf-8')
        assert len(fields) == 1000 and source.stat().st_size < 256 * 1024
        # The existing strict legacy TXT profile admits these 1,000 fields;
        # no large-source journal or broader backup capacity is selected.
        result = d.app.import_file(d.workspace, source, timeout=60)
        assert result['state'] == 'complete' and result['verified'] is True, result
    from carr_library.reader.appearance import ReaderAppearancePreferences, save_appearance
    save_appearance(d.app.root, ReaderAppearancePreferences(zoom_percent=125), expected_token=None)
    private = tmp_path / 'authored-released-snapshot'
    create_backup(d.app, private)
    manifest = json.loads((private / 'manifest.json').read_bytes())
    academic_v5_snapshot(private, manifest)
    raw = json_bytes(manifest)
    (private / 'manifest.json').write_bytes(raw)
    checksum = sha256(raw).hexdigest()
    assert verify_backup(private, checksum)['schema_version'] == 5
    target = restore_backup(private, tmp_path / 'actual-v5-source', checksum)
    d.app = open_existing_library(target, _maintenance_schema=5)
    restored_request = load_request(target, planned['request_id'])
    assert restored_request['request_id'] == planned['request_id']
    assert restored_request['workspace'] == planned['workspace']
    assert restored_request['metadata'] == planned['metadata']
    assert restored_request['config'] == planned['config']
    assert Path(restored_request['source']).read_bytes() == queued.read_bytes()
    value.options['data'] = target
    value.options['data_migration'] = NAME
    anchor_path = tmp_path / 'synthetic-protected-state.json'
    atomic_write(anchor_path, d.anchor.load().encode())
    d.anchor = DiskAnchor(anchor_path)
    value.anchor_path = anchor_path
    value.before_catalog = migration.catalog(d.app.database, required=5)
    value.before_original = d.app.assets.resolve(d.book['asset']).read_bytes()
    value.historical = private, checksum
    return value


@pytest.fixture
def legacy(configured, tmp_path):
    value = _historical(configured, tmp_path)
    yield value


def _record(value):
    return json.loads(value.data.tx.journal.read_bytes())


def _old_program(value):
    d = value.data
    assert maintenance.inventory(d.root / 'app') == d.old_files
    assert (d.root / maintenance.OWNER).read_bytes() == d.old_owner
    assert (d.root / maintenance.MARKER).read_bytes() == d.old_marker
    assert d.registration.snapshot(d.root) == d.before_wrapper
    assert d.anchor.load().sequence == 1
    assert version(d.app.database) == 5
    assert migration.catalog(d.app.database, required=5) == value.before_catalog
    assert d.app.assets.resolve(d.book['asset']).read_bytes() == value.before_original


def test_public_cli_keeps_verified_v5_snapshot_then_migrates_and_reopens(legacy, tmp_path, capsys):
    value, d = legacy, legacy.data
    assert cli(value) == 0
    report = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert report['status'] == 'complete' and report['data_migration'] == NAME
    record = _record(value)
    assert record['version'] == 2 and record['phase'] == 'complete'
    assert record['migration']['catalog'] == value.before_catalog
    assert version(d.app.database) == 6 and d.anchor.load().sequence == 2
    assert migration.catalog(d.app.database, required=6) == value.before_catalog
    backup = Path(report['backup'])
    assert verify_backup(backup, report['backup_sha256'])['schema_version'] == 5
    assert version(backup / 'library.sqlite') == 5
    restored = restore_backup(backup, tmp_path / 'fresh-v5', report['backup_sha256'])
    assert version(restored / 'library.sqlite') == 5
    app = LibraryApp(restored)
    assert version(app.database) == 6
    row = app.search(d.workspace, 'Ukrainian')[0]
    assert app.copy(d.workspace, row.ref, row.revision, field='quote') == 'Ukrainian'
    assert app.assets.resolve(d.book['asset']).read_bytes() == value.before_original
    assert invoke(value, 'recover')['status'] == 'complete'


def test_ordinary_opener_and_unmodified_old_target_policy_remain_strict(legacy):
    value, d = legacy, legacy.data
    before = d.app.database.read_bytes()
    with pytest.raises(ValueError, match='schema'):
        open_existing_library(d.app.root)
    options = dict(value.options)
    options.pop('data_migration')
    with pytest.raises(ValueError, match='schema'):
        entry.run_maintenance('apply', **options)
    from dataclasses import replace
    from carr_library.security.updates import LocalRepositoryClient
    client = LocalRepositoryClient(value.cache.parent / 'old-policy-cache',
                                   replace(d.tx.policy, data_schema=5))
    with pytest.raises(TrustError, match='schema|migration'):
        client.check(value.repository.root, value.repository.target_path)
    assert d.app.database.read_bytes() == before and not d.tx.journal.exists()


def test_explicit_transition_refuses_an_already_v6_source(configured):
    with pytest.raises(TrustError, match='source schema'):
        invoke(configured, data_migration=NAME)
    assert configured.data.adapter.started == 0 and not configured.data.tx.journal.exists()


@pytest.mark.parametrize('failure', [RuntimeError, KeyboardInterrupt, SystemExit])
def test_real_committed_edition_is_inverted_before_old_program_readiness(legacy, monkeypatch, failure):
    original = migration.migrate
    def interrupted(app, plan, **kwargs):
        original(app, plan, **kwargs)
        assert version(app.database) == 6
        raise failure('after the actual edition commit')
    monkeypatch.setattr(migration, 'migrate', interrupted)
    with pytest.raises(failure, match='actual edition'):
        invoke(legacy)
    _old_program(legacy)
    assert _record(legacy)['phase'] == 'rolled-back'
    assert invoke(legacy, 'recover')['status'] == 'rolled-back'


def test_actual_health_failure_inverts_data_before_full_wrapper_rollback(legacy):
    legacy.data.adapter.failure = 'health'
    with pytest.raises(TrustError, match='health'):
        invoke(legacy)
    _old_program(legacy)
    assert _record(legacy)['phase'] == 'rolled-back'


def test_cancel_after_actual_migration_preserves_original_v5_recovery(legacy):
    def cancelled():
        return version(legacy.data.app.database) == 6
    with pytest.raises(Exception, match='cancel'):
        invoke(legacy, cancelled=cancelled)
    _old_program(legacy)
    assert _record(legacy)['phase'] == 'rolled-back'


def test_successful_anchor_write_then_exception_never_inverts_data(legacy, monkeypatch):
    anchor = legacy.data.anchor
    actual = anchor.compare_and_set
    def committed(*args, **kwargs):
        actual(*args, **kwargs)
        raise SystemExit('after the genuine protected-state fixture write')
    monkeypatch.setattr(anchor, 'compare_and_set', committed)
    with pytest.raises(SystemExit, match='genuine'):
        invoke(legacy)
    assert anchor.load().sequence == 2
    assert version(legacy.data.app.database) == 6
    assert maintenance.marker(legacy.data.root)['state'] == 'updating'
    assert invoke(legacy, 'recover')['status'] == 'complete'
    assert version(legacy.data.app.database) == 6
    assert maintenance.marker(legacy.data.root)['state'] == 'complete'


def test_unrelated_anchor_drift_never_authorizes_inverse(legacy, monkeypatch):
    actual = legacy.data.adapter.health
    def changed(*args):
        assert actual(*args)
        atomic_write(legacy.anchor_path, Anchor(99, 'e'*64, legacy.data.anchor.load().max_utc).encode())
        raise RuntimeError('independent protected state changed')
    monkeypatch.setattr(legacy.data.adapter, 'health', changed)
    with pytest.raises(RuntimeError, match='independent'):
        invoke(legacy)
    assert version(legacy.data.app.database) == 6
    with pytest.raises(TrustError, match='Protected update state changed'):
        invoke(legacy, 'recover')
    assert version(legacy.data.app.database) == 6
    assert maintenance.marker(legacy.data.root)['state'] == 'updating'


@pytest.mark.parametrize('target', ['catalog', 'edition', 'original', 'appearance', 'pending'])
def test_last_false_callback_cannot_commit_changed_live_graph(legacy, target):
    d = legacy.data
    observed = {}
    def cancelled():
        if not observed and d.tx.journal.exists() and _record(legacy)['phase'] == 'health-checked':
            assert version(d.app.database) == 6
            if target == 'edition':
                with d.app.write(d.workspace) as db:
                    AcademicLibrary(db, d.workspace).update(
                        legacy.reference_id, edition='New edition data')
                observed['edition'] = d.app.database.read_bytes()
            elif target == 'catalog':
                with closing(sqlite3.connect(d.app.database)) as db:
                    db.execute('UPDATE workspace_meta SET description=? WHERE workspace=?',
                               ('Foreign callback edit', d.workspace))
                    db.commit()
                observed['catalog'] = True
            else:
                if target == 'original':
                    path = d.app.assets.resolve(d.book['asset'])
                    changed = b'!' + path.read_bytes()[1:]
                elif target == 'appearance':
                    path = d.app.root / 'state/ui/reader-appearance.json'
                    value = json.loads(path.read_bytes())
                    value['preferences']['zoom_percent'] = 200
                    changed = json_bytes(value)
                else:
                    path = d.app.root / 'import-requests' / (legacy.pending_request_id + '.json')
                    assert path.is_file(), 'the actual restored prepared request is required'
                    value = json.loads(path.read_bytes())
                    value['unreviewed_callback_field'] = True
                    changed = json_bytes(value)
                old = path.stat()
                path.write_bytes(changed)
                os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
                observed.update(path=path, changed=changed)
        return False
    with pytest.raises(Exception):
        invoke(legacy, cancelled=cancelled)
    assert observed and d.anchor.load().sequence == 1
    assert version(d.app.database) == 6
    assert maintenance.marker(d.root)['state'] == 'updating'
    assert (d.root / 'app/version.txt').read_text() == '3.2.0'
    if 'path' in observed:
        assert observed['path'].read_bytes() == observed['changed']
    with pytest.raises(Exception):
        invoke(legacy, 'recover')
    assert maintenance.marker(d.root)['state'] == 'updating'
    assert version(d.app.database) == 6
    if 'edition' in observed:
        assert d.app.database.read_bytes() == observed['edition']
        with d.app.read(d.workspace) as db:
            assert AcademicLibrary(db, d.workspace).get(legacy.reference_id).edition == 'New edition data'


def test_new_hardlinked_journal_is_refused_before_storage_recovery(legacy, tmp_path, monkeypatch):
    d = legacy.data
    foreign = tmp_path / 'foreign-journal'
    foreign.write_bytes(b'Foreign bytes that SQLite must never touch.')
    linked = Path(str(d.app.database) + '-journal')
    called, bound = False, False
    actual_open = entry.open_existing_library
    def opened(*args, **kwargs):
        nonlocal bound
        result = actual_open(*args, **kwargs)
        bound = True
        return result
    monkeypatch.setattr(entry, 'open_existing_library', opened)
    def cancelled():
        nonlocal called
        if bound and not called:
            os.link(foreign, linked)
            called = True
        return False
    before = d.app.database.read_bytes()
    try:
        with pytest.raises(ValueError):
            invoke(legacy, cancelled=cancelled)
        assert called and foreign.read_bytes() == b'Foreign bytes that SQLite must never touch.'
        assert d.app.database.read_bytes() == before
        assert d.adapter.started == 0 and not d.tx.journal.exists()
    finally:
        linked.unlink(missing_ok=True)


def test_equal_byte_foreign_database_is_refused_after_review(legacy, monkeypatch, tmp_path):
    d = legacy.data
    real = d.adapter.health
    def substituted(*args):
        assert real(*args)
        replacement = tmp_path / 'equal-database'
        shutil.copyfile(d.app.database, replacement)
        before = d.app.database.stat().st_ino
        os.replace(replacement, d.app.database)
        assert d.app.database.stat().st_ino != before
        return True
    monkeypatch.setattr(d.adapter, 'health', substituted)
    with pytest.raises(TrustError, match='identity|changed'):
        invoke(legacy)
    assert d.anchor.load().sequence == 1
    assert version(d.app.database) == 6
    assert maintenance.marker(d.root)['state'] == 'updating'


@pytest.mark.parametrize('old_version', [3, 4])
def test_source_preserving_backup_never_upgrades_older_schema(tmp_path, old_version):
    root = tmp_path / 'older-library'
    root.mkdir()
    (root / 'originals').mkdir()
    with closing(Storage(root / 'library.sqlite', schema_version=old_version)) as storage:
        storage.check()
    app = open_existing_library(root, _maintenance_schema=5)
    before = app.database.read_bytes()
    target = tmp_path / 'must-not-complete'
    with pytest.raises(ValueError, match='exact observed'):
        create_backup(app, target, source_schema_version=5)
    assert version(app.database) == old_version
    assert app.database.read_bytes() == before and not target.exists()


@pytest.mark.parametrize('replacement', [False, True], ids=['same-inode-v4', 'foreign-inode-v4'])
def test_inventory_callback_cannot_smuggle_v4_into_source_preserving_storage(
        tmp_path, monkeypatch, replacement):
    from carr_library import library_backup as backups
    from carr_library.reader.appearance import ReaderAppearancePreferences, save_appearance
    root = tmp_path / 'empty-v5'
    root.mkdir()
    (root / 'originals').mkdir()
    with closing(Storage(root / 'library.sqlite', schema_version=5)) as storage:
        storage.check()
    save_appearance(root, ReaderAppearancePreferences(zoom_percent=125), expected_token=None)
    app = open_existing_library(root, _maintenance_schema=5)
    actual = backups._preserved_source_schema
    armed, changed = False, None
    def observed(*args, **kwargs):
        nonlocal armed
        result = actual(*args, **kwargs)
        armed = True
        return result
    monkeypatch.setattr(backups, '_preserved_source_schema', observed)
    def cancelled():
        nonlocal changed
        if armed and changed is None:
            if replacement:
                other = tmp_path / 'real-v4.sqlite'
                with closing(Storage(other, schema_version=4)) as storage:
                    storage.check()
                os.replace(other, app.database)
            else:
                old_names = {(kind, name) for kind, name, _, _ in _expected_signature(4)}
                additions = [(kind, name, sql) for kind, name, _, sql in _expected_signature(5)
                             if (kind, name) not in old_names]
                with closing(sqlite3.connect(app.database)) as db:
                    db.execute('BEGIN IMMEDIATE')
                    for kind in ('trigger', 'view', 'index', 'table'):
                        for actual_kind, name, sql in additions:
                            if actual_kind == kind and sql is not None:
                                db.execute('DROP ' + kind.upper() + ' "' + name.replace('"', '""') + '"')
                    db.execute('PRAGMA user_version=4')
                    assert _schema_signature(db) == _expected_signature(4)
                    db.commit()
            changed = app.database.read_bytes()
        return False
    target = tmp_path / 'must-not-complete'
    with pytest.raises(ValueError, match='changed|exact observed'):
        create_backup(app, target, source_schema_version=5, cancelled=cancelled)
    assert changed is not None and app.database.read_bytes() == changed
    assert version(app.database) == 4 and not (target / 'manifest.json').exists()


def _child(state_path, cut):
    """Run the real public entry; only existing portable OS boundaries are fixtures."""
    state = json.loads(Path(state_path).read_bytes())
    root, data = Path(state['program']), Path(state['data'])
    registration = FixtureRegistration.__new__(FixtureRegistration)
    registration.root = root
    registration.directory = Path(state['registration'])
    registration.path = registration.directory / 'registration.json'
    registration.menu_root = registration.directory / 'menu'
    adapter = FixtureSetupAdapter(root, registration, Path(state['payload']))
    if cut == 'data-reversed':
        adapter.failure = 'health'
    anchor = DiskAnchor(state['anchor'], cut=cut)
    entry.WindowsVaultAnchor = lambda *args, **kwargs: anchor
    entry.WindowsManagedSetupAdapter = lambda owner: adapter
    actual_write = ManagedUpdateTransaction._write
    def written(self, record, phase):
        actual_write(self, record, phase)
        if phase == cut:
            os._exit(73)
    ManagedUpdateTransaction._write = written
    if cut == 'edition-uncommitted':
        from carr_library.storage import revisions
        actual_connect = sqlite3.connect
        class ExitConnection(sqlite3.Connection):
            def execute(self, sql, *args, **kwargs):
                selected_edition = sql.lstrip().upper().startswith(
                    'ALTER TABLE ACADEMIC_REFERENCE ADD COLUMN EDITION ')
                if selected_edition:
                    # Bound the real selected connection before its actual
                    # edition statement; the current Storage has no cache hook.
                    assert self.in_transaction
                    super().execute('PRAGMA cache_size=1')
                    super().execute('PRAGMA cache_spill=ON')
                result = super().execute(sql, *args, **kwargs)
                if selected_edition:
                    # Only this crash fixture adds transient overflow pages.
                    # The real ADD COLUMN alone need not spill before commit.
                    # Recovery must remove both changes and match exact V5.
                    super().execute('UPDATE workspace_meta SET description=?', ('x' * 65536,))
                    journal = Path(str(data / 'library.sqlite') + '-journal')
                    assert self.in_transaction and journal.stat().st_size > 512
                    assert super().execute('PRAGMA user_version').fetchone()[0] == 5
                    assert 'edition' in {row[1] for row in super().execute(
                        'PRAGMA table_info(academic_reference)')}
                    atomic_write(Path(state['hot_proof']), json_bytes({
                        'phase': 'actual-edition-executed-uncommitted',
                        'journal_bytes': journal.stat().st_size,
                        'cache_size': super().execute('PRAGMA cache_size').fetchone()[0],
                        'spill_fixture': 'uncommitted workspace description'}))
                    os._exit(73)
                return result
        def connect(*args, **kwargs):
            if args and str(args[0]) == str(data / 'library.sqlite'):
                kwargs['factory'] = ExitConnection
            return actual_connect(*args, **kwargs)
        revisions.sqlite3.connect = connect
    result = entry.run_maintenance('apply', maintenance=maintenance, **state['options'])
    raise AssertionError(('The requested native crash cut was not reached', cut, result))


def _crash(value, tmp_path, cut):
    import bootstrap
    state = dict(
        program=str(value.data.root), data=str(value.data.app.root),
        registration=str(value.data.registration.directory),
        payload=str(value.data.adapter.payload), anchor=str(value.anchor_path),
        hot_proof=str(tmp_path / 'actual-hot-journal.json'),
        options={key: str(item) if isinstance(item, Path) else item
                 for key, item in value.options.items() if key != 'maintenance'})
    path = tmp_path / 'child-state.json'
    path.write_bytes(json_bytes(state))
    package = Path(entry.__file__).resolve().parents[2]
    boot_parent = Path(bootstrap.__file__).resolve().parent.parent
    script = (
        'import sys\nfrom pathlib import Path\n'
        'sys.path[:0] = [sys.argv[1], sys.argv[2]]\n'
        'import bootstrap\nfrom carr_library.security import maintenance\n'
        'assert Path(maintenance.__file__).resolve() == Path(sys.argv[3]).resolve()\n'
        'assert Path(bootstrap.__file__).resolve() == Path(sys.argv[4]).resolve()\n'
        'sys.path.insert(0,sys.argv[5])\n'
        'from tests.security.test_managed_academic_migration import _child\n'
        '_child(sys.argv[6],sys.argv[7])\n')
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', script, str(package), str(boot_parent),
         str(Path(entry.__file__).resolve()), str(Path(bootstrap.__file__).resolve()),
         str(ROOT), str(path), cut],
        cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert result.returncode == 73, (cut, result.returncode, result.stdout, result.stderr)
    return state


@pytest.mark.parametrize('cut', [
    'migrating-data', 'data-migrated', 'health-checked',
    'data-reversed', 'anchor-committed', 'complete'])
def test_abrupt_process_death_recovers_correct_side_of_anchor(legacy, tmp_path, cut):
    _crash(legacy, tmp_path, cut)
    expected_version = 6 if cut in ('data-migrated', 'health-checked', 'anchor-committed', 'complete') else 5
    assert version(legacy.data.app.database) == expected_version
    state = legacy.data.anchor.load()
    result = invoke(legacy, 'recover')
    if cut in ('anchor-committed', 'complete'):
        assert state.sequence == 2 and result['status'] == 'complete'
        assert version(legacy.data.app.database) == 6
        assert migration.catalog(legacy.data.app.database, required=6) == legacy.before_catalog
        assert maintenance.marker(legacy.data.root)['state'] == 'complete'
    else:
        assert state.sequence == 1 and result['status'] == 'rolled-back'
        _old_program(legacy)
    assert invoke(legacy, 'recover')['status'] == result['status']


def test_real_uncommitted_edition_spill_is_recovered_only_under_actual_owners(
        configured, tmp_path, monkeypatch):
    value = _historical(configured, tmp_path, many=True)
    state = _crash(value, tmp_path, 'edition-uncommitted')
    proof = json.loads(Path(state['hot_proof']).read_bytes())
    assert proof['phase'] == 'actual-edition-executed-uncommitted'
    assert proof['spill_fixture'] == 'uncommitted workspace description'
    assert proof['journal_bytes'] > 512 and proof['cache_size'] == 1
    journal = Path(str(value.data.app.database) + '-journal')
    assert journal.is_file() and journal.stat().st_size == proof['journal_bytes']
    with closing(sqlite3.connect(value.data.app.database.as_uri() + '?mode=ro', uri=True)) as db:
        with pytest.raises(sqlite3.OperationalError) as stopped:
            db.execute('PRAGMA user_version').fetchone()
        assert stopped.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
    actual = migration.recover_observed
    checked = []
    def guarded(app, expected, **kwargs):
        from carr_library.ingest.writer_guard import exclusive_writer, WriterBusy
        from carr_library.installation_lease import installation_lease
        import threading
        outcomes = []
        def competitor():
            try:
                with exclusive_writer(app.root):
                    outcomes.append('wrongly-admitted')
            except WriterBusy:
                outcomes.append('writer-refused')
        thread = threading.Thread(target=competitor)
        thread.start()
        thread.join(5)
        assert not thread.is_alive() and outcomes == ['writer-refused']
        with pytest.raises(RuntimeError):
            with installation_lease(value.data.root):
                pytest.fail('The installed app entered during hot-journal recovery.')
        checked.append(True)
        return actual(app, expected, **kwargs)
    monkeypatch.setattr(migration, 'recover_observed', guarded)
    assert invoke(value, 'recover')['status'] == 'rolled-back'
    assert checked and not journal.exists()
    _old_program(value)


def test_inverse_failure_cannot_make_old_program_ready(legacy, monkeypatch):
    legacy.data.adapter.failure = 'health'
    actual = migration.inverse
    called = []
    def refused(*args, **kwargs):
        called.append(True)
        raise OSError('actual inverse boundary refused')
    monkeypatch.setattr(migration, 'inverse', refused)
    with pytest.raises(OSError, match='inverse boundary'):
        invoke(legacy)
    assert called and version(legacy.data.app.database) == 6
    assert legacy.data.anchor.load().sequence == 1
    assert maintenance.marker(legacy.data.root)['state'] == 'updating'
    monkeypatch.setattr(migration, 'inverse', actual)
    assert invoke(legacy, 'recover')['status'] == 'rolled-back'
    _old_program(legacy)


def test_migration_selection_cannot_reinterpret_a_version_one_journal(configured, monkeypatch):
    d = configured.data
    d.adapter.failure = 'health'
    with pytest.raises(TrustError, match='health'):
        invoke(configured)
    assert json.loads(d.tx.journal.read_bytes())['version'] == 1
    def forbidden(*args, **kwargs):
        raise AssertionError('Version-one recovery cannot enter migration Storage.')
    monkeypatch.setattr(migration, 'recover_observed', forbidden)
    with pytest.raises(TrustError, match='version-one'):
        invoke(configured, 'recover', data_migration=NAME)
    assert maintenance.marker(d.root)['state'] == 'complete'
    assert version(d.app.database) == 6



def _committed_before_final_journal(value, monkeypatch):
    """Cut after real protected commit and program readiness, before the last record."""
    actual_write = ManagedUpdateTransaction._write

    def interrupted(transaction, record, phase):
        if phase == 'complete':
            raise OSError('Interrupted after committed B became runnable.')
        return actual_write(transaction, record, phase)

    with monkeypatch.context() as patch:
        patch.setattr(ManagedUpdateTransaction, '_write', interrupted)
        with pytest.raises(OSError, match='committed B became runnable'):
            invoke(value)
    d = value.data
    assert d.anchor.load().sequence == 2
    assert maintenance.marker(d.root)['state'] == 'complete'
    assert (d.root / 'app/version.txt').read_text() == '3.2.0'
    assert _record(value)['phase'] == 'health-checked'
    assert version(d.app.database) == 6


@pytest.mark.parametrize('journal_mode', ['DELETE', 'WAL'])
def test_committed_runnable_b_recovery_preserves_new_editions_notes_and_sources(
        legacy, monkeypatch, journal_mode):
    value, d = legacy, legacy.data
    _committed_before_final_journal(value, monkeypatch)
    # The ordinary current application can now run. Its later accepted data is
    # not required to equal the old migration-default catalog or source graph.
    current = LibraryApp(d.app.root)
    current.rename_workspace(d.workspace, 'Later B workspace', 'New private workspace notes.')
    with current.write(d.workspace) as db:
        reference = AcademicLibrary(db, d.workspace).update(
            value.reference_id, edition='Третє, виправлене',
            notes='Later B private bibliography notes — retain exactly.')
    imported = current.add_text(d.workspace, 'Later B retained source',
                                'A new immutable source created after protected commit.')
    assert imported['state'] == 'complete'
    with closing(sqlite3.connect(current.database)) as db:
        assert db.execute('PRAGMA journal_mode=' + journal_mode).fetchone()[0] == journal_mode.lower()
    assert not any(Path(str(current.database) + suffix).exists()
                   for suffix in ('-wal', '-shm', '-journal'))
    original_database = current.database.read_bytes()
    original_sources = {path.name: path.read_bytes() for path in current.assets_dir.iterdir()}
    committed = d.anchor.load()

    def no_old_program(*args, **kwargs):
        pytest.fail('Protected B recovery must never restore the old program or invert V6 data.')

    with monkeypatch.context() as patch:
        patch.setattr(d.adapter, 'restore', no_old_program)
        patch.setattr(migration, 'inverse', no_old_program)
        assert invoke(value, 'recover')['status'] == 'complete'
        assert invoke(value, 'recover')['status'] == 'complete'
    assert _record(value)['phase'] == 'complete'
    assert d.anchor.load() == committed
    assert maintenance.marker(d.root)['state'] == 'complete'
    assert current.database.read_bytes() == original_database
    assert {path.name: path.read_bytes() for path in current.assets_dir.iterdir()} == original_sources
    # Observe recovery's sidecars before test-owned SQLite reads: even a
    # closed mode=ro WAL connection can leave its own empty -wal and -shm.
    assert not any(Path(str(current.database) + suffix).exists()
                   for suffix in ('-wal', '-shm', '-journal'))
    assert version(current.database) == 6
    with current.read(d.workspace) as db:
        assert AcademicLibrary(db, d.workspace).get(value.reference_id) == reference
        assert db.execute('SELECT description FROM workspace_meta WHERE workspace=?',
                          (d.workspace,)).fetchone()[0] == 'New private workspace notes.'
    close = getattr(current, 'close_search', None)
    if close is not None:
        assert close() is True


@pytest.mark.parametrize('changed', ['health', 'schema', 'program', 'anchor'])
def test_committed_runnable_b_recovery_refuses_invalid_state_without_data_reversal(
        legacy, monkeypatch, changed):
    value, d = legacy, legacy.data
    _committed_before_final_journal(value, monkeypatch)
    with d.app.write(d.workspace) as db:
        AcademicLibrary(db, d.workspace).update(
            value.reference_id, edition='Retained B edition', notes='Retained B private notes.')
    if changed == 'health':
        d.adapter.failure = 'health'
    elif changed == 'schema':
        with closing(sqlite3.connect(d.app.database)) as db:
            db.execute('PRAGMA user_version=5')
    elif changed == 'program':
        with (d.root / 'app/version.txt').open('a') as stream:
            stream.write(' foreign modification')
    else:
        atomic_write(value.anchor_path, Anchor(99, 'e'*64, d.anchor.load().max_utc).encode())
    current_database = d.app.database.read_bytes()
    current_anchor = d.anchor.load()

    def no_old_program(*args, **kwargs):
        pytest.fail('Rejected committed recovery must retain B and every current database byte.')

    with monkeypatch.context() as patch:
        patch.setattr(d.adapter, 'restore', no_old_program)
        patch.setattr(migration, 'inverse', no_old_program)
        with pytest.raises((TrustError, ValueError, RuntimeError)):
            invoke(value, 'recover')
    assert d.app.database.read_bytes() == current_database
    assert d.anchor.load() == current_anchor
    assert maintenance.marker(d.root)['state'] == 'complete'
    assert (d.root / 'app/version.txt').read_text().startswith('3.2.0')
    assert _record(value)['phase'] == 'health-checked'

def test_completed_receipt_allows_real_user_edits_and_next_same_schema_update(legacy, tmp_path):
    import io
    from zipfile import ZipFile, ZIP_DEFLATED
    from .test_managed_installation import _payload, builder
    value, d = legacy, legacy.data
    assert invoke(value)['status'] == 'complete'
    d.app.rename_workspace(d.workspace, 'A legitimate post-update edit', 'Keep these new bytes')
    with d.app.write(d.workspace) as db:
        reference = AcademicLibrary(db, d.workspace).update(
            value.reference_id, edition='Друге, виправлене')
    assert invoke(value, 'recover')['status'] == 'complete'
    with d.app.read(d.workspace) as db:
        assert db.execute('SELECT description FROM workspace_meta WHERE workspace=?',
                          (d.workspace,)).fetchone()[0] == 'Keep these new bytes'
        assert AcademicLibrary(db, d.workspace).get(value.reference_id) == reference
    payload = tmp_path / 'payload-C'
    checksum = _payload(payload, '3.3.0', '3'*40)
    prepared = tmp_path / 'prepared-C'
    receipt = builder.prepare(payload, prepared, manifest_sha256=checksum)
    setup = b'SYNTHETIC setup C, selected by actual signed metadata; never execute'
    receipt.update(status='BUILT_NOT_INSTALLED', setup_sha256=sha256(setup).hexdigest(),
                   setup_bytes=len(setup), toolchain={'synthetic_fixture': True})
    buffer = io.BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('ResonanceSetup.exe', setup)
        archive.writestr('setup-build.json', json_bytes(receipt))
    value.repository.advance()
    value.repository.publish(buffer.getvalue(), build=3, custom={'version': '3.3.0'})
    d.adapter = FixtureSetupAdapter(d.root, d.registration, prepared / 'payload')
    options = dict(value.options)
    options.pop('data_migration')
    options['package_sha256'] = sha256(buffer.getvalue()).hexdigest()
    result = entry.run_maintenance('apply', **options)
    assert result['status'] == 'complete' and d.anchor.load().sequence == 3
    assert (d.root / 'app/version.txt').read_text() == '3.3.0'
    assert verify_backup(Path(result['backup']), result['backup_sha256'])['schema_version'] == 6
    with d.app.read(d.workspace) as db:
        assert db.execute('SELECT description FROM workspace_meta WHERE workspace=?',
                          (d.workspace,)).fetchone()[0] == 'Keep these new bytes'
        assert AcademicLibrary(db, d.workspace).get(value.reference_id) == reference


@pytest.mark.parametrize('changed', ['anchor', 'schema', 'program'])
def test_terminal_receipt_does_not_hide_incompatible_current_state(legacy, changed):
    d = legacy.data
    assert invoke(legacy)['status'] == 'complete'
    if changed == 'anchor':
        atomic_write(legacy.anchor_path, Anchor(99, 'f'*64, d.anchor.load().max_utc).encode())
    elif changed == 'schema':
        with closing(sqlite3.connect(d.app.database)) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('ALTER TABLE academic_reference DROP COLUMN edition')
            db.execute('PRAGMA user_version=5')
            db.commit()
    else:
        with (d.root / 'app/version.txt').open('a') as stream:
            stream.write(' foreign modification')
    with pytest.raises((TrustError, ValueError)):
        invoke(legacy, 'recover')


def test_ordinary_operator_argument_set_does_not_gain_migration_authority():
    raw = ['apply', '--program', 'program', '--data', 'data', '--recovery', 'recovery',
           '--repository', 'repository', '--bootstrap', 'root.json',
           '--bootstrap-sha256', 'a'*64, '--product', 'resonance', '--channel', 'stable',
           '--current-build', '1', '--cache', 'cache', '--target', 'targets/setup.zip',
           '--anchor-profile', 'profile', '--anchor-reference', 'reference',
           '--package-sha256', 'b'*64]
    ordinary = vars(entry.argument_parser().parse_args(raw))
    assert 'data_migration' not in ordinary
    assert ordinary['current_build'] == 1
    explicit = vars(entry.argument_parser().parse_args(raw + ['--data-migration', NAME]))
    assert explicit.pop('data_migration') == NAME and explicit == ordinary

