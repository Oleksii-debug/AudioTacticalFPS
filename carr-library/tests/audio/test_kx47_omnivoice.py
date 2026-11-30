from hashlib import sha256
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.engines import EngineUnavailable
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry


def write_wave(path, *, seconds=3, rate=24000):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * rate * seconds)


@pytest.fixture
def enrolled(tmp_path, monkeypatch):
    toolkit, library = tmp_path / 'toolkit', tmp_path / 'library'
    toolkit.mkdir()
    library.mkdir()
    hashes = {}
    for name in omni._ASSETS:
        path = toolkit / name
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = (b'language_id\tlanguage_name\nja\tJapanese\npl\tPolish\n'
                   if name == omni._CATALOG else b'reviewed fixture bytes')
        path.write_bytes(payload)
        hashes[name] = sha256(payload).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', hashes)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable))
    wav = tmp_path / 'reference.wav'
    write_wave(wav)
    manifest = omni.prepare_profile(wav, 'Private exact transcript.', toolkit, tmp_path / 'profile',
        name='Private profile name', languages=('ja', 'pl'), device='CPU', authorized=True)
    store = EngineProfileStore(library)
    profile = store.register(manifest)
    registry = configured_voice_registry(library)
    return registry, ('local-' + profile.id + ':voice'), toolkit


def test_omnivoice_registers_a_single_voice_and_routes_both_explicit_languages(enrolled, tmp_path, monkeypatch):
    registry, voice, _ = enrolled
    available = next(entry for entry in registry.voices() if entry.id == voice)
    assert available.languages == ('ja', 'pl')
    assert registry.segment_limit(voice) == 400
    identity = registry.cache_identity(voice)
    assert 'Private' not in str(identity)
    assert str(tmp_path) not in str(identity)
    calls = []

    def worker(command, *, data, cwd, env, output, **kwargs):
        assert command[1:4] == ['-I', '-B', '-c']
        assert (cwd / 'sample.txt').read_text() == 'Private exact transcript.'
        assert (cwd / 'sample.wav').is_file()
        assert env['HF_HUB_OFFLINE'] == '1'
        calls.append((command[-3], data.decode('utf-8')))
        write_wave(output, seconds=1)

    monkeypatch.setattr(omni, '_run', worker)
    registry.synthesize('今日は。', tmp_path / 'ja.wav', voice=voice, language='ja')
    registry.synthesize('Dzień dobry.', tmp_path / 'pl.wav', voice=voice, language='pl', volume=.5)
    assert calls == [('ja', '今日は。'), ('pl', 'Dzień dobry.')]
    with pytest.raises(EngineUnavailable, match='explicit language'):
        registry.synthesize('Hello.', tmp_path / 'unsupported.wav', voice=voice, language='en')
    with pytest.raises(ValueError, match='400'):
        registry.synthesize('x' * 401, tmp_path / 'long.wav', voice=voice, language='ja')
    assert not (tmp_path / 'unsupported.wav').exists()
    assert not (tmp_path / 'long.wav').exists()


def test_omnivoice_rejects_runtime_mutation_and_does_not_publish_a_cancelled_take(enrolled, tmp_path, monkeypatch):
    registry, voice, toolkit = enrolled
    original = registry.cache_identity(voice)

    def interrupted(command, *, output, **kwargs):
        write_wave(output, seconds=1)
        raise InterruptedError('Cancelled fixture worker')

    target = tmp_path / 'cancelled.wav'
    monkeypatch.setattr(omni, '_run', interrupted)
    with pytest.raises(InterruptedError, match='Cancelled'):
        registry.synthesize('Cześć.', target, voice=voice, language='pl')
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))
    (toolkit / omni._SCRIPT).write_bytes(b'changed loader')
    with pytest.raises(ModelManifestError, match='file changed'):
        registry.cache_identity(voice)
    assert original['engine'] == 'kx47-omnivoice'
