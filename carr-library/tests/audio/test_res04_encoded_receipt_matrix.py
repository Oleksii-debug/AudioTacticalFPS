"""Real encoded listening copies remain bound to verified completion receipts."""
from array import array
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import sys
import wave

import pytest
from carr_library.audio import production
from carr_library.audio.models import SAMPLE_RATES
from carr_library.audio.peak_guard import encode_peak_guard

FORMATS = ('flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'ogg', 'aac', 'wma')


@pytest.fixture(scope='module')
def ffmpeg():
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary or not Path(binary).is_file():
        pytest.skip('Requires installed FFmpeg')
    return Path(binary).absolute()


def make_master(path, rate, frames):
    samples = array('h', (sample for i in range(frames) for sample in (
        round(4200*math.sin(2*math.pi*220*i/rate)),
        round(2900*math.sin(2*math.pi*330*i/rate)))))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(samples.tobytes())


def record(path):
    return dict(name=path.name, size=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())


def mutate(path):
    info = path.stat()
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))


@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('milliseconds', (120, 1100))
def test_encoded_completion_reuse_and_rejection(tmp_path, monkeypatch, ffmpeg, format, rate, milliseconds):
    frames = round(rate*milliseconds/1000)
    master = tmp_path/'master.wav'
    make_master(master, rate, frames)
    chapter = tmp_path/'chapter-000001.wav'; stem = tmp_path/'stem-001.wav'
    shutil.copyfile(master, chapter); shutil.copyfile(master, stem)
    for name in ('timeline.json', 'subtitles.srt', 'chapters.ffmeta'):
        (tmp_path/name).write_text('Synthetic receipt fixture', encoding='utf-8')
    output = tmp_path/('master.'+format)
    source_hash = record(master)['sha256']
    report, decision = encode_peak_guard(master, output, ffmpeg=ffmpeg, format=format)
    assert record(master)['sha256'] == source_hash
    assert report['sha256'] == record(output)['sha256']
    assert report['true_peak_dbfs'] is None or report['true_peak_dbfs'] < -5
    assert decision['gain_db'] == 0
    if milliseconds == 1100:
        assert report['status'] == 'measured'
        assert report['integrated_lufs'] is not None
    plan = production.parse_script(
        f'[output format={format} sample_rate={rate} stems=true]\n# Chapter\nAlice: One.')
    paths = [master, output, chapter, *(tmp_path/name for name in ('timeline.json', 'subtitles.srt', 'chapters.ffmeta')), stem]
    receipt = dict(schema_version=1, run_key='encoded-fixture', status='complete', output_name=output.name,
                   sample_rate=rate, frames=frames, duration_seconds=frames/rate, stem_names=[stem.name],
                   measurement_artifact=master.name, files=[record(p) for p in paths],
                   encoded_measurements=report, encoded_peak_guard=decision)
    marker = tmp_path/'complete.json'
    def save(value):
        marker.write_text(json.dumps(value), encoding='utf-8')
    def verify():
        return production._verified_output(tmp_path, 'encoded-fixture', lambda: False, plan=plan)
    save(receipt)
    assert verify() == receipt
    for field in ('encoded_measurements', 'encoded_peak_guard'):
        invalid = deepcopy(receipt)
        del invalid[field]
        save(invalid)
        assert verify() is None
    invalid = deepcopy(receipt)
    invalid['encoded_measurements']['sha256'] = '0'*64
    save(invalid)
    assert verify() is None
    invalid = deepcopy(receipt)
    invalid['encoded_peak_guard']['gain_db'] = -1
    save(invalid)
    assert verify() is None
    save(receipt)
    original = production.sha256_file
    changed = False
    def hash_then_mutate(path, **kwargs):
        nonlocal changed
        if path == stem:
            mutate(output)
            changed = True
        return original(path, **kwargs)
    monkeypatch.setattr(production, 'sha256_file', hash_then_mutate)
    try:
        result = verify()
    except RuntimeError as exc:
        assert 'changed' in str(exc).lower()
        result = None
    assert changed and result is None
    assert record(master)['sha256'] == source_hash
    print(format, rate, milliseconds, report['integrated_lufs'], report['true_peak_dbfs'], decision['status'])



