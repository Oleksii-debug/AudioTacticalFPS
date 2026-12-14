from pathlib import Path
from contextlib import contextmanager
from hashlib import sha256
from threading import Event
import json, subprocess
from carr_library.audio import media_worker as worker
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice


def sign(p):
    return sha256(p.read_bytes()).hexdigest(), p.stat().st_ino


def test_mixed_format_multiple_stop_reopen(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'; root.mkdir()
    sources = [tmp_path / name for name in ('Перший.wav', 'Другий.wma', 'Третій.aiff', 'Четвертий.mp3')]
    for path, codec in zip(sources, ('pcm_s16le', 'wmav2', 'pcm_s16be', 'libmp3lame')):
        subprocess.run(['/usr/bin/ffmpeg','-hide_banner','-v','error','-f','lavfi','-i','sine=frequency=444:sample_rate=44100:duration=1.5','-ac','2','-c:a',codec,'-y',str(path)],check=True,capture_output=True,timeout=20)
    mp3 = bytearray(sources[-1].read_bytes())
    assert mp3[:3] == b'ID3'
    size=0
    for b in mp3[6:10]: size=(size<<7)|b
    xing=10+size+(10 if mp3[3]==4 and mp3[5]&16 else 0)+36
    assert mp3[xing:xing+4] in (b'Info', b'Xing')
    mp3[xing+4:xing+8] = bytes(4)
    sources[-1].write_bytes(mp3) # valid complete stream, no usable Xing authority
    originals={p:sign(p) for p in sources}
    svc=MediaConversionService(root,ffmpeg='/usr/bin/ffmpeg')
    inspected=svc.inspect(sources)
    jid=svc.prepare([MediaChoice(item,item.streams[0].index,ConversionPreset(channels=2)) for item in inspected],allowance=ConversionAllowance(disk_bytes=64*1024**2,timeout_seconds=30,threads=1))
    job=svc.root/jid
    original_reader=worker.verified_reader
    inputs={p:sign(p) for p in (job/'inputs').iterdir()}; definition=sign(job/'definition.json')
    def outputs(): return {str(p.relative_to(job)):sign(p) for p in (job/'results').glob('*/*') if p.is_file()}
    settled={}; receipts=[]
    for index, count in ((2,80),(3,8)):
        event=Event(); armed=[]; extra=[]
        @contextmanager
        def reader(path,**kwargs):
            with original_reader(path,**kwargs) as stream:
                if Path(path)!=job/'inputs'/f'{index:06d}.media':
                    yield stream; return
                class StopAtRead:
                    def __getattr__(self,key): return getattr(stream,key)
                    def read(self,size=-1):
                        if event.is_set(): extra.append(size)
                        data=stream.read(size)
                        if not armed and size==count and (index==2 or data[:4]==b'SSND'):
                            assert len(data)==size
                            armed.append(size);event.set()
                            if index==2: return data[:-1]
                        return data
                yield StopAtRead()
        with monkeypatch.context() as m:
            m.setattr(worker,'verified_reader',reader)
            try: MediaConversionService(root,ffmpeg='/usr/bin/ffmpeg').run(jid,cancelled=event.is_set)
            except Exception as error: verdict=type(error).__name__
            else: verdict='NO_ERROR'
        assert armed
        reopened=MediaConversionService(root,ffmpeg='/usr/bin/ffmpeg').verify(jid)
        assert reopened['completed']==index-1
        assert not list(job.glob('.work-*')) and not (job/'results'/f'{index:06d}').exists()
        present=outputs(); assert all(present[k]==v for k,v in settled.items()); settled=present
        receipts.append((index,verdict,reopened['status'],extra))
    assert MediaConversionService(root,ffmpeg='/usr/bin/ffmpeg').run(jid)==dict(id=jid,status='complete',completed=4,total=4)
    final=MediaConversionService(root,ffmpeg='/usr/bin/ffmpeg').verify(jid)
    assert final['status']=='complete' and final['completed']==4
    present=outputs(); assert all(present[k]==v for k,v in settled.items())
    for row in final['outputs']:
        target=job/'results'/f"{row['index']:06d}"/row['path']
        assert sha256(target.read_bytes()).hexdigest()==row['sha256']
        decoded=subprocess.check_output(['/usr/bin/ffmpeg','-v','error','-i',str(target),'-c:a','pcm_s16le','-f','s16le','pipe:1'],timeout=20)
        assert len(decoded)//(2*row['channels'])==row['decoded_frames']>0
    assert {p:sign(p) for p in sources}==originals and {p:sign(p) for p in inputs}==inputs and sign(job/'definition.json')==definition
    print(json.dumps({'stop_receipts':receipts,'completed':final['completed'],'inputs_unchanged':True,'previous_results_unchanged':True,'decoded_frames_verified':4},ensure_ascii=False))
    assert receipts==[(2,'InterruptedError','cancelled',[]),(3,'InterruptedError','cancelled',[])]
