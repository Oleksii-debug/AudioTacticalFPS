"""Sample-accurate music-bed mixing at short and irregular PCM boundaries."""
from array import array
import math
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio.ffmpeg import mix_scene, wav_info
from carr_library.audio.music import _render_procedural_chunk
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def ffmpeg():
    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Actual local mixing requires FFmpeg.')
    return Path(executable).resolve()


@pytest.mark.parametrize('rate', [8000, 24000, 48000])
@pytest.mark.parametrize('frame_case', [1, 7, 63, 64, 127, 255, 511, 1023, 1024, 1025, 'long'])
def test_generated_bed_and_dry_mix_keep_exact_pcm_geometry(tmp_path, ffmpeg, rate, frame_case):
    frames = rate * 3 + 17 if frame_case == 'long' else frame_case
    narration, music = tmp_path / 'narration.wav', tmp_path / 'music.wav'
    pcm = array('h', (int(10000 * math.sin(2 * math.pi * 220 * i / rate))
                      for i in range(frames) for _ in range(2)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(narration), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    _render_procedural_chunk(
        music, first_bar=0, start_frame=0, frame_count=frames,
        total_frames=frames, sample_rate=rate, tempo=120, mood='bright',
        seed=42, gain=.18, ffmpeg=ffmpeg, cancelled=lambda: False)
    for name, bed in [('dry', None), ('with-music', music)]:
        output = tmp_path / (name + '.wav')
        mix_scene(narration, bed, output, ffmpeg=ffmpeg)
        actual = wav_info(output)
        assert (actual.frames, actual.rate, actual.channels) == (frames, rate, 2)
