from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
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
    monkeypatch.setattr(omni, '_interpreter', lambda root: Path(sys.executable).resolve())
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


@pytest.mark.parametrize('fault', [
    'wav-same-size', 'wav-truncated', 'wav-missing',
    'text-same-size', 'text-truncated', 'text-missing',
    'manifest-name', 'manifest-license', 'manifest-missing',
    'manifest-invalid', 'coherent-reseal', 'extra-file', 'extra-nested',
])
def test_prepared_omnivoice_stage_rejects_late_receipt_drift(
        enrolled, tmp_path, monkeypatch, fault):
    _, _, toolkit = enrolled
    source = tmp_path / 'reference.wav'
    original = source.read_bytes()
    target = tmp_path / 'late-profile'
    original_write = omni.atomic_json

    def corrupt(path, value):
        original_write(path, value)
        wav = path.parent / 'sample.wav'
        transcript = path.parent / 'sample.txt'
        if fault == 'wav-same-size':
            payload = bytearray(wav.read_bytes())
            payload[-1] ^= 1
            wav.write_bytes(payload)
        elif fault == 'wav-truncated':
            wav.write_bytes(wav.read_bytes()[:-2])
        elif fault == 'wav-missing':
            wav.unlink()
        elif fault == 'text-same-size':
            payload = transcript.read_bytes()
            transcript.write_bytes(b'X' + payload[1:])
        elif fault == 'text-truncated':
            transcript.write_bytes(transcript.read_bytes()[:-1])
        elif fault == 'text-missing':
            transcript.unlink()
        elif fault == 'manifest-name':
            original_write(path, {**value, 'model_id': 'Unexpected voice'})
        elif fault == 'manifest-license':
            original_write(path, {**value, 'license': 'Unexpected license'})
        elif fault == 'manifest-missing':
            path.unlink()
        elif fault == 'manifest-invalid':
            path.write_bytes(b'{')
        elif fault == 'coherent-reseal':
            transcript.write_bytes(b'Other exact transcript.')
            files = {**value['files'], 'sample.txt': sha256(transcript.read_bytes()).hexdigest()}
            original_write(path, {**value, 'files': files,
                'revision': omni.digest({'files': files, 'settings': value['settings']})})
        elif fault == 'extra-file':
            (path.parent / 'unexpected.bin').write_bytes(b'extra')
        elif fault == 'extra-nested':
            extra = path.parent / 'unexpected'
            extra.mkdir()
            (extra / 'payload.bin').write_bytes(b'extra')
        else:
            raise AssertionError(fault)

    monkeypatch.setattr(omni, 'atomic_json', corrupt)
    with pytest.raises((OSError, ValueError, RuntimeError)):
        omni.prepare_profile(source, 'Private exact transcript.', toolkit, target,
            name='Private profile name', languages=('ja', 'pl'), device='CPU',
            authorized=True, return_manifest_sha=True)
    assert not target.exists()
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('device', ['CPU', 'Vulkan0'])
@pytest.mark.parametrize('receipt', [True, False])
def test_prepared_omnivoice_stage_retains_intended_receipt(
        enrolled, tmp_path, device, receipt):
    from carr_library.audio.model_manifest import LocalModelManifest

    _, _, toolkit = enrolled
    target = tmp_path / 'verified-profile'
    prepared = omni.prepare_profile(tmp_path / 'reference.wav',
        'Private exact transcript.', toolkit, target, name='Verified voice',
        languages=('ja', 'pl'), device=device, authorized=True,
        return_manifest_sha=receipt)
    if receipt:
        path, signature = prepared
        assert signature == sha256(path.read_bytes()).hexdigest()
    else:
        path = prepared
        assert isinstance(path, Path)
    manifest = LocalModelManifest.load(path, engine=omni.ENGINE)
    assert manifest.verify(require_complete=True)['files'] == 2
    assert manifest.settings['device'] == device
    assert manifest.settings['languages'] == ['ja', 'pl']
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('name', ['sample.wav', 'sample.txt'])
@pytest.mark.parametrize('phase', ['after-copy', 'worker', 'worker-restore'])
def test_synthesis_rejects_staged_reference_substitution(enrolled, tmp_path, monkeypatch, name, phase):
    registry, voice, _ = enrolled
    originals = {p.name: p.read_bytes() for p in (tmp_path / 'profile').iterdir()}
    real_copy = omni._copy_input
    called = []

    def mutate(path, restore=False):
        original = path.read_bytes()
        changed = original[:-1] + bytes([original[-1] ^ 1])
        path.write_bytes(changed)
        if restore:
            path.write_bytes(original)

    def copy(source, destination, **kwargs):
        result = real_copy(source, destination, **kwargs)
        if phase == 'after-copy' and destination.name == 'sample.txt':
            mutate(destination.parent / name)
        return result

    def worker(command, *, cwd, output, **kwargs):
        called.append(True)
        if phase != 'after-copy':
            mutate(cwd / name, restore=phase == 'worker-restore')
        write_wave(output, seconds=1)

    monkeypatch.setattr(omni, '_copy_input', copy)
    monkeypatch.setattr(omni, '_run', worker)
    target = tmp_path / 'rejected.wav'
    with pytest.raises((OSError, RuntimeError, ValueError)):
        registry.synthesize('Cześć.', target, voice=voice, language='pl')
    assert bool(called) == (phase != 'after-copy')
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))
    assert {p.name: p.read_bytes() for p in (tmp_path / 'profile').iterdir()} == originals


