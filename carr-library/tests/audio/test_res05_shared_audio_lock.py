"""One WAV stem owns both music and sound-cue publication, including receipts."""
from pathlib import Path

import pytest
from filelock import FileLock
from carr_library.audio import music
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture(scope='module')
def binary():
    value = resolve_ffmpeg()
    if not value:
        pytest.skip('Installed FFmpeg required')
    return Path(value).resolve()


def cue(path, binary, kind='click', **kw):
    return music.render_sound_cue(path, cue=kind, duration=.05, seed=17, ffmpeg=binary, **kw)


@pytest.mark.parametrize('extension', ['.wav', '.WAV'])
@pytest.mark.parametrize('kind', ['music', 'sound'])
def test_shared_stem_lock_blocks_both_routes(tmp_path, binary, extension, kind):
    target = tmp_path / ('same' + extension)
    with FileLock(tmp_path / 'same.wav.music.lock'):
        with pytest.raises(RuntimeError, match='already rendering'):
            if kind == 'sound':
                cue(target, binary)
            else:
                music.render_music(target, duration=.05, ffmpeg=binary, sample_rate=8000)
        assert not target.exists()
        assert not target.with_suffix('.sfx.json').exists()
        assert not target.with_suffix('.music.json').exists()
    assert cue(target, binary)['manifest'].is_file()


def test_distinct_stems_do_not_block(tmp_path, binary):
    with FileLock(tmp_path / 'first.wav.music.lock'):
        assert cue(tmp_path / 'second.wav', binary)['manifest'].is_file()


def test_cancelled_cue_releases_lock(tmp_path, binary):
    target = tmp_path / 'cancelled.wav'
    with pytest.raises(InterruptedError):
        cue(target, binary, cancelled=lambda: True)
    assert not target.exists()
    assert cue(target, binary)['manifest'].is_file()


@pytest.mark.parametrize('kind', ['music', 'sound'])
@pytest.mark.parametrize('entry', ['nonempty', 'hardlink', 'directory'])
def test_foreign_lock_entry_is_preserved(tmp_path, binary, kind, entry):
    target = tmp_path / 'protected.wav'
    lock = tmp_path / 'protected.wav.music.lock'
    owner = tmp_path / 'owner.txt'
    owner.write_bytes(b'owner data')
    if entry == 'nonempty':
        lock.write_bytes(b'foreign lock material')
    elif entry == 'hardlink':
        try:
            lock.hardlink_to(owner)
        except OSError:
            pytest.skip('Hardlinks unavailable')
    else:
        lock.mkdir()
    before = lock.read_bytes() if lock.is_file() else None
    with pytest.raises((FileExistsError, ValueError)):
        if kind == 'music':
            music.render_music(target, duration=.05, ffmpeg=binary, sample_rate=8000)
        else:
            cue(target, binary)
    assert not target.exists()
    assert owner.read_bytes() == b'owner data'
    assert lock.is_dir() if entry == 'directory' else lock.read_bytes() == before
