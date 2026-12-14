"""Stop before consuming more local production resources; no voice model needed."""
from contextlib import contextmanager
from types import SimpleNamespace
import hashlib
import wave
import pytest
from carr_library.audio import production as p
from carr_library import operations
from carr_library.operations import admission

@pytest.mark.parametrize('phase', ['validation', 'source', 'root', 'lock', 'manifest', 'asset-dir', 'regular', 'measure-first', 'measure-last', 'request', 'status', 'lease', 'remeasure-dir', 'remeasure-first', 'remeasure-last', 'standalone-lock', 'lease-callback', 'recheck-model'])
def test_stop_at_boundary(tmp_path, monkeypatch, phase):
    exercise(tmp_path, monkeypatch, phase)

@pytest.mark.parametrize('phase', ['normal', 'standalone', 'changed-duration', 'changed-model', 'broker-cancel'])
def test_existing_contracts(tmp_path, monkeypatch, phase):
    exercise(tmp_path, monkeypatch, phase)


def exercise(root, monkeypatch, phase):
    assets = root / 'assets'; assets.mkdir()
    count = 24
    script = ['[role A voice="local:a"]', '[role B voice="local:b"]']
    for i in range(count):
        name = f'take-{i:02}.wav'
        with wave.open(str(assets/name), 'wb') as w:
            w.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            w.writeframes(b'\x00\x00' * (80+i))
        script.extend([f'# Chapter {i+1}', '[music engine=musicgen model_manifest=musicgen/manifest.json]', f'[take {name}]', 'A: Приві́т?', 'B: Yes!'])
    plan = p.parse_script('\n'.join(script))
    assert len(plan.scenes)==count
    digest = lambda: {x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in assets.iterdir()}
    original = digest()
    calls=[]; stopped=False; measures=0; reserved=False; model_count=0
    def hit(name):
        nonlocal stopped
        calls.append(name)
        if (phase==name or phase=='standalone-lock' and name=='lock'
                or phase=='recheck-model' and name=='manifest' and model_count>1):
            stopped=True
    def cancelled(): return stopped
    original_validation = p._validate_chaptered_export
    def validate(plan):
        original_validation(plan)
        hit('validation')
    def checked_directory(path, *, create=False):
        if path==assets: hit('remeasure-dir' if reserved else 'asset-dir')
        else: hit('root')
        return path
    def regular_file(path):
        hit('regular'); return path.stat()
    def wav_info(path):
        nonlocal measures
        measures+=1
        with wave.open(str(path),'rb') as w:
            seconds=w.getnframes()/w.getframerate()
        hit(('remeasure' if reserved else 'measure') + ('-first' if measures in (1,count+1) else '-last' if measures in (count,count*2) else '-middle'))
        if phase=='changed-duration' and reserved: seconds+=1
        return SimpleNamespace(seconds=seconds)
    @contextmanager
    def lock(path):
        hit('lock')
        try: yield
        finally: calls.append('unlock')
    def manifest(*args, **kwargs):
        nonlocal model_count
        model_count+=1; hit('manifest')
        return SimpleNamespace(engine='musicgen', manifest_sha256='different' if phase=='changed-model' and model_count>1 else 'same', settings={'device':'cpu'})
    def request(*args, **kwargs):
        hit('request'); assert len(kwargs['sound_seconds'])==count; return object()
    class Broker:
        limits=SimpleNamespace(production_seconds=0)
        @contextmanager
        def reserve(self,*args,**kwargs):
            nonlocal reserved
            reserved=True; hit('lease')
            if phase=='broker-cancel': raise operations.ResourceCancelled('stop')
            try: yield SimpleNamespace(cancelled=lambda: stopped or phase=='lease-callback')
            finally: calls.append('release')
    def render(*args, **kwargs):
        hit('render')
        if phase in ('changed-model', 'recheck-model'): kwargs['music_manifest_resolver']('musicgen/manifest.json','musicgen',cancelled=cancelled)
        return 'rendered'
    for name,obj in [('_validate_chaptered_export',validate),('checked_directory',checked_directory),('regular_file',regular_file),('project_lock',lock),('_production_music_manifest',manifest),('_render_locked',render)]: monkeypatch.setattr(p,name,obj)
    monkeypatch.setattr(p.audio,'wav_info',wav_info)
    monkeypatch.setattr(operations,'ResourceBroker',Broker)
    monkeypatch.setattr(admission,'production_request',request)
    kwargs=dict(engine=SimpleNamespace(synthesize=lambda:None),ffmpeg=None,cancelled=cancelled,on_status=lambda _:hit('status'),source_guard=lambda:hit('source'),broker=None if phase.startswith('standalone') else Broker())
    if phase in ('normal','standalone'):
        assert p.render_project(plan,root,**kwargs)=='rendered'
        assert measures==(count*2 if phase=='normal' else 0)
    elif phase in ('changed-duration','changed-model'):
        with pytest.raises(operations.ResourceConflict): p.render_project(plan,root,**kwargs)
    elif phase=='broker-cancel':
        with pytest.raises(InterruptedError): p.render_project(plan,root,**kwargs)
    else:
        with pytest.raises(p.RenderCancelled): p.render_project(plan,root,**kwargs)
        trigger={'standalone-lock':'lock', 'lease-callback':'lease', 'recheck-model':'manifest'}.get(phase, phase)
        assert trigger in calls
        boundary = len(calls)-1-calls[::-1].index(trigger)
        assert set(calls[boundary+1:]) <= {'release','unlock'}, calls
        if phase != 'recheck-model':
            assert 'render' not in calls
    assert digest()==original
    if 'lease' in calls and phase!='broker-cancel': assert 'release' in calls
    if 'lock' in calls: assert 'unlock' in calls
