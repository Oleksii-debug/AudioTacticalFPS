"""Physical PCM reference admission; not acoustic cloning quality tests."""
from hashlib import sha256
from pathlib import Path
import random
import struct
import sys
import wave

import pytest
from carr_library.audio import kx47_omnivoice as omni, ffmpeg
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.runtime_settings import EngineProfileStore


def reference(path, frames, signal, metadata=False):
    if signal == 'silence':
        data = bytes(frames * 2)
    elif signal in ('first', 'last', 'middle'):
        data = bytearray(frames * 2)
        position = {'first': 0, 'last': frames - 1, 'middle': frames // 2}[signal]
        struct.pack_into('<h', data, position * 2, -1)
    elif signal == 'quiet':
        data = b'\x01\x00' * frames
    elif signal == 'clip-positive':
        data = b'\xff\x7f' * frames
    elif signal == 'clip-negative':
        data = b'\x00\x80' * frames
    elif signal == 'noise':
        data = random.Random(12).randbytes(frames * 2)
    else:
        data = b'\x11\x12' * frames
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(data)
    if metadata:
        # Nonzero bytes outside PCM cannot turn silence into audible speech.
        raw = path.read_bytes()
        tail = b'JUNK' + struct.pack('<I', 4) + b'ABCD'
        path.write_bytes(raw[:4] + struct.pack('<I', len(raw) + len(tail) - 8) + raw[8:] + tail)
    return path


@pytest.mark.parametrize('frames', [72000, 72001, 524289, 720000])
@pytest.mark.parametrize('metadata', [False, True])
def test_silence_rejected(tmp_path, frames, metadata):
    wav = reference(tmp_path / 'Тиша.wav', frames, 'silence', metadata)
    with pytest.raises(ValueError, match='silent'):
        omni._reference(wav)


@pytest.mark.parametrize('frames', [72000, 720000])
@pytest.mark.parametrize('signal', ['first', 'last', 'middle', 'quiet', 'clip-positive', 'clip-negative', 'noise', 'normal'])
def test_nonzero_pcm_policy_unchanged(tmp_path, frames, signal):
    wav = reference(tmp_path / 'reference.wav', frames, signal, True)
    before = sha256(wav.read_bytes()).digest()
    omni._reference(wav)
    assert sha256(wav.read_bytes()).digest() == before


@pytest.fixture
def toolkit(tmp_path, monkeypatch):
    root = tmp_path / 'toolkit'
    hashes = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (b'language_id\tname\nja\tJapanese\npl\tPolish\n'
               if component == omni._CATALOG else b'synthetic fixture')
        path.write_bytes(raw)
        hashes[component] = sha256(raw).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', hashes)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    return root


def prepare(tmp_path, toolkit, wav):
    return omni.prepare_profile(wav, 'Український референс.', toolkit, tmp_path / 'profile',
        name='Fixture', languages=['ja', 'pl'], device='CPU', authorized=True)


@pytest.mark.parametrize('frames', [72000, 720000])
def test_silence_never_publishes_profile(tmp_path, toolkit, frames):
    wav = reference(tmp_path / 'reference.wav', frames, 'silence')
    with pytest.raises(ValueError, match='silent'):
        prepare(tmp_path, toolkit, wav)
    assert not (tmp_path / 'profile').exists()
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


def test_legacy_silent_profile_rejected_even_with_matching_hashes(tmp_path, toolkit, monkeypatch):
    # Model a legacy manifest that was created when geometry was the only gate.
    wav = reference(tmp_path / 'reference.wav', 72000, 'silence')
    with monkeypatch.context() as legacy:
        legacy.setattr(omni, '_reference', lambda *args, **kwargs: None)
        path = prepare(tmp_path, toolkit, wav)
    manifest = LocalModelManifest.load(path)
    assert manifest.asset(omni._WAV).read_bytes() == wav.read_bytes()
    with pytest.raises(ValueError, match='silent'):
        omni.profile_parameters(manifest)
    library = tmp_path / 'library'
    library.mkdir()
    with pytest.raises(ValueError, match='silent'):
        EngineProfileStore(library).register(path)


def test_nonzero_profile_reopens(tmp_path, toolkit):
    wav = reference(tmp_path / 'reference.wav', 72000, 'normal')
    path = prepare(tmp_path, toolkit, wav)
    manifest = LocalModelManifest.load(path)
    assert omni.profile_parameters(manifest) == ('ja', 'pl')
    library = tmp_path / 'library'
    library.mkdir()
    registered = EngineProfileStore(library).register(path)
    reopened = EngineProfileStore(library)
    assert reopened.review(registered.id).manifest.manifest_sha256 == manifest.manifest_sha256


def test_peak_scan_cancellation_is_speech_cancellation(tmp_path, monkeypatch):
    wav = reference(tmp_path / 'reference.wav', 720000, 'normal')
    scan = ffmpeg.measure_peak
    stopped = False
    def cancel_inside_scan(path, *, cancelled):
        nonlocal stopped
        stopped = True
        return scan(path, cancelled=cancelled)
    monkeypatch.setattr(ffmpeg, 'measure_peak', cancel_inside_scan)
    with pytest.raises(InterruptedError):
        omni._reference(wav, cancelled=lambda: stopped)


def test_same_size_swap_between_geometry_and_peak(tmp_path, monkeypatch):
    wav = reference(tmp_path / 'reference.wav', 72000, 'normal')
    alternate = reference(tmp_path / 'alternate.wav', 72000, 'quiet')
    scan = ffmpeg.measure_peak
    def swap(path, *, cancelled):
        attempted.append(True)
        if sys.platform == 'win32':
            # Native retained read handle must deny the same replacement attempt.
            with pytest.raises(PermissionError) as denied:
                alternate.replace(path)
            assert denied.value.winerror in (5, 32)
        else:
            alternate.replace(path)
        return scan(path, cancelled=cancelled)
    attempted = []
    before = wav.read_bytes()
    replacement = alternate.read_bytes()
    monkeypatch.setattr(ffmpeg, 'measure_peak', swap)
    if sys.platform == 'win32':
        omni._reference(wav)
        assert wav.read_bytes() == before and alternate.read_bytes() == replacement
    else:
        with pytest.raises(RuntimeError, match='changed'):
            omni._reference(wav)
        assert wav.read_bytes() == replacement and not alternate.exists()
    assert attempted == [True]


@pytest.mark.parametrize('frames', [71999, 720001])
def test_reference_duration_outside_limits(tmp_path, frames):
    wav = reference(tmp_path / 'reference.wav', frames, 'normal')
    with pytest.raises(ValueError, match='3–30 second'):
        omni._reference(wav)
