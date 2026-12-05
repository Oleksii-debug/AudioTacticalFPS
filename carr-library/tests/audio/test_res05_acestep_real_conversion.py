"""Synthetic ACE-Step worker, real RIFF validator and FFmpeg conversion."""
import json
from pathlib import Path
import shutil
import subprocess
import struct
import wave
import pytest
from carr_library.audio import music
from carr_library.audio.ffmpeg import wav_info


@pytest.mark.parametrize('rate,channels,raw_frames,cue_rate,cue_frames,defect', [
    (8000,1,80000,24000,30000,None),
    (16000,2,160000,48000,60000,None),
    (24000,1,238800,16000,16016,None),
    (8000,1,8000,24000,30000,'short'),
    (8000,1,80000,24000,30000,'truncated'),
    (8000,1,80000,24000,30000,'wrong_receipt'),
])
def test_real_ffmpeg_boundary(tmp_path, monkeypatch, rate, channels, raw_frames, cue_rate, cue_frames, defect):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg: pytest.skip('local FFmpeg unavailable')
    class Manifest:
        root=tmp_path
        settings={'python':'python','package_dir':'package','model_name':'acestep-v15-turbo'}
        def asset(self,name): return self.root/name
        def directory(self,name): return self.root/name
    calls=[]
    def run(command,**kwargs):
        if 'data' in kwargs:
            request=json.loads(kwargs['data']); raw=Path(request['output'])
            with wave.open(str(raw),'wb') as f:
                f.setnchannels(channels);f.setsampwidth(2);f.setframerate(rate)
                f.writeframes(b'\x00\x01'*raw_frames*channels)
            if defect=='truncated': raw.write_bytes(raw.read_bytes()[:-2])
            return json.dumps({'engine':'ace-step','frames':raw_frames+(defect=='wrong_receipt'),'sample_rate':rate,'channels':channels}).encode()
        calls.append(command)
        return subprocess.run([str(x) for x in command],capture_output=True,check=True,timeout=kwargs['timeout'],env=kwargs.get('env')).stdout
    monkeypatch.setattr(music,'_run',run);monkeypatch.setattr(music,'_binary',lambda p:p)
    target=tmp_path/'музика.wav'
    opts=dict(frame_count=cue_frames,sample_rate=cue_rate,mood='calm',tempo=90,seed=1,gain=.2,ffmpeg=ffmpeg,manifest=Manifest(),cancelled=lambda:False)
    if defect:
        with pytest.raises(ValueError): music._render_acestep_chunk(target,**opts)
        assert not calls and not target.exists()
    else:
        music._render_acestep_chunk(target,**opts)
        assert len(calls)==1
        info=wav_info(target)
        assert (info.frames,info.rate,info.channels)==(cue_frames,cue_rate,1)
    assert not list(tmp_path.glob('.ace-step-*'))


# Exact RIFF fixtures (IEEE_FLOAT and WAVE_FORMAT_EXTENSIBLE); no model or
# external runtime is needed to exercise the strict parent PCM boundary.
def _float_chunk(name, body):
    return name + struct.pack('<I', len(body)) + body + (b'\0' if len(body) % 2 else b'')


