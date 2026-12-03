"""A genuine V5 backup can share one retained native writer owner."""
import json
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest.writer_guard import WriterGuardError, writer_lease
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.research.academic_library import AcademicLibrary
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
from carr_library.storage.schema_identity import expected_schema_fingerprint


CHILD = '''
import sys
from carr_library.ingest.writer_guard import exclusive_writer, WriterBusy
try:
    with exclusive_writer(sys.argv[1]):
        pass
except WriterBusy:
    sys.exit(7)
'''


def other_process(root):
    return subprocess.run([sys.executable, '-B', '-c', CHILD, str(root)],
                          capture_output=True, text=True, timeout=10)


@pytest.fixture
def v5_app(tmp_path):
    assert CURRENT_SCHEMA_VERSION == 5
    app = LibraryApp(tmp_path / 'source-v5')
    workspace = app.create_workspace('Pre-migration snapshot')
    app.add_text(workspace, 'Retained original', 'Immutable source. Незмінне джерело.')
    with app.write(workspace) as db:
        edition_id, = db.execute('SELECT id FROM catalog_edition').fetchone()
        row = AcademicLibrary(db, workspace).create(
            title='Reference before migration', notes='Private note preserved',
            edition_id=edition_id)
    return app, workspace, row


def test_genuine_v5_backup_and_restore_under_one_unreleased_owner(v5_app, tmp_path):
    app, workspace, row = v5_app
    before = app.database.read_bytes()
    originals = {p.name: p.read_bytes() for p in app.assets_dir.iterdir() if p.is_file()}
    observed = []

    def observe_exclusion():
        if not observed:
            child = other_process(app.root)
            assert child.returncode == 7, child.stderr
            observed.append(child.returncode)
        return False

    backup = tmp_path / 'pre-migration-v5'
    with writer_lease(app.root) as owner:
        digest = create_backup(app, backup, writer_owner=owner, cancelled=observe_exclusion)
        assert observed == [7]
        owner.check(app.root)
        assert other_process(app.root).returncode == 7
        verify_backup(backup, digest)
        manifest = json.loads((backup / 'manifest.json').read_bytes())
        assert manifest['schema_version'] == 5
        assert manifest['schema_fingerprint'] == expected_schema_fingerprint(5)
        assert app.database.read_bytes() == before
        assert {p.name: p.read_bytes() for p in app.assets_dir.iterdir() if p.is_file()} == originals
        restored = LibraryApp(restore_backup(backup, tmp_path / 'separate-v5-restore', digest))
        with restored.read(workspace) as db:
            assert AcademicLibrary(db, workspace).get(row.id) == row
        assert restored.search(workspace, 'Immutable')[0].quote == 'Immutable'
        owner.check(app.root)
    assert other_process(app.root).returncode == 0


def test_cancelled_backup_does_not_release_the_outer_writer(v5_app, tmp_path):
    app, _, _ = v5_app
    before = app.database.read_bytes()
    destination = tmp_path / 'cancelled-snapshot'
    with writer_lease(app.root) as owner:
        with pytest.raises(InterruptedError):
            create_backup(app, destination, writer_owner=owner, cancelled=lambda: True)
        owner.check(app.root)
        assert other_process(app.root).returncode == 7
        assert app.database.read_bytes() == before
        assert not (destination / 'manifest.json').exists()
    assert other_process(app.root).returncode == 0


def test_backup_refuses_foreign_and_expired_owners_before_publication(v5_app, tmp_path):
    app, _, _ = v5_app
    other = tmp_path / 'other-data'
    other.mkdir()
    with writer_lease(other) as foreign:
        with pytest.raises(WriterGuardError):
            create_backup(app, tmp_path / 'foreign-backup', writer_owner=foreign)
        assert not (tmp_path / 'foreign-backup').exists()
    with writer_lease(app.root) as expired:
        pass
    with pytest.raises(WriterGuardError):
        create_backup(app, tmp_path / 'expired-backup', writer_owner=expired)
    assert not (tmp_path / 'expired-backup').exists()
    # The original unowned Backup API still acquires its own native guard.
    digest = create_backup(app, tmp_path / 'ordinary-backup')
    verify_backup(tmp_path / 'ordinary-backup', digest)