@pytest.mark.parametrize('volume', [0, .5, 1])
@pytest.mark.parametrize('phase', ['registry-readmission', 'publication'])
def test_synthesis_rejects_substituted_admitted_output(enrolled, tmp_path, monkeypatch, volume, phase):
    registry, voice, _ = enrolled
    real_selected = omni.OmniVoiceEngine._selected
    real_publish = omni.publish_noreplace
    changed = []

    def worker(command, *, output, **kwargs):
        write_wave(output, seconds=1)

    def substitute(path):
        changed.append(path.name)
        replacement = path.with_suffix('.substitute')
        write_wave(replacement, seconds=1)
        with wave.open(str(replacement), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x22\x33' * 24000)
        replacement.replace(path)

    def selected(self, *args, **kwargs):
        result = real_selected(self, *args, **kwargs)
        if phase == 'registry-readmission':
            stages = list(tmp_path.glob('.omnivoice-render-*'))
            if stages:
                output = stages[0] / ('gain.wav' if volume < 1 else 'speech.wav')
                if output.exists():
                    substitute(output)
        return result

    def publish(source, destination, **kwargs):
        if phase == 'publication' and source.name in ('gain.wav', 'speech.wav'):
            substitute(source)
        return real_publish(source, destination, **kwargs)

    monkeypatch.setattr(omni, '_run', worker)
    monkeypatch.setattr(omni.OmniVoiceEngine, '_selected', selected)
    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    target = tmp_path / 'rejected.wav'
    with pytest.raises((OSError, RuntimeError, ValueError)):
        registry.synthesize('Cześć.', target, voice=voice, language='pl', volume=volume)
    assert changed
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('volume', [0, .5, 1])
def test_synthesis_keeps_exact_unchanged_output(enrolled, tmp_path, monkeypatch, volume):
    registry, voice, _ = enrolled
    def worker(command, *, output, **kwargs):
        write_wave(output, seconds=1)
    monkeypatch.setattr(omni, '_run', worker)
    target = tmp_path / 'accepted.wav'
    registry.synthesize('Cześć.', target, voice=voice, language='pl', volume=volume)
    with wave.open(str(target), 'rb') as stream:
        assert stream.getnframes() == 24000
        assert stream.readframes(1) == round(0x1211 * volume).to_bytes(2, 'little', signed=True)
    assert not list(tmp_path.glob('.omnivoice-render-*'))


def test_cpu_pack_registration_routes_exact_native_folder_and_keeps_legacy(enrolled, tmp_path, monkeypatch):
    registry, old_voice, toolkit = enrolled
    old_identity = registry.cache_identity(old_voice)
    native = toolkit / omni._CPU_NATIVE
    native.mkdir(parents=True)
    dll = native / 'libomnivoice.dll'
    dll.write_bytes(b'reviewed CPU fixture')
    monkeypatch.setattr(omni, '_CPU_DLL_SHA256', sha256(dll.read_bytes()).hexdigest())
    prepared = omni.prepare_profile(tmp_path / 'reference.wav', 'Private exact transcript.', toolkit,
        tmp_path / 'cpu-profile', name='Private profile name', languages=('ja', 'pl'),
        device='CPU', authorized=True)
    store = EngineProfileStore(tmp_path / 'library')
    # The existing registry correctly requires distinct display names for distinct voices.
    with pytest.raises(ValueError, match='distinct local profile name'):
        store.register(prepared)
    profile = store.register(prepared, name='CPU fixture')
    voice = 'local-' + profile.id + ':voice'
    assert voice != old_voice
    registry = configured_voice_registry(tmp_path / 'library')
    assert registry.cache_identity(old_voice) == old_identity
    assert registry.cache_identity(voice) != old_identity
    calls = []

    def worker(command, *, output, **kwargs):
        calls.append((command[-5], command[-4], command[-3]))
        write_wave(output, seconds=1)

    monkeypatch.setattr(omni, '_run', worker)
    registry.synthesize('今日は。', tmp_path / 'cpu-ja.wav', voice=voice, language='ja')
    registry.synthesize('Cześć.', tmp_path / 'cpu-pl.wav', voice=voice, language='pl')
    registry.synthesize('Cześć.', tmp_path / 'legacy-pl.wav', voice=old_voice, language='pl')
    assert calls == [(toolkit / omni._CPU_NATIVE, 'CPU', 'ja'),
                     (toolkit / omni._CPU_NATIVE, 'CPU', 'pl'),
                     (toolkit / omni._NATIVE, 'CPU', 'pl')]
    dll.write_bytes(b'changed CPU fixture')
    with pytest.raises(ModelManifestError, match='file changed'):
        registry.cache_identity(voice)
    assert registry.cache_identity(old_voice) == old_identity
    assert len(calls) == 3



def test_new_cpu_pack_respects_live_resource_lease(enrolled, tmp_path, monkeypatch):
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest

    registry, _, toolkit = enrolled
    native = toolkit / omni._CPU_NATIVE
    native.mkdir(parents=True)
    dll = native / 'libomnivoice.dll'
    dll.write_bytes(b'reviewed CPU lease fixture')
    monkeypatch.setattr(omni, '_CPU_DLL_SHA256', sha256(dll.read_bytes()).hexdigest())
    prepared = omni.prepare_profile(tmp_path / 'reference.wav', 'Private exact transcript.', toolkit,
        tmp_path / 'lease-profile', name='CPU lease fixture', languages=('ja', 'pl'),
        device='CPU', authorized=True)
    profile = EngineProfileStore(tmp_path / 'library').register(prepared)
    voice = 'local-' + profile.id + ':voice'
    registry = configured_voice_registry(tmp_path / 'library')
    calls = []

    def worker(command, *, output, timeout, **kwargs):
        calls.append((command[-2], timeout))
        write_wave(output, seconds=1)

    monkeypatch.setattr(omni, '_run', worker)
    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(cpu_slots=4))
    registry.synthesize('今日は。', tmp_path / 'no-lease.wav', voice=voice, language='ja')
    for count in (1, 2, 4):
        with broker.reserve(ResourceRequest(cpu_slots=count), operation_id=f'voice:{count}', timeout=0):
            registry.synthesize('今日は。', tmp_path / f'lease-{count}.wav', voice=voice, language='ja')
    with broker.reserve(ResourceRequest(cpu_slots=0, memory_bytes=1), operation_id='voice:zero', timeout=0):
        with pytest.raises(EngineUnavailable, match='no CPU slots'):
            registry.synthesize('今日は。', tmp_path / 'zero.wav', voice=voice, language='ja')
    assert not (tmp_path / 'zero.wav').exists()
    registry.synthesize('今日は。', tmp_path / 'after-lease.wav', voice=voice, language='ja')
    assert calls == [('1', 600), ('1', 600), ('2', 600), ('2', 600), ('1', 600)]


