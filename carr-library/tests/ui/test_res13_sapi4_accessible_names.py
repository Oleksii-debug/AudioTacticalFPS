"""Bilingual source contracts for SAPI 4 native control projection."""
import re
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import sapi4_setup as ui
from tests.ui.test_res13_engine_locale import Widget, make_native


def native(monkeypatch, language, *, fail_name=False):
    frame, store, created = make_native(monkeypatch, language, fail_name=fail_name)
    wx = sys.modules['wx']
    def checkbox(*args, **kwargs):
        widget = Widget(*args, **kwargs)
        created.setdefault('CheckBox', []).append(widget)
        return widget
    wx.CheckBox = checkbox
    wx.EVT_CHECKBOX = 4
    session = SimpleNamespace(current=lambda: True, busy=False, closed=False,
                              close_requested=False)
    monkeypatch.setattr(ui, 'TranscriptionSession', lambda *args, **kwargs: session)
    return frame, store, created


@pytest.mark.parametrize('language,title,folder,license_name,consent', [
    ('en', 'Review installed SAPI 4', 'Choose voice folder', 'Choose and read license',
     'I reviewed these terms and have permission for direct application synthesis and WAV export.'),
    ('uk', 'Перевірка встановленого SAPI 4', 'Вибрати папку голосу', 'Вибрати й прочитати ліцензію',
     'Я прочитав ці умови й маю дозвіл на прямий синтез у застосунку та експорт WAV.'),
    ('invalid', 'Review installed SAPI 4', 'Choose voice folder', 'Choose and read license',
     'I reviewed these terms and have permission for direct application synthesis and WAV export.'),
])
def test_sapi4_explicit_names_preserve_native_captions(monkeypatch, language, title, folder, license_name, consent):
    frame, store, created = native(monkeypatch, language)
    view = ui.SAPI4SetupDialog(frame, store=store)
    assert view.dialog.options['title'] == view.dialog.name == title
    assert view.buttons['folder'].name == folder
    assert view.buttons['license'].name == license_name
    assert view.buttons['folder'].options['label'] == folder + '...'
    assert view.buttons['license'].options['label'] == license_name + '...'
    assert view.accept.name == view.accept.options['label'] == consent
    assert view.dialog.escape == view.buttons['close'].options['id'] == 42
    keys = [re.search(r'&([A-Za-z0-9])', w.options['label']).group(1).lower()
            for w in created['StaticText'] + created['Button']
            if re.search(r'&([A-Za-z0-9])', w.options['label'])]
    assert len(keys) == len(set(keys)) == 6 and set(keys) == set('fndvsc')
    assert all(w.name and '&' not in w.name and '...' not in w.name
               for w in created['Button'])
    assert frame.ui_language == language


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_sapi4_reopen_reprojects_locale_without_changing_original(monkeypatch, language):
    frame, store, _ = native(monkeypatch, language)
    original = ui.SAPI4SetupDialog(frame, store=store)
    frame.ui_language = 'en' if language == 'uk' else 'uk'
    reopened = ui.SAPI4SetupDialog(frame, store=store)
    assert original.dialog.name != reopened.dialog.name
    assert original.accept.name != reopened.accept.name
    assert original.dialog.options['title'] == original.dialog.name
    assert reopened.dialog.options['title'] == reopened.dialog.name


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_sapi4_name_failure_destroys_owned_window(monkeypatch, language):
    frame, store, created = native(monkeypatch, language, fail_name=True)
    with pytest.raises(RuntimeError, match='synthetic SetName'):
        ui.SAPI4SetupDialog(frame, store=store)
    assert created['Dialog'][0].destroyed == 1
    assert not created.get('CheckBox')
