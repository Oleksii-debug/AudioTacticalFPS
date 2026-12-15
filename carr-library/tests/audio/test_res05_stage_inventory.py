"""Fail closed when the local music worker inventory cannot be fully inspected."""
import os
import socket
import stat
import sys
from pathlib import Path

import pytest
from carr_library.audio import music


@pytest.mark.parametrize('kind', ['fifo', 'socket'])
def test_special_worker_entries_are_rejected(tmp_path, kind):
    if os.name != 'posix':
        pytest.skip('POSIX special-file fixture')
    path = tmp_path / 'unreviewed'
    sock = None
    try:
        if kind == 'fifo':
            os.mkfifo(path)
        elif sys.platform.startswith('linux'):
            # The worker scanner inspects the inode type, not a live socket.
            # Create an actual socket inode without binding any socket, so the
            # strict offline CI policy remains active throughout this test.
            os.mknod(path, stat.S_IFSOCK | 0o600)
            assert stat.S_ISSOCK(path.lstat().st_mode)
        else:
            sock = socket.socket(socket.AF_UNIX)
            sock.bind(str(path))
        with pytest.raises(ValueError, match='nonregular'):
            music._stage_budget(tmp_path, lambda: False)
    finally:
        if sock is not None:
            sock.close()


@pytest.mark.parametrize('nested', [False, True])
def test_scan_errors_are_not_silently_accepted(tmp_path, monkeypatch, nested):
    blocked = tmp_path / 'nested' if nested else tmp_path
    blocked.mkdir(exist_ok=True)
    (blocked / 'data.bin').write_bytes(b'x' * 50)
    original = os.scandir

    def fail(path):
        if Path(path) == blocked:
            raise PermissionError('synthetic denied directory')
        return original(path)

    monkeypatch.setattr(os, 'scandir', fail)
    with pytest.raises(PermissionError, match='synthetic denied'):
        music._stage_budget(tmp_path, lambda: False, maximum=100)


def test_missing_root_is_not_an_empty_inventory(tmp_path):
    with pytest.raises(FileNotFoundError):
        music._stage_budget(tmp_path / 'missing', lambda: False)


@pytest.mark.parametrize('live', [False, True])
def test_regular_root_is_not_an_empty_inventory(tmp_path, live):
    path = tmp_path / 'file'
    path.write_bytes(b'123')
    with pytest.raises(NotADirectoryError, match='staging directory'):
        music._stage_budget(path, lambda: False, live=live)
    assert path.read_bytes() == b'123'


def test_linked_root_is_rejected(tmp_path):
    if os.name != 'posix':
        pytest.skip('POSIX link fixture')
    target = tmp_path / 'target'
    target.mkdir()
    link = tmp_path / 'link'
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError, match='Linked'):
        music._stage_budget(link, lambda: False)


@pytest.mark.parametrize('limit, expected', [(6, False), (7, False), (5, True), (0, True)])
def test_exact_byte_budget_across_directories(tmp_path, limit, expected):
    (tmp_path / 'дані').mkdir()
    (tmp_path / 'a').write_bytes(b'abc')
    (tmp_path / 'дані' / 'b').write_bytes(b'def')
    if expected:
        with pytest.raises(ValueError, match='byte budget'):
            music._stage_budget(tmp_path, lambda: False, maximum=limit)
    else:
        assert music._stage_budget(tmp_path, lambda: False, maximum=limit) is False


def test_linked_entry_is_rejected(tmp_path):
    if os.name != 'posix':
        pytest.skip('POSIX link fixture')
    (tmp_path / 'a').write_bytes(b'x')
    (tmp_path / 'link').symlink_to(tmp_path / 'a')
    with pytest.raises(ValueError, match='Linked'):
        music._stage_budget(tmp_path, lambda: False)


@pytest.mark.parametrize('stop_at', [1, 2, 4, 6])
def test_cancellation_during_inventory(tmp_path, stop_at):
    for i in range(10):
        (tmp_path / str(i)).write_bytes(b'x')
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at

    assert music._stage_budget(tmp_path, cancelled) is True
    assert calls == stop_at


def test_file_count_limit(tmp_path):
    for i in range(4097):
        (tmp_path / str(i)).touch()
    with pytest.raises(ValueError, match='file budget'):
        music._stage_budget(tmp_path, lambda: False)