def test_cpu_lease_scope_restores_outer_and_refuses_cross_thread(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from contextvars import copy_context
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest, ResourceStateError
    from carr_library.operations.broker import current_cpu_allowance

    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(cpu_slots=4))
    assert current_cpu_allowance() is None
    with broker.reserve(ResourceRequest(cpu_slots=2), operation_id='outer', timeout=0):
        assert current_cpu_allowance() == 2
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(current_cpu_allowance).result() is None
            ctx = copy_context()
            with pytest.raises(ResourceStateError, match='another thread'):
                pool.submit(ctx.run, current_cpu_allowance).result()
        with pytest.raises(RuntimeError, match='test scope'):
            with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='inner', timeout=0):
                assert current_cpu_allowance() == 1
                raise RuntimeError('test scope')
        assert current_cpu_allowance() == 2
    assert current_cpu_allowance() is None
    assert broker.snapshot()['leases'] == []


def test_cpu_lease_scope_rejects_released_copied_context(tmp_path):
    from contextvars import copy_context
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest, ResourceStateError
    from carr_library.operations.broker import current_cpu_allowance

    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(cpu_slots=2))
    with broker.reserve(ResourceRequest(cpu_slots=2), operation_id='retained', timeout=0):
        captured = copy_context()
        assert captured.run(current_cpu_allowance) == 2
    with pytest.raises(ResourceStateError, match='not held'):
        captured.run(current_cpu_allowance)
    assert current_cpu_allowance() is None


