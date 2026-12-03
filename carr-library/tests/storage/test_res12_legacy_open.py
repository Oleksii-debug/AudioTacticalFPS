"""Real file-open race coverage for historical recovery (no private inputs)."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library import backup_historical as historical
from carr_library import backup_legacy_state as legacy


def _entry(path, data):
    return dict(filename=path, size_bytes=len(data), sha256=sha256(data).hexdigest())


def _manifest_bytes():
    # Exact legacy v3 state-folder envelope; no live jobs or private data.
    return json.dumps(dict(version=3, kind='carr-library', schema_version=3,
                           schema_fingerprint='0'*64, database={}, assets=[],
                           state=[], generated_audio_included=False)).encode()


def _race_child(root, phase, replacement):
    source = root / 'source'
    source.mkdir()
    name = 'manifest.json' if phase == 'manifest' else 'дані.txt'
    path = source / name
    data = _manifest_bytes() if phase == 'manifest' else b'old bytes'
    path.write_bytes(data)
    real_path_open, real_os_open = Path.open, os.open
    reads = 0
    replaced = False

    def admit(name):
        nonlocal reads, replaced
        if Path(name) != path:
            return
        reads += 1
        if reads != (2 if phase == 'verify' else 1):
            return
        path.rename(path.with_suffix('.original'))
        if replacement == 'fifo':
            os.mkfifo(path)
        elif replacement == 'symlink':
            path.symlink_to(path.with_suffix('.original'))
        elif replacement == 'file':
            path.write_bytes(data)
        else:
            os.link(path.with_suffix('.original'), path)
        replaced = True

    def path_open(self, mode='r', *args, **kwargs):
        if mode == 'rb':
            admit(self)
        return real_path_open(self, mode, *args, **kwargs)

    def descriptor_open(name, flags, *args, **kwargs):
        if not isinstance(name, int):
            admit(name)
        return real_os_open(name, flags, *args, **kwargs)

    Path.open, os.open = path_open, descriptor_open
    try:
        try:
            if phase == 'manifest':
                historical._manifest(path, sha256(data).hexdigest())
            else:
                legacy.verify_state(source, root / 'stage', [_entry(name, data)])
        except (ValueError, OSError):
            assert replaced, 'the controlled replacement was not reached'
            if phase == 'copy':
                assert not (root / 'stage' / name).exists(), 'unadmitted payload created output'
            print('rejected', phase, replacement)
            return
        raise AssertionError('replacement was accepted')
    finally:
        Path.open, os.open = real_path_open, real_os_open


@pytest.mark.skipif(os.name == 'nt', reason='POSIX descriptor-race regression')
@pytest.mark.parametrize('phase', ['copy', 'verify', 'manifest'])
@pytest.mark.parametrize('replacement', ['fifo', 'symlink', 'file', 'hardlink'])
@pytest.mark.usefixtures('source_child_path')
def test_replacement_is_rejected_without_hang(tmp_path, phase, replacement):
    result = subprocess.run([sys.executable, __file__, str(tmp_path), phase, replacement],
                            capture_output=True, text=True, timeout=3)
    assert result.returncode == 0, result.stderr
    assert 'rejected' in result.stdout


@pytest.mark.parametrize('data', [b'', b'x', 'Привіт'.encode(), b'x'*(1024*1024+17)],
                         ids=['empty', 'single-byte', 'ukrainian', 'one-mib-plus-17'])
def test_verified_restore_preserves_bytes(tmp_path, data):
    source = tmp_path / 'source'
    source.mkdir()
    name = 'дані.txt'
    (source / name).write_bytes(data)
    stage = tmp_path / 'stage'
    legacy.verify_state(source, stage, [_entry(name, data)])
    assert (stage / name).read_bytes() == data
    assert (source / name).read_bytes() == data


def test_bad_digest_rejected(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'state.txt').write_bytes(b'wrong')
    with pytest.raises(ValueError, match='checksum'):
        legacy.verify_state(source, None, [_entry('state.txt', b'other')])


def test_existing_target_not_overwritten(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'state.txt').write_bytes(b'new')
    stage = tmp_path / 'stage'
    stage.mkdir()
    (stage / 'state.txt').write_bytes(b'old')
    with pytest.raises(FileExistsError):
        legacy.verify_state(source, stage, [_entry('state.txt', b'new')])
    assert (stage / 'state.txt').read_bytes() == b'old'


def test_manifest_read_is_bounded_by_admitted_size(tmp_path, monkeypatch):
    path = tmp_path / 'manifest.json'
    data = _manifest_bytes()
    path.write_bytes(data)
    real_open = Path.open
    real_fdopen = os.fdopen
    requests = []

    class Reader:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.stream.close()
        def fileno(self):
            return self.stream.fileno()
        def read(self, size):
            requests.append(size)
            return self.stream.read(size)

    monkeypatch.setattr(Path, 'open', lambda p, *a, **k: Reader(real_open(p,*a,**k)))
    monkeypatch.setattr(os, 'fdopen', lambda fd, *a, **k: Reader(real_fdopen(fd,*a,**k)))
    raw, value = historical._manifest(path, sha256(data).hexdigest())
    assert raw == data and value['version'] == 3
    assert requests == [len(data)+1]


def test_manifest_wrong_digest(tmp_path):
    path = tmp_path / 'manifest.json'
    path.write_bytes(_manifest_bytes())
    with pytest.raises(ValueError, match='checksum'):
        historical._manifest(path, '0'*64)


if __name__ == '__main__':
    _race_child(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
