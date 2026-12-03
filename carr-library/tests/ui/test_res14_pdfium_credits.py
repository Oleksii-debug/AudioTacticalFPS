"""Source tests for offline credits; no native wx or NVDA claims."""
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

UI = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
MODULE = runpy.run_path(str(UI / 'pdfium_credits.py'))


@pytest.mark.parametrize('language,title', [
    ('en', 'PDF renderer credits'),
    ('uk', 'Авторство компонентів PDF'),
    ('unknown', 'PDF renderer credits'),
    (None, 'PDF renderer credits'),
])
def test_credits_are_readable_offline_and_do_not_claim_clearance(language, title):
    actual_title, text = MODULE['pdfium_credits'](language)
    assert actual_title == title
    assert text.count('This software is based in part on the work of the FreeType Team.') == 1
    assert text.count('This software is based in part on the work of the Independent JPEG Group.') == 1
    assert 'pypdfium2' in text
    assert ('не є підтвердженням' if language == 'uk' else 'do not establish redistribution clearance') in text


@pytest.mark.parametrize('language', ['en', 'uk', None])
def test_current_interface_language_is_used_at_each_open(language):
    frame = SimpleNamespace() if language is None else SimpleNamespace(ui_language=language)
    calls = []
    MODULE['show_pdfium_credits'](frame, lambda *args: calls.append(args))
    assert calls == [(frame, *MODULE['pdfium_credits'](language or 'en'))]
    frame.ui_language = 'uk' if language != 'uk' else 'en'
    MODULE['show_pdfium_credits'](frame, lambda *args: calls.append(args))
    assert calls[-1] == (frame, *MODULE['pdfium_credits'](frame.ui_language))
