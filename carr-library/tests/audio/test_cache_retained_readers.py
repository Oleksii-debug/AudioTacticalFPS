"""A cache lookup must retain every admitted component until it can return.

Windows exercises the real deny-write handles. On POSIX, the mutation cases
expose actual inode change time through the native-query seam while ordinary
identity timestamps deliberately model Windows creation time. The writer is a
real isolated process, so dropping a reader between two checks is observable.
"""
import errno
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import wave

import pytest

from carr_library import native_file_metadata
from carr_library.audio import jobs


KEY = 'b' * 64
WRITER = '''
import json, os, pathlib, sys
path = pathlib.Path(sys.argv[1])
before = path.stat()
try:
    with path.open('r+b') as stream:
        stream.seek(-1, 2)
        value = stream.read(1)
        stream.seek(-1, 2)
        stream.write(bytes([value[0] ^ 1]))
        stream.flush()
        os.fsync(stream.fileno())
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
except PermissionError as exc:
    print(json.dumps({'outcome': 'blocked', 'errno': exc.errno,
                      'winerror': getattr(exc, 'winerror', None)}))
else:
    print(json.dumps({'outcome': 'written'}))
'''


def write_from_child(path):
    result = subprocess.run([sys.executable, '-I', '-B', '-c', WRITER, str(path)],
                            capture_output=True, text=True, timeout=15, check=True)
    assert not result.stderr, result.stderr
    return json.loads(result.stdout)


def make_cache(tmp_path):
    stopped = [False]
    cache = jobs.ChunkCache(tmp_path / 'cache', cancelled=lambda: stopped[0])
    audio = cache.root / (KEY + '.wav')
    with wave.open(str(audio), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 32)
    paths = {'audio': audio, 'receipt': cache.root / (KEY + '.json'),
             'midi': cache.root / (KEY + '.mid'),
             'music': cache.root / (KEY + '.music.json')}
    paths['midi'].write_bytes(b'MThd')
    paths['music'].write_bytes(b'{"cue":1}')

    def fingerprint(path):
        data = path.read_bytes()
        return {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

    info = dict(schema_version=1, key=KEY, frames=32, sample_rate=8000,
                channels=1, **fingerprint(audio))
    info['companions'] = [dict(name=paths[k].name, **fingerprint(paths[k]))
                          for k in ('midi', 'music')]
    paths['receipt'].write_text(json.dumps(info), encoding='utf-8')
    return cache, paths, info, stopped


@pytest.mark.parametrize('component', ['receipt', 'audio', 'midi', 'music'])
def test_late_child_writer_never_changes_an_admitted_snapshot(tmp_path, monkeypatch, component):
    cache, paths, info, _ = make_cache(tmp_path)
    original = {key: path.read_bytes() for key, path in paths.items()}
    attempts = []
    real_hash = jobs.sha256_file

    def hash_then_write(path, **kwargs):
        digest = real_hash(path, **kwargs)
        if Path(path) == paths['music']:
            attempts.append(write_from_child(paths[component]))
        return digest

    with monkeypatch.context() as patch:
        if os.name != 'nt':
            # POSIX's normal ctime already notices the write. Model the Windows
            # path-stat limitation without replacing the real reader or writer.
            patch.setattr(jobs, 'identity_timestamp_ns', lambda info: 0)
            patch.setattr(native_file_metadata, 'stream_change_time',
                          lambda stream: os.fstat(stream.fileno()).st_ctime_ns)
        patch.setattr(jobs, 'sha256_file', hash_then_write)
        if os.name == 'nt':
            assert cache.get(KEY) == (paths['audio'], info)
            assert len(attempts) == 1
            assert attempts[0]['outcome'] == 'blocked'
            assert attempts[0]['errno'] == errno.EACCES
            # The real child caught PermissionError; CRT open may omit winerror.
            assert attempts[0]['winerror'] in (None, 32)
            assert {key: path.read_bytes() for key, path in paths.items()} == original
        else:
            with pytest.raises(RuntimeError, match='changed'):
                cache.get(KEY)
            assert attempts == [{'outcome': 'written'}]
            assert paths[component].read_bytes() != original[component]

    assert not (cache.root / 'quarantine').exists()
    # All handles must close on both successful Windows admission and detected
    # POSIX mutation. A stopped/rejected lookup may not leave its files locked.
    assert write_from_child(paths[component]) == {'outcome': 'written'}
    for key, path in paths.items():
        path.write_bytes(original[key])
    assert cache.get(KEY) == (paths['audio'], info)


def test_cancelled_lookup_releases_readers_and_preserves_every_component(tmp_path, monkeypatch):
    cache, paths, info, stopped = make_cache(tmp_path)
    original = {key: path.read_bytes() for key, path in paths.items()}
    real_hash = jobs.sha256_file

    def cancel_after_hash(path, **kwargs):
        digest = real_hash(path, **kwargs)
        if Path(path) == paths['music']:
            stopped[0] = True
        return digest

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'sha256_file', cancel_after_hash)
        with pytest.raises(jobs.RenderCancelled):
            cache.get(KEY)
    assert {key: path.read_bytes() for key, path in paths.items()} == original
    assert not (cache.root / 'quarantine').exists()
    stopped[0] = False
    for key, path in paths.items():
        assert write_from_child(path) == {'outcome': 'written'}
        path.write_bytes(original[key])
    assert cache.get(KEY) == (paths['audio'], info)


def test_invalid_receipt_is_quarantined_only_after_held_readers_close(tmp_path):
    cache, paths, info, _ = make_cache(tmp_path)
    info['schema_version'] = 2
    paths['receipt'].write_text(json.dumps(info), encoding='utf-8')
    original = sorted(path.read_bytes() for path in paths.values())
    assert cache.get(KEY) is None
    assert not any(path.exists() for path in paths.values())
    retained = list((cache.root / 'quarantine').iterdir())
    assert len(retained) == 4
    assert sorted(path.read_bytes() for path in retained) == original
    for path in retained:
        assert write_from_child(path) == {'outcome': 'written'}
