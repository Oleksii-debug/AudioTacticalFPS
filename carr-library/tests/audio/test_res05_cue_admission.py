"""The sound cue receipt must bind the admitted executable and honor admission failures."""
import hashlib
import os
import shutil
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.audio import music


def worker_output(output):
    with wave.open(str(output), 'wb') as stream:
        stream.setparams((1, 2, 24000, 240, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 240)


@pytest.mark.parametrize('change', ['same_size_bytes', 'replace_same_bytes', 'replace_changed_bytes'])
def test_reject_changed_executable(tmp_path, monkeypatch, change):
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'old-worker')
    initial = binary.stat()
    target = tmp_path / 'звук.wav'

    def fake_run(command, *, output, **kwargs):
        worker_output(output)
        if change == 'same_size_bytes':
            binary.write_bytes(b'new-worker')
            os.utime(binary, ns=(initial.st_atime_ns, initial.st_mtime_ns))
        else:
            replacement = binary.with_suffix('.tmp')
            replacement.write_bytes(b'old-worker' if change == 'replace_same_bytes' else b'new-worker')
            os.replace(replacement, binary)

    monkeypatch.setattr(music, '_run', fake_run)
    with pytest.raises((RuntimeError, ValueError), match='changed|Changed'):
        music.render_sound_cue(target, cue='click', duration=.01, seed=4, ffmpeg=binary)
    assert not target.exists()
    assert not target.with_suffix('.sfx.json').exists()
    assert not list(tmp_path.glob('.carr-sound-cue-*'))


def test_insufficient_space_refuses_before_worker(tmp_path, monkeypatch):
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'worker')
    calls = []
    def fake_run(command, *, output, **kwargs):
        calls.append(command)
        worker_output(output)
    monkeypatch.setattr(music, '_run', fake_run)
    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=523))
        with pytest.raises(OSError, match='free disk'):
            music.render_sound_cue(tmp_path / 'cue.wav', cue='click', duration=.01, seed=0, ffmpeg=binary)
    assert not calls
    assert sorted(p.name for p in tmp_path.iterdir()) == ['ffmpeg.exe']


def test_space_loss_after_preflight_refuses_worker_under_lock(tmp_path, monkeypatch):
    from filelock import FileLock
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'worker')
    calls = []
    spaces = iter((524, 523))
    monkeypatch.setattr(music, '_run', lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=next(spaces)))
    target = tmp_path / 'cue.wav'
    with pytest.raises(OSError, match='free disk'):
        music.render_sound_cue(target, cue='click', duration=.01, seed=0, ffmpeg=binary)
    assert not calls
    assert not target.exists()
    assert not target.with_suffix('.sfx.json').exists()
    lock = tmp_path / 'cue.wav.music.lock'
    assert lock.read_bytes() == b''
    # The durable empty lock is reusable, not a held lock or failed output.
    with FileLock(lock, timeout=0):
        pass


def test_lower_bound_is_not_a_reservation(tmp_path, monkeypatch):
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'worker')
    def fake_run(command, *, output, **kwargs):
        worker_output(output)
    monkeypatch.setattr(music, '_run', fake_run)
    with monkeypatch.context() as m:
        m.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=524))
        result = music.render_sound_cue(tmp_path / 'cue.wav', cue='click', duration=.01, seed=0, ffmpeg=binary)
    assert result['provenance']['ffmpeg_sha256'] == hashlib.sha256(binary.read_bytes()).hexdigest()
    assert result['manifest'].is_file()


def test_cancelled_before_worker_dispatch(tmp_path, monkeypatch):
    binary = tmp_path / 'ffmpeg.exe'
    binary.write_bytes(b'worker')
    calls = []
    def fake_run(command, *, output, **kwargs):
        calls.append(command)
        worker_output(output)
    monkeypatch.setattr(music, '_run', fake_run)
    with pytest.raises(InterruptedError):
        music.render_sound_cue(tmp_path / 'cue.wav', cue='click', duration=.01, seed=0, ffmpeg=binary,
                               cancelled=lambda: True)
    assert not calls
    assert sorted(p.name for p in tmp_path.iterdir()) == ['ffmpeg.exe']


@pytest.mark.parametrize('cue', ['door', 'noise', 'click', 'chime'])
def test_native_seed_contract(tmp_path, cue):
    executable = shutil.which('ffmpeg')
    if executable is None:
        pytest.skip('Installed FFmpeg required')
    binary = Path(executable).resolve()
    hashes = []
    for number, seed in enumerate((0, 0, 42)):
        result = music.render_sound_cue(tmp_path / f'звук-{number}.wav', cue=cue, duration=.137,
                                        seed=seed, ffmpeg=binary)
        with wave.open(str(result['path']), 'rb') as stream:
            assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1, 2, 24000, 3288)
            pcm = stream.readframes(3288)
        hashes.append(hashlib.sha256(pcm).hexdigest())
        assert result['provenance']['sha256'] == hashlib.sha256(result['path'].read_bytes()).hexdigest()
        assert result['provenance']['ffmpeg_sha256'] == hashlib.sha256(binary.read_bytes()).hexdigest()
    assert hashes[0] == hashes[1]
    if cue in ('noise', 'door'):
        assert hashes[0] != hashes[2]
    else:
        assert hashes[0] == hashes[2]  # analytic cues intentionally do not use randomness
