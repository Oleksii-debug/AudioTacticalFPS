"""Private music worker staging must not accept shared file identities."""
import os
from pathlib import Path
import pytest
from carr_library.audio import music


def _link(source, target):
    try:
        os.link(source, target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f'Hardlinks unavailable on this filesystem: {exc}')


@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('size', [0, 1, 8192])
def test_stage_rejects_external_hardlink(tmp_path, nested, size):
    stage = tmp_path / 'stage'
    stage.mkdir()
    directory = stage / 'nested' if nested else stage
    directory.mkdir(exist_ok=True)
    original = tmp_path / 'asset.bin'
    payload = b'a' * size
    original.write_bytes(payload)
    alias = directory / 'raw.wav'
    _link(original, alias)
    with pytest.raises(ValueError, match='linked or replaced'):
        music._stage_budget(stage, lambda: False)
    assert original.read_bytes() == alias.read_bytes() == payload
    assert os.path.samefile(original, alias)


def test_stage_rejects_internal_alias(tmp_path):
    stage = tmp_path / 'stage'
    stage.mkdir()
    original = stage / 'raw.wav'
    original.write_bytes(b'pcm')
    alias = stage / 'second.wav'
    _link(original, alias)
    with pytest.raises(ValueError, match='linked or replaced'):
        music._stage_budget(stage, lambda: False)
    assert original.read_bytes() == alias.read_bytes() == b'pcm'


def test_stage_rejects_replaced_inode(tmp_path, monkeypatch):
    stage = tmp_path / 'stage'
    stage.mkdir()
    original = stage / 'raw.wav'
    original.write_bytes(b'old')
    replacement = tmp_path / 'replacement.wav'
    replacement.write_bytes(b'new')
    real = music.regular_file
    def swap(path):
        os.replace(replacement, path)
        return real(path)
    monkeypatch.setattr(music, 'regular_file', swap)
    with pytest.raises(ValueError, match='linked or replaced'):
        music._stage_budget(stage, lambda: False)
    assert original.read_bytes() == b'new'


@pytest.mark.parametrize('size', [0, 1, 8192])
def test_stage_accepts_owned_files_with_exact_budget(tmp_path, size):
    stage = tmp_path / 'stage'
    stage.mkdir()
    (stage / 'sub').mkdir()
    (stage / 'sub' / 'a').write_bytes(b'a' * size)
    (stage / 'b').write_bytes(b'b' * 3)
    assert music._stage_budget(stage, lambda: False, maximum=size+3) is False
    with pytest.raises(ValueError, match='byte budget'):
        music._stage_budget(stage, lambda: False, maximum=size+2)


def test_stage_cancel_before_read(tmp_path):
    assert music._stage_budget(tmp_path / 'absent', lambda: True) is True


def test_stage_cancel_during_inventory(tmp_path):
    (tmp_path / 'file').write_bytes(b'a')
    calls = iter((False, False, True))
    assert music._stage_budget(tmp_path, lambda: next(calls)) is True


def test_stage_rejects_symlink(tmp_path):
    stage = tmp_path / 'stage'
    stage.mkdir()
    original = tmp_path / 'asset.bin'
    original.write_bytes(b'x')
    try:
        (stage / 'alias').symlink_to(original)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f'Symlinks unavailable on this filesystem: {exc}')
    with pytest.raises(ValueError):
        music._stage_budget(stage, lambda: False)
    assert original.read_bytes() == b'x'


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='POSIX FIFO test')
def test_stage_rejects_fifo(tmp_path):
    os.mkfifo(tmp_path / 'pipe')
    with pytest.raises(ValueError, match='nonregular'):
        music._stage_budget(tmp_path, lambda: False)


def test_stage_count_bound(tmp_path):
    for number in range(4097):
        (tmp_path / f'{number:04d}').touch()
    with pytest.raises(ValueError, match='file budget'):
        music._stage_budget(tmp_path, lambda: False)


@pytest.mark.parametrize('point', ['path', 'stat', 'regular', 'directory'])
@pytest.mark.parametrize('live', [False, True])
def test_stage_disappearing_scratch(tmp_path, monkeypatch, point, live):
    stage = tmp_path / 'stage'
    stage.mkdir()
    scratch = stage / 'scratch'
    if point == 'directory':
        scratch.mkdir()
    else:
        scratch.write_bytes(b'abc')
    (stage / 'retained').write_bytes(b'12345')
    real_path = music.local_path
    real_regular = music.regular_file
    real_scan = os.scandir
    if point == 'path':
        def path_check(path, **kwargs):
            if Path(path) == scratch and kwargs.get('must_exist', True):
                scratch.unlink(missing_ok=True)
            return real_path(path, **kwargs)
        monkeypatch.setattr(music, 'local_path', path_check)
    elif point == 'stat':
        def path_check(path, **kwargs):
            result = real_path(path, **kwargs)
            if Path(path) == scratch and kwargs.get('must_exist', True):
                scratch.unlink(missing_ok=True)
            return result
        monkeypatch.setattr(music, 'local_path', path_check)
    elif point == 'regular':
        def regular_check(path):
            if Path(path) == scratch:
                scratch.unlink(missing_ok=True)
            return real_regular(path)
        monkeypatch.setattr(music, 'regular_file', regular_check)
    else:
        def scan(path):
            if Path(path) == scratch:
                scratch.rmdir()
            return real_scan(path)
        monkeypatch.setattr(os, 'scandir', scan)
    if live:
        assert music._stage_budget(stage, lambda: False, maximum=5, live=True) is False
    else:
        with pytest.raises(FileNotFoundError):
            music._stage_budget(stage, lambda: False, maximum=5)
    assert (stage / 'retained').read_bytes() == b'12345'
    assert not scratch.exists()


