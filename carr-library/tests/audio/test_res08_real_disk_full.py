"""Opt-in Linux ENOSPC probe; never fill an ordinary or shared filesystem.

Run inside a fresh private mount namespace with an empty <=16 MiB tmpfs:
  RES08_ENOSPC_TMPFS=/path/to/private/tmpfs python -m pytest -q <this file>
The raw CLI and product-owned runner are deliberately separate evidence.
"""
import hashlib
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import wave

import pytest


FORMATS = [('wav', 'pcm_s16le'), ('flac', 'flac'), ('mp3', 'libmp3lame'),
           ('opus', 'libopus'), ('m4a', 'aac')]


@pytest.fixture
def disk(tmp_path):
    value = os.environ.get('RES08_ENOSPC_TMPFS')
    if not value:
        pytest.skip('Requires an explicitly supplied private Linux tmpfs')
    root = Path(value).resolve(strict=True)
    # Reject ordinary directories, shared /dev/shm, and unexpectedly large mounts.
    if root == Path('/dev/shm') or not os.path.ismount(root) or ' ' in str(root):
        pytest.fail('Use a dedicated empty tmpfs mount, not a shared directory')
    mounts = Path('/proc/self/mountinfo').read_text().splitlines()
    if not any(line.split(' - ')[0].split()[4] == str(root)
               and line.split(' - ')[1].split()[0] == 'tmpfs' for line in mounts):
        pytest.fail('Test destination must be a dedicated tmpfs')
    usage = shutil.disk_usage(root)
    if not 8 * 1024**2 <= usage.total <= 16 * 1024**2 or any(root.iterdir()):
        pytest.fail('Mount must be empty and between 8 and 16 MiB')
    if tmp_path.stat().st_dev == root.stat().st_dev:
        pytest.fail('Synthetic originals must be on a different filesystem')
    with tempfile.TemporaryDirectory(prefix='res08-', dir=root) as name:
        yield Path(name)


def wav(path, frames):
    data = random.Random(238).randbytes(frames * 4)
    with wave.open(str(path), 'wb') as out:
        out.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
        out.writeframes(data)
    return data


def fingerprint(path):
    return path.stat().st_ino, hashlib.sha256(path.read_bytes()).hexdigest()


def command(ffmpeg, source, target, codec):
    args = [str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n',
            '-i', str(source), '-map', '0:a:0', '-c:a', codec, '-threads', '1']
    if codec in ('libmp3lame', 'libopus', 'aac'):
        args += ['-b:a', '192k']
    return args + [str(target)]


def fill(path):
    # Allocate actual pages, leaving 64 KiB for the encoder's partial output.
    remaining = shutil.disk_usage(path.parent).free - 65536
    assert remaining > 0
    with path.open('xb') as out:
        while remaining:
            count = min(remaining, 1024**2)
            out.write(b'\0' * count)
            remaining -= count
        out.flush()
        os.fsync(out.fileno())
    assert shutil.disk_usage(path.parent).free <= 65536


def cli(args):
    return subprocess.run(args, capture_output=True, timeout=30, check=False,
                          env=dict(os.environ, LC_ALL='C'))


def reopen(ffmpeg, path, expected, codec):
    result = cli([str(ffmpeg), '-nostdin', '-v', 'error', '-i', str(path),
                  '-map', '0:a:0', '-f', 's16le', '-c:a', 'pcm_s16le', 'pipe:1'])
    assert result.returncode == 0, result.stderr
    if codec in ('pcm_s16le', 'flac'):
        assert result.stdout == expected
    else:
        # AAC can expose codec padding beyond the presentation duration.
        assert len(result.stdout) % 4 == 0
        assert abs(len(result.stdout) - len(expected)) <= (1024 * 4 if codec == 'aac' else 0)


