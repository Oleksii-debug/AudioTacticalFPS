"""Actual installed FluidSynth audio; ACE-Step transport doubles are not inference."""
from array import array
import ctypes
import hashlib
import json
from pathlib import Path
import shutil
import sys
import wave

import pytest

from carr_library.audio import music
from carr_library.audio.engines import EngineUnavailable, _run
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


@pytest.fixture
def ffmpeg():
    from carr_library.audio.runtime import resolve_ffmpeg
    executable = resolve_ffmpeg()
    if executable is None:
        pytest.skip('Actual music adapter conversion requires installed FFmpeg.')
    return executable


def profile(folder, engine, assets, settings, *, license='synthetic-fixture', **flags):
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in assets.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    files = {name: hashlib.sha256(value).hexdigest() for name, value in assets.items()}
    data = dict(schema_version=1, engine=engine, model_id='explicit-local-test-fixture',
                revision='a' * 40, license=license, license_accepted=True, files=files,
                settings=settings, **flags)
    path = folder / 'manifest.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    return path


@pytest.fixture
def actual_fluid_profile(tmp_path):
    library = Path('/usr/lib/x86_64-linux-gnu/libfluidsynth.so.3.3.4')
    soundfont = Path('/usr/share/sounds/sf2/TimGM6mb.sf2')
    if not library.is_file() or not soundfont.is_file():
        pytest.skip('Actual installed FluidSynth 2.4.4 / reviewed TimGM6mb fixture is unavailable.')
    font_bytes = soundfont.read_bytes()
    assert hashlib.sha256(font_bytes).hexdigest() == 'c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854'
    settings = dict(api_source_revision=music.FLUIDSYNTH_API_SOURCE, backend='library',
                    library='libfluidsynth.so', soundfont='instrument.sf2', runtime_version='2.4.4',
                    runtime_license='LGPL-2.1-or-later', timeout_seconds=60,
                    output_rights_notice='TimGM6mb GPL-2.0-only. Private local fixture; asset is not published.')
    return profile(tmp_path / 'fluid-profile', 'fluidsynth',
        {'libfluidsynth.so': library.read_bytes(), 'instrument.sf2': font_bytes,
         'soundfont-license.txt': Path('/usr/share/doc/timgm6mb-soundfont/copyright').read_bytes()},
        settings, license='GPL-2.0-only')


def test_actual_fluidsynth_renders_original_midi_and_resumes(tmp_path, actual_fluid_profile, ffmpeg):
    target = tmp_path / 'instruments.wav'
    settings = dict(duration=16.125, sample_rate=8000, tempo=120, seed=73, engine='fluidsynth',
                    manifest=actual_fluid_profile, ffmpeg=ffmpeg)
    def interrupt(message):
        raise InterruptedError('Stop after a verified real instrumental chunk.')
    with pytest.raises(InterruptedError):
        music.render_music(target, **settings, on_status=interrupt)
    chunk = tmp_path / 'instruments.music-work/part-00000000.wav'
    first = chunk.read_bytes()
    assert not target.exists()
    result = music.render_music(target, **settings)
    assert result['frames'] == 129000 and result['provenance']['reused_chunks'] == 1
    assert result['provenance']['chunks'] == 3 and chunk.read_bytes() == first
    with wave.open(str(target), 'rb') as source:
        assert source.getnframes() == 129000 and source.getframerate() == 8000
        samples = array('h', source.readframes(129000))
        if sys.byteorder != 'little':
            samples.byteswap()
        assert 50 < max(abs(value) for value in samples) < 32767
        assert any(samples[8 * 8000:9 * 8000])
    assert 'SoundFont' in result['provenance']['kind']
    assert result['provenance']['rights'] == 'GPL-2.0-only'
    assert result['provenance']['listening_acceptance'] == 'NOT_RUN'
    sine = music.render_music(tmp_path / 'basic.wav', **{**settings, 'engine':'procedural', 'manifest':None})
    assert result['midi'].read_bytes() == sine['midi'].read_bytes()
    assert target.read_bytes() != sine['path'].read_bytes()


