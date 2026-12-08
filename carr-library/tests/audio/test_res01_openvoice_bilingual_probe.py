"""The bilingual probe must not silently choose another carrier."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    'res01_openvoice_bilingual', Path(__file__).resolve().parents[2] / 'scripts/res01_openvoice_bilingual.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def voice(identity='local-x:voice', engine='local-x', available=True, languages=('en-US',)):
    return SimpleNamespace(id=identity, engine=engine, available=available, languages=languages)


@pytest.mark.parametrize('lang,code', [('en', 'en-US'), ('uk', 'uk-UA'), ('uk', 'UK_ua'), ('en', 'en')])
def test_exact_carrier(lang, code):
    row = voice(languages=(code,))
    assert probe.choose_carrier([voice(identity='local-y:voice', engine='local-y'), row], 'x', lang) == row.id


@pytest.mark.parametrize('rows', [
    [], [voice(available=False)], [voice(engine='system')], [voice(identity='system:voice')],
    [voice(languages=('uk',))], [voice(), voice(identity='local-x:other')],
])
def test_refuses_absent_ambiguous_or_unreviewed_carriers(rows):
    with pytest.raises(ValueError, match='single-voice Piper pack'):
        probe.choose_carrier(rows, 'x', 'en')
