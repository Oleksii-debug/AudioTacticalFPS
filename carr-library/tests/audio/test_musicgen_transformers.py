"""Official-backend source contracts; synthetic PCM is not model inference."""
import ast
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import music
from carr_library.audio import musicgen_transformers as backend
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


def reviewed_profile(tmp_path):
    root = tmp_path / 'runtime-profile'
    root.mkdir()
    (root / 'model').mkdir()
    (root / 'hf-cache').mkdir()
    (root / 'python.exe').write_bytes(b'synthetic interpreter placeholder')
    files = {}
    for name in backend.MODEL_FILES:
        path = root / 'model' / name
        path.write_bytes(b'synthetic model fixture; never executed')
        files['model/' + name] = hashlib.sha256(path.read_bytes()).hexdigest()
    files.update({'model/' + name: expected for name, _, expected in backend.ASSETS})
    files['python.exe'] = hashlib.sha256((root / 'python.exe').read_bytes()).hexdigest()
    return SimpleNamespace(
        root=root, model_id=backend.MODEL_ID, revision=backend.MODEL_REVISION,
        files=tuple(sorted(files.items())),
        settings={'backend': 'transformers', 'source_revision': backend.SOURCE_REVISION,
                  'runtime_version': backend.RUNTIME_VERSION, 'python': 'python.exe',
                  'device': 'cpu'},
        asset=lambda name: root / name, directory=lambda name: root / name,
    )


def plan_function():
    """Unit-test the actual pure planning function embedded in the child."""
    tree = ast.parse(backend.WORKER)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'generation_plan']
    assert len(nodes) == 1
    scope = {'math': math}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<production-worker-plan>', 'exec'), scope)
    return scope['generation_plan']


@pytest.mark.parametrize('duration,prompt,expected', [
    (1 / 48000, 0, (6, 0, 1920)),
    (.02, 0, (6, 0, 1920)),
    (.04, 0, (6, 0, 1920)),
    (.06, 0, (6, 0, 1920)),
    (2, 0, (103, 0, 64000)),
    (25, 0, (1253, 0, 800000)),
    (25, 160000, (1253, 160000, 800000)),
    (25, 159999, (1253, 160000, 800000)),
    (2, 1, (103, 640, 64000)),
    (2, 640, (103, 640, 64000)),
    (2, 641, (103, 1280, 64000)),
])
def test_exact_codec_budget_and_prompt_crop(duration, prompt, expected):
    actual = plan_function()(duration, prompt)
    assert (actual['max_new_tokens'], actual['prompt_frames'], actual['frames']) == expected
    # Actual upstream input is encoded prompt + BOS. Four mask positions per
    # codebook disappear on decode, yielding the complete expected PCM.
    length = actual['prompt_frames'] // 640 + 1 + actual['max_new_tokens']
    assert length >= 7
    assert (length - 4) * 640 == actual['prompt_frames'] + actual['frames']


@pytest.mark.parametrize('duration', [True, False, 0, -1, 25.001, float('nan'), float('inf'), '2', None])
def test_invalid_generation_budget_refused(duration):
    with pytest.raises(ValueError, match='25-second chunk'):
        plan_function()(duration, 0)


@pytest.mark.parametrize('prompt', [-1, 160001, True, 640.0, '640', None])
def test_invalid_context_budget_refused(prompt):
    with pytest.raises(ValueError, match='five-second context'):
        plan_function()(2, prompt)


def test_explicit_official_profile_is_distinct(tmp_path):
    profile = reviewed_profile(tmp_path)
    backend.validate_profile(profile)
    assert profile.settings['source_revision'] != music.MUSICGEN_SOURCE
    assert 'audiocraft' not in backend.WORKER.lower()
    assert 'use_safetensors=True' in backend.WORKER
    assert 'trust_remote_code=False' in backend.WORKER


@pytest.mark.parametrize('key,value', [
    ('backend', 'audiocraft'), ('backend', ''), ('source_revision', music.MUSICGEN_SOURCE),
    ('source_revision', 'main'), ('runtime_version', '4.33.2'),
])
def test_backend_identity_cannot_impersonate_audiocraft(tmp_path, key, value):
    profile = reviewed_profile(tmp_path)
    profile.settings[key] = value
    with pytest.raises(ModelManifestError, match='Transformers 4.33.3'):
        backend.validate_profile(profile)


