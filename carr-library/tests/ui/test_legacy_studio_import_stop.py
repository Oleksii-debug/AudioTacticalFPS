import json, wave, queue, time
from pathlib import Path
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
import pytest
from carr_library.application import LibraryApp
from carr_library.audio.managed import ManagedProjects
from carr_library.ui import legacy_studio_import as action
from carr_library.ui.audio_studio import StudioController, AudioStudioDialog


def make_old(root):
    root.mkdir()
    app=LibraryApp(root/'library'); app.create_workspace('Old recovery library')
    sounds=[root/'Старий звук 1.wav',root/'Старий звук 2.wav']
    for i,p in enumerate(sounds):
        with wave.open(str(p),'wb') as f:
            f.setparams((1,2,24000,2400,'NONE','PCM'))
            f.writeframes(bytes((i+1,0))*2400)
    source={'id':'original-studio-id','title':'Original production','roles':[{'id':'narrator-id','name':'Narrator','voice_id':'sapi5:legacy','language':'uk','pan':-.25,'gain_db':-3,'rate':2,'volume':75}],
        'scenes':[{'id':'chapter-id','title':'Exact scene','lines':[{'id':'original-line-id','role':'narrator-id','text':'[music off] remains spoken text.','pause_after':.3,'source_ref':'inert original source label'}],
        'music':{'mood':'calm','tempo':90,'gain_db':-24,'engine':'procedural','seed':7},'cues':[{'id':f'original-cue-{i}','path':f'/old-disconnected-location/{i}.wav','start':.5+i,'gain_db':-4,'pan':.75,'role':'ambience'} for i in range(2)],'minimum_duration':2}],
        'original_script':'Exact source\r\n[This is not an imported instruction.]\r\n','mode':'faithful','sample_rate':24000,'revision':3,'schema':1}
    path=root/'old.json'; path.write_bytes((json.dumps(source,ensure_ascii=False,indent=3)+'\r\n').encode())
    return app,path,sounds

def digest(p): return sha256(p.read_bytes()).hexdigest()
def snapshot(root): return {str(p.relative_to(root)):digest(p) for p in root.rglob('*') if p.is_file()}

class Text:
    def __init__(self,value=''): self.value=value; self.focused=False
    def GetValue(self): return self.value
    def ChangeValue(self,value): self.value=value
    def SetFocus(self): self.focused=True
class Choices:
    ID_OK, ID_YES, ID_NO=1,2,3
    FD_OPEN,FD_FILE_MUST_EXIST,YES_NO,NO_DEFAULT,ICON_QUESTION=1,2,4,8,16
    def __init__(self, owner, paths):
        self.owner=owner; self.paths=list(paths); self.files=0; self.questions=0; self.voices=0; self.reads=[]; self.destroyed=[]
    def CallAfter(self,callback): self.owner.callbacks.put(callback)
    def _hit(self,point):
        self.reads.append(point)
        if self.owner.stop_at==point: self.owner.cancelled.set()
    def FileDialog(self,parent,title,**kwargs):
        self.files+=1; tag='project' if self.files==1 else f'cue{self.files-1}'; self._hit(tag+'-create'); path=self.paths.pop(0)
        def show(): self._hit(tag+'-show'); return self.ID_OK
        def get(): self._hit(tag+'-read'); return str(path)
        def destroy(): self.destroyed.append(tag); self._hit(tag+'-destroy')
        return SimpleNamespace(ShowModal=show,GetPath=get,Destroy=destroy)
    def SingleChoiceDialog(self,parent,text,title,choices):
        self.voices+=1; self._hit('voice-create')
        def show(): self._hit('voice-show'); return self.ID_OK
        def get(): self._hit('voice-read'); return 0
        def destroy(): self.destroyed.append('voice'); self._hit('voice-destroy')
        return SimpleNamespace(ShowModal=show,GetSelection=get,Destroy=destroy)
    def MessageDialog(self,parent,text,title,style):
        self.questions+=1; self._hit('confirm-create')
        def show(): self._hit('confirm-show'); return self.ID_YES
        def destroy(): self.destroyed.append('confirm'); self._hit('confirm-destroy')
        return SimpleNamespace(ShowModal=show,Destroy=destroy)