def test_actual_production_scene_selects_fluidsynth_and_rechecks_cached_assets(tmp_path, actual_fluid_profile, ffmpeg):
    from carr_library.audio.production import parse_script, render_project
    from carr_library.audio.ffmpeg import wav_info
    project = tmp_path / 'project'
    (project / 'models').mkdir(parents=True)
    shutil.copytree(actual_fluid_profile.parent, project / 'models/fluid')
    plan = parse_script('[output sample_rate=8000 stems=false]\n'
        '[music engine=fluidsynth model_manifest=fluid/manifest.json gain=0.2]\n[pause 1.25]')
    class NoSpeech:
        def cache_identity(self, voice): return {'fixture': 'no-speech'}
        def synthesize(self, *args, **kwargs): pytest.fail('This instrumental scene contains no speech.')
    result = render_project(plan, project, engine=NoSpeech(), ffmpeg=ffmpeg)
    assert result['status'] == 'complete' and wav_info(result['output']).frames == 10000
    font = project / 'models/fluid/instrument.sf2'
    with font.open('r+b') as stream:
        stream.write(b'changed')
    with pytest.raises(ModelManifestError, match='Checksum'):
        render_project(plan, project, engine=NoSpeech(), ffmpeg=ffmpeg)


def test_soundfont_profile_requires_review_before_starting_worker(tmp_path, ffmpeg, monkeypatch):
    path = profile(tmp_path/'assets', 'fluidsynth', {'font.sf2':b'fixture'},
                   {'api_source_revision':music.FLUIDSYNTH_API_SOURCE})
    monkeypatch.setattr(music, '_run', lambda *a, **k: pytest.fail('Invalid profile must fail before execution.'))
    with pytest.raises(ModelManifestError, match='runtime license'):
        music.render_music(tmp_path/'result.wav', duration=1, engine='fluidsynth', manifest=path, ffmpeg=ffmpeg)


def test_ace_step_requires_trusted_code_and_exact_reviewed_entrypoints(tmp_path, ffmpeg, monkeypatch):
    path = profile(tmp_path/'assets', 'ace-step', {'python':b'fixture'},
                   {'source_revision':music.ACESTEP_SOURCE})
    with pytest.raises(ModelManifestError, match='checkpoints and installed code'):
        music.render_music(tmp_path/'result.wav', duration=1, engine='ace-step', manifest=path, ffmpeg=ffmpeg)
    value = json.loads(path.read_text()); value['trusted_weights'] = True
    value['settings'].update(python='python', package_dir='packages', output_rights_notice='Synthetic contract only')
    code = path.parent / 'packages/acestep/inference.py'; code.parent.mkdir(parents=True); code.write_bytes(b'changed code')
    value['files']['packages/acestep/inference.py'] = hashlib.sha256(code.read_bytes()).hexdigest()
    path.write_text(json.dumps(value))
    with pytest.raises(ModelManifestError, match='entrypoints differ'):
        music.render_music(tmp_path/'result.wav', duration=1, engine='ace-step', manifest=path, ffmpeg=ffmpeg)


def fake_ace_package(folder, *, malicious=None):
    """Small protocol doubles. No model, Torch implementation or inference claim."""
    package = folder / 'packages'; ace = package / 'acestep'; ace.mkdir(parents=True)
    (ace/'__init__.py').write_text('')
    (package/'torch.py').write_text('def manual_seed(seed): pass\ndef set_num_threads(count): pass\n')
    (ace/'model_downloader.py').write_text('def check_model_exists(name, root): return True\n'
                                        'def _check_code_mismatch(name, root): return []\n')
    (ace/'handler.py').write_text('class AceStepHandler:\n'
        ' def initialize_service(self, **kwargs):\n'
        '  assert kwargs["vae_checkpoint"] == "official"\n'
        '  assert self._ensure_models_present(checkpoint_path=None, config_path="model", prefer_source=None) is None\n'
        '  self._sync_model_code_if_needed("model", None)\n'
        '  return "ready", True\n')
    # A tiny format-inspection double for the synthetic isolated fixture only.
    (package/'soundfile.py').write_text('''import struct\nfrom pathlib import Path\nfrom types import SimpleNamespace\ndef info(path):\n encoding, channels, rate, _, align, bits = struct.unpack_from("<HHIIHH", Path(path).read_bytes(), 20)\n frames = struct.unpack_from("<I", Path(path).read_bytes(), 40)[0] // align\n return SimpleNamespace(format="WAV", subtype="FLOAT" if encoding == 3 and bits == 32 else "PCM_16", channels=channels, samplerate=rate, frames=frames)\n''')
    body = '''import pathlib, struct
from types import SimpleNamespace
class GenerationParams:
 def __init__(self, **kwargs): self.__dict__.update(kwargs)
class GenerationConfig:
 def __init__(self, **kwargs): self.__dict__.update(kwargs)
def generate_music(handler, lm, params, config, save_dir):
 assert lm is None and params.instrumental and params.lyrics == '[Instrumental]'
 assert not params.thinking and not params.use_cot_metas and config.batch_size == 1
 assert config.seeds == [params.seed] and not config.use_random_seed
 assert params.timesignature == '4' and config.audio_format == 'wav32'
 path = pathlib.Path(save_dir) / 'synthetic.wav'
 frames = round(params.duration * 8000)
 encoding, bits = 3, 32
 pcm = struct.pack('<f', .125) * frames
 path.write_bytes(struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + len(pcm),
  b'WAVE', b'fmt ', 16, encoding, 1, 8000, 8000 * bits // 8,
  bits // 8, bits, b'data', len(pcm)) + pcm)
 return SimpleNamespace(success=True, audios=[{'path':str(path)}])
'''
    if malicious == 'network':
        body = 'import socket\nsocket.create_connection(("127.0.0.1", 9))\n' + body
    elif malicious == 'outside':
        body = body.replace("'path':str(path)", "'path':str(pathlib.Path(save_dir).parent / 'outside.wav')")
    elif malicious == 'integer':
        body = body.replace('encoding, bits = 3, 32', 'encoding, bits = 1, 16')
        body = body.replace("struct.pack('<f', .125)", "struct.pack('<h', 4096)")
    (ace/'inference.py').write_text(body)
    return package


