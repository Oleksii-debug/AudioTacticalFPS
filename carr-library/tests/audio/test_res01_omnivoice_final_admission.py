"""Admission and publication regressions for the current OmniVoice ABI."""
from hashlib import sha256
from pathlib import Path
import sys
import wave
from types import SimpleNamespace

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


def _wav(path, frames=72000, rate=24000, channels=1):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * frames * channels)


@pytest.fixture
def voice(tmp_path, monkeypatch):
    root = tmp_path / 'runtime'
    root.mkdir()
    hashes = {}
    for name in omni._ASSETS:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (b'language_id\tlanguage_name\nja\tJapanese\npl\tPolish\n'
               if name == omni._CATALOG else b'reviewed synthetic component')
        path.write_bytes(raw)
        hashes[name] = sha256(raw).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', hashes)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    private_root = tmp_path / 'приватний-профіль'
    private_root.mkdir()
    recording = private_root / omni._WAV
    _wav(recording)
    transcript = private_root / omni._TRANSCRIPT
    transcript.write_text('Синтетичний текст.', encoding='utf-8')
    settings = {'toolkit_root': str(root), 'device': 'CPU',
                'interpreter_sha256': sha256(Path(sys.executable).read_bytes()).hexdigest(),
                'runtime': omni.digest(omni._ASSETS), 'owner_authorized': True,
                'profile_format': 2, 'languages': ['pl', 'ja']}
    files = {omni._WAV: sha256(recording.read_bytes()).hexdigest(),
             omni._TRANSCRIPT: sha256(transcript.read_bytes()).hexdigest()}
    manifest_path = private_root / 'manifest.json'
    omni.atomic_json(manifest_path, dict(
        schema_version=1, engine=omni.ENGINE, model_id='Synthetic',
        revision=omni.digest({'files': files, 'settings': settings}),
        files=files, settings=settings,
        license='Reviewed synthetic fixture; personal noncommercial use',
        license_accepted=True, trusted_weights=True, personal_noncommercial=True))
    manifest = LocalModelManifest.load(manifest_path, engine=omni.ENGINE)
    profile = SimpleNamespace(id='fixture', name='Synthetic', enabled=True,
                              engine=omni.ENGINE, manifest_sha256=manifest.manifest_sha256)
    store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda profile_id: profile))
    engine = omni.OmniVoiceEngine(store, profile)
    monkeypatch.setattr(engine, '_selected', lambda *args: (manifest, ('pl', 'ja')))
    monkeypatch.setattr(omni, '_run', lambda *args, output, **kwargs: _wav(output, 24000))
    return engine, root, recording


@pytest.mark.parametrize('code', ['sK', 'uK', 'en-Kr', 'en-K123'])
def test_non_ascii_locale_rejected(code):
    with pytest.raises(ValueError):
        omni._language(code)


@pytest.mark.parametrize('code,expected', [('uk', 'uk'), ('PL', 'pl'), ('EN_US', 'en-us'), ('zh-Hant', 'zh-hant')])
def test_locale_compatible(code, expected):
    assert omni._language(code) == expected


@pytest.mark.parametrize('frames,rate,channels,valid', [
    (71999, 24000, 1, False), (72000, 24000, 1, True),
    (720000, 24000, 1, True), (720001, 24000, 1, False),
    (72000, 22050, 1, False), (72000, 24000, 2, False)])
def test_reference_geometry(tmp_path, frames, rate, channels, valid):
    path = tmp_path / 'reference.wav'
    _wav(path, frames, rate, channels)
    if valid:
        omni._reference(path)
    else:
        with pytest.raises(ValueError):
            omni._reference(path)


def test_reference_cancel(tmp_path):
    with pytest.raises(InterruptedError):
        omni._reference(tmp_path / 'absent.wav', cancelled=lambda: True)


@pytest.mark.parametrize('frames,rate,channels', [
    (24000, 22050, 1), (24000, 24000, 2), (2880001, 24000, 1)])
def test_wrong_worker_geometry(voice, tmp_path, monkeypatch, frames, rate, channels):
    engine, _, _ = voice
    monkeypatch.setattr(omni, '_run', lambda *args, output, **kwargs: _wav(output, frames, rate, channels))
    target = tmp_path / 'out.wav'
    with pytest.raises(ModelManifestError, match='geometry'):
        engine.synthesize('test', target, voice=engine.voice_id, language='pl')
    assert not target.exists()


