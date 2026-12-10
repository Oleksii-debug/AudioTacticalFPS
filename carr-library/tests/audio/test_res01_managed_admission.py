"""Managed alias catalogue and cancellation boundaries; no model inference."""
from contextlib import contextmanager
import wave
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.voice_profiles import ManagedVoiceEngine, VoiceProfileStore


class Carrier:
    id = 'fixture'

    def __init__(self, languages):
        self.languages = languages

    def voices(self, *, cancelled=lambda: False):
        return (Voice('fixture:one', 'Synthetic', self.languages, self.id),)


@pytest.mark.parametrize('languages', [None, 42, 'uk', {'uk': True}, ['uk', 'ja', 'pl'],
    ('uk', None), ('uk', 2), ('uk', 'uK'), ('uK',), ('uk', 'en--US'),
    ('uk', 'a' * 65), ('uk',) * 1025])
def test_malformed_carrier_catalogue_cannot_authorize_binding(languages):
    registry = VoiceRegistry((Carrier(languages),))
    with pytest.raises(ValueError):
        VoiceProfileStore._voice(registry, 'fixture:one', ['uk'], lambda: False)


@pytest.mark.parametrize('languages,requested', [
    (('UK', 'en_US'), ['uk', 'en-us']),
    # Registry snapshots require immutable language metadata. The requested
    # selection remains a list; the carrier's advertised metadata is a tuple.
    (('uk', 'ja', 'pl'), ['ja', 'pl']),
    (('uk', 'UK'), ['uk']),
    (tuple(f'aa-{i:04d}' for i in range(1024)), ['aa-1023']),
])
def test_valid_carrier_declarations_preserve_compatibility(languages, requested):
    registry = VoiceRegistry((Carrier(languages),))
    assert VoiceProfileStore._voice(registry, 'fixture:one', requested, lambda: False).id == 'fixture:one'


@pytest.mark.parametrize('phase', ['before', 'snapshot', 'bindings'])
def test_empty_managed_catalogue_honors_cancellation(phase):
    state = {'stop': phase == 'before', 'calls': []}

    def snapshot():
        state['calls'].append('snapshot')
        state['stop'] |= phase == 'snapshot'
        return SimpleNamespace(profiles=())

    def bindings():
        state['calls'].append('bindings')
        state['stop'] |= phase == 'bindings'
        return {}

    engine = ManagedVoiceEngine(SimpleNamespace(snapshot=snapshot, _bindings=bindings), None)
    with pytest.raises(InterruptedError):
        engine.voices(cancelled=lambda: state['stop'])
    assert state['calls'] == {'before': [], 'snapshot': ['snapshot'],
                              'bindings': ['snapshot', 'bindings']}[phase]


def alias():
    calls = []
    def synthesize(text, output, **kwargs):
        calls.append(((text, output), kwargs))
        with wave.open(str(output), 'wb') as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(24000)
            stream.writeframes(b'\x01\x00' * 240)

    registry = SimpleNamespace(synthesize=synthesize)
    engine = ManagedVoiceEngine(None, registry)

    @contextmanager
    def admitted(voice, cancelled, *, publish=None):
        yield None, None, {'voice_id': 'fixture:one', 'languages': ['uk', 'en-us', 'ja']}, None, None
        if publish is not None:
            publish(lambda: None)

    engine._admitted = admitted
    return engine, calls


@pytest.mark.parametrize('language', [None, 3, 'uK', 'uk\n', 'x' * 65])
def test_direct_alias_rejects_malformed_language_without_delegation(language, tmp_path):
    engine, calls = alias()
    with pytest.raises(ValueError):
        engine.synthesize('Text', tmp_path / 'unused.wav', voice='managed-profile:fixture:1', language=language)
    assert not calls


@pytest.mark.parametrize('language', ['UK', 'en_US', 'ja'])
def test_direct_alias_keeps_explicit_language(language, tmp_path):
    engine, calls = alias()
    engine.synthesize('Text', tmp_path / 'out.wav', voice='managed-profile:fixture:1', language=language)
    assert len(calls) == 1 and calls[0][1]['language'] == language
    assert (tmp_path / 'out.wav').is_file()


def test_direct_alias_honors_cancellation_before_delegation(tmp_path):
    engine, calls = alias()
    with pytest.raises(InterruptedError):
        engine.synthesize('Text', tmp_path / 'unused.wav', voice='managed-profile:fixture:1',
                          language='uk', cancelled=lambda: True)
    assert not calls


def test_admitted_alias_preserves_existing_resource_lease(tmp_path):
    engine, calls = alias()
    lease = object()
    delegated = []

    def admitted(text, output, *, resource_lease, **kwargs):
        delegated.append(resource_lease)
        return engine.registry.synthesize(text, output, **kwargs)

    engine.registry.synthesize_admitted = admitted
    target = tmp_path / 'admitted.wav'
    assert engine.synthesize_admitted('Text', target, resource_lease=lease,
        voice='managed-profile:fixture:1', language='uk') == target
    assert delegated == [lease]
    assert len(calls) == 1 and calls[0][1]['language'] == 'uk'
    with wave.open(str(target), 'rb') as stream:
        assert stream.getnframes() == 240
