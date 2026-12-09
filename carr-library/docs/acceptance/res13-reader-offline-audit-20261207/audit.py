import array, hashlib, io, json, math, posixpath, subprocess, sys, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

def sha(data): return hashlib.sha256(data).hexdigest()
def sec(s): return float(s.removeprefix('npt=').removesuffix('s'))
def rms(samples): return math.sqrt(sum(x*x for x in samples)/len(samples))
def audit(path):
    with zipfile.ZipFile(path) as z:
        m=json.loads(z.read('manifest.json')); p=json.loads(z.read('thorium-playback-report.json')); imp=json.loads(z.read('thorium-import-report.json'))
        assert len(m['publications']) == len(p['playback_results']) == len(imp['import_results']) == 6
        assert m['source_commit']==p['source_commit']==imp['source_commit']
        results=[]
        for r, observation, imported in zip(m['publications'],p['playback_results'],imp['import_results']):
            raw=z.read(r['file']); assert sha(raw)==r['sha256']==observation['source_sha256']==imported['sha256']; assert imported['status']=='PASS' and observation['open']=='PASS'
            with zipfile.ZipFile(io.BytesIO(raw)) as book:
                smil,= [n for n in book.namelist() if n.endswith('.smil')]; root=ET.fromstring(book.read(smil)); audio=[e for e in root.iter() if e.tag.split('}')[-1]=='audio']; assert len(audio)==len(r['intervals'])
                paths={posixpath.normpath(posixpath.join(posixpath.dirname(smil),e.attrib['src'])) for e in audio}; member,=paths; payload=book.read(member)
                result=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i','pipe:0','-f','s16le','-ac','1','-ar','24000','pipe:1'],input=payload,capture_output=True,check=True)
                samples=array.array('h',result.stdout)
                if sys.byteorder!='little': samples.byteswap()
                values=[]
                for e,i in zip(audio,r['intervals']):
                    start=sec(e.get('clipBegin',e.get('clip-begin'))); end=sec(e.get('clipEnd',e.get('clip-end'))); assert (start,end)==(i['start'],i['end']); a,b=round(start*24000),round(end*24000); assert 0<=a<b<=len(samples); values.append(round(rms(samples[a:b]),2))
                assert max(values)>100; assert max(map(abs,samples))>100
                for key in ('baseline','fallback'):
                    attempt=observation[key]; capture=z.read(attempt['file']); assert not any(capture); assert len(capture)//2==attempt['pcm']['frames']
                results.append(dict(file=r['file'],payload_sha256=sha(payload),decoded_frames=len(samples),interval_rms=values,reader_capture='FAIL'))
        for c in p['capture_positive_controls']:
            data=z.read(c['file']); assert any(data) and c['pcm']['status']=='PASS' and len(data)//2==c['pcm']['frames']
        assert len(p['capture_positive_controls'])==2
        return dict(source=m['source_commit'],archive_sha256=sha(Path(path).read_bytes()),results=results,positive_controls=2,reader_playback='FAIL',status='PASS_OFFLINE_AUDIT')
if __name__=='__main__': print(json.dumps(audit(sys.argv[1]),indent=2))
