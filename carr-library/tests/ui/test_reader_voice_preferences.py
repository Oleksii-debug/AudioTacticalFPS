"""Actual reader preference writes and refreshed inventory admission without wx."""
from threading import Event
from types import SimpleNamespace

from carr_library.audio.engines import Voice
from carr_library.reader.voice_preferences import VoicePreferences, load_preferences, save_preferences
from carr_library.reader.live_speech import SpeechSelection, SpeechSettings
from carr_library.ui.live_reading import LiveReadingDialog


class Field:
    def __init__(self, value=''):
        self.value, self.enabled = value, True
    def GetValue(self):
        return self.value
    def ChangeValue(self, value):
        self.value = value
    def Enable(self, value):
        self.enabled = value


class Choice:
    def __init__(self, selection=-1):
        self.selection, self.items = selection, []
    def GetSelection(self):
        return self.selection
    def SetSelection(self, value):
        self.selection = value
    def SetItems(self, value):
        self.items, self.selection = value, -1


def inventory():
    return [Voice('sapi5:english', 'English', ('en-US',), 'sapi5', controls=('rate', 'volume')),
            Voice('piper:ukrainian', 'Ukrainian', ('uk-UA',), 'piper')]


def window(root, rows=None):
    rows = inventory() if rows is None else rows
    value = LiveReadingDialog.__new__(LiveReadingDialog)
    value.root, value.source, value.location = root, 'A complete exact source.', None
    value.source_loader, value.ordinal, value.total = None, 1, 1
    value.closed = value.close_pending = value.cleanup_pending = False
    value.future = value.session = None
    value.guard = lambda: None
    value.cancelled = Event()
    value.voice_rows, value.language_voices = [], ()
    value.voice, value.language = Choice(), Field('en')
    value.rate, value.pitch, value.volume = Field('0'), Field('0'), Field('0.8')
    value.device, value.player = Choice(), SimpleNamespace(native=None)
    value.wx = SimpleNamespace(NOT_FOUND=-1)
    value.voice_preference_snapshot = load_preferences(root)
    value.voice_preference_notice = ''
    messages = []
    value._say = messages.append
    discoveries = []
    def voices(**kwargs):
        discoveries.append(kwargs)
        kwargs['cancelled']()
        return rows
    value.registry = SimpleNamespace(voices=voices, notices=(), engines={})
    value._work = lambda action, done: done(action())
    value._prepare = lambda play: None
    value._playback_settings = lambda: (None, None)
    return value, messages, discoveries


def test_refresh_retains_the_current_explicit_voice_and_requested_locale(tmp_path):
    value, messages, discoveries = window(tmp_path)
    value.voice_rows, value.voice.selection = inventory(), 1
    value.language.value = 'uk-UA'
    value.language_voices = (('sapi5:english', 'en-GB'),)
    value.reload()
    assert discoveries and discoveries[0]['refresh'] is True
    assert value.voice.GetSelection() == 1
    assert value.language.GetValue() == 'uk-UA'
    assert value.language_voices == (('sapi5:english', 'en-GB'),)
    assert value.session is None and value.future is None
    assert 'Reading has not started' in messages[-1]


def test_explicit_prepare_remembers_choices_for_a_new_window_without_starting_it(tmp_path):
    value, _, _ = window(tmp_path)
    value.voice_rows, value.voice.selection = inventory(), 1
    value.language.value = 'uk-UA'
    value.language_voices = (('sapi5:english', 'en-US'),)
    value._new_session(SpeechSettings('piper:ukrainian', 'uk-UA'),
                       SpeechSelection(0, len(value.source)), play=False)
    try:
        assert value.session.settings.language == 'uk-UA'
        assert load_preferences(tmp_path).preferences == VoicePreferences(
            'piper:ukrainian', 'uk-UA', (('sapi5:english', 'en-US'),))
    finally:
        value.session.close()
    reopened, messages, _ = window(tmp_path)
    assert reopened.voice.GetSelection() == -1 and reopened.language_voices == ()
    reopened.reload()
    assert reopened.voice.GetSelection() == 1 and reopened.language.GetValue() == 'uk-UA'
    assert reopened.language_voices == (('sapi5:english', 'en-US'),)
    assert reopened.session is None and 'Reading has not started' in messages[-1]


def test_missing_saved_route_does_not_restore_only_part_of_the_old_configuration(tmp_path):
    choices = VoicePreferences('sapi5:english', 'en-US', (('piper:ukrainian', 'uk'),))
    save_preferences(tmp_path, choices, expected_token=None)
    value, messages, _ = window(tmp_path, [inventory()[0]])
    value.reload()
    assert value.voice.GetSelection() == -1 and value.language_voices == ()
    assert value.session is None and 'no substitute was used' in messages[-1]
    assert load_preferences(tmp_path).preferences == choices


def test_user_selecting_a_different_voice_gets_a_supported_language_without_changing_exact_compatible_locale(tmp_path):
    value, _, _ = window(tmp_path)
    value.voice_rows, value.voice.selection = inventory(), 1
    value._voice_controls(event=object())
    assert value.language.GetValue() == 'uk-UA'
    value.language.value = 'uk'
    value._voice_controls(event=object())
    assert value.language.GetValue() == 'uk'
    value.voice.selection = 0
    value._voice_controls(event=object())
    assert value.language.GetValue() == 'en-US'
    assert not value.pitch.enabled and value.pitch.value == '0'


def test_stale_window_can_read_current_choice_without_overwriting_a_newer_preference(tmp_path):
    value, _, _ = window(tmp_path)
    other = VoicePreferences('piper:ukrainian', 'uk')
    save_preferences(tmp_path, other, expected_token=None)
    value.voice_rows = inventory()
    value._remember_voice_choice(SpeechSettings('sapi5:english', 'en'))
    assert load_preferences(tmp_path).preferences == other
    assert 'Another window' in value.voice_preference_notice
    assert value.session is None
