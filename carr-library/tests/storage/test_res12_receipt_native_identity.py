"""Path and descriptor timestamps must use the same cross-platform identity."""
from hashlib import sha256
import os

import pytest

from carr_library.assistant import backup_receipt as receipt


@pytest.mark.parametrize('size', [0, 1, 4096, 1024 * 1024 + 1])
@pytest.mark.parametrize('update', ['new', 'rewrite', 'utime', 'rename'])
def test_receipt_path_handle_identity(tmp_path, size, update):
    path = tmp_path / 'Контрольний файл.bin'
    path.write_bytes(b'a' * size)
    if update == 'rewrite':
        path.write_bytes(b'b' * size)
    elif update == 'utime':
        info = path.stat()
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns - 1_000_000_000))
    elif update == 'rename':
        other = tmp_path / 'renamed.bin'
        path.rename(other)
        path = other
    before = path.lstat()
    with path.open('rb') as stream:
        actual = os.fstat(stream.fileno())
        assert receipt._stamp(before) == receipt._stamp(actual), (
            'path/handle metadata', before.st_ctime_ns, actual.st_ctime_ns,
            getattr(before, 'st_birthtime_ns', None), getattr(actual, 'st_birthtime_ns', None))
        native = receipt.stream_change_time(stream)
        if os.name == 'nt':
            assert isinstance(native, int) and native > 0
    assert receipt._native_pin(path)[:-1] == receipt._stamp(before)


@pytest.mark.parametrize('size', [1, 4096, 1024 * 1024 + 1])
@pytest.mark.parametrize('nested', [False, True])
def test_receipt_retains_content_integrity_after_timestamp_normalization(tmp_path, size, nested):
    root = tmp_path / 'snapshot'
    root.mkdir()
    raw = b'{"fixture":true}\n'
    (root / 'manifest.json').write_bytes(raw)
    (root / 'empty.bin').write_bytes(b'')
    folder = root
    if nested:
        folder = root / 'Українські матеріали'
        folder.mkdir()
    path = folder / 'source.bin'
    path.write_bytes(b'a' * size)
    budget = dict(max_files=8, max_bytes=4 * 1024 * 1024)
    checksum = sha256(raw).hexdigest()
    captured = receipt.capture_backup_receipt(root, checksum, **budget)
    assert receipt.verify_backup_receipt(root, captured, **budget) == captured
    old = path.stat()
    path.write_bytes(b'b' * size)
    os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
    with pytest.raises(ValueError):
        receipt.verify_backup_receipt(root, captured, **budget)
    assert path.read_bytes() == b'b' * size
