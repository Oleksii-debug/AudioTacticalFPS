"""Exercise the composed converter with its real process and processor owners."""
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget, AudioError


@pytest.fixture(scope='module')
def native_runtime():
    selected = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not selected:
        pytest.skip('Requires the configured local FFmpeg runtime')
    binary = Path(selected).resolve(strict=True)
    probe = binary.with_name('ffprobe.exe' if binary.suffix.lower() == '.exe' else 'ffprobe')
    def checksum(path):
        with path.open('rb') as stream:
            return file_digest(stream, 'sha256').hexdigest()
    return binary, {'ffmpeg_sha256': checksum(binary), 'ffprobe_sha256': checksum(probe)}


@pytest.mark.parametrize('fmt', ['wav', 'flac', 'aiff'])
def test_short_lossless_full_native_owners(tmp_path, fmt, native_runtime):
    binary, processor = native_runtime
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    source = job / 'джерело.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 1, 'NONE', 'PCM'))
        stream.writeframes((7000).to_bytes(2, 'little', signed=True))
    original = source.read_bytes()
    preset = worker.ConversionPreset(format=fmt, sample_rate=48000, channels=2, pcm_bits=24)
    row = {'index': 1, 'name': source.name, 'retained': source.name, 'bytes': len(original),
           'sha256': sha256(original).hexdigest(), 'container': 'wav', 'stream_index': 0,
           'preset': preset.to_dict()}
    definition = {'processor': processor}
    budget = AudioBudget(timeout=30, max_output_bytes=16 * 1024**2, threads=1,
                         max_alloc_bytes=64 * 1024**2, reserve_disk_bytes=0,
                         max_staging_files=32)
    result = worker.convert_item(job, definition, row, stage, selected=binary,
                                 cancelled=lambda: False, budget=budget)
    output = stage / worker.output_name(row)
    assert result['path'] == output.name
    assert (result['decoded_frames'], result['sample_rate'], result['channels'], result['pcm_bits']) == (6, 48000, 2, 24)
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    assert source.read_bytes() == original
    assert not (stage / 'verification.wav').exists()
    decoded = subprocess.run([str(binary), '-v', 'error', '-nostdin', '-i', str(output),
                              '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', '-'],
                             check=True, capture_output=True, timeout=30).stdout
    assert len(decoded) == 6 * 2 * 2 and any(decoded)
    (tmp_path / 'native-owner.json').write_text(
        json.dumps({'status': 'PASS', 'source_sha256': row['sha256'],
                    'processor': definition['processor'], 'output': result,
                    'decoded_bytes': len(decoded)}, ensure_ascii=False, indent=2)+'\n',
        encoding='utf-8')


def input_fixture(job, binary, kind, rate, frames):
    width = 1 if kind == 'wav8' else 4 if kind == 'wav32' else 3
    source_pcm, expected_pcm24 = bytearray(), bytearray()
    for index in range(frames):
        for channel in range(2):
            value = (0x123457 + index * 17) if channel == 0 else (-0x234569 - index * 19)
            if width == 1:
                unsigned = 160 + index % 13 if channel == 0 else 64 - index % 11
                source_pcm.append(unsigned)
                value = (unsigned - 128) << 16
            else:
                # The 32-bit source is exactly representable at the chosen
                # 24-bit target, while still carrying detail below PCM16.
                source_pcm.extend((value << 8 if width == 4 else value).to_bytes(width, 'little', signed=True))
            expected_pcm24.extend(value.to_bytes(3, 'little', signed=True))
    seed = job.parent / 'seed.wav'
    write_input_pcm(seed, source_pcm, width, rate)
    if kind.startswith('wav'):
        source = job / 'source.wav'
        seed.replace(source)
        return source, 'wav', width, bytes(source_pcm), bytes(expected_pcm24)
    container = 'flac' if kind == 'flac24' else 'aiff'
    source = job / ('source.' + container)
    options = (['-c:a', 'flac', '-sample_fmt', 's32', '-bits_per_raw_sample', '24',
                '-frame_size:a', '4096'] if container == 'flac' else ['-c:a', 'pcm_s24be'])
    subprocess.run([str(binary), '-v', 'error', '-nostdin', '-n', '-i', str(seed),
                    *options, '-f', container, str(source)],
                   check=True, capture_output=True, timeout=30)
    return source, container, width, bytes(source_pcm), bytes(expected_pcm24)


def write_input_pcm(path, data, width, rate):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, width, rate, 0, 'NONE', 'PCM'))
        stream.writeframes(data)


