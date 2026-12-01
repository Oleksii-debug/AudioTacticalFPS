"""Exact split boundaries and native same-rate PCM continuity."""
from array import array
from hashlib import sha256
import shutil
import sys
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio.clips import ClipEditor
from carr_library.audio.clip_audio import clip_window, process_clip
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.models import Clip


@pytest.fixture(params=[8000, 16000, 48000])
def split_fixture(tmp_path, request):
    rate = request.param
    source = tmp_path / 'source.wav'
    frames = 1001
    pcm = array('h', (x for i in range(frames) for x in (1000+i, -1000-i)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
    clip = Clip('original', source.name, start=11/rate, trim_start=13/rate,
                duration=801/rate)
    editor = object.__new__(ClipEditor)
    editor.plan = SimpleNamespace(sample_rate=rate)
    editor._retained = lambda clip, *, cancelled, readers=None: (source, None, wav_info(source))
    return source, rate, clip, editor


@pytest.mark.parametrize('position', [120.25, 120.5, 120.75])
def test_refuse_fractional_source_sample(split_fixture, position):
    source, rate, clip, editor = split_fixture
    original = sha256(source.read_bytes()).digest()
    with pytest.raises(ValueError, match='whole source sample'):
        editor._split(clip, position/rate, cancelled=lambda: False)
    assert sha256(source.read_bytes()).digest() == original


@pytest.mark.parametrize('position', [1, 257, 800])
def test_exact_split_preserves_pcm(split_fixture, tmp_path, position):
    source, rate, clip, editor = split_fixture
    original = sha256(source.read_bytes()).digest()
    first, second = editor._split(clip, position/rate, cancelled=lambda: False)
    full = clip_window(clip, wav_info(source), rate)
    a, b = [clip_window(part, wav_info(source), rate) for part in (first, second)]
    assert (a.source_start, a.source_end, b.source_start, b.source_end) == (
        13, 13+position, 13+position, 814)
    assert (a.start_frame, b.start_frame) == (11, 11+position)
    assert a.frames + b.frames == full.frames == 801
    assert first.id == clip.id and second.id != clip.id
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg is unavailable')
    output = []
    for i, part in enumerate((clip, first, second)):
        path = tmp_path / f'render-{i}.wav'
        process_clip(source, path, part, ffmpeg=binary, sample_rate=rate)
        with wave.open(str(path), 'rb') as stream:
            assert (stream.getframerate(), stream.getnchannels()) == (rate, 2)
            output.append(stream.readframes(stream.getnframes()))
    assert output[0] == output[1]+output[2]
    assert sha256(source.read_bytes()).digest() == original
