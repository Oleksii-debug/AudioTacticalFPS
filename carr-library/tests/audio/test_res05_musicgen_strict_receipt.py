"""Synthetic MusicGen worker; actual WAV/FFmpeg conversion, not inference."""
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio import music

GOOD = b'{"engine":"musicgen","frames":8000,"sample_rate":8000,"channels":1}'

@pytest.mark.parametrize('reply', [
    b'{"engine":"wrong",'+GOOD[1:],
    GOOD[:-1]+b',"frames":8000}',
    GOOD[:-1]+b',"sample_rate":8000}',
    GOOD[:-1]+b',"channels":1}',
    GOOD+b' '*1024,
    GOOD.decode(),
    bytearray(GOOD),
    GOOD.replace(b'8000,',b'8000.0,',1),
    GOOD.replace(b'"channels":1',b'"channels":true'),
    GOOD.replace(b'"channels":1',b'"channels":2'),
    GOOD.replace(b'"engine":"musicgen"',b'"engine":"ace-step"'),
    GOOD[:-1]+b',"extra":1}',
    b'[]', b'\xff', b'', b'['*1100+b']'*1100,
    None,
])
def test_invalid_receipt(monkeypatch, tmp_path, reply):
    with pytest.raises(ValueError, match='MusicGen worker receipt does not match'):
        run_chunk(monkeypatch,tmp_path,reply)
    assert not (tmp_path/'out.wav').exists()
    assert not list(tmp_path.glob('.musicgen-*'))
    assert (tmp_path/'out.neural.wav').read_bytes()==b'untouched sibling'

@pytest.mark.parametrize('reply', [GOOD, b'\n'+GOOD+b'\n', b'{"channels":1,"sample_rate":8000,"frames":8000,"engine":"musicgen"}'])
def test_valid_receipt(monkeypatch,tmp_path,reply):
    out,calls=run_chunk(monkeypatch,tmp_path,reply)
    with wave.open(str(out),'rb') as wav:
        assert (wav.getnframes(),wav.getframerate(),wav.getnchannels())==(8000,8000,1)
    assert len(calls)==2
    assert (tmp_path/'out.neural.wav').read_bytes()==b'untouched sibling'
    assert not list(tmp_path.glob('.musicgen-*'))

@pytest.mark.parametrize('case', ['cancel','truncated','too_short'])
def test_worker_boundaries(monkeypatch,tmp_path,case):
    exc=InterruptedError if case=='cancel' else ValueError
    with pytest.raises(exc):
        run_chunk(monkeypatch,tmp_path,GOOD if case!='too_short' else GOOD.replace(b'"frames":8000',b'"frames":100'),case=case)
    assert not (tmp_path/'out.wav').exists()
    assert not list(tmp_path.glob('.musicgen-*'))

def run_chunk(monkeypatch,tmp_path,reply,case=None):
    ffmpeg=shutil.which('ffmpeg')
    if ffmpeg is None: pytest.skip('local FFmpeg not installed')
    root=tmp_path/'model';root.mkdir();(root/'hf-cache').mkdir()
    out=tmp_path/'out.wav';(tmp_path/'out.neural.wav').write_bytes(b'untouched sibling')
    profile=SimpleNamespace(root=root,files=(),settings={'source_revision':music.MUSICGEN_SOURCE,'python':'python.exe','device':'cpu'},asset=lambda name:root/name)
    (root/'python.exe').write_bytes(b'synthetic worker placeholder')
    calls=[];stopped=False
    def run(command,**kwargs):
        nonlocal stopped
        calls.append(command)
        if 'data' in kwargs:
            request=json.loads(kwargs['data']);raw=Path(request['output'])
            assert raw.parent!=tmp_path and request['previous'] is None
            assert kwargs['env']['HF_HOME']==str(root/'hf-cache')
            assert request['duration']==1.0 and request['seed']==17
            with wave.open(str(raw),'wb') as stream:
                stream.setparams((1,2,8000,0,'NONE','not compressed'))
                stream.writeframes(b'\x00\x10'*(100 if case=='too_short' else 8000))
            if case=='truncated':raw.write_bytes(raw.read_bytes()[:-2])
            stopped=case=='cancel'
            return reply
        assert not stopped
        return subprocess.run([str(x) for x in command],capture_output=True,check=True,timeout=10).stdout
    monkeypatch.setattr(music,'_run',run)
    music._render_musicgen_chunk(out,frame_count=8000,sample_rate=8000,mood='calm',tempo=90,seed=17,gain=.5,ffmpeg=ffmpeg,manifest=profile,previous=None,cancelled=lambda:stopped)
    return out,calls
