import ast, os, json, shutil, tempfile
from pathlib import Path
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from types import SimpleNamespace
from uuid import uuid4
import pytest

@dataclass(frozen=True)
class ConversionAllowance:
    disk_bytes:int=10000
    def to_dict(self): return {'disk_bytes':self.disk_bytes}
@dataclass(frozen=True)
class MediaChoice:
    source:object
    stream_index:int=0
    preset:object=None

def notify(cb, *args):
    if cb: cb(*args)
def check(cb):
    if cb(): raise InterruptedError()

@pytest.fixture
def setup(tmp_path):
    source_dir=tmp_path/'source'; source_dir.mkdir()
    root=tmp_path/'jobs'; root.mkdir()
    sources={}; choices=[]
    for i in range(3):
        path=source_dir/f'файл{i}.wav'; path.write_bytes(bytes([i])* (i+1)*10)
        obj=SimpleNamespace(path=str(path),bytes=path.stat().st_size,sha256=str(i)*64,file_identity=(i,),container='wav',has_video=False,streams=(),processor=('a'*64,'b'*64))
        sources[path.read_bytes()]=obj
        choices.append(MediaChoice(obj,preset=SimpleNamespace(to_dict=lambda:{'format':'wav'})))
    log=[]; preflight=[]; reservations=[]
    def inspect_file(path, _ffmpeg, *, cancelled):
        check(cancelled); log.append(Path(path).name); return sources[Path(path).read_bytes()]
    def publish_new(source,target,**kwargs):
        check(kwargs['cancelled']); shutil.copyfile(source,target)
    def publish_noreplace(source,target,**kwargs):
        check(kwargs['cancelled']); source.rename(target)
    env=dict(MAX_ITEMS=1000,MAX_JOBS=1000,uuid4=uuid4,media_worker=SimpleNamespace(check=check,inspect_file=inspect_file,preflight_vorbis_choices=lambda c,*a,**kw:preflight.append(tuple(c))),_notify=notify,MediaChoice=MediaChoice,ConversionAllowance=ConversionAllowance,text=lambda *a:None,exclusive_writer=lambda *a:nullcontext(),project_lock=lambda *a,**k:nullcontext(),Path=Path,tempfile=tempfile,publish_new=publish_new,validate_definition=lambda x:x,_now=lambda:'now',atomic_json=lambda p,v:p.write_text(json.dumps(v)),_sync_directory=lambda p:None,publish_noreplace=publish_noreplace,optional_present=lambda p:p.exists(),shutil=shutil)
    path=Path(os.environ.get('SOURCE', str(Path(__file__).resolve().parents[2]/'src/carr_library/audio/media_conversion.py')))
    source=path.read_text(encoding='utf-8')
    cls=next(node for node in ast.parse(source).body if isinstance(node,ast.ClassDef) and node.name=='MediaConversionService')
    methods=[node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name in ('inspect','prepare')]
    assert len(methods)==2
    lines=source.splitlines(keepends=True)
    exec('class MediaConversionService:\n'+''.join(''.join(lines[node.lineno-1:node.end_lineno]) for node in methods),env)
    service=env['MediaConversionService'](); service.library_root=tmp_path; service.root=root; service.ffmpeg=None
    service._current=lambda:None; service._ensure=lambda:None; service.jobs=lambda *, cancelled=lambda: False:(); service._save=lambda *a:None
    @contextmanager
    def admission(*args,**kwargs):
        reservations.append(kwargs.get('disk',0)); yield SimpleNamespace(checkpoint=lambda:None)
    service._admission=admission
    return service,choices,root,log,reservations,preflight

def mutate(items, kind, extra):
    if kind=='append': items.append(extra)
    if kind=='clear': items.clear()
    if kind=='replace': items[1]=extra
    if kind=='reverse': items.reverse()

@pytest.mark.parametrize('kind',['append','clear','replace','reverse'])
def test_inspect_snapshot(setup,kind):
    service, choices, root, log, reserves, preflight=setup
    paths=[c.source.path for c in choices[:2]]; original=tuple(paths); progress=[]
    def callback(done,total,state):
        progress.append((done,total))
        if done==1: mutate(paths,kind,choices[2].source.path)
    result=service.inspect(paths,progress=callback)
    assert tuple(c.path for c in result)==original
    assert progress==[(1,2),(2,2)]

@pytest.mark.parametrize('kind',['append','clear','replace','reverse'])
def test_prepare_snapshot(setup,kind):
    service, choices, root, log, reserves, preflight=setup
    selected=list(choices[:2]); original=tuple(selected); progress=[]
    def callback(done,total,state):
        progress.append((done,total))
        if done==1: mutate(selected,kind,choices[2])
    job=service.prepare(selected,progress=callback)
    result=json.loads((root/job/'definition.json').read_text())
    assert [r['origin'] for r in result['inputs']]==[c.source.path for c in original]
    assert reserves==[30]
    assert sum(r['bytes'] for r in result['inputs'])==30
    assert progress==[(1,2),(2,2)]
    if preflight: assert preflight==[original]

@pytest.mark.parametrize('action',['inspect','prepare'])
@pytest.mark.parametrize('invalid',[[],{},[None]*1001])
def test_invalid_selection(setup,action,invalid):
    service,*_=setup
    with pytest.raises(ValueError): getattr(service,action)(invalid)

@pytest.mark.parametrize('action',['inspect','prepare'])
def test_tuple_selection(setup,action):
    service,choices,*_=setup
    if action=='inspect': assert len(service.inspect(tuple(c.source.path for c in choices)))==3
    else: assert service.prepare(tuple(choices))

@pytest.mark.parametrize('count',[1,2,3])
def test_inspect_cancel_final_progress(setup,count):
    service,choices,*_=setup
    cancelled=False
    def callback(done,total,state):
        nonlocal cancelled
        if done==total: cancelled=True
    with pytest.raises(InterruptedError):
        service.inspect([c.source.path for c in choices[:count]],progress=callback,cancelled=lambda:cancelled)

@pytest.mark.parametrize('count',[1,2,3])
def test_prepare_cancel_final_progress(setup,count):
    service,choices,root,*_=setup
    cancelled=False
    def callback(done,total,state):
        nonlocal cancelled
        if done==total: cancelled=True
    with pytest.raises(InterruptedError):
        service.prepare(choices[:count],progress=callback,cancelled=lambda:cancelled)
    assert list(root.iterdir())==[]
