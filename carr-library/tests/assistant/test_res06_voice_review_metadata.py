"""Local director catalogue admission, no speech engine or network needed."""
from types import SimpleNamespace

import pytest

from carr_library.assistant import production


@pytest.mark.parametrize('availability', [1, 'false', 'true', [], [False], None, False])
def test_invalid_or_unavailable_voice_is_not_admitted(availability):
    voice = SimpleNamespace(id='local:test', available=availability)
    with pytest.raises(ValueError, match='currently available'):
        production._review_voice([voice], voice.id)


@pytest.mark.parametrize('explicit', [True, False])
def test_available_and_legacy_voice_remain_compatible(explicit):
    voice = SimpleNamespace(id='local:test')
    if explicit:
        voice.available = True
    assert production._review_voice([voice], voice.id) is voice


@pytest.mark.parametrize('language', ['en-', 'en-!', 'en bad', 'en-123456789', 'en--US'])
def test_malformed_advertised_language_cannot_authorize_synthesis(monkeypatch, language):
    monkeypatch.setattr(production, '_synthesis_lines', lambda *_: iter([('local:test', 'en')]))
    with pytest.raises(ValueError, match='valid language inventory'):
        production._review_synthesis_languages(None, {'local:test': SimpleNamespace(languages=('en', language))}, lambda: False)


@pytest.mark.parametrize('advertised, requested', [('en_US', 'en-GB'), ('UK', 'uk'), ('cmn-Hans-CN', 'cmn')])
def test_existing_primary_language_matching_remains(monkeypatch, advertised, requested):
    monkeypatch.setattr(production, '_synthesis_lines', lambda *_: iter([('local:test', requested)]))
    production._review_synthesis_languages(None, {'local:test': SimpleNamespace(languages=(advertised,))}, lambda: False)


def test_stop_during_language_inventory(monkeypatch):
    calls = iter([False, True])
    monkeypatch.setattr(production, '_synthesis_lines', lambda *_: iter([]))
    with pytest.raises(InterruptedError):
        production._review_synthesis_languages(None, {'local:test': SimpleNamespace(languages=('uk', 'en'))}, lambda: next(calls))
