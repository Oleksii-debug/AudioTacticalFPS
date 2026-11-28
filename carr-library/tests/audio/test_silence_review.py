"""Exact PCM findings and current completed-production ownership; no quality claim."""
from array import array
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from threading import Event
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import ffmpeg as audio, publishing
from carr_library.audio.jobs import RenderCancelled, atomic_json, sha256_file
from carr_library.audio.production import render_project
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
from carr_library.operations.broker import ResourceCancelled, ResourceUnavailable
from carr_library.research.export_file import capture_export_destination
from carr_library.ui.audio_studio import StudioController


def pcm(path, frames, *, channels=1, rate=8000, rf64=False):
    raw = b''.join(struct.pack('<' + 'h' * channels,
        *(frame if isinstance(frame, tuple) else (frame,) * channels)) for frame in frames)
    if rf64:
        count = len(raw) // (2 * channels)
        fmt = struct.pack('<HHIIHH', 1, channels, rate, rate * channels * 2, channels * 2, 16)
        path.write_bytes(b'RF64\xff\xff\xff\xffWAVEds64' +
            struct.pack('<IQQQI', 28, len(raw) + 72, len(raw), count, 0) +
            b'fmt ' + struct.pack('<I', 16) + fmt + b'data\xff\xff\xff\xff' + raw)
    else:
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
            stream.writeframes(raw)
    return raw


def review(path, threshold=-192, minimum=1 / 8000):
    return audio.measure_peak(path, silence=audio.SilenceCriteria(threshold, minimum))


@pytest.mark.parametrize(('threshold', 'minimum'), [
    (True, 1), ('-50', 1), (None, 1), (-193, 1), (1, 1),
    (float('nan'), 1), (float('inf'), 1), (10**1000, 1),
    (-50, True), (-50, '2'), (-50, None), (-50, 0), (-50, -1),
    (-50, float('nan')), (-50, float('inf')), (-50, 365 * 86400 + 1),
])
def test_criteria_refuse_invalid_or_unbounded_input(threshold, minimum):
    with pytest.raises(ValueError):
        audio.SilenceCriteria(threshold, minimum)


def test_criteria_use_inclusive_integer_threshold_and_decimal_ceil():
    chosen = audio.SilenceCriteria(-50, .0001875)
    assert chosen.amplitude_limit() == 103 and chosen.minimum_frames(8000) == 2
    assert audio.SilenceCriteria(0, 1).amplitude_limit() == 32768
    assert audio.SilenceCriteria(-192, 1).amplitude_limit() == 0
    assert chosen.to_dict(8000)['comparison'] == 'absolute-sample-at-or-below'


@pytest.mark.parametrize('rf64', [False, True], ids=['riff', 'rf64'])
@pytest.mark.parametrize('channels', [1, 2])
def test_every_channel_threshold_exact_half_open_frames_and_legacy_metrics(tmp_path, rf64, channels):
    path = tmp_path / 'actual.wav'
    limit = 103
    frames = [104, limit, -limit, 104, 0, 0, -32768, 0]
    if channels == 2:
        frames = [(104, 0), (limit, -limit), (0, limit), (0, 104),
                  (0, 0), (0, 0), (-32768, 0), (0, 0)]
    raw = pcm(path, frames, channels=channels, rf64=rf64)
    old = audio.measure_peak(path)
    measured = review(path, -50, .0001875)
    findings = measured.pop('silence_review')
    assert measured == old and set(old) == {
        'peak', 'clipped', 'frames', 'sample_rate', 'channels', 'duration_seconds'}
    assert old['peak'] == 1 and old['clipped'] is True
    assert [(r['start_frame'], r['end_frame']) for r in findings['intervals']] == [(1, 3), (4, 6)]
    assert findings['interval_count'] == findings['retained_count'] == 2 and findings['omitted_count'] == 0
    assert findings['pcm_sha256'] == sha256(raw).hexdigest()
    assert findings['criteria']['minimum_frames'] == 2


