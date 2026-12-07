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
        assert state['settings']['musicgen_float_peak_revision'] == music.MUSICGEN_FLOAT_PEAK_REVISION
        legacy = json.loads(original)
        del legacy['settings']['musicgen_float_peak_revision']
        legacy['settings_sha256'] = settings_hash(legacy['settings'])
        state_path.write_text(json.dumps(legacy), encoding='utf-8')
        old_bytes = state_path.read_bytes()
        with pytest.raises(ValueError, match='another score'):
            music._render_music(target, **options)
        assert not target.exists() and len(calls) == 1
        assert digest(part) == original_digest and state_path.read_bytes() == old_bytes
        state_path.write_bytes(original)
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
    if engine == 'ace-step':
        assert state['settings']['acestep_float_peak_revision'] == music.ACESTEP_FLOAT_PEAK_REVISION
        legacy = json.loads(original)
        legacy['settings']['acestep_float_peak_revision'] = 1  # Former wav/PCM16 fallback could bypass guard.
        legacy['settings_sha256'] = settings_hash(legacy['settings'])
        state_path.write_text(json.dumps(legacy), encoding='utf-8')
        old_bytes = state_path.read_bytes()
        with pytest.raises(ValueError, match='another score'):
            music._render_music(target, **options)
        assert not target.exists() and len(calls) == 1
        assert digest(part) == original_digest and state_path.read_bytes() == old_bytes
        state_path.write_bytes(original)
    else:
        assert 'acestep_float_peak_revision' not in state['settings']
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


@pytest.mark.parametrize('engine', ['musicgen', 'ace-step'])
@pytest.mark.parametrize('case', ['valid', 'gap', 'wrong-parent', 'corrupt', 'description',
                                 'model', 'legacy', 'late-substitution', 'cancel'])
def test_res05_neural_resume_credit_verified_prefix(tmp_path, monkeypatch, engine, case):
    """Actual PCM and FFmpeg, synthetic neural worker; no model inference."""
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Local FFmpeg not installed')
    root = tmp_path / 'model'
    root.mkdir()
    for name in (['state_dict.bin', 'compression_state_dict.bin'] if engine == 'musicgen' else ['asset.bin']):
        (root / name).write_bytes(b'synthetic asset, not weights')
    manifest_path = root / 'manifest.json'
    payload = dict(schema_version=1, engine=engine, model_id='synthetic-prefix-fixture',
        revision='a'*40, license='CC-BY-NC-4.0' if engine == 'musicgen' else 'synthetic-only',
        license_accepted=True, trusted_weights=True, personal_noncommercial=True,
        files={f.name: digest(f) for f in root.iterdir()},
        settings={'chunk_seconds': 10, 'device': 'cpu', 'output_rights_notice': 'synthetic fixture only'})
    manifest_path.write_text(json.dumps(payload), encoding='utf-8')
    model = LocalModelManifest.load(manifest_path, engine=engine)
    monkeypatch.setattr(music, '_music_profile', lambda *_: None)
    calls = []

    def worker(path, *, frame_count, sample_rate, **kwargs):
        calls.append(frame_count)
        with wave.open(str(path), 'wb') as audio:
            audio.setparams((1, 2, sample_rate, 0, 'NONE', 'not compressed'))
            audio.writeframes(bytes([len(calls), 0]) * frame_count)

    monkeypatch.setattr(music, '_render_' + ('acestep' if engine == 'ace-step' else engine) + '_chunk', worker)
    seconds = 25 if engine == 'musicgen' else 10
    target = tmp_path / 'score.wav'
    options = dict(duration=seconds*2+1, engine=engine, manifest=model, seed=23, description='synthetic test')
    def stop(message):
        if message.startswith('Music chunk 2 '):
            raise InterruptedError('Stop after accepted second chunk')
    with pytest.raises(InterruptedError, match='accepted second chunk'):
        music.render_music(target, ffmpeg=binary, on_status=stop, **options)
    assert len(calls) == 2
    work = tmp_path / 'score.music-work'
    state_path = work / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    first, second = (work / f'part-{i:08d}.wav' for i in (0, 1))
    first_hash, second_hash = digest(first), digest(second)
    # Check numeric traversal rather than JSON ordering.
    state['chunks'] = dict(reversed(list(state['chunks'].items())))
    if case == 'gap':
        del state['chunks']['0']
    elif case == 'wrong-parent':
        state['chunks']['1']['parent_sha256'] = 'f' * 64
    elif case == 'corrupt':
        with second.open('r+b') as audio:
            audio.seek(-2, 2)
            audio.write(b'\x08\x00')
    elif case == 'legacy':
        # The ACE-Step peak-safety revision is required at manual admission,
        # not just after the locked renderer starts.
        key = ('acestep_float_peak_revision' if engine == 'ace-step'
               else 'musicgen_float_peak_revision')
        if engine == 'ace-step':
            state['settings'][key] = 1  # Reject old guarded-float-only identity too.
        else:
            del state['settings'][key]
        state['settings_sha256'] = settings_hash(state['settings'])
    state_path.write_text(json.dumps(state), encoding='utf-8')
    admission = dict(options)
    if case == 'description':
        admission['description'] = 'different description'
    elif case == 'model':
        payload['model_id'] = 'different-profile'
        manifest_path.write_text(json.dumps(payload), encoding='utf-8')
        admission['manifest'] = LocalModelManifest.load(manifest_path, engine=engine)
    elif case == 'cancel':
        admission['cancelled'] = lambda: True
    if case == 'cancel':
        with pytest.raises(InterruptedError):
            music.neural_resume_admission(target, **admission)
        assert not target.exists() and len(calls) == 2
        return
    credit, chunks = music.neural_resume_admission(target, **admission)
    expected = () if case in ('gap', 'description', 'model', 'legacy') else (
        ((0, first_hash),) if case in ('wrong-parent', 'corrupt') else
        ((0, first_hash), (1, second_hash)))
    assert chunks == expected and credit == len(expected)*seconds*48000*2
    assert len(calls) == 2 and not target.exists()
    if case == 'late-substitution':
        with first.open('r+b') as audio:
            audio.seek(-2, 2)
            audio.write(b'\x08\x00')
        with pytest.raises(ValueError, match='Credited music checkpoints changed'):
            music.render_music(target, ffmpeg=binary, resume_chunks=chunks, **options)
        assert not target.exists() and len(calls) == 2
    elif case == 'valid':
        from carr_library.operations import ResourceBroker, ResourceLimits, ResourceUnavailable
        from carr_library.operations.admission import generation_request
        # The full request cannot fit this policy; the exact credit can.
        full = generation_request(options['duration'], tmp_path, ResourceLimits(), music_device='cpu')
        limits = ResourceLimits(disk_bytes=full.disk_bytes-credit)
        broker = ResourceBroker.for_app(tmp_path, limits=limits)
        with pytest.raises(ResourceUnavailable, match='disk_bytes'):
            with broker.reserve(full, operation_id='res05-neural-full'):
                pytest.fail('Full request should not fit')
        request = generation_request(options['duration'], tmp_path, limits, music_device='cpu',
                                     resume_pcm_bytes=credit, resume_engine=engine)
        with broker.reserve(request, operation_id='res05-neural-resume') as lease:
            result = music.render_music(target, ffmpeg=binary, resume_chunks=chunks,
                                        cancelled=lease.cancelled, **options)
        assert result['provenance']['reused_chunks'] == 2 and len(calls) == 3
        assert digest(first) == first_hash and digest(second) == second_hash
        assert result['frames'] == options['duration']*48000
        assert broker.snapshot()['leases'] == []