@pytest.mark.parametrize('frames,rate,channels', [
    (23999, 24000, 1), (24000, 16000, 1), (24000, 24000, 2)])
def test_gain_geometry(voice, tmp_path, monkeypatch, frames, rate, channels):
    engine, _, _ = voice
    monkeypatch.setattr(omni, '_apply_pcm16_gain',
                        lambda src, target, *args: _wav(target, frames, rate, channels))
    target = tmp_path / 'gain.wav'
    with pytest.raises(ModelManifestError, match='geometry'):
        engine.synthesize('test', target, voice=engine.voice_id, language='pl', volume=.5)
    assert not target.exists()


def test_runtime_mutation_during_gain(voice, tmp_path, monkeypatch):
    engine, root, _ = voice
    def gain(src, target, *args):
        _wav(target, 24000)
        (root / omni._SCRIPT).write_bytes(b'modified')
    monkeypatch.setattr(omni, '_apply_pcm16_gain', gain)
    target = tmp_path / 'out.wav'
    # Windows refuses the write while verified_reader holds its read handle;
    # POSIX detects the changed identity when the context exits.
    with pytest.raises((RuntimeError, OSError, ModelManifestError)):
        engine.synthesize('test', target, voice=engine.voice_id, language='ja', volume=.5)
    assert not target.exists()


def test_runtime_mutation_during_registration(voice, tmp_path, monkeypatch):
    _, root, recording = voice
    original = omni.atomic_json
    def save(path, value):
        original(path, value)
        (root / omni._SCRIPT).write_bytes(b'modified')
    monkeypatch.setattr(omni, 'atomic_json', save)
    target = tmp_path / 'private-profile'
    with pytest.raises((RuntimeError, OSError, ModelManifestError)):
        omni.prepare_profile(recording, 'Текст', root, target, name='Synthetic',
                             languages=['pl'], device='CPU', authorized=True)
    assert not target.exists()


@pytest.mark.parametrize('volume', [0, .5, 1])
@pytest.mark.parametrize('language', ['pl', 'ja'])
def test_valid_two_language_routes(voice, tmp_path, volume, language):
    engine, _, _ = voice
    target = tmp_path / 'out.wav'
    assert engine.synthesize('Контроль', target, voice=engine.voice_id,
                             language=language, volume=volume) == target
    assert omni._wave_info(target)['frames'] == 24000


def test_early_synthesis_cancel(voice, tmp_path, monkeypatch):
    engine, _, _ = voice
    monkeypatch.setattr(engine, '_selected', lambda *args: pytest.fail('must not inspect after Stop'))
    with pytest.raises(InterruptedError):
        engine.synthesize('test', tmp_path / 'out.wav', voice=engine.voice_id, cancelled=lambda: True)


def test_early_prepare_cancel(voice, tmp_path, monkeypatch):
    _, root, recording = voice
    monkeypatch.setattr(omni, 'local_path', lambda *args, **kwargs: pytest.fail('must not access path after Stop'))
    with pytest.raises(InterruptedError):
        omni.prepare_profile(recording, 'Текст', root, tmp_path / 'profile', name='Synthetic',
                             languages=['pl'], device='CPU', authorized=True, cancelled=lambda: True)


@pytest.mark.parametrize('language', ['ja', 'pl'])
@pytest.mark.parametrize('volume', [0, .5, 1])
def test_parent_rejects_silent_worker_artifact_before_gain(voice, tmp_path, monkeypatch, language, volume):
    from carr_library.audio.engines import EngineUnavailable
    engine, _, reference = voice
    original = reference.read_bytes()
    def silent_worker(*args, output, **kwargs):
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(bytes(48000))
    monkeypatch.setattr(omni, '_run', silent_worker)
    monkeypatch.setattr(omni, '_apply_pcm16_gain',
                        lambda *args: pytest.fail('Silent raw PCM must fail before gain'))
    target = tmp_path / 'silent.wav'
    with pytest.raises(EngineUnavailable, match='silent PCM'):
        engine.synthesize('Synthetic dialogue.', target, voice=engine.voice_id,
                          language=language, volume=volume)
    assert not target.exists()
    assert reference.read_bytes() == original
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('volume', [0, .5, 1])
def test_parent_preserves_nonzero_raw_pcm_and_intentional_gain(voice, tmp_path, monkeypatch, volume):
    engine, _, _ = voice
    def quiet_worker(*args, output, **kwargs):
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x01\x00' + bytes(47998))
    monkeypatch.setattr(omni, '_run', quiet_worker)
    target = tmp_path / 'quiet.wav'
    assert engine.synthesize('Synthetic dialogue.', target, voice=engine.voice_id,
                             language='pl', volume=volume) == target
    with wave.open(str(target), 'rb') as stream:
        assert stream.getnframes() == 24000
        assert stream.readframes(1) == (b'\x01\x00' if volume == 1 else b'\x00\x00')


