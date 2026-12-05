"""Reader, Studio and saved aliases forward the same real lease to opt-in engines."""
from types import SimpleNamespace

import pytest

from carr_library.audio import omnivoice_avx2 as adapter
from carr_library.audio import kx47_omnivoice as legacy
from carr_library.audio import production
from carr_library.audio.engines import VoiceRegistry, synthesize_with_resources
from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest, ResourceUnavailable
from carr_library.reader.live_speech import SpeechSelection, SpeechSession, SpeechSettings
from tests.audio.voice_profile_fixtures import InstalledEngine, bound, prepared, wav


class AdmittedEngine(InstalledEngine):
    max_segment_chars = 400

    def __init__(self, store):
        super().__init__()
        self.store, self.received, self.hook = store, [], lambda: None

    def synthesize_admitted(self, text, output, *, resource_lease, cancelled=lambda: False, **settings):
        callback = adapter.borrowed_lease(self.store, resource_lease, cancelled)
        assert callback() is False
        assert resource_lease.broker.snapshot()['leases'] == [resource_lease.record]
        self.received.append(resource_lease)
        self.hook()
        return super().synthesize(text, output, cancelled=callback, **settings)


def broker_for(root):
    return ResourceBroker.for_app(root, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=64 * 1024**2, min_free_disk_bytes=0))


def test_legacy_adapter_keeps_its_original_strict_call_signature(tmp_path):
    calls = []
    class StrictLegacy:
        id = 'legacy'
        def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0,
                       volume=1, cancelled=lambda: False):
            calls.append((text, voice, language, rate, pitch, volume))
            return wav(output)
    registry = VoiceRegistry((StrictLegacy(),))
    token = object()
    target = tmp_path / 'legacy.wav'
    assert synthesize_with_resources(registry, 'Text.', target, resource_lease=token,
        voice='legacy:voice', language='uk', rate=1, pitch=-1, volume=.5) == target
    assert calls == [('Text.', 'legacy:voice', 'uk', 1, -1, .5)]


def test_opt_in_refusal_propagates_without_calling_legacy_fallback(tmp_path):
    first = ResourceUnavailable('Named admission refused.')
    class Refusing:
        def synthesize_admitted(self, *args, **kwargs):
            raise first
        def synthesize(self, *args, **kwargs):
            pytest.fail('An opt-in admission failure selected the legacy entrypoint.')
    with pytest.raises(ResourceUnavailable) as raised:
        synthesize_with_resources(Refusing(), 'Text.', tmp_path / 'output.wav',
                                  resource_lease=None, voice='fixture:installed')
    assert raised.value is first


def test_new_family_direct_synthesis_requires_real_lease_before_toolkit_access(tmp_path):
    store = SimpleNamespace(library_root=tmp_path)
    with pytest.raises(ResourceUnavailable, match='current admitted speech resource lease'):
        adapter.synthesize(SimpleNamespace(store=store), None, ('uk',), 'Тест.', tmp_path / 'output.wav',
            voice='kx47-omnivoice:test', language='uk', volume=1, cancelled=lambda: False,
            resource_lease=None)
    assert not (tmp_path / 'output.wav').exists()


