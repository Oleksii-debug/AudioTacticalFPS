import sys, json, os, hashlib
from pathlib import Path

def pytest_sessionfinish(session, exitstatus):
    root=Path(os.environ['RES_ROOT']).resolve()
    rows={}
    for name,m in list(sys.modules.items()):
        if not (name=='carr_library' or name.startswith('carr_library.') or name=='bootstrap' or name.startswith('bootstrap.')):continue
        file=getattr(m,'__file__',None)
        if not file:continue
        p=Path(file).resolve()
        if not p.is_relative_to(root):raise RuntimeError(f'unexpected product origin: {name} {p}')
        raw=p.read_bytes();rel=p.relative_to(root).as_posix();rows[rel]=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    Path(os.environ['RES_MANIFEST']).write_text(json.dumps(rows,sort_keys=True,indent=2)+'\n')
