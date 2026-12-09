"""Bounded component probe: real FFmpeg synthetic audio; not neural inference."""
import json, math, re, subprocess, tempfile, time, wave
from pathlib import Path
from neural_resume_qualification import pcm_summary

FFMPEG='/usr/bin/ffmpeg'
version=subprocess.check_output([FFMPEG,'-version'],text=True).splitlines()[0]
results=[]
with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    for name,src,af in [('tone','sine=frequency=440:sample_rate=48000:duration=2','volume=2'),('quiet','sine=frequency=523:sample_rate=48000:duration=2','volume=0.1'),('silent','anullsrc=r=48000:cl=mono','anull'),('clipped','sine=frequency=440:sample_rate=48000:duration=2','volume=20')]:
        target=root/(name+'.wav'); rss=root/(name+'.rss')
        start=time.monotonic()
        subprocess.run(['/usr/bin/time','-f','%M','-o',str(rss),FFMPEG,'-v','error','-f','lavfi','-i',src,'-t','2','-af',af,'-ac','1','-ar','48000','-c:a','pcm_s16le',str(target)],check=True)
        elapsed=time.monotonic()-start
        digest,peak=pcm_summary([target])
        with wave.open(str(target),'rb') as w:
            assert (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes())==(1,2,48000,96000)
            pcm=w.readframes(96000)
        expected=max(abs(int.from_bytes(pcm[i:i+2], 'little', signed=True)) for i in range(0,len(pcm),2))
        assert expected==peak
        # Split in two at a non-block boundary; exact sample identity must hold.
        paths=[]
        for i,block in enumerate((pcm[:12345*2],pcm[12345*2:])):
            p=root/f'{name}-{i}.wav';paths.append(p)
            with wave.open(str(p),'wb') as w:
                w.setparams((1,2,48000,0,'NONE','not compressed'));w.writeframes(block)
        assert pcm_summary(paths)==(digest,peak)
        log=subprocess.run([FFMPEG,'-hide_banner','-i',str(target),'-af','loudnorm=I=-18:TP=-1:LRA=11:print_format=json','-f','null','-'],capture_output=True,text=True,check=True).stderr
        metrics=json.loads(re.findall(r'\{\s*"input_i"[\s\S]*?\}',log)[-1])
        allowed=0<peak<32767
        assert allowed==(name in ('tone','quiet'))
        results.append(dict(case=name,frames=96000,pcm16_peak=peak,accepted_peak=allowed,pcm_sha256=digest,elapsed_seconds=round(elapsed,4),ffmpeg_peak_rss_kib=int(rss.read_text()),lufs=metrics['input_i'],true_peak_dbtp=metrics['input_tp'],split_identity=True))
print(json.dumps(dict(ffmpeg=version,results=results,scope='native synthetic signal; independent PCM measurement only'),indent=2))
