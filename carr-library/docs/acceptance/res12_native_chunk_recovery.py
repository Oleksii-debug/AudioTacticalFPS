"""Exercise the composed #252/#339 cache with an actual abruptly exited child."""
import errno
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import wave

import pytest
from carr_library.audio import jobs

KEY = 'c' * 64
CHILD = r'''
import os, sys
from pathlib import Path
from carr_library.audio import jobs
root, source, marker = map(Path, sys.argv[1:4])
point = sys.argv[4]
key = 'c' * 64
atomic, publish, replace = jobs.atomic_json, jobs.publish_new, jobs.replace_json_file

def atomic_hook(path, value):
    if point == 'before_receipt':
        os._exit(73)
    atomic(path, value)
    if point == 'after_receipt':
        os._exit(73)

def publish_hook(src, dst, **kwargs):
    publish(src, dst, **kwargs)
    if point == 'first_companion' and dst.suffix == '.mid':
        os._exit(73)

def replace_hook(src, dst):
    replace(src, dst)
    if point == 'after_rename':
        os._exit(73)

jobs.atomic_json, jobs.publish_new, jobs.replace_json_file = atomic_hook, publish_hook, replace_hook
with jobs.project_lock(root):
    cache = jobs.ChunkCache(root)
    if cache.get(key) is None:
        with marker.open('ab') as stream:
            stream.write(b'compute\n'); stream.flush(); os.fsync(stream.fileno())
        cache.seal(key, source, companions=('.mid', '.music.json'))
raise AssertionError('Expected injected exit')
'''


def make_inputs(tmp_path):
    source = tmp_path / 'синтез.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 64)
    source.with_suffix('.mid').write_bytes(b'MThd')
    source.with_suffix('.music.json').write_bytes(b'{"synthetic":true}')
    return source


def hashes(paths):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


@pytest.mark.skipif(not sys.platform.startswith('linux'), reason='native Linux recovery proof')
@pytest.mark.parametrize('point,committed,orphan_count', [
    ('first_companion', False, 1), ('before_receipt', False, 3),
    ('after_rename', True, 0), ('after_receipt', True, 0),
])
def test_abrupt_exit_reopens_and_recovers(tmp_path, point, committed, orphan_count):
    root, marker = tmp_path / 'кеш', tmp_path / 'count.txt'
    source = make_inputs(tmp_path)
    inputs = [source, source.with_suffix('.mid'), source.with_suffix('.music.json')]
    before = hashes(inputs)
    env = os.environ.copy()
    env['PYTHONPATH'] = str(Path(jobs.__file__).resolve().parents[2]) + os.pathsep + env.get('PYTHONPATH', '')
    result = subprocess.run([sys.executable, '-c', CHILD, str(root), str(source), str(marker), point],
                            env=env, capture_output=True, timeout=10)
    assert result.returncode == 73, result.stderr.decode(errors='replace')
    assert marker.read_bytes() == b'compute\n'
    # The dead child held a real native lock; no synthetic lock bypass.
    with jobs.project_lock(root):
        cache = jobs.ChunkCache(root)
        hit = cache.get(KEY)
        assert (hit is not None) == committed
        if not committed:
            quarantined = list((root / 'quarantine').iterdir())
            assert len(quarantined) == orphan_count
            with marker.open('ab') as stream:
                stream.write(b'compute\n')
            hit = cache.seal(KEY, source, companions=('.mid', '.music.json'))
        target, receipt = hit
        assert receipt['sha256'] == before[source.name]
        for suffix, companion in zip(('.mid', '.music.json'), receipt['companions']):
            assert companion['sha256'] == before[source.with_suffix(suffix).name]
        assert hashes(inputs) == before
        retained = [target, root / (KEY + '.json'), root / (KEY + '.mid'), root / (KEY + '.music.json')]
        identities = [jobs.file_identity(p.stat()) for p in retained]
        assert cache.get(KEY) == hit
        assert [jobs.file_identity(p.stat()) for p in retained] == identities
    assert marker.read_bytes() == b'compute\n' * (1 if committed else 2)


@pytest.mark.parametrize('published', [False, True])
def test_enospc_at_receipt_boundary(tmp_path, monkeypatch, published):
    source = make_inputs(tmp_path)
    root = tmp_path / 'cache'
    with jobs.project_lock(root):
        cache = jobs.ChunkCache(root)
        atomic = jobs.atomic_json

        def fail(path, value):
            if published:
                atomic(path, value)
            raise OSError(errno.ENOSPC, 'injected at receipt boundary')

        monkeypatch.setattr(jobs, 'atomic_json', fail)
        with pytest.raises(OSError) as exc:
            cache.seal(KEY, source, companions=('.mid', '.music.json'))
        assert exc.value.errno == errno.ENOSPC
        monkeypatch.setattr(jobs, 'atomic_json', atomic)
        hit = cache.get(KEY)
        assert (hit is not None) == published
        if hit is None:
            hit = cache.seal(KEY, source, companions=('.mid', '.music.json'))
        assert cache.get(KEY) == hit
