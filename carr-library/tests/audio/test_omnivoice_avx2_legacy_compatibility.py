"""Canonical saved-voice compatibility beside the explicit AVX2 family.

The existing CPU fixture supplies tiny ordinary files and an explicitly inert
owned worker. Profile creation, registration, complete runtime admission, cache
identity and WAV publication are real production calls. No DLL or model loads.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio import omnivoice_avx2 as avx2
from carr_library.audio import omnivoice_avx2_contract as contract
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.audio.models import digest
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

# Reuse the unchanged, real-file canonical CPU fixture rather than a second
# manifest or interpreter admission implementation.
from tests.audio.test_omnivoice_cpu_runtime import enrolled, runtime, _wave


def _files(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def _forbidden_new_family(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('An existing voice must not enter the new AVX2 family.')
    for name in ('runtime', 'profile_parameters', 'prepare_profile', 'synthesize'):
        monkeypatch.setattr(avx2, name, forbidden)


@pytest.fixture
def avx2_toolkit(tmp_path, monkeypatch):
    """Only inert asset identities are substituted; toolkit admission is real."""
    root = tmp_path / 'Explicit AVX2 toolkit'
    root.mkdir()
    assets = {}
    for name in contract.ASSETS:
        raw = ('inert compatibility input: ' + name).encode('ascii')
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        assets[name] = {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
    monkeypatch.setattr(contract, 'ASSETS', assets)
    # setup-python may expose a symlink on Linux. Bind its actual ordinary file,
    # without changing the production local_path refusal or invoking that file.
    monkeypatch.setattr(sys, 'executable', str(Path(sys.executable).resolve(strict=True)))
    files = {name: row['sha256'] for name, row in assets.items()}
    settings = dict(contract.TOOLKIT_SETTINGS)
    value = {'schema_version': 1, 'engine': omni.ENGINE, 'model_id': contract.FAMILY,
             'revision': digest({'files': files, 'settings': settings}),
             'files': files, 'settings': settings, 'license': contract.LICENSE,
             'license_accepted': True, 'trusted_weights': True,
             'personal_noncommercial': True}
    (root / contract.TOOLKIT_MANIFEST).write_text(
        json.dumps(value, sort_keys=True) + '\n', encoding='utf-8')
    return root


def _new_profile(tmp_path, toolkit):
    path, expected = omni.prepare_profile(
        tmp_path / 'reference.wav', 'An authorized synthetic fixture.', toolkit,
        tmp_path / 'explicit-family-profile', name='CPU fixture',
        languages=('en', 'uk'), device='CPU-AVX2', authorized=True,
        return_manifest_sha=True)
    assert sha256(path.read_bytes()).hexdigest() == expected
    return path


def test_existing_cpu_saved_profile_and_runtime_remain_separate_from_new_family(
        enrolled, runtime, monkeypatch):
    root, manifest_path, library, profile, calls = enrolled
    _, inventory, _ = runtime
    before = _files(root), manifest_path.read_bytes()
    _forbidden_new_family(monkeypatch)
    calls.clear()

    manifest = LocalModelManifest.load(manifest_path, engine=omni.ENGINE)
    assert omni.profile_parameters(manifest) == ('en', 'uk')
    with omni.profile_runtime(manifest, lambda: False) as (actual, python, signature, codes):
        assert actual == root.resolve(strict=True)
        assert python == root / cpu.PYTHON
        assert signature == inventory['files'][cpu.PYTHON]['sha256']
        assert codes == {'en', 'uk'}

    reopened = EngineProfileStore(library)
    assert reopened.admit(profile.id).manifest.manifest_sha256 == manifest.manifest_sha256
    assert reopened.snapshot().profile(profile.id) == profile
    registry = configured_voice_registry(library)
    identity = registry.cache_identity('local-' + profile.id + ':voice')
    assert identity['adapter'] == 'kx47-omnivoice-cpu-avx2-5'
    for revision in range(1, 5):
        prior = {**identity, 'adapter': f'kx47-omnivoice-cpu-avx2-{revision}'}
        assert omni.digest(identity) != omni.digest(prior)
    assert identity['local_profile_id'] == profile.id
    assert identity['manifest_sha256'] == manifest.manifest_sha256
    assert 'runtime_family' not in identity
    assert manifest.settings['runtime'] == cpu.RUNTIME_ID
    assert manifest.settings['device'] == 'CPU'
    assert 'runtime_family' not in manifest.settings
    assert (_files(root), manifest_path.read_bytes()) == before
    assert calls == []


def test_existing_cpu_admitted_render_keeps_original_worker_and_one_cpu(
        enrolled, tmp_path, monkeypatch):
    root, manifest_path, library, profile, calls = enrolled
    before = _files(root), manifest_path.read_bytes()
    _forbidden_new_family(monkeypatch)
    calls.clear()
    engine = omni.OmniVoiceEngine(EngineProfileStore(library), profile)
    target = tmp_path / 'existing-cpu.wav'
    result = engine.synthesize_admitted(
        'The existing CPU voice.', target, voice=engine.voice_id,
        language='en', resource_lease=object())
    assert result == target and target.is_file()
    workers = [(argv, options) for argv, options in calls if argv[6] == omni._PORTABLE_CPU_WORKER]
    assert len(workers) == 1
    argv, options = workers[0]
    assert argv[:6] == [root / cpu.PYTHON, '-I', '-B', '-X', 'utf8', '-c']
    assert argv[7:14] == [root / omni._SCRIPT, omni._ASSETS[omni._SCRIPT],
                         root / omni._MODELS, root / cpu.NATIVE, 'CPU', 'en', '1']
    assert options['timeout'] == 600
    assert options['data'] == b'The existing CPU voice.'
    assert len([row for row in calls if row[0][6] == cpu._CPU_PROBE]) == 1
    assert (_files(root), manifest_path.read_bytes()) == before
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('device', ['CPU', 'Vulkan0'])
def test_original_default_and_vulkan_profiles_keep_their_own_runtime(
        tmp_path, monkeypatch, device):
    _forbidden_new_family(monkeypatch)
    toolkit, library = tmp_path / 'Original toolkit', tmp_path / 'library'
    toolkit.mkdir()
    library.mkdir()
    assets = {}
    for name in omni._ASSETS:
        raw = (b'language_id\tname\nen\tEnglish\nuk\tUkrainian\n'
               if name == omni._CATALOG else ('inert original: ' + name).encode('utf-8'))
        path = toolkit / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        assets[name] = sha256(raw).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', assets)
    python = Path(sys.executable).resolve(strict=True)
    monkeypatch.setattr(omni, '_interpreter', lambda root: python)
    recording = tmp_path / 'reference.wav'
    _wave(recording)
    path = omni.prepare_profile(
        recording, 'An authorized synthetic fixture.', toolkit, tmp_path / 'voice',
        name='Original voice', languages=('en', 'uk'), device=device, authorized=True)
    store = EngineProfileStore(library)
    profile = store.register(path)
    manifest = LocalModelManifest.load(path, engine=omni.ENGINE)
    before = _files(toolkit), path.read_bytes()
    assert manifest.settings['runtime'] == digest(omni._ASSETS)
    assert manifest.settings['device'] == device
    assert 'runtime_family' not in manifest.settings
    with omni.profile_runtime(manifest, lambda: False) as (root, selected, signature, codes):
        assert root == toolkit.resolve(strict=True) and selected == python
        assert signature == sha256(python.read_bytes()).hexdigest()
        assert codes == {'en', 'uk'}
    engine = omni.OmniVoiceEngine(store, profile)
    identity = engine.cache_identity(engine.voice_id)
    assert identity['adapter'] == 'kx47-omnivoice-8'
    for revision in range(1, 8):
        prior = {**identity, 'adapter': f'kx47-omnivoice-{revision}'}
        assert omni.digest(identity) != omni.digest(prior)
    calls = []

    def inert_worker(argv, **options):
        calls.append((argv, options))
        _wave(options['output'], seconds=1)
        return b''

    monkeypatch.setattr(omni, '_run', inert_worker)
    target = tmp_path / 'original.wav'
    engine.synthesize_admitted('Original voice.', target, voice=engine.voice_id,
                               language='uk', resource_lease=object())
    assert target.is_file() and len(calls) == 1
    argv, options = calls[0]
    assert argv[:5] == [python, '-I', '-B', '-c', omni._WORKER]
    assert argv[5:12] == [toolkit / omni._SCRIPT, omni._ASSETS[omni._SCRIPT],
                         toolkit / omni._MODELS, toolkit / omni._NATIVE,
                         device, 'uk', '1' if device == 'CPU' else '2']
    assert options['timeout'] == 600 and options['data'] == b'Original voice.'
    assert (_files(toolkit), path.read_bytes()) == before
    assert store.snapshot().profile(profile.id) == profile
    assert not list(tmp_path.glob('.omnivoice-render-*'))


def test_explicit_new_family_coexists_without_rekeying_the_existing_cpu_voice(
        enrolled, avx2_toolkit, tmp_path):
    root, old_path, library, old_profile, calls = enrolled
    old_manifest = LocalModelManifest.load(old_path, engine=omni.ENGINE)
    old_files = _files(root), old_path.read_bytes()
    old_voice = 'local-' + old_profile.id + ':voice'
    before = configured_voice_registry(library).cache_identity(old_voice)
    calls.clear()
    new_path = _new_profile(tmp_path, avx2_toolkit)
    new_manifest = LocalModelManifest.load(new_path, engine=omni.ENGINE)
    assert dict(new_manifest.files) == dict(old_manifest.files)
    assert new_manifest.model_id == old_manifest.model_id
    assert new_manifest.engine == old_manifest.engine == 'kx47-omnivoice'
    assert new_manifest.settings['runtime_family'] == contract.FAMILY
    assert new_manifest.settings['device'] == 'CPU'
    assert new_manifest.settings['runtime'] == avx2.runtime_id() != cpu.RUNTIME_ID
    assert omni.portable_binding(new_manifest) != omni.portable_binding(old_manifest)

    store = EngineProfileStore(library)
    new_profile = store.register(new_path, name='Explicit AVX2 family')
    assert new_profile.id != old_profile.id
    assert store.snapshot().profile(old_profile.id) == old_profile
    assert {row.id for row in store.snapshot().profiles} == {old_profile.id, new_profile.id}
    registry = configured_voice_registry(library)
    assert registry.cache_identity(old_voice) == before
    new_identity = registry.cache_identity('local-' + new_profile.id + ':voice')
    assert new_identity['adapter'] == 'omnivoice-avx2-fma-5'
    for revision in range(1, 5):
        prior = {**new_identity, 'adapter': f'omnivoice-avx2-fma-{revision}'}
        assert omni.digest(new_identity) != omni.digest(prior)
    assert new_identity['runtime_family'] == contract.FAMILY
    assert new_identity['runtime'] == avx2.runtime_id()
    assert (_files(root), old_path.read_bytes()) == old_files
    assert calls == []


def test_explicit_family_cannot_fall_back_to_an_otherwise_valid_old_cpu_toolkit(
        enrolled, tmp_path, monkeypatch):
    root, old_path, library, old_profile, calls = enrolled
    store = EngineProfileStore(library)
    before = store.path.read_bytes(), _files(root), old_path.read_bytes()
    destination = tmp_path / 'foreign-family-profile'
    destination.mkdir()
    for name in ('sample.wav', 'sample.txt'):
        (destination / name).write_bytes((old_path.parent / name).read_bytes())
    value = json.loads(old_path.read_text(encoding='utf-8'))
    value['settings'].update(runtime_family=contract.FAMILY, runtime=avx2.runtime_id(),
                             toolkit_manifest_sha256='0' * 64)
    value['revision'] = digest({'files': value['files'], 'settings': value['settings']})
    path = destination / 'manifest.json'
    path.write_text(json.dumps(value, sort_keys=True) + '\n', encoding='utf-8')
    calls.clear()

    def old_runtime_forbidden(*args, **kwargs):
        raise AssertionError('A declared new family must not fall back to the old CPU runtime.')

    monkeypatch.setattr(cpu, 'verified_runtime', old_runtime_forbidden)
    with pytest.raises((OSError, ModelManifestError)):
        store.register(path, name='Rejected family')
    assert store.snapshot().profile(old_profile.id) == old_profile
    assert (store.path.read_bytes(), _files(root), old_path.read_bytes()) == before
    assert calls == []


def test_new_family_dispatch_preserves_failure_and_never_retries_the_old_worker(
        enrolled, avx2_toolkit, tmp_path, monkeypatch):
    _, old_path, library, old_profile, calls = enrolled
    new_path = _new_profile(tmp_path, avx2_toolkit)
    store = EngineProfileStore(library)
    new_profile = store.register(new_path, name='Explicit AVX2 family')
    engine = omni.OmniVoiceEngine(store, new_profile)
    before = store.path.read_bytes(), old_path.read_bytes(), _files(avx2_toolkit)
    failure, reservation, observed = RuntimeError('inert native refusal'), object(), []

    def new_worker(actual_engine, manifest, languages, spoken, output, **options):
        observed.append((actual_engine, manifest, languages, spoken, output, options))
        raise failure

    def old_worker_forbidden(*args, **kwargs):
        raise AssertionError('The original worker must not retry a new-family refusal.')

    monkeypatch.setattr(avx2, 'synthesize', new_worker)
    monkeypatch.setattr(omni, '_run', old_worker_forbidden)
    target = tmp_path / 'must-not-exist.wav'
    with pytest.raises(RuntimeError) as caught:
        engine.synthesize_admitted('No fallback.', target, voice=engine.voice_id,
                                   language='uk', resource_lease=reservation)
    assert caught.value is failure and len(observed) == 1 and not target.exists()
    actual_engine, manifest, languages, spoken, output, options = observed[0]
    assert actual_engine is engine and manifest.manifest_sha256 == new_profile.manifest_sha256
    assert tuple(languages) == ('en', 'uk') and spoken == 'No fallback.' and output == target
    assert options['resource_lease'] is reservation and options['voice'] == engine.voice_id
    assert options['language'] == 'uk' and options['volume'] == 1
    assert store.snapshot().profile(old_profile.id) == old_profile
    assert (store.path.read_bytes(), old_path.read_bytes(), _files(avx2_toolkit)) == before


@pytest.mark.parametrize('authorized', [False, 1, 'YES'])
def test_new_family_still_requires_explicit_reference_permission_before_dispatch(
        tmp_path, monkeypatch, authorized):
    def forbidden(*args, **kwargs):
        raise AssertionError('No AVX2 profile work is authorized.')

    monkeypatch.setattr(avx2, 'prepare_profile', forbidden)
    with pytest.raises(PermissionError, match='permission'):
        omni.prepare_profile(tmp_path / 'reference.wav', 'Exact transcript.',
            tmp_path / 'toolkit', tmp_path / 'profile', name='A voice',
            languages=('en',), device='CPU-AVX2', authorized=authorized)
    assert not (tmp_path / 'profile').exists()


def test_changed_application_interpreter_requires_explicit_fresh_profile_preparation(
        avx2_toolkit, tmp_path, monkeypatch):
    first_python, received_python = tmp_path / 'source-python.exe', tmp_path / 'received-python.exe'
    first_raw = b'inert source-host interpreter fixture'
    received_raw = b'distinct inert received application interpreter fixture'
    first_python.write_bytes(first_raw)
    received_python.write_bytes(received_raw)
    recording = tmp_path / 'reference.wav'
    _wave(recording)
    toolkit_before = _files(avx2_toolkit)

    def no_native(*args, **kwargs):
        raise AssertionError('Interpreter provenance does not require a native child.')

    monkeypatch.setattr(omni, '_run', no_native)
    monkeypatch.setattr(avx2, 'owned_call', no_native)
    monkeypatch.setattr(sys, 'executable', str(first_python.resolve(strict=True)))
    old_path, old_sha = omni.prepare_profile(
        recording, 'An authorized synthetic fixture.', avx2_toolkit, tmp_path / 'source-profile',
        name='Source-host voice', languages=('en', 'uk'), device='CPU-AVX2',
        authorized=True, return_manifest_sha=True)
    first_library = tmp_path / 'source-library'
    first_library.mkdir()
    first_store = EngineProfileStore(first_library)
    old_profile = first_store.register(old_path, expected_sha256=old_sha)
    old_manifest = first_store.admit(old_profile.id).manifest
    assert old_manifest.settings['interpreter_sha256'] == sha256(first_raw).hexdigest()
    old_profile_before = _files(old_path.parent)
    old_registry_before = first_store.path.read_bytes()

    monkeypatch.setattr(sys, 'executable', str(received_python.resolve(strict=True)))
    with pytest.raises(ModelManifestError, match='registered application Python executable changed'):
        first_store.admit(old_profile.id)
    assert first_store.snapshot().profile(old_profile.id) == old_profile
    assert first_store.path.read_bytes() == old_registry_before
    assert _files(old_path.parent) == old_profile_before

    new_path, new_sha = omni.prepare_profile(
        recording, 'An authorized synthetic fixture.', avx2_toolkit, tmp_path / 'received-profile',
        name='Received-host voice', languages=('en', 'uk'), device='CPU-AVX2',
        authorized=True, return_manifest_sha=True)
    received_library = tmp_path / 'received-library'
    received_library.mkdir()
    received_store = EngineProfileStore(received_library)
    new_profile = received_store.register(new_path, expected_sha256=new_sha)
    new_manifest = received_store.admit(new_profile.id).manifest
    assert new_manifest.settings['interpreter_sha256'] == sha256(received_raw).hexdigest()
    assert new_manifest.settings['interpreter_sha256'] != old_manifest.settings['interpreter_sha256']
    with omni.profile_runtime(new_manifest, lambda: False) as (_, python, signature, codes):
        assert python == received_python.resolve(strict=True)
        assert signature == sha256(received_raw).hexdigest()
        assert {'en', 'uk'} <= set(codes)
    assert sha256(old_path.read_bytes()).hexdigest() == old_sha
    assert sha256(new_path.read_bytes()).hexdigest() == new_sha
    assert _files(old_path.parent) == old_profile_before
    assert first_store.path.read_bytes() == old_registry_before
    assert _files(avx2_toolkit) == toolkit_before
    assert first_python.read_bytes() == first_raw and received_python.read_bytes() == received_raw
    assert not list(tmp_path.glob('.omnivoice-avx2-profile-*'))
