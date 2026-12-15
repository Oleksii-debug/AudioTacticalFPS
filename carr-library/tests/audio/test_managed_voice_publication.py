"""Managed installed-voice alias publication; synthetic PCM, no cloning claim."""
import json
from pathlib import Path
import wave

import pytest

from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
from carr_library.audio.engines import EngineUnavailable
from tests.audio.voice_profile_fixtures import bound, prepared


def _change_authority(store, saved, kind):
    if kind == 'catalog':
        data = json.loads(store.path.read_text('utf-8'))
        data['revision'] += 1
        store.path.write_text(json.dumps(data), encoding='utf-8')
    else:
        data = json.loads(store.activation_path.read_text('utf-8'))
        data['bindings'][saved['profile']['id']]['engine_sha256'] = 'f' * 64
        store.activation_path.write_text(json.dumps(data), encoding='utf-8')


@pytest.mark.parametrize('fault', [
    'catalog', 'binding', 'engine', 'reference', 'cancel', 'collision', 'invalid_pcm',
    'language_removed', 'voice_withdrawn',
])
def test_unsettled_installed_voice_output_never_publishes(tmp_path, monkeypatch, fault):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    original_bytes = original.read_bytes()
    target = tmp_path / 'final.wav'
    stopped = [False]
    native = engine.synthesize

    def mutate(*args, **kwargs):
        ready = Path(native(*args, **kwargs))
        if fault in ('catalog', 'binding'):
            _change_authority(store, saved, fault)
        elif fault == 'engine':
            engine.revision = 'different-installed-model'
        elif fault == 'language_removed':
            engine.languages = ('en',)
        elif fault == 'voice_withdrawn':
            monkeypatch.setattr(engine, 'voices', lambda **kwargs: ())
        elif fault == 'reference':
            reference = store.root / saved['profile']['versions'][-1]['reference']['filename']
            # Windows may refuse this write while the verified reference is held.
            reference.write_bytes(b'changed reference')
        elif fault == 'cancel':
            stopped[0] = True
        elif fault == 'collision':
            target.write_bytes(b'another writer')
        elif fault == 'invalid_pcm':
            ready.write_bytes(b'not PCM')
        return ready

    monkeypatch.setattr(engine, 'synthesize', mutate)
    with pytest.raises((EngineUnavailable, RuntimeError, OSError, ValueError, EOFError, wave.Error)):
        registry.synthesize('Synthetic fixture.', target, voice=voice, language='uk',
                            cancelled=lambda: stopped[0])
    if fault == 'collision':
        assert target.read_bytes() == b'another writer'
    else:
        assert not target.exists()
    assert original.read_bytes() == original_bytes
    assert not list(tmp_path.glob('.managed-voice-*'))


@pytest.mark.parametrize('fault', ['catalog', 'binding', 'reference'])
def test_failed_final_admission_not_added_to_voice_catalogue(tmp_path, monkeypatch, fault):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    prior = store._voice

    def mutate(*args, **kwargs):
        value = prior(*args, **kwargs)
        if fault in ('catalog', 'binding'):
            _change_authority(store, saved, fault)
        else:
            reference = store.root / saved['profile']['versions'][-1]['reference']['filename']
            # This occurs before opening the guarded reference stream.
            reference.write_bytes(b'changed reference')
        return value

    monkeypatch.setattr(store, '_voice', mutate)
    assert registry.engines['managed-profile'].voices() == ()


def test_success_publishes_pcm_and_keeps_language_controls(tmp_path):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    target = tmp_path / 'final.wav'
    assert registry.synthesize('Synthetic.', target, voice=voice, language='en',
                               rate=2, pitch=-1, volume=.5) == target
    assert engine.calls == [('Synthetic.', 'fixture:installed', 'en',
                             {'rate': 2, 'pitch': -1, 'volume': .5})]
    with wave.open(str(target), 'rb') as audio:
        assert audio.getnframes() == 72000 and audio.getsampwidth() == 2
    assert not list(tmp_path.glob('.managed-voice-*'))


def test_pending_engine_retains_private_stage_and_profile_lock(tmp_path, monkeypatch):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    target = tmp_path / 'final.wav'
    quiet = [False]
    owner = CleanupOwner(lambda: quiet[0])
    native = engine.synthesize

    def pending(*args, **kwargs):
        native(*args, **kwargs)
        raise AudioCleanupPending('Synthetic pending owner.', cleanup_owner=owner)

    monkeypatch.setattr(engine, 'synthesize', pending)
    with pytest.raises(AudioCleanupPending):
        registry.synthesize('Synthetic.', target, voice=voice, language='en')
    assert not target.exists()
    assert len(list(tmp_path.glob('.managed-voice-*'))) == 1
    with pytest.raises(RuntimeError, match='operation is active'):
        store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Wait.')
    assert owner.close() is False
    quiet[0] = True
    assert owner.close() is True
    assert not list(tmp_path.glob('.managed-voice-*'))
    store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Finished.')
    assert not target.exists()


@pytest.mark.parametrize('operation', ['voices', 'cache_identity', 'segment_limit'])
@pytest.mark.parametrize('fault', ['language_removed', 'voice_withdrawn'])
def test_final_admission_requires_current_carrier_catalogue(tmp_path, monkeypatch, operation, fault):
    store, original, saved = prepared(tmp_path)
    engine, base, registry, voice = bound(store, saved)
    managed = registry.engines['managed-profile']
    native = engine.cache_identity

    def mutate(*args, **kwargs):
        identity = native(*args, **kwargs)
        # Keep the cache identity unchanged: installed adapters can expose a
        # changed catalogue without changing their executable or voice ID.
        if fault == 'language_removed':
            engine.languages = ('en',)
        else:
            monkeypatch.setattr(engine, 'voices', lambda **kwargs: ())
        return identity

    monkeypatch.setattr(engine, 'cache_identity', mutate)
    if operation == 'voices':
        assert managed.voices() == ()
    else:
        with pytest.raises((EngineUnavailable, ValueError)):
            getattr(managed, operation)(voice)
    assert not list(tmp_path.glob('.managed-voice-*'))
