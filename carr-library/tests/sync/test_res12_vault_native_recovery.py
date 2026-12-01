"""Exercise the full Vault with ordinary synthetic files and native locking."""
from hashlib import sha256
from pathlib import Path
import errno
import subprocess
import sys
from threading import Event

import pytest
from carr_library.sync import vault as module


def payload(root):
    root.mkdir()
    for i in range(12):
        folder = root / f'Книжка-{i:02}'
        folder.mkdir()
        (folder / 'сторінка.txt').write_bytes(bytes([i]) * 1024 + b'x' * 1024)
    (root / 'empty').mkdir()
    return root


def tree(root):
    return {p.relative_to(root).as_posix(): None if p.is_dir() else sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*')}


def retained(vault):
    result = {p: p.read_bytes() for p in (vault.root / 'chunks').glob('*/*') if p.is_file()}
    assert all(sha256(data).hexdigest() == p.parent.name + p.name for p, data in result.items())
    return result


def stop_inside_validation(monkeypatch, cancel):
    active = [False]
    seen = []
    validate = module.Vault._validate_manifest
    relative = module._relative
    def wrapped(self, value, *args, **kwargs):
        active[0] = True
        try:
            return validate(self, value, *args, **kwargs)
        finally:
            active[0] = False
    def visit(path):
        if active[0]:
            seen.append(path)
            cancel.set()
        return relative(path)
    monkeypatch.setattr(module.Vault, '_validate_manifest', wrapped)
    monkeypatch.setattr(module, '_relative', visit)
    return seen


@pytest.mark.parametrize('operation', ['publish', 'existing-head', 'materialize'])
def test_actual_operation_stops_inside_manifest_validation(tmp_path, monkeypatch, operation):
    source = payload(tmp_path / 'source')
    vault = module.Vault(tmp_path / 'vault', chunk_bytes=1024)
    token = None
    if operation != 'publish':
        token = vault.publish(source, expected_head=None).transfer_token
    before = tree(source)
    cancel = Event()
    target = tmp_path / 'restored'
    with monkeypatch.context() as patch:
        seen = stop_inside_validation(patch, cancel)
        with pytest.raises(InterruptedError):
            if operation == 'materialize':
                vault.materialize(token, target, expected_token=token, cancelled=cancel.is_set)
            else:
                vault.publish(source, expected_head=token, cancelled=cancel.is_set)
        assert len(seen) == 1, 'Cancellation must stop before validating another path.'
    assert not target.exists()
    assert not list(tmp_path.glob('.carr-snapshot-*'))
    assert vault.head() == token
    kept = retained(vault)
    assert kept
    reopened = module.Vault.open_existing(vault.root, chunk_bytes=1024)
    events = []
    receipt = reopened.publish(source, expected_head=token, on_progress=events.append)
    assert events[-1].chunks_reused > 0
    assert all(p.read_bytes() == data for p, data in kept.items())
    reopened.materialize(receipt.snapshot_id, target, expected_token=receipt.transfer_token)
    assert tree(target) == tree(source) == before


def test_stop_during_native_directory_flush_does_not_publish(tmp_path, monkeypatch):
    source = payload(tmp_path / 'source')
    vault = module.Vault(tmp_path / 'vault', chunk_bytes=1024)
    receipt = vault.publish(source, expected_head=None)
    target = tmp_path / 'restored'
    cancel = Event()
    original = module._sync_directory
    synced = []
    def sync(path):
        original(path)
        if any(part.startswith('.carr-snapshot-') for part in Path(path).parts):
            synced.append(path)
            cancel.set()
    with monkeypatch.context() as patch:
        patch.setattr(module, '_sync_directory', sync)
        with pytest.raises(InterruptedError):
            vault.materialize(receipt.snapshot_id, target, expected_token=receipt.transfer_token,
                              cancelled=cancel.is_set)
    assert len(synced) == 1
    assert not target.exists() and not list(tmp_path.glob('.carr-snapshot-*'))
    assert vault.head() == receipt.snapshot_id
    vault.materialize(receipt.snapshot_id, target, expected_token=receipt.transfer_token)
    assert tree(target) == tree(source)


def test_enospc_before_manifest_keeps_chunks_for_retry(tmp_path, monkeypatch):
    source = payload(tmp_path / 'source')
    vault = module.Vault(tmp_path / 'vault', chunk_bytes=1024)
    original = module._write_file
    def write(path, raw, **kwargs):
        if path.parent.name == 'snapshots':
            raise OSError(errno.ENOSPC, 'injected disk exhaustion')
        return original(path, raw, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(module, '_write_file', write)
        with pytest.raises(OSError) as exc:
            vault.publish(source, expected_head=None)
        assert exc.value.errno == errno.ENOSPC
    assert vault.head() is None and not vault.list_snapshots()
    kept = retained(vault)
    assert len(kept) == 13
    events = []
    receipt = vault.publish(source, expected_head=None, on_progress=events.append)
    assert events[-1].chunks_written == 0 and events[-1].chunks_reused == 24
    assert retained(vault) == kept
    restored = vault.materialize(receipt.snapshot_id, tmp_path / 'copy', expected_token=receipt.transfer_token)
    assert tree(restored) == tree(source)


@pytest.mark.parametrize('phase', ['chunk', 'manifest'])
def test_abrupt_process_exit_then_native_resume(tmp_path, phase):
    source = payload(tmp_path / 'source')
    vault = module.Vault(tmp_path / 'vault', chunk_bytes=1024)
    script = r'''
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[4]).resolve().parents[2]))
from carr_library.sync import vault as module
assert Path(module.__file__).resolve() == Path(sys.argv[4]).resolve()
vault = module.Vault.open_existing(Path(sys.argv[1]), chunk_bytes=1024)
original = module._write_file
def write(path, raw, **kwargs):
    original(path, raw, **kwargs)
    if sys.argv[3] == 'manifest' and path.parent.name == 'snapshots':
        os._exit(73)
module._write_file = write
def progress(event):
    if sys.argv[3] == 'chunk' and event.chunks_written:
        os._exit(73)
vault.publish(Path(sys.argv[2]), expected_head=None, on_progress=progress)
raise AssertionError('Crash point not reached')
'''
    result = subprocess.run([sys.executable, '-I', '-B', '-c', script, str(vault.root), str(source), phase,
                             str(Path(module.__file__).resolve())], capture_output=True, timeout=15)
    assert result.returncode == 73, result.stderr.decode(errors='replace')
    reopened = module.Vault.open_existing(vault.root, chunk_bytes=1024)
    assert reopened.head() is None
    kept = retained(reopened)
    assert kept
    events = []
    receipt = reopened.publish(source, expected_head=None, on_progress=events.append)
    assert events[-1].chunks_reused >= len(kept)
    assert all(p.read_bytes() == data for p, data in kept.items())
    restored = reopened.materialize(receipt.snapshot_id, tmp_path / 'copy', expected_token=receipt.transfer_token)
    assert tree(restored) == tree(source)


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX FIFO test')
def test_source_replaced_by_fifo_does_not_block_worker(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'input.txt').write_bytes(b'original input')
    vault = module.Vault(tmp_path / 'vault', chunk_bytes=1024)
    script = r'''
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[3]).resolve().parents[2]))
from carr_library.sync import vault as module
assert Path(module.__file__).resolve() == Path(sys.argv[3]).resolve()
source = Path(sys.argv[2])
vault = module.Vault.open_existing(Path(sys.argv[1]), chunk_bytes=1024)
real_open = os.open
swapped = False
def opening(path, flags, *args, **kwargs):
    global swapped
    if path == source / 'input.txt' and not swapped:
        swapped = True
        path.unlink()
        os.mkfifo(path)
    return real_open(path, flags, *args, **kwargs)
os.open = opening
try:
    vault.publish(source, expected_head=None)
except module.VaultError as exc:
    assert swapped and 'changed' in str(exc)
    assert vault.head() is None
else:
    raise AssertionError('Changed source unexpectedly accepted')
finally:
    os.open = real_open
'''
    result = subprocess.run([sys.executable, '-I', '-B', '-c', script, str(vault.root), str(source),
                             str(Path(module.__file__).resolve())], capture_output=True, timeout=3)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert vault.head() is None and not retained(vault)
    (source / 'input.txt').unlink()
    (source / 'input.txt').write_bytes(b'original input')
    receipt = vault.publish(source, expected_head=None)
    restored = vault.materialize(receipt.snapshot_id, tmp_path / 'copy', expected_token=receipt.transfer_token)
    assert tree(restored) == tree(source)