@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('boundary', ('before_admission', 'after_flush'))
@pytest.mark.parametrize('action', ('replace', 'rewrite', 'cancel', 'clean'))
def test_measured_copy_final_publication_boundary(tmp_path, monkeypatch, ffmpeg,
                                                  format, boundary, action):
    """Use the real encoder, decoder and publisher at both Stop boundaries."""
    from carr_library.audio import jobs, peak_guard

    master = tmp_path / 'master.wav'
    make_master(master, 48000, 48000)
    original_hash = record(master)['sha256']
    output = tmp_path / ('master.' + format)
    original_publish = peak_guard.publish_noreplace
    fired = False
    stopped = False

    def inject(stage):
        nonlocal fired, stopped
        assert not fired
        fired = True
        if action == 'rewrite':
            mutate(stage)
        elif action == 'replace':
            info = stage.stat()
            raw = stage.read_bytes()
            replacement = stage.with_name('replacement')
            replacement.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
            os.replace(replacement, stage)
        elif action == 'cancel':
            stopped = True

    def publication(stage, destination, **kwargs):
        if boundary == 'before_admission':
            inject(stage)
        else:
            original_cancelled = kwargs['cancelled']
            calls = 0

            def cancelled():
                nonlocal calls
                calls += 1
                if calls == 2:
                    # The current publisher calls Stop again after closing
                    # the writable fsync handle, before its native rename.
                    inject(stage)
                return original_cancelled()

            kwargs['cancelled'] = cancelled
        return original_publish(stage, destination, **kwargs)

    monkeypatch.setattr(peak_guard, 'publish_noreplace', publication)
    kwargs = dict(ffmpeg=ffmpeg, format=format, cancelled=lambda: stopped)
    if action == 'clean':
        report, decision = encode_peak_guard(master, output, **kwargs)
        assert report['sha256'] == record(output)['sha256']
        assert decision['gain_db'] == 0
    elif action == 'cancel':
        with pytest.raises(jobs.RenderCancelled):
            encode_peak_guard(master, output, **kwargs)
        assert not output.exists()
    else:
        with pytest.raises((RuntimeError, ValueError), match='changed'):
            encode_peak_guard(master, output, **kwargs)
        assert not output.exists()
    assert fired
    assert record(master)['sha256'] == original_hash
    assert not list(tmp_path.glob('.peak-guard-*'))


def make_intersample_peak_master(path):
    """Quarter-rate signal: every PCM sample is legal, reconstructed peaks are not."""
    samples = array('h', (sample for i in range(48000) for sample in (
        (31000, 31000, -31000, -31000)[i % 4],
        (30000, 30000, -30000, -30000)[i % 4])))
    if sys.byteorder != 'little':
        samples.byteswap()
    pcm = samples.tobytes()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm)
    return pcm


@pytest.mark.parametrize('format', FORMATS)
def test_native_intersample_peak_correction(tmp_path, ffmpeg, format):
    """Measure the actual uncorrected and corrected exports, not a mock peak."""
    import subprocess
    from carr_library.audio import ffmpeg as audio, peak_guard
    from carr_library.audio.export_measurement import measure_encoded_output

    master = tmp_path / 'master.wav'
    pcm = make_intersample_peak_master(master)
    original = sha256(master.read_bytes()).hexdigest()
    reference = tmp_path / ('uncorrected.' + format)
    audio.transcode(master, reference, ffmpeg=ffmpeg, format=format)
    initial = measure_encoded_output(reference, format=format, ffmpeg=ffmpeg)
    assert initial['true_peak_dbfs'] > 0
    target = tmp_path / ('guarded.' + format)
    report, decision = encode_peak_guard(master, target, ffmpeg=ffmpeg, format=format)
    assert report == measure_encoded_output(target, format=format, ffmpeg=ffmpeg)
    assert peak_guard.peak_guard_matches(decision, report)
    assert decision['initial_true_peak_dbfs'] == initial['true_peak_dbfs']
    assert report['sha256'] == sha256(target.read_bytes()).hexdigest()
    if format in peak_guard.LOSSLESS:
        assert decision['status'] == 'over_full_scale'
        assert decision['attempts'] == 1 and decision['gain_db'] == 0
        assert report['true_peak_dbfs'] == initial['true_peak_dbfs']
        decoded = subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error',
            '-i', str(target), '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', '-'],
            check=True, capture_output=True, timeout=30).stdout
        assert decoded == pcm
    else:
        assert decision['status'] == 'corrected'
        assert 2 <= decision['attempts'] <= peak_guard.MAX_ATTEMPTS
        assert -peak_guard.MAX_ATTENUATION_DB <= decision['gain_db'] < 0
        assert report['true_peak_dbfs'] <= 0
    assert sha256(master.read_bytes()).hexdigest() == original
    assert not list(tmp_path.glob('.peak-guard-*'))
    assert not list(tmp_path.glob('.encode-*'))
    print(format, initial['true_peak_dbfs'], report['true_peak_dbfs'], decision['gain_db'], decision['attempts'])


