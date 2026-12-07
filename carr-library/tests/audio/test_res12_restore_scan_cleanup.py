"""Fault injection at both exact Audio Studio restore inventory boundaries."""
import errno
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio import backup
from carr_library.audio.jobs import RenderCancelled


@pytest.mark.parametrize('scan_number,label', [
    (1, 'Audio restore inventory'),
    (2, 'Audio restore settlement'),
])
@pytest.mark.parametrize('failure', ['read', 'foreign', 'close-only'])
def test_restore_scan_preserves_primary_error(tmp_path, monkeypatch, scan_number, label, failure):
    root = tmp_path / 'stage'
    (root / 'project' / 'audio').mkdir(parents=True)
    real_scan = backup.os.scandir
    calls = []
    root_scans = 0

    class FaultyScan:
        def __init__(self, path):
            self.inner = real_scan(path)
            self.injected = False

        def __iter__(self):
            return self

        def __next__(self):
            if not self.injected:
                self.injected = True
                if failure == 'read':
                    raise OSError(errno.ENOSPC, 'synthetic iteration failure')
                if failure == 'foreign':
                    return SimpleNamespace(name='foreign', path=str(root / 'foreign'))
            return next(self.inner)

        def close(self):
            calls.append('close')
            self.inner.close()
            raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def scan(path):
        nonlocal root_scans
        if Path(path) == root:
            root_scans += 1
            if root_scans == scan_number:
                return FaultyScan(path)
        return real_scan(path)

    monkeypatch.setattr(backup.os, 'scandir', scan)
    if failure == 'foreign':
        with pytest.raises(ValueError, match='undeclared staging entry|tree changed') as caught:
            backup._verify_restore_tree(root, {}, cancelled=lambda: False)
    else:
        with pytest.raises(OSError) as caught:
            backup._verify_restore_tree(root, {}, cancelled=lambda: False)
        assert caught.value.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
    assert calls == ['close']
    if failure != 'close-only':
        assert any(label + ' close also failed' in note for note in caught.value.__notes__)
    assert (root / 'project' / 'audio').is_dir()
    assert not (root / 'foreign').exists()


def test_restore_scan_keeps_stop_even_when_close_fails(tmp_path, monkeypatch):
    root = tmp_path / 'stage'
    (root / 'project' / 'audio').mkdir(parents=True)
    real_scan = backup.os.scandir
    entered = False
    closed = []

    class Scan:
        def __init__(self):
            self.inner = real_scan(root)

        def __iter__(self):
            return self

        def __next__(self):
            nonlocal entered
            entry = next(self.inner)
            entered = True
            return entry

        def close(self):
            closed.append(True)
            self.inner.close()
            raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setattr(backup.os, 'scandir',
                        lambda path: Scan() if Path(path) == root else real_scan(path))
    with pytest.raises(RenderCancelled) as caught:
        backup._verify_restore_tree(root, {}, cancelled=lambda: entered)
    assert closed == [True]
    assert any('Audio restore inventory close also failed' in note for note in caught.value.__notes__)
    assert (root / 'project' / 'audio').is_dir()
