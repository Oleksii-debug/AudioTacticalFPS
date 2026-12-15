"""Synthetic runtime mutation; no model, native speech, or network required."""
import hashlib
from pathlib import Path
import shutil
import wave

import pytest
from carr_library.audio import engines


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def profile(tmp_path, monkeypatch):
    assets = {name: tmp_path / name for name in ('voice.onnx', 'voice.json', 'manifest.json', 'piper.exe', 'worker.py')}
    for name, path in assets.items():
        path.write_bytes(b'{"phoneme_type": "espeak", "audio": {"sample_rate": 16000}}' if name == 'voice.json' else name.encode())
    expected = {name: digest(assets[name]) for name in ('voice.onnx', 'voice.json', 'manifest.json')}

    class Manifest:
        settings = {'model': 'voice.onnx', 'config': 'voice.json', 'language': 'uk-UA'}
        model_id = 'synthetic'
        manifest_sha256 = expected['manifest.json']
        license = 'test only'
        revision = '1'
        root = tmp_path
        files = tuple(expected.items())

        @classmethod
        def load(cls, path, *, engine):
            assert engine == 'piper'
            return cls()

        def asset(self, name):
            return assets[name]

        def verify(self, *, cancelled):
            for name, sha in expected.items():
                if digest(assets[name]) != sha:
                    raise engines.ModelManifestError('Synthetic asset checksum mismatch: ' + name)

        def cache_identity(self):
            return {'manifest_sha256': self.manifest_sha256}

    monkeypatch.setattr(engines, 'LocalModelManifest', Manifest)
    return assets, Manifest


def make_engine(profile):
    assets, _ = profile
    return engines.PiperEngine(assets['piper.exe'], assets['manifest.json'])


@pytest.mark.parametrize('language', [None, True, 17, [], {}, '', 'Ukrainian', 'uk UA', 'uk/UA', 'uk\x00'])
def test_invalid_declared_language(profile, language):
    _, manifest = profile
    manifest.settings['language'] = language
    with pytest.raises(engines.ModelManifestError, match='language'):
        make_engine(profile)


@pytest.mark.parametrize('language', ['uk', 'uk-UA', 'en_US', 'eng'])
def test_valid_declared_language(profile, language):
    _, manifest = profile
    manifest.settings['language'] = language
    assert make_engine(profile).voices()[0].languages == (language,)


def test_discovery_cancellation_after_verification(profile):
    engine = make_engine(profile)
    state = {'cancelled': False}
    def verify(*, cancelled):
        state['cancelled'] = True
    engine._verify_assets = verify
    with pytest.raises(InterruptedError):
        engine.voices(cancelled=lambda: state['cancelled'])


def test_cache_cancellation_after_digest(profile, monkeypatch):
    engine = make_engine(profile)
    state = {'cancelled': False}
    def hash_file(path, *, cancelled):
        state['cancelled'] = True
        return digest(path)
    monkeypatch.setattr(engines, 'digest_file', hash_file)
    with pytest.raises(InterruptedError):
        engine.cache_identity(engine.voice_id, cancelled=lambda: state['cancelled'])


@pytest.mark.parametrize('change', ['voice.onnx', 'voice.json', 'manifest.json', 'piper.exe', 'worker.py', None])
@pytest.mark.parametrize('volume', [1, 0.5])
def test_runtime_mutation_before_publication(profile, monkeypatch, change, volume):
    assets, _ = profile
    engine = make_engine(profile)
    if change == 'worker.py':
        engine.module_worker = assets['worker.py']
    render_calls = []
    def render(command, *, output, **kwargs):
        render_calls.append(command)
        assert kwargs['data'] == 'Привіт, world!'.encode()
        if engine._windows_raw:
            assert '--output_raw' in command
            assert kwargs['pcm_rate'] == 16000
        else:
            assert '--output_file' in command
            assert 'pcm_rate' not in kwargs
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x10' * 160)
        if change:
            assets[change].write_bytes(b'changed runtime')
    monkeypatch.setattr(engines, '_run', render)
    # Controlled gain and publisher boundaries; assert real filesystem state.
    monkeypatch.setattr(engines, '_apply_pcm16_gain', lambda source, target, volume, cancelled: shutil.copyfile(source, target))
    monkeypatch.setattr(engines, '_publish', lambda source, target, *, cancelled: shutil.copyfile(source, target))
    target = assets['piper.exe'].parent / 'result.wav'
    if change:
        with pytest.raises((engines.ModelManifestError, engines.EngineUnavailable)):
            engine.synthesize('Привіт, world!', target, voice=engine.voice_id, language='uk', volume=volume)
        assert not target.exists()
    else:
        assert engine.synthesize('Привіт, world!', target, voice=engine.voice_id, language='uk', volume=volume) == target
        with wave.open(str(target), 'rb') as stream:
            assert stream.getnframes() == 160
    # A rejected mutation must actually reach the renderer; preflight refusal is not proof.
    assert len(render_calls) == 1
    assert not list(target.parent.glob('.speech-*'))


@pytest.mark.parametrize('language', ['en', 'ja-JP'])
def test_unsupported_language_never_starts_render(profile, monkeypatch, language):
    engine = make_engine(profile)
    monkeypatch.setattr(engines, '_run', lambda *args, **kwargs: pytest.fail('unexpected synthesis'))
    target = engine.binary.parent / 'result.wav'
    with pytest.raises(engines.EngineUnavailable, match='language'):
        engine.synthesize('Hello', target, voice=engine.voice_id, language=language)
    assert not target.exists()
