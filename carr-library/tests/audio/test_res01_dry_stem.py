import importlib.util
import math
from pathlib import Path
import shutil
import struct
import subprocess
import wave

import pytest

spec = importlib.util.spec_from_file_location(
    'res01_omnivoice_acceptance', Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
FFMPEG = shutil.which('ffmpeg')
pytestmark = pytest.mark.skipif(FFMPEG is None, reason='FFmpeg executable unavailable')


def pcm(path, data):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(data)


def samples(frames, frequency, level):
    return b''.join(struct.pack('<hh', round(level*math.sin(2*math.pi*frequency*i/24000)),
        round(level*.65*math.cos(2*math.pi*(frequency+67)*i/24000))) for i in range(frames))


def mix(source, target, frames):
    # Direct native filter contract from audio.ffmpeg.mix_scene, not the probe helper.
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-f', 'wav', '-i', str(source),
        '-filter_complex', f'[0:a]alimiter=limit=0.95:level=0:latency=1,atrim=end_sample={frames}[out]',
        '-map', '[out]', '-ar', '24000', '-ac', '2', '-c:a', 'pcm_s16le', '-rf64', 'auto',
        '-f', 'wav', '-n', str(target)], check=True, timeout=30, capture_output=True)


@pytest.mark.parametrize('frames', [576, 1153, 12000, 16385])
@pytest.mark.parametrize('level', [5000, 32767])
@pytest.mark.parametrize('fault', [None, 'unrelated', 'inverted', 'swapped', 'zero-channel',
                                  'changed-sample', 'pre-master-label', 'missing-chapter'])
def test_actual_stem_reconstruction(tmp_path, frames, level, fault):
    folder = tmp_path/'render'
    folder.mkdir()
    parts = [samples(frames, 211, level), samples(frames+23, 389, level)]
    for i, part in enumerate(parts, 1):
        source = tmp_path/f'input-{i}.wav'
        pcm(source, part)
        mix(source, folder/f'chapter-{i:06d}.wav', len(part)//4)
    stem = b''.join(parts)
    result = {'output': str(folder/'master.mp3'), 'frames': len(stem)//4,
              'stem_labels': {'stem-001.wav': 'Narrator'},
              'chapters': [{'start_frame': 0, 'end_frame': frames},
                           {'start_frame': frames, 'end_frame': len(stem)//4}]}
    if fault == 'unrelated': stem = samples(len(stem)//4, 701, level)
    if fault == 'inverted': stem = b''.join(struct.pack('<hh', -a, -b) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'swapped': stem = b''.join(struct.pack('<hh', b,a) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'zero-channel': stem = b''.join(struct.pack('<hh', a,0) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'changed-sample':
        at = frames*4 + 40
        stem = stem[:at] + struct.pack('<h', 12345) + stem[at+2:]
    if fault == 'pre-master-label': result['stem_labels']['stem-001.wav'] = 'Narrator (pre-master)'
    if fault == 'missing-chapter': result['chapters'].pop()
    pcm(folder/'stem-001.wav', stem)
    if fault is None:
        probe.verify_dry_stem(result, FFMPEG, tmp_path)
    else:
        with pytest.raises(ValueError):
            probe.verify_dry_stem(result, FFMPEG, tmp_path)
    assert not list(tmp_path.glob('.res01-stem-*'))
