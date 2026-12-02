"""Profile review must retain the caller cancellation across registry boundaries."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sys
import wave

import pytest
from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.runtime_settings import EngineProfileStore


@pytest.fixture
def registered(tmp_path, monkeypatch):
    root = tmp_path / 'runtime'
    root.mkdir()
    pins = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (b'language_id\tname\nja\tJapanese\npl\tPolish\n'
               if component == omni._CATALOG else b'synthetic fixture')
        path.write_bytes(raw)
        pins[component] = sha256(raw).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', pins)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    recording = tmp_path / 'reference.wav'
    with wave.open(str(recording), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * 72000)
    path = omni.prepare_profile(recording, 'Український референс.', root,
                                tmp_path / 'profile', name='Fixture', languages=['ja', 'pl'],
                                device='CPU', authorized=True)
    library = tmp_path / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    profile = store.register(path)
    return store, profile, LocalModelManifest.load(path)


def test_early_cancel_does_not_inspect_manifest():
    with pytest.raises(InterruptedError):
        omni.profile_parameters(None, cancelled=lambda: True)


def test_cancel_after_registry_admission(registered, monkeypatch):
    store, profile, _ = registered
    engine = omni.OmniVoiceEngine(store, profile)
    original = store.admit
    stopped = False

    def admit(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        stopped = True
        return result

    monkeypatch.setattr(store, 'admit', admit)
    with pytest.raises(InterruptedError):
        engine.voices(cancelled=lambda: stopped)


def test_cancel_during_registry_reference_review(registered, monkeypatch):
    store, profile, _ = registered
    original = omni._wave_info
    stopped = False
    observed = []

    def measure(path, *, cancelled=lambda: False):
        nonlocal stopped
        stopped = True
        observed.append(cancelled())
        return original(path, cancelled=cancelled)

    monkeypatch.setattr(omni, '_wave_info', measure)
    with pytest.raises(InterruptedError):
        store.review(profile.id, cancelled=lambda: stopped)
    assert observed == [True]


def test_cancel_after_transcript_read(registered, monkeypatch):
    _, _, manifest = registered
    original = omni.verified_reader
    stopped = False

    @contextmanager
    def reader(path, **kwargs):
        nonlocal stopped
        with original(path, **kwargs) as stream:
            yield stream
        if path.name == omni._TRANSCRIPT:
            stopped = True

    monkeypatch.setattr(omni, 'verified_reader', reader)
    with pytest.raises(InterruptedError):
        omni.profile_parameters(manifest, cancelled=lambda: stopped)