@pytest.mark.parametrize('name', ['manifest.json', 'sample.wav', 'sample.txt'])
def test_private_omnivoice_profile_rejects_external_hardlink(enrolled, tmp_path, monkeypatch, name):
    import os

    _, _, toolkit = enrolled
    source = tmp_path / 'reference.wav'
    target = tmp_path / 'linked-profile'
    external = tmp_path / 'external-asset'
    original_write = omni.atomic_json

    def link_after_manifest(path, value):
        original_write(path, value)
        asset = path.parent / name
        external.write_bytes(asset.read_bytes())
        asset.unlink()
        os.link(external, asset)
        assert asset.stat().st_nlink == 2

    monkeypatch.setattr(omni, 'atomic_json', link_after_manifest)
    with pytest.raises(ModelManifestError, match='without hard links'):
        omni.prepare_profile(source, 'Private exact transcript.', toolkit, target,
            name='Private profile name', languages=('ja', 'pl'), device='CPU', authorized=True)
    assert not target.exists()
    assert external.is_file()
    assert external.stat().st_nlink == 1
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


@pytest.mark.parametrize('name', ['sample.wav', 'sample.txt'])
def test_private_omnivoice_profile_bounds_final_asset_verification(enrolled, tmp_path, monkeypatch, name):
    _, _, toolkit = enrolled
    target = tmp_path / 'oversized-profile'
    original_write = omni.atomic_json

    def inflate_after_manifest(path, value):
        original_write(path, value)
        with (path.parent / name).open('r+b') as stream:
            stream.truncate(omni._REF_BYTES + 16001)

    monkeypatch.setattr(omni, 'atomic_json', inflate_after_manifest)
    with pytest.raises(ModelManifestError, match='verification budget'):
        omni.prepare_profile(tmp_path / 'reference.wav', 'Private exact transcript.', toolkit,
            target, name='Private profile name', languages=('ja', 'pl'), device='CPU', authorized=True)
    assert not target.exists()
    assert not list(tmp_path.glob('.omnivoice-profile-*'))


