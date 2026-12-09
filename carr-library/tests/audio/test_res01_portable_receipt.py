"""Convergence of portable OmniVoice IDs and exact prepared-manifest receipts.

No network, weights, or native inference. Runtime files are synthetic; the
actual profile preparation, WAV inspection, registry and local hashes run.
"""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
import sys
import wave

import pytest
from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.runtime_settings import EngineProfileStore


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    root = tmp_path / 'Рушій'; root.mkdir()
    hashes = {}
    for component in omni._ASSETS:
        path = root / component
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = (b'language_id\tname\nja\tJapanese\npl\tPolish\nuk\tUkrainian\n'
                   if component == omni._CATALOG else ('fixture ' + component).encode())
        path.write_bytes(payload)
        hashes[component] = sha256(payload).hexdigest()
    monkeypatch.setattr(omni, '_ASSETS', hashes)
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
    source = tmp_path / 'Референс.wav'
    with wave.open(str(source), 'wb') as audio:
        audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\x11\x12' * 72000)
    library = tmp_path / 'Бібліотека'; library.mkdir()
    return source, root, library


def prepare(source, root, destination, *, device='CPU', languages=('ja', 'pl'),
            transcript='Український референс.', name='Контрольний голос'):
    return omni.prepare_profile(source, transcript, root, destination, name=name,
        languages=languages, device=device, authorized=True, return_manifest_sha=True)


def digest_file(path):
    return sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('device', ['CPU', 'Vulkan0'])
@pytest.mark.parametrize('languages', [('ja', 'pl'), ('pl', 'ja')])
@pytest.mark.parametrize('new_library', [False, True])
def test_relocation_retains_voice_and_receipt_changes(runtime, tmp_path, device, languages, new_library):
    source, root, library = runtime
    first_path, first_sha = prepare(source, root, tmp_path / 'first')
    assert first_sha == digest_file(first_path)
    store = EngineProfileStore(library)
    first = store.register(first_path, expected_sha256=first_sha)
    before = omni.OmniVoiceEngine(store, first).cache_identity('local-' + first.id + ':voice')
    moved = copytree(root, tmp_path / 'Moved runtime')
    second_path, second_sha = prepare(source, moved, tmp_path / 'second', device=device, languages=languages)
    assert second_sha == digest_file(second_path) != first_sha
    if new_library:
        library = tmp_path / 'Restored library'; library.mkdir()
    second_store = EngineProfileStore(library)
    second = second_store.register(second_path, expected_sha256=second_sha)
    assert second.id == first.id
    assert second.manifest_path == str(second_path)
    engine = omni.OmniVoiceEngine(EngineProfileStore(library), second)
    assert engine.voices()[0].languages == languages
    after = engine.cache_identity(engine.voice_id)
    assert after['local_profile_id'] == before['local_profile_id']
    assert after['manifest_sha256'] != before['manifest_sha256']
    assert after['revision'] != before['revision']
    assert after['adapter'] == before['adapter'] == 'kx47-omnivoice-4'
    assert digest_file(source) == digest_file(second_path.parent / 'sample.wav')


@pytest.mark.parametrize('mutation', ['name', 'transcript', 'device', 'languages', 'whitespace'])
def test_portable_id_does_not_replace_exact_manifest_authority(runtime, tmp_path, mutation):
    source, root, library = runtime
    path, intended = prepare(source, root, tmp_path / 'profile')
    value = json.loads(path.read_text(encoding='utf-8'))
    if mutation == 'name':
        value['model_id'] = 'Different voice'
    elif mutation == 'transcript':
        reference = path.parent / 'sample.txt'
        reference.write_text('Інший текст.', encoding='utf-8')
        value['files']['sample.txt'] = digest_file(reference)
    elif mutation == 'device':
        value['settings']['device'] = 'Vulkan0'
    elif mutation == 'languages':
        value['settings']['languages'].reverse()
    value['revision'] = omni.digest({'files': value['files'], 'settings': value['settings']})
    path.write_text(json.dumps(value, ensure_ascii=False, indent=4) + '\n', encoding='utf-8')
    assert intended != digest_file(path)
    store = EngineProfileStore(library)
    with pytest.raises(ModelManifestError):
        store.register(path, expected_sha256=intended)
    assert store.snapshot().profiles == ()
    assert path.is_file()  # Never delete the private profile on refusal.


