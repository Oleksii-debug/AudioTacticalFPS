"""Reproduce APSTEP28 source-fragment/headless recovery replay from a Git checkout.
Run: python carr-library/docs/release-control/evidence/res15-apstep28-evidence-draft-replay/replay.py
The two pinned commits must exist locally. No native wx/LibraryApp/NVDA claim.
"""
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from contextlib import contextmanager
from dataclasses import dataclass
from unittest.mock import patch, Mock
from types import SimpleNamespace, ModuleType
import errno, json, os, stat, sys, textwrap, subprocess

BASE = '7361acc10edcb8a03caed49d6f8adb09d7293625'
HEAD = 'c22df6973453d2e943e1fd79814285f8298eb3b7'
PREFIX = 'carr-library/src/carr_library/'
def fragment(ref, path, start, end):
    source = subprocess.check_output(['git', 'show', ref + ':' + PREFIX + path]).decode('utf-8')
    begin = source.index(start)
    return source[begin:source.index(end, begin)]
fragments = {
    'base': fragment(BASE, 'evidence_drafts.py', 'def _ordinary(', '\n\nclass EvidenceDrafts:'),
    'fixed': fragment(HEAD, 'evidence_drafts.py', 'def _ordinary(', '\n\nclass EvidenceDrafts:'),
    'helper': fragment(HEAD, 'audio/jobs.py', '@contextmanager\ndef _close_stage_resource', '\n\ndef atomic_json'),
    'consumer': fragment(HEAD, 'ui/desktop_evidence_panel.py', '    def recover_draft(', '\n    def _initial_refresh'),
}
expected_hashes = {
    'base': '41b53143aa160b4ae562defbe3bde5552d44faa2a0babf45877294de1bcffb1c',
    'fixed': 'f6fc4345cb4d77e35dd246017c9a85e0da4f89a0e683b7f3f6e32d5ca62b9eea',
    'helper': '969bed7ef9ecb2003ceef43595a9297a50752046f820a4fcd8cebdb74847a8ea',
    'consumer': 'ec0cc7d72fe15a4c12daad1801e5599ccd2289ef0b881d918caab04e8b559de6',
}
assert {k:sha256(v.encode()).hexdigest() for k,v in fragments.items()} == expected_hashes
if sys.platform != 'linux':
    raise SystemExit('This replay is scoped to the executed Linux POSIX metadata branches.')

# Native controls and saved-row authorization/store are test doubles.
class Control:
    def __init__(self,value=''): self.value=value; self.focused=False
    def GetValue(self): return self.value
    def SetValue(self,value): self.value=value
    ChangeValue=SetValue
    def SetFocus(self): self.focused=True
@dataclass(frozen=True)
class Draft:
    workspace:str; topic:str; evidence:str; source_sha256:str; baseline_sha256:str; text:str; revision:str; updated_at:str
    def source_matches(self,row): return self.source_sha256==row.source_sha256
    def matches(self,row): return self.source_matches(row) and self.baseline_sha256==sha256(row.note.encode()).hexdigest()
class Store:
    def __init__(self,path,read): self.path=path; self.read=read
    def get(self,*key):
        data=json.loads(self.read(self.path,self.path.lstat()).decode())
        assert data['version']==1 and data['kind']=='carr-evidence-drafts'
        d=Draft(**data['drafts'][0]); assert key==(d.workspace,d.topic,d.evidence); return d
class Panel:
    def _current(self,epoch): return self._evidence_epoch==epoch
    def _authorized_recovery_row(self): return self.displayed
    def _dirty(self): return self.note.GetValue()!=self.displayed.note
    def _tr(self,text,**kwargs): return text.format(**kwargs)

