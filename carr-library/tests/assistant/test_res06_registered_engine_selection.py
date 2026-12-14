"""Select the exact registered clone for the shared RES-06 acceptance route."""
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import Voice, VoiceRegistry

PROFILE = 'a' * 32
MANIFEST = 'b' * 64
OMNI = 'kx47-omnivoice'
OPEN = 'kx47-openvoice'


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / 'scripts'))
    return importlib.import_module('res06_omnivoice_handoff')


@pytest.mark.parametrize('engine_name', [OMNI, OPEN])
@pytest.mark.parametrize('variant', ['exact', 'disabled', 'wrong-profile-engine',
    'wrong-profile-id', 'missing-language', 'unavailable', 'wrong-manifest',
    'wrong-engine-receipt', 'wrong-profile-receipt', 'wrong-voice-id'])
def test_exact_named_clone_admission(probe, monkeypatch, tmp_path, engine_name, variant):
    from carr_library import runtime_settings
    from carr_library.audio import kx47_named_voice, kx47_omnivoice

    profile = SimpleNamespace(id=PROFILE, enabled=True, engine=engine_name,
                              manifest_sha256=MANIFEST)
    if variant == 'disabled':
        profile.enabled = False
    elif variant == 'wrong-profile-engine':
        profile.engine = OPEN if engine_name == OMNI else OMNI
    elif variant == 'wrong-profile-id':
        profile.id = 'c' * 32
    calls = []

    def store_for(private):
        assert private == tmp_path
        return SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda requested: profile))

    class Selected:
        def __init__(self, store, row):
            self.profile_id = row.id
            self.id = 'local-' + row.id
            self.voice_id = self.id + ':voice'
            if variant == 'wrong-voice-id':
                self.voice_id = self.id + ':other'

        def voices(self, *, cancelled=lambda: False):
            languages = ('en',) if variant == 'missing-language' else ('uk', 'en')
            return (Voice(self.voice_id, 'Fixture clone', languages, self.id,
                          available=variant != 'unavailable'),)

        def cache_identity(self, voice, *, cancelled=lambda: False):
            assert voice == self.voice_id
            return {'engine': OPEN if variant == 'wrong-engine-receipt' and engine_name == OMNI
                    else OMNI if variant == 'wrong-engine-receipt' else engine_name,
                    'local_profile_id': 'd' * 32 if variant == 'wrong-profile-receipt' else PROFILE,
                    'manifest_sha256': 'e' * 64 if variant == 'wrong-manifest' else MANIFEST}

        def synthesize(self, *args, **kwargs):
            pytest.fail('Admission must not synthesize.')

    class Carrier:
        id = 'fixture-carrier'
        def voices(self, **kwargs):
            pytest.fail('A carrier must not be exposed as the selected clone.')

    def configured(private, *, ffmpeg):
        calls.append((private, ffmpeg))
        assert engine_name == OPEN
        return VoiceRegistry([Carrier(), Selected(None, profile)])

    monkeypatch.setattr(runtime_settings, 'EngineProfileStore', store_for)
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry', configured)
    monkeypatch.setattr(kx47_named_voice, 'NamedOpenVoiceEngine', Selected)
    monkeypatch.setattr(kx47_omnivoice, 'OmniVoiceEngine', Selected)
    binary = tmp_path / 'ffmpeg'
    if variant == 'exact':
        found, registry, voice, identity = probe.select_registered_voice(
            tmp_path, binary, PROFILE, engine_name, ('uk', 'en'))
        assert found is profile
        assert voice == 'local-' + PROFILE + ':voice'
        assert tuple(registry.engines) == ('local-' + PROFILE,)
        assert identity == {'engine': engine_name, 'local_profile_id': PROFILE,
                            'manifest_sha256': MANIFEST}
        assert calls == ([(tmp_path, binary)] if engine_name == OPEN else [])
    else:
        with pytest.raises(ValueError):
            probe.select_registered_voice(tmp_path, binary, PROFILE, engine_name, ('uk', 'en'))


@pytest.mark.parametrize('variant', ['missing', 'wrong-class'])
def test_openvoice_never_falls_back_to_carrier(probe, monkeypatch, tmp_path, variant):
    from carr_library import runtime_settings
    from carr_library.audio import kx47_named_voice

    profile = SimpleNamespace(id=PROFILE, enabled=True, engine=OPEN, manifest_sha256=MANIFEST)
    monkeypatch.setattr(runtime_settings, 'EngineProfileStore',
        lambda private: SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda requested: profile)))

    class Selected:
        pass

    class Carrier:
        id = 'local-' + PROFILE
        def voices(self, **kwargs):
            pytest.fail('A different engine must never be enumerated as a clone.')

    monkeypatch.setattr(kx47_named_voice, 'NamedOpenVoiceEngine', Selected)
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry',
        lambda *args, **kwargs: VoiceRegistry([] if variant == 'missing' else [Carrier()]))
    with pytest.raises(ValueError, match='not available'):
        probe.select_registered_voice(tmp_path, None, PROFILE, OPEN, ('uk', 'en'))


@pytest.mark.parametrize('engine_name,profile_id', [('piper', PROFILE), (OPEN, 'not-a-profile')])
def test_unrecognized_engine_or_profile_fails_before_discovery(
        probe, monkeypatch, tmp_path, engine_name, profile_id):
    from carr_library import runtime_settings
    monkeypatch.setattr(runtime_settings, 'EngineProfileStore',
        lambda *args: pytest.fail('Invalid identity must not open the profile store.'))
    with pytest.raises(ValueError):
        probe.select_registered_voice(tmp_path, None, profile_id, engine_name, ('uk', 'en'))
