"""Synthetic local worker output admission, not acoustic or native inference."""
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys
import wave
import struct
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from carr_library.audio import kx47_omnivoice as omni


# Return precisely controlled float32 model output from a real child process.
LOADER = '''
from pathlib import Path
import numpy as np
class UnifiedVoiceModel:
    def __init__(self, models, reference, native, device):
        assert device == 'CPU'
    def synthesize(self, speaker, language, text, steps):
        assert speaker == 'sample' and steps == 8
        assert text in ('日本語の文章。', 'Polskie zdanie.')
        assert language in ('ja', 'pl')
        return SAMPLES, RATE
    def close(self):
        Path('closed').touch()
'''


def run_worker(tmp_path, language, expression, rate=24000):
    pytest.importorskip('numpy')
    script = tmp_path / 'loader.py'
    source = LOADER + '\nSAMPLES = ' + expression + '\nRATE = ' + repr(rate) + '\n'
    script.write_bytes(source.encode('utf-8'))
    digest = sha256(script.read_bytes()).hexdigest()
    target = tmp_path / 'speech.wav'
    result = subprocess.run([sys.executable, '-I', '-B', '-c', omni._WORKER,
        str(script), digest, str(tmp_path), str(tmp_path), 'CPU', language,
        '1', str(target)], input={'ja': '日本語の文章。', 'pl': 'Polskie zdanie.'}[language].encode('utf-8'),
        cwd=tmp_path, capture_output=True, timeout=30, env=omni._worker_environment(tmp_path))
    assert (tmp_path / 'closed').is_file(), result.stderr.decode(errors='replace')
    return result, target


@pytest.mark.parametrize('language', ['ja', 'pl'])
@pytest.mark.parametrize('expression', [
    'np.zeros(1, dtype=np.float32)',
    'np.zeros(24000, dtype=np.float32)',
    'np.zeros(24000*120, dtype=np.float32)',
    'np.full(24000, -0.0, dtype=np.float32)',
    'np.full(24000, 0.5/32768, dtype=np.float32)',
    'np.full(24000, -0.5/32768, dtype=np.float32)',
    'np.tile(np.array([0.75/32768, -0.75/32768], dtype=np.float32), 12000)',
], ids=['zero-one', 'zero-second', 'zero-max', 'negative-zero', 'sub-lsb-positive',
        'sub-lsb-negative', 'sub-lsb-alternating'])
def test_worker_rejects_all_zero_quantized_pcm(tmp_path, language, expression):
    result, output = run_worker(tmp_path, language, expression)
    assert result.returncode != 0
    assert b'silent PCM' in result.stderr
    assert not output.exists()


@pytest.mark.parametrize('language', ['ja', 'pl'])
@pytest.mark.parametrize('expression,expected', [
    ('np.array([1/32768], dtype=np.float32)', [1]),
    ('np.array([-1/32768], dtype=np.float32)', [-1]),
    ('np.array([0, 1/32768, 0], dtype=np.float32)', [0,1,0]),
    ('np.array([0, -1/32768, 0], dtype=np.float32)', [0,-1,0]),
    ('np.array([0.25, -0.25, 0], dtype=np.float32)', [8192,-8192,0]),
    ('np.array([2, -2, 0], dtype=np.float32)', [32767,-32768,0]),
    ('np.array([1, -1, 0], dtype=np.float32)', [32767,-32768,0]),
], ids=['one-lsb-positive','one-lsb-negative','isolated-positive','isolated-negative',
        'ordinary','clipped','full-scale'])
def test_worker_preserves_valid_pcm_exactly(tmp_path, language, expression, expected):
    result, output = run_worker(tmp_path, language, expression)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    with wave.open(str(output), 'rb') as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1,2,24000,len(expected))
        assert list(struct.unpack('<' + 'h'*len(expected), stream.readframes(len(expected)))) == expected


@pytest.mark.parametrize('language', ['ja', 'pl'])
@pytest.mark.parametrize('expression,rate', [
    ('np.empty(0, dtype=np.float32)', 24000),
    ('np.array([np.nan], dtype=np.float32)', 24000),
    ('np.array([np.inf], dtype=np.float32)', 24000),
    ('np.array([-np.inf], dtype=np.float32)', 24000),
    ('np.ones((2,2), dtype=np.float32)', 24000),
    ('np.ones(24000*120+1, dtype=np.float32)', 24000),
    ('np.ones(1, dtype=np.float32)', 22050),
], ids=['empty','nan','positive-inf','negative-inf','wrong-dimension','oversize','wrong-rate'])
def test_worker_keeps_existing_invalid_pcm_rejection(tmp_path, language, expression, rate):
    result, output = run_worker(tmp_path, language, expression, rate)
    assert result.returncode != 0
    assert b'invalid or excessive PCM' in result.stderr
    assert not output.exists()