modules={n:ModuleType(n) for n in ('carr_library','carr_library.ui','carr_library.ui.research_actions')}
modules['carr_library.ui.research_actions'].localize_dialog_buttons=lambda *a:None
sys.modules.update(modules)
row=SimpleNamespace(evidence_id='доказ',note='Saved baseline',source_sha256='1'*64)
fixture={'kind':'carr-evidence-drafts','version':1,'drafts':[{'workspace':'бібліотека','topic':'тема','evidence':'доказ','source_sha256':row.source_sha256,'baseline_sha256':sha256(row.note.encode()).hexdigest(),'text':'Відновлена думка. Slovenská poznámka. 🚂','revision':'a'*32,'updated_at':'2026-01-01T00:00:00.000000Z'}]}
raw=(json.dumps(fixture,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
assert len(raw)==461 and sha256(raw).hexdigest()=='d20a56d8e8d9c890ac4abd4239c6a5fbe114743efc0d72b1eb0e1340105a1e33'
real_open,real_fstat,real_fdopen,real_close=os.open,os.fstat,os.fdopen,os.close
cases=[]
for version in ('base','fixed'):
    env={'os':os,'stat':stat,'contextmanager':contextmanager,'identity_timestamp_ns':lambda st:st.st_ctime_ns,'stream_change_time':lambda stream:None}
    exec(fragments['helper'],env);exec(fragments[version],env)
    for point in ('descriptor_fstat','fdopen','read_stop','read_failure','close_only','healthy'):
        with TemporaryDirectory() as td:
            path=Path(td)/'evidence-drafts.json';path.write_bytes(raw);fds=set();closed=[]
            primary=InterruptedError(errno.EINTR,'controlled primary Stop') if point=='read_stop' else OSError(errno.EIO,'controlled primary operation failure')
            cleanup=OSError(errno.ENOSPC,'controlled secondary close failure')
            def opened(p,*a,**kw):
                fd=real_open(p,*a,**kw)
                if Path(p)==path:fds.add(fd)
                return fd
            def statted(fd):
                if point=='descriptor_fstat' and fd in fds:raise primary
                return real_fstat(fd)
            def mark_closed(fd):
                try:real_fstat(fd)
                except OSError as e:assert e.errno==errno.EBADF
                else:raise AssertionError('descriptor leaked')
                assert fd in fds;fds.remove(fd);closed.append(fd)
            def closed_fd(fd):
                if fd not in fds:return real_close(fd)
                real_close(fd);mark_closed(fd)
                if point in ('descriptor_fstat','fdopen'):raise cleanup
            class Reader:
                def __init__(self,stream,fd):self.stream=stream;self.fd=fd
                def __enter__(self):return self
                def __exit__(self,*args):self.close()
                def fileno(self):return self.stream.fileno()
                def read(self,size):
                    if point in ('read_stop','read_failure'):raise primary
                    return self.stream.read(size)
                def close(self):
                    self.stream.close();mark_closed(self.fd)
                    if point!='healthy':raise cleanup
            def fdopen(fd,*a,**kw):
                if fd not in fds:return real_fdopen(fd,*a,**kw)
                if point=='fdopen':raise primary
                return Reader(real_fdopen(fd,*a,**kw),fd)
            chooser=Mock();chooser.ShowModal.return_value=1;chooser.GetSelection.return_value=0
            wx=SimpleNamespace(ID_OK=1,SingleChoiceDialog=Mock(return_value=chooser))
            methenv={'wx':wx};exec(textwrap.dedent(fragments['consumer']),methenv)
            Panel.recover_draft=methenv['recover_draft']
            panel=Panel();panel._evidence_epoch=0;panel._recovery_store=Store(path,env['_read_pinned']);panel.workspace='бібліотека';panel.topic='тема';panel.displayed=row;panel.note=Control(row.note);panel.status=Control();panel._recovery_seen=set();panel.frame=object();panel._recovery_owned=None
            err=None
            with patch.object(os,'open',opened),patch.object(os,'fstat',statted),patch.object(os,'close',closed_fd),patch.object(os,'fdopen',fdopen):
                try: panel._recovery_store.get(panel.workspace,panel.topic,row.evidence_id)
                except Exception as e:err=e
                panel.recover_draft()
                if point=='healthy':
                    assert chooser.ShowModal.call_count==1 and panel.note.GetValue()==fixture['drafts'][0]['text']
                    assert len(closed)==3
                else:
                    assert chooser.ShowModal.call_count==0 and panel.note.GetValue()==row.note and panel.status.focused and panel._recovery_owned is None
                    assert len(closed)==2
                assert not fds
            expected=None if point=='healthy' else cleanup if point=='close_only' else primary
            ok=err is expected and (expected is None or str(expected) in panel.status.GetValue())
            if version=='fixed' and point not in ('healthy','close_only'):
                assert any('close also failed (errno=28)' in n for n in err.__notes__)
            assert path.read_bytes()==raw
            if point!='healthy':
                panel.recover_draft(); assert chooser.ShowModal.call_count==1 and panel.note.GetValue()==fixture['drafts'][0]['text'] and panel.note.focused
            assert row.note=='Saved baseline' and path.read_bytes()==raw
            cases.append({'version':version,'point':point,'pass':ok,'observed':None if err is None else str(err),'descriptor_closed':True,'retained_bytes_equal':True,'explicit_recovery_pass':True})
            print(version,point,'PASS' if ok else 'FAIL', 'error',str(err))
assert sum(c['pass'] for c in cases if c['version']=='base')==2
assert sum(c['pass'] for c in cases if c['version']=='fixed')==6
print(json.dumps({'python':sys.version,'platform':sys.platform,'fragment_sha256':expected_hashes,'fixture_sha256':sha256(raw).hexdigest(),'fixture_bytes':len(raw),'cases':cases},ensure_ascii=False,indent=2))