@pytest.mark.parametrize('profile_format', [True, False, 1, 3, 2.0, '2', None])
def test_invalid_portable_format_fails_even_with_consistent_hashes(runtime, tmp_path, profile_format):
    source, root, library = runtime
    path, _ = prepare(source, root, tmp_path / 'profile')
    value = json.loads(path.read_text(encoding='utf-8'))
    value['settings']['profile_format'] = profile_format
    value['revision'] = omni.digest({'files': value['files'], 'settings': value['settings']})
    path.write_text(json.dumps(value), encoding='utf-8')
    store = EngineProfileStore(library)
    with pytest.raises(ModelManifestError):
        store.register(path, expected_sha256=digest_file(path))
    assert store.snapshot().profiles == ()


def test_legacy_manifest_keeps_exact_manifest_identity(runtime, tmp_path):
    source, root, library = runtime
    path, _ = prepare(source, root, tmp_path / 'profile')
    value = json.loads(path.read_text(encoding='utf-8'))
    del value['settings']['profile_format']
    value['revision'] = omni.digest({'files': value['files'], 'settings': value['settings']})
    path.write_text(json.dumps(value), encoding='utf-8')
    store = EngineProfileStore(library)
    checksum = digest_file(path)
    row = store.register(path, expected_sha256=checksum)
    assert row.id == sha256(('kx47-omnivoice-profile:' + checksum).encode('ascii')).hexdigest()[:32]
    assert omni.OmniVoiceEngine(store, row).cache_identity('local-' + row.id + ':voice')['revision'] == value['revision']


@pytest.mark.parametrize('component', ['omnivoice-base', 'omnivoice-tokenizer', 'libomnivoice.dll',
                                       'libc++.dll', 'libunwind.dll', 'unified_model.py', 'omnivoice_languages.tsv'])
def test_relocated_runtime_mutation_cannot_activate_same_portable_voice(runtime, tmp_path, component):
    source, root, library = runtime
    path, checksum = prepare(source, root, tmp_path / 'first')
    store = EngineProfileStore(library)
    first = store.register(path, expected_sha256=checksum)
    moved = copytree(root, tmp_path / 'moved')
    candidate, receipt = prepare(source, moved, tmp_path / 'second')
    target = next(moved / p for p in omni._ASSETS if component in p)
    raw = target.read_bytes(); target.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    with pytest.raises(ModelManifestError, match='file changed'):
        store.register(candidate, expected_sha256=receipt)
    assert store.snapshot().profile(first.id) == first


