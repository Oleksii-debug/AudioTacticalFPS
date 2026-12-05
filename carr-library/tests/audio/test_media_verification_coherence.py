"""A verified media prefix must still match after later observer callbacks."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
from threading import Event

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


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('boundary', ['helper', 'service', 'final-observer', 'lock-exit'])
def test_unchanged_timestamps_cannot_authorize_changed_media(
        completed, monkeypatch, target, boundary):
    """Windows can preserve both ordinary and native times after a write.

    Model that observation on either OS without changing inode, length or
    contents seen by the real readers. Acceptance must depend on the bytes.
    """
    service, job, definition, hashed, paths = completed
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info: 1)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(conversion, 'stream_change_time', lambda stream: 1)
    changed = []
    native_lock = conversion.project_lock
    released = []

    def mutate():
        path = paths[target]
        before = path.stat()
        original = path.read_bytes()
        path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert conversion.file_identity(path.stat()) == conversion.file_identity(before)
        assert path.read_bytes() != original
        changed.append(path)

    @contextmanager
    def observed_lock(*args, **kwargs):
        with native_lock(*args, **kwargs):
            yield
        released.append(True)
        if boundary == 'lock-exit':
            mutate()

    def cancelled():
        ready = bool(released) if boundary == 'final-observer' else paths['output'] in hashed
        if boundary != 'lock-exit' and ready and not changed:
            mutate()
        return False

    monkeypatch.setattr(conversion, 'project_lock', observed_lock)
    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        if boundary == 'helper':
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
@pytest.mark.parametrize('channel', ['direct-event', 'explicit-pure-query'])
@pytest.mark.parametrize('phase', ['initial', 'final-read', 'final-close'])
def test_real_stop_is_observed_through_final_content_acceptance(
        completed, monkeypatch, operation, channel, phase):
    service, job, definition, _, _ = completed
    stop, in_final = Event(), Event()
    last_path, reached = [], []
    native_recheck, native_reader = conversion._recheck_results, conversion.verified_reader
    before = (job / 'job.json').read_bytes()

    def recheck(files, directories, **options):
        last_path[:] = [files[-1][0]]
        in_final.set()
        try:
            return native_recheck(files, directories, **options)
        finally:
            in_final.clear()

    class ObservedReader:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            data = self.stream.read(size)
            if phase == 'final-read' and data and not reached:
                reached.append('read')
                stop.set()
            return data

    @contextmanager
    def reader(path, **options):
        with native_reader(path, **options) as stream:
            yield ObservedReader(stream) if in_final.is_set() else stream
        if in_final.is_set() and phase == 'final-close' and Path(path) == last_path[0]:
            reached.append('close')
            stop.set()

    monkeypatch.setattr(conversion, '_recheck_results', recheck)
    monkeypatch.setattr(conversion, 'verified_reader', reader)
    if phase == 'initial':
        stop.set()
    queries = ({'cancelled': stop.is_set} if channel == 'direct-event' else
               {'cancelled': lambda: False, 'content_cancelled': stop.is_set})
    with pytest.raises(InterruptedError, match='stopped'):
        if operation == 'helper':
            conversion.verified_results(job, definition, **queries)
        else:
            service.verify(job.name, **queries)
    assert reached == ([] if phase == 'initial' else [phase.removeprefix('final-')])
    assert (job / 'job.json').read_bytes() == before


def test_final_content_read_cannot_expand_its_admitted_byte_budget(tmp_path):
    path = tmp_path / 'growing.media'
    admitted = b'x' * 64
    path.write_bytes(admitted)
    with path.open('ab') as writer:
        writer.write(b'y' * 1024**2)
    read_sizes = []
    with path.open('rb') as stream:
        class ObservedReader:
            def read(self, size):
                data = stream.read(size)
                read_sizes.append(len(data))
                return data
        with pytest.raises(ValueError, match='changed'):
            conversion._content_hash(ObservedReader(), len(admitted), Event().is_set)
    # The independent admitted size is binding even if later fstat is larger.
    assert read_sizes == [len(admitted), 1]


@pytest.mark.parametrize('action', ['pause', 'cancel', 'event'])
def test_resume_final_content_pass_honors_current_control_and_stop(
        tmp_path, monkeypatch, action):
    from tests.audio.test_res12_media_recovery import Harness, committed_hashes

    job, _ = fixture(tmp_path / 'library', committed=2, acknowledged=2, status='paused')
    service, stop = Harness(job), Event()
    original, hash_content = conversion._recheck_results, conversion._content_hash
    active, reached = Event(), []
    before = committed_hashes(job)

    def recheck(*args, **options):
        active.set()
        try:
            return original(*args, **options)
        finally:
            active.clear()

    def content_hash(*args, **options):
        if active.is_set() and not reached:
            reached.append(action)
            if action == 'event':
                stop.set()
            else:
                service.control(job.name, action)
        return hash_content(*args, **options)

    monkeypatch.setattr(conversion, '_recheck_results', recheck)
    monkeypatch.setattr(conversion, '_content_hash', content_hash)
    monkeypatch.setattr(conversion.media_worker, 'convert_item',
                        lambda *args, **options: pytest.fail('Stopped verification launched conversion.'))
    with pytest.raises(InterruptedError, match='stopped'):
        service.run(job.name, cancelled=stop.is_set)
    assert reached == [action]
    state = json.loads((job / 'job.json').read_bytes())
    assert state['status'] == ('paused' if action == 'pause' else 'cancelled')
    assert state['completed'] == 2 and committed_hashes(job) == before