@pytest.mark.parametrize('format', tuple(value for value in FORMATS if value not in ('flac', 'aiff')))
def test_native_intersample_peak_cancel_before_retry(tmp_path, monkeypatch, ffmpeg, format):
    """Stop after a real overshoot measurement, before a correction is admitted."""
    from carr_library.audio import jobs, peak_guard

    master = tmp_path / 'master.wav'
    make_intersample_peak_master(master)
    original = sha256(master.read_bytes()).hexdigest()
    target = tmp_path / ('guarded.' + format)
    measure = peak_guard.measure_encoded_output
    peaks = []

    def measure_then_stop(*args, **kwargs):
        report = measure(*args, **kwargs)
        peaks.append(report['true_peak_dbfs'])
        return report

    monkeypatch.setattr(peak_guard, 'measure_encoded_output', measure_then_stop)
    with pytest.raises(jobs.RenderCancelled):
        encode_peak_guard(master, target, ffmpeg=ffmpeg, format=format,
                          cancelled=lambda: bool(peaks))
    assert len(peaks) == 1 and peaks[0] > 0
    assert not target.exists()
    assert not list(tmp_path.glob('.peak-guard-*'))
    assert not list(tmp_path.glob('.encode-*'))
    assert sha256(master.read_bytes()).hexdigest() == original


@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('amplitude', (0, 2), ids=('silence', 'below_gate'))
def test_encoded_below_loudness_gate(tmp_path, ffmpeg, format, amplitude):
    """Unknown integrated loudness is not a measured zero or a peak correction."""
    from carr_library.audio import peak_guard
    from carr_library.audio.export_measurement import (encoded_measurement_matches,
                                                        measure_encoded_output)

    rate = 48000
    master = tmp_path / 'master.wav'
    samples = array('h', (sample for i in range(rate * 2) for sample in (
        round(amplitude * math.sin(2 * math.pi * 220 * i / rate)),
        round(amplitude * math.sin(2 * math.pi * 330 * i / rate)))))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(master), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(samples.tobytes())
    original = record(master)['sha256']
    output = tmp_path / ('master.' + format)
    report, decision = encode_peak_guard(master, output, ffmpeg=ffmpeg, format=format)
    assert report == measure_encoded_output(output, format=format, ffmpeg=ffmpeg)
    assert encoded_measurement_matches(report, output.name, [record(output)])
    assert peak_guard.peak_guard_matches(decision, report)
    assert report['integrated_lufs'] is None
    assert report['status'] == 'unmeasurable'
    peak = report['true_peak_dbfs']
    # Lossy decoders can introduce numerical residue even for zero PCM.
    # A quiet finite peak must remain distinct from an unknown peak.
    assert peak is None or peak < -70
    assert report['true_peak_over_full_scale'] is (None if peak is None else False)
    assert decision == dict(attempts=1, gain_db=0.0, initial_true_peak_dbfs=peak,
                            status='unknown' if peak is None else 'within_full_scale')
    if format in peak_guard.LOSSLESS:
        assert (peak is None) == (amplitude == 0)
    assert record(master)['sha256'] == original
    assert not list(tmp_path.glob('.peak-guard-*'))
    assert not list(tmp_path.glob('.encode-*'))
    print(format, amplitude, report['integrated_lufs'], peak, decision['status'])


