"""Acceptance admission is tested with small data; the large lane writes real PCM."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
import carr_library


def harness():
    path = Path(__file__).resolve().parents[2] / 'scripts' / 'legacy_playlist_acceptance.py'
    spec = importlib.util.spec_from_file_location('legacy_playlist_acceptance_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('mib', [513, 1024, 3072])
def test_explicit_physical_queue_budget_covers_all_concurrent_copies(mib):
    module = harness()
    size = mib * module.MIB
    assert module.estimate_disk_bytes(size) == 8 * (size + 44) + 2 * module.GIB


def test_actual_harness_refuses_disk_shortage_before_any_pcm_or_library_is_created(tmp_path, monkeypatch):
    module = harness()
    work = tmp_path / 'not-created'
    selected = 513 * module.MIB
    monkeypatch.setattr(module.shutil, 'disk_usage', lambda path: SimpleNamespace(
        free=module.estimate_disk_bytes(selected) - 1))
    monkeypatch.setattr(module, '_physical_pcm',
                        lambda *args: (_ for _ in ()).throw(AssertionError('Unadmitted producer ran.')))
    with pytest.raises(OSError, match='before producing data'):
        module.main(['--workdir', str(work), '--output', str(tmp_path / 'report.json'),
                     '--expected-package', carr_library.__file__, '--mib', '513'])
    assert not work.exists() and not (tmp_path / 'report.json').exists()


def test_physical_fixture_writer_streams_real_complete_nonempty_pcm(tmp_path):
    module = harness()
    path = tmp_path / 'physical' / 'fixture.wav'
    module._physical_pcm(path, 2 * module.MIB, lambda: False)
    import wave
    with wave.open(str(path), 'rb') as audio:
        assert audio.getnframes() == module.MIB
        assert audio.getsampwidth() == 2 and audio.getnchannels() == 1
        assert audio.readframes(128) == bytes(range(256))
    size, digest = module._hash(path, lambda: False)
    assert size == 2 * module.MIB + 44 and len(digest) == 64
    assert path.stat().st_nlink == 1


def test_physical_fixture_creation_preserves_existing_files_and_honours_cancellation(tmp_path):
    module = harness()
    path = tmp_path / 'owned' / 'fixture.wav'
    path.parent.mkdir()
    path.write_bytes(b'Existing user data.')
    with pytest.raises(FileExistsError):
        module._physical_pcm(path, module.MIB, lambda: False)
    assert path.read_bytes() == b'Existing user data.'
    def stopped():
        raise InterruptedError('Stopped actual producer.')
    target = tmp_path / 'cancelled' / 'fixture.wav'
    with pytest.raises(InterruptedError, match='Stopped actual'):
        module._physical_pcm(target, module.MIB, stopped)
    assert target.stat().st_size < module.MIB


def test_historical_base_creates_real_v5_bytes_without_relabelling_current_catalog(tmp_path):
    from contextlib import closing
    import json
    import sqlite3
    from carr_library import application, library_backup
    from carr_library.storage.schema_identity import schema_fingerprint

    module = harness()
    current = application.CURRENT_SCHEMA_VERSION, library_backup.CURRENT_SCHEMA_VERSION
    archive = tmp_path / 'genuine-v5-backup'
    app = module._historical_v5_base(tmp_path / 'genuine-v5-library', archive, lambda: False)
    assert (application.CURRENT_SCHEMA_VERSION, library_backup.CURRENT_SCHEMA_VERSION) == current
    metadata = json.loads((archive / 'manifest.json').read_bytes())
    expected = 'c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220'
    assert metadata['version'] == 2 and metadata['schema_version'] == 5
    assert metadata['schema_fingerprint'] == expected
    for database in (app.database, archive / 'library.sqlite'):
        with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro',
                                     uri=True, isolation_level=None)) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == 5
            assert schema_fingerprint(db) == expected
    raw = (archive / 'manifest.json').read_bytes()
    from hashlib import sha256
    library_backup.verify_backup(archive, sha256(raw).hexdigest())
    assert (archive / 'manifest.json').read_bytes() == raw


def test_failed_historical_seeding_restores_current_schema_authority(tmp_path, monkeypatch):
    from carr_library import application, library_backup

    module = harness()
    current = application.CURRENT_SCHEMA_VERSION, library_backup.CURRENT_SCHEMA_VERSION
    def fail(app, archive, **kwargs):
        assert application.CURRENT_SCHEMA_VERSION == library_backup.CURRENT_SCHEMA_VERSION == 5
        raise OSError('Synthetic historical fixture backup failure.')
    monkeypatch.setattr(library_backup, 'create_backup', fail)
    with pytest.raises(OSError, match='Synthetic historical fixture backup failure'):
        module._historical_v5_base(tmp_path / 'owned-fixture', tmp_path / 'not-published',
                                   lambda: False)
    assert (application.CURRENT_SCHEMA_VERSION, library_backup.CURRENT_SCHEMA_VERSION) == current
    assert not (tmp_path / 'not-published').exists()


def test_restored_v5_catalog_uses_normal_upgrade_before_read_only_current_open(tmp_path):
    from hashlib import sha256
    import json
    from carr_library import application, library_backup

    module = harness()
    archive = tmp_path / 'genuine-v5-backup'
    module._historical_v5_base(tmp_path / 'genuine-v5-library', archive, lambda: False)
    manifest = (archive / 'manifest.json').read_bytes()
    database = (archive / 'library.sqlite').read_bytes()
    pin = sha256(manifest).hexdigest()
    restored = library_backup.restore_backup(archive, tmp_path / 'restored-v5', pin)
    with pytest.raises(ValueError, match='library schema has changed'):
        application.open_existing_library(restored)
    upgraded = application.LibraryApp(restored)
    reopened = application.open_existing_library(restored)
    assert upgraded.root == reopened.root == restored.resolve()
    with reopened.read() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == application.CURRENT_SCHEMA_VERSION
    assert (archive / 'manifest.json').read_bytes() == manifest
    assert (archive / 'library.sqlite').read_bytes() == database
    assert json.loads(manifest)['schema_version'] == 5
    current = tmp_path / 'current-rebackup'
    current_pin = library_backup.create_backup(reopened, current)
    library_backup.verify_backup(current, current_pin)
    final = library_backup.restore_backup(current, tmp_path / 'final-current', current_pin)
    assert application.open_existing_library(final).root == final.resolve()
