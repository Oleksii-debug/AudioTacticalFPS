import sys, hashlib, json
from pathlib import Path
import pytest
root=Path(sys.argv[1]).resolve(); suite=sys.argv[2]; dest=Path(sys.argv[3]); args=['-q','-p','no:cacheprovider',suite,'--junitxml='+str(dest)+'.xml']
rc=pytest.main(args)
manifest={}
for module in tuple(sys.modules.values()):
    f=getattr(module,'__file__',None)
    if f:
        p=Path(f).resolve()
        if p.is_relative_to(root) and p.is_file():
            b=p.read_bytes(); manifest[str(p.relative_to(root))]=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
Path(str(dest)+'.json').write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
sys.exit(rc)
