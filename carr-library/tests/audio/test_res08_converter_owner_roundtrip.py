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
from carr_library.audio.capture_types import AudioBudget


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


@pytest.mark.parametrize('frames', [1, 15, 16, 17])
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
    if frames < 16:
        position = commands[0].index('-frame_size:a')
        assert commands[0][position + 1] == '16'
    else:
        assert '-frame_size:a' not in commands[0]
    assert (result['decoded_frames'], result['sample_rate'], result['channels'], result['pcm_bits']) == (frames, 48000, 2, bits)
    output = stage / worker.output_name(row)
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    decoded = subprocess.run([str(binary), '-v', 'error', '-nostdin', '-i', str(output),
                              '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', '-'],
                             check=True, capture_output=True, timeout=30).stdout
    assert decoded == pcm
    assert source.read_bytes() == original
    assert not (stage / 'verification.wav').exists()