def request_for_worker(tmp_path, package):
    stage = tmp_path / 'stage'; stage.mkdir()
    return dict(root=str(tmp_path), stage=str(stage), output=str(stage/'selected.wav'),
                package_dir=str(package), model_name='acestep-v15-turbo', device='cpu',
                duration=10, seed=42, threads=1, tempo=90, inference_steps=8,
                keyscale='C major', prompt='Original instrumental fixture; not real inference.')


def test_isolated_ace_step_contract_and_pcm_receipt_without_weights(tmp_path):
    package = fake_ace_package(tmp_path)
    request = request_for_worker(tmp_path, package)
    result = _run([sys.executable, '-I', '-S', '-B', '-c', music._ACESTEP_WORKER],
                  data=json.dumps(request).encode(), timeout=10)
    assert json.loads(result) == {'engine':'ace-step', 'frames':80000, 'sample_rate':8000, 'channels':1}
    from carr_library.audio.ffmpeg import wav_info
    info = wav_info(request['output'], allow_float32=True)
    assert info.data_size == info.frames * info.channels * 4
    assert not list(package.rglob('__pycache__'))


@pytest.mark.parametrize('malicious', ['network', 'outside', 'integer'])
def test_isolated_ace_step_worker_blocks_egress_and_escaped_results(tmp_path, malicious):
    package = fake_ace_package(tmp_path, malicious=malicious)
    request = request_for_worker(tmp_path, package)
    (tmp_path/'outside.wav').write_bytes(b'external unrelated artifact')
    with pytest.raises(EngineUnavailable):
        _run([sys.executable, '-I', '-S', '-B', '-c', music._ACESTEP_WORKER],
             data=json.dumps(request).encode(), timeout=10)
    assert not Path(request['output']).exists()
    assert (tmp_path/'outside.wav').read_bytes() == b'external unrelated artifact'


def test_new_music_engines_are_typed_explicit_and_round_trip():
    from carr_library.audio.models import ProductionPlan
    from carr_library.audio.production import parse_script
    for engine in ('fluidsynth', 'ace-step'):
        plan = parse_script(f'[music engine={engine} model_manifest={engine}/manifest.json]\n[pause 2]')
        assert ProductionPlan.from_dict(plan.to_dict()) == plan
        with pytest.raises(ValueError, match='manifest'):
            parse_script(f'[music engine={engine}]\n[pause 2]')


