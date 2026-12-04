"""Synthetic harness tests; not neural inference or product renderer acceptance."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest
from neural_resume_qualification import RATE, canonical, plan, run_probe


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_pcm(path, frames, value=2000):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        audio.writeframes(value.to_bytes(2, 'little', signed=True) * frames)


@pytest.mark.parametrize('engine,mode,chunk,expected', [
    ('musicgen','short',30,[2]), ('musicgen','resume',30,[25,2]),
    ('ace-step','short',10,[2]), ('ace-step','resume',10,[10,2]),
    ('ace-step','resume',30,[30,2]),
])
def test_plan(engine, mode, chunk, expected):
    assert plan(engine, {'chunk_seconds':chunk}, mode, 30) == (sum(expected), [n*RATE for n in expected])


@pytest.mark.parametrize('engine,mode,chunk,budget', [
    ('procedural','short',30,30), ('ace-step','other',30,30),
    ('ace-step','resume',31,30), ('ace-step','resume',9,30),
    ('ace-step','resume',True,30), ('ace-step','resume',10,True),
    ('musicgen','resume',30,24),
])
def test_invalid_plan(engine,mode,chunk,budget):
    with pytest.raises(ValueError):
        plan(engine, {'chunk_seconds':chunk}, mode, budget)


@pytest.mark.parametrize('engine,mode,defect', [
    ('ace-step','short',None), ('ace-step','resume',None), ('musicgen','resume',None),
    ('musicgen','resume','parent'), ('ace-step','resume','rewrite'),
    ('ace-step','resume','publish_on_cancel'), ('ace-step','resume','no_cancel'),
    ('ace-step','resume','wrong_assembly'), ('ace-step','short','bad_receipt'), ('ace-step','short','bad_peak'),
    ('ace-step','short','bad_loudness'), ('ace-step','short','changed_measurement'),
    ('ace-step','short','existing'), ('ace-step','short','inside_model'),
    ('ace-step','short','wrong_model'), ('musicgen','resume','wrong_prompt'),
    ('ace-step','short','wrong_seed'), ('ace-step','short','bool_channels'),
    ('ace-step','short','changed_receipt'), ('ace-step','short','changed_output_identity'),
    ('ace-step','short','changed_state'), ('ace-step','short','model_changed'),
    ('ace-step','short','uppercase_lock'),
    ('ace-step','short','bad_state_hash'), ('ace-step','short','wrong_state_gain'),
    ('ace-step','short','wrong_state_model'), ('ace-step','short','wrong_state_schema'),
    ('ace-step','short','wrong_receipt_hash'), ('musicgen','resume','changed_state_settings'),
    ('ace-step','short','duplicate_state_key'), ('ace-step','short','duplicate_receipt_key'),
    ('ace-step','short','missing_parent'), ('ace-step','short','bad_chunk_record'),
    ('ace-step','short','missing_receipt_schema'), ('ace-step','short','bool_receipt_schema'),
    ('ace-step','short','nonfinite_state'), ('ace-step','short','linked_chunk'),
    ('ace-step','short','linked_output'), ('ace-step','short','linked_state'),
    ('ace-step','short','linked_receipt'),
    ('ace-step','short','silent_pcm'), ('ace-step','short','clipped_pcm'),
    ('ace-step','short','misreported_peak'), ('ace-step','short','float_geometry'),
    ('ace-step','short','numeric_clipped'), ('ace-step','short','negative_lra'),
    ('ace-step','resume','cancel_midi'), ('ace-step','resume','cancel_sfx'),
    ('musicgen','short','final_midi'), ('ace-step','short','final_sfx'),

])
def test_probe(tmp_path,engine,mode,defect):
    root = tmp_path / 'model'; root.mkdir()
    output = (root if defect=='inside_model' else tmp_path) / 'cue.wav'
    if defect == 'existing': output.write_bytes(b'preserve')
    if defect == 'uppercase_lock':
        output = output.with_suffix('.WAV')
        output.with_name(output.stem + '.wav.music.lock').touch()
    work=output.with_name(output.stem+'.music-work')
    receipt=output.with_suffix('.music.json')
    verify_calls=[]; render_calls=[]
    model_id = {'engine':engine,'model_id':'fixture','revision':'r1','license':'fixture','manifest_sha256':'a'*64}
    def verify(**kw):
        verify_calls.append(kw)
        if defect == 'model_changed' and len(verify_calls)==2:
            model_id['manifest_sha256']='b'*64
    manifest=SimpleNamespace(root=root,settings={'chunk_seconds':10,'device':'cpu'},
                             verify=verify, cache_identity=lambda:dict(model_id))
    def render(target, *, cancelled=lambda:False, on_status=lambda _:None, **settings):
        render_calls.append(settings)
        pcm_value = 0 if defect == 'silent_pcm' else 32767 if defect == 'clipped_pcm' else 2000
        duration, frames = plan(engine, manifest.settings, mode,30)
        assert settings['duration']==duration and settings['sample_rate']==RATE
        work.mkdir(exist_ok=True)
        state_path=work/'state.json'
        requested = {k: settings[k] for k in ('engine','sample_rate','mood','tempo','seed','gain','description')}
        # Production _settings delegates to _number, returning a float tempo.
        requested.update(frames=sum(frames), model=manifest.cache_identity(), version='fixture',
                         tempo=float(settings['tempo']))
        if defect == 'wrong_state_gain': requested['gain'] = .9
        if defect == 'wrong_state_model': requested['model']['manifest_sha256'] = 'b'*64
        state=json.loads(state_path.read_text()) if state_path.exists() else {
            'schema_version': True if defect=='wrong_state_schema' else 1,
            'settings':requested, 'settings_sha256':hashlib.sha256(canonical(requested).encode()).hexdigest(),
            'chunks':{}}
        if defect=='bad_state_hash': state['settings_sha256']='0'*64
        if state['chunks'] and defect=='changed_state_settings':
            state['settings']['version']='other runtime'
            state['settings_sha256']=hashlib.sha256(canonical(state['settings']).encode()).hexdigest()
        reused=len(state['chunks'])
        if reused and defect=='rewrite':
            write_pcm(work/'part-00000000.wav',frames[0],value=3000)
            state['chunks']['0']['sha256']=digest(work/'part-00000000.wav')
        for n,count in enumerate(frames):
            if str(n) in state['chunks']: continue
            path=work/f'part-{n:08d}.wav'; write_pcm(path,count,value=pcm_value)
            parent=state['chunks'][str(n-1)]['sha256'] if n and engine=='musicgen' and defect!='parent' else None
            state['chunks'][str(n)]={'frames':count,'sha256':digest(path),'parent_sha256':parent}
            state_path.write_text(json.dumps(state) if defect!='duplicate_state_key' else '{"chunks":{},'+json.dumps(state)[1:])
            on_status('verified')
            if cancelled() and defect!='no_cancel':
                if defect=='publish_on_cancel': write_pcm(output, sum(frames))
                if defect=='cancel_midi': output.with_suffix('.mid').touch()
                if defect=='cancel_sfx': output.with_suffix('.sfx.json').touch()
                raise InterruptedError()
        if defect == 'missing_parent':
            del state['chunks']['0']['parent_sha256']
        if defect == 'bad_chunk_record':
            state['chunks']['0'] = []
        if defect == 'nonfinite_state':
            state['unexpected'] = float('nan')
        if defect in ('missing_parent', 'bad_chunk_record', 'nonfinite_state'):
            state_path.write_text(json.dumps(state))
        write_pcm(output,sum(frames),value=3000 if defect=='wrong_assembly' else pcm_value)
        if defect=='final_midi': output.with_suffix('.mid').touch()
        if defect=='final_sfx': output.with_suffix('.sfx.json').touch()
        provenance=dict(schema_version=1,engine=engine,frames=sum(frames),sample_rate=RATE,channels=1,chunks=len(frames),
                        reused_chunks=reused,sha256=digest(output),model=manifest.cache_identity(),
                        mood=settings['mood'],tempo=float(settings['tempo']),seed=settings['seed'],
                        description=settings['description'])
        provenance['settings_sha256']=state['settings_sha256'] if defect!='wrong_receipt_hash' else '0'*64
        if defect=='wrong_model': provenance['model']['manifest_sha256']='b'*64
        if defect=='wrong_prompt': provenance['description']='another prompt'
        if defect=='wrong_seed': provenance['seed']=108
        if defect=='bool_channels': provenance['channels']=True
        if defect == 'missing_receipt_schema': del provenance['schema_version']
        if defect == 'bool_receipt_schema': provenance['schema_version'] = True
        receipt.write_text(json.dumps(provenance) if defect!='duplicate_receipt_key' else '{"seed":999,'+json.dumps(provenance)[1:])
        if defect in ('linked_chunk', 'linked_output', 'linked_state', 'linked_receipt'):
            source = {'linked_chunk': work/'part-00000000.wav', 'linked_output': output,
                      'linked_state': state_path, 'linked_receipt': receipt}[defect]
            try:
                (tmp_path/'foreign-evidence').hardlink_to(source)
            except OSError as exc:
                pytest.skip(f'Hardlinks unavailable: {exc}')
        if defect=='bad_receipt': provenance['chunks']+=1
        return dict(path=output,manifest=receipt,midi=None,provenance=provenance)
    def peak(_):
        return dict(frames=plan(engine,manifest.settings,mode,30)[0]*RATE,sample_rate=RATE,
                    channels=1.0 if defect=='float_geometry' else 1,
                    peak=0 if defect=='bad_peak' else .1 if defect=='misreported_peak' else 2000/32768,
                    clipped=0 if defect=='numeric_clipped' else False)
    def loudness(path,**_):
        if defect=='changed_measurement': path.write_bytes(b'changed')
        if defect=='changed_receipt': receipt.write_text('{}')
        if defect=='changed_output_identity':
            replacement=path.with_suffix('.replacement'); replacement.write_bytes(path.read_bytes()); replacement.replace(path)
        if defect=='changed_state':
            state_path=work/'state.json'; state=json.loads(state_path.read_text()); state['unexpected']=True
            state_path.write_text(json.dumps(state))
        return dict(integrated_lufs=-20,true_peak_dbfs=1 if defect=='bad_loudness' else -10,loudness_range_lu=-1 if defect=='negative_lra' else 0)
    def run():
        return run_probe(engine=engine,manifest=manifest,mode=mode,max_chunk_seconds=30,
                         output=output,ffmpeg='synthetic',render=render,digest=digest,
                         measure_peak=peak,measure_loudness=loudness)
    if defect:
        with pytest.raises(ValueError): run()
        if defect in ('existing','inside_model'): assert not render_calls
        if defect=='existing': assert output.read_bytes()==b'preserve'
    else:
        result=run()
        assert result['status']=='PASS' and result['reused_chunks']==int(mode=='resume')
        assert result['full_duration_neural_composition']=='NOT_RUN'
        assert result['os_network_isolation']=='NOT_ASSERTED'
        assert len(render_calls)==(2 if mode=='resume' else 1)
        assert len(verify_calls)==2
