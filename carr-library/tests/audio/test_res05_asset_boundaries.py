"""Synthetic workers, actual WAV/FFmpeg and reviewed fixture bytes; no model inference."""
import hashlib
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import music
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def ffmpeg():
    binary = shutil.which('ffmpeg')
    if binary is None:
        pytest.skip('A local FFmpeg installation is required for these WAV tests.')
    return Path(binary).resolve()


@pytest.fixture(params=['fluidsynth', 'ace-step', 'musicgen'])
def setup_model(tmp_path, monkeypatch, request, ffmpeg):
    engine = request.param
    folder = tmp_path / 'модель'
    folder.mkdir()
    name = 'state_dict.bin' if engine == 'musicgen' else 'asset.bin'
    asset = folder / name
    asset.write_bytes(b'original asset')
    if engine == 'musicgen':
        (folder / 'compression_state_dict.bin').write_bytes(b'compression fixture')
    files = {f.name: sha(f) for f in folder.iterdir()}
    path = folder / 'manifest.json'
    path.write_text(json.dumps(dict(schema_version=1, engine=engine,
        model_id='synthetic-boundary-fixture', revision='a'*40,
        license='CC-BY-NC-4.0' if engine == 'musicgen' else 'synthetic-only',
        license_accepted=True, trusted_weights=True, personal_noncommercial=True,
        files=files, settings={'chunk_seconds':10, 'output_rights_notice':'synthetic fixture only'})), encoding='utf-8')
    model = LocalModelManifest.load(path, engine=engine)
    # Profile-specific runtime admission is covered separately. Here the actual
    # manifest verifier sees real fixture files; the worker creates synthetic PCM.
    monkeypatch.setattr(music, '_music_profile', lambda *args: None)
    calls = []
    hooks = []

    def render(output, *, frame_count, sample_rate, **kwargs):
        calls.append(frame_count)
        pcm = int(len(calls)).to_bytes(2, 'little', signed=True)
        with wave.open(str(output), 'wb') as out:
            out.setparams((1, 2, sample_rate, 0, 'NONE', 'not compressed'))
            out.writeframes(pcm * frame_count)
        if hooks:
            hooks.pop(0)()

    for fn in ('_render_fluidsynth_chunk','_render_acestep_chunk','_render_musicgen_chunk'):
        monkeypatch.setattr(music, fn, render)
    target = tmp_path / 'результат.wav'
    options = dict(duration={'fluidsynth':9,'ace-step':11,'musicgen':26}[engine],
                   sample_rate=8000, tempo=120, engine=engine, ffmpeg=ffmpeg, manifest=model)
    work = target.with_name(target.stem+'.music-work')
    return SimpleNamespace(model=model, asset=asset, path=path, calls=calls, hooks=hooks,
                           target=target, options=options, work=work)


def chunks(s):
    return json.loads((s.work/'state.json').read_text(encoding='utf-8'))['chunks']


def no_publication(s):
    assert not s.target.exists()
    assert not s.target.with_suffix('.music.json').exists()
    assert not s.target.with_suffix('.mid').exists()


def replace_same_size(path):
    before = path.stat()
    path.write_bytes(b'changed asset!')
    assert path.stat().st_size == before.st_size
    os.utime(path, ns=(before.st_atime_ns,before.st_mtime_ns))


def test_changed_asset_before_dispatch(setup_model, monkeypatch):
    s=setup_model
    original=music._run
    def run(command, **kwargs):
        result=original(command, **kwargs)
        if '-version' in command:
            replace_same_size(s.asset)
        return result
    monkeypatch.setattr(music,'_run',run)
    with pytest.raises(ModelManifestError, match='Checksum'):
        music._render_music(s.target, **s.options)
    assert not s.calls and not chunks(s)
    no_publication(s)


def test_changed_asset_during_worker_never_receipted(setup_model):
    s=setup_model
    s.hooks.append(lambda: replace_same_size(s.asset))
    with pytest.raises(ModelManifestError, match='Checksum'):
        music._render_music(s.target, **s.options)
    assert len(s.calls)==1 and not chunks(s)
    assert not list(s.work.glob('part-*.wav'))
    no_publication(s)


