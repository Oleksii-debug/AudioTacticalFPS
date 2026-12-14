import sys, pathlib, hashlib, json, pytest
root=pathlib.Path(__file__).resolve().parent
site=pathlib.Path(sys.prefix)/'lib'/f'python{sys.version_info.major}.{sys.version_info.minor}'/'site-packages'
import carr_library
pkg=pathlib.Path(carr_library.__file__).resolve().parent
assert pkg==site/'carr_library',(pkg,site)
def blob(p):
 b=p.read_bytes();return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
class Audit:
 def pytest_sessionfinish(self,session,exitstatus):
  actual={}
  for n,m in list(sys.modules.items()):
   if n=='carr_library' or n.startswith('carr_library.'):
    f=getattr(m,'__file__',None)
    if f:
     p=pathlib.Path(f).resolve()
     assert p.is_relative_to(pkg),(n,p)
     actual[p.relative_to(pkg).as_posix()]=blob(p)
  (root/'loaded.json').write_text(json.dumps(actual,sort_keys=True,indent=2)+'\n')
  print('verified installed package origin, loaded modules:',len(actual),'exit:',exitstatus)
raise SystemExit(pytest.main(['-o','pythonpath=.','--import-mode=importlib','-o','addopts=','-o','xfail_strict=true','-q','--junitxml='+str(root/'handoff.xml'),'tests/test_handoff_ap27.py'],plugins=[Audit()]))