def test_old_admission_cache_identity_is_not_reused(monkeypatch):
    # No manifest format change: only the adapter admission revision changes.
    profile = SimpleNamespace(id='synthetic', name='Synthetic', enabled=True,
                              engine=omni.ENGINE, manifest_sha256='2'*64)
    store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda profile_id: profile))
    engine = omni.OmniVoiceEngine(store, profile)
    manifest = SimpleNamespace(settings={'toolkit_root':'synthetic', 'interpreter_sha256':'0'*64,
                                         'device':'CPU', 'runtime':omni.digest(omni._ASSETS)},
                               revision='1'*64, manifest_sha256='2'*64)
    monkeypatch.setattr(engine, '_selected', lambda *args: (manifest, ('ja','pl')))
    @contextmanager
    def runtime(*args, **kwargs):
        yield None, None, None, {'ja','pl'}
    monkeypatch.setattr(omni, '_runtime', runtime)
    identity = engine.cache_identity(engine.voice_id)
    assert identity['adapter'] == 'kx47-omnivoice-4'
    for revision in ('kx47-omnivoice-1', 'kx47-omnivoice-2', 'kx47-omnivoice-3'):
        previous = {**identity, 'adapter': revision}
        assert omni.digest(identity) != omni.digest(previous)
    assert identity == engine.cache_identity(engine.voice_id)


@pytest.mark.parametrize('language,text', [('ja','日本語の文章。'), ('pl','Polskie zdanie.')])
@pytest.mark.parametrize('expression,volume,expected', [
    ('np.array([.25,-.25], dtype=np.float32)', 0, (0,0)),
    ('np.array([.25,-.25], dtype=np.float32)', .5, (4096,-4096)),
    ('np.array([.25,-.25], dtype=np.float32)', 1, (8192,-8192)),
    ('np.zeros(2,dtype=np.float32)', 0, None),
    ('np.zeros(2,dtype=np.float32)', 1, None),
], ids=['intentional-mute','half-gain','unity-gain','failed-model-muted','failed-model-audible'])
def test_registered_route_distinguishes_model_silence_from_user_gain(tmp_path, monkeypatch,
        language, text, expression, volume, expected):
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.audio.engines import EngineUnavailable
    pytest.importorskip('numpy')
    root = tmp_path / 'Runtime'; root.mkdir()
    hashes = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (LOADER + '\nSAMPLES = ' + expression + '\nRATE = 24000\n').encode('utf-8') if component == omni._SCRIPT else (
            b'language_id\tname\nja\tJapanese\npl\tPolish\n' if component == omni._CATALOG else b'synthetic fixture')
        path.write_bytes(content)
        hashes[component] = sha256(content).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', hashes)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    ref = tmp_path / 'reference.wav'
    with wave.open(str(ref), 'wb') as stream:
        stream.setparams((1,2,24000,0,'NONE','not compressed'))
        stream.writeframes(b'\x11\x12' * 72000)
    original = ref.read_bytes()
    manifest = omni.prepare_profile(ref, 'Український референс.', root, tmp_path / 'profile',
        name='Synthetic profile', languages=['ja','pl'], device='CPU', authorized=True)
    library = tmp_path / 'library'; library.mkdir()
    store = EngineProfileStore(library)
    profile = store.register(manifest)
    engine = omni.OmniVoiceEngine(store, profile)
    identity = engine.cache_identity(engine.voice_id)
    target = tmp_path / 'take.wav'
    if expected is None:
        with pytest.raises(EngineUnavailable):
            engine.synthesize(text, target, voice=engine.voice_id, language=language, volume=volume)
        assert not target.exists()
    else:
        assert engine.synthesize(text, target, voice=engine.voice_id, language=language, volume=volume) == target
        with wave.open(str(target), 'rb') as stream:
            assert struct.unpack('<2h', stream.readframes(2)) == expected
    assert engine.cache_identity(engine.voice_id) == identity
    assert ref.read_bytes() == original
    assert (manifest.parent / 'sample.wav').read_bytes() == original
    assert not list(tmp_path.glob('.omnivoice-render-*'))


