"""The staged-health deadline must reach actual retained-media reads.

Only the outer installed-Windows admission is represented by explicit doubles.
The archive, backup verifier, media graph, PCM reads and deadline are real. This
failure-path test never migrates data or issues an installed-health receipt.
"""
from contextlib import contextmanager
from hashlib import sha256
import pytest

from carr_library import library_backup
from carr_library.application import LibraryApp
from carr_library.security import schema_transition_health as subject
from tests.storage.test_incremental_media_cancellation import (
    add_completed_media, media_bytes, stop_during_content_read)


def test_staged_health_stops_inside_retained_pcm_before_migration(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic deadline fixture')
    add_completed_media(app, tmp_path)
    archive = tmp_path / 'backup'
    checksum = library_backup.create_backup(app, archive)
    before_media = media_bytes(app.root)
    before_archive = {p.relative_to(archive): sha256(p.read_bytes()).hexdigest()
                      for p in archive.rglob('*') if p.is_file()}
    work = tmp_path / 'staging'
    work.mkdir()
    program = tmp_path / 'program'
    program.mkdir()
    inputs = dict(work=work, backup_root=archive,
                  pairing={'binding': {'capacity_profile': None}},
                  prepared={'backup': {'manifest_sha256': checksum}})
    lease_checks = []

    class Held:
        def check(self, root, exclusive):
            assert root == program and exclusive is True
            lease_checks.append(root)

    @contextmanager
    def installed_owner(root, *, exclusive, owner):
        assert root == program and exclusive is True and owner == (1, 2)
        yield Held()

    # These doubles only reach the source-level orchestration. Native handle,
    # installed-origin and publisher admission are unchanged and qualified by
    # their existing independent suites, not by this synthetic failure path.
    monkeypatch.setattr(subject, '_native_owner', lambda owner: None)
    monkeypatch.setattr(subject, '_runtime_prefix', lambda root: None)
    monkeypatch.setattr(subject.lease_protocol, 'installation_lease', installed_owner)
    monkeypatch.setattr(subject, '_inputs', lambda *args: inputs)
    monkeypatch.setattr(subject, '_program', lambda *args: {})
    monkeypatch.setattr(subject, '_migrate_staged', lambda *args, **kwargs: pytest.fail(
        'An expired content verification must not start staged migration.'))
    monkeypatch.setattr(subject, '_publish_health', lambda *args, **kwargs: pytest.fail(
        'An expired content verification must not publish a health receipt.'))

    clock = [0.0]
    monkeypatch.setattr(subject, 'monotonic', lambda: clock[0])

    def expire():
        clock[0] = 2.0

    active, visits, reads = stop_during_content_read(monkeypatch, expire)
    with pytest.raises(TimeoutError, match='staged schema health operation exceeded'):
        subject.run_staged_health(program, work / 'pairing.json', 'a' * 64,
                                  owner=(1, 2), timeout=1)

    assert lease_checks == [program]
    assert visits and active == []
    assert len(reads) == 1 and 0 < reads[0] <= 1024 * 1024
    assert not (work / subject.HEALTH_FILE).exists()
    assert not (work / 'staged-data').exists()
    assert media_bytes(app.root) == before_media
    assert {p.relative_to(archive): sha256(p.read_bytes()).hexdigest()
            for p in archive.rglob('*') if p.is_file()} == before_archive
