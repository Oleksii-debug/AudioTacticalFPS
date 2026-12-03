"""Persist explicit reader choices in the existing desktop preference file."""
from dataclasses import asdict
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from carr_library import preferences
from carr_library.audio.engines import Voice
from carr_library.audio.playback_processing import PlaybackControls
from carr_library.reader.live_speech import SpeechSettings
from carr_library.ui.live_reading import LiveReadingDialog
from tests.ui.test_live_reading_locale import form


SPEECH = SpeechSettings('fixture:uk', 'uk-UA', rate=2, volume=.6)
PLAYBACK = PlaybackControls(speed=1.5, pitch_semitones=-1, volume=.7, pan=.25)
UK = Voice('fixture:uk', 'Ukrainian', ('uk-UA',), 'fixture')
EN = Voice('fixture:en', 'English', ('en-US',), 'fixture')


def saved():
    return {'speech': asdict(SPEECH), 'playback': asdict(PLAYBACK)}


def test_roundtrip_keeps_other_desktop_preferences(tmp_path):
    path = tmp_path / 'settings.json'
    original = {'version': 2, 'active_data_dir': str(tmp_path / 'library'),
                'ui_language': 'uk', 'audio_runtime': str(tmp_path / 'audio')}
    path.write_text(json.dumps(original), encoding='utf-8')
    preferences.remember_live_reader(SPEECH, PLAYBACK, settings=path)
    assert preferences.selected_live_reader(settings=path) == saved()
    value = json.loads(path.read_text(encoding='utf-8'))
    assert {key: value[key] for key in original} == original
    preferences.remember_interface_language('en', settings=path)
    assert preferences.selected_live_reader(settings=path) == saved()
    assert json.loads(path.read_text(encoding='utf-8'))['audio_runtime'] == original['audio_runtime']


@pytest.mark.parametrize('version', [1, 2])
def test_existing_versions_read_without_creating_a_voice_choice(tmp_path, version):
    path = tmp_path / 'settings.json'
    value = {'version': version, 'active_data_dir': str(tmp_path / 'library')}
    if version == 2:
        value.update(ui_language='uk', audio_runtime=None)
    raw = json.dumps(value).encode('utf-8')
    path.write_bytes(raw)
    assert preferences.selected_live_reader(settings=path) is None
    assert path.read_bytes() == raw
    preferences.remember_live_reader(SPEECH, PLAYBACK, settings=path)
    assert preferences.selected_live_reader(settings=path) == saved()
    assert preferences.selected_directory(settings=path) == tmp_path / 'library'


@pytest.mark.parametrize('raw', [
    b'not JSON',
    b'{"version":3,"active_data_dir":null}',
    b'{"version":2,"active_data_dir":null,"ui_language":"en","audio_runtime":null,"unknown":true}',
])
def test_corrupt_future_unknown_settings_are_retained_byte_for_byte(tmp_path, raw):
    path = tmp_path / 'settings.json'
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        preferences.remember_live_reader(SPEECH, PLAYBACK, settings=path)
    assert path.read_bytes() == raw


@pytest.mark.parametrize('section,key,value', [
    ('speech', 'rate', 11), ('speech', 'language', 'uk bad'),
    ('speech', 'voice', 'not-an-id'), ('speech', 'volume', float('nan')),
    ('playback', 'speed', 0), ('playback', 'pan', 2),
    ('playback', 'pitch_semitones', 13),
])
def test_saved_controls_use_existing_typed_bounds(tmp_path, section, key, value):
    path = tmp_path / 'settings.json'
    choices = saved()
    choices[section][key] = value
    content = {'version': 2, 'active_data_dir': None, 'ui_language': 'en',
               'audio_runtime': None, 'live_reader': choices}
    raw = json.dumps(content).encode('utf-8')
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        preferences.selected_live_reader(settings=path)
    assert path.read_bytes() == raw


@pytest.fixture
def immediate_registry(monkeypatch):
    state = {'voices': [UK, EN]}
    registry = NS(engines={'fixture': object()}, notices=[],
                  voices=lambda **kwargs: tuple(state['voices']))
    from carr_library import runtime_settings
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry', lambda *a, **k: registry)

    def work(window, action, done):
        done(action())
        window._enable()
        return True
    monkeypatch.setattr(LiveReadingDialog, '_work', work)
    return state


def test_reopen_restores_exact_voice_language_and_both_tempos_without_speech(
        form, immediate_registry, monkeypatch):
    preferences.remember_live_reader(SPEECH, PLAYBACK)
    original = preferences.preference_file().read_bytes()
    monkeypatch.setattr(LiveReadingDialog, 'read', lambda *a, **k: pytest.fail('restore started reading'))
    monkeypatch.setattr(LiveReadingDialog, '_prepare', lambda *a, **k: pytest.fail('restore synthesized'))
    window, _, _ = form('en')
    assert window.voice_rows[window.voice.GetSelection()].id == SPEECH.voice
    assert window._settings() == SPEECH
    assert window._playback_settings()[0] == PLAYBACK
    assert window.session is None and not window.playing and not window._choice_dirty
    assert 'restored' in window.status.GetValue() and 'has not started' in window.status.GetValue()
    assert preferences.preference_file().read_bytes() == original


