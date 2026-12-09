"""Real FLAC frame checksum regression through production decoder arguments."""
import json
import random
import shutil
import subprocess
import wave

import pytest
from carr_library.audio.media_worker import input_options


@pytest.mark.parametrize('rate', [22050, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('mutation', ['checksum', 'payload'])
def test_flac_crc_fails_closed_even_at_valid_frame_count(tmp_path, rate, channels, mutation):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('local FFmpeg and FFprobe required')
    source, encoded, damaged = (tmp_path / name for name in ('джерело.wav', 'original.flac', 'damaged.flac'))
    pcm = random.Random(801).randbytes(2 * rate * channels * 2)
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels, 2, rate, 0, 'NONE', ''))
        out.writeframes(pcm)
    subprocess.run([ffmpeg, '-v', 'error', '-i', str(source), '-c:a', 'flac',
                    '-compression_level', '0', str(encoded)], check=True, capture_output=True)
    original = encoded.read_bytes()
    packets = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-show_packets',
        '-show_entries', 'packet=pos,size', '-of', 'json', str(encoded)]))['packets']
    packet = packets[len(packets) // 2]
    pos, size = int(packet['pos']), int(packet['size'])
    assert size > 100
    broken = bytearray(original)
    broken[pos + (size - 1 if mutation == 'checksum' else size // 2)] ^= 1
    damaged.write_bytes(broken)

    def decode(path, options):
        return subprocess.run([ffmpeg, '-v', 'error', '-xerror', *options, '-i', str(path),
            '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', '-'], capture_output=True)

    valid = decode(encoded, input_options('flac'))
    assert valid.returncode == 0 and valid.stdout == pcm
    strict = decode(damaged, input_options('flac'))
    assert strict.returncode != 0, 'corrupt FLAC frame was accepted'
    assert b'CRC error' in strict.stderr or b'Invalid data' in strict.stderr
    assert encoded.read_bytes() == original
    assert damaged.read_bytes() == broken


@pytest.mark.parametrize('container', ['wav', 'mov', 'mp3', 'ogg', 'aiff', 'aac', 'asf'])
def test_flac_crc_options_do_not_change_other_containers(container):
    assert '-err_detect' not in input_options(container)