@pytest.mark.parametrize('values', [[0], [12, 12, 12], [0, 12, 0]])
def test_short_and_no_matching_runs_do_not_become_quality_pass(tmp_path, values):
    path = tmp_path / 'actual.wav'
    pcm(path, values)
    findings = review(path, minimum=2 / 8000)['silence_review']
    assert findings['interval_count'] == 0 and findings['intervals'] == []
    assert 'quality' not in findings and 'passed' not in findings


def test_zero_dbfs_includes_both_signed_extremes_and_end_of_file(tmp_path):
    path = tmp_path / 'actual.wav'
    pcm(path, [-32768, 32767, 0, 3])
    findings = review(path, 0)['silence_review']
    assert [(r['start_frame'], r['end_frame']) for r in findings['intervals']] == [(0, 4)]


@pytest.mark.parametrize('channels', [1, 2])
def test_one_interval_survives_actual_one_mebibyte_read_boundary(tmp_path, channels):
    path = tmp_path / 'actual.wav'
    boundary = 1024**2 // (channels * 2)
    values = [500] * (boundary - 2) + [0] * 5 + [500]
    pcm(path, values, channels=channels)
    findings = review(path, minimum=4 / 8000)['silence_review']
    assert [(r['start_frame'], r['end_frame']) for r in findings['intervals']] == [(boundary - 2, boundary + 3)]
    assert findings['interval_count'] == 1


def test_fixed_interval_cap_retains_total_and_exact_omissions(tmp_path):
    path = tmp_path / 'actual.wav'
    count = audio.MAX_SILENCE_INTERVALS + 7
    pcm(path, [value for _ in range(count) for value in (0, 500)])
    findings = review(path)['silence_review']
    assert findings['interval_count'] == count
    assert findings['retained_count'] == len(findings['intervals']) == audio.MAX_SILENCE_INTERVALS
    assert findings['omitted_count'] == 7
    assert findings['intervals'][-1]['end_frame'] == 2 * audio.MAX_SILENCE_INTERVALS - 1


@pytest.mark.parametrize('kind', ['empty', 'truncated', 'unaligned'])
def test_invalid_pcm_never_yields_a_silence_report(tmp_path, kind):
    path = tmp_path / 'actual.wav'
    pcm(path, [] if kind == 'empty' else [0, 500, 0])
    if kind == 'truncated':
        path.write_bytes(path.read_bytes()[:-2])
    elif kind == 'unaligned':
        raw = bytearray(path.read_bytes())
        struct.pack_into('<I', raw, 40, 5)
        path.write_bytes(raw[:-1])
    with pytest.raises((ValueError, RuntimeError)):
        review(path)


def test_real_pcm_scan_cancellation_closes_the_held_reader(tmp_path, monkeypatch):
    path = tmp_path / 'actual.wav'
    pcm(path, [0] * 20000, channels=2)
    original, opened = audio.verified_reader, []
    @contextmanager
    def observed(*args, **kwargs):
        with original(*args, **kwargs) as stream:
            opened.append(stream)
            yield stream
    monkeypatch.setattr(audio, 'verified_reader', observed)
    calls = []
    def cancel():
        calls.append(True)
        return len(calls) == 4
    with pytest.raises(RenderCancelled):
        audio.measure_peak(path, silence=audio.SilenceCriteria(-192, 1 / 8000), cancelled=cancel)
    assert len(calls) == 4 and opened and all(stream.closed for stream in opened)
    assert not list(tmp_path.glob('*.json'))


def test_same_size_pcm_mutation_during_scan_is_refused(tmp_path):
    path = tmp_path / 'actual.wav'
    pcm(path, [0] * 20000)
    changed = []
    def mutate():
        if not changed:
            changed.append(True)
            with path.open('r+b') as stream:
                stream.seek(44)
                stream.write(struct.pack('<h', 500))
        return False
    with pytest.raises((RuntimeError, OSError)):
        audio.measure_peak(path, silence=audio.SilenceCriteria(), cancelled=mutate)
    assert changed


