"""Source-bound admission tests; no private audio or inference required."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library.audio import backup, jobs


@pytest.mark.parametrize('reader', ['json', 'payload', 'snapshot'])
@pytest.mark.parametrize('kind', ['fifo', 'symlink'])
@pytest.mark.skipif(os.name == 'nt', reason='POSIX FIFO/symlink race')
def test_substituted_special_file_cannot_block(tmp_path, reader, kind):
    # Subprocess timeout bounds a genuine blocking open, not a mocked read.
    script = r'''
import os, sys
from pathlib import Path
from carr_library.audio import jobs, backup
path = Path(sys.argv[1]); reader, kind = sys.argv[2:]
path.write_bytes(b'{"ok":true}')
other = path.with_name('other.json'); other.write_bytes(b'{"ok":false}')
def swap():
    path.unlink()
    if kind == 'fifo': os.mkfifo(path)
    else: path.symlink_to(other)
if reader == 'snapshot':
    original = backup._safe
    def admit(p, **kw):
        info = original(p, **kw)
        if p == path and not swapped[0]:
            swapped[0] = True; swap()
        return info
    swapped = [False]; backup._safe = admit
else:
    original = jobs.regular_file
    def admit(p):
        info = original(p)
        if p == path and not swapped[0]:
            swapped[0] = True; swap()
        return info
    swapped = [False]; jobs.regular_file = admit
try:
    if reader == 'json': jobs.read_json_bytes(path)
    elif reader == 'snapshot': backup._read_json(path)
    else:
        with jobs.verified_reader(path) as stream: stream.read()
except (OSError, RuntimeError, ValueError):
    assert swapped[0]; sys.exit(0)
raise AssertionError('Substituted special file was accepted')
'''
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if isinstance(p, str)))
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path / 'state.json'), reader, kind],
                            capture_output=True, text=True, timeout=5, env=env)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('reader', ['json', 'snapshot'])
def test_reads_only_admitted_bytes_plus_one(tmp_path, monkeypatch, reader):
    path = tmp_path / 'state.json'; raw = b'{"ready":true}'; path.write_bytes(raw)
    calls = []
    class Wrapper:
        def __init__(self, stream): self.stream = stream
        def __getattr__(self, name): return getattr(self.stream, name)
        def read(self, size):
            calls.append(size); return self.stream.read(size)
    if reader == 'json':
        original = jobs._open_json_file
        @contextmanager
        def observe(p):
            with original(p) as stream: yield Wrapper(stream)
        monkeypatch.setattr(jobs, '_open_json_file', observe)
        assert jobs.read_json_bytes(path, limit=1024 * 1024) == raw
    else:
        # Observe the actual file open on both old and new implementations.
        original = Path.open
        @contextmanager
        def observe(p, *a, **kw):
            with original(p, *a, **kw) as stream: yield Wrapper(stream)
        monkeypatch.setattr(Path, 'open', observe)
        original_payload = jobs._open_payload_file
        @contextmanager
        def observe_payload(p):
            with original_payload(p) as stream:
                # Old shared reader uses Path.open and may already be wrapped.
                yield stream if isinstance(stream, Wrapper) else Wrapper(stream)
        monkeypatch.setattr(jobs, '_open_payload_file', observe_payload)
        assert backup._read_json(path, budget=1024 * 1024) == {'ready': True}
    if reader == 'json':
        assert calls == [len(raw) + 1]
    else:
        # Immutable metadata reads retain the same exact byte cap while
        # providing a Stop boundary before the one-byte EOF probe.
        assert calls == [len(raw), 1]
        assert sum(calls) == len(raw) + 1


def test_metadata_rejects_regular_file_replacement(tmp_path, monkeypatch):
    path = tmp_path / 'state.json'; path.write_bytes(b'{"version":1}')
    other = tmp_path / 'other.json'; other.write_bytes(b'{"version":2}')
    original = backup._safe
    swapped = False
    def admit(p, **kw):
        nonlocal swapped
        info = original(p, **kw)
        if not swapped:
            swapped = True; other.replace(path)
        return info
    monkeypatch.setattr(backup, '_safe', admit)
    with pytest.raises((ValueError, RuntimeError)):
        backup._read_json(path)
    assert swapped


def test_metadata_expected_identity_cannot_be_replaced(tmp_path):
    path = tmp_path / 'state.json'; path.write_bytes(b'{"version":1}')
    identity = jobs.file_identity(path.stat())
    other = tmp_path / 'other.json'; other.write_bytes(b'{"version":2}'); other.replace(path)
    with pytest.raises((ValueError, RuntimeError)):
        backup._read_json(path, expected_identity=identity)


def test_mutable_json_allows_atomic_replacement_retry(tmp_path, monkeypatch):
    path = tmp_path / 'state.json'; path.write_bytes(b'{"version":1}')
    other = tmp_path / 'other.json'; other.write_bytes(b'{"version":2}')
    original = jobs._open_json_file; swapped = False
    def open_replacement(p):
        nonlocal swapped
        if not swapped:
            swapped = True; other.replace(p)
        return original(p)
    monkeypatch.setattr(jobs, '_open_json_file', open_replacement)
    assert jobs.read_json_bytes(path) == b'{"version":2}'


@pytest.mark.parametrize('reader', ['json', 'snapshot'])
def test_exact_byte_budget(tmp_path, reader):
    path = tmp_path / 'state.json'; raw = b'{"ready":true}'; path.write_bytes(raw)
    if reader == 'json':
        assert jobs.read_json_bytes(path, limit=len(raw)) == raw
        with pytest.raises(ValueError): jobs.read_json_bytes(path, limit=len(raw)-1)
    else:
        assert backup._read_json(path, budget=len(raw)) == {'ready': True}
        with pytest.raises(ValueError): backup._read_json(path, budget=len(raw)-1)


def test_metadata_rejects_hard_link(tmp_path):
    path = tmp_path / 'state.json'; path.write_bytes(b'{}')
    os.link(path, tmp_path / 'alias.json')
    with pytest.raises(ValueError): backup._read_json(path)


def test_backup_manifest_and_project_remain_bound(tmp_path, monkeypatch):
    import json, zipfile, hashlib
    project = tmp_path / 'project.json'; target = tmp_path / 'backup.zip'
    first = {'project_id': 'a' * 32, 'source_reference': None}
    second = {'project_id': 'b' * 32, 'source_reference': None}
    project.write_text(json.dumps(first))
    # Control only the project schema and inventory; real ZIP and reads.
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    def swap(source, root, **kw):
        if project.read_text() == json.dumps(first):
            replacement = tmp_path / 'replacement.json'
            replacement.write_text(json.dumps(second)); replacement.replace(project)
        return {'studio/project.json': project}
    monkeypatch.setattr(backup, '_inventory', swap)
    with pytest.raises((ValueError, RuntimeError)):
        backup.backup_project(project, target)
    assert not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: {'studio/project.json': project})
    result = backup.backup_project(project, target)
    with zipfile.ZipFile(target) as archive:
        raw = archive.read('studio/project.json'); manifest = json.loads(archive.read('manifest.json'))
        assert json.loads(raw)['project_id'] == manifest['project_id'] == result['project_id'] == second['project_id']
        assert manifest['files'][0]['sha256'] == hashlib.sha256(raw).hexdigest()
        assert archive.testzip() is None


@pytest.mark.parametrize('fault', ['disk_full', 'destination_conflict', 'cancel'])
def test_backup_failure_never_publishes_partial_zip(tmp_path, monkeypatch, fault):
    import errno, json, zipfile, hashlib
    project = tmp_path / 'project.json'; target = tmp_path / 'backup.zip'
    payload = {'project_id': 'a' * 32, 'source_reference': None}
    project.write_text(json.dumps(payload))
    asset = tmp_path / 'sample.wav'; asset.write_bytes(b'PCM test payload' * 4096)
    files = {'studio/project.json': project, 'audio/assets/sample.wav': asset}
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    monkeypatch.setattr(backup, '_inventory', lambda *a, **kw: files)
    stop = False
    def status(message):
        nonlocal stop
        if fault == 'disk_full': raise OSError(errno.ENOSPC, 'injected disk full')
        if fault == 'destination_conflict': target.write_bytes(b'other writer')
        if fault == 'cancel': stop = True
    with pytest.raises((OSError, jobs.RenderCancelled)):
        backup.backup_project(project, target, cancelled=lambda: stop, on_status=status)
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    if fault == 'destination_conflict':
        assert target.read_bytes() == b'other writer'; target.unlink()
    else:
        assert not target.exists()
    backup.backup_project(project, target)
    with zipfile.ZipFile(target) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert archive.testzip() is None
        assert len(manifest['files']) == len(files)
        for record in manifest['files']:
            raw = archive.read(record['path'])
            assert raw == files[record['path']].read_bytes()
            assert len(raw) == record['size']
            assert hashlib.sha256(raw).hexdigest() == record['sha256']
