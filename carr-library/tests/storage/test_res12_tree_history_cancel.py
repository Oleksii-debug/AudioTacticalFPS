"""Publication and inert history cancellation: no completion after Stop."""
import errno
from hashlib import sha256
import os
from pathlib import Path
from threading import Event

import pytest
from carr_library import backup_files as files, backup_historical as history
from carr_library.audio import jobs


def _tree(tmp_path):
    stage = tmp_path / 'stage'
    stage.mkdir()
    return stage, tmp_path / 'restore'


def _link(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('directory symlinks unavailable')


def test_tree_cancel_before_target_creation(tmp_path):
    stage, target = _tree(tmp_path)
    with pytest.raises(InterruptedError):
        files.publish_tree(stage, target, cancelled=lambda: True)
    assert not target.exists()
    assert stage.is_dir()


def test_tree_cancel_during_directory_creation(tmp_path, monkeypatch):
    stage, target = _tree(tmp_path)
    for name in ('a', 'b', 'c'):
        (stage / name).mkdir()
    stop = Event()
    mkdir = Path.mkdir
    def wrapped(path, *args, **kwargs):
        mkdir(path, *args, **kwargs)
        if path == target / 'a':
            stop.set()
    monkeypatch.setattr(Path, 'mkdir', wrapped)
    with pytest.raises(InterruptedError):
        files.publish_tree(stage, target, cancelled=stop.is_set)
    assert (target / 'a').is_dir()
    assert not (target / 'b').exists()
    assert not (target / 'c').exists()


def test_tree_cancel_during_final_directory_flush(tmp_path, monkeypatch):
    stage, target = _tree(tmp_path)
    stop = Event()
    sync = files.sync_directory
    def wrapped(path):
        sync(path)
        stop.set()
    monkeypatch.setattr(files, 'sync_directory', wrapped)
    with pytest.raises(InterruptedError):
        files.publish_tree(stage, target, cancelled=stop.is_set)
    assert target.is_dir()  # caller owns the incomplete root; no rollback


def test_tree_cancel_skips_remaining_directory_flushes(tmp_path, monkeypatch):
    stage, target = _tree(tmp_path)
    (stage / 'a').mkdir()
    (stage / 'b').mkdir()
    stop = Event()
    calls = []
    sync = files.sync_directory
    def wrapped(path):
        sync(path)
        calls.append(path)
        stop.set()
    monkeypatch.setattr(files, 'sync_directory', wrapped)
    with pytest.raises(InterruptedError):
        files.publish_tree(stage, target, cancelled=stop.is_set)
    assert len(calls) == 1


def test_tree_empty_source_under_symlink_is_rejected(tmp_path):
    stage, target = _tree(tmp_path)
    (stage / 'empty').mkdir()
    alias = tmp_path / 'alias'
    _link(alias, stage)
    with pytest.raises(ValueError):
        files.publish_tree(alias / 'empty', target)
    assert not target.exists()


def test_tree_empty_target_under_symlink_is_rejected(tmp_path):
    stage, _ = _tree(tmp_path)
    outside = tmp_path / 'outside'
    outside.mkdir()
    alias = tmp_path / 'alias'
    _link(alias, outside)
    with pytest.raises(ValueError):
        files.publish_tree(stage, alias / 'restore')
    assert not list(outside.iterdir())


def test_tree_nested_target_rejected_without_writes(tmp_path, monkeypatch):
    stage, _ = _tree(tmp_path)
    target = stage / 'restore'
    # Bound the old implementation's recursion and ensure rejection is before mkdir.
    walk = files.os.walk
    def limited(*args, **kwargs):
        for index, row in enumerate(walk(*args, **kwargs)):
            if index > 5:
                raise RuntimeError('recursive publication')
            yield row
    monkeypatch.setattr(files.os, 'walk', limited)
    with pytest.raises(ValueError):
        files.publish_tree(stage, target)
    assert not target.exists()


def test_tree_existing_target_never_overwritten(tmp_path):
    stage, target = _tree(tmp_path)
    target.mkdir()
    (target / 'original').write_bytes(b'owner bytes')
    (stage / 'original').write_bytes(b'other bytes')
    with pytest.raises(FileExistsError):
        files.publish_tree(stage, target)
    assert (target / 'original').read_bytes() == b'owner bytes'
    assert (stage / 'original').read_bytes() == b'other bytes'


def test_tree_real_native_unicode_and_hashes(tmp_path):
    stage, target = _tree(tmp_path)
    (stage / 'черга').mkdir()
    (stage / 'порожня').mkdir()
    payload = {'черга/файл.json': b'{"state":"paused"}\n', 'дані.txt': b'\x00' * 8192}
    for name, value in payload.items():
        (stage / name).write_bytes(value)
    files.publish_tree(stage, target)
    for name, value in payload.items():
        assert sha256((target / name).read_bytes()).digest() == sha256(value).digest()
        assert not (stage / name).exists()
        assert (target / name).stat().st_nlink == 1
    assert (target / 'порожня').is_dir()


def test_tree_disk_failure_not_reported_as_success(tmp_path, monkeypatch):
    stage, target = _tree(tmp_path)
    (stage / 'a').write_bytes(b'first')
    (stage / 'b').write_bytes(b'second')
    native = jobs.publish_noreplace
    def wrapped(source, destination, **kwargs):
        if source.name == 'b':
            raise OSError(errno.ENOSPC, 'injected disk exhaustion')
        return native(source, destination, **kwargs)
    monkeypatch.setattr(jobs, 'publish_noreplace', wrapped)
    with pytest.raises(OSError) as exc:
        files.publish_tree(stage, target)
    assert exc.value.errno == errno.ENOSPC
    assert (target / 'a').read_bytes() == b'first'
    assert not (target / 'b').exists()
    assert (stage / 'b').read_bytes() == b'second'


def test_tree_hardlink_rejected(tmp_path):
    stage, target = _tree(tmp_path)
    source = tmp_path / 'external'
    source.write_bytes(b'original')
    try:
        os.link(source, stage / 'alias')
    except OSError:
        pytest.skip('hard links unavailable')
    with pytest.raises(ValueError):
        files.publish_tree(stage, target)
    assert source.read_bytes() == b'original'
    assert not (target / 'alias').exists()


@pytest.mark.parametrize('present', [False, True])
def test_history_cancel_empty_namespace(tmp_path, present):
    if present:
        (tmp_path / history.DIRECTORY).mkdir(parents=True)
    with pytest.raises(InterruptedError):
        history.state_paths(tmp_path, cancelled=lambda: True)


def _archive(tmp_path):
    archive = tmp_path / history.DIRECTORY / ('a' * 64)
    (archive / 'files').mkdir(parents=True)
    (archive / 'manifest.json').write_bytes(b'{}')
    return archive


def _manifest_fixture(monkeypatch, *, manifest=None):
    manifest = {} if manifest is None else manifest
    monkeypatch.setattr(history, '_manifest', lambda *args: (b'{}', manifest))
    monkeypatch.setattr(history, '_payload_entries', lambda *args: [])
    monkeypatch.setattr(history, '_inventory', lambda *args: None)
    monkeypatch.setattr(history, 'verify_state', lambda *args, **kwargs: None)
    monkeypatch.setattr(history, '_validate_transcription', lambda *args, **kwargs: None)
    monkeypatch.setattr(history, '_validate_queue', lambda *args, **kwargs: None)
    monkeypatch.setattr(history, 'source_inventory', lambda *args: ('', [], ()))


def test_history_cancel_during_manifest_read(tmp_path, monkeypatch):
    archive = _archive(tmp_path)
    _manifest_fixture(monkeypatch)
    stop = Event()
    def manifest(*args):
        stop.set()
        return b'{}', {}
    def inventory(*args):
        pytest.fail('inventory ran after cancellation')
    monkeypatch.setattr(history, '_manifest', manifest)
    monkeypatch.setattr(history, '_inventory', inventory)
    with pytest.raises(InterruptedError):
        history.state_paths(tmp_path, cancelled=stop.is_set)
    assert (archive / 'manifest.json').read_bytes() == b'{}'


def test_history_cancel_after_empty_inventory(tmp_path, monkeypatch):
    _archive(tmp_path)
    _manifest_fixture(monkeypatch)
    stop = Event()
    monkeypatch.setattr(history, '_inventory', lambda *args: stop.set())
    with pytest.raises(InterruptedError):
        history.state_paths(tmp_path, cancelled=stop.is_set)


def test_history_cancel_during_root_enumeration(tmp_path, monkeypatch):
    archive = _archive(tmp_path)
    for char in 'bcde':
        (archive.parent / (char * 64)).mkdir()
    stop = Event()
    scanned = []
    scandir = os.scandir
    class Scan:
        def __enter__(self):
            self.entries = scandir(archive.parent)
            return self
        def __exit__(self, *exc):
            self.entries.close()
        def __iter__(self):
            for entry in self.entries:
                scanned.append(entry.name)
                stop.set()
                yield entry
    monkeypatch.setattr(history.os, 'scandir', lambda path: Scan() if path == archive.parent else scandir(path))
    with pytest.raises(InterruptedError):
        history.state_paths(tmp_path, cancelled=stop.is_set)
    assert len(scanned) == 1


def test_history_validate_cancel_after_last_queue(tmp_path, monkeypatch):
    archive = _archive(tmp_path)
    _manifest_fixture(monkeypatch)
    monkeypatch.setattr(history, 'state_paths', lambda *args, **kwargs: (archive / 'manifest.json',))
    stop = Event()
    monkeypatch.setattr(history, '_validate_queue', lambda *args, **kwargs: stop.set())
    with pytest.raises(InterruptedError):
        history.validate_state_tree(tmp_path, cancelled=stop.is_set)


def test_history_retain_cancel_before_stage(tmp_path, monkeypatch):
    _manifest_fixture(monkeypatch)
    source, stage = _tree(tmp_path)
    stop = Event()
    def manifest(*args):
        stop.set()
        return b'{}', {}
    monkeypatch.setattr(history, '_manifest', manifest)
    with pytest.raises(InterruptedError):
        history.retain_state(source, stage, {}, 'a' * 64, cancelled=stop.is_set)
    assert not stage.exists()


def test_history_verify_cancel_after_last_queue(tmp_path, monkeypatch):
    _manifest_fixture(monkeypatch)
    stop = Event()
    monkeypatch.setattr(history, '_validate_queue', lambda *args, **kwargs: stop.set())
    with pytest.raises(InterruptedError):
        history.verify_source(tmp_path, {}, cancelled=stop.is_set)


def test_history_normal_inventory(tmp_path, monkeypatch):
    archive = _archive(tmp_path)
    _manifest_fixture(monkeypatch)
    name = 'b' * 64
    (archive / 'files' / name).write_bytes(b'inert')
    monkeypatch.setattr(history, '_payload_entries', lambda *args: [{'filename': name}])
    assert history.state_paths(tmp_path) == tuple(sorted((archive / 'manifest.json', archive / 'files' / name)))
    history.validate_state_tree(tmp_path)
    assert (archive / 'files' / name).read_bytes() == b'inert'
