"""Actual local FFmpeg encode/decode, immutable inputs and resumable batches."""
from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import threading
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import media_conversion as store, media_worker as worker
from carr_library.audio.capture_process import run_process
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
from carr_library.audio.jobs import atomic_json, read_json
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import (AudioStream, ConversionAllowance, ConversionPreset,
    MediaChoice, output_name, validate_definition, validate_presets, validate_receipt)
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.facade import OperationFacade
from carr_library.operations.models import ResourceLimits


def wav(path, *, value=1000, seconds=.2, rate=24000):
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        output.writeframes(struct.pack('<h', value) * round(seconds * rate))
    return path


@pytest.fixture
def environment(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic media tests')
    ffmpeg = resolve_ffmpeg()
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    source = wav(tmp_path / 'Original Україна Ω.wav')
    return app, service, source, broker


def prepared(environment, *, preset=None, sources=None, allowance=None):
    _, service, source, _ = environment
    inspected = service.inspect(sources or [source])
    choices = [MediaChoice(value, value.streams[0].index, preset or ConversionPreset()) for value in inspected]
    return service.prepare(choices, allowance=allowance or ConversionAllowance(disk_bytes=32 * 1024**2))


@pytest.mark.parametrize('fault', ['normal', 'stop', 'deadline', 'retired-library', 'release-error'])
def test_res08_inspect_settles_after_resource_release(environment, tmp_path, monkeypatch, fault):
    """A completed probe must not deliver after Stop or library retirement in cleanup."""
    from carr_library.operations.broker import ResourceLease

    app, service, source, broker = environment
    second = wav(tmp_path / 'Другий Ω.wav', value=3000)
    originals = [path.read_bytes() for path in (source, second)]
    root = app.root
    retired = root.with_name('Retired library Ω')
    database = (root / 'library.sqlite').read_bytes()
    stopped = threading.Event()
    deadline = TimeoutError('Controlled deadline after resource release')
    cleanup_error = OSError(errno.EIO, 'Controlled inspection resource release failure')
    release = ResourceLease.release
    released, progress = [], []

    def observed_release(lease):
        release(lease)
        if not lease.operation_id.startswith('media:inspect:') or released:
            return
        assert lease._released and not lease._lock.held
        released.append(lease.operation_id)
        if fault == 'stop':
            stopped.set()
        elif fault == 'retired-library':
            root.rename(retired)
            root.mkdir()
        elif fault == 'release-error':
            raise cleanup_error

    def cancelled():
        if fault == 'deadline' and released:
            raise deadline
        return stopped.is_set()

    value, error = None, None
    try:
        with monkeypatch.context() as patch:
            patch.setattr(ResourceLease, 'release', observed_release)
            try:
                value = service.inspect([source, second], cancelled=cancelled,
                    progress=lambda done, total, state: progress.append((done, total)))
            except Exception as exc:
                error = exc
    finally:
        if retired.exists():
            assert not list(root.iterdir())
            root.rmdir()
            retired.rename(root)
    assert len(released) == 1 and progress == [(1, 2), (2, 2)]
    assert broker.snapshot()['leases'] == []
    assert (root / 'library.sqlite').read_bytes() == database
    assert service.jobs() == ()
    assert [path.read_bytes() for path in (source, second)] == originals

    # Retry through a new ordinary application/service, then use the fresh
    # inspections to prepare, encode, reopen and export the exact two inputs.
    del app, service
    reopened_app = LibraryApp(root)
    reopened = MediaConversionService(reopened_app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    inspections = reopened.inspect([source, second])
    assert len(inspections) == 2
    assert [i.sha256 for i in inspections] == [hashlib.sha256(raw).hexdigest() for raw in originals]
    preset = ConversionPreset(sample_rate=24000, channels=1)
    job = reopened.prepare([MediaChoice(i, i.streams[0].index, preset) for i in inspections],
                           allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    assert reopened.run(job)['completed'] == 2
    fresh = MediaConversionService(LibraryApp(root).root, ffmpeg=resolve_ffmpeg(), broker=broker)
    result = fresh.verify(job)
    assert result['status'] == 'complete' and result['completed'] == 2
    destination = fresh.export(job, tmp_path / 'Готовий Ω експорт')
    for row in result['outputs']:
        assert hashlib.sha256((destination / row['path']).read_bytes()).hexdigest() == row['sha256']
    assert [path.read_bytes() for path in (source, second)] == originals
    assert broker.snapshot()['leases'] == []

    if fault == 'normal':
        assert error is None and value == inspections
    else:
        assert value is None
        if fault == 'stop':
            assert isinstance(error, InterruptedError)
        elif fault == 'deadline':
            assert error is deadline
        elif fault == 'retired-library':
            assert isinstance(error, ValueError) and 'library has changed' in str(error)
        else:
            assert error is cleanup_error


@pytest.mark.parametrize('format,bits', [('wav', 16), ('wav', 24), ('aiff', 16), ('aiff', 24),
    ('flac', 16), ('flac', 24), ('mp3', 16), ('ogg', 16), ('opus', 16), ('m4a', 16),
    ('m4b', 16), ('aac', 16), ('wma', 16)], ids=['wav16', 'wav24', 'aiff16', 'aiff24',
    'flac16', 'flac24', 'mp3', 'ogg', 'opus', 'm4a', 'm4b', 'aac', 'wma'])
def test_actual_formats_decode_and_export_without_altering_original(environment, tmp_path, format, bits):
    _, service, original, broker = environment
    before = original.read_bytes()
    job_id = prepared(environment, preset=ConversionPreset(format=format, pcm_bits=bits,
        title='Synthetic title Україна', artist='Synthetic author', album='Synthetic album'))
    assert service.jobs()[0]['status'] == 'prepared'
    assert service.run(job_id)['completed'] == 1
    summary = service.verify(job_id)
    assert summary['completed'] == 1 and summary['outputs'][0]['decoded_frames'] > 0
    assert summary['outputs'][0]['sample_rate'] == 48000 and summary['outputs'][0]['channels'] == 2
    definition = service.definition(job_id)
    output = service.root / job_id / 'results/000001' / summary['outputs'][0]['path']
    assert hashlib.sha256(output.read_bytes()).hexdigest() == summary['outputs'][0]['sha256']
    destination = service.export(job_id, tmp_path / 'reviewed export')
    assert (destination / output.name).read_bytes() == output.read_bytes()
    receipt = json.loads((destination / 'media-export.json').read_text(encoding='utf-8'))
    assert str(original) not in json.dumps(receipt) and definition['inputs'][0]['origin'] == str(original)
    assert original.read_bytes() == before
    assert broker.snapshot()['leases'] == []
    with pytest.raises(FileExistsError):
        service.export(job_id, destination)


def test_actual_video_extraction_uses_explicit_selected_audio_stream(environment, tmp_path):
    _, service, _, broker = environment
    one, two = wav(tmp_path / 'quiet.wav', value=1000, seconds=1), wav(tmp_path / 'loud.wav', value=12000, seconds=1)
    video = tmp_path / 'Two audio tracks Україна.mkv'
    run_process([str(resolve_ffmpeg()), '-hide_banner', '-nostdin', '-v', 'error', '-n',
        '-f', 'lavfi', '-i', 'color=c=black:s=16x16:r=1:d=1', '-i', str(one), '-i', str(two),
        '-map', '0:v:0', '-map', '1:a:0', '-map', '2:a:0', '-c:v', 'ffv1', '-c:a', 'pcm_s16le',
        '-metadata:s:a:0', 'title=First quiet track', '-metadata:s:a:1', 'title=Second loud track', str(video)],
        budget=AudioBudget(timeout=15, max_output_bytes=1024**2), owned_tree=True, watch=(video,))
    inspected = service.inspect([video])[0]
    assert inspected.has_video and len(inspected.streams) == 2
    assert inspected.streams[1].title == 'Second loud track'
    preset = ConversionPreset(sample_rate=24000, channels=1)
    job_id = service.prepare([MediaChoice(inspected, inspected.streams[1].index, preset)],
                             allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    service.run(job_id)
    result = service.verify(job_id)['outputs'][0]
    with wave.open(str(service.root / job_id / 'results/000001' / result['path']), 'rb') as output:
        data = output.readframes(output.getnframes())
    with wave.open(str(two), 'rb') as expected:
        assert data == expected.readframes(expected.getnframes())
    assert broker.snapshot()['leases'] == []
    with pytest.raises(ValueError, match='audio stream'):
        MediaChoice(inspected, 0, preset)  # This is the real video stream index.


def test_cancellation_between_items_preserves_first_output_and_resumes_only_pending(environment, monkeypatch, tmp_path):
    _, service, source, broker = environment
    second = wav(tmp_path / 'Other original.wav', value=2400)
    job_id = prepared(environment, sources=[source, second])
    cancel = threading.Event()
    def progress(done, total, state):
        if done == 1:
            cancel.set()
    with pytest.raises(InterruptedError):
        service.run(job_id, cancelled=cancel.is_set, progress=progress)
    first = service.verify(job_id)
    assert first['completed'] == 1 and first['status'] == 'cancelled'
    output = service.root / job_id / 'results/000001' / first['outputs'][0]['path']
    before = output.stat().st_ino, output.read_bytes()
    source.unlink(); second.unlink()
    called = []
    actual = worker.convert_item
    def observed(job, definition, row, *args, **kwargs):
        called.append(row['index'])
        return actual(job, definition, row, *args, **kwargs)
    monkeypatch.setattr(worker, 'convert_item', observed)
    assert service.run(job_id)['completed'] == 2
    assert called == [2] and (output.stat().st_ino, output.read_bytes()) == before
    assert broker.snapshot()['leases'] == []


def test_current_run_pause_control_is_acknowledged_without_reusing_old_control(environment):
    app, service, _, broker = environment
    job_id = prepared(environment)
    seen = []
    def progress(done, total, state):
        if not seen:
            view = OperationFacade(app, broker=broker).get('media', job_id)
            assert view.live and view.controls == ('pause', 'cancel')
            service.control(job_id, 'pause')
            seen.append(True)
    with pytest.raises(InterruptedError):
        service.run(job_id, progress=progress)
    assert service.verify(job_id)['status'] == 'paused'
    assert service.run(job_id)['status'] == 'complete'
    assert OperationFacade(app).get('media', job_id).controls == ()
    assert broker.snapshot()['leases'] == []


def test_cancel_after_last_publication_reports_durable_completion(environment):
    _, service, _, _ = environment
    job_id = prepared(environment)
    cancel = threading.Event()
    assert service.run(job_id, cancelled=cancel.is_set,
        progress=lambda done, total, state: cancel.set() if done == total else None)['status'] == 'complete'
    assert service.verify(job_id)['completed'] == 1


@pytest.mark.parametrize('when', ['after-inspection', 'after-preparation'])
def test_changed_input_bytes_are_refused_before_new_output(environment, when):
    _, service, source, broker = environment
    inspected = service.inspect([source])[0]
    if when == 'after-inspection':
        source.write_bytes(source.read_bytes()[:-2] + b'\x01\x09')
        with pytest.raises((ValueError, RuntimeError)):
            service.prepare([MediaChoice(inspected, 0)], allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
        assert not service.jobs()
    else:
        job_id = service.prepare([MediaChoice(inspected, 0)], allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
        owned = service.root / job_id / 'inputs/000001.media'
        owned.write_bytes(owned.read_bytes()[:-2] + b'\x01\x09')
        with pytest.raises(ValueError, match='checksum'):
            service.run(job_id)
        assert not list((service.root / job_id / 'results').iterdir())
    assert broker.snapshot()['leases'] == []


def test_matching_result_after_directory_sync_failure_is_resynced_before_resume(environment, monkeypatch):
    _, service, _, _ = environment
    job_id = prepared(environment)
    published = store.publish_noreplace
    def fail_after_move(source, target, **options):
        result = published(source, target, **options)
        if Path(target).parent.name == 'results':
            raise OSError('Synthetic post-move directory flush failure')
        return result
    with monkeypatch.context() as patch:
        patch.setattr(store, 'publish_noreplace', fail_after_move)
        with pytest.raises(OSError, match='post-move'):
            service.run(job_id)
    assert service.verify(job_id)['completed'] == 1
    original = store._sync_directory
    synced = []
    def sync(path):
        synced.append(Path(path).name)
        return original(path)
    monkeypatch.setattr(store, '_sync_directory', sync)
    monkeypatch.setattr(worker, 'convert_item', lambda *a, **k: pytest.fail('Completed output was encoded again.'))
    assert service.run(job_id)['status'] == 'complete' and 'results' in synced


@pytest.mark.parametrize('point', ['worker', 'accepted-output', 'complete', 'cancel'])
def test_failed_settlement_preserves_primary_error_and_verified_resume(environment, monkeypatch, tmp_path, point):
    _, service, source, broker = environment
    second = wav(tmp_path / 'Second retained source.wav', value=2400)
    job_id = prepared(environment, sources=[source, second])
    primary = (TimeoutError('Synthetic media worker deadline') if point == 'worker' else
               OSError(errno.ENOSPC, 'Synthetic primary checkpoint failure'))
    settlement = OSError(errno.EIO, 'Synthetic checkpoint settlement failure')
    save, convert = service._save, worker.convert_item
    cancelled = threading.Event()
    stopped = []

    def fail_save(job, definition, status, count, run_id, message):
        if status in ('failed', 'cancelled'):
            stopped.append(status)
            raise settlement
        if (point == 'accepted-output' and status == 'running' and count == 1
                or point == 'complete' and status == 'complete'):
            raise primary
        return save(job, definition, status, count, run_id, message)

    def fail_worker(job, definition, row, *args, **kwargs):
        if point == 'worker' and row['index'] == 2:
            raise primary
        return convert(job, definition, row, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(service, '_save', fail_save)
        patch.setattr(worker, 'convert_item', fail_worker)
        with pytest.raises(Exception) as caught:
            service.run(job_id, cancelled=cancelled.is_set,
                progress=lambda done, total, state: cancelled.set() if point == 'cancel' and done == 1 else None)
    if point == 'cancel':
        assert isinstance(caught.value, InterruptedError)
        assert stopped == ['cancelled']
    else:
        assert caught.value is primary
        assert stopped == ['failed']
    assert any('Could not settle media checkpoint: OSError' in note
               for note in getattr(caught.value, '__notes__', []))
    assert caught.value is not settlement
    assert broker.snapshot()['leases'] == []
    job = service.root / job_id
    assert not list(job.glob('.work-*'))
    durable = read_json(job / 'job.json')
    assert durable['status'] == 'running'  # The failed status write was never committed.
    assert durable['completed'] == (0 if point == 'accepted-output' else 2 if point == 'complete' else 1)
    retained = service.verify(job_id)
    assert retained['completed'] == (2 if point == 'complete' else 1)
    first = job / 'results/000001' / retained['outputs'][0]['path']
    before = first.stat().st_ino, first.read_bytes()
    source.unlink()
    second.unlink()
    resumed = []

    def observe(job, definition, row, *args, **kwargs):
        resumed.append(row['index'])
        return convert(job, definition, row, *args, **kwargs)

    monkeypatch.setattr(worker, 'convert_item', observe)
    assert service.run(job_id)['status'] == 'complete'
    assert resumed == ([] if point == 'complete' else [2])
    assert (first.stat().st_ino, first.read_bytes()) == before
    assert service.verify(job_id)['completed'] == 2
    assert broker.snapshot()['leases'] == []


def test_pending_family_cleanup_keeps_staging_and_resource_lease_alive(environment, monkeypatch):
    _, service, _, broker = environment
    job_id = prepared(environment)
    closed = []
    class Owner:
        quiescent_event = threading.Event()
        def close(self):
            assert list((service.root / job_id).glob('.work-*'))
            assert len(broker.snapshot()['leases']) == 1
            closed.append(True)
            self.quiescent_event.set()
    original = worker.run_process
    def refused(command, **options):
        if '-map' in command:
            raise AudioCleanupPending('Synthetic retained native owner', cleanup_owner=Owner())
        return original(command, **options)
    monkeypatch.setattr(worker, 'run_process', refused)
    with pytest.raises(AudioCleanupPending):
        service.run(job_id)
    assert closed and not list((service.root / job_id).glob('.work-*'))
    assert broker.snapshot()['leases'] == []


def test_verified_output_changed_before_receipt_publication_is_refused(environment, monkeypatch):
    _, service, _, _ = environment
    job_id = prepared(environment)
    actual = worker.convert_item
    def changed(*args, **kwargs):
        result = actual(*args, **kwargs)
        path = args[3] / result['path']
        path.write_bytes(path.read_bytes()[:-2] + b'\x12\x34')
        return result
    monkeypatch.setattr(worker, 'convert_item', changed)
    with pytest.raises(ValueError, match='checksum'):
        service.run(job_id)
    assert not list((service.root / job_id / 'results').iterdir())


def test_shared_item_deadline_includes_all_probe_and_decode_steps(environment, monkeypatch):
    _, service, _, broker = environment
    job_id = prepared(environment, allowance=ConversionAllowance(disk_bytes=32 * 1024**2, timeout_seconds=1))
    ticks = [0]
    actual = worker._run
    def consumed(command, **options):
        result = actual(command, **options)
        ticks[0] += 600_000_000
        return result
    monkeypatch.setattr(worker.time, 'perf_counter_ns', lambda: ticks[0])
    monkeypatch.setattr(worker, '_run', consumed)
    with pytest.raises(TimeoutError):
        service.run(job_id)
    assert not list((service.root / job_id / 'results').iterdir())
    assert broker.snapshot()['leases'] == []


def test_metadata_presets_are_inert_typed_and_never_overwrite(environment):
    _, service, _, _ = environment
    preset = ConversionPreset(format='flac', pcm_bits=24, title='Reviewed title')
    service.save_preset('Lossless Україна', preset)
    assert service.presets()['Lossless Україна'] == preset.to_dict()
    with pytest.raises(FileExistsError):
        service.save_preset('Lossless Україна', ConversionPreset())
    with pytest.raises(ValueError):
        service.save_preset('LOSSLESS УКРАЇНА', ConversionPreset())
    with pytest.raises(ValueError):
        ConversionPreset.from_dict(dict(preset.to_dict(), arguments='-f lavfi'))


@pytest.mark.parametrize('field,value', [('channels', True), ('sample_rate', 12345), ('pcm_bits', 32),
    ('bitrate_kbps', 0), ('format', 'http'), ('title', 'line\nbreak')],
    ids=['boolean-channels', 'unknown-rate', 'unsupported-depth', 'zero-bitrate', 'url-format', 'control-tag'])
def test_invalid_encoding_fields_are_rejected(field, value):
    with pytest.raises(ValueError):
        ConversionPreset(**{field: value})


@pytest.mark.parametrize('format', ['wma', 'opus'])
def test_native_codec_rate_is_an_explicit_choice(format):
    with pytest.raises(ValueError, match='48000'):
        ConversionPreset(format=format, sample_rate=96000)


def test_playlist_and_video_without_audio_are_not_silent_audio_defaults(environment, tmp_path):
    _, service, source, broker = environment
    playlist = tmp_path / 'unselected local reference.m3u'
    playlist.write_text('#EXTM3U\n' + str(source) + '\n', encoding='utf-8')
    with pytest.raises((ValueError, RuntimeError)):
        service.inspect([playlist])
    assert broker.snapshot()['leases'] == []


def test_source_link_is_not_imported_as_an_independent_original(environment, tmp_path):
    _, service, source, _ = environment
    alias = tmp_path / 'aliased.wav'
    os.link(source, alias)
    with pytest.raises(ValueError):
        service.inspect([source])


def test_readonly_output_verification_does_not_require_the_optional_runtime(environment, monkeypatch):
    _, service, _, _ = environment
    job_id = prepared(environment)
    service.run(job_id)
    service.ffmpeg = '/not-installed/ffmpeg'
    monkeypatch.setattr(worker, 'run_process', lambda *a, **k: pytest.fail('Readonly verification launched a processor.'))
    assert service.verify(job_id)['completed'] == 1


def test_export_carries_the_parent_selected_before_a_later_native_confirmation(environment, tmp_path):
    _, service, _, _ = environment
    job_id = prepared(environment)
    service.run(job_id)
    parent = tmp_path / 'chosen-parent'
    parent.mkdir()
    info = parent.stat()
    approved = (info.st_dev, info.st_ino)
    parent.rename(tmp_path / 'former-parent')
    parent.mkdir()
    with pytest.raises(ValueError, match='reviewed export parent'):
        service.export(job_id, parent / 'new-export', parent_identity=approved)
    assert not list(parent.iterdir())
    assert service.verify(job_id)['status'] == 'complete'


def test_truncated_source_is_not_published_and_verified_prefix_is_reusable(environment, tmp_path, monkeypatch):
    _, service, source, broker = environment
    damaged = wav(tmp_path / 'Truncated Україна.wav', seconds=1)
    data = damaged.read_bytes()
    damaged.write_bytes(data[:len(data) // 2])
    # The header can be inspected despite a truncated PCM payload.
    job_id = prepared(environment, sources=[source, damaged])
    with pytest.raises(RuntimeError, match='Local audio worker failed'):
        service.run(job_id)
    summary = service.verify(job_id)
    assert summary['completed'] == 1 and summary['status'] == 'failed'
    root = service.root / job_id
    output = root / 'results/000001' / summary['outputs'][0]['path']
    before = output.read_bytes()
    assert not (root / 'results/000002').exists()
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []
    called = []
    actual = worker.convert_item

    def observed(job, definition, row, *args, **kwargs):
        called.append(row['index'])
        return actual(job, definition, row, *args, **kwargs)

    monkeypatch.setattr(worker, 'convert_item', observed)
    with pytest.raises(RuntimeError, match='Local audio worker failed'):
        service.run(job_id)
    assert called == [2] and output.read_bytes() == before
    assert service.verify(job_id)['completed'] == 1
    assert not (root / 'results/000002').exists()
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []


def test_corrupt_encoded_pcm_is_rejected_during_full_decode(environment, monkeypatch):
    _, service, _, broker = environment
    job_id = prepared(environment)
    actual = worker._run

    def corrupt_after_encode(command, **options):
        result = actual(command, **options)
        if '-progress' in command:
            output = Path(command[-1])
            data = output.read_bytes()
            output.write_bytes(data[:len(data) // 2])
        return result

    monkeypatch.setattr(worker, '_run', corrupt_after_encode)
    with pytest.raises(RuntimeError, match='Local audio worker failed'):
        service.run(job_id)
    summary = service.verify(job_id)
    assert summary['completed'] == 0 and summary['status'] == 'failed'
    root = service.root / job_id
    assert not list((root / 'results').iterdir())
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []


def _rf64_wave_fixture(signature, *, cut=0, size=65536, outer=None, raw_size=0xffffffff, junk=b'abc'):
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    pad = b'JUNK' + struct.pack('<I', len(junk)) + junk + b'\0' * (len(junk) & 1)
    payload = struct.pack('<h', 1234) * ((65536-cut)//2)
    data = b'data' + struct.pack('<I', raw_size) + payload
    ds = struct.pack('<QQQI', 0, size, size//2, 0)
    result = signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds)) + ds + fmt + pad + data
    return result[:20] + struct.pack('<Q', len(result)-8 if outer is None else outer) + result[28:]


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('cut', [4096, 8192, 16384, 32768, 61440])
def test_rf64_truncated_data_extent(tmp_path, signature, cut):
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(_rf64_wave_fixture(signature, cut=cut))
    original = source.read_bytes()
    with source.open('rb') as stream:
        stream.seek(7)
        with pytest.raises(worker.AudioError, match='declared WAVE chunk is truncated'):
            worker.check_declared_extent(stream, 'wav')
        assert stream.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('size', [65536, 0, 0xffffffffffffffff])
def test_rf64_valid_or_unknown_extent(tmp_path, signature, size):
    source = tmp_path / 'valid.wav'
    source.write_bytes(_rf64_wave_fixture(signature, size=size))
    with source.open('rb') as stream:
        stream.seek(5)
        assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 5


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
def test_rf64_extent_cancel_restores_position(tmp_path, signature):
    source = tmp_path / 'cancel.wav'
    source.write_bytes(_rf64_wave_fixture(signature))
    with source.open('rb') as stream:
        stream.seek(9)
        with pytest.raises(InterruptedError):
            worker.check_declared_extent(stream, 'wav', cancelled=lambda: True)
        assert stream.tell() == 9


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
def test_rf64_finite_data_header(tmp_path, signature):
    source = tmp_path / 'finite.wav'
    source.write_bytes(_rf64_wave_fixture(signature, cut=4096, raw_size=65536))
    with source.open('rb') as stream:
        with pytest.raises(worker.AudioError, match='declared WAVE chunk is truncated'):
            worker.check_declared_extent(stream, 'wav')


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('format', ['mp3', 'm4a'])
def test_rf64_truncated_source_cannot_publish(environment, tmp_path, signature, format):
    _, service, _, broker = environment
    source = tmp_path / 'Truncated Україна Ω.wav'
    original = _rf64_wave_fixture(signature, cut=4096)
    source.write_bytes(original)
    job_id = prepared(environment, sources=[source], preset=ConversionPreset(format=format))
    with pytest.raises(RuntimeError, match='declared WAVE chunk is truncated'):
        service.run(job_id)
    summary = service.verify(job_id)
    assert summary['completed'] == 0 and summary['status'] == 'failed'
    root = service.root / job_id
    assert not list((root / 'results').iterdir())
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []
    assert source.read_bytes() == original


def _riff_chunk(name, data, order, *, size=None, padding=True):
    return name + (len(data) if size is None else size).to_bytes(4, order) + data + (
        b'\0' if padding and len(data) % 2 else b'')


def _riff_wave(order, chunks, *, outer=None):
    body = b'WAVE' + b''.join(chunks)
    return (b'RIFF' if order == 'little' else b'RIFX') + (
        len(body) if outer is None else outer).to_bytes(4, order) + body


def _riff_format(order):
    return _riff_chunk(b'fmt ', struct.pack(('<' if order == 'little' else '>') + 'HHIIHH',
        1, 1, 16000, 32000, 2, 16), order)


@pytest.mark.parametrize('order', ['little', 'big'])
@pytest.mark.parametrize('removed', [4096, 8192, 16384, 32768, 61440])
def test_finite_data_extent_rejects_complete_packet_prefix(tmp_path, order, removed):
    source = tmp_path / 'Україна.wav'
    source.write_bytes(_riff_wave(order, [_riff_format(order), _riff_chunk(b'JUNK', b'abc', order),
        _riff_chunk(b'data', b'\x11\x00' * ((65536 - removed) // 2), order, size=65536)]))
    with source.open('rb') as stream:
        stream.seek(5)
        with pytest.raises(worker.AudioError, match='WAVE chunk is truncated'):
            worker.check_declared_extent(stream, 'wav')
        assert stream.tell() == 5


@pytest.mark.parametrize('order', ['little', 'big'])
@pytest.mark.parametrize('unknown', [None, 0, 0xffffffff])
def test_finite_and_streaming_data_controls(tmp_path, order, unknown):
    source = tmp_path / 'valid.wav'
    source.write_bytes(_riff_wave(order, [_riff_format(order), _riff_chunk(b'JUNK', b'abc', order),
        _riff_chunk(b'data', b'\x11\x00' * 8192, order, size=unknown)]))
    with source.open('rb') as stream:
        stream.seek(7)
        assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7


def test_odd_terminal_unpadded_data_is_admitted(tmp_path):
    source = tmp_path / 'odd.wav'
    source.write_bytes(_riff_wave('little', [_riff_format('little'),
        _riff_chunk(b'data', b'abc', 'little', padding=False)]))
    with source.open('rb') as stream:
        worker.check_declared_extent(stream, 'wav')


def test_cancellation_during_chunk_navigation_restores_cursor(tmp_path):
    source = tmp_path / 'stop.wav'
    source.write_bytes(_riff_wave('little', [_riff_format('little'), _riff_chunk(b'JUNK', b'abc', 'little'),
        _riff_chunk(b'data', b'\0' * 128, 'little')]))
    checks = iter((False, True))
    with source.open('rb') as stream:
        stream.seek(9)
        with pytest.raises(InterruptedError):
            worker.check_declared_extent(stream, 'wav', cancelled=lambda: next(checks))
        assert stream.tell() == 9


@pytest.mark.parametrize('format', ['mp3', 'm4a'])
def test_finite_wave_data_extent_prevents_lossy_publication(environment, tmp_path, format, request):
    _, service, _, broker = environment
    damaged = tmp_path / 'Пошкоджено.wav'
    damaged.write_bytes(_riff_wave('little', [_riff_format('little'),
        _riff_chunk(b'data', b'\x11\x00' * 16384, 'little', size=65536)]))
    original = damaged.read_bytes()
    job_id = prepared(environment, sources=[damaged], preset=ConversionPreset(format=format))
    # Observe the actual durable product result even if the expected refusal
    # assertion fails. This finalizer never changes inputs, Stop callbacks or
    # the original service/assertion sequence, and cannot mask the primary fail.
    def observe_publication():
        try:
            actual = service.verify(job_id)
            root = service.root / job_id
            files = []
            for path in sorted((root / 'results').rglob('*')):
                if path.is_file():
                    raw = path.read_bytes()
                    files.append({'path': path.relative_to(root).as_posix(),
                                  'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
            value = {'format': format, 'source_bytes': len(original),
                     'source_sha256': hashlib.sha256(original).hexdigest(),
                     'declared_pcm_bytes': 65536, 'physical_pcm_bytes': 32768,
                     'source_sample_rate': 16000, 'source_channels': 1, 'source_sample_width': 2,
                     'status': actual['status'], 'completed': actual['completed'],
                     'outputs': actual.get('outputs', []), 'published_files': files,
                     'work_entries': sorted(path.name for path in root.glob('.work-*')),
                     'lease_count': len(broker.snapshot()['leases']),
                     'original_unchanged': damaged.read_bytes() == original}
        except Exception as error:
            value = {'format': format, 'observation_error_type': type(error).__name__}
        request.node.user_properties.append(('res08_riff_production_observation', json.dumps(value, sort_keys=True)))

    request.addfinalizer(observe_publication)
    with pytest.raises(RuntimeError, match='WAVE chunk is truncated'):
        service.run(job_id)
    summary = service.verify(job_id)
    assert summary['completed'] == 0 and summary['status'] == 'failed'
    root = service.root / job_id
    assert not list((root / 'results').iterdir())
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []
    assert damaged.read_bytes() == original


@pytest.mark.parametrize('point', ['entry', 'inventory', 'preflight', 'retention', 'progress'])
def test_prepare_stop_preserves_existing_jobs_and_releases_resources(environment, monkeypatch, point):
    """Actual service and files; only the timing of the Stop request is injected."""
    _, service, source, broker = environment
    before = source.read_bytes()
    existing = [prepared(environment) for _ in range(3)] if point == 'inventory' else []
    previous = service.jobs()
    previous_definitions = {
        job: (service.root / job / 'definition.json').read_bytes() for job in existing
    }
    selected = service.inspect([source])[0]
    preset = ConversionPreset(format='ogg' if point == 'preflight' else 'wav')
    choice = MediaChoice(selected, selected.streams[0].index, preset)
    stop = threading.Event()
    reads, stages = [], []
    original_read = store.read_definition
    original_preflight = worker.preflight_vorbis_choices
    original_stage = store.tempfile.mkdtemp
    original_publish = store.publish_new

    def observed_read(job):
        value = original_read(job)
        reads.append(job)
        if point == 'inventory':
            stop.set()
        return value

    def observed_preflight(*args, **kwargs):
        original_preflight(*args, **kwargs)
        if point == 'preflight':
            stop.set()

    def observed_stage(*args, **kwargs):
        if kwargs.get('prefix') == '.prepare-':
            stages.append(True)
        return original_stage(*args, **kwargs)

    def observed_publish(*args, **kwargs):
        result = original_publish(*args, **kwargs)
        if point == 'retention':
            stop.set()
        return result

    def progress(done, total, state):
        if point == 'progress':
            stop.set()

    with monkeypatch.context() as patch:
        patch.setattr(store, 'read_definition', observed_read)
        patch.setattr(worker, 'preflight_vorbis_choices', observed_preflight)
        patch.setattr(store.tempfile, 'mkdtemp', observed_stage)
        patch.setattr(store, 'publish_new', observed_publish)
        if point == 'entry':
            stop.set()
        with pytest.raises(InterruptedError):
            service.prepare([choice], allowance=ConversionAllowance(disk_bytes=32 * 1024**2),
                            cancelled=stop.is_set, progress=progress)

    if point == 'inventory':
        assert len(reads) == 1
    assert len(stages) == (1 if point in ('retention', 'progress') else 0)
    assert service.jobs() == previous
    assert not list(service.root.glob('.prepare-*'))
    assert broker.snapshot()['leases'] == []
    assert source.read_bytes() == before
    for job, data in previous_definitions.items():
        assert (service.root / job / 'definition.json').read_bytes() == data

    # Cancelled preparation must not poison the subsequent normal run.
    new_job = service.prepare([choice], allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    assert service.run(new_job)['status'] == 'complete'
    assert service.verify(new_job)['completed'] == 1
    assert broker.snapshot()['leases'] == []
    assert source.read_bytes() == before


def _res08_disk_budget(service, definition, monkeypatch, available, *, before=None):
    """Constrain the requested reservation without replacing the real broker."""
    actual = service._admission
    calls = []

    @contextmanager
    def admitted(operation_id, **options):
        disk = options.get('disk', 0)
        calls.append(disk)
        assert bool(disk) == (options.get('disk_path') is not None)
        if before is not None:
            before(len(calls))
        if disk > available:
            raise OSError('Synthetic remaining reservation capacity exceeded')
        with actual(operation_id, **options) as lease:
            yield lease

    monkeypatch.setattr(service, '_admission', admitted)
    return calls


@pytest.mark.parametrize('mode', ['partial', 'complete', 'unacknowledged'])
def test_res08_resume_reserves_only_future_audio(environment, monkeypatch, tmp_path, mode):
    _, service, source, broker = environment
    if mode == 'partial':
        job_id = prepared(environment, sources=[source, wav(tmp_path / 'Second Ω.wav', value=2000)])
        stop = threading.Event()
        with pytest.raises(InterruptedError):
            service.run(job_id, cancelled=stop.is_set,
                        progress=lambda done, total, state: stop.set() if done == 1 else None)
    else:
        job_id = prepared(environment)
        if mode == 'complete':
            service.run(job_id)
        else:
            publish = store.publish_noreplace
            def interrupted_after_publish(source, target, **options):
                result = publish(source, target, **options)
                if Path(target).parent.name == 'results':
                    raise OSError('Synthetic publication before acknowledgement')
                return result
            with monkeypatch.context() as patch:
                patch.setattr(store, 'publish_noreplace', interrupted_after_publish)
                with pytest.raises(OSError, match='publication before acknowledgement'):
                    service.run(job_id)
            assert service.jobs()[0]['completed'] == 0
    definition = service.definition(job_id)
    initial = service.verify(job_id)
    assert initial['completed'] == 1
    receipt = initial['outputs'][0]
    output = service.root / job_id / 'results/000001' / receipt['path']
    original = output.stat().st_ino, output.read_bytes()
    full = definition['allowance']['disk_bytes'] - sum(row['bytes'] for row in definition['inputs']) - store.metadata_reserve(definition)
    available = full - receipt['bytes'] if mode == 'partial' else 0
    calls = _res08_disk_budget(service, definition, monkeypatch, available)
    converted = []
    actual = worker.convert_item
    def observed(job, definition, row, *args, **kwargs):
        converted.append(row['index'])
        return actual(job, definition, row, *args, **kwargs)
    monkeypatch.setattr(worker, 'convert_item', observed)
    result = service.run(job_id)
    assert result['status'] == 'complete'
    assert calls == [0, available]
    assert converted == ([2] if mode == 'partial' else [])
    assert (output.stat().st_ino, output.read_bytes()) == original
    assert service.verify(job_id)['completed'] == len(definition['inputs'])
    assert broker.snapshot()['leases'] == []


def test_res08_fresh_run_keeps_full_reservation(environment, monkeypatch):
    _, service, _, broker = environment
    job_id = prepared(environment)
    definition = service.definition(job_id)
    full = definition['allowance']['disk_bytes'] - sum(row['bytes'] for row in definition['inputs']) - store.metadata_reserve(definition)
    calls = _res08_disk_budget(service, definition, monkeypatch, full)
    assert service.run(job_id)['completed'] == 1
    assert calls == [full]
    assert broker.snapshot()['leases'] == []


def test_res08_resume_does_not_discount_corrupt_output(environment, monkeypatch):
    _, service, _, broker = environment
    job_id = prepared(environment)
    service.run(job_id)
    result = service.verify(job_id)['outputs'][0]
    path = service.root / job_id / 'results/000001' / result['path']
    data = path.read_bytes()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    definition = service.definition(job_id)
    calls = _res08_disk_budget(service, definition, monkeypatch, 0)
    monkeypatch.setattr(worker, 'convert_item', lambda *a, **k: pytest.fail('Corrupt prefix reached encoder'))
    with pytest.raises(ValueError, match='checksum'):
        service.run(job_id)
    assert calls == [0]
    assert path.read_bytes() != data
    assert broker.snapshot()['leases'] == []


def test_res08_resume_rechecks_prefix_after_resource_handoff(environment, monkeypatch):
    _, service, _, broker = environment
    job_id = prepared(environment)
    service.run(job_id)
    result = service.verify(job_id)['outputs'][0]
    directory = service.root / job_id / 'results/000001'
    path = directory / result['path']
    data = path.read_bytes()
    replacement = data[:-1] + bytes([data[-1] ^ 1])
    definition = service.definition(job_id)
    def replace_before_second(number):
        if number == 2:
            path.write_bytes(replacement)
            receipt = read_json(directory / 'receipt.json')
            receipt['output']['sha256'] = hashlib.sha256(replacement).hexdigest()
            atomic_json(directory / 'receipt.json', receipt)
    calls = _res08_disk_budget(service, definition, monkeypatch, 0, before=replace_before_second)
    monkeypatch.setattr(worker, 'convert_item', lambda *a, **k: pytest.fail('Changed prefix reached encoder'))
    with pytest.raises(ValueError, match='inventory changed'):
        service.run(job_id)
    assert calls == [0, 0]
    assert broker.snapshot()['leases'] == []


def test_res08_resume_insufficient_remaining_reservation_preserves_prefix(environment, monkeypatch, tmp_path):
    _, service, source, broker = environment
    job_id = prepared(environment, sources=[source, wav(tmp_path / 'Other.wav')])
    stop = threading.Event()
    with pytest.raises(InterruptedError):
        service.run(job_id, cancelled=stop.is_set,
                    progress=lambda done, total, state: stop.set() if done == 1 else None)
    definition = service.definition(job_id)
    first = service.verify(job_id)['outputs'][0]
    path = service.root / job_id / 'results/000001' / first['path']
    original = path.read_bytes()
    full = definition['allowance']['disk_bytes'] - sum(row['bytes'] for row in definition['inputs']) - store.metadata_reserve(definition)
    remaining = full - first['bytes']
    calls = _res08_disk_budget(service, definition, monkeypatch, remaining - 1)
    monkeypatch.setattr(worker, 'convert_item', lambda *a, **k: pytest.fail('Insufficient capacity reached encoder'))
    with pytest.raises(OSError, match='remaining reservation capacity'):
        service.run(job_id)
    assert calls == [0, remaining]
    assert path.read_bytes() == original
    assert service.verify(job_id)['completed'] == 1
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('header,frame_size', [
    ('fffb90c0', 417), ('fff384c0', 192), ('ffe384c0', 384), ('fffa90c0', 417),
])
@pytest.mark.parametrize('mode', ['exact', 'prefix', 'partial_header', 'partial_payload',
                                  'partial_last_byte', 'id3v1', 'unknown_tail', 'cancel'])
def test_unindexed_mp3_frame_extent(tmp_path, header, frame_size, mode):
    frame = bytes.fromhex(header) + bytes(frame_size - 4)
    # Conventional ID3v2.4 tag with zero payload, followed by complete frames.
    raw = b'ID3\x04\x00\x00\x00\x00\x00\x00' + frame * 3
    if mode == 'prefix':
        raw = raw[:-frame_size]
    elif mode == 'partial_header':
        raw = raw[:-frame_size + 4]
    elif mode == 'partial_payload':
        raw = raw[:-frame_size + 17]
    elif mode == 'partial_last_byte':
        raw = raw[:-1]
    elif mode == 'id3v1':
        raw += b'TAG' + bytes(125)
    elif mode == 'unknown_tail':
        raw += b'unknown trailing data'
    source = tmp_path / 'Україна Ω.mp3'
    source.write_bytes(raw)
    calls = []

    def cancelled():
        calls.append(None)
        return mode == 'cancel' and len(calls) >= 3

    with source.open('rb') as stream:
        stream.seek(7)
        if mode.startswith('partial'):
            with pytest.raises(worker.AudioError, match='declared MP3 frame extent is truncated'):
                worker.check_mp3_extent(stream, cancelled=cancelled)
        elif mode == 'cancel':
            with pytest.raises(InterruptedError):
                worker.check_mp3_extent(stream, cancelled=cancelled)
        else:
            assert worker.check_mp3_extent(stream, cancelled=cancelled) is None
        assert stream.tell() == 7
    assert source.read_bytes() == raw


@pytest.mark.parametrize('format', ['mp3', 'm4a'])
def test_unindexed_mp3_partial_frame_cannot_publish(environment, tmp_path, format):
    _, service, _, broker = environment
    original = wav(tmp_path / 'PCM source.wav', seconds=1, rate=24000)
    source = tmp_path / 'Unindexed Україна Ω.mp3'
    run_process([str(resolve_ffmpeg()), '-hide_banner', '-nostdin', '-v', 'error', '-n',
        '-i', str(original), '-c:a', 'libmp3lame', '-b:a', '64k', '-ar', '24000',
        '-ac', '1', '-write_xing', '0', str(source)],
        budget=AudioBudget(timeout=15, max_output_bytes=1024**2), owned_tree=True, watch=(source,))
    complete = source.read_bytes()
    assert complete[:3] == b'ID3' and not any(b & 128 for b in complete[6:10])
    start = 10
    tag_size = 0
    for b in complete[6:10]:
        tag_size = (tag_size << 7) | b
    start += tag_size + (10 if complete[3] == 4 and complete[5] & 16 else 0)
    # MPEG-2 at 24 kHz / 64 kbit/s: each conventional frame is 192 bytes.
    assert (len(complete) - start) % 192 == 0 and len(complete) - start > 384
    assert all(worker._mp3_frame_size(int.from_bytes(complete[offset:offset+4], 'big')) == 192
               for offset in range(start, len(complete), 192))
    source.write_bytes(complete[:-192 + 17])
    damaged = source.read_bytes()
    job_id = prepared(environment, sources=[source], preset=ConversionPreset(format=format))
    with pytest.raises(RuntimeError, match='declared MP3 frame extent is truncated'):
        service.run(job_id)
    summary = service.verify(job_id)
    assert summary['completed'] == 0 and summary['status'] == 'failed'
    root = service.root / job_id
    assert not list((root / 'results').iterdir())
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []
    assert source.read_bytes() == damaged


@pytest.mark.parametrize('damage', ['audio', 'receipt', 'foreign-file'])
def test_run_rechecks_complete_result_stage_after_last_observer(environment, monkeypatch, damage):
    _, service, _, broker = environment
    job_id = prepared(environment)
    job = service.root / job_id
    hashed = []
    actual_hash = store._hash

    def observe(path, *args, **kwargs):
        result = actual_hash(path, *args, **kwargs)
        if path.parent.name.startswith('.work-') and path.name != 'receipt.json':
            hashed.append(path)
        return result

    monkeypatch.setattr(store, '_hash', observe)
    changed = []

    def cancelled():
        if hashed and not changed:
            audio = hashed[0]
            if damage == 'foreign-file':
                path = audio.parent / 'unregistered.txt'
                path.write_bytes(b'foreign')
            else:
                path = audio if damage == 'audio' else audio.parent / 'receipt.json'
                raw = path.read_bytes()
                path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            changed.append(path)
        return False

    with pytest.raises((ValueError, RuntimeError), match='changed|differ'):
        service.run(job_id, cancelled=cancelled)
    assert len(changed) == 1
    assert not list((job / 'results').iterdir())
    assert not list(job.glob('.work-*'))
    assert service.verify(job_id)['status'] == 'failed'
    assert broker.snapshot()['leases'] == []
    assert service.run(job_id)['status'] == 'complete'


@pytest.mark.parametrize('stop_at_fence', [False, True])
def test_run_uses_pure_stop_after_final_result_observer(environment, monkeypatch, stop_at_fence):
    _, service, _, broker = environment
    job_id = prepared(environment)
    stop = threading.Event()
    fence = []
    original = store._recheck_results

    def observer():
        assert not fence, 'Mutation-capable observer called after result byte fence'
        return False

    def sweep(files, directories, **options):
        if any(path.name.startswith('.work-') for path in directories):
            fence.append(True)
            if stop_at_fence:
                stop.set()
        return original(files, directories, **options)

    monkeypatch.setattr(store, '_recheck_results', sweep)
    if stop_at_fence:
        with pytest.raises(InterruptedError):
            service.run(job_id, cancelled=observer, content_cancelled=stop.is_set)
        assert not list((service.root / job_id / 'results').iterdir())
    else:
        assert service.run(job_id, cancelled=observer, content_cancelled=stop.is_set)['status'] == 'complete'
        assert service.verify(job_id)['completed'] == 1
    assert fence == [True]
    assert broker.snapshot()['leases'] == []


def test_thermal_stop_after_owned_encoder_acquisition_retains_verified_prefix(environment, monkeypatch, tmp_path):
    """Real media worker and broker, synthetic selected-GPU telemetry only."""
    from dataclasses import replace
    import time
    from carr_library.operations import thermal
    from carr_library.operations.models import ResourceCancelled

    _, service, source, broker = environment
    second = wav(tmp_path / 'Thermal second Україна.wav', value=2400, seconds=2)
    original_sources = (source.read_bytes(), second.read_bytes())
    job_id = prepared(environment, sources=[source, second],
                      preset=ConversionPreset(format='wav', sample_rate=24000, channels=1))
    job = service.root / job_id
    hot = threading.Event()
    policy = thermal.ThermalPolicy('GPU-01234567-89ab-cdef-0123-456789abcdef', 78)
    broker.configure(replace(broker.limits, thermal=policy))
    monkeypatch.setattr(thermal, 'read_nvidia_temperature',
                        lambda selected: 90 if hot.is_set() else 40)
    monkeypatch.setattr(thermal, '_POLL_SECONDS', .02)
    actual_convert, actual_process = worker.convert_item, worker.run_process
    in_second = False
    armed = True
    observed = []
    attempted_items = []
    preserved = {}

    def observed_convert(job_path, definition, row, *args, **kwargs):
        nonlocal in_second
        attempted_items.append(row['index'])
        in_second = row['index'] == 2
        try:
            return actual_convert(job_path, definition, row, *args, **kwargs)
        finally:
            in_second = False

    def observed_process(command, **options):
        # The fixed encode command is distinguished from inventory/decode.
        # run_process first calls cancelled BEFORE acquisition, then again
        # only inside its owned-process cleanup scope (possibly after exit).
        if not (armed and in_second and '-progress' in command):
            return actual_process(command, **options)
        assert options['owned_tree'] is True
        first = job / 'results/000001'
        assert first.is_dir()
        preserved.update({p.name: (p.stat().st_ino, p.read_bytes()) for p in first.iterdir()})
        assert 'receipt.json' in preserved and len(preserved) == 2
        callback = options.pop('cancelled')
        polls = 0

        def stop_after_acquisition():
            nonlocal polls
            polls += 1
            if polls == 1:
                return callback()
            hot.set()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                if callback():
                    raise AssertionError('Unexpected external cancellation instead of thermal checkpoint')
                time.sleep(.01)
            raise AssertionError('Thermal monitor failed to latch the synthetic hot observation')

        try:
            return actual_process(command, cancelled=stop_after_acquisition, **options)
        except ResourceCancelled as error:
            observed.append((polls, str(error)))
            raise

    monkeypatch.setattr(worker, 'convert_item', observed_convert)
    monkeypatch.setattr(worker, 'run_process', observed_process)
    with pytest.raises(InterruptedError, match='Resume reuses verified completed items'):
        service.run(job_id)
    assert len(observed) == 1 and observed[0][0] >= 2
    assert 'thermal limit reached' in observed[0][1]
    assert attempted_items == [1, 2]
    stopped = service.verify(job_id)
    assert stopped['status'] == 'cancelled' and stopped['completed'] == 1
    assert [p.name for p in (job / 'results').iterdir()] == ['000001']
    assert not list(job.glob('.work-*'))
    assert broker.snapshot()['leases'] == []
    first = job / 'results/000001'
    assert {p.name: (p.stat().st_ino, p.read_bytes()) for p in first.iterdir()} == preserved

    # A new lease under a cool observation may resume; the accepted prefix
    # must not be encoded again or rewritten.
    hot.clear()
    armed = False
    attempted_items.clear()
    assert service.run(job_id)['status'] == 'complete'
    assert attempted_items == [2]
    complete = service.verify(job_id)
    assert complete['completed'] == 2 and complete['status'] == 'complete'
    assert {p.name: (p.stat().st_ino, p.read_bytes()) for p in first.iterdir()} == preserved
    assert all(row['sample_rate'] == 24000 and row['channels'] == 1 for row in complete['outputs'])
    assert (source.read_bytes(), second.read_bytes()) == original_sources
    assert broker.snapshot()['leases'] == []
    assert not list(job.glob('.work-*'))


@pytest.mark.parametrize('changed', ['retained', 'inventory', 'definition', 'checkpoint'])
def test_res08_prepare_rejects_changed_final_stage(environment, changed):
    """An admitted job must retain the reviewed originals and exact manifests."""
    _, service, source, broker = environment
    original = source.read_bytes()
    selected = service.inspect([source])[0]
    choice = MediaChoice(selected, selected.streams[0].index)
    previous = service.jobs()
    changed_stage = False

    def observe():
        nonlocal changed_stage
        if changed_stage or not service.root.is_dir():
            return False
        for stage in service.root.glob('.prepare-*'):
            if not (stage / 'job.json').is_file():
                continue
            changed_stage = True
            if changed == 'retained':
                retained = stage / 'inputs/000001.media'
                data = retained.read_bytes()
                retained.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            elif changed == 'inventory':
                (stage / 'inputs/unreviewed.media').write_bytes(b'unreviewed fixture')
            else:
                target = stage / ('definition.json' if changed == 'definition' else 'job.json')
                value = read_json(target)
                value['title' if changed == 'definition' else 'message'] = 'Changed before acceptance'
                atomic_json(target, value)
            break
        return False

    with pytest.raises((ValueError, RuntimeError)):
        service.prepare([choice], allowance=ConversionAllowance(disk_bytes=32 * 1024**2),
                        cancelled=observe)
    assert changed_stage
    assert service.jobs() == previous
    assert not list(service.root.glob('.prepare-*'))
    assert source.read_bytes() == original and broker.snapshot()['leases'] == []
    job = prepared(environment)
    assert service.definition(job)['inputs'][0]['sha256'] == selected.sha256


def test_res08_prepare_preserves_unowned_stage_on_stop(environment):
    _, service, source, broker = environment
    selected = service.inspect([source])[0]
    choice = MediaChoice(selected, selected.streams[0].index)
    stop = threading.Event()
    replaced = []

    def progress(*_):
        stage = next(service.root.glob('.prepare-*'))
        saved = service.root / '.retained-test-stage'
        stage.rename(saved)
        stage.mkdir()
        (stage / 'unrelated.txt').write_bytes(b'keep this unrelated fixture')
        replaced.append(stage)
        stop.set()

    with pytest.raises(InterruptedError):
        service.prepare([choice], allowance=ConversionAllowance(disk_bytes=32 * 1024**2),
                        cancelled=stop.is_set, progress=progress)
    assert len(replaced) == 1
    assert (replaced[0] / 'unrelated.txt').read_bytes() == b'keep this unrelated fixture'
    assert service.jobs() == () and broker.snapshot()['leases'] == []


def test_res08_prepare_honors_pure_stop_during_final_check(environment, monkeypatch):
    _, service, source, broker = environment
    selected = service.inspect([source])[0]
    choice = MediaChoice(selected, selected.streams[0].index)
    stop = threading.Event()
    actual = store._recheck_results
    entered = []

    def final_check(*args, **kwargs):
        entered.append(True)
        stop.set()
        return actual(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(store, '_recheck_results', final_check)
        with pytest.raises(InterruptedError):
            service.prepare([choice], allowance=ConversionAllowance(disk_bytes=32 * 1024**2),
                            content_cancelled=stop.is_set)
    assert entered == [True] and service.jobs() == ()
    assert not list(service.root.glob('.prepare-*')) and broker.snapshot()['leases'] == []
    assert service.definition(prepared(environment))['inputs'][0]['sha256'] == selected.sha256


@pytest.mark.parametrize('folder', ['inputs', 'results'])
@pytest.mark.parametrize('cancel', [False, True])
def test_res08_prepare_preserves_replaced_nested_stage(environment, folder, cancel):
    """The outer stage still belongs to Prepare; the replaced child does not."""
    _, service, source, broker = environment
    original = source.read_bytes()
    selected = service.inspect([source])[0]
    choice = MediaChoice(selected, selected.streams[0].index)
    stop = threading.Event()
    swapped = []

    def progress(*_):
        stage = next(service.root.glob('.prepare-*'))
        child = stage / folder
        retained = stage / ('retired-' + folder)
        child.rename(retained)
        child.mkdir()
        (child / 'foreign.txt').write_bytes(b'foreign directory must survive')
        swapped.append((stage, child, retained))
        if cancel:
            stop.set()

    expected = InterruptedError if cancel else ValueError
    with pytest.raises(expected):
        service.prepare([choice], allowance=ConversionAllowance(disk_bytes=32 * 1024**2),
                        cancelled=stop.is_set, progress=progress)
    assert len(swapped) == 1
    stage, child, retained = swapped[0]
    assert (child / 'foreign.txt').read_bytes() == b'foreign directory must survive'
    assert retained.is_dir() and not (stage / 'job.json').exists()
    if folder == 'inputs':
        assert (retained / '000001.media').read_bytes() == original
    assert service.jobs() == () and source.read_bytes() == original
    assert broker.snapshot()['leases'] == []
    job = prepared(environment)
    assert service.definition(job)['inputs'][0]['sha256'] == selected.sha256


@pytest.mark.parametrize('primary', ['stop', 'changed_input'])
@pytest.mark.parametrize('cleanup_phase', ['none', 'lookup', 'remove'])
def test_res08_prepare_keeps_primary_when_cleanup_fails(environment, monkeypatch, primary, cleanup_phase):
    """Retain Stop or failed input verification, even if cleanup also fails."""
    _, service, source, broker = environment
    original = source.read_bytes()
    selected = service.inspect([source])[0]
    choice = MediaChoice(selected, selected.streams[0].index)
    stop = threading.Event()
    cleanup_error = PermissionError(errno.EACCES, 'synthetic stage cleanup failure')
    stages = []
    real_rmtree = store.shutil.rmtree
    real_optional = store.optional_present

    def fail_stage_lookup(path):
        if Path(path) in stages and cleanup_phase == 'lookup':
            raise cleanup_error
        return real_optional(path)

    def fail_stage_cleanup(path, *args, **kwargs):
        if Path(path) in stages and cleanup_phase == 'remove':
            raise cleanup_error
        return real_rmtree(path, *args, **kwargs)

    def progress(*_):
        stage = next(service.root.glob('.prepare-*'))
        stages.append(stage)
        if primary == 'stop':
            stop.set()
        else:
            with (stage / 'inputs/000001.media').open('r+b') as out:
                out.seek(-2, 2)
                out.write(b'\x11\x22')

    monkeypatch.setattr(store.shutil, 'rmtree', fail_stage_cleanup)
    monkeypatch.setattr(store, 'optional_present', fail_stage_lookup)
    expected = InterruptedError if primary == 'stop' else ValueError
    with pytest.raises(expected) as raised:
        service.prepare([choice], allowance=ConversionAllowance(disk_bytes=32 * 1024**2),
                        cancelled=stop.is_set, progress=progress)
    # Admission translates ResourceCancelled to InterruptedError with its cause.
    notes = tuple(getattr(raised.value, '__notes__', ())) + tuple(getattr(raised.value.__cause__, '__notes__', ()))
    cleanup_fails = cleanup_phase != 'none'
    assert any('Media preparation cleanup also failed (errno=' + str(errno.EACCES) + ')' in n
               for n in notes) is cleanup_fails
    assert len(stages) == 1 and stages[0].exists() is cleanup_fails
    assert service.jobs() == () and source.read_bytes() == original
    assert broker.snapshot()['leases'] == []
    monkeypatch.setattr(store.shutil, 'rmtree', real_rmtree)
    monkeypatch.setattr(store, 'optional_present', real_optional)
    # Retry while a failed private stage still exists; do not silently delete it.
    job = prepared(environment)
    assert service.definition(job)['inputs'][0]['sha256'] == selected.sha256
    assert service.jobs()[0]['status'] == 'prepared' and source.read_bytes() == original
    assert stages[0].exists() is cleanup_fails and broker.snapshot()['leases'] == []


@pytest.mark.parametrize('primary', ['stop', 'worker'])
@pytest.mark.parametrize('cleanup_phase', ['none', 'lookup', 'remove'])
def test_res08_run_preserves_primary_and_reopens_partial_batch(environment, tmp_path, monkeypatch, primary, cleanup_phase):
    """A second item fails after real encoding; first result remains reusable."""
    app, service, source, broker = environment
    second = wav(tmp_path / 'Другий Ω.wav', value=3000)
    originals = (source.read_bytes(), second.read_bytes())
    job = prepared(environment, sources=[source, second])
    root = service.root / job
    stop = threading.Event()
    primary_error = InterruptedError('Controlled second-item Stop') if primary == 'stop' else ValueError('Controlled second-item verification failure')
    cleanup_error = PermissionError(errno.EACCES, 'Controlled stage cleanup failure')
    real_convert = worker.convert_item
    real_optional = store.optional_present
    real_rmtree = store.shutil.rmtree
    failed_stages, encoded = [], []

    def convert_then_fail(job_dir, definition, row, stage, ffmpeg, **kwargs):
        result = real_convert(job_dir, definition, row, stage, ffmpeg, **kwargs)
        encoded.append(row['index'])
        if row['index'] == 2:
            failed_stages.append(stage)
            if primary == 'stop':
                stop.set()
            raise primary_error
        return result

    def fail_lookup(path):
        if Path(path) in failed_stages and cleanup_phase == 'lookup':
            raise cleanup_error
        return real_optional(path)

    def fail_remove(path, *args, **kwargs):
        if Path(path) in failed_stages and cleanup_phase == 'remove':
            raise cleanup_error
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(worker, 'convert_item', convert_then_fail)
    monkeypatch.setattr(store, 'optional_present', fail_lookup)
    monkeypatch.setattr(store.shutil, 'rmtree', fail_remove)
    expected = InterruptedError if primary == 'stop' else ValueError
    with pytest.raises(expected) as raised:
        service.run(job, cancelled=stop.is_set)
    if primary == 'stop':
        assert raised.value.__cause__ is primary_error
    else:
        assert raised.value is primary_error
    notes = getattr(primary_error, '__notes__', ())
    assert any('Media conversion cleanup also failed (errno=' + str(errno.EACCES) + ')' in n
               for n in notes) is (cleanup_phase != 'none')
    assert encoded == [1, 2] and len(failed_stages) == 1
    assert failed_stages[0].exists() is (cleanup_phase != 'none')
    assert broker.snapshot()['leases'] == []
    monkeypatch.setattr(worker, 'convert_item', real_convert)
    monkeypatch.setattr(store, 'optional_present', real_optional)
    monkeypatch.setattr(store.shutil, 'rmtree', real_rmtree)
    summary = service.verify(job)
    assert summary['completed'] == 1 and len(summary['outputs']) == 1
    assert service.jobs()[0]['status'] == ('cancelled' if primary == 'stop' else 'failed')
    first_dir = root / 'results/000001'
    first_audio = first_dir / summary['outputs'][0]['path']
    first_receipt = (first_dir / 'receipt.json').read_bytes()
    first_bytes = first_audio.read_bytes()
    assert hashlib.sha256(first_bytes).hexdigest() == summary['outputs'][0]['sha256']
    assert not (root / 'results/000002').exists()
    # Reopen the ordinary persisted application and service, then resume only the missing item.
    reopened_app = LibraryApp(app.root)
    reopened = MediaConversionService(reopened_app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    assert reopened.jobs()[0]['completed'] == 1
    assert reopened.verify(job)['outputs'] == summary['outputs']
    resumed = []
    def track_resume(job_dir, definition, row, stage, ffmpeg, **kwargs):
        resumed.append(row['index'])
        return real_convert(job_dir, definition, row, stage, ffmpeg, **kwargs)
    monkeypatch.setattr(worker, 'convert_item', track_resume)
    assert reopened.run(job)['completed'] == 2
    assert resumed == [2]
    assert first_audio.read_bytes() == first_bytes
    assert (first_dir / 'receipt.json').read_bytes() == first_receipt
    final = reopened.verify(job)
    assert final['completed'] == 2 and reopened.jobs()[0]['status'] == 'complete'
    destination = reopened.export(job, tmp_path / 'Готовий Ω експорт')
    for result in final['outputs']:
        assert hashlib.sha256((destination / result['path']).read_bytes()).hexdigest() == result['sha256']
    assert (source.read_bytes(), second.read_bytes()) == originals
    assert failed_stages[0].exists() is (cleanup_phase != 'none')
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('primary', ['stop', 'checksum'])
@pytest.mark.parametrize('cleanup_phase', ['none', 'lookup', 'remove'])
def test_res08_export_preserves_primary_and_reopens_completed_batch(environment, tmp_path, monkeypatch, primary, cleanup_phase):
    """Export cannot hide Stop or a real byte-verification failure behind cleanup."""
    app, service, source, broker = environment
    second = wav(tmp_path / 'Другий Ω.wav', value=3000)
    originals = (source.read_bytes(), second.read_bytes())
    job = prepared(environment, sources=[source, second])
    assert service.run(job)['completed'] == 2
    before = service.verify(job)
    root = service.root / job
    retained = {path: path.read_bytes() for path in root.rglob('*') if path.is_file()}
    destination = tmp_path / 'Готовий Ω експорт'
    stop = threading.Event()
    error = PermissionError(errno.EACCES, 'Controlled export cleanup failure')
    real_publish = store.publish_new
    real_optional = store.optional_present
    real_rmtree = store.shutil.rmtree
    stages, copied = [], []

    def copy_then_fail(source_path, target, **kwargs):
        receipt = real_publish(source_path, target, **kwargs)
        copied.append(target)
        if len(copied) == 2:
            stages.append(target.parent)
            if primary == 'stop':
                stop.set()
            else:
                with target.open('r+b') as out:
                    out.seek(-1, 2)
                    old = out.read(1)
                    out.seek(-1, 2)
                    out.write(bytes([old[0] ^ 1]))
        return receipt

    def fail_lookup(path):
        if Path(path) in stages and cleanup_phase == 'lookup':
            raise error
        return real_optional(path)

    def fail_remove(path, *args, **kwargs):
        if Path(path) in stages and cleanup_phase == 'remove':
            raise error
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(store, 'publish_new', copy_then_fail)
    monkeypatch.setattr(store, 'optional_present', fail_lookup)
    monkeypatch.setattr(store.shutil, 'rmtree', fail_remove)
    expected = InterruptedError if primary == 'stop' else ValueError
    message = 'Media conversion stopped' if primary == 'stop' else 'verified checksum'
    with pytest.raises(expected, match=message) as raised:
        service.export(job, destination, cancelled=stop.is_set)
    assert any('Media export cleanup also failed (errno=' + str(errno.EACCES) + ')' in n
               for n in getattr(raised.value, '__notes__', ())) is (cleanup_phase != 'none')
    assert len(copied) == 2 and len(stages) == 1
    assert stages[0].exists() is (cleanup_phase != 'none') and not destination.exists()
    monkeypatch.setattr(store, 'publish_new', real_publish)
    monkeypatch.setattr(store, 'optional_present', real_optional)
    monkeypatch.setattr(store.shutil, 'rmtree', real_rmtree)
    # The completed batch is still reusable, including after opening it again.
    reopened_app = LibraryApp(app.root)
    reopened = MediaConversionService(reopened_app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    assert reopened.jobs()[0]['status'] == 'complete'
    assert reopened.verify(job) == before
    assert reopened.export(job, destination) == destination
    for result in before['outputs']:
        assert hashlib.sha256((destination / result['path']).read_bytes()).hexdigest() == result['sha256']
    manifest = json.loads((destination / 'media-export.json').read_text(encoding='utf-8'))
    assert manifest['job'] == job and len(manifest['outputs']) == 2
    assert str(source) not in json.dumps(manifest) and str(second) not in json.dumps(manifest)
    assert all(path.read_bytes() == data for path, data in retained.items())
    assert (source.read_bytes(), second.read_bytes()) == originals
    assert stages[0].exists() is (cleanup_phase != 'none')
    assert broker.snapshot()['leases'] == []