def _float_wav(values, *, channels=1, rate=8000, extensible=False, bits=32, encoding=3,
               bad_guid=False, duplicate=None, align=None):
    align = channels * (bits // 8) if align is None else align
    fmt = struct.pack('<HHIIHH', 65534 if extensible else encoding,
                      channels, rate, rate * align, align, bits)
    if extensible:
        guid = bytes.fromhex(('04000000' if bad_guid else '03000000') + '00001000800000aa00389b71')
        fmt += struct.pack('<HHI', 22, bits, 0) + guid
    else:
        fmt += struct.pack('<H', 0)
    pcm = b''.join(struct.pack('<f', x) for x in values)
    payload = (b'WAVE' + _float_chunk(b'fmt ', fmt)
               + _float_chunk(b'fact', struct.pack('<I', len(values) // channels))
               + _float_chunk(b'data', pcm))
    if duplicate == 'fmt':
        payload += _float_chunk(b'fmt ', fmt)
    if duplicate == 'data':
        payload += _float_chunk(b'data', pcm)
    return b'RIFF' + struct.pack('<I', len(payload)) + payload


@pytest.mark.parametrize('extensible,channels,rate', [
    (False, 1, 8000), (False, 2, 48000), (True, 1, 44100), (True, 2, 96000),
])
def test_finite_float_requires_explicit_opt_in(tmp_path, extensible, channels, rate):
    path = tmp_path / 'raw.wav'
    path.write_bytes(_float_wav([1.5, -1.5, .25, -.25] * channels,
                                channels=channels, rate=rate, extensible=extensible))
    with pytest.raises(ValueError):
        wav_info(path)
    info = wav_info(path, allow_float32=True)
    assert (info.frames, info.channels, info.rate) == (4, channels, rate)


@pytest.mark.parametrize('defect', [
    'nan', 'inf', 'neg_inf', 'truncate', 'duplicate_fmt', 'duplicate_data',
    'wrong_bits', 'wrong_channels', 'wrong_rate', 'wrong_align', 'wrong_guid', 'empty',
])
def test_malformed_float_fails_closed(tmp_path, defect):
    values = [.25, -.25] * 2
    kwargs = {}
    if defect == 'nan': values[1] = float('nan')
    if defect == 'inf': values[1] = float('inf')
    if defect == 'neg_inf': values[1] = float('-inf')
    if defect == 'duplicate_fmt': kwargs['duplicate'] = 'fmt'
    if defect == 'duplicate_data': kwargs['duplicate'] = 'data'
    if defect == 'wrong_bits': kwargs['bits'] = 64
    if defect == 'wrong_channels': kwargs['channels'] = 4
    if defect == 'wrong_rate': kwargs['rate'] = 4000
    if defect == 'wrong_align': kwargs['align'] = 2
    if defect == 'wrong_guid': kwargs.update(extensible=True, bad_guid=True)
    if defect == 'empty': values = []
    raw = _float_wav(values, **kwargs)
    path = tmp_path / 'raw.wav'
    path.write_bytes(raw[:-4] if defect == 'truncate' else raw)
    with pytest.raises(ValueError):
        wav_info(path, allow_float32=True)


def test_integer_pcm_default_unchanged(tmp_path):
    path = tmp_path / 'pcm.wav'
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        out.writeframes(b'\x11\x00' * 100)
    assert wav_info(path) == wav_info(path, allow_float32=True)


@pytest.mark.parametrize('extensible', [False, True])
def test_float_worker_output_preserves_gain_before_quantization(tmp_path, monkeypatch, extensible):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')

    class Manifest:
        root = tmp_path
        settings = {'python': 'python', 'package_dir': 'package',
                    'model_name': 'acestep-v15-turbo'}
        def asset(self, name): return self.root / name
        def directory(self, name): return self.root / name

    calls = []
    def run(command, **kwargs):
        if 'data' in kwargs:
            request = json.loads(kwargs['data'])
            Path(request['output']).write_bytes(_float_wav(
                [1.5, -1.5, .25, -.25] * 20000, extensible=extensible))
            return json.dumps({'engine': 'ace-step', 'frames': 80000,
                               'sample_rate': 8000, 'channels': 1}).encode()
        calls.append(command)
        return subprocess.run([str(x) for x in command], capture_output=True,
            check=True, timeout=kwargs['timeout'], env=kwargs.get('env')).stdout

    monkeypatch.setattr(music, '_run', run)
    monkeypatch.setattr(music, '_binary', lambda p: p)
    target = tmp_path / 'result.wav'
    music._render_acestep_chunk(target, frame_count=8000, sample_rate=8000, mood='calm',
        tempo=90, seed=1, gain=.2, ffmpeg=ffmpeg, manifest=Manifest(), cancelled=lambda: False)
    assert len(calls) == 1 and wav_info(target).frames == 8000
    with wave.open(str(target), 'rb') as audio:
        assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) == (1, 2, 8000)
        samples = struct.unpack('<8000h', audio.readframes(8000))
    # A finite 1.5 input is not prematurely clipped to 1.0; gain comes first.
    assert 9828 <= max(abs(x) for x in samples) <= 9832
    assert not list(tmp_path.glob('.ace-step-*'))
