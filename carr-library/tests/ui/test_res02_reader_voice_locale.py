"""A user-selected local voice may supply the untouched reading locale."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.engines import Voice
from tests.ui.test_res02_reader_focus import speech_reader


UK = Voice('local-uk:model:speaker:0', 'Ukrainian Piper / lada', ('uk-UA',), 'local-uk')
EN = Voice('sapi5:token', 'English', ('en-GB',), 'sapi5')


def reader():
    view = speech_reader()
    view.language.ChangeValue('en')
    view._language_edited = False
    view.voice_rows = [UK, EN]
    view.voice.selection = -1
    view.voice.SetFocus()
    return view


def choose(view, index):
    view.voice.selection = index
    view._voice_controls(SimpleNamespace(GetEventObject=lambda: view.voice, GetSelection=lambda: index))


def test_first_explicit_piper_choice_allows_reading_and_matches_next_single_locale():
    view = reader()
    with pytest.raises(ValueError, match='explicitly choose'):
        view._settings()
    for index, voice in ((0, UK), (1, EN), (0, UK)):
        choose(view, index)
        settings = view._settings()
        assert (settings.voice, settings.language) == (voice.id, voice.languages[0])
        assert view.focus is view.voice
        assert view.future is view.session is None and not view.playing


@pytest.mark.parametrize('languages,available', [
    (('uk-UA', 'uk'), True), (('en', 'uk'), True), ((), True),
    (('uk-UA',), False), (('bad locale',), True),
])
def test_unsupported_or_ambiguous_choice_keeps_field(languages, available):
    view = reader()
    view.voice_rows = [Voice('fixture:other', 'Other', languages, 'fixture', available=available)]
    choose(view, 0)
    assert view.language.GetValue() == 'en' and view.focus is view.voice


def test_only_current_explicit_choice_can_update_the_locale():
    view = reader()
    view.voice.selection = 0
    view._enable()
    view._voice_controls()
    for source, index in ((view.device, 0), (view.voice, 1)):
        view._voice_controls(SimpleNamespace(GetEventObject=lambda: source, GetSelection=lambda: index))
    assert view.language.GetValue() == 'en'
    choose(view, -1)
    assert view.language.GetValue() == 'en'


def refresh(view):
    view.registry = SimpleNamespace(voices=lambda **kw: (EN, UK))
    view.guard, view.cancelled = lambda: None, Event()
    view.player.native = None
    view.wx = SimpleNamespace(NOT_FOUND=-1)
    view._work = lambda action, done: done(action())
    for control in (view.device, view.voice):
        control.SetItems = Mock()
        control.SetSelection = lambda index, item=control: setattr(item, 'selection', index)
    view.reload()
    assert view.voice.GetSelection() == -1
    assert view.future is view.session is None and not view.playing


@pytest.mark.parametrize('manual', [None, 'uk', 'uk-UA', 'en', ''])
def test_refresh_never_selects_a_voice_or_overwrites_a_manual_language(manual):
    view = reader()
    choose(view, 0)
    if manual is not None:
        view.language.value = manual
        event = SimpleNamespace(Skip=Mock())
        view._on_language_edit(event)
        event.Skip.assert_called_once_with()
    refresh(view)
    assert view.language.GetValue() == ('uk-UA' if manual is None else manual)
    choose(view, 0)  # The refreshed first row is now English.
    assert view.language.GetValue() == ('en-GB' if manual is None else manual)
    if manual == 'uk':
        with pytest.raises(ValueError, match='does not advertise'):
            view._settings()
        choose(view, 1)
        assert view._settings().language == 'uk'


@pytest.mark.parametrize('state', ['future', 'session', 'cleanup_pending', 'close_pending', 'closed'])
def test_late_choice_during_a_worker_or_close_cannot_fill_language(state):
    view = reader()
    view.status.SetFocus()
    setattr(view, state, True)
    choose(view, 0)
    assert view.language.GetValue() == 'en'
    assert view.focus is view.status
