import array, hashlib, io, json, math, posixpath, subprocess, sys, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ARTIFACT_SHA='f8559eb3d602b2bcd8d2a6c048cfebc38189c7e6996c73dd2cc1a395288fdefa'
SOURCE='9e342dabfbe1e76f53a17866cf6eb6e5d3c16f9a'
RATE=48000

def require(condition, label):
    if not condition: raise ValueError(label)

def sha(data): return hashlib.sha256(data).hexdigest()
def sec(s): return float(s.removeprefix('npt=').removesuffix('s'))
def pcm(data):
    require(len(data)%2==0,'unaligned PCM')
    a=array.array('h'); a.frombytes(data)
    if sys.byteorder!='little': a.byteswap()
    return a

def capture_metrics(data, receipt):
    samples=pcm(data)
    values=dict(frames=len(samples),nonzero=sum(x!=0 for x in samples),peak=max(map(abs,samples),default=0))
    require(all(receipt[k]==v for k,v in values.items()),'PCM receipt mismatch')
    return dict(**values,seconds=len(samples)/RATE)

def coverage(before, after, required_seconds=15):
    if type(before) is not int or type(after) is not int or before<0 or after<before or before%2 or after%2:
        raise ValueError('invalid PCM byte counters')
    frames=(after-before)//2
    return {'post_trigger_frames':frames,'minimum_post_seconds':required_seconds,
            'status':'PASS' if frames>=48000*required_seconds else 'INSUFFICIENT_CAPTURE'}

def measured_coverage(data, receipt):
    frames=receipt['post_trigger_frames']
    require(type(frames) is int and 0<=frames<=len(data)//2,'invalid post-trigger frames')
    require(receipt['minimum_post_seconds']==15,'unexpected minimum')
    expected=coverage(0,frames*2)
    require(receipt==expected,'coverage receipt mismatch')
    require(expected['status']=='PASS','insufficient post-trigger capture')
    return frames/RATE

def audit(path):
    raw=Path(path).read_bytes(); require(sha(raw)==ARTIFACT_SHA,'artifact digest mismatch')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(len(z.namelist())==len(set(z.namelist()))==49,'artifact inventory mismatch')
        m=json.loads(z.read('manifest.json')); p=json.loads(z.read('thorium-playback-report.json')); imp=json.loads(z.read('thorium-import-report.json'))
        require(m['source_commit']==p['source_commit']==imp['source_commit']==SOURCE,'source mismatch')
        require(m['status']==imp['status']=='PASS' and p['status']=='FAIL','aggregate verdict mismatch')
        require(len(m['publications'])==len(p['playback_results'])==len(imp['import_results'])==6,'case count')
        results=[]
        for r,o,i in zip(m['publications'],p['playback_results'],imp['import_results']):
            book_bytes=z.read(r['file']); require(sha(book_bytes)==r['sha256']==o['source_sha256']==i['sha256'],'publication digest')
            require(r['file']==o['file']==i['file'] and r['case']==o['case']==i['case'] and r['format']==o['format']==i['format'],'case identity')
            require(i['status']==o['open']=='PASS' and o['status']=='FAIL','case verdict')
            with zipfile.ZipFile(io.BytesIO(book_bytes)) as book:
                smil,=[n for n in book.namelist() if n.endswith('.smil')]; root=ET.fromstring(book.read(smil))
                audio=[e for e in root.iter() if e.tag.split('}')[-1]=='audio']; require(len(audio)==len(r['intervals']),'interval count')
                member,={posixpath.normpath(posixpath.join(posixpath.dirname(smil),e.attrib['src'])) for e in audio}
                result=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i','pipe:0','-f','s16le','-ac','1','-ar','24000','pipe:1'],input=book.read(member),capture_output=True,check=True)
                samples=pcm(result.stdout); rms=[]
                for e,v in zip(audio,r['intervals']):
                    start=sec(e.get('clipBegin',e.get('clip-begin'))); end=sec(e.get('clipEnd',e.get('clip-end')))
                    require((start,end)==(v['start'],v['end']),'SMIL/manifest mismatch')
                    a,b=round(start*24000),round(end*24000); require(0<=a<b<=len(samples),'SMIL outside decoded PCM')
                    rms.append(round(math.sqrt(sum(x*x for x in samples[a:b])/(b-a)),2))
                require(max(rms)>100,'embedded silence')
            captures={}
            for k in ('prelaunch','baseline','fallback'):
                a=o[k]; data=z.read(a['file']); metrics=capture_metrics(data,a['pcm'])
                require(a['capture_registered_before_trigger'] and a['pcm']['status']=='FAIL' and metrics['nonzero']==0,'capture verdict')
                require(not any(s['sink-inputs'] for s in a['routing']),'unexpected stream in routing snapshots')
                metrics['reported_post_trigger_seconds']=measured_coverage(data,a['capture_coverage']); captures[k]=metrics
            log=z.read('thorium-playback-'+str(len(results)+1)+'.log')
            results.append(dict(file=r['file'],duration=r['intervals'][-1]['end'],decoded_frames=len(samples),interval_rms=rms,captures=captures,gpu_fatal_marker=b"GPU process isn't usable" in log,source_unchanged=o['source_unchanged']))
        controls=[]
        for c in p['capture_positive_controls']:
            metrics=capture_metrics(z.read(c['file']),c['pcm']); require(c['pcm']['status']=='PASS' and metrics['peak']>100,'control silence'); controls.append(metrics)
        require(len(controls)==2,'control count')
        return dict(status='PASS_OFFLINE_AUDIT',source=SOURCE,artifact_sha256=ARTIFACT_SHA,cases=results,controls=controls,reader_playback='FAIL_OBSERVED',minimum_15s_coverage='PASS_REPORTED_COUNTERS_CROSSCHECKED',cause='UNPROVEN')

if __name__=='__main__': print(json.dumps(audit(sys.argv[1]),indent=2))
