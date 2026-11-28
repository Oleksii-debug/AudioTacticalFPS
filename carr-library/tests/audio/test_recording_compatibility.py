"""Current capture owners plus closed incoming receipt and cleanup boundaries.

Actual media tests reuse the retained synthetic capture fixture. They do not
qualify a physical input, output device or a newly selected runtime.
"""
from dataclasses import asdict, replace
from hashlib import sha256
import copy
import os
from pathlib import Path
import threading
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import recording
from carr_library.audio.recording import RecordingOptions, RecordingService, AudioError, AudioCancelled
from carr_library.library_backup import restore_backup
from tests.audio.test_recording import capture

@pytest.mark.parametrize('deferred', [False, True])
def test_failed_admission_release_is_retried_only_by_explicit_capture(capture, monkeypatch, deferred):
    import subprocess
    import sys
    from carr_library.audio.capture_types import AudioCleanupPending
    from filelock import FileLock

    class Owner:
        def __init__(self):
            self.quiescent_event = threading.Event()
            self.callbacks = []
        @property
        def quiescent(self):
            return self.quiescent_event.is_set()
        def add_quiescent_callback(self, callback):
            if self.quiescent:
                callback()
            else:
                self.callbacks.append(callback)
        def confirm(self):
            self.quiescent_event.set()
            callbacks, self.callbacks = self.callbacks, []
            for callback in callbacks:
                callback()

    owner = Owner()
    reservations, releases, launches, staged = [], [], [], []
    original_init = recording._CaptureReservation.__init__
    original_run = recording.run_process

    def reserve(self, root, progress_hub=None):
        original_init(self, root, progress_hub)
        if not reservations:
            original_release = self.lock.release
            releases.append(original_release)
            self.release_attempts = 0
            def fail_twice(*args, **kwargs):
                self.release_attempts += 1
                if self.release_attempts <= 2:
                    raise OSError('Synthetic transient admission-release failure.')
                return original_release(*args, **kwargs)
            monkeypatch.setattr(self.lock, 'release', fail_twice)
        reservations.append(self)

    def run(args, **kwargs):
        launches.append(tuple(args))
        if deferred and len(launches) == 1:
            path = Path(args[-1])
            path.write_bytes(b'Unfinished capture remains private until native silence')
            staged.append(path)
            raise AudioCleanupPending('Synthetic retained native owner', cleanup_owner=owner)
        return original_run(args, **kwargs)

    monkeypatch.setattr(recording._CaptureReservation, '__init__', reserve)
    monkeypatch.setattr(recording, 'run_process', run)
    first = None
    try:
        if deferred:
            with pytest.raises(AudioCleanupPending):
                capture.service.capture(capture.device.id, options=capture.options)
            assert reservations[0].release_attempts == 0
            assert not reservations[0].release_retry_required
            with pytest.raises(RuntimeError, match='cleanup'):
                capture.service.capture(capture.device.id, options=capture.options)
            assert len(launches) == 1 and reservations[0].release_attempts == 0
            assert staged[0].is_file()
            assert not list(capture.service.root.glob('*.wav'))
            owner.confirm()
            assert not staged[0].parent.exists()
        else:
            first = capture.service.capture(capture.device.id, options=capture.options)
            assert capture.service.get(first['id']) == first

        retained = reservations[0]
        assert retained.release_retry_required and not retained.closed
        assert retained.release_attempts == 1
        code = ("from filelock import FileLock, Timeout\nimport sys\n"
                "try:\n    lock=FileLock(sys.argv[1], timeout=0); lock.acquire()\n"
                "except Timeout:\n    sys.exit(0)\n"
                "else:\n    lock.release(); sys.exit(9)\n")
        child = subprocess.run([sys.executable, '-I', '-B', '-c', code,
            str(capture.service.root / '.recording.lock')], capture_output=True, timeout=10)
        assert child.returncode == 0, child.stderr

        # A second failed release must not open another microphone or discard
        # a committed original. Native silence alone cannot release admission.
        with pytest.raises(RuntimeError, match='admission lock'):
            capture.service.capture(capture.device.id, options=capture.options)
        assert retained.release_attempts == 2 and len(launches) == 1
        assert retained.release_retry_required and not retained.closed
        if first is not None:
            assert capture.service.get(first['id']) == first

        result = capture.service.capture(capture.device.id, options=capture.options)
        assert capture.service.get(result['id']) == result
        assert len(launches) == 2
        assert retained.release_attempts == 3 and retained.closed
        assert not retained.release_retry_required
        assert retained not in recording._PENDING_CAPTURES
        if first is not None:
            assert first['id'] != result['id']
            assert capture.service.get(first['id']) == first
        with FileLock(capture.service.root / '.recording.lock', timeout=0):
            pass
        assert recording._CAPTURE.acquire(blocking=False)
        recording._CAPTURE.release()
    finally:
        # A failing assertion must not poison later tests or leave an owned
        # file reservation behind. This is fixture cleanup, not production retry.
        owner.confirm()
        if reservations:
            monkeypatch.setattr(reservations[0].lock, 'release', releases[0])
        for reservation in reservations:
            reservation.close()


