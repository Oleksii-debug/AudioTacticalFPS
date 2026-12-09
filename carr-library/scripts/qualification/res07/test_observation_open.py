"""Bound the observation admission/open gap with real local filesystem objects."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import wave

import pytest
from score_observation import read_bound
from verify_pcm_observation import verify_pcm_observation


@pytest.fixture
def media(tmp_path):
    path = tmp_path / 'голос.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(32000))
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def read(reader, path, digest):
    if reader == 'bytes':
        assert read_bound(path, 1024**2, lambda: False)[0] == digest
    else:
        assert verify_pcm_observation(path, digest, 1000)['frames'] == 16000


@pytest.mark.parametrize('reader', ['bytes', 'pcm'])
def test_ordinary_input_remains_supported(reader, media):
    read(reader, *media)


@pytest.mark.parametrize('reader', ['bytes', 'pcm'])
@pytest.mark.parametrize('replacement', ['fifo', 'symlink', 'directory', 'ordinary'])
def test_admission_open_race_fails_without_hanging(reader, replacement, media):
    if replacement == 'fifo' and not hasattr(os, 'mkfifo'):
        pytest.skip('POSIX FIFO is unavailable on this system.')
    if replacement == 'symlink':
        probe = media[0].with_name('link-probe')
        try:
            probe.symlink_to(media[0])
            probe.unlink()
        except OSError:
            pytest.skip('Creating symbolic links is unavailable on this system.')
    script = r'''
import os, sys
from pathlib import Path
from score_observation import read_bound
from verify_pcm_observation import verify_pcm_observation
reader, replacement, raw, digest = sys.argv[1:]
path = Path(raw)
original = Path.lstat
changed = False

def lstat(candidate, *args, **kwargs):
    global changed
    info = original(candidate, *args, **kwargs)
    if candidate == path and not changed:
        changed = True
        saved = path.with_name('saved.wav')
        path.rename(saved)
        if replacement == 'fifo':
            os.mkfifo(path)
        elif replacement == 'symlink':
            path.symlink_to(saved)
        elif replacement == 'directory':
            path.mkdir()
        else:
            path.write_bytes(saved.read_bytes())
    return info

Path.lstat = lstat
try:
    if reader == 'bytes':
        read_bound(path, 1024**2, lambda: False)
    else:
        verify_pcm_observation(path, digest, 1000)
except (OSError, ValueError):
    assert changed
    print('REJECTED')
else:
    raise SystemExit('Substituted object was accepted')
'''
    root = Path(__file__).resolve().parents[3]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(root / 'src'), str(Path(__file__).parent))))
    result = subprocess.run([sys.executable, '-c', script, reader, replacement,
                             str(media[0]), media[1]], env=env, capture_output=True,
                            text=True, timeout=3)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'REJECTED'
