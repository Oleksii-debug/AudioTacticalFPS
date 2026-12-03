"""Synthetic ACE-Step worker, real RIFF validator and FFmpeg conversion."""
import json
from pathlib import Path
import shutil
import subprocess
import wave
import pytest
from carr_library.audio import music
from carr_library.audio.ffmpeg import wav_info


@pytest.mark.parametrize('rate,channels,raw_frames,cue_rate,cue_frames,defect', [
    (8000,1,80000,24000,30000,None),
    (16000,2,160000,48000,60000,None),
    (24000,1,238800,16000,16016,None),
    (8000,1,8000,24000,30000,'short'),
    (8000,1,80000,24000,30000,'truncated'),
    (8000,1,80000,24000,30000,'wrong_receipt'),
])
def test_real_ffmpeg_boundary(tmp_path, monkeypatch, rate, channels, raw_frames, cue_rate, cue_frames, defect):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg: pytest.skip('local FFmpeg unavailable')
    class Manifest:
        root=tmp_path
        settings={'python':'python','package_dir':'package','model_name':'acestep-v15-turbo'}
        def asset(self,name): return self.root/name
        def directory(self,name): return self.root/name
    calls=[]
    def run(command,**kwargs):
        if 'data' in kwargs:
            request=json.loads(kwargs['data']); raw=Path(request['output'])
            with wave.open(str(raw),'wb') as f:
                f.setnchannels(channels);f.setsampwidth(2);f.setframerate(rate)
                f.writeframes(b'\x00\x01'*raw_frames*channels)
            if defect=='truncated': raw.write_bytes(raw.read_bytes()[:-2])
            return json.dumps({'engine':'ace-step','frames':raw_frames+(defect=='wrong_receipt'),'sample_rate':rate,'channels':channels}).encode()
        calls.append(command)
        return subprocess.run([str(x) for x in command],capture_output=True,check=True,timeout=kwargs['timeout'],env=kwargs.get('env')).stdout
    monkeypatch.setattr(music,'_run',run);monkeypatch.setattr(music,'_binary',lambda p:p)
    target=tmp_path/'музика.wav'
    opts=dict(frame_count=cue_frames,sample_rate=cue_rate,mood='calm',tempo=90,seed=1,gain=.2,ffmpeg=ffmpeg,manifest=Manifest(),cancelled=lambda:False)
    if defect:
        with pytest.raises(ValueError): music._render_acestep_chunk(target,**opts)
        assert not calls and not target.exists()
    else:
        music._render_acestep_chunk(target,**opts)
        assert len(calls)==1
        info=wav_info(target)
        assert (info.frames,info.rate,info.channels)==(cue_frames,cue_rate,1)
    assert not list(tmp_path.glob('.ace-step-*'))