@pytest.fixture
def native_probe():
    import importlib.util
    spec = importlib.util.spec_from_file_location('res01_native_profile_probe',
        Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('device,languages', [('CPU', ('ja', 'pl')), ('Vulkan0', ('pl', 'ja'))])
def test_native_probe_registers_real_v2_profile(runtime, native_probe, tmp_path, device, languages):
    source, root, library = runtime
    store = EngineProfileStore(library)
    row = native_probe.register_preflight_profile(omni, store, source, 'Український референс.',
        root, tmp_path / 'probe-profile', languages=languages, device=device,
        reference_sha=digest_file(source), interpreter_sha=digest_file(Path(sys.executable).resolve()))
    assert store.snapshot().profile(row.id) == row
    assert row.manifest_sha256 == digest_file(Path(row.manifest_path))
    engine = omni.OmniVoiceEngine(store, row)
    assert engine.voices()[0].languages == languages


@pytest.mark.parametrize('mutation', [
    'name', 'revision', 'license', 'trusted_weights', 'whitespace', 'runtime',
    'profile_format', 'reference_hash', 'preflight_reference', 'preflight_interpreter', 'late_swap',
])
def test_native_probe_refuses_profile_drift(runtime, native_probe, tmp_path, monkeypatch, mutation):
    source, root, library = runtime
    store = EngineProfileStore(library)
    actual_prepare = omni.prepare_profile
    actual_register = store.register
    def altered_prepare(*args, **kwargs):
        path, receipt = actual_prepare(*args, **kwargs)
        value = json.loads(path.read_text(encoding='utf-8'))
        if mutation == 'name':
            value['model_id'] = 'Replacement voice'
        elif mutation == 'revision':
            value['revision'] = 'f' * 64
        elif mutation == 'license':
            value['license'] = 'Replacement license'
        elif mutation == 'trusted_weights':
            value['trusted_weights'] = False
        elif mutation == 'runtime':
            value['settings']['runtime'] = 'f' * 64
        elif mutation == 'profile_format':
            value['settings']['profile_format'] = 1
        elif mutation == 'reference_hash':
            value['files']['sample.wav'] = 'f' * 64
        if mutation not in ('preflight_reference', 'preflight_interpreter', 'late_swap'):
            path.write_text(json.dumps(value, ensure_ascii=False, indent=4) + '\n', encoding='utf-8')
        return path, receipt
    def late_register(path, **kwargs):
        path.write_bytes(path.read_bytes() + b' ')
        return actual_register(path, **kwargs)
    monkeypatch.setattr(omni, 'prepare_profile', altered_prepare)
    if mutation == 'late_swap':
        monkeypatch.setattr(store, 'register', late_register)
    reference_sha = digest_file(source) if mutation != 'preflight_reference' else 'f' * 64
    interpreter_sha = digest_file(Path(sys.executable).resolve()) if mutation != 'preflight_interpreter' else 'f' * 64
    with pytest.raises((ValueError, ModelManifestError)):
        native_probe.register_preflight_profile(omni, store, source, 'Український референс.',
            root, tmp_path / 'probe-profile', languages=('ja', 'pl'), device='CPU',
            reference_sha=reference_sha, interpreter_sha=interpreter_sha)
    assert store.snapshot().profiles == ()
    assert (tmp_path / 'probe-profile' / 'manifest.json').is_file()


@pytest.mark.parametrize('select_cpu', [False, True])
def test_preflight_seals_the_selected_pack_even_with_both_installed(
        runtime, native_probe, tmp_path, monkeypatch, select_cpu):
    source, root, library = runtime
    native = root / omni._CPU_NATIVE
    native.mkdir(parents=True)
    dll = native / 'libomnivoice.dll'
    dll.write_bytes(b'CPU-specific synthetic fixture')
    monkeypatch.setattr(omni, '_CPU_DLL_SHA256', sha256(dll.read_bytes()).hexdigest())
    _, assets = omni._runtime_spec('CPU', root=root)
    runtime_sha = omni.digest(assets if select_cpu else omni._ASSETS)
    store = EngineProfileStore(library)
    row = native_probe.register_preflight_profile(omni, store, source, 'Український референс.',
        root, tmp_path / 'probe-pack', languages=('ja', 'pl'), device='CPU',
        reference_sha=digest_file(source), interpreter_sha=digest_file(Path(sys.executable).resolve()),
        runtime_sha=runtime_sha)
    data = json.loads(Path(row.manifest_path).read_text(encoding='utf-8'))
    assert data['settings']['runtime'] == runtime_sha
    assert row.manifest_sha256 == digest_file(Path(row.manifest_path))
    assert omni.OmniVoiceEngine(store, row).voices()[0].languages == ('ja', 'pl')


@pytest.mark.parametrize('operation', ['register', 'reopen'])
@pytest.mark.parametrize('asset', ['manifest.json', 'sample.wav', 'sample.txt'])
def test_private_profile_admission_rejects_identical_hardlinks(runtime, tmp_path, operation, asset):
    import os

    source, root, library = runtime
    path, receipt = prepare(source, root, tmp_path / 'profile')
    store = EngineProfileStore(library)
    previous = store.register(path, expected_sha256=receipt) if operation == 'reopen' else None
    target = path.parent / asset
    external = tmp_path / 'external-asset'
    external.write_bytes(target.read_bytes())
    target.unlink()
    os.link(external, target)
    assert target.stat().st_nlink == 2
    with pytest.raises(ModelManifestError, match='without hard links'):
        if previous is None:
            store.register(path, expected_sha256=receipt)
        else:
            EngineProfileStore(library).admit(previous.id)
    assert store.snapshot().profiles == (() if previous is None else (previous,))
    assert external.read_bytes() == target.read_bytes()
    assert external.stat().st_nlink == 2


@pytest.mark.parametrize('operation', ['register', 'reopen'])
@pytest.mark.parametrize('asset', ['sample.wav', 'sample.txt'])
def test_private_profile_admission_bounds_asset_verification(runtime, tmp_path, operation, asset):
    source, root, library = runtime
    path, receipt = prepare(source, root, tmp_path / 'profile')
    store = EngineProfileStore(library)
    previous = store.register(path, expected_sha256=receipt) if operation == 'reopen' else None
    target = path.parent / asset
    with target.open('r+b') as stream:
        stream.truncate(omni._REF_BYTES + 16001)
    with pytest.raises(ModelManifestError, match='verification budget'):
        if previous is None:
            store.register(path, expected_sha256=receipt)
        else:
            EngineProfileStore(library).admit(previous.id)
    assert store.snapshot().profiles == (() if previous is None else (previous,))
    assert target.stat().st_size == omni._REF_BYTES + 16001
