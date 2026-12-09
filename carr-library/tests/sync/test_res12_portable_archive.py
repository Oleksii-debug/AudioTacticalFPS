"""Portable archive inventory, bounded I/O and cancellation regressions."""
from hashlib import sha256
import os
from zipfile import ZipFile

import pytest

from carr_library.sync import archive as module


def tree(tmp_path):
    root = tmp_path / 'source'
    root.mkdir()
    (root / module.INVENTORY).write_text('{}', encoding='utf-8')
    (root / 'z.txt').write_bytes(b'old')
    return root


@pytest.mark.parametrize('kind', ['grow', 'shrink', 'replace'])
def test_pack_binds_file_to_inventory(tmp_path, monkeypatch, kind):
    source = tree(tmp_path)
    target = tmp_path / 'out.zip'
    member = source / 'z.txt'
    real_open = module._open_regular
    monkeypatch.setattr(module, 'MAX_TOTAL', 5)

    def opening(path):
        if path == member:
            if kind == 'replace':
                replacement = source / 'replacement'
                replacement.write_bytes(b'new')
                os.replace(replacement, member)
            else:
                member.write_bytes(b'x' * (100 if kind == 'grow' else 1))
        return real_open(path)

    monkeypatch.setattr(module, '_open_regular', opening)
    with pytest.raises(ValueError, match='changed after inventory'):
        module.pack_directory(source, target)
    assert not target.exists()
    assert (source / module.INVENTORY).read_text() == '{}'


def test_walk_error_does_not_produce_incomplete_snapshot(tmp_path, monkeypatch):
    source = tree(tmp_path)
    target = tmp_path / 'out.zip'

    def walk(path, *, followlinks, onerror=None):
        yield path, [], [module.INVENTORY]
        if onerror:
            onerror(PermissionError('injected directory error'))

    monkeypatch.setattr(module.os, 'walk', walk)
    with pytest.raises(PermissionError, match='injected directory error'):
        module.pack_directory(source, target)
    assert not target.exists()


@pytest.mark.parametrize('name', ['CARR-TRANSFER.JSON', 'Carr-transfer.json'])
def test_exact_inventory_file_required_on_pack(tmp_path, name):
    source = tree(tmp_path)
    (source / module.INVENTORY).rename(source / name)
    target = tmp_path / 'out.zip'
    with pytest.raises(ValueError, match='metadata is missing'):
        module.pack_directory(source, target)
    assert not target.exists()


@pytest.mark.parametrize('name', ['CARR-TRANSFER.JSON', 'Carr-transfer.json'])
def test_exact_inventory_file_required_on_unpack(tmp_path, name):
    path = tmp_path / 'out.zip'
    with ZipFile(path, 'w') as archive:
        archive.writestr(name, '{}')
    target = tmp_path / 'unpacked'
    with pytest.raises(ValueError, match='metadata is absent'):
        module.unpack_archive(path, target)
    assert not target.exists()


@pytest.mark.parametrize('names', [
    ('Books/a.txt', 'books/b.txt'),
    ('É/a.txt', 'E\u0301/b.txt'),
    ('A/', 'A-', 'a/x.txt'),
    ('parent/CHILD/a.txt', 'parent/child/b.txt'),
    ('a/B/', 'a/b/x.txt'),
])
def test_portable_parent_spelling_is_unambiguous(tmp_path, names):
    path = tmp_path / 'out.zip'
    with ZipFile(path, 'w') as archive:
        archive.writestr(module.INVENTORY, '{}')
        for name in names:
            archive.writestr(name, '' if name.endswith('/') else 'x')
    target = tmp_path / 'unpacked'
    with pytest.raises(ValueError, match='parent spellings'):
        module.unpack_archive(path, target)
    assert not target.exists()


def test_consistent_implicit_parent_and_unicode_roundtrip(tmp_path):
    path = tmp_path / 'out.zip'
    with ZipFile(path, 'w') as archive:
        archive.writestr(module.INVENTORY, '{}')
        archive.writestr('Книга/É/a.txt', 'цитата')
        archive.writestr('Книга/É/b.txt', 'оригінал')
    restored = module.unpack_archive(path, tmp_path / 'unpacked')
    assert (restored / 'Книга/É/a.txt').read_text(encoding='utf-8') == 'цитата'
    assert (restored / 'Книга/É/b.txt').read_text(encoding='utf-8') == 'оригінал'


def test_unpack_late_cancellation_never_returns_success(tmp_path):
    source = tree(tmp_path)
    path = tmp_path / 'out.zip'
    module.pack_directory(source, path)
    stopped = False

    def progress(message):
        nonlocal stopped
        if '2 of 2' in message:
            stopped = True

    with pytest.raises(InterruptedError):
        module.unpack_archive(path, tmp_path / 'private-unpacked',
                              cancelled=lambda: stopped, on_status=progress)
    assert stopped
    # The caller owns private staging and decides when to discard it.
    assert (source / 'z.txt').read_bytes() == b'old'
    assert (module.unpack_archive(path, tmp_path / 'retry') / 'z.txt').read_bytes() == b'old'


def test_empty_file_hash_honors_cancel_after_admission(tmp_path, monkeypatch):
    path = tmp_path / 'empty'
    path.touch()
    real_open = module._open_regular
    stopped = False

    def opening(value):
        nonlocal stopped
        result = real_open(value)
        stopped = True
        return result

    monkeypatch.setattr(module, '_open_regular', opening)
    with pytest.raises(InterruptedError):
        module.hash_file(path, cancelled=lambda: stopped)