@pytest.mark.parametrize('attribute,value', [
    ('model_id', 'facebook/musicgen-medium'), ('revision', '0' * 40),
])
def test_exact_model_revision_required(tmp_path, attribute, value):
    profile = reviewed_profile(tmp_path)
    setattr(profile, attribute, value)
    with pytest.raises(ModelManifestError, match='Small model revision'):
        backend.validate_profile(profile)


@pytest.mark.parametrize('name', backend.MODEL_FILES)
def test_every_official_model_file_required(tmp_path, name):
    profile = reviewed_profile(tmp_path)
    profile.files = tuple((p, d) for p, d in profile.files if p != 'model/' + name)
    with pytest.raises(ModelManifestError, match='complete local'):
        backend.validate_profile(profile)


@pytest.mark.parametrize('name', ['model/pytorch_model.bin', 'model/custom.py', 'model/nested/extra.json'])
def test_unreviewed_model_files_refused(tmp_path, name):
    profile = reviewed_profile(tmp_path)
    profile.files += ((name, '0' * 64),)
    with pytest.raises(ModelManifestError, match='Unexpected files'):
        backend.validate_profile(profile)


def test_wrong_safetensors_refused_before_worker(tmp_path):
    profile = reviewed_profile(tmp_path)
    profile.files = tuple((name, '0' * 64 if name == 'model/model.safetensors' else value)
                          for name, value in profile.files)
    with pytest.raises(ModelManifestError, match='reviewed safetensors'):
        backend.validate_profile(profile)


@pytest.mark.parametrize('name', [name for name, _, _ in backend.ASSETS if name != 'model.safetensors'])
def test_changed_sidecar_cannot_claim_the_official_model_revision(tmp_path, name):
    profile = reviewed_profile(tmp_path)
    profile.files = tuple((p, '0' * 64 if p == 'model/' + name else value)
                          for p, value in profile.files)
    with pytest.raises(ModelManifestError, match='sidecars differ'):
        backend.validate_profile(profile)


@pytest.mark.parametrize('field,value,message', [
    ('license_accepted', False, 'accept this local model license'),
    ('license', 'MIT', 'personal noncommercial'),
    ('personal_noncommercial', False, 'personal noncommercial'),
    ('trusted_weights', False, 'exact trusted MusicGen'),
])
def test_same_license_and_trust_guards(tmp_path, field, value, message):
    profile = reviewed_profile(tmp_path)
    payload = {'schema_version': 1, 'engine': 'musicgen', 'model_id': profile.model_id,
               'revision': profile.revision, 'license': 'CC-BY-NC-4.0',
               'license_accepted': True, 'trusted_weights': True, 'personal_noncommercial': True,
               'settings': profile.settings, 'files': dict(profile.files)}
    payload[field] = value
    manifest_path = profile.root / 'local-model.json'
    manifest_path.write_text(json.dumps(payload), encoding='utf-8')
    loaded = LocalModelManifest.load(manifest_path, engine='musicgen')
    with pytest.raises(ModelManifestError, match=message):
        loaded.verify(require_complete=True)


@pytest.mark.parametrize('kind', ['version', 'source'])
def test_actual_worker_refuses_wrong_upstream_before_model_import(monkeypatch, tmp_path, kind):
    import importlib.metadata
    implementation = tmp_path / 'modeling_musicgen.py'
    implementation.write_bytes(b'unreviewed source')
    distribution = SimpleNamespace(version='4.33.2' if kind == 'version' else '4.33.3',
                                   locate_file=lambda _: implementation)
    monkeypatch.setattr(importlib.metadata, 'distribution', lambda _: distribution)
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(b'{}')))
    monkeypatch.setattr(sys, 'addaudithook', lambda _: None)
    with pytest.raises(ValueError, match='version|upstream source'):
        exec(compile(backend.WORKER, '<production-worker>', 'exec'), {})


GOOD = b'{"engine":"musicgen","frames":32000,"sample_rate":32000,"channels":1}'


def pcm(path, rate, frames):
    with wave.open(str(path), 'wb') as target:
        target.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        target.writeframes(b'\x00\x10' * frames)


