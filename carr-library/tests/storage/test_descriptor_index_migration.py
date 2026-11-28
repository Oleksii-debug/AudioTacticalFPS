"""Real V6 migration, covering metadata reads and unchanged source authority.

Small native SQLite/owned-import cases qualify mechanics and compatibility.
They make no throughput claim; the unchanged actual 2 GiB gate measures that.
"""
import builtins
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

from bootstrap.vendor.cairn_extractors import hasher
from carr_library.application import LibraryApp
from carr_library.ingest.source_profiles import LargeTextProfile
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.storage import revisions
from carr_library.storage.revisions import Storage, _expected_signature, _schema_signature
from carr_library.storage.schema_identity import expected_schema_fingerprint
from tests.storage.backup_compat_fixture import released_v5_snapshot
from tests.storage.test_academic_migration import RAW as PREVIOUS_RAW, source_rows, v3_library


QUERY = ('SELECT ordinal,physical,printed,verified,digest FROM page '
         'WHERE revision=? ORDER BY ordinal LIMIT ?')
INDEX_SQL = 'CREATE INDEX page_descriptor ON page(revision,ordinal,physical,printed,verified,digest)'
FINAL = 'Descriptor proof — Київ; Žilina; cafe\u0301.'
MIB = 1024**2
RELEASED = {
    1: 'eceb346fe12f1a81c5312d5ed1e90c26c918cce3bc4847b467a94346c0e1a3d7',
    2: 'fbcce1797998d80e338d585b40046df9adf822f803538c0f50359d2bb7265120',
    3: 'dc848dde294833a50e4f71ec6ccd008a369b037f38714d92888e110f1aef9533',
    4: 'cd1006b2764a3c494aaced5ed9a0515ab3884eda7bed4f5e081d190e4474c409',
    5: 'c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220',
}


def previous(root, version=5):
    path = v3_library(root)
    if version != 3:
        with closing(Storage(path, schema_version=version)):
            pass
    return path


def index_absent(db):
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='page_descriptor'").fetchone()


def test_released_layouts_remain_exact_and_v6_has_only_the_declared_index():
    # Literal independently captured released fingerprints, including V5.
    for version, fingerprint in RELEASED.items():
        assert expected_schema_fingerprint(version) == fingerprint
    with closing(sqlite3.connect(':memory:')) as db:
        db.executescript(revisions.SCHEMA_V5 + '\n' + INDEX_SQL + ';\nPRAGMA user_version=6;\n')
        assert _schema_signature(db) == _expected_signature(6)
        old = _expected_signature(5)
        additions = tuple(row for row in _schema_signature(db) if row not in old)
        assert additions == (('index', 'page_descriptor', 'page', INDEX_SQL),)
        assert all(row in _schema_signature(db) for row in old)
    print('CARR_DESCRIPTOR_SCHEMA ' + json.dumps({
        'version': 6, 'fingerprint': expected_schema_fingerprint(6),
        'released_fingerprints': RELEASED}, sort_keys=True), flush=True)


@pytest.mark.parametrize('version', [3, 4, 5])
def test_guarded_upgrade_preserves_every_original_source_and_saved_anchor(tmp_path, version):
    path = previous(tmp_path / 'library', version)
    with closing(Storage(path, schema_version=version)) as old:
        before = source_rows(old.db)
    with closing(Storage(path, schema_version=6)) as current:
        current.check()
        assert _schema_signature(current.db) == _expected_signature(6)
        assert source_rows(current.db) == before
        assert tuple(row[2] for row in current.db.execute('PRAGMA index_info(page_descriptor)')) == (
            'revision', 'ordinal', 'physical', 'printed', 'verified', 'digest')
        assert current.db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    app = LibraryApp(path.parent)
    try:
        evidence, = app.evidence('a', 'topic')
        assert evidence.anchor.identity.revision == 'old'
        assert evidence.anchor.quote == PREVIOUS_RAW[:12]
        assert app.search('a', 'Original')[0].revision == 'current'
        with closing(Storage(path, schema_version=6)) as again:
            assert source_rows(again.db) == before
    finally:
        assert app.close_search()


def test_detected_old_storage_is_not_silently_upgraded(tmp_path):
    path = previous(tmp_path / 'library')
    before = path.read_bytes()
    with closing(Storage(path)) as old:
        assert old.schema_version == 5
        index_absent(old.db)
    assert path.read_bytes() == before