def test_missing_saved_voice_never_selects_another_or_rewrites_preference(form, immediate_registry):
    preferences.remember_live_reader(SPEECH, PLAYBACK)
    original = preferences.preference_file().read_bytes()
    immediate_registry['voices'] = [EN]
    window, _, _ = form('en')
    assert window.voice.GetSelection() == window.wx.NOT_FOUND
    assert window.language.GetValue() == 'en'
    assert window.session is None and not window.playing
    assert 'unavailable in this library' in window.status.GetValue()
    assert preferences.preference_file().read_bytes() == original


def test_refresh_preserves_explicit_unsaved_choice_and_controls_after_reordering(form, immediate_registry):
    window, _, _ = form('en')
    window.reload()
    window.voice.SetSelection(0)
    window._voice_controls(object())
    window.rate.ChangeValue('5')
    window.playback_speed.ChangeValue('1.75')
    window._choices_changed()
    immediate_registry['voices'] = [EN, UK]
    window.reload()
    assert window.voice.GetSelection() == 1
    assert window.voice_rows[1].id == UK.id
    assert window.language.GetValue() == 'uk-UA'
    assert window.rate.GetValue() == '5'
    assert window.playback_speed.GetValue() == '1.75'
    assert window._choice_dirty
    assert not preferences.preference_file().exists()


def test_explicit_close_remembers_valid_choices(form, immediate_registry):
    window, _, _ = form('en')
    window.reload()
    window.voice.SetSelection(0)
    window._voice_controls(object())
    window.rate.ChangeValue('3')
    window.playback_speed.ChangeValue('1.25')
    window._choices_changed()
    window.stop = Mock()
    window.close()
    value = preferences.selected_live_reader()
    assert value['speech']['voice'] == UK.id and value['speech']['language'] == 'uk-UA'
    assert value['speech']['rate'] == 3 and value['playback']['speed'] == 1.25
    assert not window._choice_dirty
    window.stop.assert_called_once()


def test_passive_refresh_does_not_save_unselected_defaults(form, immediate_registry):
    window, _, _ = form('en')
    window.reload()
    assert window.voice.GetSelection() == window.wx.NOT_FOUND
    assert window._remember_choices() is True
    assert not preferences.preference_file().exists()


def test_save_failure_retains_original_preferences_and_current_valid_selection(
        form, immediate_registry, monkeypatch):
    preferences.remember_live_reader(SPEECH, PLAYBACK)
    original = preferences.preference_file().read_bytes()
    window, _, _ = form('en')
    window.rate.ChangeValue('4')
    window._choices_changed()
    def fail(*args, **kwargs):
        raise OSError('synthetic unavailable settings disk')
    monkeypatch.setattr(preferences, 'remember_live_reader', fail)
    assert window._remember_choices() is False
    assert window.voice_rows[window.voice.GetSelection()].id == UK.id
    assert window._settings().rate == 4 and window._choice_dirty
    assert 'could not be saved' in window.status.GetValue()
    window._say('Preparing selected voice.')
    assert 'could not be saved' in window.status.GetValue()
    assert preferences.preference_file().read_bytes() == original


def test_changed_voice_capabilities_do_not_silently_change_saved_settings(form, immediate_registry):
    preferences.remember_live_reader(SPEECH, PLAYBACK)
    immediate_registry['voices'] = [Voice(UK.id, UK.name, ('en-US',), UK.engine)]
    window, _, _ = form('en')
    assert window.voice.GetSelection() == window.wx.NOT_FOUND
    assert 'no longer supported' in window.status.GetValue()
    assert preferences.selected_live_reader() == saved()


def test_invalid_edited_controls_leave_last_valid_choice_retained(form, immediate_registry):
    preferences.remember_live_reader(SPEECH, PLAYBACK)
    original = preferences.preference_file().read_bytes()
    window, _, _ = form('en')
    window.playback_speed.ChangeValue('99')
    window._choices_changed()
    assert window._remember_choices() is False
    assert preferences.preference_file().read_bytes() == original


def test_refresh_discovers_profiles_registered_after_reader_opened(form, immediate_registry, monkeypatch):
    from carr_library import runtime_settings
    old = NS(engines={'fixture': object()}, notices=[], voices=lambda **kwargs: (EN,))
    current = NS(engines={'fixture': object()}, notices=[], voices=lambda **kwargs: (EN, UK))
    factory = Mock(side_effect=[old, current])
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry', factory)
    window, _, _ = form('en')
    window.reload()
    assert [voice.id for voice in window.voice_rows] == [EN.id]
    window.reload()
    assert [voice.id for voice in window.voice_rows] == [EN.id, UK.id]
    assert factory.call_count == 2
    assert window.voice.GetSelection() == window.wx.NOT_FOUND