def chunk(monkeypatch, tmp_path, reply=GOOD, *, context_rate=None, fail=None, check_cache=False):
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'This full source module requires actual FFmpeg; it must not skip.'
    profile = reviewed_profile(tmp_path)
    previous = tmp_path / 'previous.wav' if context_rate else None
    before = None
    if previous:
        pcm(previous, context_rate, context_rate * 7 + 1)
        before = previous.read_bytes()
    output = tmp_path / 'result.wav'
    sibling = tmp_path / 'result.neural.wav'
    sibling.write_bytes(b'untouched')
    calls, stopped = [], False

    def run(command, **kwargs):
        nonlocal stopped
        calls.append(command)
        if '-c' in command:
            assert command[-1] == backend.WORKER
            request = json.loads(kwargs['data'])
            assert request['root'] == str(profile.root / 'model')
            assert kwargs['env']['HF_HUB_OFFLINE'] == '1'
            if check_cache:
                cache = profile.root / 'hf-cache'
                assert kwargs['env']['HF_HOME'] == str(cache)
                assert kwargs['env']['TORCH_HOME'] == str(profile.root / 'torch-cache')
                for key in ('HUGGINGFACE_HUB_CACHE', 'HF_HUB_CACHE', 'TRANSFORMERS_CACHE',
                            'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE'):
                    assert kwargs['env'][key] == str(cache / 'hub')
            if previous:
                with wave.open(request['previous'], 'rb') as source:
                    assert (source.getframerate(), source.getnchannels(), source.getsampwidth(),
                            source.getnframes()) == (32000, 1, 2, 160000)
                assert Path(request['previous']) != previous
            else:
                assert request['previous'] is None
            raw = Path(request['output'])
            pcm(raw, 32000, 320 if fail == 'short' else 32000)
            if fail == 'truncated':
                raw.write_bytes(raw.read_bytes()[:-2])
            stopped = fail == 'cancel'
            return (GOOD.replace(b'"frames":32000', b'"frames":320') if fail == 'short' else reply)
        assert not stopped
        return subprocess.run([str(p) for p in command], capture_output=True, timeout=10, check=True).stdout

    monkeypatch.setattr(music, '_run', run)
    try:
        music._render_musicgen_chunk(output, frame_count=48000, sample_rate=48000,
            mood='calm', tempo=90, seed=17, gain=.5, ffmpeg=ffmpeg, manifest=profile,
            previous=previous, cancelled=lambda: stopped)
    finally:
        assert sibling.read_bytes() == b'untouched'
        assert not list(tmp_path.glob('.musicgen-*'))
        if previous:
            assert previous.read_bytes() == before
    return output, calls


@pytest.mark.parametrize('context_rate', [None, 16000, 48000, 96000])
def test_shared_owned_renderer_and_exact_five_second_context(monkeypatch, tmp_path, context_rate):
    output, calls = chunk(monkeypatch, tmp_path, context_rate=context_rate)
    with wave.open(str(output), 'rb') as stream:
        assert (stream.getnframes(), stream.getframerate(), stream.getnchannels()) == (48000, 48000, 1)
    assert len(calls) == (3 if context_rate else 2)


@pytest.mark.parametrize('reply', [
    GOOD[:-1] + b',"frames":32000}', GOOD + b' ' * 1024, GOOD.decode(),
    GOOD.replace(b'"channels":1', b'"channels":true'),
    GOOD.replace(b'"channels":1', b'"channels":2'),
    GOOD.replace(b'"engine":"musicgen"', b'"engine":"audiocraft"'),
    GOOD[:-1] + b',"backend":"transformers"}', b'[]', b'\xff',
])
def test_shared_strict_receipt_remains_mandatory(monkeypatch, tmp_path, reply):
    with pytest.raises(ValueError, match='receipt does not match'):
        chunk(monkeypatch, tmp_path, reply)
    assert not (tmp_path / 'result.wav').exists()


@pytest.mark.parametrize('failure', ['cancel', 'truncated', 'short'])
def test_shared_cancellation_and_truncated_pcm_refusal(monkeypatch, tmp_path, failure):
    with pytest.raises(InterruptedError if failure == 'cancel' else ValueError):
        chunk(monkeypatch, tmp_path, fail=failure)
    assert not (tmp_path / 'result.wav').exists()



def test_worker_uses_presealed_cache_despite_all_ambient_cache_aliases(monkeypatch, tmp_path):
    foreign = tmp_path / 'foreign-cache'
    foreign.mkdir()
    marker = foreign / 'version.txt'
    marker.write_bytes(b'foreign owner data')
    for key in ('HF_HOME', 'HUGGINGFACE_HUB_CACHE', 'HF_HUB_CACHE', 'TRANSFORMERS_CACHE',
                'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE', 'TORCH_HOME'):
        monkeypatch.setenv(key, str(foreign))
    output, calls = chunk(monkeypatch, tmp_path, check_cache=True)
    assert output.is_file()
    assert len(calls) == 2
    assert marker.read_bytes() == b'foreign owner data'
    assert sorted(path.name for path in foreign.iterdir()) == ['version.txt']
