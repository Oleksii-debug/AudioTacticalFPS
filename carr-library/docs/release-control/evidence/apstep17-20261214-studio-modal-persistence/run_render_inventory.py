import sys,hashlib,json
from pathlib import Path
import pytest
root=Path(sys.argv[1]).resolve(); sys.path.insert(0,str(root))
code=pytest.main(['-q','-s',str(Path(__file__).with_name('test_render_after_modal.py'))])
files={}
for name,mod in list(sys.modules.items()):
 if name=='carr_library' or name.startswith('carr_library.'):
  f=getattr(mod,'__file__',None)
  if f:
   p=Path(f).resolve(); assert p.is_relative_to(root), p
   b=p.read_bytes(); files[str(p.relative_to(root))]=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
Path(__file__).with_name(root.name+'-render-imports.json').write_text(json.dumps(files,indent=2,sort_keys=True)+'\n')
print('loaded runtime modules',len(files)); raise SystemExit(code)
