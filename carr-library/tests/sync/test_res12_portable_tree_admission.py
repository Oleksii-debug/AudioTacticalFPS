"""A complete portable ZIP must represent one stable, admitted source tree."""
from hashlib import sha256
import os
from pathlib import Path

import pytest
from carr_library.sync import archive as module


def make_tree(root):
    root.mkdir()
    (root / module.INVENTORY).write_text('{}', encoding='utf-8')
    (root / 'Книга').mkdir()
    (root / 'Книга' / 'a.txt').write_bytes(b'old')
    (root / 'Книга' / 'b.txt').write_bytes(b'last')
    (root / 'empty').mkdir()
    return root


def tree_hashes(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def change_tree(source, change):
    member = source / 'Книга' / 'a.txt'
    if change == 'rewrite':
        member.write_bytes(b'new')
    elif change == 'rewrite-preserve-mtime':
        info = member.stat()
        member.write_bytes(b'new')
        os.utime(member, ns=(info.st_atime_ns, info.st_mtime_ns))
    elif change == 'grow':
        member.write_bytes(b'old plus more')
    elif change == 'delete':
        member.unlink()
    elif change == 'rename':
        member.rename(member.with_name('renamed.txt'))
    elif change == 'replace':
        replacement = member.with_name('replacement')
        replacement.write_bytes(b'new')
        os.replace(replacement, member)
    elif change == 'new-file':
        (source / 'Книга' / 'new.txt').write_bytes(b'added')
    elif change == 'new-directory':
        (source / 'added').mkdir()
    elif change == 'remove-directory':
        (source / 'empty').rmdir()
    elif change == 'replace-directory':
        (source / 'empty').rename(source / 'old-empty')
        (source / 'empty').mkdir()
    elif change == 'manifest':
        (source / module.INVENTORY).write_text('{"changed":true}', encoding='utf-8')
    else:
        raise AssertionError(change)


@pytest.mark.parametrize('change', [
    'rewrite', 'rewrite-preserve-mtime', 'grow', 'delete', 'rename', 'replace',
    'new-file', 'new-directory', 'remove-directory', 'replace-directory', 'manifest',
])
@pytest.mark.parametrize('boundary', ['last-progress', 'after-output-hash'])
def test_late_tree_change_rejected_without_removing_inputs(tmp_path, monkeypatch, change, boundary):
    source = make_tree(tmp_path / 'source')
    target = tmp_path / 'transfer.zip'
    changed = False
    real_hash = module.hash_file

    def mutate():
        nonlocal changed
        assert not changed
        changed = True
        change_tree(source, change)

    def progress(message):
        if boundary == 'last-progress' and '5 of 5' in message:
            mutate()

    def hashing(path, **kwargs):
        result = real_hash(path, **kwargs)
        if boundary == 'after-output-hash' and Path(path) == target:
            mutate()
        return result

    monkeypatch.setattr(module, 'hash_file', hashing)
    with pytest.raises((ValueError, OSError)):
        module.pack_directory(source, target, on_status=progress)
    assert changed
    assert source.is_dir()
    assert not target.exists()
    assert (source / 'Книга' / 'b.txt').read_bytes() == b'last'


def test_native_change_time_is_rechecked_after_stream_completion(tmp_path, monkeypatch):
    source = make_tree(tmp_path / 'source')
    target = tmp_path / 'transfer.zip'
    changed = False
    member = source / 'Книга' / 'a.txt'
    member_inode = member.stat().st_ino

    def native(stream):
        return 2 if changed and os.fstat(stream.fileno()).st_ino == member_inode else 1

    def progress(message):
        nonlocal changed
        if '5 of 5' in message:
            changed = True

    monkeypatch.setattr(module, 'stream_change_time', native)
    with pytest.raises(ValueError, match='changed'):
        module.pack_directory(source, target, on_status=progress)
    assert changed and not target.exists()
    assert member.read_bytes() == b'old'


@pytest.mark.parametrize('limit', ['files', 'bytes'])
def test_second_inventory_obeys_same_budget(tmp_path, monkeypatch, limit):
    source = make_tree(tmp_path / 'source')
    target = tmp_path / 'transfer.zip'
    if limit == 'files':
        monkeypatch.setattr(module, 'MAX_FILES', 5)
    else:
        monkeypatch.setattr(module, 'MAX_TOTAL', 9)

    def progress(message):
        if '5 of 5' in message:
            (source / 'new').write_bytes(b'extra')

    with pytest.raises(ValueError, match='budget'):
        module.pack_directory(source, target, on_status=progress)
    assert not target.exists()
    assert (source / 'new').read_bytes() == b'extra'


def test_stop_during_final_inventory_releases_only_owned_archive(tmp_path, monkeypatch):
    source = make_tree(tmp_path / 'source')
    target = tmp_path / 'transfer.zip'
    real_walk = module.os.walk
    walks = 0
    stopped = False

    def walking(path, **kwargs):
        nonlocal walks, stopped
        walks += 1
        for result in real_walk(path, **kwargs):
            if walks == 2:
                stopped = True
            yield result

    monkeypatch.setattr(module.os, 'walk', walking)
    with pytest.raises(InterruptedError):
        module.pack_directory(source, target, cancelled=lambda: stopped)
    assert walks == 2 and stopped and not target.exists()
    assert (source / 'Книга' / 'a.txt').read_bytes() == b'old'


@pytest.mark.parametrize('size', [0, 1, 1023, 1024, 1025, 2 * 1024 + 19])
def test_stable_tree_pack_reopen_roundtrip_deterministic(tmp_path, monkeypatch, size):
    monkeypatch.setattr(module, 'CHUNK', 1024)
    source = make_tree(tmp_path / 'source')
    (source / 'Книга' / 'a.txt').write_bytes(bytes((i % 251 for i in range(size))))
    expected = tree_hashes(source)
    first, second = tmp_path / 'first.zip', tmp_path / 'second.zip'
    one = module.pack_directory(source, first)
    two = module.pack_directory(source, second)
    assert one == two
    assert one['sha256'] == sha256(first.read_bytes()).hexdigest()
    assert first.read_bytes() == second.read_bytes()
    restored = module.unpack_archive(first, tmp_path / 'restored')
    assert tree_hashes(restored) == expected == tree_hashes(source)
    assert (restored / 'empty').is_dir()
    assert (restored / 'Книга' / 'a.txt').stat().st_ino != (source / 'Книга' / 'a.txt').stat().st_ino


def test_earlier_bytes_rechecked_even_if_all_metadata_collides(tmp_path, monkeypatch):
    source = make_tree(tmp_path / 'source')
    target = tmp_path / 'transfer.zip'
    member = source / 'Книга' / 'a.txt'
    # Model a Windows timestamp collision independently of the host filesystem.
    monkeypatch.setattr(module, '_identity', lambda info: (info.st_dev, info.st_ino, info.st_size))
    monkeypatch.setattr(module, 'stream_change_time', lambda stream: 7)

    def progress(message):
        if '5 of 5' in message:
            member.write_bytes(b'new')

    with pytest.raises(ValueError, match='bytes changed'):
        module.pack_directory(source, target, on_status=progress)
    assert member.read_bytes() == b'new' and not target.exists()


def test_output_modified_during_final_revalidation_is_not_admitted(tmp_path, monkeypatch):
    source = make_tree(tmp_path / 'source')
    target = tmp_path / 'transfer.zip'
    real_walk = module.os.walk
    walks = 0

    def walking(path, **kwargs):
        nonlocal walks
        walks += 1
        for result in real_walk(path, **kwargs):
            if walks == 2 and Path(result[0]) == source:
                with target.open('ab') as out:
                    out.write(b'changed')
            yield result

    monkeypatch.setattr(module.os, 'walk', walking)
    with pytest.raises(ValueError, match='output changed'):
        module.pack_directory(source, target)
    assert walks == 2 and not target.exists()


def test_cancellation_during_final_content_check(tmp_path, monkeypatch):
    source = make_tree(tmp_path / 'source')
    target = tmp_path / 'transfer.zip'
    real_open = module._open_regular
    reads = 0
    stopped = False

    def opening(path):
        nonlocal reads, stopped
        if Path(path) == source / 'Книга' / 'a.txt':
            reads += 1
            if reads == 2:
                stopped = True
        return real_open(path)

    monkeypatch.setattr(module, '_open_regular', opening)
    with pytest.raises(InterruptedError):
        module.pack_directory(source, target, cancelled=lambda: stopped)
    assert stopped and reads == 2 and not target.exists()
    assert (source / 'Книга' / 'a.txt').read_bytes() == b'old'
