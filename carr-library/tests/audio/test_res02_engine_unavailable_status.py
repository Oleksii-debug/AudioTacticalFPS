"""Missing local engine requests must retain the actionable registry notice."""
from types import SimpleNamespace

import pytest

from carr_library.audio import engines


@pytest.mark.parametrize('engine,reason', [
    ('sapi4', 'SAPI 4 needs an explicitly verified installed 32-bit voice.'),
    ('sapi5', 'SAPI 5 requires Windows.'),
    ('sapi5-32', 'SAPI 5 requires Windows.'),
    ('piper', 'No verified local Piper voice is configured.'),
    ('dordiai-voices', 'Select a verified installed dordiai-voices manifest; voices are never bundled automatically.'),
    ('espeak-ng', 'eSpeak NG is not installed.'),
])
@pytest.mark.parametrize('operation', ['segment_limit', 'cache_identity', 'synthesize'])
def test_missing_local_engine_preserves_configuration_reason(monkeypatch, tmp_path, engine, reason, operation):
    # Simulate an empty POSIX installation without mutating global os.name.
    monkeypatch.setattr(engines, 'os', SimpleNamespace(name='posix'))
    monkeypatch.setattr(engines, 'shutil', SimpleNamespace(which=lambda _: None))
    registry = engines.default_registry()
    voice = engine + ':test'
    destination = tmp_path / 'speech.wav'
    with pytest.raises(engines.EngineUnavailable) as failure:
        if operation == 'synthesize':
            registry.synthesize('Тест', destination, voice=voice, language='uk')
        else:
            getattr(registry, operation)(voice)
    assert reason in str(failure.value)
    assert 'No substitute was used.' in str(failure.value)
    if engine == 'sapi4':
        assert 'Open Local engine profiles, then Review installed SAPI 4.' in str(failure.value)
        assert 'No voice is selected automatically.' in str(failure.value)
        assert 'not yet supported' not in str(failure.value)
    assert not destination.exists()
    assert not registry.engines


def test_unknown_engine_does_not_inherit_other_engine_notice():
    registry = engines.VoiceRegistry(notices=[
        {'engine': 'sapi4', 'available': False, 'reason': 'Requires a separate helper.'},
    ])
    with pytest.raises(engines.EngineUnavailable) as failure:
        registry.cache_identity('sapi5:voice')
    assert 'Requires a separate helper.' not in str(failure.value)
    assert 'The local sapi5 engine is not installed or configured.' in str(failure.value)
    assert 'No substitute was used.' in str(failure.value)


def test_registered_engine_is_not_replaced_or_blocked_by_notice():
    engine = SimpleNamespace(id='piper', cache_identity=lambda voice: {'voice': voice})
    registry = engines.VoiceRegistry([engine], notices=[
        {'engine': 'piper', 'available': False, 'reason': 'Old notice.'},
    ])
    assert registry.cache_identity('piper:voice') == {'voice': 'piper:voice'}
