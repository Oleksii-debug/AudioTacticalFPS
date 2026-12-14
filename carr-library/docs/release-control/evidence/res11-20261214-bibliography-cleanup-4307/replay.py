import sys, pathlib, hashlib, json, os, tempfile, errno
from unittest.mock import patch
from carr_library.research import bibliography_file as m
root=pathlib.Path('/tmp/res11-4307-wheel')
def blob(p):
 b=p.read_bytes();return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
raw=('TY  - BOOK\nTI  - Джерело Ž / source\nER  - \n'*2500).encode('utf-8')
# The actual UTF-8 data crosses the bounded 64 KiB read boundary.
assert len(raw)>65536
cases=['normal','read_close','stop_close','read_both_close','close_only','descriptor_interrupt','stream_interrupt','stop_after_descriptor','descriptor_close_only','fdopen_failure']
results={}
for case in cases:
 with tempfile.TemporaryDirectory() as td:
  path=pathlib.Path(td)/'Джерела Ž.ris';path.write_bytes(raw)
  primary=OSError('primary read failure'); stop=InterruptedError('primary stop'); stream_error=OSError('stream close'); fd_error=OSError('descriptor close'); interrupt=KeyboardInterrupt('cleanup interrupt'); fdopen_error=OSError('fdopen failure')
  state={'fd':None,'reads':0,'stream_close':0,'fd_close':0}
  real_open,real_fdopen,real_close=os.open,os.fdopen,os.close
  class Stream:
   def __init__(self,src):self.src=src
   def __getattr__(self,key):return getattr(self.src,key)
   def __enter__(self):return self
   def __exit__(self,*a):self.close()
   def read(self,n):
    state['reads']+=1
    if state['reads']==2 and case in {'read_close','read_both_close','descriptor_interrupt','stream_interrupt'}:raise primary
    return self.src.read(n)
   def close(self):
    state['stream_close']+=1;self.src.close()
    if case in {'read_close','stop_close','read_both_close','close_only'}:raise stream_error
    if case=='stream_interrupt':raise interrupt
  def op(*a,**kw):
   fd=real_open(*a,**kw);state['fd']=fd;return fd
  def fdop(fd,*a,**kw):
   if case=='fdopen_failure':raise fdopen_error
   return Stream(real_fdopen(fd,*a,**kw))
  def close(fd):
   if fd!=state['fd']:return real_close(fd)
   state['fd_close']+=1;real_close(fd)
   if case in {'read_both_close','descriptor_close_only'}:raise fd_error
   if case=='descriptor_interrupt':raise interrupt
  def check():
   if case=='stop_close' and state['reads']>=1:raise stop
   if case=='stop_after_descriptor' and state['fd_close']:raise stop
  expected={'normal':None,'read_close':primary,'stop_close':stop,'read_both_close':primary,'close_only':stream_error,'descriptor_interrupt':interrupt,'stream_interrupt':interrupt,'stop_after_descriptor':stop,'descriptor_close_only':fd_error,'fdopen_failure':fdopen_error}[case]
  got=None;data=None
  with patch.object(m.os,'open',op),patch.object(m.os,'fdopen',fdop),patch.object(m.os,'close',close):
   try:data=m.read_local_metadata_file(path,max_bytes=len(raw),label='bibliography',size_message='size',check_cancelled=check)
   except BaseException as e:got=e
  try:os.fstat(state['fd']);fd_closed=False
  except OSError as e:fd_closed=e.errno==errno.EBADF
  notes=getattr(got,'__notes__',[])
  notes_ok=case not in {'read_close','stop_close','read_both_close'} or (any('stream cleanup' in n for n in notes) and (case!='read_both_close' or any('descriptor cleanup' in n for n in notes)))
  retry=m.read_bibliography_file(path)==raw
  checks={'exact_exception':got is expected,'success_bytes':data==raw if expected is None else data is None,'one_descriptor_close':state['fd_close']==1,'one_stream_close':state['stream_close']==(0 if case=='fdopen_failure' else 1),'fd_closed':fd_closed,'original_unchanged':path.read_bytes()==raw,'retry_exact':retry,'notes':notes_ok}
  results[case]={'pass':all(checks.values()),'checks':checks,'exception':type(got).__name__ if got else None,'notes':notes,'counts':state}
mods={}
for mod in list(sys.modules.values()):
 f=getattr(mod,'__file__',None)
 if not f:continue
 p=pathlib.Path(f)
 if p.is_file() and p.is_relative_to(root) and p.suffix=='.py':mods['carr-library/src/'+p.relative_to(root).as_posix()]=blob(p)
print(json.dumps({'module':blob(pathlib.Path(m.__file__)),'raw_bytes':len(raw),'raw_sha256':hashlib.sha256(raw).hexdigest(),'pass':sum(r['pass'] for r in results.values()),'fail':sum(not r['pass'] for r in results.values()),'results':results,'loaded':mods},ensure_ascii=False,indent=2))
