"""Host lifecycle tests using original synthetic prepared data, never voice models.

Actual reference PCM, consent tokens, native locks, package files, complete
manifests, registry CAS and encrypted envelopes are exercised. Only the external
installed owner child is replaced by a closed synthetic package-operation seam;
this does not qualify that external engine, private profile or acoustic output.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace
import wave
import zipfile

import pytest

from carr_library.audio import engines, voice_references as references
from carr_library.audio import voice_package_maintenance as maintenance
from carr_library.audio import voice_runtime_guard as guard
from carr_library.audio import voice_package_worker as worker
from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
from carr_library.audio.dordiai_discovery import DISCOVERY_PROTOCOL, REQUIRED_HELPERS
from carr_library.audio.jobs import atomic_json, checked_directory
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
from carr_library.sync import crypto


def write_wave(path):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 240)


def consent():
    return {'speaker': 'Synthetic speaker', 'authority': 'self',
            'rights_basis': 'Explicit test-only synthetic reference grant',
            'uses': ['prepare', 'synthesize', 'export'], 'issued_utc': '2026-11-28T00:00:00Z',
            'expires_utc': None, 'attested': True}


def package_document(version='1.0.0', identity='demo'):
    payload = b'Original synthetic prepared bytes; not a real neural profile.'
    document = {'format': 'dordiai-voice-package', 'format_version': 1,
        'id': identity, 'version': version, 'name': 'Synthetic prepared voice',
        'engine': {'id': 'holos', 'compatibility_version': 1}, 'languages': ['uk'],
        'styles': ['neutral'], 'provenance': {'source': 'original synthetic fixture', 'license': 'test only'},
        'requires': [], 'files': {'profile.npy': {'role': 'holos_profile', 'size_bytes': len(payload),
                     'sha256': hashlib.sha256(payload).hexdigest()}}}
    return document, payload


def make_package(path, version='1.0.0', identity='demo'):
    document, payload = package_document(version, identity)
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('voice-package.json', guard.json_bytes(document))
        archive.writestr('profile.npy', payload)
    return {'engine': 'holos', 'id': identity, 'version': version,
            'manifest_sha256': hashlib.sha256(guard.json_bytes(document)).hexdigest()}


@pytest.fixture
def rig(tmp_path, monkeypatch):
    machine = tmp_path / 'machine-admission'
    monkeypatch.setattr(guard, '_state_home', lambda: checked_directory(machine, create=True))
    monkeypatch.setattr(references, '_now', lambda: datetime(2026, 11, 28, 12, tzinfo=timezone.utc))
    library, runtime = tmp_path / 'library', tmp_path / 'runtime'
    library.mkdir()
    refs = runtime / 'models' / 'voices'
    refs.mkdir(parents=True)
    (runtime / 'python').mkdir()
    (runtime / 'python' / 'python.exe').write_bytes(b'Explicit synthetic interpreter marker; never executed.')
    (runtime / 'nvda_worker.py').write_text('# Original synthetic marker; never imported.\n', encoding='utf-8')
    helper_names = set(REQUIRED_HELPERS) | set(worker.OWNER_FILES)
    for name in helper_names:
        (runtime / name).write_text('# Original synthetic helper: ' + name + '\n', encoding='utf-8')
    (refs / 'catalog.json').write_text('{"legacy":"Legacy","demo":"Forbidden legacy fallback"}', encoding='utf-8')
    hashes = {name: hashlib.sha256((runtime / name).read_bytes()).hexdigest() for name in worker.OWNER_FILES}
    monkeypatch.setattr(maintenance, 'OWNER_FILES', hashes)
    manifest = runtime / 'installation.json'
    document = {'schema_version': 1, 'engine': 'dordiai-voices', 'model_id': 'synthetic-runtime',
        'revision': 'a' * 40, 'license': 'Synthetic fixture only', 'license_accepted': True, 'trusted_weights': True,
        'files': {p.relative_to(runtime).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in runtime.rglob('*') if p.is_file()},
        'settings': {'protocol': 'nvda-worker-jsonl-pcm24k-v1', 'python': 'python/python.exe',
                     'worker': 'nvda_worker.py', 'catalog': 'models/voices/catalog.json'}}
    manifest.write_bytes(guard.json_bytes(document))
    store = EngineProfileStore(library)
    profile = store.register(manifest, name='Synthetic prepared runtime')
    service = maintenance.VoicePackageService(library)
    reference_service = references.VoiceReferenceService(library)
    source = tmp_path / 'source.wav'
    write_wave(source)
    reference = reference_service.prepare_import(source, name='Synthetic reference', consent=consent(),
                    threshold_dbfs=-40, minimum_seconds=.002)
    archive = tmp_path / 'prepared.zip'
    package = make_package(archive)
    events = []
    context = SimpleNamespace(root=library, runtime=runtime, refs=refs, manifest=manifest, document=document,
        store=store, profile=profile, service=service, reference_service=reference_service,
        reference=reference, source=source, archive=archive, package=package,
        events=events, fail_after=None, machine=machine, tmp=tmp_path)

    def inspect_archive(path):
        with zipfile.ZipFile(path) as data:
            doc = json.loads(data.read('voice-package.json'))
            assert set(data.namelist()) == {'voice-package.json', *doc['files']}
            for name, entry in doc['files'].items():
                raw = data.read(name)
                assert len(raw) == entry['size_bytes'] and hashlib.sha256(raw).hexdigest() == entry['sha256']
        return doc

    def identity(doc):
        return {'engine': doc['engine']['id'], 'id': doc['id'], 'version': doc['version'],
                'manifest_sha256': hashlib.sha256(guard.json_bytes(doc)).hexdigest()}

    def owner_call(engine, action, *, cancelled, **values):
        maintenance._cancel(cancelled)
        maintenance._owner_pins(engine)
        events.append(action)
        root = refs / 'packages'
        index = root / 'voice-packages.json'
        state = json.loads(index.read_bytes()) if index.exists() else {'format_version': 1, 'active': {}}
        selected = values.get('package')
        def save():
            if state.get('inactive'):
                state['format_version'] = 2
            else:
                state.pop('inactive', None)
                state['format_version'] = 1
            atomic_json(index, state)
        if action == 'inspect':
            doc = inspect_archive(values['source'])
            reply = {'package': identity(doc), 'name': doc['name'],
                     'languages': doc['languages'], 'styles': doc['styles']}
        elif action == 'install':
            doc = inspect_archive(values['source'])
            assert identity(doc) == selected
            target = root / doc['id'] / doc['version']
            target.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(values['source']) as data:
                for name in data.namelist():
                    (target / name).write_bytes(data.read(name))
            state['active'][doc['id']] = doc['version']
            state.get('inactive', {}).pop(doc['id'], None)
            save()
            reply = {'package': selected}
        elif action == 'activate':
            doc = json.loads((root / selected['id'] / selected['version'] / 'voice-package.json').read_bytes())
            assert identity(doc) == selected
            state['active'][selected['id']] = selected['version']
            state.get('inactive', {}).pop(selected['id'], None)
            save()
            reply = {'package': selected}
        elif action in ('deactivate', 'delete'):
            version = state['active'].pop(selected['id'], state.get('inactive', {}).get(selected['id']))
            if version is None:
                raise ValueError('Synthetic owner has no registered package.')
            state.setdefault('inactive', {})[selected['id']] = version
            save()
            if action == 'delete':
                if context.fail_after == 'deactivate':
                    raise OSError('Synthetic retained deletion failure.')
                import shutil
                target = root / selected['id']
                if target.exists():
                    shutil.rmtree(target)
                state['inactive'].pop(selected['id'])
                save()
            reply = {'package': selected}
        elif action == 'export':
            source_dir = root / selected['id'] / selected['version']
            doc = json.loads((source_dir / 'voice-package.json').read_bytes())
            assert identity(doc) == selected
            with zipfile.ZipFile(values['output'], 'w') as output:
                output.writestr('voice-package.json', guard.json_bytes(doc))
                for name in doc['files']:
                    output.write(source_dir / name, name)
            raw = Path(values['output']).read_bytes()
            reply = {'package': selected, 'archive_sha256': hashlib.sha256(raw).hexdigest(),
                     'archive_bytes': len(raw)}
        elif action == 'list':
            rows = []
            for name, version in {**state['active'], **state.get('inactive', {})}.items():
                directory = root / name
                versions = []
                if directory.exists():
                    for item in directory.iterdir():
                        file = item / 'voice-package.json'
                        if file.exists():
                            versions.append(identity(json.loads(file.read_bytes())))
                rows.append({'id': name, 'version': version, 'name': name,
                    'state': ('installed' if name in state['active'] else 'inactive') if versions else 'unavailable',
                    'active': name in state['active'], 'versions': versions})
            reply = {'packages': rows}
        else:
            raise AssertionError(action)
        if context.fail_after == action:
            raise OSError('Synthetic post-mutation owner response failure.')
        maintenance._cancel(cancelled)
        return {'schema': worker.PROTOCOL, 'action': action, **reply}

    monkeypatch.setattr(maintenance, '_call', owner_call)

    def discover(command, **kwargs):
        assert Path(command[4]).name == 'dordiai_discovery.py'
        assert not kwargs['cancelled']()
        catalog = json.loads((refs / 'catalog.json').read_bytes())
        index = refs / 'packages' / 'voice-packages.json'
        if index.exists():
            for name, version in json.loads(index.read_bytes())['active'].items():
                document = json.loads((refs / 'packages' / name / version / 'voice-package.json').read_bytes())
                catalog[name] = document['name']
        return json.dumps({'protocol': DISCOVERY_PROTOCOL,
            'languages': [{'code': 'uk', 'name': 'Synthetic Ukrainian', 'resources_present': True,
                           'status': 'present', 'partial_variant': False, 'interactive_reading_ready': None,
                           'route': 'ukrainian'}],
            'voices': [{'id': name, 'name': label, 'languages': ['uk']} for name, label in catalog.items()]}).encode()

    monkeypatch.setattr(engines, '_run', discover)
    def stream(adapter, command, request, target, cancelled):
        assert not cancelled()
        assert request['profile'] in {'legacy', 'demo'}
        events.append('synthesize')
        write_wave(target)
    monkeypatch.setattr(engines.DordiaiVoicesEngine, '_stream', stream)
    return context


def current_reference(rig):
    return rig.reference_service.get(rig.reference['id'])


def install(rig, *, archive=None, package=None):
    archive = rig.archive if archive is None else archive
    package = rig.package if package is None else package
    record = current_reference(rig)
    return rig.service.install(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], source=archive,
        expected_source_sha256=hashlib.sha256(Path(archive).read_bytes()).hexdigest(), package=package)


def readmit(rig):
    review = rig.service.review(rig.profile.id)
    return rig.service.readmit(rig.profile.id, expected_inventory_sha256=review['inventory_sha256'],
        expected_manifest_sha256=review['proposed_manifest_sha256'], name=rig.profile.name)


def adapter(rig):
    return engines.DordiaiVoicesEngine(rig.store.snapshot().profile(rig.profile.id).manifest_path)


def test_inspection_verifies_selected_archive_without_minting_admission(rig):
    result = rig.service.inspect(rig.profile.id, rig.archive)
    assert result['package'] == rig.package and result['protected'] is False
    assert result['source_sha256'] == hashlib.sha256(rig.archive.read_bytes()).hexdigest()
    assert current_reference(rig)['package_binding'] is None
    assert rig.store.snapshot().profile(rig.profile.id).enabled
    assert not (rig.refs / 'packages').exists()


def test_install_disables_every_direct_route_until_explicit_complete_readmission(rig):
    original = rig.manifest.read_bytes()
    receipt = install(rig)
    assert receipt.status == 'WAITING_RUNTIME_REVIEW' and receipt.owner_state == 'active'
    assert not rig.store.snapshot().profile(rig.profile.id).enabled
    direct = adapter(rig)
    for operation in (lambda: direct.voices(), lambda: direct.cache_identity('dordiai-voices:demo'),
                      lambda: direct.synthesize('Synthetic.', rig.tmp / 'denied.wav', voice='dordiai-voices:demo')):
        with pytest.raises(ModelManifestError, match='readmission'):
            operation()
    assert not (rig.tmp / 'denied.wav').exists()
    review = rig.service.review(rig.profile.id)
    assert review['proposed_manifest']['files']['installation.json'] == hashlib.sha256(original).hexdigest()
    result = readmit(rig)
    assert result['profile_id'] == rig.profile.id and result['enabled']
    assert rig.manifest.read_bytes() == original
    assert result['manifest_path'] != str(rig.manifest)
    assert Path(result['manifest_path']).read_bytes() == guard.json_bytes(review['proposed_manifest'])
    assert LocalModelManifest.load(result['manifest_path']).verify(require_complete=True)['files'] == review['files']
    voice = 'dordiai-voices:demo'
    assert voice in [row.id for row in adapter(rig).voices()]
    output = adapter(rig).synthesize('Synthetic.', rig.tmp / 'admitted.wav', voice=voice, language='uk')
    assert output.exists() and rig.events.count('synthesize') == 1


@pytest.mark.parametrize('which', ['inventory', 'manifest'])
def test_readmission_requires_both_exact_reviewed_identities(rig, which):
    install(rig)
    reviewed = rig.service.review(rig.profile.id)
    values = dict(expected_inventory_sha256=reviewed['inventory_sha256'],
                  expected_manifest_sha256=reviewed['proposed_manifest_sha256'])
    values['expected_' + which + '_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='proposal changed'):
        rig.service.readmit(rig.profile.id, name='Synthetic', **values)
    assert not rig.store.snapshot().profile(rig.profile.id).enabled
    assert not list(rig.runtime.glob('carr-voice-*.json'))


def test_nonpackage_change_blocks_retry_and_manifest_proposal(rig):
    install(rig)
    path = rig.runtime / 'nvda_worker.py'
    path.write_bytes(path.read_bytes() + b'# changed\n')
    with pytest.raises(ModelManifestError, match='non-package'):
        rig.service.review(rig.profile.id)
    assert not rig.store.snapshot().profile(rig.profile.id).enabled


def test_failed_owner_response_retains_disabled_state_and_actual_observed_files(rig):
    rig.fail_after = 'install'
    receipt = install(rig)
    assert receipt.status == 'INCOMPLETE_RETAINED'
    assert (rig.refs / 'packages/demo/1.0.0/profile.npy').is_file()
    assert not rig.store.snapshot().profile(rig.profile.id).enabled
    with pytest.raises(ModelManifestError, match='readmission'):
        adapter(rig).voices()
    rig.fail_after = None
    assert install(rig).status == 'WAITING_RUNTIME_REVIEW'
    assert readmit(rig)['enabled']


def test_original_manifest_and_same_profile_survive_publication_then_registry_failure(rig, monkeypatch):
    install(rig)
    original = rig.manifest.read_bytes()
    review = rig.service.review(rig.profile.id)
    replace_manifest = EngineProfileStore.replace_reviewed_manifest
    monkeypatch.setattr(EngineProfileStore, 'replace_reviewed_manifest',
                        lambda *args, **kwargs: (_ for _ in ()).throw(OSError('synthetic registry refusal')))
    with pytest.raises(OSError, match='registry refusal'):
        readmit(rig)
    assert rig.manifest.read_bytes() == original
    assert (rig.runtime / review['proposed_manifest_name']).is_file()
    assert not rig.store.snapshot().profile(rig.profile.id).enabled
    monkeypatch.setattr(EngineProfileStore, 'replace_reviewed_manifest', replace_manifest)
    result = readmit(rig)
    assert result['profile_id'] == rig.profile.id and result['enabled']
    assert len(list(rig.runtime.glob('carr-voice-*.json'))) == 1


def test_registry_commit_before_final_admission_remains_pending_and_retryable(rig, monkeypatch):
    install(rig)
    save = guard.RuntimeLease.save
    def fail_final(self, before, after):
        if after['phase'] == 'READY':
            raise OSError('synthetic final admission refusal')
        return save(self, before, after)
    monkeypatch.setattr(guard.RuntimeLease, 'save', fail_final)
    with pytest.raises(OSError, match='final admission'):
        readmit(rig)
    assert rig.store.snapshot().profile(rig.profile.id).enabled
    with pytest.raises(ModelManifestError, match='readmission'):
        adapter(rig).voices()
    monkeypatch.setattr(guard.RuntimeLease, 'save', save)
    assert readmit(rig)['profile_id'] == rig.profile.id


def test_version_switch_reuses_exact_owner_id_and_explicit_current_consent(rig):
    install(rig)
    readmit(rig)
    second = rig.tmp / 'second.zip'
    newer = make_package(second, '2.0.0')
    assert install(rig, archive=second, package=newer).owner_state == 'active'
    readmit(rig)
    record = current_reference(rig)
    switched = rig.service.activate(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package)
    assert switched.owner_state == 'active'
    assert current_reference(rig)['package_binding']['package'] == rig.package
    readmit(rig)
    versions = rig.service.list(rig.profile.id)['packages']
    assert {row['package']['version'] for row in versions} == {'1.0.0', '2.0.0'}


def test_one_runtime_package_id_cannot_be_taken_by_another_reference(rig):
    install(rig)
    readmit(rig)
    other = rig.reference_service.prepare_import(rig.source, name='Other reference', consent=consent(),
                                                threshold_dbfs=-40, minimum_seconds=.002)
    with pytest.raises(PermissionError, match='another consent reference'):
        rig.service.install(rig.profile.id, other['id'], expected_reference_sha256=other['document_sha256'],
            source=rig.archive, expected_source_sha256=hashlib.sha256(rig.archive.read_bytes()).hexdigest(),
            package=rig.package)
    assert (rig.refs / 'packages/demo/1.0.0/profile.npy').is_file()
    assert rig.reference_service.get(other['id'])['package_binding'] is None
    assert rig.store.snapshot().profile(rig.profile.id).enabled


@pytest.mark.parametrize('reason', ['revoked', 'expired', 'missing-pointer', 'missing-epoch', 'missing-state'])
def test_managed_voice_is_filtered_without_legacy_fallback_but_other_voice_remains(rig, reason, monkeypatch):
    install(rig)
    readmit(rig)
    selected = adapter(rig)
    assert 'dordiai-voices:demo' in {row.id for row in selected.voices()}
    if reason == 'revoked':
        record = current_reference(rig)
        rig.reference_service.request_revocation(record['id'], expected_sha256=record['document_sha256'],
                                                 reason='Synthetic explicit revocation.')
    elif reason == 'expired':
        record = current_reference(rig)
        grant = consent()
        grant['expires_utc'] = '2026-11-28T13:00:00Z'
        rig.reference_service.renew_consent(record['id'], expected_sha256=record['document_sha256'], consent=grant)
        monkey_time = datetime(2026, 11, 29, tzinfo=timezone.utc)
        # Directly selected test clock changes no process-wide clock.
        monkeypatch.setattr(references, '_now', lambda: monkey_time)
    else:
        with guard.runtime_lock(selected) as lease:
            state = lease.read()
            pointer = state['bindings'][guard.package_key(rig.package)]
            if reason == 'missing-state':
                lease.path.unlink()
            elif reason == 'missing-pointer':
                value = deepcopy(state)
                value['bindings'] = {}
                lease.save(state, value)
            else:
                directory, _ = guard._reference_location(rig.root,
                    list(rig.store._root_identity), rig.reference['id'])
                (directory / 'admission.json').unlink()
    assert 'dordiai-voices:demo' not in {row.id for row in selected.voices()}
    assert 'dordiai-voices:legacy' in {row.id for row in selected.voices()}
    with pytest.raises(references.ReferenceAuthorizationError):
        selected.synthesize('Synthetic.', rig.tmp / ('denied-' + reason + '.wav'),
                            voice='dordiai-voices:demo', language='uk')
    assert not (rig.tmp / ('denied-' + reason + '.wav')).exists()


def test_old_granted_document_replay_does_not_restore_invalidated_local_epoch(rig):
    install(rig)
    readmit(rig)
    path = rig.root / 'state/audio/voice-references' / rig.reference['id'] / 'review.json'
    granted_bytes = path.read_bytes()
    record = current_reference(rig)
    rig.reference_service.request_revocation(record['id'], expected_sha256=record['document_sha256'],
                                             reason='Synthetic revoke before replay.')
    path.write_bytes(granted_bytes)
    assert current_reference(rig)['state'] == 'active'
    assert 'dordiai-voices:demo' not in {row.id for row in adapter(rig).voices()}
    with pytest.raises(references.ReferenceAuthorizationError):
        adapter(rig).cache_identity('dordiai-voices:demo')


def test_another_library_registration_and_direct_manifest_share_current_consent_guard(rig, monkeypatch):
    install(rig)
    ready = readmit(rig)
    other = rig.tmp / 'second-library'
    other.mkdir()
    registry = EngineProfileStore(other)
    other_profile = registry.register(ready['manifest_path'], name='Second local registration')
    record = current_reference(rig)
    rig.reference_service.request_revocation(record['id'], expected_sha256=record['document_sha256'],
                                             reason='Synthetic global host revocation.')
    monkeypatch.setattr(engines, 'default_registry', lambda **kwargs: engines.VoiceRegistry(()))
    voices = configured_voice_registry(other).voices()
    assert other_profile.id and not any(row.id.endswith(':demo') for row in voices)
    assert any(row.id.endswith(':legacy') for row in voices)
    with pytest.raises(references.ReferenceAuthorizationError):
        engines.DordiaiVoicesEngine(ready['manifest_path']).synthesize('Synthetic.', rig.tmp / 'cross.wav',
                                                voice='dordiai-voices:demo', language='uk')


def test_corrupt_consent_is_not_silently_filtered_as_a_denial(rig):
    install(rig)
    readmit(rig)
    path = rig.root / 'state/audio/voice-references' / rig.reference['id'] / 'review.json'
    path.write_bytes(b'{"malformed":true}')
    with pytest.raises(ValueError):
        adapter(rig).voices()


def test_pending_native_cleanup_keeps_runtime_and_consent_scopes_owned(rig):
    install(rig)
    readmit(rig)
    selected = adapter(rig)
    ready = [False]
    owner = CleanupOwner(lambda: ready[0])
    pending = AudioCleanupPending('Synthetic retained family.', cleanup_owner=owner)
    with pytest.raises(AudioCleanupPending):
        with guard.runtime_access(selected, voice='dordiai-voices:demo'):
            raise pending
    with pytest.raises(RuntimeError, match='already'):
        with guard.runtime_lock(selected):
            pytest.fail('The exact runtime lock escaped while cleanup was pending.')
    record = rig.reference_service._load(rig.reference['id'])[0]
    with pytest.raises(RuntimeError):
        rig.reference_service.request_revocation(record['id'],
            expected_sha256=rig.reference_service._load(record['id'])[1], reason='Must wait.')
    ready[0] = True
    assert owner.close()
    with guard.runtime_lock(selected) as lease:
        assert lease.read()['phase'] == 'READY'


def test_same_thread_nested_runtime_calls_do_not_release_the_outer_lock(rig):
    install(rig)
    readmit(rig)
    selected = adapter(rig)
    with guard.runtime_access(selected, voice='dordiai-voices:demo') as first:
        with guard.runtime_access(selected, voice='dordiai-voices:demo') as second:
            assert second is first
        with pytest.raises(RuntimeError, match='already'):
            with guard.runtime_lock(selected):
                pytest.fail('Nested access released its outer native lock.')
    with guard.runtime_lock(selected):
        pass


def test_revocation_completes_only_after_real_owner_deactivation_and_quiescence(rig):
    install(rig)
    readmit(rig)
    record = current_reference(rig)
    pending = rig.reference_service.request_revocation(record['id'], expected_sha256=record['document_sha256'],
                                                      reason='Synthetic explicit revoke.')
    receipt = rig.service.deactivate(rig.profile.id, record['id'],
        expected_reference_sha256=pending['document_sha256'], package=rig.package)
    assert maintenance.is_confirmed_deactivation(receipt, rig.package)
    assert current_reference(rig)['state'] == 'revoked'
    assert not rig.store.snapshot().profile(rig.profile.id).enabled
    readmit(rig)
    assert 'dordiai-voices:demo' not in {row.id for row in adapter(rig).voices()}


def test_incomplete_delete_keeps_retry_identity_and_cannot_complete_revocation(rig):
    install(rig)
    readmit(rig)
    record = current_reference(rig)
    pending = rig.reference_service.request_revocation(record['id'], expected_sha256=record['document_sha256'],
                                                      reason='Synthetic delete.')
    rig.fail_after = 'deactivate'
    receipt = rig.service.delete(rig.profile.id, record['id'],
        expected_reference_sha256=pending['document_sha256'], package=rig.package)
    assert receipt.status == 'INCOMPLETE_RETAINED'
    assert not maintenance.is_confirmed_deactivation(receipt, rig.package)
    assert current_reference(rig)['state'] == 'revocation_pending'
    listing = rig.service.list(rig.profile.id)
    assert listing['maintenance'] and listing['packages'][0]['package'] == rig.package
    rig.fail_after = None
    record = current_reference(rig)
    completed = rig.service.delete(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package)
    assert maintenance.is_confirmed_deactivation(completed, rig.package)
    assert not (rig.refs / 'packages/demo').exists()
    assert current_reference(rig)['state'] == 'revoked'


def test_deleted_owner_index_response_can_be_reconciled_without_deleting_foreign_files(rig):
    install(rig)
    readmit(rig)
    record = current_reference(rig)
    rig.fail_after = 'delete'
    first = rig.service.delete(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package)
    assert first.status == 'INCOMPLETE_RETAINED'
    assert not (rig.refs / 'packages/demo').exists()
    rig.fail_after = None
    record = current_reference(rig)
    second = rig.service.delete(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package)
    assert second.owner_state == 'deleted' and maintenance.is_confirmed_deactivation(second, rig.package)
    assert (rig.refs / 'catalog.json').exists()


def test_fabricated_or_mutated_deactivation_receipts_cannot_revoke(rig):
    receipt = maintenance.MutationReceipt('WAITING_RUNTIME_REVIEW', 'delete', rig.package, rig.profile.id,
        'a' * 64, 'b' * 64, 'deleted', 'c' * 64, 'd' * 64)
    assert not maintenance.is_confirmed_deactivation(receipt, rig.package)
    install(rig)
    record = current_reference(rig)
    real = rig.service.deactivate(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package)
    assert maintenance.is_confirmed_deactivation(real, rig.package)
    real.package['version'] = '99.0.0'
    assert not maintenance.is_confirmed_deactivation(real, real.package)


def test_protected_transfer_uses_existing_authenticated_envelope_and_no_plaintext_fallback(rig):
    install(rig)
    readmit(rig)
    record = current_reference(rig)
    output = rig.tmp / 'protected.carr'
    try:
        crypto._load_crypto()
    except crypto.CryptoUnavailable:
        with pytest.raises(crypto.CryptoUnavailable):
            rig.service.export(rig.profile.id, record['id'],
                expected_reference_sha256=record['document_sha256'], package=rig.package,
                destination=output, passphrase='Synthetic passphrase only')
        assert not output.exists()
        return
    exported = rig.service.export(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package,
        destination=output, passphrase='Synthetic passphrase only')
    assert exported['protected'] is True and exported['sha256'] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert not zipfile.is_zipfile(output)
    inspected = rig.service.inspect(rig.profile.id, output, passphrase='Synthetic passphrase only')
    assert inspected['package'] == rig.package and inspected['protected'] is True
    with pytest.raises(crypto.CryptoError):
        rig.service.inspect(rig.profile.id, output, passphrase='Different synthetic passphrase')
    with pytest.raises(FileExistsError):
        rig.service.export(rig.profile.id, record['id'],
            expected_reference_sha256=record['document_sha256'], package=rig.package,
            destination=output, passphrase='Synthetic passphrase only')
    assert hashlib.sha256(output.read_bytes()).hexdigest() == exported['sha256']


@pytest.mark.parametrize('destination', ['runtime', 'managed-state'])
def test_export_cannot_modify_runtime_or_managed_reference_state(rig, destination):
    install(rig)
    readmit(rig)
    record = current_reference(rig)
    target = (rig.runtime if destination == 'runtime' else rig.root / 'state') / 'forbidden.carr'
    with pytest.raises(ValueError, match='Export outside'):
        rig.service.export(rig.profile.id, record['id'],
            expected_reference_sha256=record['document_sha256'], package=rig.package,
            destination=target, passphrase='Synthetic passphrase only')
    assert not target.exists()


def test_exact_source_digest_is_required_before_installation(rig):
    with pytest.raises(ValueError, match='changed after review'):
        rig.service.install(rig.profile.id, rig.reference['id'],
            expected_reference_sha256=rig.reference['document_sha256'], source=rig.archive,
            expected_source_sha256='0' * 64, package=rig.package)
    assert rig.store.snapshot().profile(rig.profile.id).enabled
    assert current_reference(rig)['package_binding'] is None


def test_non_holos_package_identity_cannot_be_substituted_by_shape(rig):
    incompatible = {**rig.package, 'engine': 'openvoice'}
    with pytest.raises(ValueError, match='Holos'):
        rig.service.install(rig.profile.id, rig.reference['id'],
            expected_reference_sha256=rig.reference['document_sha256'], source=rig.archive,
            expected_source_sha256=hashlib.sha256(rig.archive.read_bytes()).hexdigest(), package=incompatible)
    assert not (rig.refs / 'packages').exists()


def test_owner_code_pin_refuses_unreviewed_installed_implementation(rig, monkeypatch):
    monkeypatch.setattr(maintenance, 'OWNER_FILES', dict(worker.OWNER_FILES))
    with pytest.raises(ModelManifestError, match='exact approved'):
        rig.service.inspect(rig.profile.id, rig.archive)
    assert rig.events == []


def test_worker_rejects_unknown_requests_before_importing_an_owner(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(worker, '_owner', lambda _: calls.append('imported'))
    with pytest.raises(ValueError, match='Unknown'):
        worker.perform(tmp_path, tmp_path / 'models/voices',
                       {'schema': worker.PROTOCOL, 'action': 'clone-from-recording'})
    assert calls == []


def test_exact_owner_api_install_activation_cleanup_and_export_dispatch(tmp_path, monkeypatch):
    document, payload = package_document()
    selected = {'engine': 'holos', 'id': document['id'], 'version': document['version'],
                'manifest_sha256': hashlib.sha256(worker._json_bytes(document)).hexdigest()}
    refs = tmp_path / 'models/voices'
    root = refs / 'packages'
    version = root / 'demo/1.0.0'
    version.mkdir(parents=True)
    archive = tmp_path / 'source.zip'
    make_package(archive)
    (version / 'voice-package.json').write_bytes(worker._json_bytes(document))
    (version / 'profile.npy').write_bytes(payload)
    events = []
    def create(directory, doc, destination):
        assert directory == version and doc == document
        events.append('create_package')
        make_package(destination)
    packages = SimpleNamespace(
        IDENTIFIER=re.compile(r'[a-z][a-z0-9_-]{0,63}\Z'),
        VERSION=re.compile(r'\d+\.\d+\.\d+\Z'),
        DIGEST=re.compile(r'[0-9a-f]{64}\Z'), MANIFEST_NAME='voice-package.json',
        inspect_package=lambda source, **kw: deepcopy(document),
        load_manifest=lambda path: deepcopy(document),
        verify_assets=lambda directory, doc: events.append('verify_assets'),
        _load_index=lambda directory: {'active': {'demo': '1.0.0'}},
        uninstall_package=lambda directory, identity, **kw: events.append(('uninstall_package', identity, kw)),
        installed_versions=lambda directory, identity: [deepcopy(document)],
        list_installed_packages=lambda directory: [{'id': 'demo', 'version': '1.0.0',
            'name': 'Synthetic', 'status': 'installed', 'active': True}],
        create_package=create)
    assets = SimpleNamespace(
        package_root=lambda directory: directory / 'packages',
        validate_adapter=lambda doc: deepcopy(doc),
        install_voice_package=lambda source, directory, **kw: events.append(('install_voice_package', kw)),
        activate_voice_version=lambda directory, identity, version, **kw:
            events.append(('activate_voice_version', identity, version, kw)))
    monkeypatch.setattr(worker, '_owner', lambda runtime: (packages, assets))
    for action, values in [('install', {'source': str(archive)}), ('activate', {}),
                           ('deactivate', {}), ('delete', {}),
                           ('export', {'output': str(tmp_path / 'export.zip')})]:
        reply = worker.perform(tmp_path, refs,
                               {'schema': worker.PROTOCOL, 'action': action, 'package': selected, **values})
        assert reply['package'] == selected
    assert ('install_voice_package', {'engine_id': 'holos'}) in events
    assert ('activate_voice_version', 'demo', '1.0.0', {'engine_id': 'holos'}) in events
    assert ('uninstall_package', 'demo', {'keep_files': True}) in events
    assert ('uninstall_package', 'demo', {'keep_files': False}) in events
    assert events.count('create_package') == 1
    assert worker.perform(tmp_path, refs, {'schema': worker.PROTOCOL, 'action': 'list'})['packages'][0]['versions'] == [selected]


def test_cancellation_precedes_runtime_state_or_owner_execution(rig):
    with pytest.raises(InterruptedError):
        with guard.runtime_access(adapter(rig), cancelled=lambda: True):
            pytest.fail('Cancelled runtime admission entered.')
    assert rig.events == []
    assert not rig.machine.exists()


@pytest.mark.parametrize('boundary', ['authorization', 'source'])
def test_confirmed_mutation_survives_outer_scope_cleanup_failure(rig, monkeypatch, boundary):
    if boundary == 'authorization':
        original = references.ReferenceAuthorization.__exit__
        def late(self, kind, error, traceback):
            result = original(self, kind, error, traceback)
            if error is None and self.action == 'install':
                raise OSError('synthetic authorization cleanup refusal')
            return result
        monkeypatch.setattr(references.ReferenceAuthorization, '__exit__', late)
    else:
        original = maintenance._source
        @contextmanager
        def late(*args, **kwargs):
            with original(*args, **kwargs) as source:
                yield source
            raise OSError('synthetic source cleanup refusal')
        monkeypatch.setattr(maintenance, '_source', late)
    with pytest.raises(maintenance.VoicePackageCommittedError) as caught:
        install(rig)
    receipt = caught.value.result
    assert receipt.status == 'WAITING_RUNTIME_REVIEW' and receipt.owner_state == 'active'
    assert receipt.package == rig.package and receipt._confirmed
    assert not rig.store.snapshot().profile(rig.profile.id).enabled
    assert (rig.refs / 'packages/demo/1.0.0/profile.npy').is_file()


def test_published_protected_export_retains_its_receipt_after_late_verification_failure(rig, monkeypatch):
    install(rig)
    readmit(rig)
    try:
        crypto._load_crypto()
    except crypto.CryptoUnavailable:
        with pytest.raises(crypto.CryptoUnavailable):
            crypto.encrypt_file(rig.archive, rig.tmp / 'unavailable.carr', 'Synthetic passphrase only')
        assert not (rig.tmp / 'unavailable.carr').exists()
        return
    original = rig.service._verify
    output = rig.tmp / 'committed.carr'
    def late(*args, **kwargs):
        if output.exists():
            raise OSError('synthetic post-publication verification refusal')
        return original(*args, **kwargs)
    monkeypatch.setattr(rig.service, '_verify', late)
    record = current_reference(rig)
    with pytest.raises(maintenance.VoicePackageCommittedError) as caught:
        rig.service.export(rig.profile.id, record['id'],
            expected_reference_sha256=record['document_sha256'], package=rig.package,
            destination=output, passphrase='Synthetic passphrase only')
    receipt = caught.value.result
    assert receipt['status'] == 'PROTECTED_PACKAGE_EXPORTED' and receipt['protected'] is True
    assert receipt['sha256'] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert not zipfile.is_zipfile(output)


def test_committed_ready_state_survives_late_runtime_guard_release_failure(rig, monkeypatch):
    install(rig)
    original = maintenance.runtime_lock
    @contextmanager
    def late(engine):
        ready = False
        with original(engine) as lease:
            try:
                yield lease
            finally:
                ready = lease.read()['phase'] == 'READY'
        if ready:
            raise OSError('synthetic late lock release refusal')
    monkeypatch.setattr(maintenance, 'runtime_lock', late)
    with pytest.raises(maintenance.VoicePackageCommittedError) as caught:
        readmit(rig)
    assert caught.value.result['status'] == 'RUNTIME_READMITTED'
    assert caught.value.result['profile_id'] == rig.profile.id
    assert rig.store.snapshot().profile(rig.profile.id).enabled
    assert 'dordiai-voices:demo' in {row.id for row in adapter(rig).voices()}


def test_busy_runtime_refuses_mutation_without_disabling_or_binding(rig):
    selected = adapter(rig)
    original = rig.manifest.read_bytes()
    with guard.runtime_lock(selected):
        with pytest.raises(RuntimeError, match='already'):
            install(rig)
    assert rig.manifest.read_bytes() == original
    assert rig.store.snapshot().profile(rig.profile.id).enabled
    assert current_reference(rig)['package_binding'] is None
    assert not (rig.refs / 'packages').exists()


def test_deleted_package_tombstone_prevents_legacy_fallback_even_without_machine_index(rig):
    install(rig)
    readmit(rig)
    record = current_reference(rig)
    completed = rig.service.delete(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package)
    assert completed.owner_state == 'deleted'
    readmit(rig)
    selected = adapter(rig)
    with guard.runtime_lock(selected) as lease:
        lease.path.unlink()
    assert (rig.refs / 'packages/.carr-managed-voices.json').is_file()
    assert 'demo' in json.loads((rig.refs / 'catalog.json').read_bytes())
    assert 'dordiai-voices:demo' not in {row.id for row in selected.voices()}
    assert 'dordiai-voices:legacy' in {row.id for row in selected.voices()}


def test_cleanup_after_interrupted_readmission_retains_prior_proposal_and_can_be_reviewed(rig, monkeypatch):
    install(rig)
    first = rig.service.review(rig.profile.id)
    original = EngineProfileStore.replace_reviewed_manifest
    monkeypatch.setattr(EngineProfileStore, 'replace_reviewed_manifest',
                        lambda *args, **kwargs: (_ for _ in ()).throw(OSError('synthetic registry refusal')))
    with pytest.raises(OSError):
        readmit(rig)
    saved = rig.runtime / first['proposed_manifest_name']
    assert saved.is_file()
    monkeypatch.setattr(EngineProfileStore, 'replace_reviewed_manifest', original)
    record = current_reference(rig)
    receipt = rig.service.delete(rig.profile.id, record['id'],
        expected_reference_sha256=record['document_sha256'], package=rig.package)
    assert receipt.owner_state == 'deleted'
    second = rig.service.review(rig.profile.id)
    assert second['proposed_manifest_sha256'] != first['proposed_manifest_sha256']
    assert second['proposed_manifest']['files'][saved.name] == first['proposed_manifest_sha256']
    assert readmit(rig)['enabled']
    assert saved.is_file()


def test_pending_journal_cannot_substitute_another_same_directory_baseline(rig):
    install(rig)
    selected = adapter(rig)
    other = rig.runtime / 'other-original.json'
    other.write_bytes(rig.manifest.read_bytes())
    with guard.runtime_lock(selected) as lease:
        before = lease.read()
        changed = deepcopy(before)
        changed['maintenance']['before_manifest']['path'] = str(other)
        lease.save(before, changed)
    events = list(rig.events)
    with pytest.raises(ValueError, match='exact original profile'):
        rig.service.review(rig.profile.id)
    assert rig.events == events and not rig.store.snapshot().profile(rig.profile.id).enabled


def test_pending_registry_cannot_select_an_unrecorded_manifest(rig):
    install(rig)
    other = rig.runtime / 'unrecorded.json'
    other.write_bytes(rig.manifest.read_bytes())
    with rig.store._writer():
        snapshot = rig.store.snapshot()
        changed = replace(snapshot.profile(rig.profile.id), manifest_path=str(other))
        rig.store._save(snapshot, (changed,))
    events = list(rig.events)
    with pytest.raises(ValueError, match='selected pending profile'):
        rig.service.review(rig.profile.id)
    assert rig.events == events
    with guard.runtime_lock(adapter(rig)) as lease:
        assert lease.read()['phase'] == 'PENDING'


@pytest.mark.parametrize('signal_type', [KeyboardInterrupt, SystemExit])
def test_ready_publication_control_signal_retains_exact_committed_readmission(rig, monkeypatch, signal_type):
    install(rig)
    original = guard.RuntimeLease.save
    signal = signal_type('synthetic signal after durable READY')
    def late(self, before, after):
        result = original(self, before, after)
        if after['phase'] == 'READY':
            raise signal
        return result
    monkeypatch.setattr(guard.RuntimeLease, 'save', late)
    with pytest.raises(signal_type) as caught:
        readmit(rig)
    assert caught.value is signal
    assert caught.value.result['status'] == 'RUNTIME_READMITTED'
    assert caught.value.result['profile_id'] == rig.profile.id
    assert rig.store.snapshot().profile(rig.profile.id).enabled
    with guard.runtime_lock(adapter(rig)) as lease:
        assert lease.read()['phase'] == 'READY'


@pytest.mark.parametrize('registered', [False, True])
def test_reused_registry_rechecks_managed_consent_without_spawning_discovery(rig, monkeypatch, registered):
    install(rig)
    readmit(rig)
    if registered:
        monkeypatch.setattr(engines, 'default_registry', lambda **kwargs: engines.VoiceRegistry(()))
        registry = configured_voice_registry(rig.root)
        identity = 'local-' + rig.profile.id + ':demo'
    else:
        registry = engines.VoiceRegistry((adapter(rig),))
        identity = 'dordiai-voices:demo'
    assert identity in {row.id for row in registry.voices()}
    record = current_reference(rig)
    rig.reference_service.request_revocation(record['id'], expected_sha256=record['document_sha256'],
                                             reason='Synthetic revoke after registry cache.')
    monkeypatch.setattr(engines, '_run',
                        lambda *args, **kwargs: pytest.fail('Cached admission spawned another discovery child.'))
    assert identity not in {row.id for row in registry.voices()}
    assert any(row.id.endswith(':legacy') for row in registry.voices())
    assert registry.selected_voice(identity) is None
    with pytest.raises(references.ReferenceAuthorizationError):
        registry.cache_identity(identity)
