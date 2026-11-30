"""Headless source route tests; no native wx or model inference claim."""
from collections import deque
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import os
import shutil
import wave
import pytest

from carr_library.ui import kx47_omnivoice_dialog as dialog
from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import ModelManifestError


def sha(path): return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def selected(tmp_path, monkeypatch):
    runtime=tmp_path/'runtime'; runtime.mkdir()
    runtime_manifest=runtime/'manifest.json'; runtime_manifest.write_bytes(b'{}')
    library=tmp_path/'library'; library.mkdir()
    wav=tmp_path/'власний.wav'
    with wave.open(str(wav),'wb') as audio:
        audio.setparams((1,2,24000,24000,'NONE','not compressed'))
        audio.writeframes(b'\x00\x01'*24000)
    transcript=tmp_path/'текст.txt'; transcript.write_text('Український текст.',encoding='utf-8')
    parent=tmp_path/'private'; parent.mkdir()
    destination=parent/'profile'
    runtime_info=SimpleNamespace(path=runtime_manifest,root=runtime,manifest_sha256=sha(runtime_manifest))
    calls=[]
    class Manifest:
        @classmethod
        def load(cls,path,*,engine,expected_sha256=None):
            calls.append('load')
            if expected_sha256 is not None and sha(path)!=expected_sha256:
                raise ModelManifestError('manifest changed')
            return runtime_info
    def copy(source,dest,*,maximum,cancelled):
        dialog._cancelled(cancelled)
        content=source.read_bytes()
        assert len(content)<=maximum
        dest.write_bytes(content)
        calls.append('copy')
        return len(content),sha(dest)
    def measure(wav_path,txt_path,*,cancelled):
        dialog._cancelled(cancelled)
        assert txt_path.read_text(encoding='utf-8')
        with wave.open(str(wav_path),'rb') as audio:
            info=dict(frames=audio.getnframes(),sample_rate=audio.getframerate(),peak=.0078125,
                      warnings=('quiet_reference','short_reference'))
        calls.append('measure')
        return info
    def prepare(runtime,recording,transcript,destination,**kwargs):
        calls.append('prepare')
        dialog._cancelled(kwargs['cancelled'])
        if sha(runtime)!=kwargs['expected_runtime_sha256']:
            raise ModelManifestError('runtime changed')
        if {'reference.wav':sha(recording),'reference.txt':sha(transcript)}!=kwargs['expected_reference_sha256']:
            raise ModelManifestError('reference changed')
        assert kwargs['authorized'] is True and kwargs['accepted_warnings']==('quiet_reference','short_reference')
        destination.mkdir()
        shutil.copyfile(recording,destination/'reference.wav')
        shutil.copyfile(transcript,destination/'reference.txt')
        path=destination/'manifest.json'; path.write_bytes(b'{}')
        return path
    monkeypatch.setattr(dialog,'LocalModelManifest',Manifest)
    monkeypatch.setattr(omni,'runtime_parameters',lambda value:(runtime/'python.exe','CPU',('uk','en','ja')))
    monkeypatch.setattr(omni,'_copy_input',copy)
    monkeypatch.setattr(omni,'reference_parameters',measure)
    monkeypatch.setattr(omni,'prepare_omnivoice_profile',prepare)
    args=(runtime_manifest,wav,transcript,destination)
    opts=dict(library_root=library,name='Тест',authorized=True)
    return SimpleNamespace(args=args,opts=opts,calls=calls,runtime=runtime_manifest,wav=wav,transcript=transcript,
        parent=parent,destination=destination,library=library,measure=measure)


def review(s): return dialog.review_reference(*s.args,**s.opts)


def prepare(s,r,**kw):
    opts=dict(library_root=s.library,authorized=True,listened=True,accepted_warnings=r.warnings)
    opts.update(kw)
    return dialog.prepare_reviewed_reference(r,**opts)


@pytest.mark.parametrize('auth,cancelled',[(False,False),(1,False),(True,True)])
def test_no_review_authority_no_read(selected,auth,cancelled):
    with pytest.raises((PermissionError,InterruptedError)):
        dialog.review_reference(*selected.args,**{**selected.opts,'authorized':auth},cancelled=lambda:cancelled)
    assert not selected.calls and not selected.destination.exists()


def test_review_receipt_and_prepare(selected):
    r=review(selected)
    assert r.files==tuple(sorted({'reference.wav':sha(selected.wav),'reference.txt':sha(selected.transcript)}.items()))
    assert r.runtime_sha256==sha(selected.runtime)
    assert r.languages==('uk','en','ja') and r.warnings==('quiet_reference','short_reference')
    assert not selected.destination.exists() and not list(selected.parent.glob('.kx47-omnivoice-review-*'))
    path=prepare(selected,r)
    assert path==selected.destination/'manifest.json'
    assert sha(path.parent/'reference.wav')==sha(selected.wav)
    assert sha(path.parent/'reference.txt')==sha(selected.transcript)


@pytest.mark.parametrize('changed',['wav','transcript','runtime','parent','library','authorization','listening','warnings','cancel'])
def test_review_authority_is_bound(selected,changed,tmp_path):
    r=review(selected); opts={}
    if changed in ('wav','transcript','runtime'):
        p=getattr(selected,changed); p.write_bytes(p.read_bytes()+b'x')
    elif changed=='parent':
        selected.parent.rename(tmp_path/'moved'); selected.parent.mkdir()
    elif changed=='library':
        other=tmp_path/'other'; other.mkdir(); opts['library_root']=other
    elif changed=='authorization': opts['authorized']=False
    elif changed=='listening': opts['listened']=False
    elif changed=='warnings': opts['accepted_warnings']=tuple(reversed(r.warnings))
    elif changed=='cancel': opts['cancelled']=lambda:True
    with pytest.raises((ModelManifestError,PermissionError,InterruptedError)):
        prepare(selected,r,**opts)
    assert not selected.destination.exists()


