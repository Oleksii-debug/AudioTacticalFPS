"""Native cue admission must not truncate a file introduced after preflight."""
import os
from pathlib import Path

import pytest
from filelock import FileLock, Timeout
from carr_library.audio import music


def invoke(kind, target):
    if kind == 'music':
        return music.render_music(target, duration=.05, ffmpeg='unused')
    return music.render_sound_cue(target, cue='click', duration=.05, seed=0, ffmpeg='unused')


@pytest.fixture
def renderer(monkeypatch):
    calls = []

    def called(target, **kwargs):
        calls.append(target)
        return target

    monkeypatch.setattr(music, '_render_music', called)
    monkeypatch.setattr(music, '_render_sound_cue_bound', called)
    return calls


@pytest.mark.parametrize('kind', ('music', 'sound'))
@pytest.mark.parametrize('extension', ('.wav', '.WAV'))
@pytest.mark.parametrize('initial', ('missing', 'empty'))
@pytest.mark.parametrize('replacement', ('nonempty', 'hardlink'))
def test_replacement_after_preflight_does_not_destroy_payload(tmp_path, monkeypatch, renderer,
                                                               kind, extension, initial, replacement):
    target = tmp_path / ('cue' + extension)
    lock = tmp_path / 'cue.wav.music.lock'
    owner = tmp_path / 'owner.txt'
    payload = b'owner material must survive admission'
    owner.write_bytes(payload)
    if initial == 'empty':
        lock.touch()
    if replacement == 'hardlink':
        probe = tmp_path / 'hardlink-probe'
        try:
            probe.hardlink_to(owner)
        except (OSError, NotImplementedError):
            pytest.skip('Hardlinks unavailable on this filesystem')
        probe.unlink()
    original = music.regular_file
    changed = False

    def insert_after_check(path, *args, **kwargs):
        nonlocal changed
        if Path(path) != lock or changed:
            return original(path, *args, **kwargs)
        changed = True
        try:
            return original(path, *args, **kwargs)
        finally:
            lock.unlink(missing_ok=True)
            if replacement == 'nonempty':
                lock.write_bytes(payload)
            else:
                lock.hardlink_to(owner)

    monkeypatch.setattr(music, 'regular_file', insert_after_check)
    failure = None
    try:
        invoke(kind, target)
    except (OSError, ValueError, RuntimeError) as exc:
        failure = exc
    assert changed
    assert owner.read_bytes() == payload
    assert lock.read_bytes() == payload
    assert failure is not None
    assert renderer == []
    assert not target.exists()


@pytest.mark.parametrize('kind', ('music', 'sound'))
@pytest.mark.parametrize('extension', ('.wav', '.WAV'))
def test_native_lock_interoperates_with_existing_filelock(tmp_path, monkeypatch, renderer, kind, extension):
    target = tmp_path / ('cue' + extension)
    lock = tmp_path / 'cue.wav.music.lock'
    with FileLock(lock):
        with pytest.raises(RuntimeError, match='already rendering'):
            invoke(kind, target)
    assert not renderer
    assert invoke(kind, target) == target
    assert renderer == [target]
    # The existing empty coordination file must remain reusable.
    assert not lock.exists() or lock.read_bytes() == b''
    assert invoke(kind, target) == target


@pytest.mark.parametrize('kind', ('music', 'sound'))
def test_failed_body_releases_lock_without_removing_replacement(tmp_path, monkeypatch, renderer, kind):
    target = tmp_path / 'cue.wav'
    lock = tmp_path / 'cue.wav.music.lock'
    payload = b'new unrelated file'

    replacement_blocked = False
    original = []

    def fail(*args, **kwargs):
        nonlocal replacement_blocked
        original.append(lock.stat())
        try:
            lock.unlink()
        except PermissionError:
            # Verify actual host protection and release, rather than skipping.
            replacement_blocked = True
        else:
            lock.write_bytes(payload)
        raise InterruptedError('cancelled')

    renderer_name = '_render_music' if kind == 'music' else '_render_sound_cue_bound'
    monkeypatch.setattr(music, renderer_name, fail)
    with pytest.raises(InterruptedError, match='cancelled'):
        invoke(kind, target)
    assert not target.exists()
    assert len(original) == 1
    if replacement_blocked:
        assert os.path.samestat(original[0], lock.stat())
        assert lock.read_bytes() == b''
        monkeypatch.setattr(music, renderer_name, lambda target, **kw: target)
        assert invoke(kind, target) == target
        assert lock.read_bytes() == b''
    else:
        assert lock.read_bytes() == payload
        with pytest.raises((OSError, ValueError, RuntimeError)):
            invoke(kind, target)
        assert lock.read_bytes() == payload
