"""Independent public episode MP3 waveform check; fixture gate, not perceptual quality."""
import argparse, hashlib, io, json, pathlib, subprocess, tempfile, wave, zipfile
import numpy as np

SOURCE = 'e25f989d6c23f5372966e2471d205ca8d10e7f0c'
DIGESTS = {'linux':'23c67c67c30051d93d0656538b7dd624d56e5d4a332da94ea36ca75ccd5f6650',
           'windows':'4cd3b7000c07f363ae37a2eb753f0d7bd88d49561e77d2fabff4b2bdc337bf01'}
MIN_CORRELATION = 0.99  # diagnostic threshold for this exact public fixture only

def require(ok, label):
    if not ok: raise ValueError(label)

def correlation(a, b):
    x, y = a.astype(np.float64).ravel(), b.astype(np.float64).ravel()
    x -= x.mean(); y -= y.mean()
    denom = np.linalg.norm(x)*np.linalg.norm(y)
    return float(np.dot(x,y)/denom) if denom else 0.0

def check_lines(master, decoded, lines):
    require(master.shape == decoded.shape, 'decoded geometry')
    scores = []
    for line in lines:
        start, end = line['start_frame'], line['end_frame']
        require(type(start) is int and type(end) is int and 0 <= start < end <= len(master), 'line geometry')
        value = correlation(master[start:end], decoded[start:end])
        require(np.isfinite(value) and value >= MIN_CORRELATION, 'line signal mismatch '+line['event_id'])
        scores.append(value)
    return scores

def decode(src, data=None):
    return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',src,'-f','s16le','-acodec','pcm_s16le','-'],input=data),dtype='<i2').reshape(-1,2)

def replay(path):
    osname=path.stem.rsplit('-',1)[-1]
    require(hashlib.sha256(path.read_bytes()).hexdigest()==DIGESTS[osname], 'archive identity')
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as d:
        result=json.loads(z.read('result.json' if osname=='linux' else 'piper-result.json'))
        require(result['source_commit']==SOURCE,'source identity')
        lines=json.loads(z.read('delivery/timeline.json'))['lines']; require(len(lines)==48,'line inventory')
        with wave.open(io.BytesIO(z.read('delivery/master.wav'))) as w:
            require((w.getnchannels(),w.getsampwidth(),w.getframerate())==(2,2,24000),'master geometry')
            master=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').reshape(-1,2)
        mp3=z.read('delivery/master.mp3'); p=pathlib.Path(d)/'master.mp3'; p.write_bytes(mp3)
        decoded=decode(str(p)); scores=check_lines(master,decoded,lines)
        # Same bytes, deliberately non-seekable input. Record the different
        # decode contract; do not silently treat it as a valid file-mode decode.
        pipe=decode('pipe:0',mp3); delta=len(pipe)-len(decoded)
        prefix_equal=len(pipe)>=len(decoded) and np.array_equal(pipe[:len(decoded)],decoded)
        # Same frame-count negative controls (except explicit tail extension).
        rejected=[]
        for name, bad in [('muted',np.zeros_like(decoded)),('channel_swap',decoded[:,::-1]),('shift_20ms',np.roll(decoded,480,axis=0)),('reverse',decoded[::-1]),('tail_extension',np.concatenate((decoded,np.zeros((1,2),dtype=decoded.dtype))))]:
            try: check_lines(master,bad,lines)
            except ValueError: rejected.append(name)
            else: raise ValueError('mutation accepted: '+name)
        return {'archive':path.name,'source':SOURCE,'status':'PASS','lines':len(scores),'min_correlation':min(scores),'max_correlation':max(scores),'file_frames':len(decoded),'pipe_frames':len(pipe),'pipe_extra_frames':delta,'pipe_extra_ms':delta/24,'pipe_prefix_equals_file':bool(prefix_equal),'rejected':rejected,'numpy':np.__version__}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('archives',nargs='+',type=pathlib.Path)
    for path in p.parse_args().archives: print(json.dumps(replay(path),ensure_ascii=False),flush=True)
