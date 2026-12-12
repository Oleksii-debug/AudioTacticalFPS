"""Maximum supported sound cue duration via the actual production wrapper."""
from array import array
import json
from pathlib import Path
import sys
import time
import wave

import pytest

from carr_library.audio import ffmpeg as audio
from carr_library.audio.jobs import sha256_file
from carr_library.audio.loudness_measurement import parse_loudnorm_input
from carr_library.audio.music import render_sound_cue
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('cue', ('door', 'click', 'chime', 'noise'))
def test_maximum_sound_cue_geometry_and_headroom(tmp_path, cue):
    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Actual local sound cue tests require FFmpeg.')
    binary = Path(executable).resolve()
    target = tmp_path / 'Максимальна тривалість.wav'
    seed = 0
    frames = 600 * 24000
    started = time.monotonic()
    result = render_sound_cue(target, cue=cue, duration=600,
                              seed=seed, ffmpeg=binary)
    render_seconds = time.monotonic() - started
    receipt = json.loads(result['manifest'].read_text(encoding='utf-8'))
    assert receipt == result['provenance']
    assert (receipt['engine'], receipt['cue'], receipt['seed']) == ('procedural-sfx', cue, seed)
    assert (receipt['frames'], receipt['sample_rate']) == (frames, 24000)
    checksum = sha256_file(target)
    assert receipt['sha256'] == checksum
    assert receipt['ffmpeg_sha256'] == sha256_file(binary)
    minimum = maximum = count = 0
    with wave.open(str(target), 'rb') as stream:
        assert (stream.getnchannels(), stream.getsampwidth(),
                stream.getframerate(), stream.getnframes()) == (1, 2, 24000, frames)
        while block := stream.readframes(65536):
            pcm = array('h', block)
            if sys.byteorder != 'little':
                pcm.byteswap()
            minimum = min(minimum, min(pcm))
            maximum = max(maximum, max(pcm))
            count += len(pcm)
    assert count == frames
    assert -32768 < minimum < maximum < 32767
    started = time.monotonic()
    log = audio.run_ffmpeg(binary, ['-nostats', '-xerror', '-protocol_whitelist', 'file',
        '-i', str(target), '-map', '0:a:0', '-af',
        'loudnorm=I=-18:TP=-1:LRA=7:print_format=json', '-f', 'null', '-'],
        loglevel='info', cancelled=lambda: time.monotonic() - started > 120)
    measured = parse_loudnorm_input(log)
    assert measured['true_peak_dbfs'] is not None
    assert measured['true_peak_dbfs'] <= -1.0
    assert measured['integrated_lufs'] is not None
    assert sha256_file(target) == checksum
    assert not list(tmp_path.glob('.carr-sound-cue-*'))
    print('SFX_MAXIMUM ' + json.dumps(dict(cue=cue, frames=frames, seed=seed,
        render_seconds=render_seconds, meter_seconds=time.monotonic() - started,
        minimum=minimum, maximum=maximum, sha256=checksum, **measured)))