def test_pack_honors_cancel_after_digest(tmp_path, monkeypatch):
    source = tree(tmp_path)
    path = tmp_path / 'out.zip'
    real_hash = module.hash_file
    stopped = False

    def hashing(*args, **kwargs):
        nonlocal stopped
        digest = real_hash(*args, **kwargs)
        stopped = True
        return digest

    monkeypatch.setattr(module, 'hash_file', hashing)
    with pytest.raises(InterruptedError):
        module.pack_directory(source, path, cancelled=lambda: stopped)
    assert not path.exists()


@pytest.mark.parametrize('size', [0, 1, 1024, 1025])
def test_hash_and_pack_preserve_exact_bytes_at_boundaries(tmp_path, monkeypatch, size):
    monkeypatch.setattr(module, 'CHUNK', 1024)
    source = tree(tmp_path)
    member = source / 'z.txt'
    member.write_bytes(b'x' * size)
    assert module.hash_file(member) == sha256(member.read_bytes()).hexdigest()
    path = tmp_path / 'out.zip'
    result = module.pack_directory(source, path)
    assert result['bytes'] == size + 2
    assert result['sha256'] == sha256(path.read_bytes()).hexdigest()
    assert (module.unpack_archive(path, tmp_path / 'unpacked') / 'z.txt').read_bytes() == member.read_bytes()


def test_growth_during_read_is_bounded_before_hash_success(tmp_path, monkeypatch):
    path = tmp_path / 'growing'
    path.write_bytes(b'x' * 3)
    real_open = module._open_regular
    monkeypatch.setattr(module, 'CHUNK', 1024)
    sizes = []

    class Reader:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *exc): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self, size):
            sizes.append(size)
            if len(sizes) == 1:
                with path.open('ab') as out:
                    out.write(b'y' * 10000)
            return self.stream.read(size)

    def opening(value):
        stream, before = real_open(value)
        return Reader(stream), before

    monkeypatch.setattr(module, '_open_regular', opening)
    with pytest.raises(ValueError):
        module.hash_file(path)
    assert sizes == [4]


@pytest.mark.parametrize('operation', ['hash', 'metadata'])
@pytest.mark.skipif(os.name == 'nt', reason='POSIX replacement of an open file; native Windows sharing is separate')
def test_path_replacement_during_read_rejected(tmp_path, monkeypatch, operation):
    path = tmp_path / 'old.json'
    path.write_bytes(b'{"a":1}')
    replacement = tmp_path / 'replacement.json'
    replacement.write_bytes(b'{"a":2}')
    real_open = module._open_regular

    class Reader:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *exc): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self, size):
            if replacement.exists():
                os.replace(replacement, path)
            return self.stream.read(size)

    def opening(value):
        stream, before = real_open(value)
        return Reader(stream), before

    monkeypatch.setattr(module, '_open_regular', opening)
    with pytest.raises(ValueError):
        (module.hash_file if operation == 'hash' else module.read_json)(path)
    assert path.read_bytes() == b'{"a":2}'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX replacement of an open file; native Windows sharing is separate')
def test_replaced_output_is_not_accepted_or_removed(tmp_path):
    source = tree(tmp_path)
    target = tmp_path / 'out.zip'
    replacement = tmp_path / 'foreign'
    replacement.write_bytes(b'foreign bytes')

    def progress(message):
        if '2 of 2' in message:
            os.replace(replacement, target)

    with pytest.raises(ValueError, match='ownership changed'):
        module.pack_directory(source, target, on_status=progress)
    assert target.read_bytes() == b'foreign bytes'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX replacement of an open file; native Windows sharing is separate')
def test_replaced_output_not_removed_on_cancellation(tmp_path):
    source = tree(tmp_path)
    target = tmp_path / 'out.zip'
    replacement = tmp_path / 'foreign'
    replacement.write_bytes(b'foreign bytes')
    stopped = False

    def progress(message):
        nonlocal stopped
        if '2 of 2' in message:
            os.replace(replacement, target)
            stopped = True

    with pytest.raises(InterruptedError):
        module.pack_directory(source, target, on_status=progress, cancelled=lambda: stopped)
    assert target.read_bytes() == b'foreign bytes'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX replacement of an open file; native Windows sharing is separate')
def test_archive_replacement_during_unpack_rejected(tmp_path):
    source = tree(tmp_path)
    path = tmp_path / 'out.zip'
    module.pack_directory(source, path)
    replacement = tmp_path / 'foreign'
    replacement.write_bytes(b'foreign bytes')

    def progress(message):
        if '2 of 2' in message:
            os.replace(replacement, path)

    with pytest.raises(ValueError, match='archive changed'):
        module.unpack_archive(path, tmp_path / 'private-unpacked', on_status=progress)
    assert path.read_bytes() == b'foreign bytes'
    assert (source / 'z.txt').read_bytes() == b'old'


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='POSIX FIFO test')
@pytest.mark.usefixtures('source_child_path')
def test_fifo_replacement_between_admission_and_open_does_not_hang(tmp_path):
    import subprocess
    import sys

    path = tmp_path / 'source'
    path.write_bytes(b'old')
    script = r'''
import os, sys
from pathlib import Path
from carr_library.sync import archive
path = Path(sys.argv[1])
real_open = os.open
def opening(value, flags, *args, **kwargs):
    if Path(value) == path:
        path.unlink()
        os.mkfifo(path)
    return real_open(value, flags, *args, **kwargs)
archive.os.open = opening
try:
    archive.hash_file(path)
except ValueError:
    sys.exit(0)
sys.exit(1)
'''
    result = subprocess.run([sys.executable, '-c', script, str(path)],
                            capture_output=True, timeout=5)
    assert result.returncode == 0, result.stderr
