import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import os
import pytest

ROOT = Path(os.environ.get('RES03_SOURCE', Path(__file__).resolve().parents[2] / 'src' / 'carr_library'))

def get_method(tree, cls, name):
    owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    return next(n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name == name)

def load_methods():
    studio = ast.parse((ROOT / 'ui/audio_studio.py').read_text(encoding='utf-8'))
    clips = ast.parse((ROOT / 'audio/clips.py').read_text(encoding='utf-8'))
    fingerprint = next(n for n in clips.body if isinstance(n, ast.FunctionDef) and n.name == 'script_fingerprint')
    snapshot = get_method(studio, 'StudioController', 'clip_snapshot')
    check = get_method(studio, 'StudioController', '_assert_clip_snapshot')
    edit = get_method(studio, 'AudioStudioDialog', 'edit_clips')
    namespace = {'Path': Path}
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        return SimpleNamespace(digest=digest, script_fingerprint=namespace['script_fingerprint'], show_clip_editor=namespace.get('show'))
    namespace['digest'] = digest
    namespace['__builtins__'] = {**vars(__import__('builtins')), '__import__': fake_import}
    for node in (fingerprint, snapshot, check, edit):
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<source method>', 'exec'), namespace)
    return namespace

@pytest.fixture
def methods():
    return load_methods()

class Controller:
    def __init__(self, path, methods):
        self.input_kind='script'; self.output_dir=path; self.private_root=path
        self.project_id='project-a'; self.source_reference=None
        self.draft=SimpleNamespace(source_sha256='a'*64, source_id='source-a', assert_source=lambda: None)
        self.script='hello'; self.title='Title'; self.voice='voice'; self.language='en'
        self._output_folder=lambda p:p
        self.clip_snapshot=lambda:methods['clip_snapshot'](self)
        self._assert_clip_snapshot=lambda f:methods['_assert_clip_snapshot'](self,f)
        self.fingerprint=lambda:methods['script_fingerprint'](**self.clip_snapshot())
        self.clip_editor=lambda snap:SimpleNamespace(fingerprint=methods['script_fingerprint'](**snap),plan=object())
        self.prepared=[]; self.accepted=[]
    def prepare_clip_edit(self, editor, request, cancelled):
        self._assert_clip_snapshot(editor.fingerprint)
        self.prepared.append(request)
        return {'fingerprint':editor.fingerprint,'clip_id':'x', **({'preview':'clip.wav'} if request['action']=='preview' else {'script':'changed'})}
    def accept_clip_edit(self, value):
        self._assert_clip_snapshot(value['fingerprint']); self.accepted.append(value)

@pytest.mark.parametrize('field,value',[('project_id','project-b'),('source_reference',{'book':'b'}),('source_sha256','b'*64),('source_id','source-b'),('script','changed'),('title','new title'),('voice','new voice'),('language','uk'),('input_kind','text')])
def test_scope_changes(tmp_path,methods,field,value):
    c=Controller(tmp_path,methods); f=c.fingerprint()
    setattr(c.draft if field.startswith('source_') and field!='source_reference' else c,field,value)
    with pytest.raises(ValueError): c._assert_clip_snapshot(f)

def test_replaced_folder(tmp_path,methods):
    p=tmp_path/'audio'; p.mkdir(); c=Controller(p,methods); f=c.fingerprint(); p.rename(tmp_path/'old'); p.mkdir()
    with pytest.raises(ValueError): c._assert_clip_snapshot(f)

def test_unchanged(tmp_path,methods):
    c=Controller(tmp_path,methods); c._assert_clip_snapshot(c.fingerprint())

def test_unscoped_compatible(tmp_path,methods):
    args=dict(script='hello',title='Title',voice='v',language='en',input_kind='script',project_dir=tmp_path)
    expected=methods['digest']({**args,'project_dir':str(tmp_path.absolute())})
    assert methods['script_fingerprint'](**args)==expected

class Dialog:
    def __init__(self,controller):
        self.controller=controller; self.closed=False; self.close_pending=False; self.cancelled=SimpleNamespace(is_set=lambda:False)
        self.dialog=object(); self.jobs=[]; self.deferred=[]; self.errors=[]; self.played=[]
        self.playback_device=SimpleNamespace(GetSelection=lambda:0); self.playback_device_ids=[None]
        self.playback=SimpleNamespace(play=lambda *a,**k:self.played.append(a),set_segments=lambda x:None)
        self.script=SimpleNamespace(SetFocus=lambda:None)
    def _capture(self): pass
    def _run(self,label,worker,accept): self.jobs.append((worker,accept))
    def _error(self,e): self.errors.append(e)
    def _with_quiet_output(self,fn): self.deferred.append(fn)
    def _refresh_playback_choices(self): pass
    def refresh_playback(self): pass
    def _refresh_text(self): pass
    def _message(self,*a,**k): pass
    def finish(self):
        work,accept=self.jobs.pop(0)
        try: accept(work())
        except Exception as e: self._error(e)

def mutate(d,kind,tmp_path,methods):
    if kind=='controller': d.controller=Controller(tmp_path,methods)
    elif kind=='draft': d.controller.draft=SimpleNamespace(**vars(d.controller.draft))
    elif kind=='cancel': d.cancelled.is_set=lambda:True
    elif kind=='close': d.close_pending=True
    elif kind=='script': d.controller.script='changed'

@pytest.mark.parametrize('kind',['controller','draft','cancel','close','script'])
@pytest.mark.parametrize('stage',['before_selection','after_modal','before_acceptance','before_playback'])
def test_stale_dialog(tmp_path,methods,kind,stage):
    c=Controller(tmp_path,methods); d=Dialog(c)
    def show(*a,**k):
        if stage=='after_modal': mutate(d,kind,tmp_path,methods)
        return {'action':'preview','clip_id':'x'}
    methods['show']=show; methods['edit_clips'](d)
    if stage=='before_selection': mutate(d,kind,tmp_path,methods)
    if stage in ('before_selection','after_modal'):
        d.finish(); assert not d.jobs; assert not c.prepared; assert not d.played; return
    d.finish(); assert len(d.jobs)==1
    worker,accept=d.jobs.pop(0); value=worker()
    if stage=='before_acceptance':
        mutate(d,kind,tmp_path,methods)
        try: accept(value)
        except (ValueError,InterruptedError) as e: d._error(e)
        assert not c.accepted; assert not d.controller.accepted; assert not d.deferred; return
    accept(value); assert len(d.deferred)==1
    mutate(d,kind,tmp_path,methods); d.deferred[0](); assert not d.played

@pytest.mark.parametrize('action',['preview','edit'])
def test_current_dialog(tmp_path,methods,action):
    c=Controller(tmp_path,methods); d=Dialog(c); methods['show']=lambda *a,**k:{'action':action,'clip_id':'x'}
    methods['edit_clips'](d); d.finish(); d.finish(); assert len(c.accepted)==1; assert not d.errors
    if action=='preview': d.deferred[0](); assert len(d.played)==1
    else: assert not d.deferred
