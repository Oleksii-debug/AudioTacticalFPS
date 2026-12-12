"""Float32 worker receipt through the actual parent adapter and native FFmpeg."""
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import music, ffmpeg as dsp


from tests.audio.musicgen_float_fixture import float_wave


@pytest.mark.parametrize('case', ['mono','stereo','overload','overload-stereo','nan','inf','wrong_receipt','short','cancel','truncated','integer'])
def test_musicgen_float_parent(tmp_path, monkeypatch, case):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Native FFmpeg unavailable')
    root = tmp_path / 'model'
    (root / 'hf-cache').mkdir(parents=True)
    manifest = SimpleNamespace(root=root, files=(), asset=lambda name: Path(sys.executable).resolve(),
        settings={'source_revision':music.MUSICGEN_SOURCE,'python':'python','device':'cpu'})
    target = tmp_path / 'output.wav'
    stopped = False
    conversions = []
    def run(command, **kwargs):
        nonlocal stopped
        if 'data' in kwargs:
            req = json.loads(kwargs['data'])
            path = Path(req['output'])
            channels = 2 if case in ('stereo','overload-stereo') else 1
            frames = 100 if case == 'short' else 8000
            values = [0,.75,1.25,2,-.75,-1.25,-2,0]
            if case in ('nan','inf'):
                values[2] = float(case)
            samples = [values[i%8] for i in range(frames) for _ in range(channels)]
            if case == 'integer':
                # Correct receipt and valid PCM16 geometry are insufficient:
                # overload information may already have been destroyed.
                with wave.open(str(path), 'wb') as audio:
                    audio.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                    audio.writeframes(struct.pack('<h', 32767) * frames)
                assert dsp.wav_info(path).frames == frames
            else:
                float_wave(path, samples, channels)
            if case == 'truncated':
                path.write_bytes(path.read_bytes()[:-4])
            if case != 'integer':
                with pytest.raises(ValueError):
                    dsp.wav_info(path)  # No global weakening of ordinary PCM16 admission.
            if case == 'cancel': stopped = True
            return json.dumps(dict(engine='musicgen',frames=frames-1 if case=='wrong_receipt' else frames,
                                   sample_rate=8000,channels=channels)).encode()
        conversions.append(command)
        result = subprocess.run([str(x) for x in command],capture_output=True,check=True,timeout=10)
        return result.stderr if kwargs.get('return_stderr') else result.stdout
    monkeypatch.setattr(music, '_run', run)
    args = dict(frame_count=8000,sample_rate=8000,mood='calm',tempo=90,seed=1,gain=.8 if case.startswith('overload') else .18,
                ffmpeg=binary,manifest=manifest,previous=None,cancelled=lambda:stopped)
    if case in ('mono','stereo','overload','overload-stereo'):
        music._render_musicgen_chunk(target, **args)
        assert len(conversions)==2
        info=dsp.wav_info(target)
        assert (info.frames,info.rate,info.channels)==(8000,8000,1)
        with wave.open(str(target),'rb') as audio:
            all_samples=struct.unpack('<8000h',audio.readframes(8000))
        samples=all_samples[:8]
        if case.startswith('overload'):
            from carr_library.audio.loudness_measurement import parse_loudnorm_input
            report = subprocess.run([binary, '-hide_banner','-nostdin','-i',str(target),'-af',
                'loudnorm=I=-18:TP=-1:LRA=11:print_format=json','-f','null','-'],
                capture_output=True,check=True,timeout=30).stderr
            peak = parse_loudnorm_input(report.decode('utf-8',errors='replace'))['true_peak_dbfs']
            assert peak is not None and peak <= -1.0
            assert not any(x in (-32768,32767) for x in all_samples)
        assert 0<samples[1]<samples[2]<samples[3]<32767
        assert -32768<samples[6]<samples[5]<samples[4]<0
        if case=='mono':
            expected=[0,.135,.225,.36,-.135,-.225,-.36,0]
            assert all(abs(actual/32768-wanted)<2/32768 for actual,wanted in zip(samples,expected))
    else:
        with pytest.raises(InterruptedError if case=='cancel' else ValueError,
                           match='integer fallback' if case == 'integer' else None):
            music._render_musicgen_chunk(target,**args)
        assert not conversions and not target.exists()
    assert not list(tmp_path.glob('.musicgen-*'))
