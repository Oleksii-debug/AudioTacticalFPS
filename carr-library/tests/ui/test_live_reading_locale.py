"""Exercise the actual reader controller in both interface languages.

Native wx/NVDA and voice inference have separate acceptance probes.
"""
import re
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from carr_library.audio.engines import Voice
from carr_library.ui import live_reading as ui
from carr_library.ui.live_reading_labels import reader_translator, reading_text


class Control:
    def __init__(self, parent=None, **options):
        self.parent, self.options = parent, options
        self.value, self.name = options.get('value', ''), ''
        self.items, self.selection, self.enabled = options.get('choices', []), -1, True
        self.bindings = {}
    def GetParent(self): return self.parent
    def SetName(self, value): self.name = value
    def GetValue(self): return self.value
    def ChangeValue(self, value): self.value = value
    def GetSelection(self): return self.selection
    def SetSelection(self, *value): self.selection = value[0] if len(value) == 1 else value
    def SetItems(self, value): self.items = list(value)
    def Enable(self, value): self.enabled = value
    def Bind(self, event, handler, *args): self.bindings[event] = handler
    def SetMinSize(self, *args): pass
    def SetScrollRate(self, *args): pass
    def SetSizer(self, *args): pass
    def SetEscapeId(self, value): self.escape = value
    def GetLastPosition(self): return len(self.value)
    def GetRange(self, start, end): return self.value[start:end]
    def Destroy(self): self.destroyed = True
    def IsModal(self): return False
    def SetFocus(self): self.focused = True