class Tone:
    def __init__(self):
        self.calls = []
    def cache_identity(self, voice, **kwargs):
        return {'fixture': 'silence-review-constant-pcm-v1', 'voice': voice}
    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        pcm(Path(output), [2000] * 400)
        return output


@pytest.fixture
def rendered(tmp_path):
    executable = resolve_ffmpeg()
    assert executable is not None and executable.is_file(), 'The strict suite requires the current actual FFmpeg.'
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Silence review')
    studio = StudioController(private_root=app.root, ffmpeg=executable)
    studio.new('[output sample_rate=8000 stems=false]\n# Exact review\n'
               'Voice: Before.\n[pause 0.125]\nVoice: After.',
               title='Read-only silence findings', input_kind='script')
    studio.configure(voice='fixture:constant', language='en')
    studio.save_in_library()
    engine = Tone()
    result = render_project(studio.plan(), studio.output_dir, engine=engine, ffmpeg=executable)
    studio.result = result
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(
        cpu_slots=1, memory_bytes=512 * 1024**2, disk_bytes=64 * 1024**2, min_free_disk_bytes=0))
    service = publishing.PublicationService(studio.output_dir, private_root=app.root,
        broker=broker, max_bytes=512 * 1024**2, reserve_bytes=0, timeout=10)
    files = {path: path.read_bytes() for path in studio.output_dir.rglob('*') if path.is_file()}
    return app, studio, engine, result, broker, service, files


def test_current_completed_render_is_inspected_without_engine_or_output_mutation(rendered):
    _, studio, engine, result, broker, service, before = rendered
    phases, reservations = [], []
    def phase(message):
        phases.append(message)
        if message == 'Reviewing exact PCM frames for long silence.':
            reservations.extend(broker.snapshot()['leases'])
    report = service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(-192, .1), progress=phase)
    assert report['assessment'] == 'review-findings-only' and report['status'] == 'complete'
    assert [(r['start_frame'], r['end_frame']) for r in report['intervals']] == [(400, 1400)]
    assert report['intervals'][0]['context'] == 'within-scripted-pause'
    assert report['intervals'][0]['scripted_pause_overlap_frames'] == 1000
    assert report['master']['sha256'] == sha256_file(result['output'])
    assert report['source']['project_sha256'] == result['plan_sha256']
    assert len(engine.calls) == 2 and len(reservations) == 1
    assert reservations[0]['request']['cpu_slots'] == 1
    assert reservations[0]['request']['memory_bytes'] == 256 * 1024**2
    assert broker.snapshot()['leases'] == []
    assert all(path.read_bytes() == value for path, value in before.items())
    assert not list(studio.output_dir.glob('*silence*'))


def test_scripted_pause_overlap_does_not_explain_whole_file_threshold_measurement(rendered):
    _, _, _, result, _, service, _ = rendered
    report = service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(0, .01))
    row, = report['intervals']
    assert (row['start_frame'], row['end_frame']) == (0, result['frames'])
    assert row['context'] == 'partly-scripted-pause' and row['scripted_pause_overlap_frames'] == 1000
    assert report['scripted_pause_count'] == 1 and 'context only' in report['notice']


def test_real_broker_refuses_before_source_hash_or_pcm_scan(rendered, monkeypatch):
    _, _, _, result, broker, service, _ = rendered
    broker.configure(ResourceLimits(cpu_slots=1, memory_bytes=128 * 1024**2,
                                    disk_bytes=64 * 1024**2, min_free_disk_bytes=0))
    called = []
    monkeypatch.setattr(service, '_source', lambda *args: called.append(True))
    with pytest.raises(ResourceUnavailable, match='memory_bytes'):
        service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria())
    assert called == [] and broker.snapshot()['leases'] == []