def test_stage_live_does_not_ignore_permission_error(tmp_path, monkeypatch):
    scratch = tmp_path / 'scratch'
    scratch.touch()
    real = music.local_path
    def deny(path, **kwargs):
        if Path(path) == scratch:
            raise PermissionError('denied')
        return real(path, **kwargs)
    monkeypatch.setattr(music, 'local_path', deny)
    with pytest.raises(PermissionError):
        music._stage_budget(tmp_path, lambda: False, live=True)


def test_stage_live_does_not_ignore_reappeared_path(tmp_path, monkeypatch):
    scratch = tmp_path / 'scratch'
    scratch.touch()
    real = music.local_path
    def replace(path, **kwargs):
        if Path(path) == scratch and kwargs.get('must_exist', True):
            scratch.unlink()
            scratch.write_bytes(b'replacement')
            raise FileNotFoundError(path)
        return real(path, **kwargs)
    monkeypatch.setattr(music, 'local_path', replace)
    with pytest.raises(FileNotFoundError):
        music._stage_budget(tmp_path, lambda: False, live=True)


def test_stage_live_does_not_ignore_missing_root(tmp_path, monkeypatch):
    stage = tmp_path / 'stage'
    stage.mkdir()
    real = os.scandir
    def remove(path):
        if Path(path) == stage:
            stage.rmdir()
        return real(path)
    monkeypatch.setattr(os, 'scandir', remove)
    with pytest.raises(FileNotFoundError):
        music._stage_budget(stage, lambda: False, live=True)


@pytest.mark.parametrize('kind', ['hardlink', 'symlink', 'bytes'])
def test_stage_live_keeps_safety_guards(tmp_path, kind):
    stage = tmp_path / 'stage'
    stage.mkdir()
    original = tmp_path / 'asset'
    original.write_bytes(b'abc')
    scratch = stage / 'scratch'
    if kind == 'hardlink':
        _link(original, scratch)
    elif kind == 'symlink':
        try:
            scratch.symlink_to(original)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f'Symlinks unavailable on this filesystem: {exc}')
    else:
        scratch.write_bytes(b'abc')
    with pytest.raises(ValueError):
        music._stage_budget(stage, lambda: False, maximum=2, live=True)


@pytest.mark.parametrize('live,remove,replace_inode', [
    (True, True, False), (False, True, False),
    (True, False, False), (True, True, True),
])
def test_stage_zero_link_stat_race(tmp_path, monkeypatch, live, remove, replace_inode):
    scratch = tmp_path / 'scratch'
    scratch.write_bytes(b'abc')
    real = music.regular_file
    def unlink_snapshot(path):
        info = real(path)
        values = list(info)
        values[3] = 0  # st_nlink: a stat snapshot taken during unlink.
        if replace_inode:
            values[1] += 1
        if remove:
            scratch.unlink()
        return os.stat_result(values)
    monkeypatch.setattr(music, 'regular_file', unlink_snapshot)
    if live and remove and not replace_inode:
        assert music._stage_budget(tmp_path, lambda: False, live=True) is False
    else:
        with pytest.raises(ValueError, match='linked or replaced'):
            music._stage_budget(tmp_path, lambda: False, live=live)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX open-directory rename fixture')
@pytest.mark.parametrize('live', [False, True])
@pytest.mark.parametrize('payload', [b'', b'pcm'])
def test_stage_root_replaced_after_scandir(tmp_path, monkeypatch, live, payload):
    root = tmp_path / 'stage'
    old = tmp_path / 'old-stage'
    root.mkdir()
    if payload:
        (root / 'scratch.wav').write_bytes(payload)
    real_scan = os.scandir
    def swap(path):
        if Path(path) == root:
            entries = real_scan(path)
            root.rename(old)
            root.mkdir()
            if payload:
                (root / 'scratch.wav').write_bytes(payload)
            return entries
        return real_scan(path)
    monkeypatch.setattr(os, 'scandir', swap)
    with pytest.raises(ValueError, match='staging directory was replaced'):
        music._stage_budget(root, lambda: False, live=live)
    assert root.is_dir() and old.is_dir()
    assert not os.path.samefile(root, old)