def test_changed_asset_between_chunks_then_resume(setup_model):
    s=setup_model
    def status(message):
        if message.startswith('Music chunk 1 '):
            replace_same_size(s.asset)
    with pytest.raises(ModelManifestError, match='Checksum'):
        music._render_music(s.target, **s.options, on_status=status)
    assert len(s.calls)==1 and set(chunks(s))=={'0'}
    part=s.work/'part-00000000.wav'; digest=sha(part)
    assert digest==chunks(s)['0']['sha256']
    no_publication(s)
    s.asset.write_bytes(b'original asset')
    s.calls.clear()
    result=music._render_music(s.target, **s.options)
    assert len(s.calls)==1 and result['provenance']['reused_chunks']==1
    assert sha(part)==digest
    assert result['provenance']['sha256']==sha(s.target)
    if s.options['engine']=='musicgen':
        assert chunks(s)['1']['parent_sha256']==digest


def test_changed_inventory_after_last_cached_chunk(setup_model):
    s=setup_model
    def stop(message):
        if message.startswith('Music chunk 2 '):
            raise InterruptedError('Stop after accepted chunks')
    with pytest.raises(InterruptedError):
        music._render_music(s.target, **s.options, on_status=stop)
    original=chunks(s); assert set(original)=={'0','1'}
    s.calls.clear()
    extra=s.asset.parent/'unreviewed.bin'
    def status(message):
        if message.startswith('Music chunk 2 '):
            extra.write_bytes(b'unreviewed')
    with pytest.raises(ModelManifestError, match='missing from|inventory'):
        music._render_music(s.target, **s.options,on_status=status)
    assert not s.calls and chunks(s)==original
    no_publication(s)
    extra.unlink()
    result=music._render_music(s.target, **s.options)
    assert not s.calls and result['provenance']['reused_chunks']==2
    assert chunks(s)==original


def test_changed_manifest_during_worker(setup_model):
    s=setup_model
    s.hooks.append(lambda: s.path.write_bytes(s.path.read_bytes()+b' '))
    with pytest.raises(ModelManifestError, match='manifest changed'):
        music._render_music(s.target, **s.options)
    assert len(s.calls)==1 and not chunks(s)
    no_publication(s)


def test_cancelled_at_post_worker_asset_review(setup_model, monkeypatch):
    s=setup_model; count=0; cancelled=False
    actual=LocalModelManifest.verify
    def verify(self, **kwargs):
        nonlocal count,cancelled
        count+=1
        if count==3:
            cancelled=True
        return actual(self, **kwargs)
    monkeypatch.setattr(LocalModelManifest,'verify',verify)
    with pytest.raises(InterruptedError):
        music._render_music(s.target, **s.options, cancelled=lambda:cancelled)
    assert len(s.calls)==1 and not chunks(s)
    no_publication(s)


@pytest.fixture
def simple_pcm(monkeypatch):
    calls=[]
    def render(path, *, frame_count, sample_rate, **kwargs):
        calls.append(frame_count)
        with wave.open(str(path),'wb') as out:
            out.setparams((1,2,sample_rate,0,'NONE','not compressed'))
            out.writeframes(b'\x11\x00'*frame_count)
    monkeypatch.setattr(music,'_render_procedural_chunk',render)
    return calls


def test_minimum_wav_header_budget_precedes_generation(tmp_path, ffmpeg, simple_pcm):
    target=tmp_path/'budget.wav'
    with pytest.raises(ValueError,match='disk budget'):
        music._render_music(target,duration=1,sample_rate=8000,ffmpeg=ffmpeg,max_output_bytes=16043)
    assert not simple_pcm and not (tmp_path/'budget.music-work').exists()
    assert not target.exists()


