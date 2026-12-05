"""Component replay of the exact FFmpeg filter graphs from music.py at cf6654f.
Not a call into the product's lock, admission, or publication layer.
"""
import array, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, wave
from pathlib import Path

ffmpeg = Path(shutil.which('ffmpeg')).resolve()

def graph_for(cue, frames, seed):
    seconds = frames / 24000
    if cue == 'door':
        graph = (f'anoisesrc=c=brown:r=24000:a=0.6:d={seconds:.12g}:s={seed},'
                 f'lowpass=f=500,afade=t=out:st=0:d={min(.4, seconds):.12g}')
    elif cue == 'noise':
        graph = f'anoisesrc=c=pink:r=24000:a=0.2:d={seconds:.12g}:s={seed}'
    else:
        frequency, envelope = (1700, 50) if cue == 'click' else (880, 5)
        expression = f'0.35*sin(2*PI*{frequency}*t)*exp(-{envelope}*t)'
        if cue == 'chime':
            expression += '+0.12*sin(2*PI*1320*t)*exp(-4*t)'
        graph = f"aevalsrc=exprs='{expression}':s=24000:d={seconds:.12g}"
    return graph

def probe(root, cue, seconds, seed):
    frames = round(seconds*24000)
    out = root / f'{cue}-{seconds}-{seed}.wav'
    command=[str(ffmpeg), '-hide_banner','-loglevel','error','-nostdin','-protocol_whitelist','file',
             '-filter_threads','1','-f','lavfi','-i',graph_for(cue,frames,seed),
             '-af',f'apad=whole_len={frames},atrim=end_sample={frames}', '-ac','1','-ar','24000',
             '-threads','1','-c:a','pcm_s16le','-f','wav','-n',str(out)]
    started=time.monotonic()
    run=subprocess.run(['/usr/bin/time','-f','%M',*command],capture_output=True,check=True,timeout=30)
    elapsed=time.monotonic()-started
    peak=0; nonzero=0; sha=hashlib.sha256()
    with wave.open(str(out),'rb') as audio:
        assert (audio.getnchannels(),audio.getsampwidth(),audio.getframerate(),audio.getnframes())==(1,2,24000,frames)
        remaining=frames
        while remaining:
            count=min(32768,remaining); block=audio.readframes(count); assert len(block)==count*2
            sha.update(block); samples=array.array('h'); samples.frombytes(block)
            if sys.byteorder!='little': samples.byteswap()
            peak=max(peak,max(map(abs,samples))); nonzero+=sum(v!=0 for v in samples);remaining-=count
    assert 0<peak<32767
    m=subprocess.run([str(ffmpeg),'-hide_banner','-nostdin','-i',str(out),'-af','ebur128=peak=true','-f','null','-'],capture_output=True,check=True,timeout=30,text=True)
    summary=m.stderr.rsplit('Summary:',1)[1]
    lufs=float(re.search(r'I:\s+(-?[\d.]+) LUFS',summary).group(1)); true_peak=float(re.search(r'Peak:\s+(-?[\d.]+) dBFS',summary).group(1))
    assert true_peak<0
    record=dict(cue=cue,seconds=seconds,frames=frames,seed=seed,peak_pcm16=peak,nonzero_samples=nonzero,
                pcm_sha256=sha.hexdigest(),wave_bytes=out.stat().st_size,elapsed_seconds=round(elapsed,4),
                child_peak_rss_kib=int(run.stderr.decode().strip()),integrated_lufs=lufs,true_peak_dbfs=true_peak)
    out.unlink();return record

if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='res05-dsp-') as tmp:
        root=Path(tmp); rows=[]
        for cue in ('door','click','chime','noise'):
            for duration,seed in ((2,0),(2,0),(2,2147483647),(600,2147483647)):
                rows.append(probe(root,cue,duration,seed))
            a,b,c,d=rows[-4:]; assert a['pcm_sha256']==b['pcm_sha256']
            assert (a['pcm_sha256']!=c['pcm_sha256'])==(cue in ('door','noise'))
    print(json.dumps(dict(status='PASS',scope='native FFmpeg graph component only',source_music_blob='bce0f29e3a56766a4e70edbc5b8ba916c1aa150a',ffmpeg_version=subprocess.check_output([str(ffmpeg),'-version'],text=True).splitlines()[0],ffmpeg_sha256=hashlib.sha256(ffmpeg.read_bytes()).hexdigest(),cases=rows),indent=2))
