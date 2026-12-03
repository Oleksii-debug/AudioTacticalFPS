"""Atomic initialization of a new incremental repository; no application install."""
from pathlib import Path
from threading import Event
import errno

import pytest
from carr_library import incremental_backup as module
from carr_library.sync import vault as transport


def reopened(target):
    owner = transport.Vault.open_existing(target, max_files=1_000_000,
                                          max_total_bytes=module.MAX_BYTES)
    assert owner.head() is None
    assert owner.list_snapshots() == ()
    return owner


def assert_clean(root):
    assert not list(root.glob('.carr-incremental-init-*'))


def test_cancel_after_private_vault_init_can_retry(tmp_path, monkeypatch):
    target = tmp_path / 'Резервні копії'
    stop = Event()
    real = module.Vault
    def initialized(*args, **kwargs):
        owner = real(*args, **kwargs)
        stop.set()
        return owner
    with monkeypatch.context() as patch:
        patch.setattr(module, 'Vault', initialized)
        with pytest.raises(InterruptedError):
            module.initialize_repository(target, cancelled=stop.is_set)
    assert not target.exists()
    assert_clean(tmp_path)
    assert module.initialize_repository(target)['status'] == 'complete'
    reopened(target)


def test_cancel_at_second_checkpoint_leaves_no_target(tmp_path):
    target = tmp_path / 'repository'
    calls = []
    def stop():
        calls.append(1)
        return len(calls) >= 2
    with pytest.raises(InterruptedError):
        module.initialize_repository(target, cancelled=stop)
    assert not target.exists()
    assert_clean(tmp_path)
    assert module.initialize_repository(target)['status'] == 'complete'
    reopened(target)


def test_enospc_after_real_marker_write_can_retry(tmp_path, monkeypatch):
    target = tmp_path / 'repository'
    real = transport._write_file
    def write(path, raw, **kwargs):
        real(path, raw, **kwargs)
        if path.name == 'vault.json':
            raise OSError(errno.ENOSPC, 'injected disk exhaustion after marker')
    with monkeypatch.context() as patch:
        patch.setattr(transport, '_write_file', write)
        with pytest.raises(OSError) as exc:
            module.initialize_repository(target)
        assert exc.value.errno == errno.ENOSPC
    assert not target.exists()
    assert_clean(tmp_path)
    module.initialize_repository(target)
    reopened(target)


def test_racing_destination_is_not_overwritten(tmp_path, monkeypatch):
    target = tmp_path / 'repository'
    real = module.publish_directory_no_replace
    def race(stage, destination):
        destination.mkdir()
        (destination / 'keep').write_bytes(b'owner data')
        return real(stage, destination)
    with monkeypatch.context() as patch:
        patch.setattr(module, 'publish_directory_no_replace', race)
        with pytest.raises(FileExistsError):
            module.initialize_repository(target)
    assert sorted(p.name for p in target.iterdir()) == ['keep']
    assert (target / 'keep').read_bytes() == b'owner data'
    assert_clean(tmp_path)


def test_sync_failure_after_commit_preserves_visible_repository(tmp_path, monkeypatch):
    target = tmp_path / 'repository'
    real = module._sync_directory
    def fail(path):
        if path == target.parent and target.exists():
            raise OSError('injected final directory sync failure')
        return real(path)
    with monkeypatch.context() as patch:
        patch.setattr(module, '_sync_directory', fail)
        result = module.initialize_repository(target)
    assert result['status'] == 'attention'
    assert result['published'] is True and result['durability_confirmed'] is False
    assert not result['staging_cleanup_pending']
    reopened(target)
    assert_clean(tmp_path)


def test_late_stop_does_not_relabel_committed_repository(tmp_path, monkeypatch):
    target = tmp_path / 'repository'
    stop = Event()
    real = module._sync_directory
    def synced(path):
        real(path)
        if target.exists():
            stop.set()
    with monkeypatch.context() as patch:
        patch.setattr(module, '_sync_directory', synced)
        result = module.initialize_repository(target, cancelled=stop.is_set)
    assert stop.is_set() and result['status'] == 'complete'
    reopened(target)
    assert_clean(tmp_path)


def test_existing_directory_and_nested_library_remain_refused(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    (root / module.library_backup.DATABASE).write_bytes(b'synthetic database marker')
    with pytest.raises(ValueError, match='outside'):
        module.initialize_repository(root / 'repo')
    assert not (root / 'repo').exists()
    with pytest.raises(FileExistsError):
        module.initialize_repository(root)
    assert (root / module.library_backup.DATABASE).read_bytes() == b'synthetic database marker'
    assert_clean(tmp_path)