def test_final_wav_size_includes_actual_header(tmp_path, ffmpeg, simple_pcm):
    target=tmp_path/'budget.wav'
    with pytest.raises(ValueError,match='disk budget'):
        music._render_music(target,duration=1,sample_rate=8000,ffmpeg=ffmpeg,max_output_bytes=16044)
    assert simple_pcm==[8000]
    assert not target.exists() and not target.with_suffix('.mid').exists() and not target.with_suffix('.music.json').exists()
    # The larger explicit budget may reuse the accepted PCM rather than rerender.
    result=music._render_music(target,duration=1,sample_rate=8000,ffmpeg=ffmpeg,max_output_bytes=17000)
    assert result['provenance']['reused_chunks']==1 and simple_pcm==[8000]
    assert 16044 < target.stat().st_size <= 17000


def test_disk_admission_does_not_create_checkpoint(tmp_path, ffmpeg, simple_pcm, monkeypatch):
    target=tmp_path/'disk.wav'
    monkeypatch.setattr(music.shutil,'disk_usage',lambda _:SimpleNamespace(free=0))
    with pytest.raises(OSError,match='Insufficient free disk'):
        music._render_music(target,duration=1,sample_rate=8000,ffmpeg=ffmpeg)
    assert not simple_pcm and not target.exists() and not (tmp_path/'disk.music-work').exists()


@pytest.mark.parametrize('stage', ['first-chunk', 'second-chunk', 'final-wave', 'resumed-wave'])
@pytest.mark.parametrize('fault', ['asset', 'manifest', 'inventory'])
def test_model_identity_during_durable_publication(setup_model, monkeypatch, stage, fault):
    s = setup_model
    asset_bytes, manifest_bytes = s.asset.read_bytes(), s.path.read_bytes()
    extra = s.asset.parent / 'unreviewed-during-flush.bin'
    prior = {}
    prior_wave = None
    if stage == 'resumed-wave':
        music.render_music(s.target, **s.options)
        prior_wave = s.target.read_bytes()
        for path in (s.target.with_suffix('.mid'), s.target.with_suffix('.music.json')):
            if path.exists():
                prior[path] = (path.read_bytes(), path.stat().st_ino)
        s.target.unlink()
    stages = {'first-chunk': 'part-00000000.partial.wav',
              'second-chunk': 'part-00000001.partial.wav',
              'final-wave': 'assembled.partial.wav', 'resumed-wave': 'assembled.partial.wav'}
    watched = s.work / stages[stage]
    accepted = 0 if stage == 'first-chunk' else 1 if stage == 'second-chunk' else 2
    actual_fsync = os.fsync
    fired = []

    def fsync(fd):
        result = actual_fsync(fd)
        if not fired and watched.is_file() and os.path.samestat(os.fstat(fd), watched.stat()):
            fired.append(True)
            if fault == 'asset':
                replace_same_size(s.asset)
            elif fault == 'manifest':
                s.path.write_bytes(manifest_bytes + b' ')
            else:
                extra.write_bytes(b'not in reviewed inventory')
        return result

    with monkeypatch.context() as patch:
        patch.setattr(os, 'fsync', fsync)
        with pytest.raises(ModelManifestError, match='Checksum|manifest changed|missing from|inventory'):
            music.render_music(s.target, **s.options)
    assert fired and not s.target.exists()
    assert set(chunks(s)) == {str(i) for i in range(accepted)}
    saved = {path.name: sha(path) for path in s.work.glob('part-*.wav')}
    assert len(saved) == accepted
    for path in (s.target.with_suffix('.mid'), s.target.with_suffix('.music.json')):
        if path in prior:
            assert (path.read_bytes(), path.stat().st_ino) == prior[path]
        else:
            assert not path.exists()
    s.asset.write_bytes(asset_bytes)
    s.path.write_bytes(manifest_bytes)
    extra.unlink(missing_ok=True)
    resumed = music.render_music(s.target, **s.options)
    assert resumed['provenance']['reused_chunks'] == accepted
    assert resumed['provenance']['sha256'] == sha(s.target)
    assert all(sha(s.work / name) == digest for name, digest in saved.items())
    if prior_wave is not None:
        assert s.target.read_bytes() == prior_wave
        assert all((path.read_bytes(), path.stat().st_ino) == identity for path, identity in prior.items())
