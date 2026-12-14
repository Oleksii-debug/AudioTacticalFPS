"""Real historical wheel / exact two-product-overlay replay. Controlled faults only."""
from copy import deepcopy
from contextlib import contextmanager
from hashlib import sha1, sha256
from pathlib import Path
from types import SimpleNamespace
import json
import os
import shutil
import sys
import pytest
from carr_library import transcription_subtitles as edits

PROJECT=dict(schema=edits.SCHEMA, id='a' * 32, title='Українські субтитри',
    duration_ms=5000, source=dict(job_id='b' * 32, run_id='c' * 32,
        completion_sha256='1' * 64, output_path='speech.json', output_sha256='2' * 64,
        input_path='inputs/root-1/recording.wav', input_sha256='3' * 64,
        original_cues_sha256='4' * 64), speaker_annotation=None,
    cues=[dict(id='cue-000001', start_ms=100, end_ms=1500, text='Добрий день.', speakers=[]),
          dict(id='cue-000002', start_ms=1500, end_ms=3000, text='Hello world.', speakers=[]),
          dict(id='cue-000003', start_ms=4000, end_ms=5000, text='Ще одна репліка.', speakers=[])])
FIXTURE=Path(os.environ['OLD_PROJECT'])

def old_project(tmp_path):
    root=tmp_path/'library';root.mkdir()
    path=tmp_path/'Старий проєкт.json'
    raw=FIXTURE.read_bytes(); path.write_bytes(raw)
    loaded,digest=edits.load_project(path)
    assert loaded==PROJECT and digest==sha256(raw).hexdigest()
    return root,path,raw,loaded,digest

def verify_result(root, target, project, result):
    assert result['status']=='complete' and result['files']==6
    receipt=json.loads((target/'edited-export.json').read_bytes())
    assert receipt['source']==project['source'] and receipt['inference_performed'] is False
    assert {row['path'] for row in receipt['outputs']}=={'transcript.txt','transcript.srt','transcript.vtt','transcript.json','subtitle-project.json'}
    for row in receipt['outputs']:
        raw=(target/row['path']).read_bytes()
        assert len(raw)==row['bytes'] and sha256(raw).hexdigest()==row['sha256']
        expected=(edits._bytes(project) if row['path']=='subtitle-project.json' else edits.render(project,Path(row['path']).suffix[1:]))
        assert raw==expected
    assert edits.load_project(target/'subtitle-project.json')[0]==project
    assert not list(root.iterdir())

