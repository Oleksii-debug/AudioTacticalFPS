"""Exercise the OpenVoice subprocess contract; no real inference or private audio."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import wave
import struct
import os
from types import SimpleNamespace
import pytest


def worker():
    from carr_library.audio.kx47_voice_profile import _WORKER
    return _WORKER


LOADER = '''from pathlib import Path
from types import SimpleNamespace
import numpy as np
RATE = 22050
class CrossLanguageVoice:
    def __init__(self, threads):
        assert threads == 1
        self.engine = SimpleNamespace(models=None)
    def convert(self, clips, target):
        return SIGNAL
    def enroll(self, sources):
        return np.ones((1,256,1), dtype=np.float32)
def decode_audio(path, seconds):
    return np.ones(8, dtype=np.float32)
def load_profile(path):
    return np.ones((1,256,1), dtype=np.float32)
def save_profile(path, data):
    with Path(path).open('wb') as stream:
        np.savez(stream, version=np.int32(1), speaker=data)
'''


def run_worker(tmp_path, expression, *, action='transfer'):
    pytest.importorskip('numpy')
    script = tmp_path / 'loader.py'
    script.write_text(LOADER + '\nSIGNAL = ' + expression + '\n', encoding='utf-8')
    output = tmp_path / ('output.wav' if action == 'transfer' else 'output.npz')
    recording, profile = tmp_path / 'source.wav', tmp_path / 'profile.npz'
    recording.write_bytes(b'fixture source')
    profile.write_bytes(b'fixture profile')
    sources = [recording, profile] if action == 'transfer' else [recording]
    result = subprocess.run([sys.executable, '-I', '-B', '-c', worker(), str(script),
        sha256(script.read_bytes()).hexdigest(), action, str(output), str(tmp_path),
        *map(str,sources)], cwd=tmp_path, capture_output=True, timeout=20,
        env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'})
    assert recording.read_bytes() == b'fixture source'
    assert profile.read_bytes() == b'fixture profile'
    return result, output


@pytest.mark.parametrize('dtype', ['np.float16','np.float32','np.float64'])
@pytest.mark.parametrize('samples,expected', [
    ([1,-1], [32767,-32767]),
    ([2,-2], [32767,-32767]),
    ([1.5,-1.5], [32767,-32767]),
    ([10,-10], [32767,-32767]),
    ([0,.25,-.25], [0,8192,-8192]),
    ([.5,-.5], [16384,-16384]),
    ([.125,-.125], [4096,-4096]),
    ([1/32768,-1/32768], [1,-1]),
    ([0,-1,0,1], [0,-32767,0,32767]),
    ([.25,2,-2,-.25], [8192,32767,-32767,-8192]),
], ids=['full-scale','double','overshoot','large','quarter','half','eighth','one-lsb','mixed-zero','mixed-clip'])
def test_transfer_pcm_saturates_without_wrap(tmp_path, dtype, samples, expected):
    result, output = run_worker(tmp_path, f'np.array({samples!r}, dtype={dtype})')
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    with wave.open(str(output), 'rb') as stream:
        assert (stream.getnchannels(),stream.getsampwidth(),stream.getframerate(),stream.getnframes()) == (1,2,22050,len(expected))
        assert list(struct.unpack('<'+'h'*len(expected), stream.readframes(len(expected)))) == expected


@pytest.mark.parametrize('dtype', ['np.float16','np.float32','np.float64'])
@pytest.mark.parametrize('expression', [
    'np.array([np.nan],dtype={dtype})',
    'np.array([np.inf],dtype={dtype})',
    'np.array([-np.inf],dtype={dtype})',
    'np.array([.5,np.nan],dtype={dtype})',
    'np.array([.5,np.inf],dtype={dtype})',
    'np.empty(0,dtype={dtype})',
    'np.ones((2,2),dtype={dtype})',
    'np.array(.5,dtype={dtype})',
    'np.ones((1,4),dtype={dtype})',
], ids=['nan','inf','neg-inf','mixed-nan','mixed-inf','empty','matrix','scalar','row'])
def test_transfer_rejects_invalid_pcm(tmp_path,dtype,expression):
    result, output = run_worker(tmp_path,expression.format(dtype=dtype))
    assert result.returncode != 0
    assert b'invalid PCM' in result.stderr
    assert not output.exists()


@pytest.mark.parametrize('expression', ['np.array([1],dtype=np.int16)','np.array([1+1j])',
    'np.array([True])','[.5]','np.array([.5],dtype=object)'])
def test_transfer_rejects_non_float_arrays(tmp_path,expression):
    result,output=run_worker(tmp_path,expression)
    assert result.returncode != 0 and b'invalid PCM' in result.stderr
    assert not output.exists()


@pytest.mark.parametrize('dtype',['np.float16','np.float32','np.float64'])
@pytest.mark.parametrize('samples', [[0],[-0.0,0.0],[.1/32768,-.1/32768]])
def test_transfer_rejects_quantized_silence(tmp_path,dtype,samples):
    result,output=run_worker(tmp_path,f'np.array({samples!r},dtype={dtype})')
    assert result.returncode != 0 and b'silent PCM' in result.stderr
    assert not output.exists()


def test_enrollment_unaffected(tmp_path):
    result,output=run_worker(tmp_path,'np.zeros(1)',action='enroll')
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    import numpy as np
    with np.load(output,allow_pickle=False) as archive:
        assert archive['version'].item()==1 and archive['speaker'].shape==(1,256,1)


def test_openvoice_cache_identity_invalidates_old_pcm(monkeypatch):
    from carr_library.audio import kx47_named_voice as named
    profile = SimpleNamespace(id='synthetic', enabled=True, engine=named.ENGINE, manifest_sha256='b' * 64)
    store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda _: profile))
    engine = named.NamedOpenVoiceEngine(store, profile, None)
    runtime = {'synthetic': True}
    manifest = SimpleNamespace(settings={'runtime':runtime},
                               cache_identity=lambda: {'revision':'a'*64}, manifest_sha256=profile.manifest_sha256)
    monkeypatch.setattr(engine, '_selected', lambda *args: (manifest, 'toolkit', {}, None))
    monkeypatch.setattr(named, 'openvoice_transfer_identity', lambda *args, **kwargs: runtime)
    identity = engine.cache_identity(engine.voice_id)
    assert identity == {'revision':'a'*64,'local_profile_id':'synthetic',
                        'adapter':'kx47-registered-voice-8'}
    for old_adapter in ('kx47-registered-voice-2', 'kx47-registered-voice-5', 'kx47-registered-voice-6', 'kx47-registered-voice-7'):
        assert identity != {**identity, 'adapter': old_adapter}
