"""Bind pitch shaping to reviewed PCM, independent of optional Praat inference."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import wave

import pytest

from carr_library.audio import voiceworkshop_contour as contour
from carr_library import progress


def _wav(path, value, frames=24000):
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        out.writeframes(value.to_bytes(2, 'little', signed=True) * frames)
    return path.read_bytes()


@pytest.fixture
def case(tmp_path, monkeypatch):
    source = tmp_path / 'референс.wav'
    destination = tmp_path / 'дубль.wav'
    original = _wav(source, 1200)
    replacement = _wav(tmp_path / 'other.wav', 3100)
    calls = []
    monkeypatch.setattr(contour, '_workshop_assets', lambda *args: ('source', 'python', 'decoder'))
    monkeypatch.setattr(contour, '_workshop_fingerprint', lambda *args: ('binary', 'decoder'))
    monkeypatch.setattr(progress, 'report_progress', lambda **kwargs: None)

    def worker(_worker, _assets, request, output, **kwargs):
        item, = json.loads(request.read_bytes())
        path = Path(item['audio_path'])
        calls.append(path)
        assert item['semitones'] == [0, 1, -1]
        shutil.copyfile(path, output)

    monkeypatch.setattr(contour, '_run_workshop', worker)

    def render(**kwargs):
        return contour.render_dialogue_contour(source, tmp_path, destination, [0, 1, -1],
                                               ffmpeg=None, **kwargs)

    return source, destination, original, replacement, calls, worker, render


def test_worker_gets_private_reviewed_wav_and_cleanup(case):
    source, destination, original, _, calls, _, render = case
    info = render(expected_sha256=hashlib.sha256(original).hexdigest())
    assert (info.rate, info.channels, info.frames) == (24000, 1, 24000)
    assert source.read_bytes() == destination.read_bytes() == original
    assert len(calls) == 1 and calls[0] != source
    assert not calls[0].exists()
    assert not list(source.parent.glob('.voice-contour-*'))


def test_transient_source_substitution_does_not_change_take(case, monkeypatch):
    source, destination, original, replacement, _, worker, render = case
    monkeypatch.setattr(progress, 'report_progress', lambda **kwargs: source.write_bytes(replacement))

    def swap_back(*args, **kwargs):
        worker(*args, **kwargs)
        source.write_bytes(original)

    monkeypatch.setattr(contour, '_run_workshop', swap_back)
    render()
    assert source.read_bytes() == original
    assert hashlib.sha256(destination.read_bytes()).digest() == hashlib.sha256(original).digest()


def test_source_changed_before_copy_is_rejected(case, monkeypatch):
    source, destination, original, replacement, calls, worker, render = case
    monkeypatch.setattr(contour, '_workshop_assets', lambda *args: (source.write_bytes(replacement), 'python', 'decoder'))

    def swap_back(*args, **kwargs):
        worker(*args, **kwargs)
        source.write_bytes(original)

    monkeypatch.setattr(contour, '_run_workshop', swap_back)
    with pytest.raises(ValueError, match='changed before private contour staging'):
        render()
    assert not calls and not destination.exists()
    assert source.read_bytes() == replacement
    assert not list(source.parent.glob('.voice-contour-*'))


def test_staged_wav_changed_before_dispatch_is_rejected(case, monkeypatch):
    source, destination, _, replacement, calls, _, render = case

    def replace_stage(**kwargs):
        for path in source.parent.glob('.voice-contour-*/source.wav'):
            path.write_bytes(replacement)

    monkeypatch.setattr(progress, 'report_progress', replace_stage)
    with pytest.raises(ValueError, match='staged dialogue take'):
        render()
    assert not calls and not destination.exists()
    assert not list(source.parent.glob('.voice-contour-*'))


def test_staged_wav_changed_after_dispatch_is_rejected(case, monkeypatch):
    source, destination, _, replacement, calls, worker, render = case

    def replace_stage(*args, **kwargs):
        worker(*args, **kwargs)
        if calls[-1] != source:
            calls[-1].write_bytes(replacement)

    monkeypatch.setattr(contour, '_run_workshop', replace_stage)
    # Windows denies writes while the verified reader owns the file;
    # POSIX detects the changed bytes before publication.
    if os.name == 'nt':
        with pytest.raises(PermissionError):
            render()
    else:
        with pytest.raises(ValueError, match='verified line timing and identity'):
            render()
    assert len(calls) == 1 and not destination.exists()
    assert not list(source.parent.glob('.voice-contour-*'))


def test_initial_stop_precedes_reference_read(case, monkeypatch):
    source, destination, _, _, calls, _, render = case
    source.unlink()
    with pytest.raises(InterruptedError):
        render(cancelled=lambda: True)
    assert not calls and not destination.exists()


def test_stop_at_progress_prevents_child_dispatch(case, monkeypatch):
    source, destination, _, _, calls, _, render = case
    stopped = False

    def stop(**kwargs):
        nonlocal stopped
        stopped = True

    monkeypatch.setattr(progress, 'report_progress', stop)
    with pytest.raises(InterruptedError):
        render(cancelled=lambda: stopped)
    assert not calls and not destination.exists()
    assert not list(source.parent.glob('.voice-contour-*'))


def test_persistent_source_change_is_rejected(case, monkeypatch):
    source, destination, _, replacement, calls, worker, render = case

    def replace_source(*args, **kwargs):
        worker(*args, **kwargs)
        source.write_bytes(replacement)

    monkeypatch.setattr(contour, '_run_workshop', replace_source)
    with pytest.raises(ValueError, match='verified line timing and identity'):
        render()
    assert len(calls) == 1 and not destination.exists()


def test_bad_output_geometry_is_rejected(case, monkeypatch):
    _, destination, _, _, calls, worker, render = case

    def wrong_frames(*args, **kwargs):
        worker(*args, **kwargs)
        _wav(args[3], 1200, frames=23990)

    monkeypatch.setattr(contour, '_run_workshop', wrong_frames)
    with pytest.raises(ValueError, match='verified line timing and identity'):
        render()
    assert len(calls) == 1 and not destination.exists()


def test_wrong_retained_hash_is_rejected(case):
    _, destination, _, _, calls, _, render = case
    with pytest.raises(ValueError, match='retained audio bytes'):
        render(expected_sha256='0' * 64)
    assert not calls and not destination.exists()


def test_existing_destination_is_not_overwritten(case):
    _, destination, _, replacement, calls, _, render = case
    destination.write_bytes(replacement)
    with pytest.raises(FileExistsError):
        render()
    assert not calls and destination.read_bytes() == replacement
