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