def test_reader_forwards_live_two_cpu_lease_and_releases_only_after_return(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    engine = AdmittedEngine(SimpleNamespace(library_root=root))
    registry = VoiceRegistry((engine,))
    broker = broker_for(root)
    text = 'Перше речення. Друге речення.'
    session = SpeechSession(root, text, SpeechSettings('fixture:installed', 'uk'),
        SpeechSelection(0, len(text)), registry=registry, broker=broker, temporary_parent=tmp_path)
    try:
        first = session.render_next()
        assert len(engine.received) == 1 and first.path.is_file()
        lease = engine.received[0]
        assert lease.request.cpu_slots == 2 and lease.request.memory_bytes == broker.limits.memory_bytes
        assert lease.broker is broker
        assert broker.snapshot()['leases'] == []
        session.release(completed=True)
        second = session.render_next()
        assert len(engine.received) == 2 and second.path.is_file()
        assert engine.received[1] is not lease
        assert broker.snapshot()['leases'] == []
        session.release(completed=True)
        assert session.render_next() is None
    finally:
        session.close()


def test_saved_managed_voice_alias_retains_exact_lease_through_both_registries(tmp_path):
    store, original, saved = prepared(tmp_path)
    original_bytes = original.read_bytes()
    engine = AdmittedEngine(store)
    _, base, registry, voice = bound(store, saved, engine=engine)
    broker = broker_for(store.library_root)
    target = tmp_path / 'managed.wav'
    with broker.reserve(ResourceRequest(cpu_slots=2, memory_bytes=broker.limits.memory_bytes),
                        operation_id='managed-speech', timeout=0) as lease:
        assert synthesize_with_resources(registry, 'Тест.', target, resource_lease=lease,
                                          voice=voice, language='uk') == target
        assert engine.received == [lease]
        assert broker.snapshot()['leases'] == [lease.record]
    assert target.is_file() and original.read_bytes() == original_bytes
    assert broker.snapshot()['leases'] == []
    assert not list(tmp_path.glob('.managed-voice-*'))


def test_studio_actual_scheduler_passes_lease_to_segment_before_native_boundary(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    engine = AdmittedEngine(SimpleNamespace(library_root=root))
    registry = VoiceRegistry((engine,))
    broker = broker_for(root)
    class HandoffObserved(RuntimeError):
        pass
    first = HandoffObserved('Stop at the inert synthesis boundary.')
    def boundary():
        assert len(engine.received) == 1
        lease = engine.received[0]
        assert lease.broker is broker and lease.request.cpu_slots == 2
        assert lease.request.memory_bytes == broker.limits.memory_bytes
        assert broker.snapshot()['leases'] == [lease.record]
        raise first
    engine.hook = boundary
    # No FFmpeg process is needed before the controlled synthesis stop. Keep
    # actual plan, scheduler, cache, resource reservation and segment dispatch.
    monkeypatch.setattr(production.audio, 'ffmpeg_identity',
                        lambda *a, **k: {'fixture': 'no-ffmpeg-execution-before-synthesis'})
    plan = production.parse_script('[output sample_rate=8000 stems=false]\nТест.',
                                   voice='fixture:installed', language='uk')
    with pytest.raises(HandoffObserved) as raised:
        production.render_project(plan, tmp_path / 'studio', engine=registry,
                                  ffmpeg='unused-fixed-boundary', broker=broker)
    assert raised.value is first
    assert len(engine.received) == 1
    assert broker.snapshot()['leases'] == []


def test_cpu_avx2_enrollment_dispatch_is_explicit_and_preserves_parameters(tmp_path, monkeypatch):
    calls = []
    result = (tmp_path / 'manifest.json', 'a' * 64)
    def selected(*args, **kwargs):
        calls.append((args, kwargs))
        return result
    monkeypatch.setattr(adapter, 'prepare_profile', selected)
    stopped = lambda: False
    args = (tmp_path / 'reference.wav', 'reference text', tmp_path / 'toolkit', tmp_path / 'profile')
    assert legacy.prepare_profile(*args, name='Voice', languages=('uk',), device='CPU-AVX2',
        authorized=True, cancelled=stopped, return_manifest_sha=True) == result
    assert calls == [(args, {'name': 'Voice', 'languages': ('uk',), 'authorized': True,
                            'cancelled': stopped, 'return_manifest_sha': True})]


def test_unknown_runtime_family_never_falls_back_to_legacy_profile_validation(tmp_path):
    cfg = dict(profile_format=2, toolkit_root=str(tmp_path), owner_authorized=True,
        device='CPU', languages=['uk'], interpreter_sha256='1' * 64,
        runtime=adapter.runtime_id(), runtime_family='unknown-family',
        toolkit_manifest_sha256='2' * 64)
    selected = SimpleNamespace(engine='kx47-omnivoice',
        files=((adapter.WAV, '3' * 64), (adapter.TRANSCRIPT, '4' * 64)),
        settings=cfg, personal_noncommercial=True, trusted_weights=True, license_accepted=True)
    with pytest.raises(ValueError, match='explicitly prepared OmniVoice AVX2/FMA'):
        legacy.profile_parameters(selected)


def test_declining_enrollment_authority_does_not_reach_either_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, 'prepare_profile', lambda *a, **k: pytest.fail('Unauthorized enrollment.'))
    with pytest.raises(PermissionError):
        legacy.prepare_profile(tmp_path / 'reference.wav', 'text', tmp_path / 'toolkit',
            tmp_path / 'profile', name='Voice', languages=('uk',), device='CPU-AVX2', authorized=False)


@pytest.fixture
def local_toolkit(tmp_path, monkeypatch):
    """Inert complete inventory exercises actual enrollment I/O, never native loading."""
    from hashlib import sha256
    from carr_library.audio import omnivoice_avx2_contract as contract
    from carr_library.audio.jobs import atomic_json
    from carr_library.audio.models import digest
    toolkit = tmp_path / 'toolkit'
    toolkit.mkdir()
    assets = {}
    for name in contract.ASSETS:
        path = toolkit / name
        path.parent.mkdir(exist_ok=True)
        data = ('inert enrollment fixture:' + name).encode()
        path.write_bytes(data)
        assets[name] = {'bytes': len(data), 'sha256': sha256(data).hexdigest()}
    monkeypatch.setattr(contract, 'ASSETS', assets)
    files = {name: row['sha256'] for name, row in assets.items()}
    settings = dict(contract.TOOLKIT_SETTINGS)
    atomic_json(toolkit / contract.TOOLKIT_MANIFEST, {
        'schema_version': 1, 'engine': adapter.ENGINE, 'model_id': contract.FAMILY,
        'revision': digest({'files': files, 'settings': settings}),
        'license': contract.LICENSE, 'files': files, 'settings': settings,
        'license_accepted': True, 'trusted_weights': True, 'personal_noncommercial': True})
    python = tmp_path / 'application-python.exe'
    python.write_bytes(b'inert application executable identity, never executed')
    monkeypatch.setattr(adapter.sys, 'executable', str(python))
    monkeypatch.setattr(adapter, 'owned_call', lambda *a, **k: pytest.fail('Enrollment executed native work.'))
    reference = wav(tmp_path / 'authorized-reference.wav')
    return toolkit, python, reference


def test_saved_avx2_enrollment_binds_exact_toolkit_current_interpreter_and_independent_reference(
        local_toolkit, tmp_path, monkeypatch):
    from hashlib import sha256
    from carr_library.audio import omnivoice_avx2_contract as contract
    from carr_library.audio.model_manifest import LocalModelManifest
    import os
    toolkit, python, reference = local_toolkit
    original = reference.read_bytes()
    published = []
    publish = adapter.publish_noreplace
    def checked_publish(stage, destination, **options):
        published.append(options)
        assert options['expected_parent_identity'] == (tmp_path.stat().st_dev, tmp_path.stat().st_ino)
        assert options['expected_stage_identity'] == adapter._replacement_identity(stage.stat())
        return publish(stage, destination, **options)
    monkeypatch.setattr(adapter, 'publish_noreplace', checked_publish)
    path, expected = legacy.prepare_profile(reference, 'Авторизований текст.', toolkit,
        tmp_path / 'profile', name='Reviewed voice', languages=('uk',), device='CPU-AVX2',
        authorized=True, return_manifest_sha=True)
    selected = LocalModelManifest.load(path, expected_sha256=expected)
    assert selected.verify(require_complete=True, require_unlinked=True)['files'] == 2
    assert selected.settings['runtime_family'] == contract.FAMILY
    assert selected.settings['interpreter_sha256'] == sha256(python.read_bytes()).hexdigest()
    assert selected.settings['toolkit_manifest_sha256'] == sha256(
        (toolkit / contract.TOOLKIT_MANIFEST).read_bytes()).hexdigest()
    assert selected.settings['runtime'] == adapter.runtime_id()
    assert legacy.profile_parameters(selected) == ('uk',)
    assert not os.path.samefile(reference, selected.asset(adapter.WAV))
    assert reference.read_bytes() == original
    assert len(published) == 1
    with legacy.profile_runtime(selected, lambda: False) as admitted:
        assert admitted[0] == toolkit and admitted[1] == python and admitted[3] == contract.LANGUAGES


@pytest.mark.parametrize('changed', ['interpreter', 'native', 'toolkit-manifest'])
def test_saved_avx2_profile_refuses_changed_bound_runtime(local_toolkit, tmp_path, changed):
    from carr_library.audio.model_manifest import LocalModelManifest
    toolkit, python, reference = local_toolkit
    path = legacy.prepare_profile(reference, 'Авторизований текст.', toolkit,
        tmp_path / 'profile', name='Reviewed voice', languages=('uk',), device='CPU-AVX2', authorized=True)
    manifest = LocalModelManifest.load(path)
    selected = {'interpreter': python, 'native': toolkit / 'native/libomnivoice.dll',
                'toolkit-manifest': toolkit / 'toolkit.json'}[changed]
    selected.write_bytes(selected.read_bytes() + b'\n')
    with pytest.raises(ValueError):
        with legacy.profile_runtime(manifest, lambda: False):
            pytest.fail('A changed saved-profile runtime was admitted.')
    assert not list(tmp_path.glob('.omnivoice-avx2-profile-*'))


def test_saved_avx2_profile_does_not_overwrite_existing_private_destination(local_toolkit, tmp_path):
    toolkit, python, reference = local_toolkit
    destination = tmp_path / 'profile'
    destination.mkdir()
    marker = destination / 'owner.txt'
    marker.write_text('existing voice owner')
    with pytest.raises(FileExistsError):
        legacy.prepare_profile(reference, 'Авторизований текст.', toolkit, destination,
            name='Reviewed voice', languages=('uk',), device='CPU-AVX2', authorized=True)
    assert marker.read_text() == 'existing voice owner'
    assert not list(tmp_path.glob('.omnivoice-avx2-profile-*'))


def registered_language_profile(local_toolkit, tmp_path, languages=None):
    """Persist the real registration; use inert fixed files and no native execution."""
    from carr_library.audio import omnivoice_avx2_contract as contract
    from carr_library.runtime_settings import EngineProfileStore
    toolkit, _, reference = local_toolkit
    path, expected = legacy.prepare_profile(reference, 'Авторизований текст.', toolkit,
        tmp_path / 'catalog-profile', name='Declared language voice',
        languages=contract.LANGUAGES if languages is None else languages,
        device='CPU-AVX2', authorized=True, return_manifest_sha=True)
    root = tmp_path / 'catalog-library'
    root.mkdir()
    store = EngineProfileStore(root)
    registered = store.register(path, expected_sha256=expected)
    engine = legacy.OmniVoiceEngine(store, registered)
    return store, engine, VoiceRegistry((engine,)), reference


def test_registered_voice_preserves_all_646_declarations_without_qualifying_the_canonical_catalog(
        local_toolkit, tmp_path):
    from carr_library.audio import omnivoice_avx2_contract as contract
    from carr_library.language_qualification.catalog import build_capability_matrix
    import os
    store, engine, registry, reference = registered_language_profile(local_toolkit, tmp_path)
    voices = registry.voices()
    assert len(voices) == 1 and voices[0].id == engine.voice_id
    assert voices[0].languages == contract.LANGUAGES and len(voices[0].languages) == 646
    manifest = store.admit(engine.profile_id, engine=legacy.ENGINE).manifest
    assert legacy.profile_parameters(manifest) == contract.LANGUAGES
    assert not os.path.samefile(reference, manifest.asset(adapter.WAV))
    assert reference.read_bytes() == manifest.asset(adapter.WAV).read_bytes()
    assert {path.relative_to(manifest.root).as_posix() for path in manifest.root.rglob('*') if path.is_file()} == {
        'manifest.json', adapter.WAV, adapter.TRANSCRIPT}
    matrix = build_capability_matrix(voices=voices)
    assert len(matrix.catalog.entries) == len(matrix.entries) == 135
    assert matrix.summary()['qualified_entries'] == matrix.summary()['execution_observations'] == 0
    assert all(not capability.observations and capability.status != 'verified'
               for language in matrix.entries for capability in language.capabilities)


@pytest.mark.parametrize('language', ['uk', 'en', 'kbt', 'aom'])
def test_registry_selection_preserves_declared_language_and_real_lease_to_owned_worker_boundary(
        local_toolkit, tmp_path, monkeypatch, language):
    from carr_library.audio import omnivoice_avx2_worker as worker
    store, engine, registry, reference = registered_language_profile(local_toolkit, tmp_path)
    original = reference.read_bytes()
    broker = broker_for(store.library_root)
    target, calls = tmp_path / 'selected-language.wav', []
    class WorkerBoundary(RuntimeError):
        pass
    first = WorkerBoundary('Stop before executing the inert native worker.')
    def boundary(command, **options):
        assert options['cancelled']() is False
        request = worker._read_request(command[-3], command[-2])
        assert request['language'] == language
        assert request['text'] == 'Selected language source contract.'
        assert command[-1].name == 'speech.wav' and not command[-1].exists()
        held = broker.snapshot()['leases']
        assert len(held) == 1 and held[0]['request']['cpu_slots'] == 2
        assert held[0]['request']['memory_bytes'] == broker.limits.memory_bytes
        calls.append((request, held[0]['id']))
        raise first
    monkeypatch.setattr(adapter, 'owned_call', boundary)
    with broker.reserve(ResourceRequest(cpu_slots=2, memory_bytes=broker.limits.memory_bytes),
                        operation_id='selected-native-language', timeout=0) as lease:
        with pytest.raises(WorkerBoundary) as caught:
            synthesize_with_resources(registry, 'Selected language source contract.', target,
                resource_lease=lease, voice=engine.voice_id, language=language)
        assert caught.value is first
        assert calls[0][1] == lease.record['id'] and len(calls) == 1
        assert broker.snapshot()['leases'] == [lease.record]
    assert broker.snapshot()['leases'] == []
    assert not target.exists() and reference.read_bytes() == original
    assert not list(tmp_path.glob('.omnivoice-avx2-render-*'))


def test_existing_uk_subset_profile_does_not_silently_add_unselected_english(local_toolkit, tmp_path):
    from carr_library.audio.engines import EngineUnavailable
    store, engine, registry, reference = registered_language_profile(local_toolkit, tmp_path, ('uk',))
    assert registry.voices()[0].languages == ('uk',)
    broker = broker_for(store.library_root)
    target = tmp_path / 'unselected-language.wav'
    with broker.reserve(ResourceRequest(cpu_slots=2, memory_bytes=broker.limits.memory_bytes),
                        operation_id='unselected-native-language', timeout=0) as lease:
        with pytest.raises(EngineUnavailable, match='declared by this OmniVoice voice'):
            synthesize_with_resources(registry, 'An unselected language.', target,
                resource_lease=lease, voice=engine.voice_id, language='en')
        assert broker.snapshot()['leases'] == [lease.record]
    assert not target.exists() and broker.snapshot()['leases'] == []


@pytest.mark.parametrize('language', ['uk-UA', 'zzz'])
def test_backend_cannot_enroll_a_code_absent_from_its_exact_native_declarations(
        local_toolkit, tmp_path, language):
    toolkit, _, reference = local_toolkit
    with pytest.raises(ValueError, match='declared by the reviewed OmniVoice package'):
        legacy.prepare_profile(reference, 'Авторизований текст.', toolkit,
            tmp_path / 'not-declared-profile', name='Unmatched code', languages=(language,),
            device='CPU-AVX2', authorized=True)
    assert not (tmp_path / 'not-declared-profile').exists()
    assert not list(tmp_path.glob('.omnivoice-avx2-profile-*'))
