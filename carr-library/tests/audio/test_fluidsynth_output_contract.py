import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import music

GOOD = b'{"engine":"fluidsynth","runtime_version":"2.4.4"}'


def run_library(monkeypatch, tmp_path, *, receipt=GOOD, frames=128, rate=16000,
                channels=2, cancel_after=False, missing=False, requested_frames=101):
    calls = []
    stopped = False
    manifest = SimpleNamespace(settings={'backend':'library', 'runtime_version':'2.4.4',
        'soundfont':'sound.sf2', 'library':'fluid.dll'}, asset=lambda name: tmp_path / name)
    def run(command, *, data, cwd, **kwargs):
        nonlocal stopped
        request = json.loads(data)
        assert request['frames'] == requested_frames and request['sample_rate'] == 16000
        if not missing:
            with wave.open(request['output'], 'wb') as audio:
                audio.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
                audio.writeframes(b'\x00' * (2 * channels * frames))
        stopped = cancel_after
        return receipt
    monkeypatch.setattr(music, '_run', run)
    monkeypatch.setattr(music, '_write_midi', lambda *args, **kwargs: None)
    monkeypatch.setattr(music, '_stage_budget', lambda stage, cancelled: cancelled())
    monkeypatch.setattr(music, 'offline_environment', lambda: {})
    monkeypatch.setattr(music, '_convert_music_chunk', lambda *args, **kwargs: calls.append(kwargs))
    music._render_fluidsynth_chunk(tmp_path / 'cue.wav', first_bar=0, start_frame=0,
        frame_count=requested_frames, sample_rate=16000, tempo=120, mood='calm', seed=1,
        gain=.18, ffmpeg='ffmpeg', manifest=manifest, cancelled=lambda: stopped)
    return calls


@pytest.mark.parametrize('frames,requested', [(64,1),(64,64),(128,65),(128,101),(128,128),(192,129)])
def test_exact_library_blocks(monkeypatch, tmp_path, frames, requested):
    assert len(run_library(monkeypatch, tmp_path, frames=frames, requested_frames=requested)) == 1
    assert not list(tmp_path.glob('.fluidsynth-*'))


@pytest.mark.parametrize('receipt', [
    b'{"engine":"other","engine":"fluidsynth","runtime_version":"2.4.4"}',
    b'{"engine":"fluidsynth","runtime_version":"0.0.0","runtime_version":"2.4.4"}',
    GOOD + b' ' * 1024, GOOD.decode(), b'not json', b'[]', b'null',
    b'{"engine":"fluidsynth","runtime_version":"2.4.5"}',
    b'{"engine":"fluidsynth","runtime_version":"2.4.4","extra":1}',
])
def test_receipt_rejected_before_conversion(monkeypatch, tmp_path, receipt):
    with pytest.raises(ValueError, match='Invalid FluidSynth worker receipt'):
        run_library(monkeypatch, tmp_path, receipt=receipt)
    assert not list(tmp_path.glob('.fluidsynth-*'))


@pytest.mark.parametrize('geometry', [{'frames':64}, {'frames':101}, {'frames':127},
    {'frames':129}, {'frames':192}, {'rate':24000}, {'channels':1}])
def test_wrong_pcm_rejected_before_conversion(monkeypatch, tmp_path, geometry):
    with pytest.raises(ValueError, match='PCM block geometry'):
        run_library(monkeypatch, tmp_path, **geometry)
    assert not list(tmp_path.glob('.fluidsynth-*'))


@pytest.mark.parametrize('receipt', [GOOD, b'broken'])
def test_cancellation_precedes_validation(monkeypatch, tmp_path, receipt):
    with pytest.raises(InterruptedError):
        run_library(monkeypatch, tmp_path, receipt=receipt, cancel_after=True)
    assert not list(tmp_path.glob('.fluidsynth-*'))


def test_missing_worker_output_is_not_accepted(monkeypatch, tmp_path):
    with pytest.raises((ValueError, OSError)):
        run_library(monkeypatch, tmp_path, missing=True)