def test_private_omnivoice_profile_passes_original_parent_identity_to_publication(
        enrolled, tmp_path, monkeypatch):
    _, _, toolkit = enrolled
    target = tmp_path / 'parent-bound-profile'
    original_parent = tmp_path.stat()
    original_publish = omni.publish_noreplace
    calls = []

    def publish(source, destination, **kwargs):
        calls.append(kwargs.get('expected_parent_identity'))
        return original_publish(source, destination, **kwargs)

    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    path, checksum = omni.prepare_profile(tmp_path / 'reference.wav', 'Private exact transcript.',
        toolkit, target, name='Private profile name', languages=('ja', 'pl'), device='CPU',
        authorized=True, return_manifest_sha=True)
    assert calls == [(original_parent.st_dev, original_parent.st_ino)]
    assert path == target / 'manifest.json'
    assert sha256(path.read_bytes()).hexdigest() == checksum


@pytest.mark.parametrize('probe', [1, 2])
@pytest.mark.parametrize('mutation', [
    'manifest.json', 'sample.wav', 'sample.txt', 'extra', 'hardlink', 'oversize', 'stop', 'none',
])
def test_private_omnivoice_profile_rechecks_after_publication_observer(
        enrolled, tmp_path, monkeypatch, probe, mutation):
    import os

    _, _, toolkit = enrolled
    source = tmp_path / 'reference.wav'
    source_bytes = source.read_bytes()
    target = tmp_path / 'late-profile'
    external = tmp_path / 'external-late'
    original_publish = omni.publish_noreplace
    stage = None
    calls = 0

    def stop():
        nonlocal calls
        if stage is None:
            return False
        calls += 1
        if calls != probe:
            return False
        if mutation == 'stop':
            return True
        if mutation == 'none':
            return False
        if mutation == 'extra':
            (stage / 'unreviewed.txt').write_bytes(b'extra')
        elif mutation == 'hardlink':
            asset = stage / 'sample.txt'
            external.write_bytes(asset.read_bytes())
            asset.unlink()
            os.link(external, asset)
        elif mutation == 'oversize':
            with (stage / 'sample.txt').open('r+b') as stream:
                stream.truncate(omni._REF_BYTES + 16001)
        else:
            # Same-size in-place modification; directory identity is unchanged.
            asset = stage / mutation
            with asset.open('r+b') as stream:
                byte = stream.read(1)
                stream.seek(0)
                stream.write(bytes([byte[0] ^ 1]))
        return False

    def publish(source_dir, destination, **kwargs):
        nonlocal stage
        stage = source_dir
        return original_publish(source_dir, destination, **kwargs)

    monkeypatch.setattr(omni, 'publish_noreplace', publish)

    def prepare():
        return omni.prepare_profile(source, 'Private exact transcript.', toolkit, target,
            name='Private profile name', languages=('ja', 'pl'), device='CPU',
            authorized=True, cancelled=stop, return_manifest_sha=True)

    if mutation == 'none':
        path, checksum = prepare()
        assert path == target / 'manifest.json'
        assert sha256(path.read_bytes()).hexdigest() == checksum
        assert (target / 'sample.wav').read_bytes() == source_bytes
        assert (target / 'sample.txt').read_text() == 'Private exact transcript.'
        assert calls == 2
    else:
        expected = InterruptedError if mutation == 'stop' else ModelManifestError
        with pytest.raises(expected):
            prepare()
        assert not target.exists()
        assert calls == probe
    assert source.read_bytes() == source_bytes
    assert not list(tmp_path.glob('.omnivoice-profile-*'))
    if mutation == 'hardlink':
        assert external.read_bytes() == b'Private exact transcript.'
        assert external.stat().st_nlink == 1


