"""Listening-copy publication must preserve measured bytes at the commit boundary."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import stat
import sys
import wave
import math
import struct
import pytest
from carr_library.audio import jobs, peak_guard

FORMATS = ('flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'ogg', 'aac', 'wma')
RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)

@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('action', ('replace', 'rewrite', 'cancel', 'clean'))
def test_encoded_publication_boundary(tmp_path, monkeypatch, format, rate, action):
    if not sys.platform.startswith('linux'):
        pytest.skip('Linux fault injection at native file flush')
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary or not Path(binary).is_file():
        pytest.skip('Requires installed FFmpeg')
    source = tmp_path / 'master.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<hh', round(4200*math.sin(2*math.pi*220*i/rate)), round(2900*math.sin(2*math.pi*330*i/rate))) for i in range(round(rate*.12))))
    original = sha256(source.read_bytes()).hexdigest()
    output = tmp_path / ('master.' + format)
    real_fsync = os.fsync
    armed = fired = stopped = False
    original_publish = peak_guard.publish_noreplace
    def publish(stage, destination, **kwargs):
        nonlocal armed
        armed = True
        try:
            return original_publish(stage, destination, **kwargs)
        finally:
            armed = False
    def flush(fd):
        nonlocal fired, stopped
        real_fsync(fd)
        if not armed or fired or not stat.S_ISREG(os.fstat(fd).st_mode):
            return
        fired = True
        candidate, = tmp_path.glob('.peak-guard-*/' + output.name)
        if action in ('replace', 'rewrite'):
            info = candidate.stat()
            raw = candidate.read_bytes()
            changed = raw[:-1] + bytes((raw[-1] ^ 1,))
            if action == 'replace':
                replacement = candidate.with_name('replacement')
                replacement.write_bytes(changed)
                os.replace(replacement, candidate)
            else:
                candidate.write_bytes(changed)
            os.utime(candidate, ns=(info.st_atime_ns, info.st_mtime_ns))
        elif action == 'cancel':
            stopped = True
    monkeypatch.setattr(peak_guard, 'publish_noreplace', publish)
    monkeypatch.setattr(jobs.os, 'fsync', flush)
    kwargs = dict(ffmpeg=Path(binary).absolute(), format=format, cancelled=lambda: stopped)
    if action == 'clean':
        report, decision = peak_guard.encode_peak_guard(source, output, **kwargs)
        assert report['sha256'] == sha256(output.read_bytes()).hexdigest()
        assert decision['gain_db'] == 0
    elif action == 'cancel':
        with pytest.raises(jobs.RenderCancelled):
            peak_guard.encode_peak_guard(source, output, **kwargs)
        assert not output.exists()
    else:
        with pytest.raises(RuntimeError, match='changed'):
            peak_guard.encode_peak_guard(source, output, **kwargs)
        assert not output.exists()
    assert fired
    assert sha256(source.read_bytes()).hexdigest() == original
    assert not list(tmp_path.glob('.peak-guard-*'))
