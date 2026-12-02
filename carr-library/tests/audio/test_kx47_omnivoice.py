from hashlib import sha256
import json
from pathlib import Path
import random
from shutil import copytree
import sys
import wave

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.engines import EngineUnavailable
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry


def write_wave(path, *, seconds=3, rate=24000, channels=1, sample=b'\x11\x12'):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(sample * rate * seconds * channels)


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


def test_omnivoice_retains_scene_voice_across_runtime_and_device_move(enrolled, tmp_path):
    registry, voice, toolkit = enrolled
    before = registry.cache_identity(voice)
    moved = copytree(toolkit, tmp_path / 'moved-toolkit')
    destination = tmp_path / 'moved-profile'
    manifest = omni.prepare_profile(tmp_path / 'reference.wav', 'Private exact transcript.', moved, destination,
        name='Private profile name', languages=('pl', 'ja'), device='Vulkan0', authorized=True)

    replacement = EngineProfileStore(tmp_path / 'library').register(manifest)
    assert replacement.id == before['local_profile_id']
    assert replacement.manifest_path == str(manifest)
    restored_root = tmp_path / 'restored-library'
    restored_root.mkdir()
    restored = EngineProfileStore(restored_root).register(manifest)
    assert restored.id == replacement.id
    moved_registry = configured_voice_registry(restored_root)
    assert next(item.languages for item in moved_registry.voices() if item.id == voice) == ('pl', 'ja')
    after = moved_registry.cache_identity(voice)
    assert after['local_profile_id'] == before['local_profile_id']
    assert after['manifest_sha256'] != before['manifest_sha256']
    assert after['revision'] != before['revision']

    changed = omni.prepare_profile(tmp_path / 'reference.wav', 'A different transcript.', moved,
        tmp_path / 'changed', name='Private profile name', languages=('ja', 'pl'), device='Vulkan0', authorized=True)
    separate = tmp_path / 'another-library'
    separate.mkdir()
    assert EngineProfileStore(separate).register(changed).id != restored.id


def test_omnivoice_reads_previous_manifest_and_preserves_its_voice_id(enrolled, tmp_path):
    path = tmp_path / 'profile' / 'manifest.json'
    value = json.loads(path.read_text(encoding='utf-8'))
    value['settings'].pop('profile_format')
    value['revision'] = omni.digest({'files': value['files'], 'settings': value['settings']})
    path.write_text(json.dumps(value), encoding='utf-8')
    old_root = tmp_path / 'legacy-library'
    old_root.mkdir()
    store = EngineProfileStore(old_root)
    registered = store.register(path)
    signature = sha256(path.read_bytes()).hexdigest()
    expected = sha256(('kx47-omnivoice-profile:' + signature).encode('ascii')).hexdigest()[:32]
    assert registered.id == expected
    assert configured_voice_registry(old_root).cache_identity('local-' + expected + ':voice')['revision'] == value['revision']


@pytest.mark.parametrize('settings, message', [
    ({'seconds': 2}, '3–30 second'),
    ({'seconds': 31}, '3–30 second'),
    ({'rate': 16000}, '3–30 second'),
    ({'channels': 2}, '3–30 second'),
    ({'sample': b'\x00\x00'}, 'silent recording'),
])
def test_omnivoice_rejects_invalid_reference_without_publication(enrolled, tmp_path, settings, message):
    _, _, toolkit = enrolled
    source = tmp_path / 'invalid-reference.wav'
    write_wave(source, **settings)
    destination = tmp_path / 'invalid-profile'
    with pytest.raises(ValueError, match=message):
        omni.prepare_profile(source, 'Synthetic reference.', toolkit, destination,
            name='Invalid reference', languages=('ja',), device='CPU', authorized=True)
    assert not destination.exists()
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('seconds, sample', [
    (3, b'\x01\x00'),
    (3, b'\xff\x7f'),
    (30, b'\x11\x12'),
])
def test_omnivoice_accepts_format_bounds_without_claiming_reference_quality(enrolled, tmp_path, seconds, sample):
    _, _, toolkit = enrolled
    source = tmp_path / 'bounded-reference.wav'
    write_wave(source, seconds=seconds, sample=sample)
    manifest = omni.prepare_profile(source, 'Synthetic reference.', toolkit, tmp_path / 'bounded-profile',
        name='Bounded reference', languages=('ja',), device='CPU', authorized=True)
    assert manifest.is_file()
    assert (manifest.parent / 'sample.wav').read_bytes() == source.read_bytes()


def test_omnivoice_rejects_inconsistent_riff_after_valid_pcm(enrolled, tmp_path):
    _, _, toolkit = enrolled
    source = tmp_path / 'trailing-reference.wav'
    write_wave(source)
    with source.open('ab') as stream:
        stream.write(b'unexpected bytes')
    destination = tmp_path / 'invalid-profile'
    with pytest.raises(ValueError, match='WAV size declaration'):
        omni.prepare_profile(source, 'Synthetic reference.', toolkit, destination,
            name='Invalid reference', languages=('ja',), device='CPU', authorized=True)
    assert not destination.exists()


