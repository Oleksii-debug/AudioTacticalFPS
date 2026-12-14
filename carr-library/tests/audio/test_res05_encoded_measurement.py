"""Encoded loudness is independent of the exact PCM master/timeline."""
from array import array
import hashlib
import json
import math
import random
from pathlib import Path
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.export_measurement import measure_encoded_output
from carr_library.audio.jobs import RenderCancelled


FORMATS = ('flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'ogg', 'aac', 'wma')


@pytest.fixture
def binary():
    path = shutil.which('ffmpeg')
    if not path:
        pytest.skip('Requires installed FFmpeg')
    return Path(path)


def pcm(path, *, rate=48000, material='dynamic'):
    rng = random.Random(37)
    frames = round(rate * (0.2 if material == 'short' else 2.125))
    data = array('h')
    for i in range(frames):
        if material == 'silence':
            left = right = 0
        elif material == 'transient':
            # Bounded deterministic impulses and alternating high-frequency bursts.
            # Lossy reconstruction may exceed the original sample/true peak.
            amp = 13000 if i % (rate // 8) < rate // 100 else 280
            left = round(amp * (1 if rng.random() > .5 else -1))
            right = round(amp * math.sin(2 * math.pi * 3001 * i / rate))
        else:
            amp = (1600, 9000, 2500, 6000)[(i // (rate // 2)) % 4]
            left = round(amp * (.8 * math.sin(2 * math.pi * 220 * i / rate)
                                + .2 * math.sin(2 * math.pi * 997 * i / rate)))
            right = round(amp * math.sin(2 * math.pi * 331 * i / rate))
        data.extend((left, right))
    if sys.byteorder != 'little':
        data.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', ''))
        stream.writeframes(data.tobytes())
    return path


@pytest.mark.parametrize('rate,material', [(24000, 'dynamic'), (48000, 'dynamic'), (48000, 'transient')])
@pytest.mark.parametrize('format', FORMATS)
def test_native_encoded_measurement(tmp_path, binary, rate, material, format):
    source = pcm(tmp_path / 'майстер.wav', rate=rate, material=material)
    original = source.read_bytes()
    target = tmp_path / ('слухання.' + format)
    metadata = tmp_path / 'chapters.ffmeta'
    metadata.write_text(';FFMETADATA1\ntitle=Qualification\n[CHAPTER]\n'
                        'TIMEBASE=1/1000\nSTART=0\nEND=2125\ntitle=Розділ\n', encoding='utf-8')
    audio.transcode(source, target, ffmpeg=binary, format=format, metadata=metadata)
    encoded = target.read_bytes()
    master = audio.measure_loudness(source, ffmpeg=binary)
    actual = measure_encoded_output(target, format=format, ffmpeg=binary)
    assert actual['artifact'] == target.name and actual['format'] == format
    assert actual['status'] == 'measured'
    assert actual['sha256'] == hashlib.sha256(encoded).hexdigest()
    assert math.isfinite(actual['integrated_lufs']) and math.isfinite(actual['true_peak_dbfs'])
    assert actual['true_peak_over_full_scale'] == (actual['true_peak_dbfs'] > 0)
    if format in ('flac', 'aiff'):
        assert abs(actual['integrated_lufs'] - master['integrated_lufs']) <= .05
        assert abs(actual['true_peak_dbfs'] - master['true_peak_dbfs']) <= .05
    assert source.read_bytes() == original and target.read_bytes() == encoded
    print('ENCODED ' + json.dumps(dict(rate=rate, material=material, format=format,
        master=master, encoded=actual, bytes=len(encoded)), ensure_ascii=False))


@pytest.mark.parametrize('material', ['silence', 'short'])
@pytest.mark.parametrize('format', ['flac', 'mp3', 'aac'])
def test_undefined_loudness(tmp_path, binary, format, material):
    source = pcm(tmp_path / 'master.wav', material=material)
    target = tmp_path / ('master.' + format)
    audio.transcode(source, target, ffmpeg=binary, format=format)
    actual = measure_encoded_output(target, format=format, ffmpeg=binary)
    assert actual['integrated_lufs'] is None
    assert actual['status'] == 'unmeasurable'
    print('UNDEFINED ' + json.dumps(dict(material=material, format=format, encoded=actual)))


GOOD = '{"input_i":"-18.01","input_tp":"0.30","input_lra":"2.0"}'


@pytest.mark.parametrize('log', ['', '{}', GOOD + GOOD, '{"input_i":"-18"}',
    '{"input_i":"nonsense","input_tp":"-1","input_lra":"0"}'])
def test_invalid_measurement_is_not_success(tmp_path, monkeypatch, log):
    target = tmp_path / 'master.mp3'
    target.write_bytes(b'fake')
    monkeypatch.setattr(audio, 'run_ffmpeg', lambda *a, **k: log)
    with pytest.raises(RuntimeError, match='measurement'):
        measure_encoded_output(target, format='mp3', ffmpeg=None)


def test_float_peak_is_not_clamped(tmp_path, monkeypatch):
    target = tmp_path / 'master.mp3'
    target.write_bytes(b'fake')
    def run(binary, args, **kwargs):
        assert args[:6] == ['-nostats', '-xerror', '-protocol_whitelist', 'file', '-f', 'mp3']
        assert args[-3:] == ['-f', 'null', '-']
        return GOOD
    monkeypatch.setattr(audio, 'run_ffmpeg', run)
    result = measure_encoded_output(target, format='mp3', ffmpeg=None)
    assert result['true_peak_dbfs'] == .3 and result['true_peak_over_full_scale'] is True


def test_cancellation_precedes_io(tmp_path):
    with pytest.raises(RenderCancelled):
        measure_encoded_output(tmp_path / 'missing.mp3', format='mp3', ffmpeg=None, cancelled=lambda: True)


def test_cancellation_after_native_return(tmp_path, monkeypatch):
    target = tmp_path / 'master.mp3'
    target.write_bytes(b'fake')
    stopped = False
    def run(*a, **k):
        nonlocal stopped
        stopped = True
        return GOOD
    monkeypatch.setattr(audio, 'run_ffmpeg', run)
    with pytest.raises(RenderCancelled):
        measure_encoded_output(target, format='mp3', ffmpeg=None, cancelled=lambda: stopped)


@pytest.mark.skipif(sys.platform == 'win32', reason='Native Windows write denial requires separate qualification')
def test_input_mutation_rejected(tmp_path, monkeypatch):
    target = tmp_path / 'master.mp3'
    target.write_bytes(b'fake')
    def run(*a, **k):
        target.write_bytes(b'evil')
        return GOOD
    monkeypatch.setattr(audio, 'run_ffmpeg', run)
    with pytest.raises(RuntimeError, match='changed'):
        measure_encoded_output(target, format='mp3', ffmpeg=None)


@pytest.mark.parametrize('format', ['wav', 'concat', 'https', None, []])
def test_invalid_format_precedes_io(tmp_path, format):
    with pytest.raises(ValueError, match='supported'):
        measure_encoded_output(tmp_path / 'missing', format=format, ffmpeg=None)


def test_empty_file_rejected(tmp_path):
    target = tmp_path / 'master.mp3'
    target.touch()
    with pytest.raises(ValueError, match='empty'):
        measure_encoded_output(target, format='mp3', ffmpeg=None)


def test_real_invalid_payload_rejected(tmp_path, binary):
    target = tmp_path / 'master.mp3'
    target.write_bytes(b'not an audio stream')
    with pytest.raises(Exception):
        measure_encoded_output(target, format='mp3', ffmpeg=binary)


def test_retained_receipt_binds_format_checksum_and_measurement(tmp_path, monkeypatch):
    from carr_library.audio.export_measurement import encoded_measurement_matches
    target = tmp_path / 'master.mp3'
    target.write_bytes(b'fake')
    monkeypatch.setattr(audio, 'run_ffmpeg', lambda *a, **k: GOOD)
    report = measure_encoded_output(target, format='mp3', ffmpeg=None)
    files = [{'name': target.name, 'sha256': report['sha256']}]
    assert encoded_measurement_matches(report, target.name, files)
    for key, bad in [('artifact', 'master.wav'), ('format', 'aac'), ('sha256', '0' * 64),
                     ('integrated_lufs', True), ('integrated_lufs', 10**400), ('true_peak_dbfs', float('nan')),
                     ('loudness_range_lu', []), ('status', 'unmeasurable'),
                     ('true_peak_over_full_scale', 1), ('measurement', 'PCM16')]:
        assert not encoded_measurement_matches({**report, key: bad}, target.name, files)
    for key in ('integrated_lufs', 'true_peak_dbfs', 'loudness_range_lu', 'true_peak_over_full_scale'):
        assert not encoded_measurement_matches({k: v for k, v in report.items() if k != key}, target.name, files)
    for bad_files in ([], files + files, [{'name': target.name, 'sha256': '0' * 64}]):
        assert not encoded_measurement_matches(report, target.name, bad_files)
    assert not encoded_measurement_matches(None, target.name, files)
    assert not encoded_measurement_matches(report, 'master.wav', files)


@pytest.mark.parametrize('rate,frames,format', [
    (rate, frames, fmt) for rate in (24000, 48000)
    for frames in (1, 8) for fmt in ('flac', 'aiff', 'opus')
] + [(24000, 32, 'opus'), (24000, 64, 'opus')])
def test_tiny_decoded_peak_drain(tmp_path, binary, rate, frames, format):
    import subprocess
    from carr_library.audio.export_measurement import encoded_measurement_matches
    from carr_library.audio.loudness_measurement import parse_loudnorm_input
    from carr_library.audio.peak_guard import encode_peak_guard, peak_guard_matches
    source = tmp_path / 'master.wav'
    values = array('h', (v for i in range(frames) for v in
        ((24000, 24000, -24000, -24000)[i % 4], -(24000, 24000, -24000, -24000)[i % 4])))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = source.read_bytes()
    target = tmp_path / ('master.' + format)
    audio.transcode(source, target, ffmpeg=binary, format=format)
    encoded = target.read_bytes()
    def direct(prefix):
        log = subprocess.run([str(binary), '-hide_banner', '-nostdin', '-nostats',
            '-i', str(target), '-map', '0:a:0', '-af',
            prefix + 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json',
            '-f', 'null', '-'], capture_output=True, check=True, timeout=30)
        return parse_loudnorm_input(log.stderr.decode('utf-8', errors='replace'))
    before = direct('')
    expected = before['true_peak_dbfs']
    if expected is None:
        expected = direct('apad=whole_dur=1,')['true_peak_dbfs']
    report = measure_encoded_output(target, format=format, ffmpeg=binary)
    assert report['true_peak_dbfs'] == expected
    assert report['integrated_lufs'] == before['integrated_lufs']
    assert report['loudness_range_lu'] == before['loudness_range_lu']
    assert target.read_bytes() == encoded and source.read_bytes() == original
    assert encoded_measurement_matches(report, target.name,
        [{'name': target.name, 'sha256': hashlib.sha256(encoded).hexdigest()}])
    if format in ('flac', 'aiff'):
        assert expected is not None
        if frames == 8:
            assert expected > 0
    target.unlink()
    final, decision = encode_peak_guard(source, target, ffmpeg=binary, format=format)
    assert peak_guard_matches(decision, final)
    assert source.read_bytes() == original
    if expected is not None and expected > 0:
        if format == 'opus':
            assert decision['status'] == 'corrected' and final['true_peak_dbfs'] <= 0
        else:
            assert decision['status'] == 'over_full_scale' and decision['gain_db'] == 0
    print('TINY_DECODED', rate, frames, format, before['true_peak_dbfs'], expected, decision)


@pytest.mark.parametrize('stop_at', [1, 2])
def test_decoded_peak_drain_cancelled(tmp_path, monkeypatch, stop_at):
    target = tmp_path / 'master.flac'
    target.write_bytes(b'fixture')
    calls = []
    def run(*a, **k):
        calls.append(a)
        return '{"input_i":"-inf","input_tp":"-inf","input_lra":"0.0"}'
    monkeypatch.setattr(audio, 'run_ffmpeg', run)
    with pytest.raises(RenderCancelled):
        measure_encoded_output(target, format='flac', ffmpeg=None,
                               cancelled=lambda: len(calls) >= stop_at)
    assert len(calls) == stop_at and target.read_bytes() == b'fixture'


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('frames', [1, 8, 32, 63, 128])
@pytest.mark.parametrize('gain_db', [0, -2])
def test_tiny_opus_resampling_drains_exact_timeline(tmp_path, binary, rate, frames, gain_db):
    import struct
    import subprocess
    source = tmp_path / 'master.wav'
    values = array('h', (v for i in range(frames) for v in
        ((24000, 24000, -24000, -24000)[i % 4], -(24000, 24000, -24000, -24000)[i % 4])))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = source.read_bytes()
    target = tmp_path / 'master.opus'
    audio.transcode(source, target, ffmpeg=binary, format='opus', gain_db=gain_db)
    payload = subprocess.run([str(binary), '-hide_banner', '-nostdin', '-v', 'error',
        '-xerror', '-i', str(target), '-map', '0:a:0', '-c:a', 'pcm_f32le',
        '-f', 'f32le', '-'], capture_output=True, check=True, timeout=30).stdout
    expected = (frames * 48000 + rate - 1) // rate
    assert len(payload) == expected * 2 * 4
    samples = struct.unpack('<' + 'f' * (expected * 2), payload)
    assert all(math.isfinite(sample) for sample in samples)
    assert any(abs(sample) > .001 for sample in samples)
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('.encode-*'))


@pytest.mark.parametrize('rate', [8000, 24000, 48000, 96000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('frames', [1, 8, 15, 16, 17, 128])
def test_tiny_flac_lossless_block_geometry(tmp_path, binary, rate, channels, frames):
    import struct
    import subprocess
    source = tmp_path / 'master.wav'
    pcm = struct.pack('<' + 'h' * (frames * channels), *(
        24000 if (i // channels + i % channels) % 4 < 2 else -24000
        for i in range(frames * channels)))
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', ''))
        stream.writeframes(pcm)
    original = source.read_bytes()
    target = tmp_path / 'master.flac'
    audio.transcode(source, target, ffmpeg=binary, format='flac')
    decoded = subprocess.run([str(binary), '-hide_banner', '-nostdin', '-v', 'error',
        '-xerror', '-i', str(target), '-map', '0:a:0', '-c:a', 'pcm_s16le',
        '-f', 's16le', '-'], capture_output=True, check=True, timeout=30).stdout
    assert decoded == pcm and source.read_bytes() == original
    header = target.read_bytes()[:42]
    assert header[:4] == b'fLaC' and header[4] & 127 == 0
    low, high = struct.unpack('>HH', header[8:12])
    assert 16 <= low <= high <= 65535
    assert int.from_bytes(header[18:26], 'big') & ((1 << 36) - 1) == frames
    assert header[26:42] == hashlib.md5(pcm).digest()
    assert not list(tmp_path.glob('.encode-*'))


def test_encoded_measurement_stop_after_empty_observation(tmp_path, monkeypatch):
    from carr_library.audio import export_measurement as em
    target = tmp_path / 'майстер.flac'
    target.touch()
    stopped = False
    original = em.regular_file

    def observe(path):
        nonlocal stopped
        info = original(path)
        stopped = True
        return info

    with monkeypatch.context() as patch:
        patch.setattr(em, 'regular_file', observe)
        with pytest.raises(RenderCancelled):
            em.measure_encoded_output(target, format='flac', ffmpeg=None,
                                      cancelled=lambda: stopped)
    with pytest.raises(ValueError, match='empty'):
        em.measure_encoded_output(target, format='flac', ffmpeg=None)
    assert target.read_bytes() == b''


@pytest.mark.parametrize('cleanup_error', [False, True])
def test_encoded_measurement_settles_final_reader_exit(tmp_path, binary, monkeypatch, cleanup_error):
    from contextlib import contextmanager
    from carr_library.audio import export_measurement as em
    source = pcm(tmp_path / 'майстер.wav')
    target = tmp_path / 'майстер.flac'
    audio.transcode(source, target, ffmpeg=binary, format='flac')
    original, encoded = source.read_bytes(), target.read_bytes()
    stopped = False
    closed = []
    failure = OSError('final reader cleanup')
    reader = em.verified_reader

    @contextmanager
    def observed(*args, **kwargs):
        nonlocal stopped
        with reader(*args, **kwargs) as stream:
            yield stream
        closed.append(True)
        stopped = True
        if cleanup_error:
            raise failure

    with monkeypatch.context() as patch:
        patch.setattr(em, 'verified_reader', observed)
        with pytest.raises(OSError if cleanup_error else RenderCancelled) as caught:
            em.measure_encoded_output(target, format='flac', ffmpeg=binary,
                                      cancelled=lambda: stopped)
        if cleanup_error:
            assert caught.value is failure
    assert closed == [True]
    retry = em.measure_encoded_output(target, format='flac', ffmpeg=binary)
    assert retry['status'] == 'measured'
    assert retry['sha256'] == hashlib.sha256(encoded).hexdigest()
    assert source.read_bytes() == original and target.read_bytes() == encoded
