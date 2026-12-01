"""Synthetic stages, actual file operations; no native inference."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import sys
import wave
import pytest
from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import ModelManifestError


def wav(path, amplitude=1000, frames=72000):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(amplitude.to_bytes(2, 'little', signed=True) * frames)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / 'runtime'
    pins = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        content = b'language_id\tname\nja\tJapanese\npl\tPolish\n' if component == omni._CATALOG else b'fixture'
        path.write_bytes(content)
        pins[component] = sha256(content).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', pins)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    source = tmp_path / 'reference.wav'
    wav(source)
    return source, root


def prepare(source, root, target):
    return omni.prepare_profile(source, 'Український текст.', root, target, name='Synthetic',
        languages=['ja', 'pl'], device='CPU', authorized=True, return_manifest_sha=True)


def alter(path, restore):
    data = path.read_bytes()
    changed = data[:-1] + bytes([data[-1] ^ 1])
    path.write_bytes(changed)
    if restore:
        path.write_bytes(data)


@pytest.mark.parametrize('name', ['sample.wav', 'sample.txt', 'manifest.json'])
@pytest.mark.parametrize('restore', [False, True])
def test_prepare_rejects_stage_mutation_at_runtime_exit(tmp_path, setup, monkeypatch, name, restore):
    source, root = setup
    original = omni._runtime
    @contextmanager
    def runtime(*args, **kwargs):
        with original(*args, **kwargs) as result:
            yield result
        stage = next(tmp_path.glob('.omnivoice-profile-*/profile'))
        alter(stage / name, restore)
    monkeypatch.setattr(omni, '_runtime', runtime)
    target = tmp_path / 'profile'
    with pytest.raises((ModelManifestError, RuntimeError, OSError)):
        prepare(source, root, target)
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('name', ['sample.wav', 'sample.txt', 'manifest.json'])
def test_prepare_rejects_wrong_stage_before_seal(tmp_path, setup, monkeypatch, name):
    source, root = setup
    original = omni.atomic_json
    def atomic(path, value):
        original(path, value)
        alter(path.parent / name, False)
    monkeypatch.setattr(omni, 'atomic_json', atomic)
    target = tmp_path / 'profile'
    with pytest.raises(ModelManifestError):
        prepare(source, root, target)
    assert not target.exists()


@pytest.fixture
def engine_setup(tmp_path, setup, monkeypatch):
    from carr_library.runtime_settings import EngineProfileStore
    source, root = setup
    path, receipt = prepare(source, root, tmp_path / 'profile')
    library = tmp_path / 'library'; library.mkdir()
    store = EngineProfileStore(library)
    row = store.register(path, expected_sha256=receipt)
    engine = omni.OmniVoiceEngine(store, row)
    def run(args, *, output, **kwargs):
        wav(output, frames=240)
    monkeypatch.setattr(omni, '_run', run)
    return engine, source, root


@pytest.mark.parametrize('language,text', [('ja','日本語'), ('pl','Polski')])
@pytest.mark.parametrize('name', ['sample.wav', 'sample.txt'])
def test_render_rejects_preworker_stage_substitution(tmp_path, engine_setup, monkeypatch, language, text, name):
    engine, _, _ = engine_setup
    original = omni._runtime
    launched, injected = [], []
    @contextmanager
    def runtime(*args, **kwargs):
        with original(*args, **kwargs) as result:
            stage = next(tmp_path.glob('.omnivoice-render-*'), None)
            if stage is not None and not injected:
                injected.append(True)
                alter(stage / name, False)
            yield result
    monkeypatch.setattr(omni, '_runtime', runtime)
    original_run = omni._run
    def run(*args, **kwargs):
        launched.append(True)
        original_run(*args, **kwargs)
    monkeypatch.setattr(omni, '_run', run)
    output = tmp_path / 'take.wav'
    with pytest.raises((ModelManifestError, RuntimeError, OSError)):
        engine.synthesize(text, output, voice=engine.voice_id, language=language)
    assert injected == [True] and not launched and not output.exists()


@pytest.mark.parametrize('name,volume', [('sample.wav',1),('sample.txt',1),('speech.wav',1),('speech.wav',.5),('gain.wav',.5)])
@pytest.mark.parametrize('restore', [False, True])
def test_render_rejects_stage_mutation_at_runtime_exit(tmp_path, engine_setup, monkeypatch, name, volume, restore):
    engine, _, _ = engine_setup
    original = omni._runtime
    injected = []
    @contextmanager
    def runtime(*args, **kwargs):
        with original(*args, **kwargs) as result:
            yield result
        stage = next(tmp_path.glob('.omnivoice-render-*'), None)
        if stage is not None and (stage / name).is_file() and (stage / 'speech.wav').is_file() and not injected:
            injected.append(True)
            alter(stage / name, restore)
    monkeypatch.setattr(omni, '_runtime', runtime)
    target = tmp_path / 'take.wav'
    with pytest.raises((ModelManifestError, RuntimeError, OSError)):
        engine.synthesize('Polski', target, voice=engine.voice_id, language='pl', volume=volume)
    assert injected == [True] and not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('volume', [0,.5,1])
def test_silent_worker_file_rejected_even_when_user_requests_mute(tmp_path, engine_setup, monkeypatch, volume):
    engine, _, _ = engine_setup
    monkeypatch.setattr(omni, '_run', lambda args, *, output, **kwargs: wav(output, amplitude=0, frames=240))
    target = tmp_path / 'take.wav'
    with pytest.raises(ModelManifestError, match='silent PCM'):
        engine.synthesize('Polski', target, voice=engine.voice_id, language='pl', volume=volume)
    assert not target.exists()


@pytest.mark.parametrize('volume', [0,.5,1])
@pytest.mark.parametrize('language,text', [('ja','日本語'), ('pl','Polski')])
def test_clean_render_preserves_user_gain_and_reference(tmp_path, engine_setup, volume, language, text):
    engine, source, _ = engine_setup
    original = source.read_bytes()
    target = tmp_path / 'take.wav'
    assert engine.synthesize(text, target, voice=engine.voice_id, language=language, volume=volume) == target
    with wave.open(str(target), 'rb') as stream:
        assert stream.getnframes() == 240
        assert int.from_bytes(stream.readframes(1), 'little', signed=True) == 1000 * volume
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('.omnivoice-render-*'))
