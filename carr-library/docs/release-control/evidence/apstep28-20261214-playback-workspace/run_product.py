import sys, pathlib, os, hashlib, json
import pytest
root=pathlib.Path(os.environ['PRODUCT_OVERLAY']).resolve()
sys.path.insert(0,str(root))
code=pytest.main(['-q', *sys.argv[1:]])
modules={}
for name,mod in list(sys.modules.items()):
 if not name.startswith('carr_library'):continue
 f=getattr(mod,'__file__',None)
 if not f: continue
 p=pathlib.Path(f).resolve()
 assert p.is_relative_to(root), (name,p,root)
 b=p.read_bytes(); modules[str(p.relative_to(root))]=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
print('FIRST_PARTY_LOADED',json.dumps(modules,sort_keys=True));sys.exit(int(code))