# Execute the worker's exact model-result block in process for the numeric
# matrix. Full child-process smoke cases below still exercise the worker ABI.
def quantize_model_result(tmp_path, samples, rate=24000, *, optimized):
    import ast
    import numpy as np
    block = next(node for node in ast.parse(omni._WORKER).body if isinstance(node, ast.Try)
                 and any(isinstance(item, ast.Assign) and isinstance(item.value, ast.Call)
                         and isinstance(item.value.func, ast.Attribute)
                         and item.value.func.attr == 'synthesize' for item in node.body))
    closed = []
    def synthesize(speaker, language, text, *, steps):
        assert speaker == 'sample' and language == 'ja'
        assert steps == (16 if optimized else 8)
        return samples, rate
    model = SimpleNamespace(synthesize=synthesize, close=lambda: closed.append(True))
    output = tmp_path / 'numeric.wav'
    try:
        exec(compile(ast.Module(body=[block], type_ignores=[]), '<OmniVoice result>', 'exec'),
             dict(np=np, model=model, language='ja', text='日本語の文章。', output=str(output),
                  wave=wave, optimized=optimized))
    finally:
        assert closed == [True]
    return output


@pytest.mark.parametrize('optimized', [False, True], ids=['legacy', 'avx2'])
@pytest.mark.parametrize('dtype', ['float16', 'float32', 'float64', 'longdouble'])
@pytest.mark.parametrize('values,expected', [
    ([1, -1], [32767, -32768]),
    ([2, -2, 0], [32767, -32768, 0]),
    ([.5, -.5, .25, -.25], [16384, -16384, 8192, -8192]),
    ([1/32768, -1/32768, 0], [1, -1, 0]),
    ([.75, -.75, 1, -1], [24576, -24576, 32767, -32768]),
    ([.125, -.125, 4, -4], [4096, -4096, 32767, -32768]),
])
def test_worker_saturates_float_pcm_without_polarity_wrap(tmp_path, dtype, values, expected, optimized):
    np = pytest.importorskip('numpy')
    output = quantize_model_result(tmp_path, np.array(values, dtype=dtype), optimized=optimized)
    with wave.open(str(output), 'rb') as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1, 2, 24000, len(expected))
        assert list(struct.unpack('<' + 'h'*len(expected), stream.readframes(len(expected)))) == expected


@pytest.mark.parametrize('optimized', [False, True], ids=['legacy', 'avx2'])
@pytest.mark.parametrize('expression', [
    'np.array([1,-1], dtype=np.int16)',
    'np.array([1,-1], dtype=np.int32)',
    'np.array([1,0], dtype=np.uint8)',
    'np.array([True,False], dtype=np.bool_)',
    'np.array([1+1j,-1-1j], dtype=np.complex64)',
    'np.array([1+0j,-1+0j], dtype=np.complex128)',
    'np.array([1.,-1.], dtype=object)',
    'np.array(["1","-1"])',
    '[1.,-1.]',
    '(1.,-1.)',
])
def test_worker_rejects_non_float_model_output(tmp_path, expression, optimized):
    np = pytest.importorskip('numpy')
    with pytest.raises(ValueError, match='invalid or excessive PCM'):
        quantize_model_result(tmp_path, eval(expression, {'np': np}), optimized=optimized)
    assert not (tmp_path / 'numeric.wav').exists()


@pytest.mark.parametrize('language', ['ja', 'pl'])
def test_worker_child_float16_full_scale(tmp_path, language):
    result, output = run_worker(tmp_path, language, 'np.array([1,-1,2,-2], dtype=np.float16)')
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    with wave.open(str(output), 'rb') as stream:
        assert struct.unpack('<4h', stream.readframes(4)) == (32767, -32768, 32767, -32768)


@pytest.mark.parametrize('fixture', ['signal', 'admission'])
def test_direct_worker_environment_matches_product(monkeypatch, tmp_path, fixture):
    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
        monkeypatch.setenv(key, '64')
    monkeypatch.setenv('CARR_TEST_API_TOKEN', 'synthetic-do-not-forward')
    calls = []

    def run(command, **kwargs):
        calls.append(kwargs)
        (tmp_path / 'closed').touch()
        return SimpleNamespace(returncode=0, stderr=b'')

    monkeypatch.setattr(subprocess, 'run', run)
    if fixture == 'signal':
        run_worker(tmp_path, 'ja', 'np.ones(1)')
    else:
        from tests.audio.test_omnivoice_worker_admission import run_worker as admission_run_worker
        admission_run_worker(tmp_path, b'test')
    assert len(calls) == 1
    assert calls[0]['timeout'] == 30
    assert calls[0]['env'] == omni._worker_environment(tmp_path)
    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
        assert calls[0]['env'][key] == '1'
        assert os.environ[key] == '64'
    assert calls[0]['env']['TEMP'] == calls[0]['env']['TMP'] == str(tmp_path)
    assert 'CARR_TEST_API_TOKEN' not in calls[0]['env']
    assert calls[0]['env']['HF_HUB_OFFLINE'] == '1'