# Actual isolated Python worker subprocesses, not neural inference. The
# installed model stand-ins must survive path mutations outside staging.
@pytest.mark.parametrize('operation,allowed', [
    ('outside.unlink()', False),
    ('(root / "empty").rmdir()', False),
    ('(root / "new-dir").mkdir()', False),
    ('outside.rename(stage / "moved")', False),
    ('scratch.write_bytes(b"new"); scratch.rename(root / "new-name")', False),
    ('scratch.write_bytes(b"new"); scratch.replace(outside)', False),
    ('os.truncate(outside, 1)', False),
    ('os.utime(outside, (1, 1))', False),
    ('os.chmod(outside, 0o400)', False),
    ('os.link(outside, stage / "alias")', False),
    ('os.symlink(outside, stage / "alias")', False),
    ('pathlib.Path("../outside.bin").unlink()', False),
    ('outside.write_bytes(b"new")', False),  # existing open guard control
    ('assert outside.read_bytes() == b"reviewed fixture"', True),
    ('scratch.write_bytes(b"new"); scratch.rename(stage / "renamed"); '
     '(stage / "renamed").unlink()', True),
    ('(stage / "child").mkdir(); (stage / "child" / "file").write_bytes(b"new"); '
     'shutil.rmtree(stage / "child")', True),
    ('pathlib.Path("relative").mkdir(); pathlib.Path("relative").rmdir()', True),
    ('fd = os.open(root, os.O_RDONLY); os.unlink("outside.bin", dir_fd=fd); os.close(fd)', False),
])
def test_ace_step_worker_path_mutations(tmp_path, operation, allowed):
    import os
    import stat
    import subprocess

    if 'dir_fd=fd' in operation and (os.unlink not in os.supports_dir_fd or not Path('/proc/self/fd').is_dir()):
        pytest.skip('Explicit directory descriptor fixture requires Linux procfs.')
    outside = tmp_path / 'outside.bin'
    outside.write_bytes(b'reviewed fixture')
    (tmp_path / 'empty').mkdir()
    before = outside.stat()
    package = fake_ace_package(tmp_path)
    request = request_for_worker(tmp_path, package)
    module = package / 'acestep/inference.py'
    needle = " path = pathlib.Path(save_dir) / 'synthetic.wav'\n"
    body = module.read_text(encoding='utf-8')
    injection = (' import os, shutil\n stage = pathlib.Path(save_dir)\n root = stage.parent\n'
                 ' outside = root / "outside.bin"\n scratch = stage / "scratch"\n '
                 + operation + '\n')
    assert body.count(needle) == 1
    module.write_text(body.replace(needle, injection + needle), encoding='utf-8')
    process = subprocess.run([sys.executable, '-I', '-S', '-B', '-c', music._ACESTEP_WORKER],
        input=json.dumps(request).encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd=request['stage'], timeout=10, check=False)
    try:
        if allowed:
            assert process.returncode == 0, process.stderr.decode(errors='replace')
            assert json.loads(process.stdout) == {'engine':'ace-step', 'frames':80000,
                'sample_rate':8000, 'channels':1}
            from carr_library.audio.ffmpeg import wav_info
            result = wav_info(request['output'], allow_float32=True)
            assert result.frames == 80000
            assert result.data_size == 80000 * 4
        else:
            assert process.returncode != 0
            assert any(message in process.stderr for message in (
                b'ACE-Step worker may only mutate its staging directory',
                b'ACE-Step worker denies filesystem links',
                b'ACE-Step worker may only write its staging directory'))
            assert not Path(request['output']).exists()
        assert outside.read_bytes() == b'reviewed fixture'
        after = outside.stat()
        assert after.st_mtime_ns == before.st_mtime_ns
        assert stat.S_IMODE(after.st_mode) == stat.S_IMODE(before.st_mode)
        assert (tmp_path / 'empty').is_dir()
        assert not (tmp_path / 'new-dir').exists()
        assert not (tmp_path / 'new-name').exists()
        assert not (Path(request['stage']) / 'alias').exists()
    finally:
        # A failed baseline chmod test must not leave a read-only test file.
        if outside.exists():
            outside.chmod(stat.S_IMODE(before.st_mode))


