"""Exercise exact AIFF geometry through the real converter and owned runtimes."""
from hashlib import file_digest, sha256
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


def make_aiff(tmp_path, binary, rate, frames):
    source_pcm = b''.join(value.to_bytes(3, 'little', signed=True)
        for index in range(frames) for value in (1_500_001 + index * 257, -700_003 - index * 129))
    wave_path = tmp_path / 'fixture.wav'
    with wave.open(str(wave_path), 'wb') as stream:
        stream.setparams((2, 3, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(source_pcm)
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    source = job / 'джерело.aiff'
    subprocess.run([str(binary), '-v', 'error', '-nostdin', '-i', str(wave_path),
                    '-c:a', 'pcm_s24be', str(source)], check=True, capture_output=True, timeout=30)
    return job, stage, source, source_pcm


def convert(binary, processor, job, stage, source, fmt, rate):
    original = source.read_bytes()
    preset = worker.ConversionPreset(format=fmt, sample_rate=rate, channels=2, pcm_bits=24)
    row = {'index': 1, 'name': source.name, 'retained': source.name, 'bytes': len(original),
           'sha256': sha256(original).hexdigest(), 'container': 'aiff', 'stream_index': 0,
           'preset': preset.to_dict()}
    result = worker.convert_item(job, {'processor': processor}, row, stage, selected=binary,
        cancelled=lambda: False, budget=AudioBudget(timeout=30, max_output_bytes=16 * 1024**2,
            threads=1, max_alloc_bytes=64 * 1024**2, reserve_disk_bytes=0, max_staging_files=32))
    assert source.read_bytes() == original
    output = stage / worker.output_name(row)
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    assert not (stage / 'verification.wav').exists()
    decoded = subprocess.run([str(binary), '-v', 'error', '-nostdin', '-i', str(output),
                              '-map', '0:a:0', '-c:a', 'pcm_s24le', '-f', 's24le', '-'],
                             check=True, capture_output=True, timeout=30).stdout
    return result, decoded


@pytest.mark.parametrize('fmt', ['wav', 'flac', 'aiff'])
@pytest.mark.parametrize('source_rate,frames,target_rate,expected', [
    (8000, 1, 48000, 6), (48000, 1, 8000, 1),
    (48000, 17, 8000, 3), (48000, 63, 8000, 10),  # Existing nearest-frame ties-to-even contract.
])
def test_short_aiff_resampling_keeps_exact_nonempty_output(
        tmp_path, native_runtime, fmt, source_rate, frames, target_rate, expected):
    binary, processor = native_runtime
    job, stage, source, _ = make_aiff(tmp_path, binary, source_rate, frames)
    result, decoded = convert(binary, processor, job, stage, source, fmt, target_rate)
    assert (result['decoded_frames'], result['sample_rate'], result['channels'], result['pcm_bits']) == (
        expected, target_rate, 2, 24)
    assert len(decoded) == expected * 2 * 3 and any(decoded)


@pytest.mark.parametrize('fmt', ['wav', 'flac', 'aiff'])
@pytest.mark.parametrize('frames', [1, 17])
def test_same_rate_aiff_preserves_all_24_bit_samples(tmp_path, native_runtime, fmt, frames):
    binary, processor = native_runtime
    job, stage, source, pcm = make_aiff(tmp_path, binary, 48000, frames)
    result, decoded = convert(binary, processor, job, stage, source, fmt, 48000)
    assert (result['decoded_frames'], result['sample_rate'], result['channels'], result['pcm_bits']) == (
        frames, 48000, 2, 24)
    assert decoded == pcm


def test_aiff_declared_frame_count_must_match_actual_source_before_encoding(tmp_path, native_runtime):
    binary, processor = native_runtime
    job, stage, source, _ = make_aiff(tmp_path, binary, 8000, 1)
    contents = bytearray(source.read_bytes())
    at = contents.index(b'COMM') + 10
    assert int.from_bytes(contents[at:at + 4], 'big') == 1
    contents[at:at + 4] = (2).to_bytes(4, 'big')
    source.write_bytes(contents)
    with pytest.raises(AudioError):
        convert(binary, processor, job, stage, source, 'wav', 48000)
    assert source.read_bytes() == contents
    assert not list(stage.iterdir())