def test_shared_resource_denial_never_opens_the_selected_microphone(capture, monkeypatch):
    from carr_library.operations import ResourceBroker
    from carr_library.operations.models import ResourceUnavailable
    broker = ResourceBroker.for_app(capture.app.root)
    broker.configure(replace(broker.limits, memory_bytes=0))
    monkeypatch.setattr(recording, 'run_process', lambda *a, **k: pytest.fail('Denied capture started a process'))
    with pytest.raises(ResourceUnavailable):
        capture.service.capture(capture.device.id, options=capture.options)
    assert broker.snapshot()['leases'] == []
    assert recording._CAPTURE.acquire(blocking=False)
    recording._CAPTURE.release()


def test_stop_during_shared_admission_never_opens_microphone(capture, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from carr_library.operations import ResourceBroker, ResourceRequest
    broker = ResourceBroker.for_app(capture.app.root)
    waiting, stopped = threading.Event(), threading.Event()
    selected = broker.reserve
    def reserve(*args, **kwargs):
        waiting.set()
        return selected(*args, **kwargs)
    capture.service.resource_broker = broker
    monkeypatch.setattr(broker, 'reserve', reserve)
    monkeypatch.setattr(recording, 'run_process', lambda *a, **k: pytest.fail('Stopped capture started a process'))
    with selected(ResourceRequest(memory_bytes=broker.limits.memory_bytes, cpu_slots=0),
                  operation_id='synthetic:blocker', timeout=0):
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(capture.service.capture, capture.device.id,
                                 options=capture.options, stop_requested=stopped.is_set)
            assert waiting.wait(2)
            stopped.set()
            with pytest.raises(AudioCancelled, match='before opening'):
                result.result(timeout=5)
    assert broker.snapshot()['leases'] == []


def test_capture_publication_sync_failure_retains_inert_original_for_complete_backup(capture, tmp_path, monkeypatch):
    actual = recording.publish_noreplace
    def committed_then_failed(source, target, **kwargs):
        actual(source, target, **kwargs)
        raise OSError('Injected post-move directory flush failure')
    monkeypatch.setattr(recording, 'publish_noreplace', committed_then_failed)
    with pytest.raises(OSError, match='post-move'):
        capture.service.capture(capture.device.id, options=capture.options)
    unverified = recording.unverified_recording_files(capture.app.root)
    assert len(unverified) == 1 and unverified[0].read_bytes().startswith(b'RIFF')
    original = unverified[0].read_bytes()
    bundle = tmp_path / 'orphan-backup'
    identity = capture.app.backup(bundle)
    destination = tmp_path / 'restored-orphan'
    restore_backup(bundle, destination, expected_manifest_sha256=identity)
    restored = recording.unverified_recording_files(destination)
    assert len(restored) == 1 and restored[0].read_bytes() == original
    assert RecordingService(destination).list() == ()


def test_capture_never_acknowledges_receipt_for_output_changed_at_publication(capture, monkeypatch):
    actual = recording.publish_noreplace
    def changed_after_move(source, target, **kwargs):
        actual(source, target, **kwargs)
        raw = bytearray(Path(target).read_bytes())
        raw[-2:] = b'\x01\x7f'
        Path(target).write_bytes(raw)
    monkeypatch.setattr(recording, 'publish_noreplace', changed_after_move)
    with pytest.raises(AudioError, match='retained'):
        capture.service.capture(capture.device.id, options=capture.options)
    assert not list(capture.service.root.glob('*.json'))
    assert len(recording.unverified_recording_files(capture.app.root)) == 1


def test_saved_recording_labels_reject_invalid_unicode_before_native_display():
    with pytest.raises(ValueError, match='Unicode'):
        recording._text('\ud800', 'synthetic recording label')


def test_capture_cleanup_never_deletes_replacement_root_or_foreign_stage(tmp_path):
    root = tmp_path / 'recordings'
    root.mkdir()
    owner = recording._CaptureReservation(root)
    stage = owner.staging()
    (stage / 'capture.wav').write_bytes(b'owned incomplete recording')
    original_root = tmp_path / 'old-recordings'
    replacement_root = tmp_path / 'replacement-recordings'
    try:
        root.rename(original_root)
    except PermissionError:
        # Windows may refuse the namespace change while its native lock file
        # is open. That actual OS barrier is preserved, not bypassed for a test.
        try:
            assert os.name == 'nt'
            assert (stage / 'capture.wav').read_bytes() == b'owned incomplete recording'
        finally:
            owner.close()
        assert owner.closed
        return
    root.mkdir()
    foreign = root / stage.name
    foreign.mkdir()
    (foreign / 'capture.wav').write_bytes(b'foreign replacement bytes')
    try:
        assert owner.close() is False
        assert (foreign / 'capture.wav').read_bytes() == b'foreign replacement bytes'
        assert (original_root / stage.name / 'capture.wav').read_bytes() == b'owned incomplete recording'
    finally:
        # Restore the owned path before the explicit cleanup retry; never
        # delete or overwrite the replacement directory.
        root.rename(replacement_root)
        original_root.rename(root)
        owner.close()
    assert (replacement_root / stage.name / 'capture.wav').read_bytes() == b'foreign replacement bytes'
    assert owner.closed and not stage.exists()


def test_unknown_files_in_private_stage_are_retained_for_review_not_recursively_deleted(tmp_path):
    root = tmp_path / 'recordings'
    root.mkdir()
    owner = recording._CaptureReservation(root)
    stage = owner.staging()
    (stage / 'capture.wav').write_bytes(b'incomplete original')
    (stage / 'unexpected.txt').write_bytes(b'synthetic foreign neighbor')
    try:
        assert owner.close()
        assert owner.cleanup_error
        assert (stage / 'capture.wav').read_bytes() == b'incomplete original'
        assert (stage / 'unexpected.txt').read_bytes() == b'synthetic foreign neighbor'
    finally:
        owner.close()


@pytest.fixture
def segmented_receipt(tmp_path):
    options = RecordingOptions(max_seconds=1, sample_rate=24000)
    identity = 'a' * 32
    path = tmp_path / (identity + '.wav')
    data = b'\x01\x02' * 240
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        writer.writeframes(data)
    value = {'schema': 'carr-recording/2', 'id': identity, 'filename': path.name,
        'title': 'Recorded take', 'created': '2026-11-27T00:00:00+00:00',
        'source': {'kind': 'microphone', 'backend': 'dshow', 'device_id': 'b' * 64, 'name': 'Selected input'},
        'ffmpeg_sha256': 'c' * 64, 'audio': RecordingService._audio(path, options, lambda: False),
        'limits': asdict(options), 'completion': 'stopped', 'timeline': recording._FRAME_NOTICE,
        'segments': [{'start_frame': 0, 'frames': 240, 'pcm_sha256': sha256(data).hexdigest(), 'ended_by': 'stopped'}],
        'monitoring': {'enabled': False, 'output_identity': None, 'submitted_frames': 0, 'dropped_frames': 0}}
    return path, value


@pytest.mark.parametrize('variant', ['v1', 'retake-v2', 'capture-v3', 'segmented-v2'])
def test_recording_receipt_variants_preserve_exact_passive_bytes(segmented_receipt, variant):
    import json
    path, segmented = segmented_receipt
    value = copy.deepcopy(segmented)
    if variant != 'segmented-v2':
        for key in ('segments', 'monitoring', 'timeline'):
            del value[key]
        value['schema'] = 'carr-recording/1'
    if variant == 'retake-v2':
        value.update(schema='carr-recording/2', retake={
            'origin_id': 'd' * 32, 'previous_id': 'd' * 32, 'previous_sha256': 'e' * 64})
    elif variant == 'capture-v3':
        value.update(schema='carr-recording/3', retake=None,
            capture={'parts': [{'frames': 240, 'pcm_sha256': segmented['segments'][0]['pcm_sha256']}],
                     'pause_count': 0, 'pcm_sha256': segmented['segments'][0]['pcm_sha256']})
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
    original = path.read_bytes()
    assert recording.validate_recording_receipt(value, recording_id=value['id']) is value
    recording.verify_recording_segments(path, value)
    assert json.dumps(value, ensure_ascii=False, sort_keys=True) == raw
    assert path.read_bytes() == original
    assert value['audio']['frames'] == 240 and value['created'] == '2026-11-27T00:00:00+00:00'


@pytest.mark.parametrize('change', [
    lambda value: value.update(retake=None),
    lambda value: value.update(capture={'parts': []}),
    lambda value: value.update(schema='carr-recording/3'),
    lambda value: value['segments'][0].update(start_frame=True),
    lambda value: value['segments'][0].update(start_frame=1),
    lambda value: value['segments'][0].update(frames=239),
    lambda value: value['segments'][0].update(pcm_sha256='unknown'),
    lambda value: value['segments'][0].update(path='/external.wav'),
    lambda value: value['monitoring'].update(enabled=1),
    lambda value: value['monitoring'].update(submitted_frames=True),
    lambda value: value['monitoring'].update(enabled=True, output_identity='a' * 64, submitted_frames=240, dropped_frames=1),
    lambda value: value['monitoring'].update(output_identity='a' * 64),
])
def test_segmented_receipt_refuses_mixed_schema_or_new_authority(segmented_receipt, change):
    _, value = segmented_receipt
    change(value)
    with pytest.raises(ValueError):
        recording.validate_recording_receipt(value, recording_id=value['id'])


def test_updated_whole_file_hash_cannot_hide_incoming_segment_mutation(segmented_receipt):
    path, value = segmented_receipt
    data = bytearray(path.read_bytes())
    data[-1] ^= 1
    path.write_bytes(data)
    value['audio']['sha256'] = sha256(data).hexdigest()
    with pytest.raises(ValueError, match='segment'):
        recording.verify_recording_segments(path, value)


@pytest.mark.parametrize('change', ['asset', 'text', 'source'])
def test_recording_reference_remains_bound_to_retained_original(segmented_receipt, change):
    _, value = segmented_receipt
    reference = recording.recording_reference(value)
    text = '[sound ' + reference['asset'] + ']\n'
    source = 'recording:' + value['id'] + ':' + value['audio']['sha256']
    if change == 'asset':
        reference['asset'] = '../external.wav'
    elif change == 'text':
        text += 'changed'
    else:
        source = 'recording:' + 'f' * 32 + ':' + value['audio']['sha256']
    with pytest.raises(ValueError):
        recording.validate_recording_reference(reference, original_text=text, source_id=source)


def test_recording_reference_copies_only_persisted_receipt(segmented_receipt):
    _, value = segmented_receipt
    source = {**value, 'path': '/historical/private/path.wav', 'monitor': {'error': 'observer-only'}}
    reference = recording.recording_reference(source)
    assert reference['receipt'] == value and 'path' not in reference['receipt']
    assert 'monitor' not in reference['receipt'] and source['path'].startswith('/historical')
    assert recording.validate_recording_reference(reference) is reference


@pytest.mark.parametrize('name,allowed', [('capture.wav', True), ('part.wav', True),
    ('segment-000.wav', True), ('segment-127.wav', True), ('segment-128.wav', False),
    ('../capture.wav', False), ('capture.wav.tmp', False), ('segment-1.wav', False)])
def test_only_closed_recording_stage_names_are_admitted(name, allowed):
    assert recording.is_recording_stage_name(name) is allowed


def test_foreign_recording_resource_scope_is_refused_before_native_capture(capture, tmp_path, monkeypatch):
    from carr_library.operations import ResourceBroker
    other = LibraryApp(tmp_path / 'other-library')
    capture.service.resource_broker = ResourceBroker.for_app(other.root)
    monkeypatch.setattr(recording, 'run_process', lambda *a, **k: pytest.fail('Foreign broker opened capture.'))
    with pytest.raises(ValueError, match='another library'):
        capture.service.capture(capture.device.id, options=capture.options)
    assert not list(capture.service.root.glob('*.wav'))
    assert not recording._CAPTURE.locked()


def test_inert_recovery_lists_final_and_empty_interrupted_originals_without_activation(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    service = RecordingService(app.root)
    orphan = service.root / ('d' * 32 + '.wav')
    orphan.write_bytes(b'Unfinalized opaque original')
    stage = service.root / '.pending-recording-abcdefgh'
    stage.mkdir()
    empty, part = stage / 'capture.wav', stage / 'segment-000.wav'
    empty.write_bytes(b'')
    part.write_bytes(b'Closed but unreceipted part')
    monkeypatch.setattr(RecordingService, '_runtime', lambda *a, **k: pytest.fail('Recovery selected runtime.'))
    monkeypatch.setattr(RecordingService, 'devices', lambda *a, **k: pytest.fail('Recovery selected device.'))
    monkeypatch.setattr(recording, 'run_process', lambda *a, **k: pytest.fail('Recovery launched a child.'))
    before = {p: p.read_bytes() for p in (orphan, empty, part)}
    assert recording.unverified_recording_files(app.root) == tuple(sorted(before))
    assert {p: p.read_bytes() for p in before} == before


@pytest.mark.parametrize('stage', [False, True])
def test_inert_recording_recovery_refuses_shared_originals(tmp_path, stage):
    app = LibraryApp(tmp_path / 'library')
    root = RecordingService(app.root).root
    if stage:
        root = root / '.pending-recording-abcdefgh'
        root.mkdir()
    path = root / ('capture.wav' if stage else 'a' * 32 + '.wav')
    path.write_bytes(b'Unverified original')
    external = tmp_path / 'shared.wav'
    os.link(path, external)
    try:
        with pytest.raises(ValueError):
            recording.unverified_recording_files(app.root)
        assert external.read_bytes() == path.read_bytes() == b'Unverified original'
    finally:
        external.unlink()


@pytest.mark.parametrize('kind', ['neighbor', 'segment-overflow', 'directory'])
def test_interrupted_recording_inventory_has_closed_artifact_names(tmp_path, kind):
    app = LibraryApp(tmp_path / 'library')
    stage = RecordingService(app.root).root / '.pending-recording-abcdefgh'
    stage.mkdir()
    path = stage / {'neighbor': 'private.txt', 'segment-overflow': 'segment-128.wav',
                    'directory': 'capture.wav'}[kind]
    path.mkdir() if kind == 'directory' else path.write_bytes(b'Foreign bytes')
    with pytest.raises(ValueError):
        recording.unverified_recording_files(app.root)
    assert path.exists()


def test_inert_recording_inventory_cancellation_preserves_originals(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    root = RecordingService(app.root).root
    path = root / ('a' * 32 + '.wav')
    path.write_bytes(b'Original remains')
    with pytest.raises(AudioCancelled, match='cancelled'):
        recording.unverified_recording_files(app.root, cancelled=lambda: True)
    assert path.read_bytes() == b'Original remains'


def test_inert_recording_inventory_refuses_replaced_namespace(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    root = RecordingService(app.root).root
    (root / ('a' * 32 + '.wav')).write_bytes(b'Original remains')
    retired = root.with_name('retired-recordings')
    actual, seen = recording.regular, []
    def replace_at_recheck(path, **options):
        if Path(path) == root:
            seen.append(path)
            if len(seen) == 2:
                root.rename(retired)
                root.mkdir()
                (root / 'foreign.txt').write_bytes(b'Foreign replacement')
        return actual(path, **options)
    monkeypatch.setattr(recording, 'regular', replace_at_recheck)
    with pytest.raises(ValueError, match='namespace changed'):
        recording.unverified_recording_files(app.root)
    assert (root / 'foreign.txt').read_bytes() == b'Foreign replacement'
    assert (retired / ('a' * 32 + '.wav')).read_bytes() == b'Original remains'


@pytest.mark.parametrize('budget', ['file', 'aggregate'])
def test_inert_recording_recovery_has_finite_byte_allowances(tmp_path, monkeypatch, budget):
    from types import SimpleNamespace
    app = LibraryApp(tmp_path / 'library')
    root = RecordingService(app.root).root
    paths = [root / (f'{index:032x}' + '.wav') for index in range(1 if budget == 'file' else 17)]
    for path in paths:
        path.write_bytes(b'Opaque original')
    original = recording.regular
    def observed_size(path, **options):
        info = original(path, **options)
        if Path(path) in paths:
            return SimpleNamespace(st_size=2 * 1024**3 + (budget == 'file'))
        return info
    monkeypatch.setattr(recording, 'regular', observed_size)
    with pytest.raises(ValueError, match='byte allowance'):
        recording.unverified_recording_files(app.root)
    assert all(path.read_bytes() == b'Opaque original' for path in paths)



def test_inert_recording_recovery_keeps_every_backup_admitted_stage_visible(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    root = RecordingService(app.root).root
    stage = root / '.pending-recording-Retained-take_2'
    stage.mkdir()
    empty, part = stage / 'capture.wav', stage / 'segment-127.wav'
    empty.write_bytes(b'')
    part.write_bytes(b'Inert retained segment, not decoded')
    monkeypatch.setattr(RecordingService, '_runtime', lambda *a, **k: pytest.fail('Recovery selected runtime.'))
    monkeypatch.setattr(recording, 'run_process', lambda *a, **k: pytest.fail('Recovery launched a child.'))
    before = {path: path.read_bytes() for path in (empty, part)}
    assert recording.unverified_recording_files(app.root) == tuple(sorted(before))
    assert {path: path.read_bytes() for path in before} == before
