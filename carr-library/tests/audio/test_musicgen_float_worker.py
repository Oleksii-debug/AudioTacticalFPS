"""Real Torch/SoundFile and FFmpeg, synthetic model outputs; NOT model inference."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import wave
import pytest

# The actual checkout normally supplies the worker. An isolated component
# audit may use an explicitly supplied exact worker literal instead.
import os
worker_file = os.environ.get('RES05_WORKER_LITERAL')
if worker_file:
    WORKER = Path(worker_file).read_text(encoding='utf-8')
else:
    from carr_library.audio.music import _MUSICGEN_WORKER as WORKER

pytestmark = pytest.mark.skipif(
    any(importlib.util.find_spec(n) is None for n in ('torch', 'numpy', 'soundfile')),
    reason='Optional real tensor and WAV dependencies are not installed')

FAKE = '''
import sys, types, json
# This stub does not stand in for decoder inference. It gives the unchanged
# worker a deterministic tensor containing representable out-of-range values.
class FakeMusicGen:
    sample_rate = 8000
    max_duration = 30
    @classmethod
    def get_pretrained(cls, root, device):
        assert device == 'cpu'
        self = cls()
        self.case = json.loads(root)
        return self
    def set_generation_params(self, duration, extend_stride):
        self.frames = round(duration * self.sample_rate)
    def generate(self, descriptions, progress):
        import torch
        values = [0.0, 0.75, 1.25, 2.0, -0.75, -1.25, -2.0, 0.0]
        if self.case['invalid'] == 'nan': values[2] = float('nan')
        if self.case['invalid'] == 'inf': values[2] = float('inf')
        x = torch.tensor(values).repeat((self.frames + 7) // 8)[:self.frames]
        return [torch.stack([x] * self.case['channels'])]
    def generate_continuation(self, prompt, prompt_rate, descriptions, progress):
        assert prompt_rate == 8000 and tuple(prompt.shape) == (1, 8000)
        return self.generate(descriptions, progress)
pkg = types.ModuleType('audiocraft'); pkg.__path__ = []
models = types.ModuleType('audiocraft.models'); models.MusicGen = FakeMusicGen
sys.modules['audiocraft'] = pkg; sys.modules['audiocraft.models'] = models
'''


def run_worker(tmp_path, channels, continuation=False, invalid=None):
    previous = None
    if continuation:
        previous = tmp_path / 'context.wav'
        with wave.open(str(previous), 'wb') as audio:
            audio.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            audio.writeframes(b'\x00\x01' * 8000)
    output = tmp_path / 'worker.wav'
    request = dict(root=json.dumps(dict(channels=channels, invalid=invalid)), device='cpu',
                   seed=107, duration=.2, previous=str(previous) if previous else None,
                   prompt='synthetic test', output=str(output))
    run = subprocess.run([sys.executable, '-I', '-B', '-u', '-c', FAKE + WORKER],
                         input=json.dumps(request), text=True, capture_output=True, timeout=60)
    return run, output


@pytest.mark.parametrize('channels,continuation', [(1,False),(2,False),(1,True),(2,True)])
def test_worker_preserves_finite_decoder_values(tmp_path, channels, continuation):
    import soundfile as sf
    import numpy as np
    run, output = run_worker(tmp_path, channels, continuation)
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout) == dict(engine='musicgen', frames=1600, sample_rate=8000, channels=channels)
    # Unlike a PCM16 intermediate, float retains both levels over full scale.
    raw, rate = sf.read(output, dtype='float32', always_2d=True)
    assert rate == 8000 and raw.shape == (1600, channels)
    assert sf.info(output).subtype == 'FLOAT'
    expected = np.array([0,.75,1.25,2,-.75,-1.25,-2,0], dtype='float32')
    np.testing.assert_array_equal(raw[:8,0], expected)
    if channels == 2:
        np.testing.assert_array_equal(raw[:,0], raw[:,1])


@pytest.mark.parametrize('invalid', ['nan','inf'])
def test_worker_rejects_nonfinite_without_output(tmp_path, invalid):
    run, output = run_worker(tmp_path, 1, invalid=invalid)
    assert run.returncode != 0 and 'MusicGen returned invalid PCM' in run.stderr
    assert not output.exists()


def test_native_ffmpeg_applies_gain_before_integer_conversion(tmp_path):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg: pytest.skip('Native FFmpeg not available')
    import numpy as np
    run, raw = run_worker(tmp_path, 1)
    assert run.returncode == 0, run.stderr
    target = tmp_path / 'final.wav'
    subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-xerror','-nostdin',
                    '-protocol_whitelist','file','-f','wav','-i',str(raw),
                    '-af','volume=0.18000000,aresample=8000,apad=whole_len=1600,atrim=end_sample=1600',
                    '-ar','8000','-ac','1','-c:a','pcm_s16le','-rf64','auto','-f','wav','-n',str(target)],
                   check=True, timeout=30)
    with wave.open(str(target),'rb') as audio:
        assert (audio.getnframes(),audio.getframerate(),audio.getnchannels(),audio.getsampwidth()) == (1600,8000,1,2)
        pcm = np.frombuffer(audio.readframes(1600),dtype='<i2').astype('float64') / 32768
    np.testing.assert_allclose(pcm[:8],np.array([0,.75,1.25,2,-.75,-1.25,-2,0])*.18,atol=2/32768,rtol=0)
