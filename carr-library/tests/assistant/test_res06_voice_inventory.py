"""Regressions for assistant voice discovery and master-mix validation."""
from types import SimpleNamespace

import pytest

from carr_library.assistant import local_tools


def voice(languages, identity='fixture:voice'):
    return SimpleNamespace(id=identity, name='Контрольний голос', languages=languages)


def discover(voices, *, limit=100, budget=8 * 1024**2, cancelled=lambda: False):
    production = SimpleNamespace(voices=lambda **kwargs: iter(voices))
    service = SimpleNamespace(production=production)
    step = SimpleNamespace(tool='voice.list', arguments={'limit': limit})
    local_tools.validate_arguments(step.tool, step.arguments)
    return local_tools.execute(service, step, SimpleNamespace(max_bytes=budget),
                               workspace=None, cancelled=cancelled)


@pytest.mark.parametrize('count', [0, 1, 256, 257, 512, 646, 1024])
def test_preserves_advertised_languages(count):
    languages = tuple(f'x-{i}' for i in range(count))
    result = discover([voice(languages)])
    assert result['voices'][0]['languages'] == list(languages)
    assert not result['truncated']
    assert 'descriptive' in result['notice']


def test_rejects_above_language_metadata_budget():
    with pytest.raises(ValueError, match='language metadata budget'):
        discover([voice(['uk'] * 1025)])


@pytest.mark.parametrize('languages', ['uk', {'uk': True}, iter(['uk']), b'uk'])
def test_rejects_non_sequence_metadata(languages):
    with pytest.raises(ValueError, match='bounded language sequence'):
        discover([voice(languages)])


def test_retains_limit_and_byte_budget():
    result = discover([voice(['uk']), voice(['en'], 'fixture:other')], limit=1)
    assert len(result['voices']) == 1 and result['truncated']
    with pytest.raises(ValueError, match='reviewed byte budget'):
        discover([voice(['uk'])], budget=8)


def test_rejects_duplicate_voice_and_invalid_language():
    with pytest.raises(ValueError, match='repeated a voice identity'):
        discover([voice(['uk']), voice(['en'])])
    with pytest.raises(ValueError, match='voice language'):
        discover([voice(['x' * 129])])


def test_cancelled_does_not_enumerate_registry():
    def unavailable():
        raise AssertionError('Registry enumerated after cancellation.')
        yield

    with pytest.raises(InterruptedError):
        discover(unavailable(), cancelled=lambda: True)


@pytest.mark.parametrize('mix', [10**400, -(10**400), float('nan'), float('inf'), True, -0.1, 1.1])
def test_invalid_master_mix_is_rejected_before_edit(mix, monkeypatch):
    def forbidden(*args):
        raise AssertionError('Invalid proposal reached the editor.')

    monkeypatch.setattr(local_tools, '_edit_effects', forbidden)
    with pytest.raises(ValueError, match='Dry/wet mix'):
        local_tools.validate_arguments('audio.effects', {
            'script': 'Hello', 'target': None, 'effects': [], 'master_mix': mix})


@pytest.mark.parametrize('mix', [0, 0.5, 1])
def test_valid_master_mix_reaches_detached_editor(mix, monkeypatch):
    calls = []
    monkeypatch.setattr(local_tools, '_edit_effects', calls.append)
    arguments = {'script': 'Hello', 'target': None, 'effects': [], 'master_mix': mix}
    local_tools.validate_arguments('audio.effects', arguments)
    assert calls == [arguments]