@pytest.fixture
def form(monkeypatch, tmp_path):
    created, readers = [], []
    def factory(kind):
        def make(*args, **options):
            value = Control(*args, **options)
            value.kind = kind
            created.append(value)
            return value
        return make
    wx = NS(**{kind: factory(kind) for kind in ('Dialog', 'TextCtrl', 'StaticText', 'ScrolledWindow', 'Choice', 'Button')},
        **{key: 1 for key in ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                            'ALL', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY', 'TAB_TRAVERSAL', 'VSCROLL')},
        ID_CLOSE=9, ID_ANY=-1, NOT_FOUND=-1, EVT_BUTTON=1, EVT_CLOSE=2, EVT_CHOICE=3, EVT_TIMER=4,
        BoxSizer=lambda *a, **k: NS(Add=Mock()), WrapSizer=lambda *a, **k: NS(Add=Mock()),
        FlexGridSizer=lambda *a, **k: NS(Add=Mock(), AddGrowableCol=Mock()),
        Timer=lambda *a: NS(Start=Mock(), Stop=Mock()))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    from carr_library.ui import reader_appearance, operation_progress
    monkeypatch.setattr(reader_appearance, 'ReaderAppearance', lambda *a, **k: NS(notice='', close=Mock()))
    monkeypatch.setattr(operation_progress, 'operation_progress_for', lambda *a: None)
    monkeypatch.setattr(ui, 'WavePlayer', lambda: NS(native=None, close=Mock(), status=Mock()))
    def build(language='uk', parent_depth=0):
        parent = NS(ui_language=language)
        for _ in range(parent_depth): parent = Control(parent)
        source = 'Exact {title} & text 😀. Україна.\r\nNext.'
        reader = ui.LiveReadingDialog(parent, tmp_path, source, title='Book {opaque} & name',
                                      source_loader=lambda *_: None)
        readers.append(reader)
        return reader, list(created), source
    yield build
    for reader in readers:
        reader.executor.shutdown(wait=True, cancel_futures=True)
        reader.player.close()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('parent_depth', [0, 2])
def test_real_form_preserves_source_and_has_unique_mnemonics(form, language, parent_depth):
    view, created, source = form(language, parent_depth)
    assert view.source == source == view.text.GetValue()
    assert 'Book {opaque} & name' in view.dialog.options['title']
    assert view.language.GetValue() == 'en'  # Interface locale never chooses a speech language.
    assert view.voice.GetSelection() == -1 and not view.voice_rows
    assert view.modes[-1] == 'book' and view.mode.GetSelection() == view.modes.index('cursor')
    captions = [c.options['label'] for c in created if c.kind in ('Button', 'StaticText')]
    keys = [m.group(1).lower() for c in captions if (m := re.search('&([A-Za-z])', c))]
    assert len(keys) == len(set(keys)) == 14
    assert set(keys) == set('tvlaiugdfrepsc')
    assert all('&' not in control.name and not re.search(r'\([A-Za-z]\)$', control.name)
               for control in [view.text, view.voice, view.language, *view.controls.values()])
    if language == 'uk':
        assert view.dialog.name == 'Читання джерела вголос'
        assert view.controls['read'].name == 'Читати вголос'
        assert view.mode.items[1] == 'Від курсора'
        assert view.device.items == ['Системний пристрій виведення']
        assert all(re.search('[А-Яа-яІіЇїЄє]', c.name) for c in created if c.name)
        assert 'Оновіть голоси' in view.status.value
    else:
        assert view.dialog.name == 'Live source reading'
        assert view.controls['read'].name == 'Read aloud'
        assert view.mode.items[1] == 'From cursor'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_status_preserves_unrecognized_diagnostic_without_formatting_it(form, language):
    view, _, _ = form(language)
    diagnostic = 'Engine {unknown} said: paused & <source>'
    view._say(diagnostic)
    assert view.status.value == diagnostic
    view._say('Reading resumed.')
    assert view.status.value == ('Читання продовжено.' if language == 'uk' else 'Reading resumed.')
    view.closed = True
    view._say('later')
    assert view.status.value != 'later'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('event', [None, object()])
def test_only_explicit_single_language_voice_choice_updates_language(form, language, event):
    view, _, _ = form(language)
    voice = Voice('piper:opaque', 'Голос {raw} & name', ('uk-UA',), 'piper', controls=('rate', 'volume'))
    view.voice_rows = [voice]
    view.voice.SetSelection(0)
    view._voice_controls(event)
    assert view.language.GetValue() == ('uk-UA' if event is not None else 'en')
    assert not view.pitch.enabled and view.pitch.GetValue() == '0'
    assert view.volume.enabled and view.volume.GetValue() == '0.8'
    assert view.voice_rows[0] is voice
    if event is not None:
        assert 'uk-UA' in view.status.value
        settings = view._settings()
        assert settings.voice == voice.id and settings.language == 'uk-UA'


@pytest.mark.parametrize('current,advertised,expected', [
    ('en-GB', ('en-US',), 'en-GB'),
    ('uk', ('en-US', 'en-GB'), 'uk'),
    ('uk', ('uk-UA', 'en-US'), 'uk'),
])
def test_choice_preserves_compatible_locale_and_does_not_guess_multilingual_voice(form, current, advertised, expected):
    view, _, _ = form('uk')
    view.voice_rows = [Voice('fixture:one', 'Same {name}', advertised, 'fixture')]
    view.voice.SetSelection(0)
    view.language.ChangeValue(current)
    view._voice_controls(object())
    assert view.language.GetValue() == expected
    if current == 'uk' and advertised == ('en-US', 'en-GB'):
        assert 'en-US, en-GB' in view.status.value
        with pytest.raises(ValueError, match='does not advertise'):
            view._settings()


@pytest.mark.parametrize('busy', ['session', 'future'])
def test_voice_event_cannot_change_active_reading_language(form, busy):
    view, _, _ = form('uk')
    view.voice_rows = [Voice('fixture:one', 'One', ('uk',), 'fixture')]
    view.voice.SetSelection(0)
    setattr(view, busy, object())
    view._voice_controls(object())
    assert view.language.GetValue() == 'en'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_where_preserves_measured_coordinates_and_translates_only_state(form, language):
    view, _, _ = form(language)
    view.ordinal, view.total = 3, 10
    view.player.status.return_value = NS(state='paused', position_seconds=1.25, duration_seconds=5.0,
                                         position_accuracy='driver_reported')
    view.where()
    assert '3' in view.status.value and '10' in view.status.value
    assert '1.25' in view.status.value and '5.00' in view.status.value
    assert ('призупинено' if language == 'uk' else 'paused') in view.status.value
    assert ('за даними драйвера' if language == 'uk' else 'driver_reported') in view.status.value


def test_nested_ui_locale_does_not_format_opaque_values_twice():
    owner = NS(_translate=reader_translator(NS(ui_language='uk')))
    result = reading_text(owner, 'Read aloud — {title}', title='a {missing} & file')
    assert result == 'Читання вголос — a {missing} & file'


def test_saved_voice_locale_and_routes_restore_in_uk_without_translating_opaque_values_or_starting(form):
    from carr_library.reader.voice_preferences import VoicePreferences, save_preferences
    first, _, _ = form('uk')
    voice = Voice('sapi5:{exact}&token', 'English {name} & local', ('en-US',), 'sapi5')
    route = Voice('piper:{uk}&token', 'Український {literal}', ('uk-UA',), 'piper')
    choices = VoicePreferences(voice.id, 'en-GB', ((route.id, 'uk-UA'),))
    save_preferences(first.root, choices, expected_token=None)
    raw = (first.root / 'state/ui/live-reading.json').read_bytes()
    view, _, original = form('uk', parent_depth=2)
    assert view.voice.GetSelection() == -1 and view.language.GetValue() == 'en'
    discoveries = []
    def voices(**options):
        discoveries.append(options)
        assert not options['cancelled']()
        return (voice, route)
    view.registry = NS(voices=voices, notices=(), engines={})
    view._work = lambda action, done: done(action())
    view.reload()
    assert discoveries[0]['refresh'] is True
    assert view.voice.GetSelection() == 0 and view.language.GetValue() == 'en-GB'
    assert view.language_voices == ((route.id, 'uk-UA'),)
    assert view.voice.items == [voice.name + ' — en-US — ' + voice.id,
                                route.name + ' — uk-UA — ' + route.id]
    assert 'перевірено та відновлено' in view.status.value
    assert 'Читання не розпочато' in view.status.value
    assert view.session is None and view.future is None
    assert view.text.GetValue() == original
    assert (view.root / 'state/ui/live-reading.json').read_bytes() == raw


def test_invalid_retained_settings_are_visible_in_uk_and_remain_untouched(form):
    first, _, _ = form('uk')
    path = first.root / 'state/ui/live-reading.json'
    path.parent.mkdir(parents=True)
    raw = b'{"schema":1,"schema":1,"preferences":{}}'
    path.write_bytes(raw)
    view, _, _ = form('uk')
    assert view.voice_preference_snapshot is None
    assert 'Не вдалося завантажити збережені параметри читання' in view.status.value
    assert 'повторюване поле' in view.status.value
    assert view.voice.GetSelection() == -1 and view.session is None
    view._say('Reading resumed.')
    assert view.status.value.startswith('Читання продовжено.')
    assert 'збережені параметри не буде перезаписано' in view.status.value
    assert path.read_bytes() == raw


def test_uk_saved_choice_warning_preserves_newer_window_and_exact_current_language(form):
    from carr_library.reader.live_speech import SpeechSettings
    from carr_library.reader.voice_preferences import VoicePreferences, load_preferences, save_preferences
    view, _, _ = form('uk')
    voice = Voice('sapi5:english', 'English', ('en-US',), 'sapi5')
    other = VoicePreferences('piper:ukrainian', 'uk-UA')
    save_preferences(view.root, other, expected_token=None)
    view.voice_rows = [voice]
    view._remember_voice_choice(SpeechSettings(voice.id, 'en-GB'))
    view._say('Preparing the next bounded utterance with the selected local voice…')
    assert 'Підготовка наступного уривка' in view.status.value
    assert 'Параметри читання не збережено' in view.status.value
    assert 'Інше вікно змінило збережені параметри читання' in view.status.value
    assert load_preferences(view.root).preferences == other
    assert view.session is None