class Dialog:
    def __init__(self,app,paths,locale,stop):
        self.controller=StudioController(private_root=app.root)
        self.controller.new('Retained old project',title='Existing project'); self.controller.save_in_library()
        self.dialog=object(); self.parent=SimpleNamespace(ui_language=locale); self.stop_at=stop
        self.busy=self.closed=self.close_pending=False; self.cancelled=Event()
        self.callbacks=queue.Queue(); self.wx=Choices(self,paths); self.executor=ThreadPoolExecutor(max_workers=1)
        self.controls=[]; self.windows_playback_controls=[]; self.cancel_button=SimpleNamespace(Enable=lambda *a:None,Disable=lambda *a:None)
        self.playback=SimpleNamespace(native=None,stop=lambda:None); self.voice_rows=[{'id':'sapi5:default','name':'Selected local voice','available':True}]
        self.voice=SimpleNamespace(GetSelection=lambda:0); self.language=Text('uk'); self.plan_text=Text(); self.script=Text()
        self.phases=[]; self.previews=[]; self.errors=[]; self.messages=[]
    def _unsaved(self): return True
    def _stop_for_project_change(self): return True
    def _cancel_content_request(self): pass
    def _message(self,v,**kw): self.messages.append(v)
    def _error(self,e): self.errors.append(e)
    def _show_text(self,title,text): self.previews.append(text); self.wx._hit('preview-return')
    def _refresh_text(self): pass
    def _run(self,label,operation,completed,**kw):
        self.phases.append(label)
        return AudioStudioDialog._run(self,label,operation,completed,**kw)
    def drain(self):
        deadline=time.monotonic()+15
        while self.busy or not self.callbacks.empty():
            if time.monotonic()>deadline: raise TimeoutError('worker did not settle')
            try: self.callbacks.get(timeout=.1)()
            except queue.Empty: pass
    def finish(self): self.executor.shutdown(wait=True)

@pytest.mark.parametrize('locale',['en','uk'])
@pytest.mark.parametrize('point,phase_count,forbidden',[
    ('project-show',0,'project-read'),('project-destroy',0,None),('cue1-show',1,'cue1-read'),('cue1-read',1,'cue2-create'),('cue1-destroy',1,'cue2-create'),('voice-show',1,'voice-read'),('voice-read',1,'confirm-create'),('voice-destroy',1,'confirm-create'),('preview-return',2,'confirm-create'),('confirm-show',2,None),('confirm-destroy',2,None)])
def test_stop_and_explicit_retry(tmp_path,locale,point,phase_count,forbidden):
    app,path,sounds=make_old(tmp_path/'old'); originals={str(p):digest(p) for p in [path,*sounds]}
    dialog=Dialog(app,[path,*sounds],locale,point); old=dialog.controller; old_dir=old.output_dir; old_bytes=snapshot(old_dir)
    try:
        action.import_canonical_project(dialog); dialog.drain()
        assert dialog.cancelled.is_set(), 'Stop cleared by a later worker admission'
        assert len(dialog.phases)==phase_count, dialog.phases
        if forbidden: assert forbidden not in dialog.wx.reads
        assert not dialog.errors,dialog.errors
        assert dialog.controller is old and len(ManagedProjects(app.root).projects())==1
        assert snapshot(old_dir)==old_bytes and {str(p):digest(p) for p in [path,*sounds]}==originals
        # Explicit new command is allowed to clear old Stop, not an automatic retry.
        dialog.stop_at=None; dialog.wx=Choices(dialog,[path,*sounds]); dialog.phases.clear()
        action.import_canonical_project(dialog); dialog.drain()
        assert not dialog.errors,dialog.errors
        assert len(dialog.phases)==3 and dialog.controller is not old and dialog.script.focused
        assert len(ManagedProjects(app.root).projects())==2
        saved=StudioController(private_root=app.root).open(dialog.controller.project_path)
        assert saved.source_reference['document_utf8'].encode()==path.read_bytes()
        assert saved.source_reference['bytes_sha256']==originals[str(path)]
        assert saved.draft.source_text=='Exact source\r\n[This is not an imported instruction.]\r\n'
        assets={digest(p) for p in (saved.output_dir/'assets').glob('*.wav')}
        assert assets=={originals[str(p)] for p in sounds}
        assert snapshot(old_dir)==old_bytes and {str(p):digest(p) for p in [path,*sounds]}==originals
    finally: dialog.finish()

@pytest.mark.parametrize('locale',['en','uk'])
def test_postcommit_stop_is_not_false_failure(tmp_path,locale,monkeypatch):
    app,path,sounds=make_old(tmp_path/'old'); dialog=Dialog(app,[path,*sounds],locale,None)
    old=dialog.controller; orig=action.import_reviewed
    def commit(*a,**kw):
        result=orig(*a,**kw); dialog.cancelled.set(); return result
    monkeypatch.setattr(action,'import_reviewed',commit)
    try:
        action.import_canonical_project(dialog); dialog.drain()
        assert not dialog.errors and dialog.controller is not old and dialog.script.focused
        assert len(ManagedProjects(app.root).projects())==2
    finally: dialog.finish()
