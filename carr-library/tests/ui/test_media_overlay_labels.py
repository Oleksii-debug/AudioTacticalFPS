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
def test_native_publication_label_creation_order(language):
    """Model native sibling order; no UIA/MSAA claim from fake controls."""
    value = make_window(language)
    created = []
    def factory(kind):
        def make(parent, *args, **kwargs):
            control = Control(parent, *args, **kwargs)
            created.append((kind, parent, control))
            return control
        return make
    value.wx.StaticText = factory('label')
    value.wx.TextCtrl = factory('edit')
    value.wx.Choice = factory('choice')
    value._build()
    for control in (value.path, value.max_mib, value.minutes, value.chapter,
                    value.interval, value.seek_seconds, value.playback_speed,
                    value.playback_pitch, value.playback_volume, value.playback_pan,
                    value.device, value.text, value.mapping, value.status):
        index = next(i for i, (_, _, item) in enumerate(created) if item is control)
        assert index > 0
        _, parent, _ = created[index]
        kind, previous_parent, preceding = created[index - 1]
        assert kind == 'label' and previous_parent is parent
        assert publication_accessible_name(preceding.label) == control.name