def test_omnivoice_rejects_silent_reference_even_in_a_self_consistent_manifest(enrolled, tmp_path):
    path = tmp_path / 'profile' / 'manifest.json'
    source = path.parent / 'sample.wav'
    write_wave(source, sample=b'\x00\x00')
    value = json.loads(path.read_text(encoding='utf-8'))
    value['files']['sample.wav'] = sha256(source.read_bytes()).hexdigest()
    value['revision'] = omni.digest({'files': value['files'], 'settings': value['settings']})
    path.write_text(json.dumps(value), encoding='utf-8')
    restored = tmp_path / 'restored-silent-library'
    restored.mkdir()
    with pytest.raises(ValueError, match='silent recording'):
        EngineProfileStore(restored).register(path)


@pytest.mark.parametrize('component', [
    omni._CATALOG,
    omni._NATIVE + '/libomnivoice.dll',
    omni._NATIVE + '/libc++.dll',
    omni._NATIVE + '/libunwind.dll',
    omni._MODELS + '/omnivoice-base-Q4_K_M.gguf',
    omni._MODELS + '/omnivoice-tokenizer-Q4_K_M.gguf',
])
def test_omnivoice_refuses_changed_runtime_before_cache_or_worker(enrolled, tmp_path, monkeypatch, component):
    registry, voice, toolkit = enrolled
    assert registry.cache_identity(voice)['engine'] == omni.ENGINE
    (toolkit / component).write_bytes(b'changed runtime fixture')
    monkeypatch.setattr(omni, '_run', lambda *args, **kwargs: pytest.fail('A changed runtime reached the worker.'))
    target = tmp_path / 'changed.wav'
    with pytest.raises(ModelManifestError, match='file changed'):
        registry.cache_identity(voice)
    with pytest.raises(ModelManifestError, match='file changed'):
        registry.synthesize('Cześć.', target, voice=voice, language='pl')
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('settings', [
    {'rate': 16000},
    {'channels': 2},
    {'seconds': 121},
])
def test_omnivoice_rejects_worker_output_outside_native_pcm_contract(enrolled, tmp_path, monkeypatch, settings):
    registry, voice, _ = enrolled
    monkeypatch.setattr(omni, '_run', lambda *args, output, **kwargs: write_wave(output, **settings))
    target = tmp_path / 'invalid-output.wav'
    with pytest.raises(ValueError, match='24 kHz mono PCM16 segment contract'):
        registry.synthesize('Cześć.', target, voice=voice, language='pl')
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


def test_omnivoice_reference_measurement_receives_admission_cancellation(enrolled, tmp_path, monkeypatch):
    _, _, _ = enrolled
    cancelled = lambda: False
    def interrupted(path, *, cancelled):
        assert cancelled is callback
        raise InterruptedError('Cancelled reference measurement.')
    callback = cancelled
    monkeypatch.setattr(omni, 'measure_peak', interrupted)
    restored = tmp_path / 'interrupted-library'
    restored.mkdir()
    with pytest.raises(InterruptedError, match='Cancelled reference measurement'):
        EngineProfileStore(restored).register(tmp_path / 'profile' / 'manifest.json', cancelled=callback)
    assert not EngineProfileStore(restored).snapshot().profiles


def test_omnivoice_preserves_non_silent_synthetic_noise_without_claiming_speech_quality(enrolled, tmp_path):
    _, _, toolkit = enrolled
    source = tmp_path / 'noise.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(random.Random(41).randbytes(3 * 24000 * 2))
    manifest = omni.prepare_profile(source, 'Synthetic test transcript.', toolkit, tmp_path / 'noise-profile',
        name='Noise fixture', languages=('ja',), device='CPU', authorized=True)
    assert (manifest.parent / 'sample.wav').read_bytes() == source.read_bytes()


@pytest.mark.parametrize('languages, authorized, error', [
    (('ja', 'en'), True, ValueError),
    (('ja', 'JA'), True, ValueError),
    (('ja',), False, PermissionError),
])
def test_omnivoice_refuses_unapproved_or_undeclared_enrollment(enrolled, tmp_path, languages, authorized, error):
    _, _, toolkit = enrolled
    destination = tmp_path / 'unapproved-profile'
    with pytest.raises(error):
        omni.prepare_profile(tmp_path / 'reference.wav', 'Synthetic reference.', toolkit, destination,
            name='Unapproved profile', languages=languages, device='CPU', authorized=authorized)
    assert not destination.exists()
    assert not list(tmp_path.glob('.omnivoice-profile-*'))
