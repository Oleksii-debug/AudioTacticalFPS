"""Real registry admission and family separation with an inert Hy3 verifier.

The fixed large-model verifier is the explicit seam here. No model, executable
or inference is used; registry files and generic manifest verification are real.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Event
from types import ModuleType
from unittest.mock import Mock

import pytest

from carr_library import runtime_settings as runtime
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


@pytest.fixture
def scene(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    root = root.resolve(strict=True)
    module = ModuleType('carr_library.assistant.translation_hymt3_runtime')
    module.inspect_manifest = Mock(return_value={'files': 1, 'bytes': 23})
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return root, runtime.EngineProfileStore(root), module


def installation(base, *, engine='hymt3-draft', trusted=True, accepted=True, name='installation'):
    folder = base / name
    folder.mkdir()
    asset = b'Inert registry fixture.'
    (folder / 'asset.bin').write_bytes(asset)
    value = {'schema_version': 1, 'engine': engine, 'model_id': 'Synthetic registry identity',
             'revision': 'a' * 40, 'license': 'Synthetic source fixture',
             'license_accepted': accepted, 'trusted_weights': trusted,
             'files': {'asset.bin': sha256(asset).hexdigest()}, 'settings': {}}
    path = folder / 'model-manifest.json'
    path.write_text(json.dumps(value, sort_keys=True) + '\n', encoding='utf-8')
    return path.resolve(strict=True)


def test_hymt3_manifest_is_admitted_as_a_separate_exact_family(scene, tmp_path):
    root, store, module = scene
    path = installation(tmp_path)
    manifest = LocalModelManifest.load(path, engine='hymt3-draft')
    assert manifest.engine == 'hymt3-draft'
    with pytest.raises(ModelManifestError, match='another engine'):
        LocalModelManifest.load(path, engine='supplied-whisper')
    module.inspect_manifest.assert_not_called()


def test_resource_aware_verifier_precedes_every_generic_asset_read(scene, tmp_path, monkeypatch):
    root, store, module = scene
    path = installation(tmp_path)
    generic = Mock(side_effect=AssertionError('Generic hashing must not precede resource admission.'))
    monkeypatch.setattr(LocalModelManifest, 'verify', generic)
    cancelled = lambda: False

    reviewed = store.inspect(path, cancelled=cancelled)

    assert reviewed.manifest.path == path and reviewed.shared_runtime is None
    assert (reviewed.files, reviewed.bytes) == (1, 23)
    module.inspect_manifest.assert_called_once_with(
        reviewed.manifest, library_root=root, cancelled=cancelled)
    generic.assert_not_called()


def test_resource_policy_refusal_does_not_fall_back_or_publish_registration(scene, tmp_path, monkeypatch):
    root, store, module = scene
    path = installation(tmp_path)
    first = ValueError('Configured pool is below the fixed 9 GiB requirement.')
    module.inspect_manifest.side_effect = first
    generic = Mock(side_effect=AssertionError('No generic fallback.'))
    monkeypatch.setattr(LocalModelManifest, 'verify', generic)

    with pytest.raises(ValueError) as caught:
        store.register(path, name='Hy3 draft')

    assert caught.value is first
    assert not store.path.exists() and not store.snapshot().profiles
    generic.assert_not_called()


@pytest.mark.parametrize('kind', ['untrusted', 'inside-library'])
def test_existing_root_and_trust_checks_run_before_hymt3_verifier(scene, tmp_path, kind):
    root, store, module = scene
    path = installation(root if kind == 'inside-library' else tmp_path,
                        trusted=kind != 'untrusted')
    with pytest.raises(ModelManifestError):
        store.inspect(path)
    module.inspect_manifest.assert_not_called()
    assert not store.path.exists()


@pytest.mark.parametrize('result', [
    {'files': True, 'bytes': 1},
    {'files': 1, 'bytes': 0},
    {'files': -1, 'bytes': 1},
    {'files': 1, 'bytes': '23'},
    {'files': 1, 'bytes': 23, 'approved': True},
    None,
])
def test_invalid_verification_receipt_never_creates_a_profile(scene, tmp_path, result):
    root, store, module = scene
    path = installation(tmp_path)
    module.inspect_manifest.return_value = result
    with pytest.raises(ModelManifestError, match='verification result'):
        store.register(path)
    assert not store.path.exists()


def test_stop_after_the_real_manifest_read_refuses_publication(scene, tmp_path):
    root, store, module = scene
    path = installation(tmp_path)
    stopped = Event()
    def verify(manifest, *, library_root, cancelled):
        assert manifest.path == path and library_root == root and not cancelled()
        stopped.set()
        return {'files': 1, 'bytes': 23}
    module.inspect_manifest.side_effect = verify

    with pytest.raises(InterruptedError, match='verification cancelled'):
        store.register(path, cancelled=stopped.is_set)

    assert not store.path.exists()


def test_directory_replacement_during_verification_is_not_admitted(scene, tmp_path):
    root, store, module = scene
    path = installation(tmp_path)
    def verify(manifest, **kwargs):
        root.rename(tmp_path / 'original-library')
        root.mkdir()
        return {'files': 1, 'bytes': 23}
    module.inspect_manifest.side_effect = verify

    with pytest.raises(ValueError, match='library directory changed'):
        store.inspect(path)

    assert not store.path.exists()


def test_real_registry_reopen_retains_hymt3_and_existing_families(scene, tmp_path):
    root, store, module = scene
    speech = store.register(installation(tmp_path, engine='dordiai-voices', name='speech'), name='Speech')
    music = store.register(installation(tmp_path, engine='fluidsynth', name='music'), name='Music')
    translated = store.register(installation(tmp_path), name='Hy3 drafts')

    reopened = runtime.EngineProfileStore(root)
    assert reopened.snapshot().profiles == (speech, music, translated)
    assert reopened.admit(translated.id, engine='hymt3-draft').manifest.engine == 'hymt3-draft'
    assert runtime.profile_reference(music) == 'profiles/' + music.id + '.json'
    assert reopened.music_manifest(runtime.profile_reference(music), 'fluidsynth').engine == 'fluidsynth'


def test_hymt3_is_excluded_from_actual_voice_music_and_asr_admission(scene, tmp_path, monkeypatch):
    from carr_library.audio import engines
    root, store, module = scene
    speech = store.register(installation(tmp_path, engine='dordiai-voices', name='speech'), name='Speech')
    translated = store.register(installation(tmp_path), name='Hy3 drafts')
    base = engines.VoiceRegistry([])
    monkeypatch.setattr(engines, 'default_registry', lambda **kwargs: base)

    voices = runtime.configured_voice_registry(root)

    assert 'local-' + speech.id in voices.engines
    assert 'local-' + translated.id not in voices.engines
    assert 'hymt3-draft' not in runtime.SPEECH_ENGINES
    assert 'hymt3-draft' not in runtime.MUSIC_ENGINES
    with pytest.raises(ValueError, match='music'):
        runtime.profile_reference(translated)
    with pytest.raises(ModelManifestError):
        store.music_manifest('profiles/' + translated.id + '.json', 'fluidsynth')
    with pytest.raises(ModelManifestError):
        store.admit(translated.id, engine='supplied-whisper')


def test_existing_generic_family_still_uses_complete_manifest_verification(scene, tmp_path, monkeypatch):
    root, store, module = scene
    path = installation(tmp_path, engine='fluidsynth')
    original = LocalModelManifest.verify
    calls = []
    def verify(manifest, **options):
        calls.append((manifest.engine, options))
        return original(manifest, **options)
    monkeypatch.setattr(LocalModelManifest, 'verify', verify)

    cancelled = lambda: False
    reviewed = store.inspect(path, cancelled=cancelled)

    assert reviewed.files == 1 and reviewed.bytes == len(b'Inert registry fixture.')
    assert calls == [('fluidsynth', {'require_complete': True, 'cancelled': cancelled})]
    module.inspect_manifest.assert_not_called()


def test_changed_manifest_hash_is_refused_before_hymt3_admission(scene, tmp_path):
    root, store, module = scene
    path = installation(tmp_path)
    with pytest.raises(ModelManifestError, match='manifest has changed'):
        store.inspect(path, expected_sha256='f' * 64)
    module.inspect_manifest.assert_not_called()
