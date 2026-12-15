"""Source-level UI contract tests; the fake wx controls do not establish native accessibility."""
import re
from types import SimpleNamespace

import pytest

from carr_library.ui import media_overlay_dialog as module
from carr_library.ui.publication_labels import publication_text, publication_accessible_name, publication_state


class Control:
    def __init__(self, *args, **kwargs):
        self.label = kwargs.get('label', '')
        self.value = kwargs.get('value', '')
        self.choices = kwargs.get('choices', [])
        self.style = kwargs.get('style', 0)
        self.name = ''
        self.bindings = []
    def SetName(self, value):
        self.name = value
    def ChangeValue(self, value):
        self.value = value
    def Bind(self, event, action):
        self.bindings.append((event, action))
    def SetEscapeId(self, value):
        self.escape = value
    def __getattr__(self, name):
        if name in ('SetScrollRate', 'SetMinSize', 'AddGrowableCol', 'Add', 'SetSelection', 'SetSizer'):
            return lambda *args: None
        raise AttributeError(name)


def make_window(language):
    value = object.__new__(module.MediaOverlayDialog)
    value.frame = SimpleNamespace(ui_language=language)
    value.closed = value.close_pending = value.stop_pending = value.settling = False
    value.future = value.session = None
    value.warning = ''
    value.root = 'synthetic'
    value.status = Control(value='Prior status')
    value.dialog = Control()
    value.wx = SimpleNamespace(**{key: Control for key in ('BoxSizer', 'ScrolledWindow', 'FlexGridSizer',
        'StaticText', 'TextCtrl', 'Choice', 'WrapSizer', 'Button')},
        VERTICAL=1, HORIZONTAL=2, TAB_TRAVERSAL=4, VSCROLL=8, ALL=16, EXPAND=32,
        TE_MULTILINE=64, TE_READONLY=128, ID_CLOSE=42, ID_ANY=-1,
        EVT_BUTTON=1, EVT_CLOSE=2, EVT_CHOICE=3)
    for key in ('choose', 'load', 'play', 'pause', 'stop', 'seek', 'close', 'select_chapter', 'select_interval'):
        setattr(value, key, lambda event=None: None)
    value._display = lambda: None
    value._navigate = lambda index: pytest.fail('A boundary or inactive navigation must not move.')
    value._error = lambda error: pytest.fail(str(error))
    value.guard = lambda: None
    value._finish_close = lambda: setattr(value, 'closed', True)
    value.player = SimpleNamespace(close=lambda: None,
        status=lambda: SimpleNamespace(state='paused', position_accuracy='driver_reported'))
    def work(action, done, *, control=False, failed=None):
        assert control
        done(action())
    value._work = work
    return value


def attach_session(value, index):
    value.session = SimpleNamespace(index=index, position=.5,
        document=SimpleNamespace(title='Назва {draft} & edition 😀', duration=1., intervals=(1, 2),
            chapters=({'first_interval': 0}, {'first_interval': 1})),
        source_time_accuracy='estimated_after_time_stretch', stop=lambda: None,
        remember=lambda *args, **kwargs: None, close=lambda: None)


@pytest.mark.parametrize('language,expected', [('en', 'Selected synchronized publication'), ('uk', 'Вибране синхронізоване видання')])
def test_control_names_and_numeric_defaults(language, expected):
    value = make_window(language)
    value._build()
    assert value.path.name == expected
    assert value.status.style & value.wx.TE_READONLY
    assert value.text.style & value.wx.TE_READONLY
    assert value.mapping.style & value.wx.TE_READONLY
    assert [value.max_mib.value, value.minutes.value, value.playback_speed.value, value.playback_pitch.value,
            value.playback_volume.value, value.playback_pan.value] == ['2048', '60', '1', '0', '1', '0']
    assert value.device.choices == [publication_text(language, 'System default output')]
    assert value.dialog.escape == value.wx.ID_CLOSE
    assert len(value.controls) == 13


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_unique_alt_keys_and_mnemonic_free_accessible_names(language):
    value = make_window(language)
    value._build()
    keys = [re.search(r'&([A-Za-z])', control.label).group(1).upper()
            for control in value.controls.values() if '&' in control.label]
    assert sorted(keys) == sorted('CRPASGWL')
    assert len(keys) == len(set(keys))
    for control in value.controls.values():
        assert control.name == publication_accessible_name(control.label)
        assert '&' not in control.name
        assert not re.search(r'\([A-Za-z]\)$', control.name)
        assert len(control.bindings) == 1


