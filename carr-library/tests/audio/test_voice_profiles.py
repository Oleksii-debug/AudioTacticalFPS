"""Real local profile storage and registry admission; no model or microphone."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from carr_library.audio.engines import EngineUnavailable
from carr_library.audio.voice_profiles import VoiceProfileStore, quality_warnings
from tests.audio.voice_profile_fixtures import InstalledEngine, bound, consent, prepared, wav


def test_reference_versions_are_independent_immutable_and_preserve_user_originals(tmp_path):
    store, original, saved = prepared(tmp_path)
    first = deepcopy(saved['profile']['versions'][0])
    first_copy = store.root / first['reference']['filename']
    original_bytes, original_inode = original.read_bytes(), original.stat().st_ino
    assert first_copy.read_bytes() == original_bytes and first_copy.stat().st_ino != original_inode
    assert first_copy.stat().st_nlink == original.stat().st_nlink == 1
    assert saved['state'] == 'saved' and saved['cloning'] == 'NOT_CONFIGURED'
    second_source = wav(tmp_path / 'new-original.wav', sample=8192)
    second = store.prepare(store.inspect_reference(second_source), name='Reviewed reference Ω',
        speaker='Synthetic speaker', languages=['uk', 'en'], consent=consent(), listened=True,
        expected_revision=saved['revision'], profile_id=saved['profile']['id'])
    assert [row['version'] for row in second['profile']['versions']] == [1, 2]
    assert second['profile']['versions'][0] == first and first_copy.read_bytes() == original_bytes
    assert original.read_bytes() == original_bytes and original.stat().st_ino == original_inode
    reopened = VoiceProfileStore(store.library_root)
    assert reopened.snapshot().profile(saved['profile']['id']) == second['profile']
    assert reopened.cloning_capability()['state'] == 'NOT_CONFIGURED'


@pytest.mark.parametrize('change', ['authority', 'statement', 'local', 'export-type', 'listened'])
def test_explicit_reference_consent_and_listening_cannot_be_inferred(tmp_path, change):
    root = tmp_path / 'library'
    root.mkdir()
    original = wav(tmp_path / 'original.wav')
    store = VoiceProfileStore(root)
    permission, listened = consent(), True
    if change == 'authority':
        permission['authority'] = 'unknown'
    elif change == 'statement':
        permission['statement'] = ''
    elif change == 'local':
        permission['local_synthesis'] = False
    elif change == 'export-type':
        permission['protected_export'] = 'yes'
    else:
        listened = False
    with pytest.raises(ValueError):
        store.prepare(store.inspect_reference(original), name='Reviewed', speaker='Synthetic',
            languages=['uk'], consent=permission, listened=listened, expected_revision=0)
    assert store.snapshot().profiles == () and original.is_file()


def test_real_pcm_quality_warnings_need_acknowledgment_and_silence_is_refused(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    store = VoiceProfileStore(root)
    source = wav(tmp_path / 'clipped-short.wav', sample=32767, frames=24000)
    review = store.inspect_reference(source)
    assert review.audio['clipped'] is True and review.audio['duration_seconds'] == 1
    assert review.warnings == ('clipped_reference', 'short_reference')
    options = dict(name='Clipped fixture', speaker='Synthetic', languages=['uk'],
                   consent=consent(), listened=True, expected_revision=0)
    with pytest.raises(ValueError, match='warnings'):
        store.prepare(review, **options)
    saved = store.prepare(review, accept_warnings=True, **options)
    assert saved['profile']['versions'][0]['accepted_warnings'] == list(review.warnings)
    silent = store.inspect_reference(wav(tmp_path / 'silent.wav', sample=0))
    assert 'silent_reference' in quality_warnings(silent.audio)
    with pytest.raises(ValueError, match='silent'):
        store.prepare(silent, name='Silent', speaker='Synthetic', languages=['uk'], consent=consent(),
                      listened=True, accept_warnings=True, expected_revision=saved['revision'])


@pytest.mark.parametrize('change', ['changed-bytes', 'hardlink'])
def test_reference_source_is_rechecked_before_owned_copy_without_following_aliases(tmp_path, change):
    root = tmp_path / 'library'
    root.mkdir()
    store = VoiceProfileStore(root)
    original = wav(tmp_path / 'original.wav')
    review = store.inspect_reference(original)
    if change == 'changed-bytes':
        wav(original, sample=8192)
    else:
        os.link(original, tmp_path / 'outside-alias.wav')
    before = original.read_bytes()
    with pytest.raises((ValueError, RuntimeError)):
        store.prepare(review, name='Reviewed', speaker='Synthetic', languages=['uk'],
                      consent=consent(), listened=True, expected_revision=0)
    assert original.read_bytes() == before and store.snapshot().profiles == ()


def test_existing_registry_delegation_preserves_language_prosody_and_cache_identity(tmp_path):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    advertised = next(row for row in registry.voices() if row.id == voice)
    assert advertised.languages == ('uk', 'en') and advertised.engine == 'managed-profile'
    assert advertised.controls == ('rate', 'pitch', 'volume') and 'installed' in advertised.name
    identity = registry.cache_identity(voice)
    assert identity['mode'] == 'explicit-installed-voice-binding'
    assert identity['reference_sha256'] == sha256(original.read_bytes()).hexdigest()
    output = tmp_path / 'completed-render.wav'
    registry.synthesize('Український контроль.', output, voice=voice, language='uk', rate=2, pitch=-1, volume=.5)
    assert output.is_file()
    assert engine.calls == [('Український контроль.', 'fixture:installed', 'uk',
                             {'rate': 2, 'pitch': -1, 'volume': .5})]
    with pytest.raises(ValueError, match='no fallback'):
        registry.synthesize('Unreviewed language', tmp_path / 'foreign.wav', voice=voice, language='de')
    assert len(engine.calls) == 1 and not (tmp_path / 'foreign.wav').exists()


def test_managed_voice_limit_uses_current_authority_and_honors_cancellation(tmp_path):
    store, _, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    assert registry.segment_limit(voice) is None
    engine.max_segment_chars = 400
    assert registry.segment_limit(voice) == base.segment_limit('fixture:installed') == 400
    with pytest.raises(InterruptedError):
        registry.segment_limit(voice, cancelled=lambda: True)
    store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Fixture consent withdrawn.')
    with pytest.raises(EngineUnavailable, match='revoked'):
        registry.segment_limit(voice)


def test_existing_voice_binding_keeps_reference_and_output_languages_independent(tmp_path):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    identity = saved['profile']['id']
    original_cache = registry.cache_identity(voice)
    engine.languages = (*engine.languages, 'ja')
    store.bind(identity, base, 'fixture:installed', expected_revision=saved['revision'],
               consent_confirmed=True, reference_reviewed=True,
               output_languages=['ja'], listened_languages=['ja'])
    assert next(row for row in registry.voices(refresh=True) if row.id == voice).languages == ('ja',)
    assert store.snapshot().profile(identity) == saved['profile']
    assert registry.cache_identity(voice)['review_sha256'] != original_cache['review_sha256']
    registry.synthesize('こんにちは。', tmp_path / 'japanese.wav', voice=voice, language='ja')
    assert engine.calls[-1][:3] == ('こんにちは。', 'fixture:installed', 'ja')
    with pytest.raises(ValueError, match='no fallback'):
        registry.synthesize('Read in the reference language.', tmp_path / 'unreviewed.wav',
                            voice=voice, language='en')


@pytest.mark.parametrize('change', ['consent', 'reference-review', 'language-review', 'advertised-language'])
def test_binding_requires_fresh_explicit_local_review_and_exact_language_availability(tmp_path, change):
    from carr_library.audio.engines import VoiceRegistry
    store, original, saved = prepared(tmp_path)
    engine = InstalledEngine()
    settings = dict(expected_revision=saved['revision'], consent_confirmed=True,
                    reference_reviewed=True, listened_languages=['uk', 'en'])
    if change == 'consent':
        settings['consent_confirmed'] = False
    elif change == 'reference-review':
        settings['reference_reviewed'] = False
    elif change == 'language-review':
        settings['listened_languages'] = ['uk']
    else:
        engine.languages = ('uk',)
    with pytest.raises(ValueError):
        store.bind(saved['profile']['id'], VoiceRegistry((engine,)), 'fixture:installed', **settings)
    assert store._bindings() == {} and engine.calls == []


def test_revocation_blocks_cached_aliases_and_reopened_stores_but_preserves_prior_renders(tmp_path):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    registry.voices()  # Deliberately retain the ordinary registry's prior catalog.
    previous = tmp_path / 'prior-render.wav'
    registry.synthesize('Prior completed work.', previous, voice=voice, language='en')
    original_bytes, rendered_bytes = original.read_bytes(), previous.read_bytes()
    revoked = store.revoke(saved['profile']['id'], expected_revision=saved['revision'],
                           reason='Speaker withdrew this managed profile.')
    assert revoked['state'] == 'revoked'
    with pytest.raises(EngineUnavailable, match='revoked'):
        registry.cache_identity(voice)
    with pytest.raises(EngineUnavailable, match='revoked'):
        registry.synthesize('No new use.', tmp_path / 'blocked.wav', voice=voice, language='en')
    reopened = VoiceProfileStore(store.library_root)
    assert reopened.snapshot().profile(saved['profile']['id'])['state'] == 'revoked'
    assert reopened.reference(saved['profile']['id']).sha256 == sha256(original_bytes).hexdigest()
    assert original.read_bytes() == original_bytes and previous.read_bytes() == rendered_bytes
    assert len(engine.calls) == 1 and not (tmp_path / 'blocked.wav').exists()


def test_changed_reference_engine_or_superseded_version_cannot_reuse_a_prior_binding(tmp_path):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    engine.revision = 'changed-installed-engine'
    with pytest.raises(EngineUnavailable, match='changed'):
        registry.cache_identity(voice)
    engine.revision = 'fixture-v1'
    copied = store.root / saved['profile']['versions'][-1]['reference']['filename']
    wav(copied, sample=8192)
    with pytest.raises(ValueError, match='reviewed bytes'):
        registry.cache_identity(voice)
    copied.write_bytes(original.read_bytes())
    next_version = store.prepare(store.inspect_reference(original), name='Reviewed reference Ω',
        speaker='Synthetic speaker', languages=['uk', 'en'], consent=consent(), listened=True,
        expected_revision=saved['revision'], profile_id=saved['profile']['id'])
    with pytest.raises(EngineUnavailable, match='superseded'):
        registry.cache_identity(voice)
    assert next_version['profile']['last_version'] == 2 and engine.calls == []


def test_delete_commits_revocation_before_failed_cleanup_and_never_deletes_originals(tmp_path, monkeypatch):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    prior = wav(tmp_path / 'retained-render.wav')
    original_bytes, prior_bytes = original.read_bytes(), prior.read_bytes()
    copied = store.root / saved['profile']['versions'][0]['reference']['filename']
    unlink = Path.unlink
    with monkeypatch.context() as patch:
        def denied(path, *args, **options):
            if path == copied:
                raise PermissionError('Synthetic removal boundary.')
            return unlink(path, *args, **options)
        patch.setattr(Path, 'unlink', denied)
        result = store.delete(saved['profile']['id'], expected_revision=saved['revision'])
    assert result['state'] == 'deleted' and result['pending_files'] == 1
    tombstone = store.snapshot().profile(saved['profile']['id'])
    assert tombstone['state'] == 'deleted' and tombstone['versions'] == [] and tombstone['revocation'] is None
    with pytest.raises(EngineUnavailable, match='deleted'):
        registry.cache_identity(voice)
    assert copied.is_file()
    retried = store.delete(saved['profile']['id'], expected_revision=result['revision'])
    assert retried['state'] == 'deleted' and retried['pending_files'] == 0 and not copied.exists()
    assert original.read_bytes() == original_bytes and prior.read_bytes() == prior_bytes and engine.calls == []


def test_stale_catalog_revision_and_unknown_schema_are_refused_without_rewrite(tmp_path):
    store, original, saved = prepared(tmp_path)
    revoked = store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Revoked locally.')
    before = store.path.read_bytes()
    with pytest.raises(ValueError, match='changed after review'):
        store.delete(saved['profile']['id'], expected_revision=saved['revision'])
    assert store.path.read_bytes() == before
    value = json.loads(before)
    value['schema'] = 999
    store.path.write_text(json.dumps(value), encoding='utf-8')
    unknown = store.path.read_bytes()
    with pytest.raises(ValueError, match='Unsupported'):
        store.snapshot()
    assert store.path.read_bytes() == unknown and original.is_file()


def test_late_external_catalog_change_cannot_overwrite_another_decision(tmp_path, monkeypatch):
    from carr_library.audio import voice_profiles as module
    store, original, saved = prepared(tmp_path)
    real_publish = module.publish_new
    observed = []
    def change_after_copy(*args, **options):
        result = real_publish(*args, **options)
        value = json.loads(store.path.read_text('utf-8'))
        value['revision'] += 1
        store.path.write_text(json.dumps(value), encoding='utf-8')
        observed.append(store.path.read_bytes())
        return result
    monkeypatch.setattr(module, 'publish_new', change_after_copy)
    with pytest.raises(ValueError, match='changed after review'):
        store.prepare(store.inspect_reference(original), name='Reviewed reference Ω', speaker='Synthetic',
            languages=['uk', 'en'], consent=consent(), listened=True,
            expected_revision=saved['revision'], profile_id=saved['profile']['id'])
    assert store.path.read_bytes() == observed[0]
    assert len(list(store.root.glob('*.wav'))) == 1 and original.is_file()


def test_cancellation_and_owned_storage_budget_do_not_publish_a_profile(tmp_path, monkeypatch):
    from carr_library.audio import voice_profiles as module
    root = tmp_path / 'library'
    root.mkdir()
    original = wav(tmp_path / 'original.wav')
    store = VoiceProfileStore(root)
    review = store.inspect_reference(original)
    options = dict(name='Reviewed', speaker='Synthetic', languages=['uk'],
                   consent=consent(), listened=True, expected_revision=0)
    with pytest.raises(InterruptedError):
        store.prepare(review, cancelled=lambda: True, **options)
    monkeypatch.setattr(module, 'MAX_SNAPSHOT_BYTES', module.MAX_STATE_BYTES + review.size_bytes - 1)
    with pytest.raises(ValueError, match='byte allowance'):
        store.prepare(review, **options)
    assert store.snapshot().profiles == () and original.is_file()
    assert list(store.root.glob('*.wav')) == []


def test_recording_import_reuses_the_real_receipt_and_keeps_its_original(tmp_path):
    from carr_library.application import LibraryApp
    from tests.storage.test_recording_backup import retained
    app = LibraryApp(tmp_path / 'library')
    recorder, record = retained(app)
    original = Path(record['path']).read_bytes()
    store = VoiceProfileStore(app.root)
    review = store.inspect_recording(record['id'])
    saved = store.prepare(review, name='Captured reference', speaker='Synthetic speaker',
        languages=['uk'], consent=consent(), listened=True, accept_warnings=True, expected_revision=0)
    source = saved['profile']['versions'][0]['source']
    assert source['kind'] == 'recording' and source['recording_id'] == record['id']
    assert source['receipt_sha256'] == sha256((recorder.root / (record['id'] + '.json')).read_bytes()).hexdigest()
    store.delete(saved['profile']['id'], expected_revision=saved['revision'])
    assert Path(recorder.get(record['id'])['path']).read_bytes() == original


def test_active_installed_render_keeps_reference_authority_until_it_returns(tmp_path, monkeypatch):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    native = engine.synthesize
    observations = []
    def during_render(*args, **options):
        with pytest.raises(RuntimeError, match='operation is active'):
            store.revoke(saved['profile']['id'], expected_revision=saved['revision'],
                         reason='Concurrent permission withdrawal.')
        observations.append(store.snapshot().profile(saved['profile']['id'])['state'])
        return native(*args, **options)
    monkeypatch.setattr(engine, 'synthesize', during_render)
    completed = tmp_path / 'completed.wav'
    registry.synthesize('One admitted operation.', completed, voice=voice, language='uk')
    assert observations == ['prepared'] and completed.is_file()
    rendered = completed.read_bytes()
    revoked = store.revoke(saved['profile']['id'], expected_revision=saved['revision'],
                           reason='Withdrawn after the admitted operation settled.')
    assert revoked['state'] == 'revoked'
    with pytest.raises(EngineUnavailable, match='revoked'):
        registry.synthesize('No subsequent use.', tmp_path / 'blocked.wav', voice=voice, language='uk')
    assert completed.read_bytes() == rendered and original.is_file() and len(engine.calls) == 1


def test_pending_installed_cleanup_retains_the_exact_reference_guard_until_quiet(tmp_path, monkeypatch):
    from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    quiet = [False]
    owner = CleanupOwner(lambda: quiet[0])
    def pending(*args, **options):
        raise AudioCleanupPending('Named synthetic installed-engine cleanup boundary.', cleanup_owner=owner)
    monkeypatch.setattr(engine, 'synthesize', pending)
    with pytest.raises(AudioCleanupPending) as caught:
        registry.synthesize('Already admitted.', tmp_path / 'unpublished.wav', voice=voice, language='uk')
    assert caught.value.cleanup_owner is owner and not owner.quiescent
    with pytest.raises(RuntimeError, match='operation is active'):
        store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Wait for cleanup.')
    assert owner.close() is False
    with pytest.raises(RuntimeError, match='operation is active'):
        store.delete(saved['profile']['id'], expected_revision=saved['revision'])
    quiet[0] = True
    assert owner.close() is True and owner.quiescent
    revoked = store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Now quiet.')
    assert revoked['state'] == 'revoked' and original.is_file()
    assert not (tmp_path / 'unpublished.wav').exists()


def test_composed_registry_binding_borrows_base_without_recursive_alias_discovery(tmp_path, monkeypatch):
    store, original, saved = prepared(tmp_path)
    engine, base, composed, voice = bound(store, saved)
    managed = composed.engines['managed-profile']
    with monkeypatch.context() as patch:
        def recursive(*args, **options):
            raise AssertionError('Binding must not rediscover managed aliases under its own lock.')
        patch.setattr(managed, '_admitted', recursive)
        rebound = store.bind(saved['profile']['id'], composed, 'fixture:installed',
            expected_revision=saved['revision'], consent_confirmed=True,
            reference_reviewed=True, listened_languages=['uk', 'en'])
    assert rebound['voice_id'] == voice and composed._voices is None and not composed.notices
    assert {row.id for row in composed.voices()} == {'fixture:installed', voice}
    assert engine.calls == [] and original.is_file()


@pytest.mark.parametrize('change', ['valid-other-pcm', 'invalid-bytes', 'removed', 'unchanged'])
def test_managed_voice_publishes_only_the_validated_take(tmp_path, monkeypatch, change):
    from carr_library.audio import jobs
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    output = tmp_path / 'managed-result.wav'
    before = original.read_bytes()
    actual_publish = jobs.publish_noreplace
    attempts = []

    def late_change(source, target, **kwargs):
        if Path(target) == output:
            attempts.append(True)
            if change == 'valid-other-pcm':
                replacement = wav(Path(source).with_name('replacement.wav'), sample=-4096)
                os.replace(replacement, source)
            elif change == 'invalid-bytes':
                Path(source).write_bytes(b'Not a WAV')
            elif change == 'removed':
                Path(source).unlink()
        return actual_publish(source, target, **kwargs)

    monkeypatch.setattr(jobs, 'publish_noreplace', late_change)
    if change == 'unchanged':
        registry.synthesize('Reviewed take.', output, voice=voice, language='en')
        assert output.read_bytes() == before
    else:
        with pytest.raises((OSError, ValueError, RuntimeError)):
            registry.synthesize('Reviewed take.', output, voice=voice, language='en')
        assert not output.exists()
    assert attempts == [True]
    assert original.read_bytes() == before
    assert len(engine.calls) == 1
    assert not list(tmp_path.glob('.managed-voice-*'))


@pytest.mark.parametrize('change', ['audio-after-get', 'receipt-after-get', 'receipt-after-review'])
def test_recording_reference_rejects_split_receipt_and_pcm_authority(tmp_path, monkeypatch, change):
    from carr_library.application import LibraryApp
    from carr_library.audio.recording import RecordingService
    from tests.storage.test_recording_backup import retained
    import wave

    app = LibraryApp(tmp_path / 'library')
    recorder, record = retained(app)
    store = VoiceProfileStore(app.root)
    path = Path(record['path'])
    receipt = recorder.root / (record['id'] + '.json')
    get = RecordingService.get
    inspect = store.inspect_reference

    def change_receipt():
        value = json.loads(receipt.read_text(encoding='utf-8'))
        value['title'] = 'Changed title'
        receipt.write_text(json.dumps(value), encoding='utf-8')

    def after_get(self, *args, **kwargs):
        result = get(self, *args, **kwargs)
        if change == 'audio-after-get':
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
                stream.writeframes(b'\x02\x00' * 24000)
        elif change == 'receipt-after-get':
            change_receipt()
        return result

    def after_review(*args, **kwargs):
        result = inspect(*args, **kwargs)
        if change == 'receipt-after-review':
            change_receipt()
        return result

    monkeypatch.setattr(RecordingService, 'get', after_get)
    monkeypatch.setattr(store, 'inspect_reference', after_review)
    # Windows may refuse the adversarial write at the verified reader fence;
    # POSIX must independently reject the changed bytes.
    with pytest.raises((OSError, ValueError, RuntimeError)):
        store.inspect_recording(record['id'])
    assert store.snapshot().profiles == ()


@pytest.mark.parametrize('change', ['unchanged', 'measurement-swap', 'header-swap'])
def test_reference_review_keeps_one_pcm_identity_across_measurement_and_digest(tmp_path, monkeypatch, change):
    from carr_library.audio import ffmpeg, voice_profiles
    from carr_library.audio.jobs import file_identity

    library = tmp_path / 'library'
    library.mkdir()
    store = VoiceProfileStore(library)
    selected, decoy, parked = (tmp_path / name for name in ('selected', 'decoy', 'parked'))
    selected.mkdir()
    decoy.mkdir()
    original = wav(selected / 'reference.wav', frames=48000, sample=4096, channels=1)
    wav(decoy / original.name, frames=24000, sample=16384, channels=2)
    identity = file_identity(original.stat())
    digest = sha256(original.read_bytes()).hexdigest()
    calls = []

    def exchange(call, *args, **kwargs):
        calls.append(True)
        selected.rename(parked)
        try:
            decoy.rename(selected)
            try:
                return call(*args, **kwargs)
            finally:
                selected.rename(decoy)
        finally:
            parked.rename(selected)

    if change == 'measurement-swap':
        actual = voice_profiles.measure_peak
        monkeypatch.setattr(voice_profiles, 'measure_peak',
            lambda *args, **kwargs: exchange(actual, *args, **kwargs))
    elif change == 'header-swap':
        actual = ffmpeg.wav_info
        monkeypatch.setattr(ffmpeg, 'wav_info',
            lambda *args, **kwargs: exchange(actual, *args, **kwargs))

    if change == 'unchanged':
        review = store.inspect_reference(original)
        assert review.sha256 == digest and review.identity == identity
        assert review.audio['channels'] == 1 and review.audio['frames'] == 48000
        assert review.audio['peak'] == 0.125
        assert calls == []
    else:
        # On Windows the verified reader can prevent the real directory
        # exchange altogether. Otherwise the substituted identity must be
        # refused, as on POSIX. Never accept a generic unexpected exception.
        with pytest.raises((RuntimeError, PermissionError)) as caught:
            store.inspect_reference(original)
        if isinstance(caught.value, PermissionError):
            assert os.name == 'nt' and caught.value.winerror in (5, 32, 33)
        else:
            assert 'changed' in str(caught.value)
        assert calls == [True]
    assert file_identity(original.stat()) == identity
    assert sha256(original.read_bytes()).hexdigest() == digest
    assert store.snapshot().profiles == ()


@pytest.mark.parametrize('carrier_engine,operation', [
    ('piper', 'voices'), ('piper', 'cache_identity'), ('piper', 'review_voice'),
    ('dordiai-voices', 'voices'), ('dordiai-voices', 'cache_identity'),
    ('sapi4', 'voices'), ('sapi4', 'cache_identity'),
])
@pytest.mark.parametrize('change', ['unchanged', 'disable', 'remove', 'revision', 'engine', 'cancel'])
def test_registered_carrier_rechecks_authority_after_delegate(tmp_path, monkeypatch, carrier_engine, operation, change):
    from dataclasses import replace
    from types import SimpleNamespace
    from carr_library.audio.engines import Voice
    from carr_library.runtime_settings import _ProfileSpeechEngine
    from carr_library.audio.model_manifest import ModelManifestError

    # Exercise the real complete manifest/inventory admission on the unchanged
    # positive path, not a row pointing at a nonexistent installation.
    store, profile = _publication_carrier_fixture(tmp_path, monkeypatch, carrier_engine)
    engine = _ProfileSpeechEngine(store, profile)
    voice = Voice(carrier_engine + ':carrier', 'Carrier', ('uk',), carrier_engine)
    manifest = SimpleNamespace(manifest_sha256=profile.manifest_sha256)
    identity = {'manifest_sha256': manifest.manifest_sha256}
    calls = []
    stopped = False

    def mutate():
        nonlocal stopped
        calls.append(operation)
        if change == 'disable':
            store.set_enabled(profile.id, False)
        elif change == 'remove':
            store.remove(profile.id)
        elif change in ('revision', 'engine'):
            altered = (replace(profile, manifest_sha256='3' * 64) if change == 'revision'
                       else replace(profile, engine='piper' if carrier_engine != 'piper' else 'sapi4'))
            with store._writer():
                store._save(store.snapshot(), (altered,))
        elif change == 'cancel':
            stopped = True

    def voices(**kwargs):
        mutate()
        return (voice,)

    def cache_identity(*args, **kwargs):
        mutate()
        return identity

    def review_voice(*args, **kwargs):
        mutate()
        return voice, identity

    adapter = SimpleNamespace(manifest=manifest, voices=voices,
                              cache_identity=cache_identity, review_voice=review_voice)
    # Isolate only delegate inference/discovery; all registration writes and
    # final authority reads use the real local EngineProfileStore.
    monkeypatch.setattr(engine, '_admit', lambda cancelled: adapter)
    registered_id = engine.id + ':carrier'
    args = () if operation == 'voices' else (registered_id,)
    invoke = lambda: getattr(engine, operation)(*args, cancelled=lambda: stopped)
    if change == 'unchanged':
        result = invoke()
        if operation == 'voices':
            assert len(result) == 1 and result[0].id == registered_id
        elif operation == 'cache_identity':
            assert result == {**identity, 'local_profile_id': profile.id}
        else:
            assert result[0].id == registered_id
            assert result[1] == {**identity, 'local_profile_id': profile.id}
    elif change == 'cancel':
        with pytest.raises(InterruptedError):
            invoke()
    else:
        with pytest.raises(ModelManifestError, match='changed'):
            invoke()
    assert calls == [operation]


@pytest.mark.parametrize('operation', ['voices', 'cache', 'limit', 'publish'])
@pytest.mark.parametrize('change', ['unchanged', 'revision', 'removed', 'stop'])
def test_managed_voice_rechecks_installed_carrier_after_initial_admission(
        tmp_path, monkeypatch, operation, change):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    managed = registry.engines['managed-profile']
    native_identity = base.cache_identity
    calls = []
    stopped = [False]
    output = tmp_path / 'managed-carrier.wav'
    before = original.read_bytes()

    def change_after_identity(*args, **kwargs):
        result = native_identity(*args, **kwargs)
        calls.append(True)
        if len(calls) == 1:
            if change == 'revision':
                engine.revision = 'fixture-v2'
            elif change == 'removed':
                del base.engines['fixture']
            elif change == 'stop':
                stopped[0] = True
        return result

    monkeypatch.setattr(base, 'cache_identity', change_after_identity)

    def invoke():
        cancelled = lambda: stopped[0]
        if operation == 'voices':
            return managed.voices(cancelled=cancelled)
        if operation == 'cache':
            return managed.cache_identity(voice, cancelled=cancelled)
        if operation == 'limit':
            return managed.segment_limit(voice, cancelled=cancelled)
        return managed.synthesize('Reviewed carrier.', output, voice=voice,
                                  language='en', cancelled=cancelled)

    if change == 'stop':
        with pytest.raises(InterruptedError):
            invoke()
    elif change == 'unchanged':
        result = invoke()
        if operation == 'voices':
            assert tuple(row.id for row in result) == (voice,)
        elif operation == 'cache':
            assert result['installed_voice']['revision'] == 'fixture-v1'
        elif operation == 'limit':
            assert result is None
        else:
            assert output.read_bytes() == before
        assert len(calls) == (3 if operation == 'publish' else 2)
    elif operation == 'voices':
        assert invoke() == ()
    else:
        with pytest.raises(EngineUnavailable):
            invoke()
    assert calls and original.read_bytes() == before
    if operation != 'publish' or change != 'unchanged':
        assert not output.exists()


def test_managed_voice_segment_limit_refuses_carrier_changed_by_delegate(tmp_path, monkeypatch):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    before = original.read_bytes()

    def change_during_limit(*args, **kwargs):
        engine.revision = 'fixture-v2'
        return 400

    monkeypatch.setattr(base, 'segment_limit', change_during_limit)
    with pytest.raises(EngineUnavailable, match='changed during use'):
        registry.segment_limit(voice)
    assert original.read_bytes() == before


def _publication_carrier_fixture(tmp_path, monkeypatch, carrier_engine='piper'):
    """Keep actual local manifest/inventory admission in the portable wrapper matrices."""
    from carr_library.runtime_settings import EngineProfileStore
    from tests.audio.test_engine_profiles import installation

    library = tmp_path / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    selected = installation(tmp_path, name='carrier-pack', engine=carrier_engine)
    if carrier_engine == 'sapi4':
        # The wrapper tests intentionally simulate the native carrier. Keep
        # manifest bytes, complete inventory and registration authority real;
        # only the Windows-specific COM/host admission is a portable fixture.
        from carr_library.audio import sapi4

        def reviewed_native_fixture(manifest, *, cancelled):
            assert manifest.engine == 'sapi4'
            assert manifest.path == selected
            assert not cancelled()

        monkeypatch.setattr(sapi4, 'review_profile', reviewed_native_fixture)
    profile = store.register(selected, name='Carrier')
    return store, profile


@pytest.mark.parametrize('carrier_engine', ['piper', 'dordiai-voices', 'sapi4'])
@pytest.mark.parametrize('phase', ['delegate', 'publication-first', 'publication-commit'])
@pytest.mark.parametrize('change', ['unchanged', 'disable', 'remove', 'revision', 'engine', 'cancel'])
def test_registered_carrier_pcm_publication_authority(
        tmp_path, monkeypatch, carrier_engine, phase, change):
    from dataclasses import replace
    from types import SimpleNamespace
    from carr_library.audio import jobs
    from carr_library.audio.model_manifest import ModelManifestError
    from carr_library.runtime_settings import _ProfileSpeechEngine

    store, profile = _publication_carrier_fixture(tmp_path, monkeypatch, carrier_engine)
    engine = _ProfileSpeechEngine(store, profile)
    output = tmp_path / 'registered-carrier.wav'
    stopped = False
    calls = []

    def mutate():
        nonlocal stopped
        if change == 'disable':
            store.set_enabled(profile.id, False)
        elif change == 'remove':
            store.remove(profile.id)
        elif change in ('revision', 'engine'):
            altered = (replace(profile, manifest_sha256='3' * 64) if change == 'revision'
                       else replace(profile, engine='piper' if carrier_engine != 'piper' else 'sapi4'))
            with store._writer():
                store._save(store.snapshot(), (altered,))
        elif change == 'cancel':
            stopped = True

    def synthesize(text, target, *, voice, cancelled, **settings):
        assert voice == carrier_engine + ':carrier'
        assert settings == {'language': 'uk', 'rate': 0, 'volume': .5}
        calls.append(text)
        result = wav(target)
        if phase == 'delegate':
            mutate()
        return result

    adapter = SimpleNamespace(manifest=SimpleNamespace(manifest_sha256=profile.manifest_sha256),
                              synthesize=synthesize)
    monkeypatch.setattr(engine, '_admit', lambda cancelled: adapter)
    native_publish = jobs.publish_noreplace

    def publish(source, target, *, cancelled, **kwargs):
        probes = 0

        def late_change():
            nonlocal probes
            probes += 1
            if (phase, probes) in (('publication-first', 1), ('publication-commit', 2)):
                mutate()
            return cancelled()

        return native_publish(source, target, cancelled=late_change, **kwargs)

    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    invoke = lambda: engine.synthesize('Reviewed carrier.', output, voice=engine.id + ':carrier',
                                      language='uk', rate=0, volume=.5, cancelled=lambda: stopped)
    if change == 'unchanged':
        assert invoke() == output
        assert output.read_bytes() == wav(tmp_path / 'expected.wav').read_bytes()
    elif change == 'cancel':
        with pytest.raises(InterruptedError):
            invoke()
    else:
        with pytest.raises(ModelManifestError, match='changed'):
            invoke()
    assert calls == ['Reviewed carrier.']
    if change != 'unchanged':
        assert not output.exists()
    assert not list(tmp_path.glob('.registered-speech-*'))


@pytest.mark.parametrize('fault', ['invalid-pcm', 'replaced-pcm', 'cleanup-pending'])
def test_registered_carrier_pcm_stage_is_validated_or_retained(tmp_path, monkeypatch, fault):
    from types import SimpleNamespace
    from carr_library.audio import jobs
    from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
    from carr_library.runtime_settings import _ProfileSpeechEngine

    store, profile = _publication_carrier_fixture(tmp_path, monkeypatch)
    engine = _ProfileSpeechEngine(store, profile)
    output = tmp_path / 'registered-carrier.wav'
    quiet = [False]
    owner = CleanupOwner(lambda: quiet[0])
    stage_paths = []

    def synthesize(text, target, **settings):
        stage_paths.append(Path(target))
        if fault == 'invalid-pcm':
            Path(target).write_bytes(b'Not a WAV')
        else:
            wav(target)
        if fault == 'cleanup-pending':
            raise AudioCleanupPending('Synthetic pending owner.', cleanup_owner=owner)
        return Path(target)

    adapter = SimpleNamespace(manifest=SimpleNamespace(manifest_sha256=profile.manifest_sha256),
                              synthesize=synthesize)
    monkeypatch.setattr(engine, '_admit', lambda cancelled: adapter)
    native_publish = jobs.publish_noreplace

    def publish(source, target, **kwargs):
        if fault == 'replaced-pcm':
            replacement = wav(Path(source).with_name('replacement.wav'), sample=-4096)
            os.replace(replacement, source)
        return native_publish(source, target, **kwargs)

    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    invoke = lambda: engine.synthesize('Reviewed carrier.', output, voice=engine.id + ':carrier')
    if fault == 'cleanup-pending':
        with pytest.raises(AudioCleanupPending) as caught:
            invoke()
        assert caught.value.cleanup_owner is owner and stage_paths[0].is_file()
        assert not owner.close()
        assert stage_paths[0].is_file()
        quiet[0] = True
        assert owner.close()
    else:
        with pytest.raises((OSError, ValueError, RuntimeError)):
            invoke()
    assert not output.exists()
    assert not stage_paths[0].parent.exists()
    assert not list(tmp_path.glob('.registered-speech-*'))


@pytest.mark.parametrize('route', ['registered', 'managed'])
@pytest.mark.parametrize('boundary', ['unchanged', 'publisher-entry', 'post-flush'])
def test_voice_wrapper_pcm_digest_survives_writable_publication(tmp_path, monkeypatch, route, boundary):
    """Actual WAV and no-replace publication; simulate coincident metadata."""
    from types import SimpleNamespace
    from carr_library import native_file_metadata
    from carr_library.audio import jobs
    from carr_library.runtime_settings import _ProfileSpeechEngine

    output = tmp_path / 'take.wav'
    mutations = []
    calls = []
    if route == 'managed':
        store, original, saved = prepared(tmp_path)
        engine, _, registry, voice = bound(store, saved)
        expected = original.read_bytes()
        invoke = lambda: registry.synthesize('Reviewed.', output, voice=voice, language='en')
    else:
        store, profile = _publication_carrier_fixture(tmp_path, monkeypatch)
        engine = _ProfileSpeechEngine(store, profile)
        expected = wav(tmp_path / 'expected.wav').read_bytes()

        def delegate(text, target, **settings):
            calls.append(text)
            return wav(target)

        adapter = SimpleNamespace(manifest=SimpleNamespace(manifest_sha256=profile.manifest_sha256),
                                  synthesize=delegate)
        monkeypatch.setattr(engine, '_admit', lambda cancelled: adapter)
        invoke = lambda: engine.synthesize('Reviewed.', output, voice=engine.id + ':carrier')

    # Match the existing OmniVoice collision regression: suppress only metadata
    # differences in the controlled test, never the content digest or publisher.
    creation = {}
    if os.name != 'nt':
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                            creation.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    actual_publish = jobs.publish_noreplace

    def mutate(path):
        before = path.stat()
        original_bytes = path.read_bytes()
        with path.open('r+b') as stream:
            stream.seek(-1, os.SEEK_END)
            tail = stream.read(1)
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([tail[0] ^ 1]))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert path.read_bytes() != original_bytes
        assert jobs.file_identity(path.stat()) == jobs.file_identity(before)
        mutations.append(path)

    def publish(source, destination, **kwargs):
        if Path(destination) != output:
            return actual_publish(source, destination, **kwargs)
        if boundary == 'publisher-entry':
            mutate(source)
        elif boundary == 'post-flush':
            callback = kwargs['cancelled']
            probes = 0

            def late_change():
                nonlocal probes
                probes += 1
                if probes == 2:
                    mutate(source)
                return callback()

            kwargs['cancelled'] = late_change
        return actual_publish(source, destination, **kwargs)

    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    if boundary == 'unchanged':
        assert invoke() == output
        assert output.read_bytes() == expected
        assert not mutations
    else:
        with pytest.raises((ValueError, RuntimeError), match='changed'):
            invoke()
        assert len(mutations) == 1
        assert not output.exists()
    if route == 'managed':
        assert original.read_bytes() == expected
        assert len(engine.calls) == 1
    else:
        assert calls == ['Reviewed.']
    assert not list(tmp_path.glob('.managed-voice-*'))
    assert not list(tmp_path.glob('.registered-speech-*'))



@pytest.mark.parametrize('boundary', ['publisher-entry', 'post-flush'])
@pytest.mark.parametrize('fault', ['unchanged', 'catalog', 'binding', 'reference', 'carrier', 'cancel'])
def test_managed_voice_rechecks_consent_at_publication(tmp_path, monkeypatch, boundary, fault):
    """Actual private PCM, local consent records and atomic publisher; no model."""
    from carr_library.audio import jobs
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    managed = registry.engines['managed-profile']
    output = tmp_path / 'final-consented.wav'
    before = original.read_bytes()
    reference = store.root / saved['profile']['versions'][-1]['reference']['filename']
    actual_publish = jobs.publish_noreplace
    armed = [False]
    observed = []

    def cancelled():
        if not armed[0]:
            return False
        armed[0] = False
        observed.append(fault)
        if fault == 'catalog':
            value = json.loads(store.path.read_text('utf-8'))
            value['revision'] += 1
            store.path.write_text(json.dumps(value), encoding='utf-8')
        elif fault == 'binding':
            value = json.loads(store.activation_path.read_text('utf-8'))
            value['bindings'][saved['profile']['id']]['engine_sha256'] = 'f' * 64
            store.activation_path.write_text(json.dumps(value), encoding='utf-8')
        elif fault == 'reference':
            wav(reference, sample=-4096)
        elif fault == 'carrier':
            engine.revision = 'fixture-v2'
        return fault == 'cancel'

    def publish(source, destination, **kwargs):
        if Path(destination) != output:
            return actual_publish(source, destination, **kwargs)
        callback = kwargs['cancelled']
        probes = 0

        def observe():
            nonlocal probes
            probes += 1
            if probes == (1 if boundary == 'publisher-entry' else 2):
                armed[0] = True
            return callback()

        kwargs['cancelled'] = observe
        return actual_publish(source, destination, **kwargs)

    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    if fault == 'unchanged':
        assert managed.synthesize('Reviewed.', output, voice=voice, language='en',
                                  cancelled=cancelled) == output
        assert output.read_bytes() == before
    else:
        with pytest.raises((EngineUnavailable, InterruptedError, RuntimeError, ValueError, OSError)):
            managed.synthesize('Reviewed.', output, voice=voice, language='en', cancelled=cancelled)
        assert not output.exists()
    assert observed == [fault]
    assert len(engine.calls) == 1
    assert original.read_bytes() == before
    assert not list(tmp_path.glob('.managed-voice-*'))


@pytest.mark.parametrize('target', ['reference', 'output'])
def test_managed_voice_polls_direct_stop_inside_final_digest(tmp_path, monkeypatch, target):
    from threading import Event
    from carr_library.audio import jobs, voice_profiles

    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    managed = registry.engines['managed-profile']
    reference = store.root / saved['profile']['versions'][-1]['reference']['filename']
    output = tmp_path / 'final-stop.wav'
    stop = Event()
    inside_publish = False
    interrupted_digest = []
    actual_publish = jobs.publish_noreplace
    actual_digest = voice_profiles.sha256_file
    before = original.read_bytes()

    def publish(source, destination, **kwargs):
        nonlocal inside_publish
        if Path(destination) != output:
            return actual_publish(source, destination, **kwargs)
        inside_publish = True
        try:
            return actual_publish(source, destination, **kwargs)
        finally:
            inside_publish = False

    def digest(path, **kwargs):
        chosen = (Path(path) == reference if target == 'reference'
                  else Path(path).name == 'speech.wav')
        if inside_publish and chosen and not stop.is_set():
            stop.set()
            try:
                return actual_digest(path, **kwargs)
            except jobs.RenderCancelled:
                interrupted_digest.append(target)
                raise
        return actual_digest(path, **kwargs)

    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    monkeypatch.setattr(voice_profiles, 'sha256_file', digest)
    with pytest.raises((jobs.RenderCancelled, InterruptedError)):
        managed.synthesize('Reviewed.', output, voice=voice, language='en',
                           cancelled=stop.is_set)
    assert interrupted_digest == [target]
    assert not output.exists()
    assert not list(tmp_path.glob('.managed-voice-*'))
    assert original.read_bytes() == before
    stop.clear()
    # Use the real digest and publisher for an independent retry.
    monkeypatch.setattr(voice_profiles, 'sha256_file', actual_digest)
    monkeypatch.setattr(jobs, 'publish_noreplace', actual_publish)
    assert managed.synthesize('Reviewed.', output, voice=voice, language='en',
                              cancelled=stop.is_set) == output
    assert output.read_bytes() == before


@pytest.mark.parametrize('fault', ['stop', 'io', 'validation', 'keyboard', 'none'])
def test_managed_voice_private_scratch_preserves_primary_failure(tmp_path, monkeypatch, fault):
    import tempfile
    from carr_library.audio import engines

    store, original, saved = prepared(tmp_path)
    _, _, registry, voice = bound(store, saved)
    managed = registry.engines['managed-profile']
    output = tmp_path / 'managed-private-cleanup.wav'
    before = original.read_bytes()
    actual_temp = tempfile.TemporaryDirectory
    stages = []
    calls = []

    class FailingStage:
        def __init__(self, *args, **kwargs):
            self.owned = actual_temp(*args, **kwargs)
            self.name = self.owned.name
            stages.append(self)

        def cleanup(self):
            calls.append(self.name)
            raise OSError('Synthetic secondary cleanup failure.')

    def temporary(*args, **kwargs):
        if kwargs.get('prefix') == '.managed-voice-':
            return FailingStage(*args, **kwargs)
        return actual_temp(*args, **kwargs)

    monkeypatch.setattr(tempfile, 'TemporaryDirectory', temporary)
    primary = {'stop': InterruptedError('Synthetic Stop.'),
               'io': OSError('Synthetic primary IO failure.'),
               'validation': ValueError('Synthetic validation refusal.'),
               'keyboard': KeyboardInterrupt('Synthetic interruption.'),
               'none': None}[fault]
    if primary is not None:
        def fail(_registry, _text, path, **settings):
            wav(path)
            raise primary
        monkeypatch.setattr(engines, 'synthesize_with_resources', fail)

    try:
        if primary is None:
            # Existing no-primary cleanup failure remains visible.
            with pytest.raises(OSError, match='Synthetic secondary cleanup failure'):
                managed.synthesize('Reviewed.', output, voice=voice, language='en')
            assert output.is_file()
        else:
            with pytest.raises(type(primary)) as caught:
                managed.synthesize('Reviewed.', output, voice=voice, language='en')
            assert caught.value is primary
            assert primary.__notes__ == [
                'Managed voice private scratch cleanup failed; local cleanup is still required.']
            assert not output.exists()
            assert (Path(stages[0].name) / 'speech.wav').is_file()
        assert len(stages) == 1 and calls == [stages[0].name]
        assert original.read_bytes() == before
    finally:
        for stage in stages:
            stage.owned.cleanup()