@pytest.mark.parametrize('kind',['stop','io','validation'])
@pytest.mark.parametrize('cleanup_mode',['normal','remove','replace'])
def test_old_project_export_primary(tmp_path,monkeypatch,kind,cleanup_mode):
    root,path,raw,loaded,digest=old_project(tmp_path)
    target=tmp_path/'Субтитри retry'
    stopped=False
    primary={'stop':None,'io':OSError('Primary subtitle I/O failure'),'validation':ValueError('Primary subtitle validation failure')}[kind]
    sync,remove=edits.jobs._sync_directory,shutil.rmtree
    stages=[]; displaced=tmp_path/'retained-original-stage'
    def fail_after_sync(p):
        nonlocal stopped
        sync(p)
        if not p.name.startswith('.subtitle-export-'):return
        stages.append(p)
        if cleanup_mode=='replace':
            p.rename(displaced);p.mkdir();(p/'foreign.txt').write_bytes(b'Unrelated replacement must survive')
        if kind=='stop':stopped=True;return
        raise primary
    def fail_stage_remove(p,*args,**kwargs):
        if stages and Path(p)==stages[0]:raise OSError('Synthetic owned-stage cleanup failure')
        return remove(p,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(edits.jobs,'_sync_directory',fail_after_sync)
        if cleanup_mode=='remove':patch.setattr(shutil,'rmtree',fail_stage_remove)
        with pytest.raises(InterruptedError if kind=='stop' else type(primary)) as caught:
            edits.export_project(loaded,target,private_root=root,cancelled=lambda:stopped)
        if kind=='stop':assert 'Transcription stopped.' in str(caught.value)
        else:assert caught.value is primary
        notes=getattr(caught.value,'__notes__',())
        assert any('stage cleanup also failed' in note for note in notes)==(cleanup_mode!='normal')
    assert not target.exists()
    stage,=stages; retained=None
    if cleanup_mode=='normal':assert not stage.exists()
    elif cleanup_mode=='replace':
        assert (stage/'foreign.txt').read_bytes()==b'Unrelated replacement must survive';retained=displaced
    else:retained=stage
    old_receipt=(retained/'edited-export.json').read_bytes() if retained else None
    assert path.read_bytes()==raw and edits.load_project(path)==(PROJECT,digest)
    stopped=False
    result=edits.export_project(loaded,target,private_root=root,cancelled=lambda:stopped)
    verify_result(root,target,loaded,result)
    assert path.read_bytes()==raw
    if retained:assert (retained/'edited-export.json').read_bytes()==old_receipt
    if cleanup_mode=='replace':assert (stage/'foreign.txt').read_bytes()==b'Unrelated replacement must survive'

@pytest.mark.parametrize('phase,expected',[('metadata',InterruptedError),('eof',InterruptedError),('limit',InterruptedError),('normal',None),('oversize',ValueError),('settlement_error',RuntimeError)])
def test_old_project_final_read(tmp_path,monkeypatch,phase,expected):
    root,path,raw,project,digest=old_project(tmp_path)
    stopped,finalized=False,[]
    real_regular,real_reader=edits.regular,edits.jobs.verified_reader
    def observe_size(value):
        nonlocal stopped
        info=real_regular(value)
        if phase=='metadata':stopped=True
        if phase=='limit':return SimpleNamespace(st_size=len(raw)-1)
        return info
    @contextmanager
    def reader(value):
        nonlocal stopped
        with real_reader(value) as stream:
            class ReadBoundary:
                def read(self,size):
                    nonlocal stopped
                    block=stream.read(size)
                    if ((phase=='eof' and not block) or (phase=='limit' and block)):stopped=True
                    return block
            yield ReadBoundary()
            finalized.append(True)
            if ((phase in ('eof','limit') and stopped) or phase=='settlement_error'):
                raise RuntimeError('controlled final identity observation failure')
    with monkeypatch.context() as scoped:
        scoped.setattr(edits,'regular',observe_size);scoped.setattr(edits.jobs,'verified_reader',reader)
        if phase in ('metadata','limit','oversize'):scoped.setattr(edits,'MAX_BYTES',len(raw)-1)
        if expected is None:assert edits.load_project(path,cancelled=lambda:stopped)==(project,digest)
        else:
            with pytest.raises(expected):edits.load_project(path,cancelled=lambda:stopped)
        if phase in ('eof','limit'):assert not finalized
    assert path.read_bytes()==raw and edits.load_project(path)==(project,digest)
    target=tmp_path/'reopened-export';verify_result(root,target,project,edits.export_project(project,target,private_root=root))
    assert path.read_bytes()==raw

@pytest.mark.parametrize('cleanup_mode',['remove','replace'])
def test_joint_read_stop_during_final_staged_export(tmp_path,monkeypatch,cleanup_mode):
    """Both corrections are necessary: Stop during actual staged read + cleanup error."""
    root,path,raw,project,digest=old_project(tmp_path)
    target=tmp_path/'combined-export'; displaced=tmp_path/'retained'
    stopped=False;stages=[]
    reader=edits.jobs.verified_reader;remove=shutil.rmtree
    @contextmanager
    def observed(value):
        nonlocal stopped
        with reader(value) as stream:
            p=Path(value)
            if not p.parent.name.startswith('.subtitle-export-') or p.name!='transcript.txt':
                yield stream;return
            class Boundary:
                def read(self,size):
                    nonlocal stopped
                    block=stream.read(size)
                    if not block:
                        stopped=True;stages.append(p.parent)
                    return block
            yield Boundary()
            if stopped:raise RuntimeError('controlled final staged identity failure')
    def failed_remove(p,*args,**kwargs):
        if stages and Path(p)==stages[0]:raise OSError('controlled cleanup refusal')
        return remove(p,*args,**kwargs)
    real_checked=edits.jobs.checked_directory
    def observed_directory(p,*args,**kwargs):
        # Replacement injected at cleanup inspection after the stopped read.
        if cleanup_mode=='replace' and stopped and stages and Path(p)==stages[0] and not displaced.exists():
            p=Path(p);p.rename(displaced);p.mkdir();(p/'foreign.txt').write_bytes(b'Keep foreign directory')
        return real_checked(p,*args,**kwargs)
    with monkeypatch.context() as scoped:
        scoped.setattr(edits.jobs,'verified_reader',observed)
        if cleanup_mode=='remove':scoped.setattr(shutil,'rmtree',failed_remove)
        else:scoped.setattr(edits.jobs,'checked_directory',observed_directory)
        with pytest.raises(InterruptedError,match='Transcription stopped.') as caught:
            edits.export_project(project,target,private_root=root,cancelled=lambda:stopped)
        assert any('stage cleanup also failed' in n for n in getattr(caught.value,'__notes__',()))
    assert not target.exists(); stage,=stages
    retained=displaced if cleanup_mode=='replace' else stage
    old_receipt=(retained/'edited-export.json').read_bytes()
    if cleanup_mode=='replace':assert (stage/'foreign.txt').read_bytes()==b'Keep foreign directory'
    assert path.read_bytes()==raw and edits.load_project(path)==(project,digest)
    result=edits.export_project(project,target,private_root=root)
    verify_result(root,target,project,result)
    assert path.read_bytes()==raw and (retained/'edited-export.json').read_bytes()==old_receipt
    if cleanup_mode=='replace':assert (stage/'foreign.txt').read_bytes()==b'Keep foreign directory'

@pytest.fixture(scope='session',autouse=True)
def loaded_modules():
    yield
    items={}
    for name,module in sorted(sys.modules.items()):
        if not name.startswith('carr_library'):continue
        file=getattr(module,'__file__',None)
        if not file or not file.endswith('.py'):continue
        p=Path(file);data=p.read_bytes(); rel='carr-library/src/'+p.relative_to(Path(edits.__file__).parents[1]).as_posix()
        items[rel]=sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    Path(os.environ['MODULE_REPORT']).write_text(json.dumps(items,indent=2,sort_keys=True)+'\n')

if __name__=='__main__':
    root=FIXTURE.parent/'fixture-library';root.mkdir(exist_ok=True)
    receipt=edits.save_project(PROJECT,FIXTURE,private_root=root)
    print('historical saved fixture',receipt)
