"""Synthetic ACE-Step worker contract, real PCM conversion only."""
import json, shutil, subprocess, wave
from pathlib import Path
from types import SimpleNamespace
import pytest
from carr_library.audio import music

@pytest.mark.parametrize('frames,reply_kind,stopped,valid', [
 (80000,'valid',False,True),(79600,'valid',False,True),(79599,'valid',False,False),
 (16000,'valid',False,False),(80000,'duplicate',False,False),(80000,'large',False,False),
 (80000,'text',False,False),(80000,'float',False,False),(80000,'bool',False,False),
 (80000,'valid',True,False),
])
def test_ace_contract(monkeypatch,tmp_path,frames,reply_kind,stopped,valid):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:pytest.skip('local FFmpeg not installed')
    root=tmp_path/'model';root.mkdir();(root/'python.exe').write_bytes(b'placeholder');(root/'package').mkdir()
    model=SimpleNamespace(root=root,settings={'package_dir':'package','model_name':'acestep-v15-turbo','python':'python.exe'},asset=lambda name:root/name,directory=lambda name:root/name)
    out=tmp_path/'cue.wav';stop=False;calls=[]
    def run(command,**kw):
        nonlocal stop
        calls.append(command)
        if 'data' in kw:
            r=json.loads(kw['data']);assert r['duration']==10 and r['seed']==19 and r['tempo']==123
            assert r['inference_steps']==8 and r['device']=='cpu';assert r['prompt'].endswith('soft strings')
            raw=Path(r['output'])
            with wave.open(str(raw),'wb') as f:
                f.setparams((1,2,8000,0,'NONE','not compressed'));f.writeframes(b'\x00\x10'*frames)
            reply=json.dumps(dict(engine='ace-step',frames=frames,sample_rate=8000,channels=1)).encode()
            if reply_kind=='duplicate':reply=reply[:-1]+b',"frames":'+str(frames).encode()+b'}'
            if reply_kind=='large':reply+=b' '*1024
            if reply_kind=='text':reply=reply.decode()
            if reply_kind=='float':reply=reply.replace(str(frames).encode(),f'{frames}.0'.encode())
            if reply_kind=='bool':reply=reply.replace(b'"channels": 1',b'"channels": true')
            stop=stopped;return reply
        assert not stop
        return subprocess.run([str(x) for x in command],capture_output=True,check=True,timeout=10).stdout
    monkeypatch.setattr(music,'_run',run)
    def render():music._render_acestep_chunk(out,frame_count=16000,sample_rate=8000,mood='calm',tempo=123,seed=19,gain=.5,ffmpeg=ffmpeg,manifest=model,cancelled=lambda:stop,description='soft strings')
    if valid:
        render();assert len(calls)==2
        with wave.open(str(out),'rb') as f:assert (f.getnframes(),f.getframerate(),f.getnchannels())==(16000,8000,1)
    else:
        with pytest.raises(InterruptedError if stopped else ValueError):render()
        assert len(calls)==1 and not out.exists()
    assert not list(tmp_path.glob('.ace-step-*'))