@pytest.mark.parametrize('kind',['reference','transcript','runtime'])
def test_mutation_during_review_is_rejected(selected,monkeypatch,kind):
    def change(wav,transcript,**kw):
        info=selected.measure(wav,transcript,**kw)
        p={'reference':wav,'transcript':transcript,'runtime':selected.runtime}[kind]
        p.write_bytes(p.read_bytes()+b'x')
        return info
    monkeypatch.setattr(omni,'reference_parameters',change)
    with pytest.raises(ModelManifestError): review(selected)
    assert not selected.destination.exists() and not list(selected.parent.glob('.kx47-omnivoice-review-*'))


def test_review_summary_names_declared_not_actual(selected):
    r=review(selected)
    for language in ('en','uk'):
        tr=dialog.dialog_translator(SimpleNamespace(ui_language=language),dialog._UK)
        summary=dialog.review_summary(r,tr)
        assert 'uk, en, ja' in summary and r.runtime_sha256 in summary
        assert 'Український текст.' not in summary
        assert ('not inference' if language=='en' else 'а не інференсу') in summary


@pytest.mark.parametrize('mode',['cancel-file','deny-first','deny-second','late-stop','scope-change','success'])
def test_supervised_native_route_without_native_wx(selected,monkeypatch,mode):
    session=SimpleNamespace(busy=False,closed=False,stop_flag=False,scope=True)
    session.current=lambda:session.scope
    session.stopped=lambda:session.stop_flag or not session.scope
    def guard():
        if not session.current(): raise InterruptedError('scope changed')
    session.guard=guard
    jobs=deque(); titles=[]
    def submit(title,work,done,*,kind):
        titles.append(kind); jobs.append((work,done)); return True
    session.submit=submit
    reports=[]; displayed=[]; picker_results=deque([selected.runtime,selected.wav,selected.transcript,selected.parent])
    if mode=='cancel-file': picker_results[0]=None
    approvals=deque([mode!='deny-first',mode!='deny-second'])
    destroyed=[]
    class Picker:
        def __init__(self,result): self.result=result
        def ShowModal(self): return 1 if self.result else 0
        def GetPath(self): return str(self.result)
        def Destroy(self): destroyed.append(True)
    wx=SimpleNamespace(FD_OPEN=1,FD_FILE_MUST_EXIST=2,DD_DIR_MUST_EXIST=4,YES_NO=8,NO_DEFAULT=16,
        ICON_QUESTION=32,ID_OK=1,ID_YES=1,FileDialog=lambda *a,**k:Picker(picker_results.popleft()),
        DirDialog=lambda *a,**k:Picker(picker_results.popleft()),
        MessageDialog=lambda *a,**k:Picker(approvals.popleft()))
    class Dialogs:
        def fields(self,*a,**k): return {'name':'Test','folder':'profile'}
        def show(self,*a):
            displayed.append(a[-1])
            if mode=='scope-change': session.scope=False
    monkeypatch.setattr(dialog,'NativeDialogs',Dialogs)
    monkeypatch.setattr(dialog,'_with_reservation',lambda root,parent,stop,work:work(stop))
    view=SimpleNamespace(wx=wx,dialog=object(),session=session,frame=SimpleNamespace(ui_language='uk',working=False),
        store=SimpleNamespace(library_root=selected.library),reviewed='old',controls=lambda:None,
        report=reports.append,status=SimpleNamespace(SetFocus=lambda:None),details=SimpleNamespace(ChangeValue=lambda x:None))
    dialog.show_omnivoice_reference(view)
    if mode in ('cancel-file','deny-first'):
        assert not jobs and view.reviewed=='old'
        return
    work,done=jobs.popleft(); result=work()
    assert titles==['review'] and view.reviewed is None
    if mode=='late-stop': session.stop_flag=True
    if mode=='scope-change':
        with pytest.raises(InterruptedError): done(result)
    else: done(result)
    if mode!='success':
        assert not jobs and not selected.destination.exists()
        return
    work,done=jobs.popleft(); result=work(); done(result)
    assert titles==['review','save'] and result.is_file()
    assert 'Рушій ще не виконувався' in reports[-1]
    assert view.reviewed is None  # the existing registration approval is separate


def test_resource_request_and_stop_propagation(selected,monkeypatch):
    observed=[]
    def reserve(request,*,operation_id,cancelled):
        observed.append((request,operation_id,cancelled))
        @contextmanager
        def lease():
            try: yield SimpleNamespace(cancelled=lambda:True)
            finally: observed.append('released')
        return lease()
    monkeypatch.setattr(dialog.ResourceBroker,'for_app',lambda *a,**k:SimpleNamespace(reserve=reserve))
    stop=lambda:False
    assert dialog._with_reservation(selected.library,selected.parent,stop,lambda stop:stop()) is True
    request,operation_id,callback=observed[0]
    assert request.cpu_slots==1 and request.disk_path==selected.parent
    assert request.disk_bytes>=omni.MAX_REFERENCE_BYTES+omni.MAX_TRANSCRIPT_BYTES
    assert operation_id.startswith('omnivoice-reference:') and callback is stop
    assert observed[-1]=='released'
