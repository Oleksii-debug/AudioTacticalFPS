"""Exercise the local contour admission boundary, not Praat inference."""
import hashlib
import json
from pathlib import Path
import shutil
import wave

import pytest

from carr_library.audio import voiceworkshop_contour as contour
from carr_library import progress


def wav(path, value, frames=24000):
    with path.open('wb') as raw, wave.open(raw, 'wb') as out:
        out.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        out.writeframes(value.to_bytes(2, 'little', signed=True) * frames)
    return path.read_bytes()


@pytest.fixture
def take(tmp_path, monkeypatch):
    source, output = tmp_path / 'референс.wav', tmp_path / 'дубль.wav'
    original = wav(source, 1200)
    calls = []
    monkeypatch.setattr(contour, '_workshop_assets', lambda *args: ('source', 'python', 'decoder'))
    monkeypatch.setattr(contour, '_workshop_fingerprint', lambda *args: ('binary', 'decoder'))
    monkeypatch.setattr(progress, 'report_progress', lambda **kwargs: None)

    def worker(_worker, _assets, request, result, **kwargs):
        item, = json.loads(request.read_bytes())
        calls.append(item)
        shutil.copyfile(item['audio_path'], result)

    monkeypatch.setattr(contour, '_run_workshop', worker)

    def render(**kwargs):
        return contour.render_dialogue_contour(source, tmp_path, output, [0, 1, -1],
            ffmpeg=None, expected_sha256=hashlib.sha256(original).hexdigest(), **kwargs)

    return source, output, original, calls, worker, render


def rejected(take):
    source, output, original, *_ = take
    assert source.read_bytes() == original
    assert not output.exists()
    assert not list(source.parent.glob('.voice-contour-*'))


@pytest.mark.parametrize('fault', ['pitch', 'path', 'trailing'])
def test_changed_request_at_progress(take, monkeypatch, fault):
    source, _, _, calls, _, render = take

    def alter(**kwargs):
        request, = source.parent.glob('.voice-contour-*/dialogue-input.json')
        rows = json.loads(request.read_bytes())
        if fault == 'pitch':
            rows[0]['semitones'] = [6, 6, 6]
        if fault == 'path':
            rows[0]['audio_path'] = str(source)
        payload = json.dumps(rows).encode()
        request.write_bytes(payload + (b' ' if fault == 'trailing' else b''))

    monkeypatch.setattr(progress, 'report_progress', alter)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        render()
    assert not calls
    rejected(take)


@pytest.mark.parametrize('target', ['request', 'audio'])
@pytest.mark.parametrize('restore', [True, False])
def test_stage_mutation_during_worker(take, monkeypatch, target, restore):
    _, _, _, _, worker, render = take

    def alter(*args, **kwargs):
        request = args[2]
        path = request if target == 'request' else Path(json.loads(request.read_bytes())[0]['audio_path'])
        initial = path.read_bytes()
        try:
            if target == 'audio':
                wav(path, 3200)
            else:
                rows = json.loads(initial)
                rows[0]['semitones'] = [6, 6, 6]
                path.write_bytes(json.dumps(rows).encode())
            worker(*args, **kwargs)
        finally:
            if restore:
                path.write_bytes(initial)

    monkeypatch.setattr(contour, '_run_workshop', alter)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        render()
    rejected(take)


@pytest.mark.parametrize('frames', [23999, 24000, 24001])
def test_silent_shaped_take_rejected(take, monkeypatch, frames):
    *_, worker, render = take

    def silent(*args, **kwargs):
        worker(*args, **kwargs)
        wav(args[3], 0, frames)

    monkeypatch.setattr(contour, '_run_workshop', silent)
    with pytest.raises(ValueError, match='silent'):
        render()
    rejected(take)


@pytest.mark.parametrize('restore', [True, False])
def test_output_changed_after_geometry_review(take, monkeypatch, restore):
    *_, render = take
    info = contour.wav_info

    def alter(path, **kwargs):
        value = info(path, **kwargs)
        initial = path.read_bytes()
        wav(path, 3200)
        if restore:
            path.write_bytes(initial)
        return value

    monkeypatch.setattr(contour, 'wav_info', alter)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        render()
    rejected(take)


@pytest.mark.parametrize('frames', [23999, 24000, 24001])
@pytest.mark.parametrize('value', [-32768, 1, 32767])
def test_nonzero_take_keeps_one_frame_tolerance(take, monkeypatch, frames, value):
    source, output, original, _, worker, render = take

    def valid(*args, **kwargs):
        worker(*args, **kwargs)
        wav(args[3], value, frames)

    monkeypatch.setattr(contour, '_run_workshop', valid)
    info = render()
    assert (info.rate, info.channels, info.frames) == (24000, 1, frames)
    assert source.read_bytes() == original
    with wave.open(str(output), 'rb') as clip:
        assert clip.readframes(frames) == value.to_bytes(2, 'little', signed=True) * frames
    assert not list(source.parent.glob('.voice-contour-*'))