@pytest.mark.parametrize('message', ['Capturing and verifying the selected publication...',
    'Publication prepared. Choose a measured interval and press Play.',
    'No synchronized publication is loaded.', 'Verifying audio and preparing the selected playback controls...',
    'Stopping audio and waiting for preparation to release its files...'])
def test_programmatic_progress_messages_are_localized(message):
    value = make_window('uk')
    value._say(message)
    assert value.status.value == publication_text('uk', message) != message


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_unknown_diagnostic_and_title_are_not_rewritten(language):
    value = make_window(language)
    diagnostic = 'Unknown {detail} — Шлях & edition 😀'
    value._say(diagnostic)
    assert value.status.value == diagnostic
    value.closed = True
    value._say('No synchronized publication is loaded.')
    assert value.status.value == diagnostic


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('method,index,direction,english', [
    ('move_interval', 0, -1, 'Already at the first measured interval.'),
    ('move_interval', 1, 1, 'Already at the last measured interval.'),
    ('move_chapter', 0, -1, 'Already at the first chapter.'),
    ('move_chapter', 1, 1, 'Already at the last chapter.'),
])
def test_boundary_reports_without_navigation(language, method, index, direction, english):
    value = make_window(language)
    attach_session(value, index)
    getattr(value, method)(direction)
    assert value.status.value == publication_text(language, english)
    assert value.session.index == index


@pytest.mark.parametrize('flag', ['closed', 'future', 'close_pending', 'stop_pending'])
@pytest.mark.parametrize('method', ['move_interval', 'move_chapter'])
def test_busy_navigation_does_not_replace_progress(flag, method):
    value = make_window('uk')
    attach_session(value, 0)
    setattr(value, flag, True)
    getattr(value, method)(1)
    assert value.status.value == 'Prior status'


@pytest.mark.parametrize('method', ['move_interval', 'move_chapter'])
def test_valid_navigation_retains_the_existing_action(method):
    value = make_window('uk')
    attach_session(value, 0)
    calls = []
    value._navigate = calls.append
    getattr(value, method)(1)
    assert calls == [1]


@pytest.mark.parametrize('language,expected', [('en', 'Chapter 1, measured interval 1 of 2'), ('uk', 'Глава 1, виміряний інтервал 1 з 2')])
def test_where_preserves_title_position_and_accuracy(language, expected):
    value = make_window(language)
    attach_session(value, 0)
    value.where()
    message = value.status.value
    assert message.startswith('Назва {draft} & edition 😀. ' + expected)
    assert '0.500' in message and '1.000' in message
    for token in ('paused', 'driver_reported', 'estimated_after_time_stretch'):
        assert publication_state(language, token) in message
    assert ('Word timing is unavailable.' if language == 'en' else 'Час окремих слів недоступний.') in message


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancel_initial_preparation_does_not_claim_position_saved(language):
    value = make_window(language)
    value.stop_pending = True
    value._settle()
    expected = 'Stopped. No synchronized publication is loaded; no reading position was saved.'
    assert value.status.value == publication_text(language, expected)
    assert not value.stop_pending and not value.settling


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('failure', [False, True])
def test_position_result_is_reported_only_after_save_attempt(language, failure, monkeypatch):
    value = make_window(language)
    attach_session(value, 0)
    calls = []
    monkeypatch.setattr(module, 'PublicationPositions', lambda root: root, raising=False)
    def remember(*args, **kwargs):
        calls.append('remember')
        if failure:
            raise OSError('synthetic {disk} & full')
    value.session.remember = remember
    value.stop_pending = True
    value._settle()
    assert calls == ['remember']
    if failure:
        expected = publication_text(language, 'The reading position could not be saved: {error}',
                                    error='synthetic {disk} & full')
    else:
        expected = publication_text(language, 'Stopped. The position is saved for these exact publication bytes.')
    assert value.status.value == expected


def test_accessible_name_keeps_literal_ampersand():
    assert publication_accessible_name('Rock && Roll (&R)') == 'Rock & Roll'
    assert publication_accessible_name('P&ause') == 'Pause'
    assert publication_accessible_name('Книга (2026)') == 'Книга (2026)'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('field,caption', [
    ('text', 'Read-only measured publication text'),
    ('mapping', 'Recorded source mapping; quotation approval is separate'),
    ('status', 'Publication reading status'),
])
def test_readonly_publication_fields_have_native_preceding_labels(language, field, caption):
    value = make_window(language)
    created = []
    def factory(kind):
        def create(*args, **kwargs):
            control = Control(*args, **kwargs)
            control.parent = args[0]
            created.append((kind, control))
            return control
        return create
    value.wx.StaticText = factory('label')
    value.wx.TextCtrl = factory('edit')
    value._build()
    target = getattr(value, field)
    index = created.index(('edit', target))
    assert index > 0
    kind, preceding = created[index - 1]
    assert kind == 'label' and preceding.parent is target.parent
    assert preceding.label == target.name == publication_text(language, caption)
    assert target.style & value.wx.TE_READONLY