def test_parent_peak_scan_cancellation_never_publishes(voice, tmp_path, monkeypatch):
    from carr_library.audio import ffmpeg
    engine, _, _ = voice
    actual = ffmpeg.measure_peak
    stopped = False
    def scan(path, *, cancelled):
        nonlocal stopped
        stopped = True
        return actual(path, cancelled=cancelled)
    monkeypatch.setattr(ffmpeg, 'measure_peak', scan)
    target = tmp_path / 'cancelled.wav'
    with pytest.raises(InterruptedError, match='cancelled'):
        engine.synthesize('Synthetic dialogue.', target, voice=engine.voice_id,
                          language='pl', cancelled=lambda: stopped)
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('phase', ['runtime', 'manifest', 'output'])
def test_legacy_final_validation_observes_pure_stop(voice, tmp_path, monkeypatch, phase):
    from contextlib import contextmanager
    from threading import Event
    engine, _, reference = voice
    original = reference.read_bytes()
    stop = Event()
    seen = []
    actual_runtime = omni._runtime
    actual_verify = LocalModelManifest.verify
    actual_hash = omni.sha256_file
    counts = {'runtime': 0, 'output': 0}

    @contextmanager
    def runtime(root, cancelled, **kwargs):
        counts['runtime'] += 1
        if phase == 'runtime' and counts['runtime'] == 2:
            seen.append(phase)
            stop.set()
            with actual_runtime(root, cancelled, **kwargs):
                pytest.fail('Final runtime verification ignored pure Stop')
            return
        with actual_runtime(root, cancelled, **kwargs) as result:
            yield result

    def verify(self, **kwargs):
        if phase == 'manifest':
            seen.append(phase)
            stop.set()
            actual_verify(self, **kwargs)
            pytest.fail('Final profile verification ignored pure Stop')
        return actual_verify(self, **kwargs)

    def hash_output(path, **kwargs):
        counts['output'] += 1
        if phase == 'output' and counts['output'] == 2:
            seen.append(phase)
            stop.set()
            actual_hash(path, **kwargs)
            pytest.fail('Final output verification ignored pure Stop')
        return actual_hash(path, **kwargs)

    monkeypatch.setattr(omni, '_runtime', runtime)
    monkeypatch.setattr(LocalModelManifest, 'verify', verify)
    monkeypatch.setattr(omni, 'sha256_file', hash_output)
    target = tmp_path / 'final-stop.wav'
    with pytest.raises(InterruptedError, match='cancelled'):
        engine.synthesize('Synthetic dialogue.', target, voice=engine.voice_id,
                          language='pl', cancelled=stop.is_set)
    assert seen == [phase]
    assert not target.exists()
    assert reference.read_bytes() == original
    assert not list(tmp_path.glob('.omnivoice-render-*'))


def test_legacy_profile_publication_observes_pure_stop(voice, tmp_path, monkeypatch):
    from threading import Event
    _, root, reference = voice
    stop = Event()
    actual_verify = LocalModelManifest.verify
    checks = []

    def verify(self, **kwargs):
        if kwargs.get('require_unlinked'):
            checks.append(self.path)
            if len(checks) == 2:
                stop.set()
                actual_verify(self, **kwargs)
                pytest.fail('Final private profile verification ignored pure Stop')
        return actual_verify(self, **kwargs)

    monkeypatch.setattr(LocalModelManifest, 'verify', verify)
    target = tmp_path / 'stopped-profile'
    original = reference.read_bytes()
    with pytest.raises(InterruptedError, match='cancelled'):
        omni.prepare_profile(reference, 'Synthetic text.', root, target, name='Synthetic',
                             languages=['pl'], device='CPU', authorized=True, cancelled=stop.is_set)
    assert len(checks) == 2
    assert not target.exists()
    assert reference.read_bytes() == original
    assert not list(tmp_path.glob('.omnivoice-profile-*'))
