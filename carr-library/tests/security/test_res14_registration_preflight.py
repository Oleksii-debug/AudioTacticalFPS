"""Preflight the fixed Start-menu paths before changing registry state."""
from copy import deepcopy
import errno
import os
from pathlib import Path
import sqlite3

import pytest

from carr_library.security import windows_registration as wrapper
from carr_library.security._files import TrustError
from .test_managed_registration import registration


@pytest.mark.parametrize('name', wrapper.LINKS)
@pytest.mark.parametrize('remove', [False, True], ids=['replace', 'remove'])
@pytest.mark.parametrize('kind', ['symlink', 'dangling', 'hardlink', 'directory'])
def test_unsafe_shortcut_blocks_all_wrapper_mutations(registration, tmp_path, name, remove, kind):
    native, root, saved = registration
    native.winreg.values['DisplayVersion'] = ('new build', 1)
    current = deepcopy(native.winreg.values)
    unrelated = tmp_path / 'private synthetic data.txt'
    unrelated.write_bytes(b'private fixture bytes')
    absent = tmp_path / 'absent.txt'
    for item in wrapper.LINKS:
        (native.menu_root / item).write_bytes(b'new shortcut ' + item.encode())
    blocked = native.menu_root / name
    blocked.unlink()
    try:
        if kind == 'symlink':
            blocked.symlink_to(unrelated)
        elif kind == 'dangling':
            blocked.symlink_to(absent)
        elif kind == 'hardlink':
            os.link(unrelated, blocked)
        else:
            blocked.mkdir()
    except (OSError, NotImplementedError):
        if kind == 'directory':
            raise
        pytest.skip('Local filesystem does not permit the selected link fixture')
    if remove:
        saved['shortcuts'][name] = None
    with pytest.raises(TrustError):
        native.restore(root, saved)
    assert native.winreg.values == current
    assert not native.winreg.mutations
    for item in wrapper.LINKS:
        if item != name:
            assert (native.menu_root / item).read_bytes() == b'new shortcut ' + item.encode()
    assert unrelated.read_bytes() == b'private fixture bytes'
    assert not absent.exists()
    assert os.path.lexists(blocked)
    if kind == 'directory':
        blocked.rmdir()
    else:
        blocked.unlink()
    native.restore(root, saved)
    assert native.snapshot(root) == saved
    assert unrelated.read_bytes() == b'private fixture bytes'


@pytest.mark.parametrize('name', wrapper.LINKS)
def test_disk_failure_during_shortcut_replay_can_retry(registration, tmp_path, monkeypatch, name):
    native, root, saved = registration
    data = tmp_path / 'synthetic library.sqlite'
    with sqlite3.connect(data) as connection:
        connection.execute('CREATE TABLE user_data(kind TEXT PRIMARY KEY, content TEXT)')
        expected = [(kind, 'synthetic ' + kind) for kind in
                    ('library', 'voice', 'bookmark', 'project', 'queue')]
        connection.executemany('INSERT INTO user_data VALUES (?, ?)', expected)
    connection.close()
    initial = data.read_bytes()

    def verify_data():
        assert data.read_bytes() == initial
        with sqlite3.connect(data.as_uri() + '?mode=ro', uri=True) as db:
            assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
            assert db.execute('SELECT * FROM user_data ORDER BY kind').fetchall() == sorted(expected)
        db.close()

    native.winreg.values['DisplayVersion'] = ('new build', 1)
    for item in wrapper.LINKS:
        (native.menu_root / item).write_bytes(b'new shortcut')
    original = os.replace
    observed = []

    def fail(source, destination, *args, **kwargs):
        if Path(destination) == native.menu_root / name:
            assert Path(source).is_file()
            observed.append(Path(source))
            raise OSError(errno.ENOSPC, 'synthetic disk full')
        return original(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, 'replace', fail)
    with pytest.raises(OSError) as exc:
        native.restore(root, saved)
    assert exc.value.errno == errno.ENOSPC
    assert len(observed) == 1 and not observed[0].exists()
    assert not list(native.menu_root.glob('.trust-*'))
    assert (native.menu_root / name).read_bytes() == b'new shortcut'
    verify_data()
    monkeypatch.setattr(os, 'replace', original)
    native.restore(root, saved)
    assert native.snapshot(root) == saved
    verify_data()
