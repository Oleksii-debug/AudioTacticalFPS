"""A verified media prefix must still match after later observer callbacks."""
from contextlib import contextmanager
from hashlib import sha256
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


@pytest.mark.parametrize('target', ['input', 'output', 'receipt'])
@pytest.mark.parametrize('boundary', ['helper-later', 'helper-final', 'service-lock-exit', 'service-final'])
def test_equal_change_time_cannot_hide_verified_media_mutation(completed, monkeypatch, target, boundary):
    """Real byte changes remain visible even when both Windows clocks collide."""
    service, job, definition, hashed, paths = completed
    creation_times = {}
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                        creation_times.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(conversion, 'stream_change_time', lambda stream: 1)
    changed, released = [], []
    state = (job / 'job.json').read_bytes()

    def mutate():
        path = paths[target]
        before = path.stat()
        identity = jobs.file_identity(before)
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert path.read_bytes() != raw
        assert jobs.file_identity(path.stat()) == identity
        changed.append(path)

    native_lock = conversion.project_lock

    @contextmanager
    def observed_lock(*args, **kwargs):
        with native_lock(*args, **kwargs):
            yield
        released.append(True)
        if boundary == 'service-lock-exit':
            mutate()

    def cancelled():
        if not changed and (
                boundary == 'helper-later' and paths['output'] in hashed
                or boundary == 'helper-final' and len(hashed) == 6
                or boundary == 'service-final' and released):
            mutate()
        return False

    monkeypatch.setattr(conversion, 'project_lock', observed_lock)
    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        if boundary.startswith('helper-'):
            conversion.verified_results(job, definition, cancelled=cancelled)
        else:
            service.verify(job.name, cancelled=cancelled)
    assert changed == [paths[target]]
    assert (job / 'job.json').read_bytes() == state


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

    def final_sweep(*args, **kwargs):
        assert callbacks
        sweeps.append(len(callbacks))
        return recheck(*args, **kwargs)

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


@pytest.mark.parametrize('operation', ['helper', 'service'])
def test_receipt_decode_and_digest_use_the_same_held_raw_bytes(completed, monkeypatch, operation):
    service, job, definition, _, paths = completed
    raw = b' \n' + paths['receipt'].read_bytes() + b'\n '
    paths['receipt'].write_bytes(raw)
    open_snapshot, decode, digest = jobs._open_json_file, conversion.decode_json_bytes, conversion.sha256
    decoded, digested = [], []

    def snapshot(path):
        assert Path(path).name != 'receipt.json', 'Immutable receipt reopened as a mutable JSON snapshot.'
        return open_snapshot(path)

    def decode_receipt(data):
        decoded.append(data)
        return decode(data)

    def hash_receipt(data=b''):
        if data:
            digested.append(data)
        return digest(data)

    monkeypatch.setattr(jobs, '_open_json_file', snapshot)
    monkeypatch.setattr(conversion, 'decode_json_bytes', decode_receipt)
    monkeypatch.setattr(conversion, 'sha256', hash_receipt)
    if operation == 'helper':
        assert len(conversion.verified_results(job, definition)) == 3
    else:
        assert service.verify(job.name)['completed'] == 3
    assert decoded[0] == raw and len(decoded) == 3
    assert digested == decoded


@pytest.mark.parametrize('damage,match', [
    ('duplicate', 'Duplicate audio project field'),
    ('nonfinite', 'Nonfinite audio project value'),
    ('overflow', 'Nonfinite audio project value'),
    ('oversized', 'too large'),
])
def test_held_receipt_keeps_strict_json_and_size_admission(completed, damage, match):
    service, job, _, _, paths = completed
    raw = paths['receipt'].read_bytes()
    if damage == 'duplicate':
        raw = raw[:-1] + b', "index": 1}'
    elif damage in ('nonfinite', 'overflow'):
        original = b'"decoded_frames": 80'
        assert original in raw
        raw = raw.replace(original, b'"decoded_frames": ' +
                          (b'NaN' if damage == 'nonfinite' else b'1e309'))
    else:
        raw += b' ' * conversion.MAX_RECEIPT_BYTES
    paths['receipt'].write_bytes(raw)
    before = (job / 'job.json').read_bytes()
    with pytest.raises(ValueError, match=match):
        service.verify(job.name)
    assert (job / 'job.json').read_bytes() == before