@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('action', ('unchanged', 'stop', 'replace', 'rewrite'))
def test_encoded_measurement_final_stop_boundary(tmp_path, monkeypatch, ffmpeg, format, action):
    """The last Stop callback must settle inside the verified measurement lease."""
    from carr_library.audio import export_measurement, jobs

    master = tmp_path / 'master.wav'
    make_master(master, 48000, 48000)
    source_hash = record(master)['sha256']
    output = tmp_path / ('master.' + format)
    encode_peak_guard(master, output, ffmpeg=ffmpeg, format=format)
    original = output.read_bytes()
    replacement = tmp_path / ('replacement.' + format)
    replacement.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    real_hash = export_measurement.sha256_file
    state = {'hashed': False, 'callback': False, 'changed': False, 'blocked': False}

    def hash_then_arm(*args, **kwargs):
        digest = real_hash(*args, **kwargs)
        state['hashed'] = True
        return digest

    def cancelled():
        if not state['hashed'] or state['callback']:
            return False
        state['callback'] = True
        if action == 'stop':
            return True
        if action in ('replace', 'rewrite'):
            try:
                if action == 'replace':
                    os.replace(replacement, output)
                else:
                    mutate(output)
                state['changed'] = True
            except PermissionError:
                # Native Windows leases can deny the mutation before it happens.
                state['blocked'] = True
        return False

    monkeypatch.setattr(export_measurement, 'sha256_file', hash_then_arm)
    if action == 'stop':
        with pytest.raises(jobs.RenderCancelled):
            export_measurement.measure_encoded_output(output, format=format, ffmpeg=ffmpeg,
                                                      cancelled=cancelled)
        assert output.read_bytes() == original
    else:
        report = None
        try:
            report = export_measurement.measure_encoded_output(output, format=format, ffmpeg=ffmpeg,
                                                               cancelled=cancelled)
        except RuntimeError as exc:
            assert state['changed'] and 'changed' in str(exc).lower()
        if state['changed']:
            assert report is None, 'stale measurement returned after final callback changed audio'
            assert output.read_bytes() != original
        else:
            assert action == 'unchanged' or state['blocked']
            assert output.read_bytes() == original
            assert report is not None and report['sha256'] == sha256(original).hexdigest()
    assert state['hashed'] and state['callback']
    assert record(master)['sha256'] == source_hash


@pytest.mark.parametrize('format', ('flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'ogg', 'aac', 'wma'))
@pytest.mark.parametrize('action', ('unchanged', 'stop', 'replace', 'rewrite'))
def test_encoded_candidate_status_boundary(tmp_path, ffmpeg, format, action):
    """The status callback cannot substitute a different valid encoded programme."""
    from carr_library.audio import ffmpeg as audio, jobs

    master = tmp_path / 'master.wav'
    make_master(master, 48000, 48000)
    source_hash = record(master)['sha256']
    other = tmp_path / 'other.wav'
    make_master(other, 48000, 24000)
    replacement = tmp_path / ('replacement.' + format)
    audio.transcode(other, replacement, ffmpeg=ffmpeg, format=format)
    different = replacement.read_bytes()
    output = tmp_path / ('master.' + format)
    state = {'called': False, 'changed': False, 'blocked': False, 'original': None}

    def status(text):
        if state['called'] or text != 'Measuring the decoded listening copy.':
            return
        state['called'] = True
        candidate = next(tmp_path.glob('.peak-guard-*/' + output.name))
        state['original'] = candidate.read_bytes()
        assert state['original'] != different
        try:
            if action == 'replace':
                os.replace(replacement, candidate)
            elif action == 'rewrite':
                candidate.write_bytes(different)
            else:
                return
            state['changed'] = True
        except PermissionError:
            state['blocked'] = True

    kwargs = dict(ffmpeg=ffmpeg, format=format, on_status=status,
                  cancelled=lambda: action == 'stop' and state['called'])
    if action == 'stop':
        with pytest.raises(jobs.RenderCancelled):
            encode_peak_guard(master, output, **kwargs)
        assert not output.exists()
    else:
        report = None
        try:
            report, _ = encode_peak_guard(master, output, **kwargs)
        except RuntimeError as exc:
            assert state['changed'] and 'changed' in str(exc).lower()
        if state['changed']:
            assert report is None, 'different valid audio accepted after status callback'
            assert not output.exists()
        else:
            assert action == 'unchanged' or state['blocked']
            assert report is not None
            assert output.read_bytes() == state['original']
            assert report['sha256'] == record(output)['sha256']
    assert state['called']
    assert record(master)['sha256'] == source_hash
    assert not list(tmp_path.glob('.peak-guard-*'))
