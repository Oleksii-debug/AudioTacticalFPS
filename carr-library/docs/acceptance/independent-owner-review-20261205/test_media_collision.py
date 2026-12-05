"""A verified media prefix must still match after later observer callbacks."""
from contextlib import contextmanager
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
    # native change time must detect this write when its mtime is restored.
    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        service.verify(job.name, cancelled=cancelled)
    assert changed == [paths[target]]


@pytest.fixture
def colliding_change_time(monkeypatch):
    """Model the observed Windows metadata collision while using real bytes.

    Native owner-L execution observed unchanged ChangeTime after a write. This
    fixture reproduces that boundary deterministically on either platform; it
    does not claim that a POSIX run exercises the actual NTFS implementation.
    """
    creation_times = {}
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                        creation_times.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 7)
    monkeypatch.setattr(conversion, 'stream_change_time', lambda stream: 7)


def mutate_with_same_metadata(path):
    before = path.stat()
    identity = jobs.file_identity(before)
    original = path.read_bytes()
    path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.read_bytes() != original
    assert jobs.file_identity(path.stat()) == identity
    with jobs.verified_reader(path, expected_identity=identity) as stream:
        assert native_file_metadata.stream_change_time(stream) == 7


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('operation', ['helper', 'service'])
def test_colliding_change_time_cannot_hide_accepted_media_change(
        completed, colliding_change_time, target, operation):
    service, job, definition, hashed, paths = completed
    changed = []

    def cancelled():
        if paths['output'] in hashed and not changed:
            mutate_with_same_metadata(paths[target])
            changed.append(paths[target])
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        if operation == 'helper':
            conversion.verified_results(job, definition, cancelled=cancelled)
        else:
            service.verify(job.name, cancelled=cancelled)
    assert changed == [paths[target]]


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('phase', ['lock-exit', 'final-observer'])
def test_post_lock_metadata_collision_cannot_publish_verified_summary(
        completed, monkeypatch, colliding_change_time, target, phase):
    service, job, _, _, paths = completed
    native_lock = conversion.project_lock
    released, changed = [], []
    checkpoint = (job / 'job.json').read_bytes()

    def mutate():
        mutate_with_same_metadata(paths[target])
        changed.append(paths[target])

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
    assert (job / 'job.json').read_bytes() == checkpoint


@pytest.mark.parametrize('operation', ['helper', 'service'])
def test_receipt_byte_binding_rejects_equivalent_json_after_metadata_collision(
        completed, colliding_change_time, operation):
    service, job, definition, hashed, paths = completed
    changed = []

    def cancelled():
        if paths['output'] in hashed and not changed:
            path = paths['receipt']
            before = path.stat()
            identity = jobs.file_identity(before)
            original = path.read_bytes()
            replacement = original.replace(b': ', b':\t', 1)
            assert replacement != original and len(replacement) == len(original)
            assert json.loads(replacement) == json.loads(original)
            path.write_bytes(replacement)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            assert jobs.file_identity(path.stat()) == identity
            changed.append(path)
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        if operation == 'helper':
            conversion.verified_results(job, definition, cancelled=cancelled)
        else:
            service.verify(job.name, cancelled=cancelled)
    assert changed == [paths['receipt']]


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('operation', ['helper', 'service'])
def test_primary_stop_survives_media_metadata_collision(
        completed, colliding_change_time, target, operation):
    service, job, definition, hashed, paths = completed
    checkpoint = (job / 'job.json').read_bytes()
    stopped = InterruptedError('The caller stopped media verification.')
    changed = []

    def cancelled():
        if paths['output'] in hashed and not changed:
            mutate_with_same_metadata(paths[target])
            changed.append(paths[target])
            raise stopped
        return False

    with pytest.raises(InterruptedError) as caught:
        if operation == 'helper':
            conversion.verified_results(job, definition, cancelled=cancelled)
        else:
            service.verify(job.name, cancelled=cancelled)
    assert caught.value is stopped
    assert changed == [paths[target]]
    assert (job / 'job.json').read_bytes() == checkpoint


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
