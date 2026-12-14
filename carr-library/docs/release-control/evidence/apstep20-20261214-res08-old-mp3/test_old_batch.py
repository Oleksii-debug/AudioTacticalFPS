from pathlib import Path
from hashlib import sha256
import json,sys,subprocess
from threading import Event
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance,ConversionPreset,MediaChoice
from carr_library.audio.capture_types import AudioError


def sig(p):
    return [sha256(p.read_bytes()).hexdigest(), p.stat().st_ino]

def files(root):
    return {str(p.relative_to(root)):sig(p) for p in root.rglob('*') if p.is_file()}

def prepare(root, mode):
    root.mkdir(parents=True)
    source=root/'sources';source.mkdir();library=root/'Бібліотека';library.mkdir()
    first=source/'Перший.wav'; second=source/'Другий.mp3'
    subprocess.run(['/usr/bin/ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=444:sample_rate=44100:duration=1.5','-ac','2','-c:a','pcm_s16le','-y',str(first)],check=True)
    subprocess.run(['/usr/bin/ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:sample_rate=44100:duration=2','-ac','2','-c:a','libmp3lame','-b:a','64k','-write_xing','1','-y',str(second)],check=True)
    b=bytearray(second.read_bytes());assert b[:3]==b'ID3';size=0
    for v in b[6:10]:size=(size<<7)|v
    off=10+size+(10 if b[3]==4 and b[5]&16 else 0)+36
    assert b[off:off+4] in (b'Info',b'Xing');b[off+4:off+8]=bytes(4)
    second.write_bytes(b[:-1] if mode=='damaged' else b)
    # Independent decoder confirms both fixtures are accepted even with -xerror.
    subprocess.run(['/usr/bin/ffmpeg','-v','error','-xerror','-i',str(second),'-f','null','-'],check=True,capture_output=True)
    svc=MediaConversionService(library,ffmpeg='/usr/bin/ffmpeg')
    rows=svc.inspect([first,second]);jid=svc.prepare([MediaChoice(r,r.streams[0].index,ConversionPreset(channels=2)) for r in rows],allowance=ConversionAllowance(disk_bytes=32*1024**2,timeout_seconds=30,threads=1))
    stop=Event()
    def progress(done,total,msg):
        if done==1:stop.set()
    try:svc.run(jid,cancelled=stop.is_set,progress=progress)
    except InterruptedError:pass
    else:raise AssertionError('expected old batch Stop after first publication')
    check=MediaConversionService(library,ffmpeg='/usr/bin/ffmpeg').verify(jid)
    assert check['completed']==1 and check['status']=='cancelled',check
    job=svc.root/jid
    meta={'jid':jid,'mode':mode,'inputs':files(job/'inputs'),'first':files(job/'results'/'000001'),'sources':files(source),'definition':sig(job/'definition.json')}
    (root/'old-data.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8')
    print('PREPARED',mode,jid,check['status'],check['completed'])

def run(root, expect):
    meta=json.loads((root/'old-data.json').read_text(encoding='utf-8'));jid=meta['jid'];library=root/'Бібліотека'
    svc=MediaConversionService(library,ffmpeg='/usr/bin/ffmpeg');job=svc.root/jid
    assert svc.verify(jid)['status']=='cancelled'
    outcomes=[]
    for i in range(2):
        try:svc.run(jid)
        except AudioError as error: verdict='AudioError';detail=str(error)
        else:verdict='complete';detail=''
        svc=MediaConversionService(library,ffmpeg='/usr/bin/ffmpeg')
        state=svc.verify(jid);outcomes.append([verdict,state['status'],state['completed'],detail])
        assert files(job/'inputs')==meta['inputs'] and files(root/'sources')==meta['sources']
        assert files(job/'results'/'000001')==meta['first'] and sig(job/'definition.json')==meta['definition']
        assert not list(job.glob('.work-*'))
        if verdict=='AudioError':assert not (job/'results'/'000002').exists()
        for row in state['outputs']:
            p=job/'results'/f"{row['index']:06d}"/row['path'];assert sha256(p.read_bytes()).hexdigest()==row['sha256']
            pcm=subprocess.check_output(['/usr/bin/ffmpeg','-v','error','-i',str(p),'-c:a','pcm_s16le','-f','s16le','pipe:1']);assert len(pcm)//(2*row['channels'])==row['decoded_frames']>0
    print(json.dumps({'mode':meta['mode'],'expected':expect,'outcomes':outcomes,'old_first_result_unchanged':True,'originals_and_retained_inputs_unchanged':True,'definition_unchanged':True,'owned_stages_clean':True},ensure_ascii=False))
    if expect=='reject':assert all(a[0]=='AudioError' and a[1]=='failed' and a[2]==1 and 'declared MP3 frame extent is truncated' in a[3] for a in outcomes),outcomes
    else:assert all(a[:3]==['complete','complete',2] for a in outcomes),outcomes

if __name__=='__main__':
    op,root,mode=sys.argv[1:];(prepare if op=='prepare' else run)(Path(root),mode)
