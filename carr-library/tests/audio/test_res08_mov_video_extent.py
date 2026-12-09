"""Valid video and multi-track MOV-family containers survive the extent guard."""
import json
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


@pytest.mark.parametrize('fmt', ['mov', 'mp4', '3gp'])
@pytest.mark.parametrize('layout', ['ordinary', 'faststart', 'fragmented'])
@pytest.mark.parametrize('selected', [0, 1])
def test_video_multitrack_extent(tmp_path, fmt, layout, selected):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('local FFmpeg unavailable')
    source = tmp_path / ('відео.' + fmt)
    opts = {'ordinary': [], 'faststart': ['-movflags', '+faststart'],
        'fragmented': ['-movflags', '+frag_keyframe+empty_moov']}[layout]
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=s=32x32:r=8:d=2',
        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=2',
        '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=44100:duration=1',
        '-map', '0:v', '-map', '1:a', '-map', '2:a', '-c:v', 'mpeg4', '-c:a', 'aac',
        '-ac:a:0', '1', '-ac:a:1', '2', *opts, str(source)], check=True, capture_output=True, timeout=30)
    with source.open('rb') as stream:
        worker.check_mov_extent(stream, cancelled=lambda: False)
    original = source.read_bytes()
    data = json.loads(subprocess.check_output([probe, '-v', 'error', '-show_streams',
        '-of', 'json', str(source)], timeout=30))['streams']
    audio = [s for s in data if s['codec_type'] == 'audio']
    assert len(audio) == 2
    assert [int(s['sample_rate']) for s in audio] == [16000, 44100]
    assert [s['channels'] for s in audio] == [1, 2]
    packets = json.loads(subprocess.check_output([probe, '-v', 'error', '-select_streams', f'a:{selected}',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(source)], timeout=30))['packets']
    packet = packets[len(packets)//2]
    end = int(packet['pos']) + int(packet['size'])
    broken = tmp_path / ('обрізано.' + fmt)
    broken.write_bytes(original[:end])
    with broken.open('rb') as stream:
        with pytest.raises(AudioError, match='declared MOV box'):
            worker.check_mov_extent(stream, cancelled=lambda: False)
    assert source.read_bytes() == original