@pytest.mark.parametrize('name,value', [
    ('SPACE_ID', 'owner/project'), ('SPACE_ID', ''),
    ('space_id', 'owner/project'), ('SpAcE_Id', ''), (None, None),
])
def test_ace_step_parent_excludes_space_environment(tmp_path, monkeypatch, ffmpeg, name, value):
    """Pinned upstream chooses the Spaces GPU decorator on SPACE_ID presence.

    Run the normal parent dispatch and isolated Python worker with synthetic
    modules, then convert actual PCM with FFmpeg. This is not model inference.
    """
    import os
    from types import SimpleNamespace

    for key in list(os.environ):
        if key.upper() == 'SPACE_ID':
            monkeypatch.delenv(key)
    if name is not None:
        monkeypatch.setenv(name, value)
    monkeypatch.setenv('ACESTEP_PROJECT_ROOT', 'unreviewed')
    monkeypatch.setenv('EXAMPLE_API_KEY', 'synthetic-only')
    aliases = ('HF_HOME', 'HF_HUB_CACHE', 'HUGGINGFACE_HUB_CACHE', 'TRANSFORMERS_CACHE',
               'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE',
               'HF_MODULES_CACHE', 'HF_ASSETS_CACHE', 'HUGGINGFACE_ASSETS_CACHE', 'HF_XET_CACHE')
    for key in aliases:
        monkeypatch.setenv(key, str(tmp_path / 'outside-cache'))
    package = fake_ace_package(tmp_path)
    module = package / 'acestep/inference.py'
    module.write_text(
        'import os\nassert os.environ.get("SPACE_ID") is None\n'
        + module.read_text(encoding='utf-8'), encoding='utf-8')
    manifest = SimpleNamespace(
        root=tmp_path, settings={'package_dir': 'packages', 'python': 'python',
            'model_name': 'acestep-v15-turbo', 'device': 'cpu'},
        asset=lambda name: Path(sys.executable).resolve(), directory=lambda name: package)
    original_run = music._run
    environments = []

    def checked_run(command, **kwargs):
        env = kwargs['env']
        if '-I' in command:
            assert not any(key.upper() == 'SPACE_ID' for key in env)
            assert env['HF_HUB_OFFLINE'] == env['TRANSFORMERS_OFFLINE'] == env['HF_DATASETS_OFFLINE'] == '1'
            assert 'ACESTEP_PROJECT_ROOT' not in env and 'EXAMPLE_API_KEY' not in env
            assert env['ACESTEP_CHECKPOINTS_DIR'] == str(tmp_path / 'checkpoints')
            stage = Path(kwargs['cwd'])
            cache = stage / 'hf-cache'
            assert Path(env['HF_HOME']) == cache
            for key in ('HF_HUB_CACHE', 'HUGGINGFACE_HUB_CACHE'):
                assert Path(env[key]) == cache / 'hub'
            for key in ('TRANSFORMERS_CACHE', 'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE'):
                assert Path(env[key]) == stage / 'transformers-cache'
            for key, leaf in (('HF_MODULES_CACHE', 'modules'), ('HF_ASSETS_CACHE', 'assets'),
                              ('HUGGINGFACE_ASSETS_CACHE', 'assets'), ('HF_XET_CACHE', 'xet')):
                assert Path(env[key]) == cache / leaf
            assert os.environ['HF_HUB_CACHE'] == str(tmp_path / 'outside-cache')
            environments.append(env)
        return original_run(command, **kwargs)

    monkeypatch.setattr(music, '_run', checked_run)
    target = tmp_path / 'result.wav'
    music._render_acestep_chunk(target, frame_count=8000, sample_rate=8000, mood='calm',
        tempo=90, seed=42, gain=.2, ffmpeg=ffmpeg, manifest=manifest, cancelled=lambda: False)
    assert len(environments) == 1
    with wave.open(str(target), 'rb') as result:
        assert (result.getnframes(), result.getframerate(), result.getnchannels(),
                result.getsampwidth()) == (8000, 8000, 1, 2)
        assert any(result.readframes(8000))
    if name is not None:
        assert os.environ[name] == value
    assert not list(tmp_path.glob('.ace-step-*'))


@pytest.mark.parametrize('requested,resolved,accepted', [
    ('cpu', 'cpu', True), ('cuda', 'cuda', True),
    ('cuda', 'cpu', False), ('cuda', 'mps', False),
    ('cuda', 'xpu', False), ('cpu', 'cuda', False),
])
def test_ace_step_worker_refuses_implicit_device_fallback(tmp_path, requested, resolved, accepted):
    """The upstream initializer resolves its device before loading any weights."""
    import subprocess

    package = fake_ace_package(tmp_path)
    request = request_for_worker(tmp_path, package)
    request['device'] = requested
    stage = Path(request['stage'])
    (package / 'acestep/handler.py').write_text(
        'from pathlib import Path\n'
        'class AceStepHandler:\n'
        ' def _resolve_initialize_device(self, requested_device):\n'
        f'  return {resolved!r}\n'
        ' def initialize_service(self, **kwargs):\n'
        '  self.device = self._resolve_initialize_device(kwargs["device"])\n'
        '  Path("model-load-marker").write_text(self.device)\n'
        '  return "ready", True\n', encoding='utf-8')
    result = subprocess.run(
        [sys.executable, '-I', '-S', '-B', '-c', music._ACESTEP_WORKER],
        input=json.dumps(request).encode(), capture_output=True,
        cwd=stage, timeout=10, check=False)
    marker = stage / 'model-load-marker'
    if accepted:
        assert result.returncode == 0, result.stderr.decode(errors='replace')
        assert marker.read_text() == requested
        assert json.loads(result.stdout)['frames'] == 80000
        assert Path(request['output']).is_file()
    else:
        assert result.returncode != 0
        assert b'automatic fallback is disabled' in result.stderr
        assert not marker.exists()
        assert not Path(request['output']).exists()