@pytest.mark.parametrize('extension,codec', FORMATS)
def test_native_cli_enospc_then_reopen(extension, codec, disk, tmp_path):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg is unavailable')
    source = tmp_path / 'Оригінал Ω.wav'
    expected = wav(source, 480000)
    original = fingerprint(source)
    short = tmp_path / 'Перший.wav'
    first_pcm = wav(short, 12000)
    first = disk / ('Перший.' + extension)
    stage = disk / ('Другий.' + extension)
    assert cli(command(ffmpeg, short, first, codec)).returncode == 0
    reopen(ffmpeg, first, first_pcm, codec)
    accepted = fingerprint(first)
    filler = disk / 'owned-filler'
    fill(filler)
    failed = cli(command(ffmpeg, source, stage, codec))
    assert failed.returncode != 0, 'Physical ENOSPC must not be reported as success'
    assert b'No space left on device' in failed.stderr, failed.stderr
    assert stage.is_file() and 0 < stage.stat().st_size <= 65536
    assert fingerprint(first) == accepted and fingerprint(source) == original
    stage.unlink()
    filler.unlink()
    assert cli(command(ffmpeg, source, stage, codec)).returncode == 0
    reopen(ffmpeg, stage, expected, codec)
    assert fingerprint(first) == accepted and fingerprint(source) == original


def test_product_runner_rejects_enospc_and_retries(disk, tmp_path):
    process = pytest.importorskip('carr_library.audio.capture_process')
    from carr_library.audio.capture_types import AudioBudget, AudioError, AudioCleanupPending
    from carr_library.audio.runtime import resolve_ffmpeg
    ffmpeg = resolve_ffmpeg()
    source = tmp_path / 'Оригінал Ω.wav'
    expected = wav(source, 480000)
    original = fingerprint(source)
    stage = disk / 'stage.wav'
    filler = disk / 'owned-filler'
    fill(filler)
    budget = AudioBudget(timeout=30, max_output_bytes=4 * 1024**2, reserve_disk_bytes=0)
    with pytest.raises(AudioError) as failure:
        process.run_process(command(ffmpeg, source, stage, 'pcm_s16le'),
                            budget=budget, watch=(stage,), owned_tree=True)
    assert not isinstance(failure.value, AudioCleanupPending)
    assert stage.is_file() and 0 < stage.stat().st_size <= 65536
    assert fingerprint(source) == original
    stage.unlink()
    filler.unlink()
    result = process.run_process(command(ffmpeg, source, stage, 'pcm_s16le'),
                                 budget=budget, watch=(stage,), owned_tree=True)
    assert result.returncode == 0
    reopen(ffmpeg, stage, expected, 'pcm_s16le')
    assert fingerprint(source) == original


@pytest.mark.parametrize('extension,codec', FORMATS)
def test_native_verification_decode_enospc(extension, codec, disk, tmp_path):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('Local FFmpeg is unavailable')
    source = tmp_path / 'Оригінал Ω.wav'
    expected = wav(source, 480000)
    original = fingerprint(source)
    encoded = disk / ('Encoded.' + extension)
    verification = disk / 'verification.wav'
    assert cli(command(ffmpeg, source, encoded, codec)).returncode == 0
    accepted = fingerprint(encoded)
    filler = disk / 'owned-filler'
    fill(filler)
    decode = command(ffmpeg, encoded, verification, 'pcm_s16le')
    failed = cli(decode)
    assert failed.returncode != 0 and b'No space left on device' in failed.stderr, failed.stderr
    assert verification.is_file() and 0 < verification.stat().st_size <= 65536
    assert fingerprint(encoded) == accepted and fingerprint(source) == original
    verification.unlink()
    filler.unlink()
    assert cli(decode).returncode == 0
    reopen(ffmpeg, encoded, expected, codec)
    # The actual verification WAV must equal the decoded stream, not just its header.
    raw = cli([str(ffmpeg), '-nostdin', '-v', 'error', '-i', str(encoded),
               '-map', '0:a:0', '-f', 's16le', '-c:a', 'pcm_s16le', 'pipe:1'])
    assert raw.returncode == 0
    with wave.open(str(verification), 'rb') as pcm:
        assert (pcm.getnchannels(), pcm.getframerate(), pcm.getsampwidth()) == (2, 48000, 2)
        assert pcm.readframes(pcm.getnframes()) == raw.stdout
    assert fingerprint(encoded) == accepted and fingerprint(source) == original