@pytest.mark.parametrize('damage', ['audio', 'manifest', 'foreign-file'])
def test_export_rechecks_complete_stage_after_last_observer(completed, tmp_path, damage):
    service, job, _, hashed, _ = completed
    destination = tmp_path / 'експорт'
    before = {path: path.read_bytes() for path in job.rglob('*') if path.is_file()}
    changed = []

    def cancelled():
        if changed:
            return False
        stage = next(iter(tmp_path.glob('.media-export-*')), None)
        if stage is None:
            return False
        audio = next((p for p in hashed if p.parent == stage
                      and p.name != 'media-export.json'), None)
        if damage == 'manifest':
            path = stage / 'media-export.json'
            if not path.exists():
                return False
        elif audio is None:
            return False
        elif damage == 'foreign-file':
            path = stage / 'unregistered.txt'
            path.write_bytes(b'foreign')
            changed.append(path)
            return False
        else:
            path = audio
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        changed.append(path)
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        service.export(job.name, destination, cancelled=cancelled)
    assert len(changed) == 1
    assert not destination.exists()
    assert not list(tmp_path.glob('.media-export-*'))
    assert {path: path.read_bytes() for path in before} == before


def test_export_stage_replacement_is_not_deleted(completed, tmp_path):
    service, job, _, hashed, _ = completed
    destination = tmp_path / 'export'
    moved = tmp_path / 'displaced'
    replacement = []

    def cancelled():
        if replacement:
            return False
        stage = next(iter(tmp_path.glob('.media-export-*')), None)
        if stage is not None and (stage / 'media-export.json').exists():
            stage.rename(moved)
            stage.mkdir()
            marker = stage / 'foreign.txt'
            marker.write_bytes(b'preserve')
            replacement.append(marker)
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        service.export(job.name, destination, cancelled=cancelled)
    assert len(replacement) == 1 and replacement[0].read_bytes() == b'preserve'
    assert moved.is_dir() and not destination.exists()


@pytest.mark.parametrize('stop_at_fence', [False, True])
def test_export_uses_pure_stop_after_final_observer(completed, tmp_path, monkeypatch, stop_at_fence):
    service, job, _, _, _ = completed
    destination = tmp_path / 'export'
    stop = Event()
    fence = []
    original = conversion._recheck_results

    def observer():
        assert not fence, 'Mutation-capable observer called after export byte fence'
        return False

    def sweep(files, directories, **options):
        if any(path.name.startswith('.media-export-') for path in directories):
            fence.append(True)
            if stop_at_fence:
                stop.set()
        return original(files, directories, **options)

    monkeypatch.setattr(conversion, '_recheck_results', sweep)
    if stop_at_fence:
        with pytest.raises(InterruptedError):
            service.export(job.name, destination, cancelled=observer, content_cancelled=stop.is_set)
        assert not destination.exists()
    else:
        assert service.export(job.name, destination, cancelled=observer,
                              content_cancelled=stop.is_set) == destination
        manifest = json.loads((destination / 'media-export.json').read_text(encoding='utf-8'))
        assert len(manifest['outputs']) == 3
        assert {p.name for p in destination.iterdir()} == {
            'media-export.json', *(row['output']['path'] for row in manifest['outputs'])}
        for row in manifest['outputs']:
            output = row['output']
            raw = (destination / output['path']).read_bytes()
            assert len(raw) == output['bytes']
            assert sha256(raw).hexdigest() == output['sha256']
    assert fence == [True]
    assert not list(tmp_path.glob('.media-export-*'))


@pytest.mark.parametrize('boundary', ['pre-stop', 'empty-stat-stop', 'valid-stat-stop',
    'empty-read-stop', 'empty-read', 'read-stop', 'read-error', 'normal'])
def test_res08_worker_hash_honors_stop_before_classification(tmp_path, monkeypatch, boundary):
    from carr_library.audio import media_worker as worker

    path = tmp_path / 'Контроль Ω.media'
    payload = b'' if boundary == 'empty-stat-stop' else b'AB' * (1024**2 + 17)
    path.write_bytes(payload)
    stopped = Event()
    if boundary == 'pre-stop':
        stopped.set()
    fault = OSError('Controlled primary media read failure')
    calls = []
    with path.open('rb') as raw:
        descriptor = raw.fileno()
        original_stat = os.fstat

        class Reader:
            def fileno(self):
                calls.append('fileno')
                return descriptor

            def read(self, size):
                calls.append('read')
                data = raw.read(size)
                if boundary in ('empty-read-stop', 'read-stop', 'read-error'):
                    stopped.set()
                if boundary == 'read-error':
                    raise fault
                if boundary in ('empty-read-stop', 'empty-read'):
                    return b''
                return data

        def observe_stat(fd):
            value = original_stat(fd)
            if fd == descriptor:
                calls.append('stat')
                if boundary in ('empty-stat-stop', 'valid-stat-stop'):
                    stopped.set()
            return value

        with monkeypatch.context() as patch:
            patch.setattr(worker.os, 'fstat', observe_stat)
            if boundary.endswith('stop'):
                with pytest.raises(InterruptedError):
                    worker.stream_hash(Reader(), stopped.is_set)
            elif boundary == 'empty-read':
                with pytest.raises(ValueError, match='truncated'):
                    worker.stream_hash(Reader(), stopped.is_set)
            elif boundary == 'read-error':
                with pytest.raises(OSError) as caught:
                    worker.stream_hash(Reader(), stopped.is_set)
                assert caught.value is fault
            else:
                assert worker.stream_hash(Reader(), stopped.is_set) == sha256(payload).hexdigest()
        if boundary == 'pre-stop':
            assert calls == []
        elif boundary in ('empty-stat-stop', 'valid-stat-stop'):
            assert calls == ['fileno', 'stat']
        elif boundary != 'normal':
            assert calls == ['fileno', 'stat', 'read']
        else:
            assert calls == ['fileno', 'stat', 'read', 'read', 'read']
        raw.seek(0)
        assert raw.read() == payload
    assert path.read_bytes() == payload