def decode_pcm24(binary, path, *, rate=None):
    options = ['-ar', str(rate)] if rate is not None else []
    return subprocess.run([str(binary), '-v', 'error', '-nostdin', '-i', str(path),
        '-map', '0:a:0', *options, '-ac', '2', '-c:a', 'pcm_s24le', '-f', 's24le', '-'],
        check=True, capture_output=True, timeout=30).stdout


def convert_retained(job, stage, source, container, native_runtime, *, rate, fmt='flac'):
    binary, processor = native_runtime
    original = source.read_bytes()
    preset = worker.ConversionPreset(format=fmt, sample_rate=rate, channels=2, pcm_bits=24)
    row = {'index': 1, 'name': source.name, 'retained': source.name, 'bytes': len(original),
           'sha256': sha256(original).hexdigest(), 'container': container, 'stream_index': 0,
           'preset': preset.to_dict()}
    result = worker.convert_item(job, {'processor': processor}, row, stage, selected=binary,
        cancelled=lambda: False, budget=AudioBudget(timeout=30, max_output_bytes=16 * 1024**2,
            threads=1, max_alloc_bytes=64 * 1024**2, reserve_disk_bytes=0, max_staging_files=32))
    output = stage / worker.output_name(row)
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    assert source.read_bytes() == original
    assert not (stage / 'verification.wav').exists()
    return result, output


@pytest.mark.parametrize('kind', ['wav8', 'wav24', 'wav32', 'flac24', 'aiff24'])
@pytest.mark.parametrize('frames', [1, 4097])
@pytest.mark.parametrize('rate', [8000, 96000])
def test_flac_accepts_known_and_unknown_source_geometry_without_precision_loss(
        tmp_path, native_runtime, kind, frames, rate):
    binary, _ = native_runtime
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    source, container, _, _, expected = input_fixture(job, binary, kind, rate, frames)
    result, output = convert_retained(job, stage, source, container, native_runtime, rate=rate)
    assert (result['decoded_frames'], result['sample_rate'], result['channels'], result['pcm_bits']) == (frames, rate, 2, 24)
    assert decode_pcm24(binary, output) == expected


