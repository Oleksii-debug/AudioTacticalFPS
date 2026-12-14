from pathlib import Path
from array import array
import hashlib, json, math, random, shutil, sys, wave
import pytest
from carr_library.audio import ffmpeg as audio, peak_guard as guard
from carr_library.audio.export_measurement import measure_encoded_output
from carr_library.audio.jobs import RenderCancelled

FORMATS = ('flac','aiff','mp3','m4a','m4b','aac','opus','ogg','wma')

@pytest.fixture
def binary():
    path = shutil.which('ffmpeg')
    if not path: pytest.skip('Requires local FFmpeg')
    return Path(path)

def make_pcm(path, material):
    rate = 48000
    rng = random.Random(37)
    data = array('h')
    for i in range(round(rate*(0.2 if material == 'short' else 2.125))):
        if material == 'silence': left = right = 0
        elif material == 'transient':
            amp = 13000 if i % (rate // 8) < rate // 100 else 280
            left = round(amp * (1 if rng.random() > .5 else -1))
            right = round(amp * math.sin(2 * math.pi * 3001 * i / rate))
        else:
            left = round(6000 * math.sin(2 * math.pi * 220 * i / rate))
            right = round(4000 * math.sin(2 * math.pi * 331 * i / rate))
        data.extend((left, right))
    if sys.byteorder != 'little': data.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2,2,rate,len(data)//2,'NONE',''))
        stream.writeframes(data.tobytes())
    return path

@pytest.mark.parametrize('format',FORMATS)
@pytest.mark.parametrize('material',['transient','steady'])
def test_native_guard(tmp_path, binary, format, material):
    source = make_pcm(tmp_path/'master.wav',material)
    original=source.read_bytes()
    metadata=tmp_path/'chapters.ffmeta'
    metadata.write_text(';FFMETADATA1\ntitle=Qualification\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=2125\ntitle=Test\n')
    target=tmp_path/('master.'+format)
    report, decision=guard.encode_peak_guard(source,target,ffmpeg=binary,format=format,metadata=metadata)
    actual=measure_encoded_output(target,format=format,ffmpeg=binary)
    assert report==actual
    assert guard.peak_guard_matches(decision,report)
    assert report['sha256']==hashlib.sha256(target.read_bytes()).hexdigest()
    assert source.read_bytes()==original
    assert metadata.read_text().startswith(';FFMETADATA1')
    assert decision['attempts']<=guard.MAX_ATTEMPTS
    if format in guard.LOSSY:
        assert report['true_peak_dbfs']<=0
    else:
        assert decision['gain_db']==0 and decision['attempts']==1
    assert not list(tmp_path.glob('.peak-guard-*'))
    print('PEAK '+json.dumps({'format':format,'material':material,'report':report,'decision':decision}))

@pytest.mark.parametrize('peaks,expected', [([0.3,-1.2],-1.3),([0.5,0.2,-0.6],-2.7),([-0.5],0),([None],0),([5,-0.1],-6)])
def test_policy(tmp_path,monkeypatch,peaks,expected):
    source=tmp_path/'master.wav';source.write_bytes(b'PCM')
    target=tmp_path/'master.mp3'; calls=[]; remaining=iter(peaks)
    def transcode(source,dest,**kwargs):
        calls.append(kwargs['gain_db']);dest.write_bytes(b'encoded')
    def measure(path,**kwargs):
        return {'true_peak_dbfs':next(remaining),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    monkeypatch.setattr(audio,'transcode',transcode);monkeypatch.setattr(guard,'measure_encoded_output',measure)
    _,decision=guard.encode_peak_guard(source,target,ffmpeg=None,format='mp3')
    assert decision['gain_db']==pytest.approx(expected)
    assert len(calls)==len(peaks) and target.read_bytes()==b'encoded'
    assert not list(tmp_path.glob('.peak-guard-*'))

@pytest.mark.parametrize('peaks',[[0.1,0.1,0.1],[0.2,None],[5.5]])
def test_reject_unverified_correction(tmp_path,monkeypatch,peaks):
    source=tmp_path/'master.wav';source.write_bytes(b'PCM');target=tmp_path/'master.mp3'
    remaining=iter(peaks)
    monkeypatch.setattr(audio,'transcode',lambda source,dest,**kw:dest.write_bytes(b'encoded'))
    monkeypatch.setattr(guard,'measure_encoded_output',lambda path,**kw:{'true_peak_dbfs':next(remaining),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    with pytest.raises(RuntimeError):guard.encode_peak_guard(source,target,ffmpeg=None,format='mp3')
    assert not target.exists() and not list(tmp_path.glob('.peak-guard-*'))

@pytest.mark.parametrize('mode',['cancel','disk','existing','mutation','receipt'])
def test_fail_closed(tmp_path,monkeypatch,mode):
    source=tmp_path/'master.wav';source.write_bytes(b'PCM');target=tmp_path/'master.mp3'
    stopped=False
    def transcode(source,dest,**kw):
        if mode=='disk':raise OSError(28,'No space left')
        dest.write_bytes(b'encoded')
    def measure(path,**kw):
        nonlocal stopped
        if mode=='cancel':stopped=True
        if mode=='mutation':source.write_bytes(b'NEW')
        return {'true_peak_dbfs':-1.0,'sha256':'0'*64 if mode=='receipt' else hashlib.sha256(path.read_bytes()).hexdigest()}
    monkeypatch.setattr(audio,'transcode',transcode);monkeypatch.setattr(guard,'measure_encoded_output',measure)
    if mode=='existing':target.write_bytes(b'keep')
    with pytest.raises((RenderCancelled,OSError,RuntimeError)):
        guard.encode_peak_guard(source,target,ffmpeg=None,format='mp3',cancelled=lambda:stopped)
    assert target.read_bytes()==b'keep' if mode=='existing' else not target.exists()
    assert not list(tmp_path.glob('.peak-guard-*'))

@pytest.mark.parametrize('bad',[True,1,-7,float('nan'),float('inf'),'0',None])
def test_invalid_gain_before_io(tmp_path,bad):
    target=tmp_path/'master.mp3'
    with pytest.raises(ValueError):
        audio.transcode(tmp_path/'missing.wav',target,ffmpeg=None,format='mp3',gain_db=bad)
    assert not target.exists()

@pytest.mark.parametrize('format',['flac','aiff'])
def test_lossless_attenuation_rejected(tmp_path,format):
    with pytest.raises(ValueError,match='Lossless'):
        audio.transcode(tmp_path/'missing.wav',tmp_path/('master.'+format),ffmpeg=None,format=format,gain_db=-1)

@pytest.mark.parametrize('changed',[{'attempts':True},{'attempts':4},{'gain_db':True},{'gain_db':-7},{'gain_db':-0.1},{'gain_db':float('nan')},{'initial_true_peak_dbfs':None},{'initial_true_peak_dbfs':0},{'status':'within_full_scale'}])
def test_malformed_guard_receipt_rejected(changed):
    report={'format':'mp3','true_peak_dbfs':-1.0}
    decision={'attempts':2,'gain_db':-1.2,'initial_true_peak_dbfs':0.2,'status':'corrected'}
    assert guard.peak_guard_matches(decision,report)
    assert not guard.peak_guard_matches(dict(decision,**changed),report)

@pytest.mark.parametrize('format,peak,status,accepted',[('mp3',None,'unknown',True),('mp3',0,'within_full_scale',True),('mp3',0.1,'over_full_scale',False),('flac',0.1,'over_full_scale',True)])
def test_uncorrected_receipt(format,peak,status,accepted):
    assert guard.peak_guard_matches({'attempts':1,'gain_db':0,'initial_true_peak_dbfs':peak,'status':status},{'format':format,'true_peak_dbfs':peak}) is accepted


@pytest.mark.parametrize('format',['flac','mp3','aac'])
@pytest.mark.parametrize('material',['silence','short'])
def test_native_unmeasurable(tmp_path,binary,format,material):
    source=make_pcm(tmp_path/'master.wav',material)
    target=tmp_path/('master.'+format)
    report,decision=guard.encode_peak_guard(source,target,ffmpeg=binary,format=format)
    assert report['integrated_lufs'] is None
    assert decision['attempts']==1 and decision['gain_db']==0
    assert guard.peak_guard_matches(decision,report)
    if report['true_peak_dbfs'] is None:
        assert decision['status']=='unknown'


def test_third_attempt_receipt():
    report={'format':'mp3','true_peak_dbfs':-0.6}
    decision={'attempts':3,'gain_db':-2.7,'initial_true_peak_dbfs':0.5,'status':'corrected'}
    assert guard.peak_guard_matches(decision,report)
    assert not guard.peak_guard_matches(dict(decision,gain_db=-1.5),report)

@pytest.mark.parametrize('peak', [0.3, 5.5, -0.5])
def test_peak_guard_settles_measurement_before_decision(tmp_path, monkeypatch, peak):
    from contextlib import contextmanager
    from hashlib import sha256
    source = tmp_path / 'master.wav'
    source.write_bytes(b'original PCM fixture')
    target = tmp_path / 'result.mp3'
    stopped = False
    statuses = []
    calls = []
    real_reader = guard.verified_reader
    @contextmanager
    def reader(path, **kwargs):
        nonlocal stopped
        with real_reader(path, **kwargs) as stream:
            yield stream
        if path.name == target.name:
            stopped = True
    def transcode(source, dest, **kwargs):
        calls.append(kwargs['gain_db'])
        dest.write_bytes(b'encoded fixture')
    def measurement(path, **kwargs):
        return {'format': 'mp3', 'true_peak_dbfs': peak,
                'sha256': sha256(path.read_bytes()).hexdigest()}
    monkeypatch.setattr(guard, 'verified_reader', reader)
    monkeypatch.setattr(guard.audio, 'transcode', transcode)
    monkeypatch.setattr(guard, 'measure_encoded_output', measurement)
    with pytest.raises(RenderCancelled):
        guard.encode_peak_guard(source, target, ffmpeg='unused', format='mp3',
                                cancelled=lambda: stopped, on_status=statuses.append)
    assert statuses == ['Measuring the decoded listening copy.']
    assert calls == [0.0]
    assert not target.exists()
    assert not list(tmp_path.glob('.peak-guard-*'))
    assert source.read_bytes() == b'original PCM fixture'
    monkeypatch.setattr(guard, 'verified_reader', real_reader)
    stopped = False
    peak = -0.5
    report, decision = guard.encode_peak_guard(source, target, ffmpeg='unused', format='mp3',
                                              cancelled=lambda: stopped)
    assert guard.peak_guard_matches(decision, report)
    assert sha256(target.read_bytes()).hexdigest() == report['sha256']
    assert source.read_bytes() == b'original PCM fixture'