@pytest.mark.parametrize('fault', ['empty-read-stop', 'empty-read', 'read-error'])
def test_res08_retained_hash_stop_survives_reopen(tmp_path, monkeypatch, fault):
    import struct
    import wave
    from carr_library.application import LibraryApp
    from carr_library.audio import media_worker as worker
    from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits

    app = LibraryApp(tmp_path / 'Бібліотека Ω')
    app.create_workspace('Synthetic media hash recovery')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None
    service = conversion.MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    inputs = [tmp_path / 'Перший Ω.wav', tmp_path / 'Другий Ω.wav']
    for path, value in zip(inputs, (1000, 3000)):
        with wave.open(str(path), 'wb') as out:
            out.setparams((1, 2, 24000, 0, 'NONE', ''))
            out.writeframes(struct.pack('<h', value) * 4800)
    originals = [p.read_bytes() for p in inputs]
    preset = ConversionPreset(sample_rate=24000, channels=1)
    job_id = service.prepare([MediaChoice(i, i.streams[0].index, preset)
        for i in service.inspect(inputs)], allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    job = service.root / job_id
    retained = [job / row['retained'] for row in service.definition(job_id)['inputs']]
    definition = (job / 'definition.json').read_bytes()
    stopped, observed = Event(), []
    primary = OSError('Controlled primary media read failure')
    native_reader, native_convert, native_run = worker.verified_reader, worker.convert_item, worker._run
    active, encoded, processes = [], [], []

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            self.stream.read(size)
            observed.append(size)
            if fault == 'empty-read-stop':
                stopped.set()
            if fault == 'read-error':
                raise primary
            return b''

    @contextmanager
    def reader(path, **options):
        with native_reader(path, **options) as stream:
            yield Reader(stream) if Path(path) == retained[1] else stream

    def convert(job_path, definition, row, *args, **kwargs):
        active.append(row['index'])
        try:
            result = native_convert(job_path, definition, row, *args, **kwargs)
            encoded.append(row['index'])
            return result
        finally:
            active.pop()

    def run(*args, **kwargs):
        processes.extend(active)
        return native_run(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(worker, 'verified_reader', reader)
        patch.setattr(worker, 'convert_item', convert)
        patch.setattr(worker, '_run', run)
        with pytest.raises(Exception) as caught:
            service.run(job_id, cancelled=stopped.is_set)
    error = caught.value
    result = service.verify(job_id)
    assert result['completed'] == 1 and not (job / 'results/000002').exists()
    assert observed == [len(originals[1])] and encoded == [1] and 2 not in processes
    first_dir = job / 'results/000001'
    first_audio = first_dir / result['outputs'][0]['path']
    first_bytes, first_receipt = first_audio.read_bytes(), (first_dir / 'receipt.json').read_bytes()
    assert broker.snapshot()['leases'] == []
    assert not list(job.glob('.work-*'))
    del app, service
    reopened_app = LibraryApp(job.parent.parent)
    reopened = conversion.MediaConversionService(reopened_app.root, ffmpeg=ffmpeg, broker=broker)
    assert reopened.verify(job_id) == result
    resumed = []

    def resume(job_path, definition, row, *args, **kwargs):
        resumed.append(row['index'])
        return native_convert(job_path, definition, row, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(worker, 'convert_item', resume)
        assert reopened.run(job_id)['completed'] == 2
    final = reopened.verify(job_id)
    assert resumed == [2] and final['status'] == 'complete'
    assert first_audio.read_bytes() == first_bytes
    assert (first_dir / 'receipt.json').read_bytes() == first_receipt
    assert (job / 'definition.json').read_bytes() == definition
    assert [p.read_bytes() for p in inputs] == [p.read_bytes() for p in retained] == originals
    destination = reopened.export(job_id, tmp_path / 'Готовий Ω експорт')
    for row in final['outputs']:
        assert sha256((destination / row['path']).read_bytes()).hexdigest() == row['sha256']
    assert broker.snapshot()['leases'] == []
    # Classify the original failure only after proving durable recovery.
    if fault == 'empty-read-stop':
        assert isinstance(error, InterruptedError) and result['status'] == 'cancelled'
    elif fault == 'empty-read':
        assert isinstance(error, ValueError) and 'truncated' in str(error)
        assert result['status'] == 'failed'
    else:
        assert error is primary and result['status'] == 'failed'
