"""Exercise the composed converter with its real process and processor owners."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget


@pytest.mark.parametrize('fmt', ['wav', 'flac', 'aiff'])
def test_short_lossless_full_native_owners(tmp_path, fmt):
    selected = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not selected:
        pytest.skip('Requires the configured local FFmpeg runtime')
    binary = Path(selected).resolve(strict=True)
    probe = binary.with_name('ffprobe.exe' if binary.suffix == '.exe' else 'ffprobe')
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
    definition = {'processor': {'ffmpeg_sha256': sha256(binary.read_bytes()).hexdigest(),
                                'ffprobe_sha256': sha256(probe.read_bytes()).hexdigest()}}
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
