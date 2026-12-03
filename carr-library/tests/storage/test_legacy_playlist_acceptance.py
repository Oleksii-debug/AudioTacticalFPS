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


def test_historical_base_restores_real_v5_then_opens_with_current_schema(tmp_path):
    from contextlib import closing
    from hashlib import sha256
    import sqlite3
    from carr_library import application as application_module, library_backup as backup_module
    from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
    from carr_library.storage.schema_identity import schema_fingerprint, expected_schema_fingerprint
    module = harness()
    versions = (application_module.CURRENT_SCHEMA_VERSION, backup_module.CURRENT_SCHEMA_VERSION)
    source, archive = tmp_path / 'source', tmp_path / 'historical'
    metadata = module._historical_empty_backup(source, archive, lambda: False)
    assert (application_module.CURRENT_SCHEMA_VERSION, backup_module.CURRENT_SCHEMA_VERSION) == versions
    assert metadata['version'] == 2 and metadata['schema_version'] == 5
    fingerprint = 'c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220'
    assert metadata['schema_fingerprint'] == fingerprint
    for database in (source / 'library.sqlite', archive / 'library.sqlite'):
        with closing(sqlite3.connect(database)) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == 5
            assert schema_fingerprint(db) == fingerprint
    original = {p.relative_to(archive): p.read_bytes() for p in archive.rglob('*') if p.is_file()}
    pin = sha256((archive / 'manifest.json').read_bytes()).hexdigest()
    backup_module.verify_backup(archive, pin)
    restored = backup_module.restore_backup(archive, tmp_path / 'restored', pin)
    with closing(sqlite3.connect(restored / 'library.sqlite')) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
        assert schema_fingerprint(db) == fingerprint
    app = application_module.open_existing_library(restored)
    with closing(sqlite3.connect(app.database)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert schema_fingerprint(db) == expected_schema_fingerprint(CURRENT_SCHEMA_VERSION)
    assert {p.relative_to(archive): p.read_bytes() for p in archive.rglob('*') if p.is_file()} == original


def test_cancelled_historical_base_restores_current_versions_and_publishes_no_archive(tmp_path):
    from carr_library import application as application_module, library_backup as backup_module
    module = harness()
    versions = (application_module.CURRENT_SCHEMA_VERSION, backup_module.CURRENT_SCHEMA_VERSION)
    archive = tmp_path / 'not-published'
    def stopped():
        raise InterruptedError('Cancelled historical fixture.')
    with pytest.raises(InterruptedError, match='Cancelled historical fixture'):
        module._historical_empty_backup(tmp_path / 'source', archive, stopped)
    assert not archive.exists()
    assert (application_module.CURRENT_SCHEMA_VERSION, backup_module.CURRENT_SCHEMA_VERSION) == versions
