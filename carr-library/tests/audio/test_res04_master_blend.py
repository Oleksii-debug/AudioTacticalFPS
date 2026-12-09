"""Measure master dry/wet blend at exact PCM boundaries, not only its duration."""
from array import array
from hashlib import sha256
import shutil
import sys
import wave
import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect, SAMPLE_RATES

@pytest.fixture
def ffmpeg():
    path = shutil.which('ffmpeg')
    if not path:
        pytest.skip('Native FFmpeg required')
    return path

def write(path, rate, frames):
    samples = array('h', (v for i in range(frames) for v in (1000+i%193, -2200+i%137)))
    raw = samples[:]
    if sys.byteorder != 'little':
        raw.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(raw.tobytes())
    return samples

@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('frames', [1,17,257,1025])
@pytest.mark.parametrize('mix', [0,.25,.5,1])
@pytest.mark.parametrize('gain_db', [-12,6])
def test_master_blend_gain(tmp_path, ffmpeg, rate, frames, mix, gain_db):
    source=tmp_path/'source.wav'; output=tmp_path/'master.wav'
    expected=write(source,rate,frames)
    digest=sha256(source.read_bytes()).digest()
    process_master(source,output,ffmpeg=ffmpeg,effects=(Effect('gain',(('gain_db',gain_db),)),),mix=mix)
    info=audio.wav_info(output)
    assert (info.frames,info.rate,info.channels)==(frames,rate,2)
    with output.open('rb') as stream:
        stream.seek(info.data_offset)
        got=array('h',stream.read(info.data_size))
    if sys.byteorder != 'little':
        got.byteswap()
    factor=1-mix+mix*10**(gain_db/20)
    assert len(got)==len(expected)
    assert max(abs(a-round(b*factor)) for a,b in zip(got,expected))<=1
    assert sha256(source.read_bytes()).digest()==digest
