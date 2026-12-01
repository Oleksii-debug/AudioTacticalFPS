"""Physical MP3 regression fixtures; no model or private voice input."""
import importlib.util
import json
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


def pcm(path, frames, *, variant, fault=None):
    def sample(i, frequency):
        return round((1000 + variant * 1500) * math.sin(2 * math.pi * frequency * i / 24000))
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
        data = bytearray()
        for i in range(frames):
            left, right = sample(i, 220 + variant * 17), sample(i, 730 + variant * 31)
            if fault == 'unrelated':
                left, right = sample(i, 1200), sample(i, 1400)
            elif fault == 'swapped':
                left, right = right, left
            elif fault == 'inverted':
                left, right = -left, -right
            elif fault == 'one-channel':
                right = 0
            elif fault == 'partial-drop' and i < frames * 9 // 10:
                left = right = 0
            data.extend(struct.pack('<hh', left, right))
        audio.writeframes(data)


@pytest.mark.skipif(FFMPEG is None, reason='FFmpeg executable unavailable')
@pytest.mark.parametrize('frames', [576, 1152, 12000, 24001, 48000, 72000])
@pytest.mark.parametrize('variant', [0, 1, 2, 3])
@pytest.mark.parametrize('fault,gain', [(None, 0), (None, -3), (None, -6),
    ('unrelated', 0), ('swapped', 0), ('inverted', 0), ('one-channel', 0), ('partial-drop', 0)])
def test_real_mp3_correspondence(tmp_path, frames, variant, fault, gain):
    folder = tmp_path / 'render'
    folder.mkdir()
    master, source = folder / 'master.wav', folder / 'source.wav'
    pcm(master, frames, variant=variant)
    pcm(source, frames, variant=variant, fault=fault)
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', str(source), '-af', f'volume={gain}dB',
                    '-c:a', 'libmp3lame', '-b:a', '192k', str(folder / 'master.mp3')],
                   check=True, timeout=30, capture_output=True)
    (folder / 'timeline.json').write_text(json.dumps({'lines': [{'start_frame': 0, 'end_frame': frames}]}))
    result = {'frames': frames, 'output': str(folder / 'master.mp3'), 'encoded_peak_guard': {'gain_db': gain}}
    before = master.read_bytes()
    if fault is None:
        probe.verify_listening_copy(result, FFMPEG, tmp_path)
    else:
        with pytest.raises(ValueError, match='waveform differs substantially'):
            probe.verify_listening_copy(result, FFMPEG, tmp_path)
    assert master.read_bytes() == before
    assert not list(tmp_path.glob('.res01-decode-*'))


@pytest.mark.parametrize('gain', [None, True, False, '0', -6.01, 0.01, float('nan'), float('inf')])
def test_invalid_gain_rejected(tmp_path, gain):
    with pytest.raises(ValueError, match='attenuation'):
        probe.verify_pcm_correspondence(tmp_path/'missing.wav', tmp_path/'missing-copy.wav', 1, gain)


@pytest.mark.skipif(FFMPEG is None or shutil.which('espeak') is None, reason='Local FFmpeg/eSpeak unavailable')
@pytest.mark.parametrize('language,text', [('en', 'This is a quiet morning. A short pause follows.'),
    ('pl', 'Dzisiaj jest spokojny poranek. Następuje krótka przerwa.'),
    ('de', 'Heute ist ein ruhiger Morgen. Eine kurze Pause folgt.')])
@pytest.mark.parametrize('speed', [120, 200])
@pytest.mark.parametrize('gain', [0, -6])
@pytest.mark.parametrize('reverse', [False, True])
def test_local_synthetic_speech(tmp_path, language, text, speed, gain, reverse):
    source, master, encoded = (tmp_path / name for name in ('source.wav', 'master.wav', 'master.mp3'))
    subprocess.run([shutil.which('espeak'), '-v', language, '-s', str(speed), '-w', str(source), text],
                   check=True, timeout=30, capture_output=True)
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', str(source), '-ar', '24000', '-ac', '2', str(master)],
                   check=True, timeout=30, capture_output=True)
    with wave.open(str(master), 'rb') as audio:
        frames = audio.getnframes()
    filters = ('areverse,' if reverse else '') + f'volume={gain}dB'
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', str(master), '-af', filters,
                    '-c:a', 'libmp3lame', '-b:a', '192k', str(encoded)],
                   check=True, timeout=30, capture_output=True)
    (tmp_path / 'timeline.json').write_text(json.dumps({'lines': [{'start_frame': 0, 'end_frame': frames}]}))
    result = {'frames': frames, 'output': str(encoded), 'encoded_peak_guard': {'gain_db': gain}}
    if reverse:
        with pytest.raises(ValueError, match='waveform differs substantially'):
            probe.verify_listening_copy(result, FFMPEG, tmp_path)
    else:
        probe.verify_listening_copy(result, FFMPEG, tmp_path)
