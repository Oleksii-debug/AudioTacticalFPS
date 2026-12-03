"""Real FFmpeg SFX seed and minimum-frame boundary regression.

Unlike the existing single-duration cue tests, this verifies repeatability,
seed sensitivity by cue family, and adjacent minimum-length PCM geometries.
"""
import hashlib
import json
from pathlib import Path
import struct
import wave

import pytest

from carr_library.audio.music import render_sound_cue
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def ffmpeg():
    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Actual local sound cue tests require FFmpeg.')
    return Path(executable).resolve()


@pytest.mark.parametrize('cue', ('door', 'click', 'chime', 'noise'))
@pytest.mark.parametrize('frames', (240, 241, 27288))
def test_sound_cue_seed_and_exact_sample_boundary(tmp_path, ffmpeg, cue, frames):
    root = tmp_path / 'Звукові ефекти'
    root.mkdir()

    def render(label, seed):
        path = root / (label + '.wav')
        result = render_sound_cue(path, cue=cue, duration=frames / 24000,
                                  seed=seed, ffmpeg=ffmpeg)
        receipt = json.loads(result['manifest'].read_text(encoding='utf-8'))
        assert receipt == result['provenance']
        assert receipt['engine'] == 'procedural-sfx'
        assert (receipt['frames'], receipt['sample_rate'], receipt['seed']) == (frames, 24000, seed)
        assert receipt['cue'] == cue
        data = path.read_bytes()
        assert receipt['sha256'] == hashlib.sha256(data).hexdigest()
        assert receipt['ffmpeg_sha256'] == hashlib.sha256(ffmpeg.read_bytes()).hexdigest()
        with wave.open(str(path), 'rb') as audio:
            assert (audio.getnframes(), audio.getframerate(), audio.getnchannels(),
                    audio.getsampwidth()) == (frames, 24000, 1, 2)
            pcm = audio.readframes(frames)
        assert len(pcm) == frames * 2
        peak = max(abs(v[0]) for v in struct.iter_unpack('<h', pcm))
        assert 0 < peak < 32767
        return data, pcm

    first, first_pcm = render('перший', 0)
    repeated, repeated_pcm = render('повтор', 0)
    _, changed_pcm = render('інший seed', 2147483647)
    assert first == repeated
    assert first_pcm == repeated_pcm
    # Noise generators consume the seed. The two fixed tonal equations do not.
    assert (first_pcm != changed_pcm) == (cue in ('door', 'noise'))
    assert not list(root.glob('.carr-sound-cue-*'))
