"""Synthetic workers, real manifest and PCM: old receipts cannot become new proof."""
import hashlib
import json
from pathlib import Path
import shutil
import wave
import pytest
from carr_library.audio import music
from carr_library.audio.model_manifest import LocalModelManifest


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def settings_hash(settings):
    return hashlib.sha256(json.dumps(settings,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()


@pytest.mark.parametrize('engine,old_revision,device', [
    ('musicgen',None,'cpu'),('musicgen',1,'cpu'),('musicgen',2,'cpu'),('ace-step',None,'cpu'),
    ('ace-step',0,'cpu'),('ace-step',None,'cuda'),('ace-step',0,'cuda'),
    ('fluidsynth',None,'cpu'),('procedural',None,'cpu')])
def test_receipt_revision_and_continuation(tmp_path, monkeypatch,engine,old_revision,device):
    binary=shutil.which('ffmpeg')
    if not binary: pytest.skip('local FFmpeg not installed')
    model=None
    if engine!='procedural':
        folder=tmp_path/'model';folder.mkdir()
        for name in (['state_dict.bin','compression_state_dict.bin'] if engine=='musicgen' else ['asset.bin']):
            (folder/name).write_bytes(b'synthetic asset, not model weights')
        manifest=folder/'manifest.json'
        manifest.write_text(json.dumps(dict(schema_version=1,engine=engine,model_id='synthetic-revision-fixture',revision='a'*40,license='CC-BY-NC-4.0' if engine=='musicgen' else 'synthetic-only',license_accepted=True,trusted_weights=True,personal_noncommercial=True,files={f.name:digest(f) for f in folder.iterdir()},settings={'chunk_seconds':10,'device':device,'output_rights_notice':'synthetic fixture only'})),encoding='utf-8')
        model=LocalModelManifest.load(manifest,engine=engine)
    monkeypatch.setattr(music,'_music_profile',lambda *_:None)
    calls=[]
    def worker(path,*,frame_count,sample_rate,previous=None,**kwargs):
        calls.append((frame_count,Path(previous) if previous is not None else None,kwargs.get('previous_sha256')))
        with wave.open(str(path),'wb') as f:
            f.setparams((1,2,sample_rate,0,'NONE','not compressed'));f.writeframes(b'\x11\x00'*frame_count)
    monkeypatch.setattr(music,'_render_'+{'ace-step':'acestep'}.get(engine,engine)+'_chunk',worker)
    target=tmp_path/'score.wav'
    options=dict(duration={'musicgen':26,'ace-step':11,'fluidsynth':9,'procedural':9}[engine],sample_rate=8000,tempo=120,seed=23,engine=engine,ffmpeg=binary,manifest=model)
    def stop(message):
        if message.startswith('Music chunk 1 '): raise InterruptedError('Stop after accepted first chunk')
    with pytest.raises(InterruptedError):music._render_music(target,on_status=stop,**options)
    work=tmp_path/'score.music-work';state_path=work/'state.json';part=work/'part-00000000.wav'
    original=state_path.read_bytes();state=json.loads(original);original_digest=digest(part)
    assert state['settings_sha256']==settings_hash(state['settings'])
    assert state['chunks']['0']['sha256']==original_digest
    assert len(calls)==1 and calls[0][1] is None
    if engine in ('musicgen', 'ace-step'):
        assert state['settings']['neural_cache_environment_revision'] == 1
        legacy = json.loads(original)
        del legacy['settings']['neural_cache_environment_revision']
        legacy['settings_sha256'] = settings_hash(legacy['settings'])
        state_path.write_text(json.dumps(legacy), encoding='utf-8')
        old_bytes = state_path.read_bytes()
        with pytest.raises(ValueError, match='another score'):
            music._render_music(target, **options)
        assert not target.exists() and len(calls) == 1
        assert digest(part) == original_digest and state_path.read_bytes() == old_bytes
        state_path.write_bytes(original)
    else:
        assert 'neural_cache_environment_revision' not in state['settings']
    if engine=='musicgen':
        assert state['settings']['musicgen_context_revision']==1
        legacy=json.loads(original)
        del legacy['settings']['musicgen_context_revision']
        legacy['settings_sha256']=settings_hash(legacy['settings'])
        state_path.write_text(json.dumps(legacy),encoding='utf-8')
        old_bytes=state_path.read_bytes()
        with pytest.raises(ValueError,match='another score'):music._render_music(target,**options)
        assert not target.exists() and len(calls)==1 and digest(part)==original_digest and state_path.read_bytes()==old_bytes
        state_path.write_bytes(original)
    else:
        assert 'musicgen_context_revision' not in state['settings']
    if engine=='ace-step' and device=='cuda':
        assert state['settings']['acestep_device_revision']==1
        legacy=json.loads(original)
        del legacy['settings']['acestep_device_revision']
        legacy['settings_sha256']=settings_hash(legacy['settings'])
        state_path.write_text(json.dumps(legacy),encoding='utf-8')
        old_bytes=state_path.read_bytes()
        with pytest.raises(ValueError,match='another score'):music._render_music(target,**options)
        assert not target.exists() and len(calls)==1 and digest(part)==original_digest and state_path.read_bytes()==old_bytes
        state_path.write_bytes(original)
    else:
        assert 'acestep_device_revision' not in state['settings']
    if engine in ('musicgen','ace-step'):
        key,revision,other = ('musicgen_receipt_revision',3,'acestep_receipt_revision') if engine=='musicgen' else ('acestep_receipt_revision',1,'musicgen_receipt_revision')
        assert state['settings'][key]==revision
        assert other not in state['settings']
        if old_revision is None:del state['settings'][key]
        else:state['settings'][key]=old_revision
        state['settings_sha256']=settings_hash(state['settings'])
        state_path.write_text(json.dumps(state),encoding='utf-8');old_bytes=state_path.read_bytes()
        with pytest.raises(ValueError,match='another score'):music._render_music(target,**options)
        assert not target.exists() and len(calls)==1 and digest(part)==original_digest and state_path.read_bytes()==old_bytes
        state_path.write_bytes(original)
    else:
        assert 'musicgen_receipt_revision' not in state['settings']
        assert 'acestep_receipt_revision' not in state['settings']
    result=music._render_music(target,**options)
    assert len(calls)==2 and result['provenance']['reused_chunks']==1
    assert digest(part)==original_digest
    assert digest(target)==result['provenance']['sha256']
    final_state=json.loads(state_path.read_bytes())
    if engine=='musicgen':
        assert calls[1][1]==part and calls[1][2]==original_digest and final_state['chunks']['1']['parent_sha256']==original_digest
    else:
        assert calls[1][1] is None and final_state['chunks']['1']['parent_sha256'] is None
