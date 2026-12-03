"""Local synthetic read admission; never calls a recognition model."""
import builtins
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

import pytest
from scripts import supplied_asr_v43_bridge as bridge


@pytest.fixture
def input_record(tmp_path):
    root = tmp_path / 'inputs' / 'group'
    root.mkdir(parents=True)
    path = root / 'source.wav'
    data = b'fixture audio bytes' * 3
    path.write_bytes(data)
    row = dict(path=str(path), root=str(root), relative=path.name,
               bytes=len(data), sha256=sha256(data).hexdigest())
    return path, row, tmp_path, data


def invoke(kind, path, row, job):
    if kind == 'input':
        return bridge.verify_input(row, job)
    if kind == 'export':
        return bridge.checked_output_bytes(path, row['sha256'])
    return bridge.bounded_bytes(path, 1024**2)


def watch_reads(monkeypatch, path, before_read=lambda: None, after_read=lambda data: None):
    """Record actual read attempts with old Path.open or admitted builtins.open."""
    reads = []
    class Watched:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            self.stream.__enter__()
            return self
        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)
        def fileno(self):
            return self.stream.fileno()
        def read(self, *args):
            reads.append(args)
            before_read()
            data = self.stream.read(*args)
            after_read(data)
            return data
    original_path, original_builtin = Path.open, builtins.open
    def path_open(self, *args, **kwargs):
        stream = original_path(self, *args, **kwargs)
        return Watched(stream) if self == path and args[:1] == ('rb',) else stream
    def builtin_open(file, *args, **kwargs):
        stream = original_builtin(file, *args, **kwargs)
        return Watched(stream) if file == path and args[:1] == ('rb',) else stream
    monkeypatch.setattr(Path, 'open', path_open)
    monkeypatch.setattr(builtins, 'open', builtin_open)
    return reads


@pytest.mark.parametrize('kind', ['input', 'export', 'record'])
@pytest.mark.parametrize('mutation', ['same_size', 'different_size', 'identical_bytes'])
def test_replaced_regular_descriptor_is_rejected_before_read(input_record, monkeypatch, kind, mutation):
    path, row, job, data = input_record
    replacement = path.with_suffix('.new')
    replacement.write_bytes({'same_size': b'z' * len(data), 'different_size': b'x',
                             'identical_bytes': data}[mutation])
    original_regular = bridge.regular
    swapped = False
    def replace(p):
        nonlocal swapped
        result = original_regular(p)
        if p == path and not swapped:
            swapped = True
            replacement.replace(path)
        return result
    monkeypatch.setattr(bridge, 'regular', replace)
    reads = watch_reads(monkeypatch, path)
    with pytest.raises((ValueError, OSError)):
        invoke(kind, path, row, job)
    assert swapped
    assert reads == []


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='POSIX FIFO behavior')
@pytest.mark.parametrize('kind', ['input', 'export', 'record'])
def test_fifo_replacement_cannot_block_read_admission(tmp_path, kind):
    # Use a subprocess with an external deadline: the old unguarded open hangs.
    code = r'''
from pathlib import Path
from hashlib import sha256
import os, sys
from scripts import supplied_asr_v43_bridge as bridge
job=Path(sys.argv[1]); kind=sys.argv[2]; root=job/'inputs'/'group'; root.mkdir(parents=True)
path=root/'source.wav'; data=b'synthetic audio'; path.write_bytes(data)
row=dict(path=str(path),root=str(root),relative=path.name,bytes=len(data),sha256=sha256(data).hexdigest())
original=bridge.regular; swapped=False
def replace(p):
    global swapped
    result=original(p)
    if p == path and not swapped:
        swapped=True; path.unlink(); os.mkfifo(path)
    return result
bridge.regular=replace
try:
    if kind=='input': bridge.verify_input(row,job)
    elif kind=='export': bridge.checked_output_bytes(path,row['sha256'])
    else: bridge.bounded_bytes(path,1024**2)
except (OSError,ValueError):
    assert swapped
else:
    raise AssertionError('unexpected acceptance')
'''
    result = subprocess.run([sys.executable, '-c', code, str(tmp_path), kind],
                            capture_output=True, timeout=3, check=False)
    assert result.returncode == 0, result.stderr.decode(errors='replace')


@pytest.mark.parametrize('kind', ['input', 'export', 'record'])
def test_unchanged_descriptor_still_read(input_record, monkeypatch, kind):
    path, row, job, data = input_record
    reads = watch_reads(monkeypatch, path)
    result = invoke(kind, path, row, job)
    assert reads
    if kind != 'input':
        assert result == data


def test_preexisting_stop_is_observed_before_audio_read(input_record, monkeypatch):
    path, row, job, _ = input_record
    (job / 'stop.flag').touch()
    reads = watch_reads(monkeypatch, path)
    with pytest.raises(InterruptedError):
        bridge.verify_input(row, job)
    assert reads == []


def test_stop_at_eof_is_not_success(input_record, monkeypatch):
    path, row, job, _ = input_record
    def after_read(data):
        if not data:
            (job / 'stop.flag').touch()
    reads = watch_reads(monkeypatch, path, after_read=after_read)
    with pytest.raises(InterruptedError):
        bridge.verify_input(row, job)
    assert len(reads) == 2