@pytest.mark.parametrize('operation', ['voices', 'segment_limit', 'cache_identity'])
@pytest.mark.parametrize('mutation', ['disable', 'remove'])
def test_omnivoice_rejects_revocation_after_admission(enrolled, monkeypatch, operation, mutation):
    registry, voice, _ = enrolled
    engine = registry.engines[voice.split(':', 1)[0]]
    selected = engine._selected
    changed = []

    def revoke(*args, **kwargs):
        result = selected(*args, **kwargs)
        if mutation == 'disable':
            engine.store.set_enabled(engine.profile_id, False)
        else:
            engine.store.remove(engine.profile_id)
        changed.append(mutation)
        return result

    monkeypatch.setattr(engine, '_selected', revoke)
    with pytest.raises(ModelManifestError, match='registration changed'):
        if operation == 'voices':
            engine.voices()
        else:
            getattr(engine, operation)(voice)
    assert changed == [mutation]


@pytest.mark.parametrize('probe', [1, 2])
@pytest.mark.parametrize('mutation', ['disable', 'remove'])
def test_omnivoice_rechecks_revocation_inside_final_publication(
        enrolled, tmp_path, monkeypatch, probe, mutation):
    registry, voice, _ = enrolled
    engine = registry.engines[voice.split(':', 1)[0]]
    real_publish = omni.publish_noreplace
    publishing = False
    calls = []

    def worker(command, *, output, **kwargs):
        write_wave(output, seconds=1)

    def publish(source, destination, **kwargs):
        nonlocal publishing
        publishing = True
        try:
            return real_publish(source, destination, **kwargs)
        finally:
            publishing = False

    def cancelled():
        if publishing:
            calls.append(True)
            if len(calls) == probe:
                if mutation == 'disable':
                    engine.store.set_enabled(engine.profile_id, False)
                else:
                    engine.store.remove(engine.profile_id)
        return False

    monkeypatch.setattr(omni, '_run', worker)
    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    output = tmp_path / 'revoked.wav'
    with pytest.raises(ModelManifestError, match='registration changed'):
        engine.synthesize('Cześć.', output, voice=voice, language='pl', cancelled=cancelled)
    assert len(calls) == probe
    assert not output.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('volume', [0, .5, 1])
@pytest.mark.parametrize('boundary', ['publisher-entry', 'post-flush'])
def test_synthesis_rejects_rewritten_pcm_even_if_metadata_coincides(
        enrolled, tmp_path, monkeypatch, volume, boundary):
    """Real file mutation, simulated coincident freshness observations only."""
    import os
    from carr_library.audio import jobs
    from carr_library import native_file_metadata

    registry, voice, _ = enrolled
    creation = {}
    if os.name != 'nt':
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                            creation.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(omni, 'stream_change_time', lambda stream: 1, raising=False)
    real_publish = omni.publish_noreplace
    mutations = []

    def worker(command, *, output, **kwargs):
        write_wave(output, seconds=1)

    def mutate(path):
        before = path.stat()
        original = path.read_bytes()
        with path.open('r+b') as stream:
            stream.seek(-1, os.SEEK_END)
            tail = stream.read(1)
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([tail[0] ^ 1]))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert path.read_bytes() != original
        assert jobs.file_identity(path.stat()) == jobs.file_identity(before)
        mutations.append(path)

    def publish(source, destination, **kwargs):
        if boundary == 'publisher-entry':
            mutate(source)
        else:
            original_callback = kwargs['cancelled']
            calls = 0

            def callback():
                nonlocal calls
                calls += 1
                if calls == 2:
                    mutate(source)
                return original_callback()

            kwargs['cancelled'] = callback
        return real_publish(source, destination, **kwargs)

    monkeypatch.setattr(omni, '_run', worker)
    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    output = tmp_path / 'rejected-rewrite.wav'
    with pytest.raises((RuntimeError, ValueError), match='changed'):
        registry.synthesize('Cześć.', output, voice=voice, language='pl', volume=volume)
    assert len(mutations) == 1
    assert not output.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('probe', [1, 2])