def test_real_disk_refusal_leaves_schema_version_and_database_bytes_unchanged(tmp_path, monkeypatch):
    path = previous(tmp_path / 'library')
    original, observed = path.read_bytes(), []
    usage = shutil.disk_usage(path.parent)
    def exhausted(directory):
        observed.append(Path(directory))
        return usage._replace(free=0)
    monkeypatch.setattr(revisions.shutil, 'disk_usage', exhausted)
    with pytest.raises(ValueError, match='Insufficient free disk space'):
        Storage(path, schema_version=6)
    assert observed == [path.parent] and path.read_bytes() == original
    with closing(Storage(path, schema_version=5)) as old:
        old.check()
        index_absent(old.db)
        assert old.db.execute('PRAGMA user_version').fetchone()[0] == 5


@pytest.mark.parametrize('failure', [RuntimeError, KeyboardInterrupt, SystemExit])
def test_actual_post_index_failure_rolls_back_the_entire_upgrade(tmp_path, monkeypatch, failure):
    path = previous(tmp_path / 'library')
    original, observed = path.read_bytes(), []
    actual = Storage._check
    def stop_after_index(storage):
        result = actual(storage)
        if storage.schema_version == 6:
            assert storage.db.execute("SELECT sql FROM sqlite_master WHERE name='page_descriptor'").fetchone()[0] == INDEX_SQL
            observed.append(storage.db.execute('PRAGMA user_version').fetchone()[0])
            raise failure('after actual descriptor index creation')
        return result
    monkeypatch.setattr(Storage, '_check', stop_after_index)
    with pytest.raises(failure, match='after actual descriptor'):
        Storage(path, schema_version=6)
    assert observed == [6] and path.read_bytes() == original
    with closing(Storage(path, schema_version=5)) as old:
        old.check()
        index_absent(old.db)
        assert old.db.execute('PRAGMA user_version').fetchone()[0] == 5


def test_native_ddl_error_rolls_back_a_real_new_index(tmp_path, monkeypatch):
    path = previous(tmp_path / 'library')
    original = path.read_bytes()
    monkeypatch.setattr(revisions, 'PAGE_DESCRIPTOR_SCHEMA',
        revisions.PAGE_DESCRIPTOR_SCHEMA + '\nSELECT missing_descriptor_migration();\n')
    with pytest.raises(sqlite3.OperationalError, match='missing_descriptor_migration'):
        Storage(path, schema_version=6)
    assert path.read_bytes() == original
    with closing(Storage(path, schema_version=5)) as old:
        index_absent(old.db)


@pytest.mark.parametrize('damage', ['extra_index', 'missing_trigger', 'invalid_digest'])
def test_invalid_released_input_is_not_legitimized_by_v6(tmp_path, damage):
    path = previous(tmp_path / 'library')
    with closing(sqlite3.connect(path)) as db:
        if damage == 'extra_index':
            db.execute(INDEX_SQL)
        elif damage == 'missing_trigger':
            db.execute('DROP TRIGGER revision_bu')
        else:
            trigger = db.execute("SELECT sql FROM sqlite_master WHERE name='page_bu'").fetchone()[0]
            db.execute('DROP TRIGGER page_bu')
            db.execute("UPDATE page SET digest=? WHERE revision='old'", ('0' * 64,))
            db.execute(trigger)
        db.commit()
    original = path.read_bytes()
    with pytest.raises(ValueError):
        Storage(path, schema_version=6)
    assert path.read_bytes() == original
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5


@pytest.mark.parametrize('mode', ['DELETE', 'WAL'])
@pytest.mark.parametrize('committed', [False, True], ids=['before-commit', 'after-commit'])
def test_actual_native_exit_during_v6_migration_recovers_exactly_one_schema(tmp_path, mode, committed):
    path = previous(tmp_path / 'library')
    with closing(Storage(path, schema_version=5)) as old:
        assert old.db.execute('PRAGMA journal_mode=' + mode).fetchone()[0] == mode.lower()
        before = source_rows(old.db)
    source_root = Path(revisions.__file__).resolve().parents[2]
    script = '\n'.join([
        'import os,sqlite3,sys',
        'from pathlib import Path',
        'from carr_library.storage import revisions',
        'assert Path(revisions.__file__).resolve() == Path(sys.argv[3]).resolve()',
        'connect=sqlite3.connect',
        'class ExitConnection(sqlite3.Connection):',
        '    def commit(self):',
        "        if self.in_transaction and self.execute('PRAGMA user_version').fetchone()[0] == 6:",
        "            assert self.execute(\"SELECT 1 FROM sqlite_master WHERE name='page_descriptor'\").fetchone()",
        "            if sys.argv[2] == '1': super().commit()",
        '            os._exit(73)',
        '        return super().commit()',
        'def guarded_connect(*args, **kwargs):',
        "    kwargs['factory']=ExitConnection",
        '    return connect(*args, **kwargs)',
        'revisions.sqlite3.connect=guarded_connect',
        'revisions.Storage(sys.argv[1],schema_version=6)',
    ])
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join((str(source_root), str(source_root.parent))))
    result = subprocess.run([sys.executable, '-B', '-c', script, str(path), str(int(committed)),
                             str(Path(revisions.__file__).resolve())],
                            env=environment, capture_output=True, text=True, timeout=30)
    assert result.returncode == 73, (result.stdout, result.stderr)
    expected = 6 if committed else 5
    with closing(Storage(path, schema_version=expected)) as recovered:
        recovered.check()
        assert _schema_signature(recovered.db) == _expected_signature(expected)
        assert source_rows(recovered.db) == before
        if not committed:
            index_absent(recovered.db)
    with closing(Storage(path, schema_version=6)) as current:
        current.check()
        assert source_rows(current.db) == before