def test_cancel_while_actually_waiting_for_shared_resources_never_hashes_source(rendered, monkeypatch):
    _, _, _, result, broker, service, _ = rendered
    waiting, cancel, called = Event(), Event(), []
    original = service._source
    def source(*args):
        called.append(True)
        return original(*args)
    monkeypatch.setattr(service, '_source', source)
    with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='other-current-operation'):
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(service.inspect_silence, result['run_key'],
                criteria=audio.SilenceCriteria(), cancelled=cancel.is_set,
                progress=lambda message: waiting.set() if message.startswith('Waiting') else None)
            try:
                assert waiting.wait(5) and called == []
                cancel.set()
                with pytest.raises((ResourceCancelled, publishing.PublicationCancelled)):
                    future.result(timeout=5)
                assert len(broker.snapshot()['leases']) == 1
            finally:
                cancel.set()
    assert called == [] and broker.snapshot()['leases'] == []


@pytest.mark.parametrize('phase', ['Reviewing exact PCM frames', 'Rechecking the completed source',
                                   'Saving the explicitly reviewed'])
def test_cancellation_before_result_or_export_leaves_completed_bytes_and_no_report(
        rendered, tmp_path, phase):
    _, _, _, result, broker, service, before = rendered
    cancel = Event()
    output = tmp_path / 'review.json'
    def progress(message):
        if message.startswith(phase):
            cancel.set()
    with pytest.raises(publishing.PublicationCancelled):
        service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(-192, .1),
            output=output, cancelled=cancel.is_set, progress=progress)
    assert not output.exists() and broker.snapshot()['leases'] == []
    assert all(path.read_bytes() == value for path, value in before.items())


@pytest.mark.parametrize('phase', ['Reviewing exact PCM frames', 'Rechecking the completed source',
                                   'Saving the explicitly reviewed'])
def test_same_size_master_tamper_before_publication_is_refused(rendered, tmp_path, phase):
    _, _, _, result, broker, service, _ = rendered
    path, output = Path(result['output']), tmp_path / 'review.json'
    before = path.read_bytes()
    offset = audio.wav_info(path).data_offset + 10
    armed, attempted, changed, blocked = Event(), [], [], []
    def progress(message):
        if message.startswith(phase):
            armed.set()
    def guard():
        # Native verified_reader may refuse a concurrent Windows writer.
        # This attempt must propagate rather than become an ignored observer error.
        if armed.is_set() and not attempted:
            attempted.append(True)
            try:
                with path.open('r+b') as stream:
                    stream.seek(offset)
                    stream.write(struct.pack('<h', 7))
                changed.append(True)
            except PermissionError:
                blocked.append(True)
                raise
    with pytest.raises((ValueError, RuntimeError, OSError)):
        service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(-192, .1),
                               output=output, progress=progress, source_guard=guard)
    assert attempted == [True] and (changed == [True]) != (blocked == [True])
    assert (path.read_bytes() == before) == bool(blocked)
    assert not output.exists() and broker.snapshot()['leases'] == []


def test_source_guard_is_fresh_after_the_actual_scan(rendered, tmp_path):
    _, _, _, result, _, service, _ = rendered
    source = tmp_path / 'original.txt'
    source.write_bytes(b'original')
    def guard():
        if source.read_bytes() != b'original':
            raise ValueError('Original source changed.')
    def progress(message):
        if message.startswith('Rechecking'):
            source.write_bytes(b'changed!')
    with pytest.raises(ValueError, match='Original source changed'):
        service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(),
                               source_guard=guard, progress=progress)


def test_deadline_remains_active_through_final_source_verification(rendered, monkeypatch):
    _, _, _, result, broker, service, _ = rendered
    original, offset = publishing.monotonic, [0]
    monkeypatch.setattr(publishing, 'monotonic', lambda: original() + offset[0])
    def progress(message):
        if message.startswith('Rechecking'):
            offset[0] = 20
    with pytest.raises(TimeoutError, match='time budget'):
        service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(), progress=progress)
    assert broker.snapshot()['leases'] == []