@pytest.mark.parametrize('target', ['loader', 'reference', 'transcript'])
def test_synthesis_rejects_input_mutation_inside_final_publication(
        enrolled, tmp_path, monkeypatch, probe, target):
    """The actual publisher must not admit PCM after a late input mutation."""
    import os

    registry, voice, toolkit = enrolled
    engine = registry.engines[voice.split(':', 1)[0]]
    path = {'loader': toolkit / omni._SCRIPT,
            'reference': tmp_path / 'profile' / omni._WAV,
            'transcript': tmp_path / 'profile' / omni._TRANSCRIPT}[target]
    real_publish = omni.publish_noreplace
    mutations = []

    def worker(command, *, output, **kwargs):
        write_wave(output, seconds=1)

    def publish(source, destination, **kwargs):
        original_callback = kwargs['cancelled']
        calls = 0

        def callback():
            nonlocal calls
            calls += 1
            if calls == probe:
                before = path.stat()
                original = path.read_bytes()
                with path.open('r+b') as stream:
                    stream.seek(-1, os.SEEK_END)
                    stream.write(bytes([original[-1] ^ 1]))
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                assert path.stat().st_size == before.st_size
                assert path.stat().st_mtime_ns == before.st_mtime_ns
                assert path.read_bytes() != original
                mutations.append(path)
            return original_callback()

        kwargs['cancelled'] = callback
        return real_publish(source, destination, **kwargs)

    monkeypatch.setattr(omni, '_run', worker)
    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    output = tmp_path / 'rejected-input.wav'
    with pytest.raises(ModelManifestError):
        engine.synthesize('Cześć.', output, voice=voice, language='pl')
    assert mutations == [path]
    assert not output.exists()
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('operation', ['enroll', 'synthesize'])
def test_final_publication_does_not_invoke_bound_progress_observer(
        enrolled, tmp_path, monkeypatch, operation):
    from carr_library.progress import ProgressHub, current_progress, report_progress

    registry, voice, toolkit = enrolled
    active = False
    ticks = []
    probes = []

    def clock():
        assert not active, 'A progress observer ran inside final publication authority'
        ticks.append(len(ticks) + 1)
        return float(ticks[-1])

    reporter = ProgressHub(clock=clock).start('Synthetic publication authority')
    real_publish = omni.publish_noreplace

    def publish(source, destination, **kwargs):
        original = kwargs['cancelled']

        def callback():
            nonlocal active
            active = True
            try:
                probes.append(1)
                return original()
            finally:
                active = False

        kwargs['cancelled'] = callback
        return real_publish(source, destination, **kwargs)

    monkeypatch.setattr(omni, 'publish_noreplace', publish)
    monkeypatch.setattr(omni, '_run', lambda command, *, output, **kwargs:
                        write_wave(output, seconds=1))
    with reporter.bind():
        if operation == 'enroll':
            result = omni.prepare_profile(tmp_path / 'reference.wav',
                'Synthetic exact transcript.', toolkit, tmp_path / 'observer-profile',
                name='Observer fixture', languages=('ja', 'pl'), device='CPU', authorized=True)
        else:
            result = registry.synthesize('Cześć.', tmp_path / 'observer.wav',
                                         voice=voice, language='pl')
        assert result.is_file()
        assert current_progress() is reporter
        count = len(ticks)
        assert count > 1, 'Ordinary verification must still report progress'
        report_progress(phase='After final authority')
        assert len(ticks) == count + 1
    assert len(probes) == 2
