"""Real Studio ZIP restore preserves primary I/O faults and source integrity."""
import errno
import hashlib
import os
from pathlib import Path
import zipfile

import pytest

from carr_library.audio import backup
from carr_library.ui.audio_studio import StudioController


@pytest.fixture
def snapshot(tmp_path):
    audio = tmp_path / 'audio'
    audio.mkdir()
    studio = StudioController(private_root=tmp_path / 'private')
    studio.new('Оригінал.\r\nSecond line.', title='Restore close fixture')
    studio.configure(output_dir=audio)
    source = tmp_path / 'studio.json'
    studio.save(source)
    studio.draft.replace_literal('Оригінал', 'Оригіна́л')
    studio.save_recovery()
    archive = tmp_path / 'архів.zip'
    backup.backup_project(source, archive, project_dir=audio)
    return archive, source, source.with_name(source.name + '.recovery.json')


def _fingerprints(paths):
    return {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def _assert_retry(snapshot, target, original):
    archive, source, recovery = snapshot
    assert not target.exists()
    assert not list(target.parent.glob('.audio-restore-*'))
    assert _fingerprints(snapshot) == original
    result = backup.restore_project(archive, target)
    assert Path(result['project_file']).is_file()
    assert result['recovery_relocated'] is True
    assert _fingerprints(snapshot) == original


@pytest.mark.parametrize('phase,name,mode', [
    ('extract-write', 'project.json', 'xb'),
    ('extract-sync', 'project.json', 'xb'),
    ('project-rewrite', 'project.json', 'wb'),
    ('recovery-rewrite', 'project.json.recovery.json', 'wb'),
    ('receipt-write', 'restore-manifest.json', 'xb'),
    ('relocated-sync', 'project.json', 'r+b'),
])
@pytest.mark.parametrize('dual_fault', [True, False], ids=['dual', 'close-only'])
def test_restore_owned_writer_close(snapshot, tmp_path, monkeypatch, phase, name, mode, dual_fault):
    archive, _, _ = snapshot
    target = tmp_path / 'відновлення'
    before = _fingerprints(snapshot)
    primary = OSError(errno.ENOSPC, 'injected restore primary I/O fault')
    secondary = OSError(errno.EIO, 'injected restore close fault')
    real_open, real_sync = Path.open, os.fsync
    closed, descriptors, injected = [], [], []

    class FaultStream:
        def __init__(self, stream):
            self.stream = stream
            descriptors.append(stream.fileno())

        def __getattr__(self, attribute):
            return getattr(self.stream, attribute)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()
            return False

        def write(self, data):
            if dual_fault and not phase.endswith('sync'):
                injected.append(phase)
                raise primary
            return self.stream.write(data)

        def close(self):
            if self.stream.closed:
                return
            self.stream.close()
            closed.append(phase)
            raise secondary

    def open_fault(path, *args, **kwargs):
        selected = args[0] if args else kwargs.get('mode', 'r')
        stream = real_open(path, *args, **kwargs)
        if (selected == mode and path.name == name
                and any(part.startswith('.audio-restore-') for part in path.parts)):
            return FaultStream(stream)
        return stream

    def sync_fault(fd):
        if dual_fault and phase.endswith('sync') and fd in descriptors:
            injected.append(phase)
            raise primary
        return real_sync(fd)

    with monkeypatch.context() as m:
        m.setattr(Path, 'open', open_fault)
        m.setattr(os, 'fsync', sync_fault)
        with pytest.raises(OSError) as exc:
            backup.restore_project(archive, target)
    assert exc.value is (primary if dual_fault else secondary)
    assert closed == [phase]
    assert injected == ([phase] if dual_fault else [])
    if dual_fault:
        assert any('close also failed' in note for note in primary.__notes__)
    _assert_retry(snapshot, target, before)


@pytest.mark.parametrize('member_name,close_archive', [
    ('manifest.json', False),
    ('studio/project.json', False),
    ('manifest.json', True),
])
@pytest.mark.parametrize('dual_fault', [True, False], ids=['dual', 'close-only'])
def test_restore_archive_read_close(snapshot, tmp_path, monkeypatch, member_name, close_archive, dual_fault):
    archive, _, _ = snapshot
    target = tmp_path / 'відновлення'
    before = _fingerprints(snapshot)
    primary = OSError(errno.EIO, 'injected ZIP read fault')
    secondary = OSError(errno.EIO, 'injected ZIP close fault')
    read, close = zipfile.ZipExtFile.read, zipfile.ZipExtFile.close
    archive_close = zipfile.ZipFile.close
    injected, closed = [], []

    def fail_read(member, *args, **kwargs):
        if dual_fault and member.name == member_name:
            injected.append(member_name)
            raise primary
        return read(member, *args, **kwargs)

    def fail_close(member):
        active = not member.closed and member.name == member_name
        close(member)
        if active and not close_archive:
            closed.append(member_name)
            raise secondary

    def fail_archive_close(value):
        active = value.fp is not None and value.mode == 'r'
        archive_close(value)
        if active and close_archive:
            closed.append(member_name)
            raise secondary

    with monkeypatch.context() as m:
        m.setattr(zipfile.ZipExtFile, 'read', fail_read)
        m.setattr(zipfile.ZipExtFile, 'close', fail_close)
        m.setattr(zipfile.ZipFile, 'close', fail_archive_close)
        with pytest.raises(OSError) as exc:
            backup.restore_project(archive, target)
    assert exc.value is (primary if dual_fault else secondary)
    assert closed == [member_name]
    assert injected == ([member_name] if dual_fault else [])
    if dual_fault:
        assert any('close also failed' in note for note in primary.__notes__)
    _assert_retry(snapshot, target, before)


@pytest.mark.parametrize('close_archive', [False, True], ids=['member', 'archive'])
@pytest.mark.parametrize('dual_fault', [True, False], ids=['dual', 'close-only'])
def test_written_snapshot_verification_close(snapshot, tmp_path, monkeypatch, close_archive, dual_fault):
    _, source, _ = snapshot
    target = tmp_path / 'second-snapshot.zip'
    before = _fingerprints(snapshot)
    primary = OSError(errno.EIO, 'injected completed ZIP verification read fault')
    secondary = OSError(errno.EIO, 'injected completed ZIP verification close fault')
    read, close = zipfile.ZipExtFile.read, zipfile.ZipExtFile.close
    archive_close = zipfile.ZipFile.close
    closed, injected = [], []
    member_name = 'studio/project.json'

    def fail_read(member, *args, **kwargs):
        if dual_fault and member.name == member_name:
            injected.append(member_name)
            raise primary
        return read(member, *args, **kwargs)

    def fail_close(member):
        active = not member.closed and member.name == member_name
        close(member)
        if active and not close_archive:
            closed.append(member_name)
            raise secondary

    def fail_archive_close(value):
        active = value.fp is not None and value.mode == 'r'
        archive_close(value)
        if active and close_archive:
            closed.append(member_name)
            raise secondary

    with monkeypatch.context() as m:
        m.setattr(zipfile.ZipExtFile, 'read', fail_read)
        m.setattr(zipfile.ZipExtFile, 'close', fail_close)
        m.setattr(zipfile.ZipFile, 'close', fail_archive_close)
        with pytest.raises(OSError) as exc:
            backup.backup_project(source, target, project_dir=tmp_path / 'audio')
    assert exc.value is (primary if dual_fault else secondary)
    assert closed == [member_name]
    assert injected == ([member_name] if dual_fault else [])
    if dual_fault:
        assert any('close also failed' in note for note in primary.__notes__)
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    assert _fingerprints(snapshot) == before
    backup.backup_project(source, target, project_dir=tmp_path / 'audio')
    with zipfile.ZipFile(target) as verified:
        assert verified.testzip() is None
    assert _fingerprints(snapshot) == before


@pytest.mark.parametrize('kind', ['stop', 'disk', 'digest'])
@pytest.mark.parametrize('cleanup_fails', [True, False])
def test_res12_restore_preserves_primary_during_stage_cleanup(snapshot, tmp_path, monkeypatch, kind, cleanup_fails):
    archive, _, _ = snapshot
    target = tmp_path / 'restore-cleanup-fault'
    before = _fingerprints(snapshot)
    primary = {'stop': InterruptedError('Controlled restore Stop'),
               'disk': OSError(errno.ENOSPC, 'Controlled restore disk full'),
               'digest': ValueError('Controlled restore digest failure')}[kind]
    secondary = PermissionError(errno.EACCES, 'Controlled restore stage cleanup denial')
    original_verify = backup._verify_restore_tree
    original_cleanup = backup.tempfile.TemporaryDirectory.cleanup
    directories = []
    calls = []

    def verify(*args, **kwargs):
        original_verify(*args, **kwargs)
        raise primary

    def cleanup(directory):
        if not Path(directory.name).name.startswith('.audio-restore-'):
            return original_cleanup(directory)
        directories.append(directory)
        calls.append(directory.name)
        if cleanup_fails:
            raise secondary
        return original_cleanup(directory)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(backup, '_verify_restore_tree', verify)
            patch.setattr(backup.tempfile.TemporaryDirectory, 'cleanup', cleanup)
            with pytest.raises(type(primary)) as caught:
                backup.restore_project(archive, target)
            assert caught.value is primary
            if cleanup_fails:
                assert any('Audio restore stage' in note and f'errno={errno.EACCES}' in note
                           for note in primary.__notes__)
            assert len(calls) == 1
            assert Path(calls[0]).exists() == cleanup_fails
            assert not target.exists()
            assert _fingerprints(snapshot) == before
    finally:
        for directory in directories:
            original_cleanup(directory)
    _assert_retry(snapshot, target, before)
