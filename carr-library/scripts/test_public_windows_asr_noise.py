import io
import wave
import numpy as np
import pytest
from public_windows_asr_noise import suppress, reference_starts, WINDOW, HOP
from public_windows_asr_robustness import RATE, inspect_pcm_stream


def pcm(samples):
    buf=io.BytesIO()
    with wave.open(buf,'wb') as f:
        f.setparams((1,2,RATE,0,'NONE','not compressed'))
        f.writeframes(np.asarray(samples,dtype='<i2').tobytes())
    return buf.getvalue()


def samples(raw):
    with wave.open(io.BytesIO(raw),'rb') as f:
        return np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float64)


def test_reference_windows_never_intersect_speech():
    spans=[{'start':6000,'end':16000},{'start':24000,'end':32000}]
    starts=reference_starts(spans,36000)
    assert starts
    assert all(s%HOP==0 and s+WINDOW<=36000 for s in starts)
    assert all(not(s<t['end'] and s+WINDOW>t['start']) for s in starts for t in spans)


def test_no_speech_and_short_reference_are_unchanged():
    raw=pcm(np.arange(RATE,dtype=np.int16))
    for spans in ([],[{'start':100,'end':RATE-100}]):
        out,rec=suppress(raw,RATE,spans)
        assert out==raw and not rec['applied']


def test_zero_noise_estimate_is_unchanged():
    source=np.zeros(RATE*2,dtype=np.int16)
    source[8000:24000]=1000
    raw=pcm(source)
    out,rec=suppress(raw,len(source),[{'start':8000,'end':24000}])
    assert out==raw and rec['reason']=='zero-noise-estimate'


def test_reduces_stationary_noise_preserves_geometry_and_tone():
    rng=np.random.default_rng(2026)
    count=32000
    t=np.arange(count)/RATE
    clean=np.zeros(count)
    clean[8000:24000]=8000*np.sin(2*np.pi*440*t[8000:24000])
    noisy=np.rint(clean+rng.normal(0,1000,count)).astype(np.int16)
    raw=pcm(noisy)
    spans=[{'start':8000,'end':24000}]
    out,rec=suppress(raw,count,spans)
    assert rec['applied'] and inspect_pcm_stream(io.BytesIO(out))==count
    actual=samples(out)
    assert np.mean(actual[:7000]**2)<np.mean(noisy[:7000].astype(float)**2)
    assert np.mean((actual[9000:23000]-clean[9000:23000])**2)<np.mean((noisy[9000:23000]-clean[9000:23000])**2)
    assert suppress(raw,count,spans)==(out,rec)


@pytest.mark.parametrize('count',[16001,16031,16383,16384])
def test_exact_non_aligned_frame_counts(count):
    rng=np.random.default_rng(count)
    raw=pcm(rng.integers(-1000,1000,count,dtype=np.int16))
    out,rec=suppress(raw,count,[{'start':6000,'end':10000}])
    assert rec['applied'] and inspect_pcm_stream(io.BytesIO(out))==count


def test_reject_invalid_geometry():
    raw=pcm(np.zeros(16000,dtype=np.int16))
    with pytest.raises(ValueError):
        suppress(raw,15999,[])
    with pytest.raises(ValueError):
        suppress(raw,16000,[{'start':4,'end':16001}])
