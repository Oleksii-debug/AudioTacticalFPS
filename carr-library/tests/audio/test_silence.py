"""Actual PCM/receipt/resource tests for read-only current-owner inspection."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from threading import Event, Thread
import time
import wave

import pytest

from carr_library.audio import silence
from carr_library.audio.capture_types import AudioBudget, AudioCancelled
from carr_library.audio.jobs import verified_reader
from carr_library.operations import ResourceBroker, ResourceRequest
from tests.audio.interchange_fixture import completed_project, assert_unchanged


def pcm(path, frames, *, channels=2, trailing=b''):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<' + 'h' * channels, *row) for row in frames))
    raw = path.read_bytes()
    if trailing:
        chunk = b'JUNK' + struct.pack('<I', len(trailing)) + trailing + (b'\0' if len(trailing) % 2 else b'')
        raw = raw[:4] + struct.pack('<I', len(raw) + len(chunk) - 8) + raw[8:] + chunk
        path.write_bytes(raw)
    return {'name': path.name, 'size': len(raw), 'sha256': sha256(raw).hexdigest()}


def test_exact_half_open_intervals_use_all_channels_threshold_and_fractional_minimum(tmp_path):
    path = tmp_path / 'master.wav'
    receipt = pcm(path, [(0, 0), (32, -32), (33, 0), (0, 100), (0, 0), (0, 0), (0, 0)],
                  trailing=b'complete trailing bytes')
    before = path.read_bytes()
    report = silence.measure_pcm_silence(path, receipt, threshold_dbfs=-60,
                                        minimum_seconds=.00025, max_intervals=1)
    assert report['criteria']['threshold_pcm16'] == 32
    assert report['criteria']['minimum_frames'] == 2
    assert report['intervals'] == [{'start_frame': 0, 'end_frame': 2, 'frames': 2}]
    assert report['interval_count'] == 2 and report['omitted_interval_count'] == 1
    assert report['qualifying_frames'] == 5 and report['frames'] == 7
    assert report['master_sha256'] == sha256(before).hexdigest()
    assert path.read_bytes() == before


def test_mono_final_interval_and_too_long_minimum_are_measured(tmp_path):
    path = tmp_path / 'mono.wav'
    receipt = pcm(path, [(4000,), (0,), (0,), (0,)], channels=1)
    report = silence.measure_pcm_silence(path, receipt, threshold_dbfs=-120, minimum_seconds=.000125)
    assert report['intervals'] == [{'start_frame': 1, 'end_frame': 4, 'frames': 3}]
    none = silence.measure_pcm_silence(path, receipt, threshold_dbfs=-120, minimum_seconds=1)
    assert none['intervals'] == [] and none['interval_count'] == none['qualifying_frames'] == 0


@pytest.mark.parametrize('threshold,minimum,maximum', [
    (True, 1, 10), ('-60', 1, 10), (float('nan'), 1, 10), (float('inf'), 1, 10),
    (-121, 1, 10), (1, 1, 10), (-60, 0, 10), (-60, -1, 10),
    (-60, 86401, 10), (-60, True, 10), (-60, float('inf'), 10),
    (-60, 1, True), (-60, 1, 0), (-60, 1, 1001),
])
def test_invalid_criteria_are_rejected_before_open(tmp_path, monkeypatch, threshold, minimum, maximum):
    monkeypatch.setattr(silence, 'verified_reader', lambda *a, **k: pytest.fail('Invalid criteria opened audio.'))
    with pytest.raises(ValueError):
        silence.measure_pcm_silence(tmp_path / 'absent.wav', {}, threshold_dbfs=threshold,
                                    minimum_seconds=minimum, max_intervals=maximum)


def test_full_hash_includes_non_audio_chunks_and_rejects_same_size_changes(tmp_path):
    path = tmp_path / 'master.wav'
    receipt = pcm(path, [(0, 0)] * 8, trailing=b'original trailer')
    info = path.stat()
    raw = path.read_bytes()
    assert b'original trailer' in raw
    path.write_bytes(raw.replace(b'original trailer', b'changed! trailer'))
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    assert path.stat().st_size == receipt['size']
    with pytest.raises(ValueError, match='changed'):
        silence.measure_pcm_silence(path, receipt, threshold_dbfs=-60, minimum_seconds=.000125)


def test_actual_cancel_after_read_closes_descriptor_without_partial_report(tmp_path, monkeypatch):
    path = tmp_path / 'master.wav'
    receipt = pcm(path, [(0, 0)] * 100000)
    streams, cancelled = [], Event()
    real = silence.verified_reader
    @contextmanager
    def observed(*args, **kwargs):
        with real(*args, **kwargs) as stream:
            streams.append(stream)
            yield stream
    monkeypatch.setattr(silence, 'verified_reader', observed)
    def check():
        if streams and streams[0].tell() >= 44 + 256 * 1024:
            cancelled.set()
        if cancelled.is_set():
            raise InterruptedError('actual PCM scan cancelled')
    with pytest.raises(InterruptedError, match='actual PCM'):
        silence.measure_pcm_silence(path, receipt, threshold_dbfs=-60,
                                    minimum_seconds=.1, check=check)
    assert cancelled.is_set() and streams and all(stream.closed for stream in streams)
    assert sha256(path.read_bytes()).hexdigest() == receipt['sha256']


def test_actual_progress_rewrite_and_hard_link_are_refused(tmp_path):
    path = tmp_path / 'master.wav'
    receipt = pcm(path, [(0, 0)] * 100000)
    changed, blocked = [], []
    def mutate(message):
        if not changed and not blocked:
            try:
                with path.open('r+b') as stream:
                    stream.seek(44)
                    stream.write(b'\x01\x00\x01\x00')
                    stream.flush()
                    os.fsync(stream.fileno())
            except PermissionError as exc:
                assert os.name == 'nt'
                blocked.append(exc)
            else:
                changed.append(True)
    try:
        report = silence.measure_pcm_silence(path, receipt, threshold_dbfs=-60,
                                            minimum_seconds=.1, progress=mutate)
    except (ValueError, RuntimeError) as exc:
        assert changed and not blocked and 'changed' in str(exc)
    else:
        # The current Windows payload descriptor refuses actual concurrent
        # writers. A report is valid only for those unchanged protected bytes.
        assert os.name == 'nt' and blocked and not changed
        assert report['master_sha256'] == sha256(path.read_bytes()).hexdigest() == receipt['sha256']
    alias = tmp_path / 'linked.wav'
    os.link(path, alias)
    with pytest.raises(ValueError, match='links'):
        silence.measure_pcm_silence(path, receipt, threshold_dbfs=-60, minimum_seconds=.1)

def test_actual_completed_graph_inspection_changes_no_audio_and_releases_broker(tmp_path):
    fixture = completed_project(tmp_path)
    report = fixture.studio.inspect_silence(threshold_dbfs=-60, minimum_seconds=.4)
    assert report['interval_count'] == 1 and report['qualifying_frames'] == 4000
    assert report['intervals'] == [{'start_frame': 800, 'end_frame': 4800, 'frames': 4000}]
    assert report['source_sha256'] == sha256(fixture.script.encode()).hexdigest()
    assert report['timeline_sha256'] == sha256(fixture.files['timeline.json']).hexdigest()
    text = silence.silence_report_text(report)
    assert 'Frames [800, 4800)' in text and report['master_sha256'] in text
    assert 'quality verdict' in text
    assert_unchanged(fixture)
    broker = fixture.studio._resource_broker()
    assert not broker.snapshot()['leases']
    assert fixture.studio._render_lock.acquire(blocking=False)
    fixture.studio._render_lock.release()


@pytest.mark.parametrize('name', ['timeline.json', 'complete.json', 'master.wav'])
def test_actual_completed_graph_tamper_never_produces_report(tmp_path, name):
    fixture = completed_project(tmp_path)
    selected = fixture.directory / name
    raw = selected.read_bytes()
    if name == 'master.wav':
        changed = raw[:44] + bytes([raw[44] ^ 1]) + raw[45:]
    elif name == 'complete.json':
        altered = json.loads(raw)
        altered['source_sha256'] = '0' * 64
        changed = json.dumps(altered).encode()
    else:
        changed = raw[:-1] + (b' ' if raw[-1:] != b' ' else b'\n')
    selected.write_bytes(changed)
    with pytest.raises((ValueError, RuntimeError, json.JSONDecodeError)):
        fixture.studio.inspect_silence(threshold_dbfs=-60, minimum_seconds=.4)
    assert fixture.saved.read_bytes() == fixture.source
    assert fixture.studio._render_lock.acquire(blocking=False)
    fixture.studio._render_lock.release()


def test_current_project_change_during_real_scan_refuses_report_and_keeps_audio(tmp_path):
    fixture = completed_project(tmp_path)
    observed = []
    def progress(message):
        if message.startswith('Inspected ') and not observed:
            observed.append(message)
            fixture.studio.configure(title='A different current project title')
    with pytest.raises(ValueError, match='current Studio project changed'):
        fixture.studio.inspect_silence(threshold_dbfs=-60, minimum_seconds=.4, on_status=progress)
    assert observed and fixture.studio.title == 'A different current project title'
    assert fixture.saved.read_bytes() == fixture.source
    assert {p.name: p.read_bytes() for p in fixture.directory.iterdir()} == fixture.files


def test_completed_metadata_change_after_real_master_scan_is_refused(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    real = silence.measure_pcm_silence
    observed = []
    def measured(*args, **kwargs):
        result = real(*args, **kwargs)
        observed.append(result['master_sha256'])
        path = fixture.directory / 'complete.json'
        value = json.loads(path.read_bytes())
        value['inspection_unexpected'] = True
        path.write_text(json.dumps(value), encoding='utf-8')
        return result
    monkeypatch.setattr(silence, 'measure_pcm_silence', measured)
    with pytest.raises(ValueError, match='metadata changed'):
        fixture.studio.inspect_silence(threshold_dbfs=-60, minimum_seconds=.4)
    assert observed == [sha256(fixture.files['master.wav']).hexdigest()]


def test_explicit_byte_allowance_refuses_before_complete_artifact_read(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    publisher = fixture.studio._publication_service(bind_plan=True)
    monkeypatch.setattr(publisher, '_source',
                        lambda *a, **k: pytest.fail('Insufficient selected allowance read the artifact graph.'))
    with pytest.raises(ValueError, match='byte allowance'):
        silence.inspect_completed_silence(publisher, fixture.result['run_key'],
            threshold_dbfs=-60, minimum_seconds=.4, budget=AudioBudget(max_output_bytes=4096))
    assert_unchanged(fixture)


def test_same_current_broker_wait_can_cancel_before_any_graph_read(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    broker = ResourceBroker.for_app(fixture.app.root)
    publisher = fixture.studio._publication_service(bind_plan=True)
    publisher.broker = broker
    cancelled, entered, finished = Event(), Event(), Event()
    errors = []
    monkeypatch.setattr(publisher, '_source', lambda *a, **k: pytest.fail('Occupied admission read audio.'))
    def stopped():
        entered.set()
        return cancelled.is_set()
    def run():
        try:
            silence.inspect_completed_silence(publisher, fixture.result['run_key'],
                threshold_dbfs=-60, minimum_seconds=.4, cancelled=stopped)
        except BaseException as exc:
            errors.append(exc)
        finally:
            finished.set()
    with broker.reserve(ResourceRequest(cpu_slots=broker.limits.cpu_slots), operation_id='actual-silence-blocker'):
        worker = Thread(target=run, name='actual-silence-admission')
        worker.start()
        try:
            assert entered.wait(5) and not finished.is_set()
            cancelled.set()
            assert finished.wait(5)
        finally:
            cancelled.set()
            worker.join(5)
    assert not worker.is_alive() and len(errors) == 1 and isinstance(errors[0], AudioCancelled)
    assert not broker.snapshot()['leases']
    assert_unchanged(fixture)

def test_final_pcm_callback_cannot_change_already_hashed_audio(tmp_path, monkeypatch):
    path = tmp_path / 'master.wav'
    receipt = pcm(path, [(0, 0)] * 100, trailing=b'keep trailer')
    before = path.stat()
    streams, mutated, blocked = [], [], []
    real = silence.verified_reader
    @contextmanager
    def observed(*args, **kwargs):
        with real(*args, **kwargs) as stream:
            streams.append(stream)
            yield stream
    monkeypatch.setattr(silence, 'verified_reader', observed)
    def check():
        if streams and streams[0].tell() == receipt['size'] and not mutated and not blocked:
            try:
                with path.open('r+b') as writer:
                    writer.seek(44)
                    writer.write(b'\x01\x00\x01\x00')
                    writer.flush()
                    os.fsync(writer.fileno())
            except PermissionError as exc:
                assert os.name == 'nt'
                blocked.append(exc)
            else:
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                mutated.append(True)
    try:
        report = silence.measure_pcm_silence(path, receipt, threshold_dbfs=-60,
                                            minimum_seconds=.001, check=check)
    except (ValueError, RuntimeError) as exc:
        assert mutated and not blocked and 'changed' in str(exc)
    else:
        assert os.name == 'nt' and blocked and not mutated
        assert report['master_sha256'] == sha256(path.read_bytes()).hexdigest() == receipt['sha256']
    assert streams[0].closed


@pytest.mark.parametrize('selected', ['master', 'timeline', 'completion', 'plan'])
def test_last_actual_cancellation_callback_cannot_mutate_a_completed_report_input(tmp_path, monkeypatch, selected):
    fixture = completed_project(tmp_path)
    broker = fixture.studio._resource_broker()
    real = silence.measure_pcm_silence
    final_proof = silence._final_input_proof
    measured, mutated, proving = [], [], []
    def scan(*args, **kwargs):
        result = real(*args, **kwargs)
        measured.append(result['master_sha256'])
        return result
    def final(*args, **kwargs):
        proving.append(True)
        return final_proof(*args, **kwargs)
    monkeypatch.setattr(silence, 'measure_pcm_silence', scan)
    monkeypatch.setattr(silence, '_final_input_proof', final)
    targets = {'master': fixture.directory / 'master.wav',
               'timeline': fixture.directory / 'timeline.json',
               'completion': fixture.directory / 'complete.json',
               'plan': fixture.studio.output_dir / ('plan-' + fixture.result['run_key'] + '.json')}
    target = targets[selected]
    initial = target.read_bytes()
    info = target.stat()
    def cancelled():
        # Delegate the actual final proof. The entire genuine scan and prior
        # metadata checks completed; mutate in its first supplied callback,
        # before the four current descriptors are acquired together.
        if measured and proving and not mutated:
            raw = bytearray(initial)
            at = 44 if selected == 'master' else max(0, len(raw) - 1)
            raw[at] ^= 1
            target.write_bytes(raw)
            os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
            mutated.append(True)
        return False
    with pytest.raises((ValueError, RuntimeError), match='changed'):
        fixture.studio.inspect_silence(threshold_dbfs=-60, minimum_seconds=.4,
                                       cancelled=cancelled)
    assert len(measured) == len(mutated) == 1
    assert target.read_bytes() != initial and target.stat().st_size == len(initial)
    assert not broker.snapshot()['leases']
    assert fixture.saved.read_bytes() == fixture.source
    assert fixture.studio._render_lock.acquire(blocking=False)
    fixture.studio._render_lock.release()


@pytest.mark.parametrize('selected', ['master', 'timeline', 'completion', 'plan'])
def test_final_four_descriptor_proof_protects_earlier_inputs_during_later_reads(
        tmp_path, monkeypatch, selected):
    fixture = completed_project(tmp_path)
    targets = {'master': fixture.directory / 'master.wav',
               'timeline': fixture.directory / 'timeline.json',
               'completion': fixture.directory / 'complete.json',
               'plan': fixture.studio.output_dir / ('plan-' + fixture.result['run_key'] + '.json')}
    target = targets[selected]
    original, info = target.read_bytes(), target.stat()
    real_proof, real_reader = silence._final_input_proof, silence.verified_reader
    proving, streams, changed, blocked = [], [], [], []
    def proof(*args, **kwargs):
        proving.append(True)
        return real_proof(*args, **kwargs)
    @contextmanager
    def reader(*args, **kwargs):
        with real_reader(*args, **kwargs) as stream:
            if proving:
                streams.append(stream)
            yield stream
    monkeypatch.setattr(silence, '_final_input_proof', proof)
    monkeypatch.setattr(silence, 'verified_reader', reader)
    def cancelled():
        held = [stream for stream in streams if not stream.closed]
        if (len(held) == 4 and any(stream.tell() for stream in held)
                and not changed and not blocked):
            raw = bytearray(original)
            at = 44 if selected == 'master' else len(raw) - 1
            raw[at] ^= 1
            try:
                with target.open('r+b') as writer:
                    writer.write(raw)
                    writer.flush()
                    os.fsync(writer.fileno())
            except PermissionError as exc:
                assert os.name == 'nt'
                blocked.append(exc)
            else:
                os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
                changed.append(True)
        return False
    try:
        report = fixture.studio.inspect_silence(threshold_dbfs=-60, minimum_seconds=.4,
                                               cancelled=cancelled)
    except (ValueError, RuntimeError) as exc:
        assert changed and not blocked and 'changed' in str(exc)
        assert target.read_bytes() != original
    else:
        # This is actual Win32 sharing refusal, not simulated stat/hash output.
        assert os.name == 'nt' and blocked and not changed
        assert report['master_sha256'] == sha256(fixture.files['master.wav']).hexdigest()
        assert_unchanged(fixture)
    assert proving and streams and all(stream.closed for stream in streams)
    assert not fixture.studio._resource_broker().snapshot()['leases']
    assert fixture.studio._render_lock.acquire(blocking=False)
    fixture.studio._render_lock.release()
