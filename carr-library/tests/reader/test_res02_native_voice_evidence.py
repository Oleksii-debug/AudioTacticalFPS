"""Synthetic contracts for the real Windows reader's voice evidence."""
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


SMOKE = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'scripts' / 'windows_live_reading_smoke.py'))
select = SMOKE['_english_sapi_selection']
identity = SMOKE['_qualified_voice_identity']


def voice(**changes):
    fields = dict(id='sapi5:fixture', name='Synthetic voice', languages=('uk-UA', 'en-GB'),
                  engine='sapi5', available=True)
    fields.update(changes)
    return SimpleNamespace(**fields)


@pytest.mark.parametrize('languages,expected', [
    (('uk-UA', 'en-GB'), (0, 'en-GB')),
    (('en-US', 'uk-UA'), (0, 'en-US')),
    (('EN-GB',), (0, 'EN-GB')),
    (('en',), (0, 'en')),
    (('uk-UA',), None),
    ((), None),
])
def test_selects_an_advertised_english_locale(languages, expected):
    assert select([voice(languages=languages)]) == expected


def test_does_not_select_unavailable_or_other_engine_voices():
    assert select([voice(available=False), voice(engine='piper'), voice()]) == (2, 'en-GB')
    assert select([]) is None


def test_evidence_records_exact_selected_and_rendered_voice_locale():
    assert identity(voice(), 'en-GB', SimpleNamespace(voice='sapi5:fixture', language='en-GB'),
                    SimpleNamespace(language='en-GB')) == {
        'engine': 'sapi5', 'voice_id': 'sapi5:fixture', 'voice_name': 'Synthetic voice',
        'language': 'en-GB', 'advertised_languages': ['uk-UA', 'en-GB'],
    }


@pytest.mark.parametrize('changes,language,actual_voice,actual_language,rendered_language', [
    ({'available': False}, 'en-GB', 'sapi5:fixture', 'en-GB', 'en-GB'),
    ({'engine': 'piper'}, 'en-GB', 'sapi5:fixture', 'en-GB', 'en-GB'),
    ({'id': 'piper:fixture'}, 'en-GB', 'piper:fixture', 'en-GB', 'en-GB'),
    ({}, 'en-US', 'sapi5:fixture', 'en-US', 'en-US'),
    ({}, 'uk-UA', 'sapi5:fixture', 'uk-UA', 'uk-UA'),
    ({}, 'en-GB', 'sapi5:other', 'en-GB', 'en-GB'),
    ({}, 'en-GB', 'sapi5:fixture', 'en-US', 'en-GB'),
    ({}, 'en-GB', 'sapi5:fixture', 'en-GB', 'en-US'),
])
def test_never_attests_mismatched_runtime_identity(changes, language, actual_voice, actual_language, rendered_language):
    with pytest.raises(AssertionError, match='does not match'):
        identity(voice(**changes), language, SimpleNamespace(voice=actual_voice, language=actual_language),
                 SimpleNamespace(language=rendered_language))