@pytest.mark.parametrize('language,value,expected', [
    ('uk', '0,25', .25), ('uk', '-1,5', -1.5),
    ('uk', ' 0,75 ', .75), ('uk', '1.25', 1.25),
    ('en', '0.25', .25), ('en', '-1.5', -1.5),
    ('uk', '1,5e1', 15.), ('en', '1.5e1', 15.),
])
def test_publication_decimal_entry(language, value, expected):
    window = make_window(language)
    assert window._number(value) == expected


@pytest.mark.parametrize('language,value', [
    ('en', '0,25'), ('uk', '1,2,3'), ('uk', '1,234.5'),
    ('uk', '1.234,5'), ('uk', ''), ('en', 'abc'),
])
def test_publication_rejects_malformed_decimal_entry(language, value):
    with pytest.raises(ValueError):
        make_window(language)._number(value)


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_publication_mapping_preserves_literal_provenance(language):
    from carr_library.ui.publication_labels import publication_mapping, publication_interval_caption
    row = {'kind': 'future_kind', 'source_ref': 'A & Б {source}', 'source_start': 0,
           'source_end': 42, 'start': .125, 'end': 1.5, 'sample_rate': 48000,
           'internal_field': 'must not appear', 'text': 'Original text'}
    before = row.copy()
    labels = ('Тип інтервалу', 'Посилання на джерело', 'Початок у джерелі',
              'Кінець у джерелі', 'Початок аудіо', 'Кінець аудіо', 'Частота дискретизації') if language == 'uk' else (
              'kind', 'source_ref', 'source_start', 'source_end', 'start', 'end', 'sample_rate')
    assert publication_mapping(language, row).splitlines() == [
        f'{label}: {value}' for label, value in zip(labels, (
            'future_kind', 'A & Б {source}', 0, 42, .125, 1.5, 48000))]
    assert publication_interval_caption(language, 201, row) == (
        '201. future_kind — 0.125 ' + ('с' if language == 'uk' else 's'))
    assert row == before


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_publication_display_uses_localized_provenance_and_preserves_text(language):
    from unittest.mock import Mock
    from carr_library.ui.publication_labels import publication_mapping, publication_interval_caption
    window = make_window(language)
    row = {'kind': 'speech', 'start': .125, 'text': 'Оригінал & {draft}', 'source_ref': 'source:1'}
    document = SimpleNamespace(intervals=(row,), chapters=({'first_interval': 0, 'title': 'A & Б'},))
    window.session = SimpleNamespace(document=document, index=0, cursor=.125)
    for name in ('text', 'mapping', 'seek_seconds', 'interval', 'chapter'):
        setattr(window, name, Mock())
    window.text.GetLastPosition.return_value = len(row['text'])
    module.MediaOverlayDialog._display(window)
    window.text.ChangeValue.assert_called_once_with(row['text'])
    window.mapping.ChangeValue.assert_called_once_with(publication_mapping(language, row) + '\n' +
        publication_text(language, 'This packaged source mapping does not approve a research quotation.'))
    window.interval.SetItems.assert_called_once_with([publication_interval_caption(language, 1, row)])
    window.chapter.SetItems.assert_called_once_with(['1. A & Б'])
    window.seek_seconds.ChangeValue.assert_called_once_with('0.125000')


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_publication_playback_settings_accept_displayed_decimal_convention(language, monkeypatch):
    window = make_window(language)
    calls = []
    def controls(*values):
        calls.append(values)
        return values
    monkeypatch.setattr(module, 'PlaybackControls', controls)
    monkeypatch.setattr(module, 'ReadingBudget', lambda **kwargs: kwargs)
    values = ('0.25', '-1.5', '0.75', '-0.5', '1.5')
    if language == 'uk':
        values = tuple(value.replace('.', ',') for value in values)
    for field, value in zip(('playback_speed', 'playback_pitch', 'playback_volume', 'playback_pan', 'minutes'), values):
        setattr(window, field, SimpleNamespace(GetValue=lambda value=value: value))
    window.max_mib = SimpleNamespace(GetValue=lambda: '32')
    assert window._playback_settings() == ((.25, -1.5, .75, -.5),
        {'max_bytes': 32 * 1024**2, 'timeout': 90.})
    assert calls == [(.25, -1.5, .75, -.5)]