@pytest.mark.parametrize('kind', ['wav8', 'wav24', 'wav32', 'flac24'])
@pytest.mark.parametrize('rates', [(8000, 48000), (96000, 8000)])
@pytest.mark.parametrize('frames', [1, 17])
def test_verified_lossless_input_uses_shared_short_resampling_at_full_precision(
        tmp_path, monkeypatch, native_runtime, kind, rates, frames):
    binary, _ = native_runtime
    source_rate, rate = rates
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    source, container, width, data, _ = input_fixture(job, binary, kind, source_rate, frames)
    calls = []
    actual_run = worker._run
    def observe(command, **options):
        calls.append(tuple(str(value) for value in command))
        return actual_run(command, **options)
    monkeypatch.setattr(worker, '_run', observe)
    # Exercise all existing lossless target codecs while varying real input
    # widths, rate direction and native FLAC input authority.
    fmt = ('wav', 'flac', 'aiff')[(('wav8', 'wav24', 'wav32', 'flac24').index(kind)
                                  + (0 if source_rate == 8000 else 1)) % 3]
    result, output = convert_retained(job, stage, source, container, native_runtime, rate=rate, fmt=fmt)
    expected_frames = max(1, round(frames * rate / source_rate))
    assert (result['decoded_frames'], result['sample_rate'], result['channels'], result['pcm_bits']) == (expected_frames, rate, 2, 24)
    encode = next(i for i, command in enumerate(calls) if command[-1] == str(output))
    assert '-af' in calls[encode] and '-xerror' in calls[encode]
    if container == 'flac':
        verified = next(i for i, command in enumerate(calls) if command[-2:] == ('null', '-'))
        assert verified < encode
    # Independent reference: append actual PCM silence to the physical input,
    # resample normally and crop bytes, without calling the production helper.
    minimum = 64 * ((source_rate + rate - 1) // rate)
    silence = bytes([128]) if width == 1 else bytes(width)
    reference = tmp_path / 'reference.wav'
    write_input_pcm(reference, data + silence * (max(0, minimum - frames) * 2), width, source_rate)
    expected = decode_pcm24(binary, reference, rate=rate)[:expected_frames * 2 * 3]
    actual = decode_pcm24(binary, output)
    assert len(actual) == len(expected) == expected_frames * 2 * 3
    values = lambda pcm: [int.from_bytes(pcm[i:i+3], 'little', signed=True) for i in range(0, len(pcm), 3)]
    assert max(map(abs, values(actual))) > 10000
    assert max(abs(a - b) for a, b in zip(values(actual), values(expected))) <= 1


def test_native_flac_extent_is_verified_before_any_derived_encoding(tmp_path, monkeypatch, native_runtime):
    binary, _ = native_runtime
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    source, container, _, _, _ = input_fixture(job, binary, 'flac24', 8000, 1)
    data = bytearray(source.read_bytes())
    packed = int.from_bytes(data[18:26], 'big')
    data[18:26] = ((packed & ~((1 << 36) - 1)) | 2).to_bytes(8, 'big')
    source.write_bytes(data)
    actual_run = worker._run
    def observe(command, **options):
        assert command[-2:] == ['null', '-'], 'No derived encoding before source extent is verified'
        return actual_run(command, **options)
    monkeypatch.setattr(worker, '_run', observe)
    with pytest.raises(AudioError, match='decoded FLAC differs from its declared frame count'):
        convert_retained(job, stage, source, container, native_runtime, rate=48000)
    assert source.read_bytes() == data and not list(stage.iterdir())


def test_unknown_flac_count_stays_unknown_but_small_final_pcm_is_retained(tmp_path, native_runtime):
    binary, _ = native_runtime
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    source, container, _, _, expected = input_fixture(job, binary, 'flac24', 48000, 1)
    data = bytearray(source.read_bytes())
    packed = int.from_bytes(data[18:26], 'big')
    data[18:26] = (packed & ~((1 << 36) - 1)).to_bytes(8, 'big')
    source.write_bytes(data)
    with source.open('rb') as stream:
        assert worker.check_declared_extent(stream, 'flac') is None
    preset = worker.ConversionPreset(format='flac', sample_rate=48000, channels=2, pcm_bits=24)
    assert worker.lossless_pcm_recipe(source, {'container': 'flac', 'stream_index': 0},
                                      preset, cancelled=lambda: False) == (None, ())
    result, output = convert_retained(job, stage, source, container, native_runtime, rate=48000)
    assert result['decoded_frames'] == 1 and decode_pcm24(binary, output) == expected


@pytest.mark.parametrize('frames', [1, 15, 16, 17, 4095, 4096, 4097])
@pytest.mark.parametrize('bits', [16, 24])
def test_tiny_flac_keeps_exact_pcm_at_encoder_block_boundary(
        tmp_path, monkeypatch, native_runtime, frames, bits):
    binary, processor = native_runtime
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    source = job / 'source.wav'
    # Distinct signed stereo samples reveal any inserted or dropped frames.
    pcm = b''.join(value.to_bytes(2, 'little', signed=True)
                   for index in range(frames) for value in (7000 + index, -3500 - index))
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, 48000, frames, 'NONE', 'PCM'))
        stream.writeframes(pcm)
    original = source.read_bytes()
    preset = worker.ConversionPreset(format='flac', sample_rate=48000, channels=2, pcm_bits=bits)
    row = {'index': 1, 'name': source.name, 'retained': source.name, 'bytes': len(original),
           'sha256': sha256(original).hexdigest(), 'container': 'wav', 'stream_index': 0,
           'preset': preset.to_dict()}
    commands = []
    actual_run = worker._run
    def observe(command, **options):
        if '-progress' in command:
            commands.append(tuple(str(value) for value in command))
        return actual_run(command, **options)
    monkeypatch.setattr(worker, '_run', observe)
    result = worker.convert_item(job, {'processor': processor}, row, stage, selected=binary,
        cancelled=lambda: False, budget=AudioBudget(timeout=30, max_output_bytes=16 * 1024**2,
            threads=1, max_alloc_bytes=64 * 1024**2, reserve_disk_bytes=0, max_staging_files=32))
    assert len(commands) == 1 and '-xerror' in commands[0]
    position = commands[0].index('-frame_size:a')
    assert commands[0][position + 1] == '4096'
    assert '-flags2' not in commands[0]
    assert (result['decoded_frames'], result['sample_rate'], result['channels'], result['pcm_bits']) == (frames, 48000, 2, bits)
    output = stage / worker.output_name(row)
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    decoded = subprocess.run([str(binary), '-v', 'error', '-nostdin', '-i', str(output),
                              '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', '-'],
                             check=True, capture_output=True, timeout=30).stdout
    assert decoded == pcm
    assert source.read_bytes() == original
    assert not (stage / 'verification.wav').exists()
