"""Exercise immutable metadata and streaming sidecar reads without private data."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library import library_backup as backup
from carr_library.audio import jobs


@pytest.mark.parametrize('reader', ['optional', 'studio', 'copy'])
@pytest.mark.parametrize('kind', ['fifo', 'regular'])
@pytest.mark.skipif(os.name == 'nt', reason='POSIX race fixture')
def test_library_read_rejects_replaced_admitted_input(tmp_path, reader, kind):
    script = r'''
import os, sys
from pathlib import Path
from carr_library import library_backup as backup
path = Path(sys.argv[1]); reader, kind = sys.argv[2:]
path.write_bytes(b'{"version":1}')
replacement = path.with_name('replacement.json'); replacement.write_bytes(b'{"version":2}')
old_os_open, old_path_open = os.open, Path.open
swapped = False
def swap(p):
    global swapped
    if p == path and not swapped:
        swapped = True
        if kind == 'fifo':
            path.unlink(); os.mkfifo(path)
        else: replacement.replace(path)
def os_open(p, *a, **kw):
    swap(Path(p)); return old_os_open(p, *a, **kw)
def path_open(p, *a, **kw):
    swap(p); return old_path_open(p, *a, **kw)
backup._sidecar_info = lambda root, relative: backup._plain(root / relative)
identity = backup._identity(path.stat())
os.open, Path.open = os_open, path_open
try:
    if reader == 'optional': backup._optional_sidecar(path, 1024)
    elif reader == 'studio': backup._audio_document(path)
    else: backup._copy_sidecar(path.parent, path.name, None, identity, lambda: False)
except (OSError, RuntimeError, ValueError):
    assert swapped; sys.exit(0)
raise AssertionError('Substituted input was accepted')
'''
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if isinstance(p, str)))
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path / 'state.json'), reader, kind],
                            capture_output=True, text=True, timeout=5, env=env)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('reader', ['optional', 'studio'])
def test_library_metadata_reads_only_admitted_size(tmp_path, monkeypatch, reader):
    path = tmp_path / 'state.json'; raw = b'{"ready":true}'; path.write_bytes(raw)
    reads = []
    class Wrapper:
        def __init__(self, stream): self.stream = stream
        def __getattr__(self, name): return getattr(self.stream, name)
        def __enter__(self): return self
        def __exit__(self, *exc): self.stream.close()
        def read(self, size): reads.append(size); return self.stream.read(size)
    old_fdopen, old_path_open = os.fdopen, Path.open
    monkeypatch.setattr(os, 'fdopen', lambda *a, **kw: Wrapper(old_fdopen(*a, **kw)))
    monkeypatch.setattr(Path, 'open', lambda *a, **kw: Wrapper(old_path_open(*a, **kw)))
    if reader == 'optional': assert backup._optional_sidecar(path, 1024**2) == raw
    else: assert backup._audio_document(path) == {'ready': True}
    assert reads == [len(raw) + 1]


def test_library_metadata_missing_and_hard_link_policy(tmp_path):
    path = tmp_path / 'state.json'
    assert backup._optional_sidecar(path, 1024) is None
    path.write_text('{}'); os.link(path, tmp_path / 'alias.json')
    with pytest.raises((ValueError, RuntimeError)): backup._optional_sidecar(path, 1024)
    with pytest.raises(ValueError): backup._audio_document(path)


def test_library_copy_cancelled_before_open_or_destination_creation(tmp_path, monkeypatch):
    source = tmp_path / 'state.json'; source.write_bytes(b'{}')
    target = tmp_path / 'new' / 'state.json'
    identity = backup._identity(source.stat())
    monkeypatch.setattr(backup, '_sidecar_info', lambda root, relative: backup._plain(root / relative))
    with pytest.raises(InterruptedError):
        backup._copy_sidecar(tmp_path, source.name, target, identity, lambda: True)
    assert not target.parent.exists()


def test_library_copy_retains_hash_for_approved_internal_alias(tmp_path, monkeypatch):
    source = tmp_path / 'source.json'; raw = b'synthetic' * (2**18); source.write_bytes(raw)
    os.link(source, tmp_path / 'approved-internal-alias.json')
    target = tmp_path / 'restored' / source.name
    identity = backup._identity(source.stat())
    # The complete graph validator owns the hard-link allowlist. Here we test
    # the streaming copy of an already admitted internal alias, not admission.
    monkeypatch.setattr(backup, '_sidecar_info', lambda root, relative: backup._plain(root / relative))
    result = backup._copy_sidecar(tmp_path, source.name, target, identity, lambda: False)
    assert result == {'path': source.name, 'size_bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
    assert target.read_bytes() == raw and target.stat().st_ino != source.stat().st_ino
    with pytest.raises(FileExistsError):
        backup._copy_sidecar(tmp_path, source.name, target, identity, lambda: False)
    assert target.read_bytes() == raw
