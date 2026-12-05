"""A verified media prefix must still match after later observer callbacks."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil

import pytest

from carr_library.audio import media_conversion as conversion
from carr_library.audio import jobs
from carr_library import native_file_metadata
from carr_library.audio.media_types import output_name
from tests.audio.test_res12_media_graph import fixture


@pytest.fixture
def completed(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    job, definition = fixture(root, committed=3, acknowledged=3, status='complete')
    service = conversion.MediaConversionService(root)
    hashed = []
    original = conversion._hash

    def observe(path, *args, **kwargs):
        value = original(path, *args, **kwargs)
        hashed.append(Path(path))
        return value

    monkeypatch.setattr(conversion, '_hash', observe)
    first = job / 'results' / '000001'
    return service, job, definition, hashed, {
        'input': job / 'inputs' / '000001.media',
        'output': first / output_name(definition['inputs'][0]),
        'receipt': first / 'receipt.json',
    }


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('operation', ['helper', 'service'])
def test_later_item_callback_cannot_invalidate_accepted_media(completed, target, operation):
    service, job, definition, hashed, paths = completed
    changed = []

    def cancelled():
        if paths['output'] in hashed and not changed:
            path = paths[target]
            original = path.read_bytes()
            path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            changed.append(path)
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        if operation == 'helper':
            conversion.verified_results(job, definition, cancelled=cancelled)
        else:
            service.verify(job.name, cancelled=cancelled)
    assert changed == [paths[target]]


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
def test_final_verification_callback_cannot_invalidate_accepted_media(completed, target):
    service, job, _, hashed, paths = completed
    changed = []

    def cancelled():
        if len(hashed) == 6 and not changed:
            path = paths[target]
            original = path.read_bytes()
            path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            changed.append(path)
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        service.verify(job.name, cancelled=cancelled)
    assert changed == [paths[target]]


@pytest.mark.parametrize('target', ['input', 'output'])
def test_restored_mtime_cannot_hide_same_size_media_changes(completed, target):
    service, job, _, hashed, paths = completed
    changed = []

    def cancelled():
        if len(hashed) == 6 and not changed:
            path = paths[target]
            before = path.stat()
            original = path.read_bytes()
            path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            after = path.stat()
            assert (after.st_ino, after.st_size, after.st_mtime_ns) == (
                before.st_ino, before.st_size, before.st_mtime_ns)
            changed.append(path)
        return False

    # CPython 3.11 on Windows exposes creation time through ordinary stat;
    # content binding must detect this write even when native time coincides.
    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        service.verify(job.name, cancelled=cancelled)
    assert changed == [paths[target]]


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('operation', ['helper', 'service'])
@pytest.mark.parametrize('phase', ['later-item', 'final-observer'])
def test_changed_media_is_rejected_when_all_timestamps_coincide(
        completed, monkeypatch, target, operation, phase):
    service, job, definition, hashed, paths = completed
    creation_times = {}
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                        creation_times.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(conversion, 'stream_change_time', native_file_metadata.stream_change_time)
    changed = []

    def cancelled():
        ready = paths['output'] in hashed if phase == 'later-item' else len(hashed) == 6
        if ready and not changed:
            path = paths[target]
            before = path.stat()
            expected_identity = jobs.file_identity(before)
            original = path.read_bytes()
            path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            assert path.read_bytes() != original
            assert jobs.file_identity(path.stat()) == expected_identity
            changed.append(path)
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        if operation == 'helper':
            conversion.verified_results(job, definition, cancelled=cancelled)
        else:
            service.verify(job.name, cancelled=cancelled)
    assert changed == [paths[target]]


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('phase', ['lock-exit', 'final-observer'])
def test_verify_rechecks_files_after_releasing_its_job_lock(completed, monkeypatch, target, phase):
    service, job, _, _, paths = completed
    native_lock = conversion.project_lock
    released, changed = [], []

    def mutate():
        path = paths[target]
        original = path.read_bytes()
        path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        changed.append(path)

    @contextmanager
    def observed_lock(*args, **kwargs):
        with native_lock(*args, **kwargs):
            yield
        released.append(True)
        if phase == 'lock-exit':
            mutate()

    def cancelled():
        if released and phase == 'final-observer' and not changed:
            mutate()
        return False

    monkeypatch.setattr(conversion, 'project_lock', observed_lock)
    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        service.verify(job.name, cancelled=cancelled)
    assert released == [True] and changed == [paths[target]]


@pytest.mark.parametrize('damage', ['added-item', 'added-file', 'removed-receipt', 'replaced-results'])
def test_later_callback_cannot_change_verified_result_namespace(completed, damage):
    service, job, _, hashed, paths = completed
    changed = []

    def cancelled():
        if paths['output'] in hashed and not changed:
            if damage == 'added-item':
                (job / 'results' / 'unregistered').mkdir()
            elif damage == 'added-file':
                (paths['output'].parent / 'unregistered.txt').write_bytes(b'unregistered')
            elif damage == 'removed-receipt':
                paths['receipt'].unlink()
            else:
                (job / 'results').rename(job / 'former-results')
                shutil.copytree(job / 'former-results', job / 'results')
            changed.append(damage)
        return False

    with pytest.raises((OSError, ValueError, RuntimeError), match='changed|differs|No such file'):
        service.verify(job.name, cancelled=cancelled)
    assert changed == [damage]


@pytest.mark.parametrize('committed,status', [(0, 'prepared'), (2, 'running'), (3, 'complete')])
def test_unchanged_verified_media_prefix_remains_usable(tmp_path, committed, status):
    root = tmp_path / 'library'
    job, definition = fixture(root, committed=committed, acknowledged=committed, status=status)
    before = {path: path.read_bytes() for path in job.rglob('*') if path.is_file()}
    results = conversion.verified_results(job, definition)
    summary = conversion.MediaConversionService(root).verify(job.name)
    assert len(results) == summary['completed'] == committed
    assert summary['status'] == status
    assert {path: path.read_bytes() for path in before} == before


def test_explicit_input_verification_optout_still_checks_results(tmp_path):
    root = tmp_path / 'library'
    job, definition = fixture(root, committed=3, acknowledged=3, status='complete')
    shutil.rmtree(job / 'inputs')
    assert len(conversion.verified_results(job, definition, verify_inputs=False)) == 3


def test_final_cancel_preserves_completed_checkpoint(completed):
    service, job, _, hashed, _ = completed
    before = (job / 'job.json').read_bytes()
    with pytest.raises(InterruptedError):
        service.verify(job.name, cancelled=lambda: len(hashed) == 6)
    assert (job / 'job.json').read_bytes() == before
    assert json.loads(before)['status'] == 'complete'


@pytest.mark.parametrize('operation', ['helper', 'service'])
def test_only_one_final_content_sweep_follows_the_last_observer(completed, monkeypatch, operation):
    service, job, definition, _, _ = completed
    recheck = conversion._recheck_results
    callbacks, sweeps = [], []

    def cancelled():
        # A caller cannot invalidate already admitted content after this point.
        assert not sweeps
        callbacks.append(True)
        return False

    def final_sweep(*args):
        assert callbacks
        sweeps.append(len(callbacks))
        return recheck(*args)

    monkeypatch.setattr(conversion, '_recheck_results', final_sweep)
    if operation == 'helper':
        assert len(conversion.verified_results(job, definition, cancelled=cancelled)) == 3
    else:
        assert service.verify(job.name, cancelled=cancelled)['completed'] == 3
    assert sweeps == [len(callbacks)]


@pytest.mark.parametrize('size', [0, 64, 1024**2 + 17])
@pytest.mark.parametrize('change', ['unchanged', 'appended', 'truncated'])
def test_content_hash_keeps_the_retained_byte_bound(tmp_path, size, change):
    original = b'\x11' * size
    actual = original
    if change == 'appended':
        actual += b'\x22' * (1024**2)
    elif change == 'truncated':
        actual = original[:-1]
    path = tmp_path / 'retained.media'
    path.write_bytes(actual)
    requested, received = [], []
    with path.open('rb') as stream:
        class Observed:
            def read(self, count):
                requested.append(count)
                block = stream.read(count)
                received.append(len(block))
                return block

        if change == 'unchanged' or change == 'truncated' and size == 0:
            assert jobs._sha256_stream(Observed(), size) == sha256(original).hexdigest()
        else:
            with pytest.raises(RuntimeError, match='changed size|truncated'):
                jobs._sha256_stream(Observed(), size)
    assert sum(received) <= size + 1
    assert all(1 <= count <= 1024**2 for count in requested)
    if change != 'truncated' or size == 0:
        assert requested[-1] == 1


@pytest.mark.parametrize('mode', ['requested', 'raised'])
def test_hash_preserves_pending_stop_before_the_eof_probe(tmp_path, monkeypatch, mode):
    path = tmp_path / 'retained.media'
    path.write_bytes(b'A' * 64)
    original = jobs._open_payload_file
    requested = []
    stopped = InterruptedError('Primary Stop after the last payload read.')

    class Observed:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            requested.append(size)
            if size == 1:
                raise OSError('A later EOF observation must not mask pending Stop.')
            return self.stream.read(size)

    def cancelled():
        if requested:
            if mode == 'raised':
                raise stopped
            return True
        return False

    monkeypatch.setattr(jobs, '_open_payload_file', lambda value: Observed(original(value)))
    with pytest.raises(InterruptedError if mode == 'raised' else jobs.RenderCancelled) as caught:
        jobs.sha256_file(path, cancelled=cancelled, expected_identity=jobs.file_identity(path.stat()))
    if mode == 'raised':
        assert caught.value is stopped
    assert requested == [64]