@pytest.fixture
def book(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Covering source descriptors')
    source = tmp_path / 'original.txt'
    # Real overflow payload through the actual isolated current TXT producer.
    source.write_text('Beginning.\n' + ('A' * 1000 + '\n') * 2100 + '\f' + FINAL,
                      encoding='utf-8')
    result = app.import_file(workspace, source, source_profile=LargeTextProfile(source.stat().st_size),
                             timeout=60)
    assert result['state'] == 'complete', result
    retained = app.assets.resolve(result['asset'])
    assert retained.read_bytes() == source.read_bytes() and retained.stat().st_size > 2*MIB
    try:
        yield app, workspace, result, source, retained
    finally:
        assert app.close_search()


def test_exact_descriptor_select_uses_covering_native_index_and_keeps_all_digests(book):
    app, workspace, result, _, retained = book
    with app.read(workspace) as db:
        parameters = (result['id'], 65537)
        plan = [tuple(row) for row in db.execute('EXPLAIN QUERY PLAN ' + QUERY, parameters)]
        assert any('USING COVERING INDEX page_descriptor' in row[3] for row in plan), plan
        assert not any('TEMP B-TREE' in row[3] for row in plan), plan
        code = [tuple(row) for row in db.execute('EXPLAIN ' + QUERY, parameters)]
        index_root = db.execute("SELECT rootpage FROM sqlite_master WHERE name='page_descriptor'").fetchone()[0]
        table_root = db.execute("SELECT rootpage FROM sqlite_master WHERE name='page'").fetchone()[0]
        assert any(row[1] == 'OpenRead' and row[3] == index_root for row in code)
        assert not any(row[1] == 'OpenRead' and row[3] == table_root for row in code)
        assert not any(row[1] == 'DeferredSeek' for row in code)
        expected = tuple((row[0], row[1], row[2], row[3], sha256(row[4].encode('utf-8')).hexdigest())
            for row in db.execute('SELECT ordinal,physical,printed,verified,raw FROM page '
                                  'WHERE revision=? ORDER BY ordinal', (result['id'],)))
        assert tuple(tuple(row) for row in db.execute(QUERY, parameters)) == expected
    desk = ReadingDesk(app, workspace, result['edition'])
    assert tuple(page.text_sha256 for page in desk.pages) == tuple(row[4] for row in expected)
    assert desk.page(len(desk.pages)).verified
    assert retained.stat().st_size > 2*MIB
    print('CARR_DESCRIPTOR_PLAN ' + json.dumps({
        'sqlite': sqlite3.sqlite_version, 'rows': len(expected), 'plan': plan,
        'covering_without_table_open': True, 'elapsed_acceptance': 'NOT_MEASURED'},
        sort_keys=True), flush=True)


@pytest.mark.parametrize('cancel', [False, True], ids=['full-hash', 'cancel-after-real-read'])
def test_full_original_hash_and_cancellation_remain_after_descriptor_lookup(book, monkeypatch, cancel):
    app, workspace, result, _, retained = book
    reads, streams = [], []
    stopped = False
    class Observed:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            self.stream.__enter__()
            return self
        def __exit__(self, *args):
            return self.stream.__exit__(*args)
        def read(self, size):
            nonlocal stopped
            value = self.stream.read(size)
            reads.append(len(value))
            if cancel and value:
                stopped = True
            return value
    def opened(path, *args, **kwargs):
        stream = builtins.open(path, *args, **kwargs)
        if Path(path) == retained:
            streams.append(stream)
            return Observed(stream)
        return stream
    monkeypatch.setattr(hasher, 'open', opened, raising=False)
    if cancel:
        with pytest.raises(TimeoutError, match='Search cancelled or timed out'):
            ReadingDesk(app, workspace, result['edition'], cancelled=lambda: stopped)
    else:
        desk = ReadingDesk(app, workspace, result['edition'])
        assert desk.pages
    assert len(streams) == 1 and streams[0].closed
    assert reads and reads[-1] == 0 and sum(reads) == retained.stat().st_size
    assert stopped is cancel


def test_existing_desk_rejects_changed_stored_digest_even_with_same_layout(book):
    app, workspace, result, _, _ = book
    desk = ReadingDesk(app, workspace, result['edition'])
    captured = desk.pages[0].text_sha256
    with closing(sqlite3.connect(app.database)) as db:
        trigger = db.execute("SELECT sql FROM sqlite_master WHERE name='page_bu'").fetchone()[0]
        db.execute('DROP TRIGGER page_bu')
        replacement = ('0' if captured[0] != '0' else '1') + captured[1:]
        db.execute('UPDATE page SET digest=? WHERE revision=? AND ordinal=1',
                   (replacement, result['id']))
        db.execute(trigger)
        db.commit()
        assert _schema_signature(db) == _expected_signature(6)
        assert db.execute(QUERY, (result['id'], 1)).fetchone()[4] == replacement
    with pytest.raises(ValueError, match='source page identity changed'):
        desk.page(1)
    assert desk.pages[0].text_sha256 == captured


def test_covering_metadata_never_authenticates_a_changed_retained_original(book):
    app, workspace, result, _, retained = book
    original, stamp = retained.read_bytes(), retained.stat()
    changed = b'B' + original[1:]
    assert changed != original and len(changed) == len(original)
    retained.write_bytes(changed)
    os.utime(retained, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(ValueError, match='retained asset digest mismatch'):
        ReadingDesk(app, workspace, result['edition'])
    assert retained.read_bytes() == changed


@pytest.mark.parametrize('released', [False, True], ids=['v6-snapshot', 'released-v5-snapshot'])
def test_restore_is_byte_inert_then_normal_upgrade_preserves_reader_receipts_and_copy(
        book, tmp_path, released):
    app, workspace, result, source, retained = book
    desk = ReadingDesk(app, workspace, result['edition'])
    before_descriptors = desk.pages
    before_page = desk.page(len(desk.pages))
    with app.read(workspace) as db:
        before_receipts = tuple(tuple(row) for row in db.execute(
            'SELECT * FROM import_publication ORDER BY revision'))
    assert before_receipts
    backup = tmp_path / 'backup'
    pin = create_backup(app, backup, capacity_profile='large-source-v1')
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    if released:
        released_v5_snapshot(backup, manifest)
        raw = (json.dumps(manifest, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
        (backup / 'manifest.json').write_bytes(raw)
        pin = sha256(raw).hexdigest()
    assert verify_backup(backup, pin) == manifest
    snapshot_bytes = (backup / 'library.sqlite').read_bytes()
    original = retained.read_bytes()
    assert app.close_search()
    source.unlink()
    shutil.rmtree(app.root)
    target = restore_backup(backup, tmp_path / 'restored', pin)
    assert (target / 'library.sqlite').read_bytes() == snapshot_bytes
    with closing(sqlite3.connect((target / 'library.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == (5 if released else 6)
        if released:
            index_absent(db)
    restored = LibraryApp(target)
    try:
        after = ReadingDesk(restored, workspace, result['edition'])
        assert after.pages == before_descriptors
        assert after.page(len(after.pages)) == before_page
        assert restored.assets.resolve(result['asset']).read_bytes() == original
        with restored.read(workspace) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == 6
            assert tuple(tuple(row) for row in db.execute(
                'SELECT * FROM import_publication ORDER BY revision')) == before_receipts
        page = restored.search_page(workspace, FINAL, character_budget=4*MIB, timeout=60)
        hit, = page.results
        assert hit.verified and restored.copy(workspace, hit.ref, hit.revision, 'quote') == FINAL
        again = tmp_path / 'rebackup'
        second = create_backup(restored, again, capacity_profile='large-source-v1')
        assert verify_backup(again, second)['schema_version'] == 6
        assert (backup / 'library.sqlite').read_bytes() == snapshot_bytes
    finally:
        assert restored.close_search()