def test_explicit_report_export_rechecks_displayed_identity_and_never_overwrites(rendered, tmp_path):
    _, _, engine, result, broker, service, before = rendered
    criteria = audio.SilenceCriteria(-192, .1)
    first = service.inspect_silence(result['run_key'], criteria=criteria)
    output = tmp_path / 'review.json'
    approval = capture_export_destination(output, private_root=service.private_root)
    second = service.inspect_silence(result['run_key'], criteria=criteria, output=output,
                                    approval=approval, expected_review_sha256=first['review_sha256'])
    saved = second['saved_report']
    actual = output.read_bytes()
    assert saved['sha256'] == first['review_sha256'] == sha256(actual).hexdigest()
    assert saved['size'] == len(actual)
    document = json.loads(actual.decode('utf-8'))
    assert document == {k: v for k, v in first.items() if k != 'review_sha256'}
    with pytest.raises(FileExistsError):
        service.inspect_silence(result['run_key'], criteria=criteria, output=output)
    assert output.read_bytes() == actual and len(engine.calls) == 2
    assert all(path.read_bytes() == value for path, value in before.items())
    assert broker.snapshot()['leases'] == []


def test_old_report_identity_cannot_authorize_changed_criteria(rendered, tmp_path):
    _, _, _, result, _, service, _ = rendered
    first = service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(-192, .1))
    output = tmp_path / 'review.json'
    with pytest.raises(ValueError, match='review changed'):
        service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(0, .1),
            output=output, expected_review_sha256=first['review_sha256'])
    assert not output.exists()


def test_actual_controller_uses_same_lock_and_refuses_changed_completed_plan(rendered):
    _, studio, _, result, _, _, _ = rendered
    with studio._render_lock:
        with pytest.raises(RuntimeError, match='current Studio operation'):
            studio.inspect_silence(audio.SilenceCriteria())
    before = Path(result['output']).read_bytes()
    studio.edit_script(studio.script + '\nVoice: New line.')
    with pytest.raises(ValueError, match='differs'):
        studio.inspect_silence(audio.SilenceCriteria())
    assert Path(result['output']).read_bytes() == before


def test_strictly_negative_subnormal_threshold_never_admits_full_scale(tmp_path):
    path = tmp_path / 'actual.wav'
    pcm(path, [-32768, 32767, -32767, 0])
    chosen = audio.SilenceCriteria(-5e-324, 1 / 8000)
    assert chosen.threshold_dbfs < 0 and chosen.amplitude_limit() == 32767
    report = audio.measure_peak(path, silence=chosen)['silence_review']
    assert [(row['start_frame'], row['end_frame']) for row in report['intervals']] == [(1, 4)]
    exact_zero = review(path, 0)['silence_review']
    assert [(row['start_frame'], row['end_frame']) for row in exact_zero['intervals']] == [(0, 4)]


def test_source_revocation_during_actual_report_staging_refuses_commit(rendered, tmp_path, monkeypatch):
    from carr_library.research import export_file
    _, _, _, result, broker, service, _ = rendered
    original = tmp_path / 'authoritative-source.txt'
    original.write_bytes(b'current-source')
    output = tmp_path / 'review.json'
    factory, staged = export_file.NamedTemporaryFile, []
    class ChangedAfterWrite:
        def __init__(self, context):
            self.context = context
        def __enter__(self):
            self.stream = self.context.__enter__()
            return self
        def __exit__(self, *args):
            return self.context.__exit__(*args)
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def write(self, value):
            count = self.stream.write(value)
            staged.append(Path(self.stream.name))
            original.write_bytes(b'revoked-source')
            return count
    def temporary(*args, **kwargs):
        return ChangedAfterWrite(factory(*args, **kwargs))
    def guard():
        if original.read_bytes() != b'current-source':
            raise ValueError('Original source revoked during staging.')
    monkeypatch.setattr(export_file, 'NamedTemporaryFile', temporary)
    with pytest.raises(ValueError, match='revoked during staging'):
        service.inspect_silence(result['run_key'], criteria=audio.SilenceCriteria(-192, .1),
                               source_guard=guard, output=output)
    assert len(staged) == 1 and not staged[0].exists() and not output.exists()
    assert broker.snapshot()['leases'] == []
