import sys,os,hashlib,json
from pathlib import Path

def pytest_sessionfinish(session,exitstatus):
    root=Path(os.environ['PYTHONPATH']).resolve();d={}
    for name,m in list(sys.modules.items()):
        if name=='carr_library' or name.startswith('carr_library.'):
            p=getattr(m,'__file__',None)
            if p is None: continue
            p=Path(p).resolve();assert p.is_relative_to(root),(name,p,root)
            b=p.read_bytes();d[str(p.relative_to(root))]=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
    Path(os.environ['MANIFEST']).write_text(json.dumps(d,sort_keys=True,indent=2)+'\n')
