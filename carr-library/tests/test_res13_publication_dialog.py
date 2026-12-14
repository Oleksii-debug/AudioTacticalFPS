"""Synthetic event-loop tests; not a claim about native wx or NVDA."""
import sys
from types import SimpleNamespace

import pytest

from carr_library.ui.audio_publication import show_publication_options


@pytest.fixture
def native(monkeypatch):
    wx = SimpleNamespace(ID_OK=1, ID_CANCEL=2, OK=1, CANCEL=2,
                         EVT_BUTTON=3, DEFAULT_DIALOG_STYLE=4, RESIZE_BORDER=8,
                         VERTICAL=0, ALL=16, EXPAND=32, ALIGN_RIGHT=64,
                         TE_MULTILINE=128, TE_READONLY=256, pending=[],
                         early_cancel=False, hide_before_ready=False,
                         read_hook=None, dialog=None, focused=None)

    class Control:
        def __init__(self, parent, value='', label=''):
            self.parent, self.value, self.label = parent, value, label
            self.name = ''

        def SetName(self, value):
            self.name = value

        def SetLabel(self, value):
            self.label = value

        def GetValue(self):
            assert not self.parent.destroyed, 'read from destroyed control'
            if wx.read_hook is not None:
                hook, wx.read_hook = wx.read_hook, None
                hook()
            return self.value

        def ChangeValue(self, value):
            assert not self.parent.destroyed
            self.value = value

        def SetFocus(self):
            assert not self.parent.destroyed
            wx.focused = self

    class Dialog:
        def __init__(self, parent, **kwargs):
            wx.dialog = self
            self.destroyed, self.modal, self.shown = False, False, False
            self.code, self.ends, self.handler = wx.ID_CANCEL, 0, None
            self.buttons = {i: Control(self) for i in (wx.ID_OK, wx.ID_CANCEL)}

        def SetName(self, name):
            self.name = name

        def SetSizer(self, sizer):
            pass

        def SetEscapeId(self, identifier):
            self.escape = identifier

        def CreateStdDialogButtonSizer(self, flags):
            return object()

        def FindWindow(self, identifier):
            return self.buttons[identifier]

        def Bind(self, event, handler, **kwargs):
            self.handler = handler

        def IsModal(self):
            assert not self.destroyed, 'queried destroyed dialog'
            return self.modal

        def IsShown(self):
            assert not self.destroyed, 'queried destroyed dialog'
            return self.shown

        def EndModal(self, code):
            self.ends += 1
            assert self.modal and self.shown and not self.destroyed, 'duplicate or late EndModal'
            # MSW hides synchronously, but IsModal can remain true until
            # the nested ShowModal loop returns to its caller.
            self.shown, self.code = False, code

        def ShowModal(self):
            self.modal = self.shown = True
            try:
                if wx.early_cancel:
                    self.EndModal(wx.ID_CANCEL)
                elif wx.hide_before_ready:
                    self.EndModal(wx.ID_CANCEL)
                    assert self.modal and not self.shown
                    wx.pending.pop(0)()
                else:
                    while wx.pending and self.shown:
                        wx.pending.pop(0)()
                    if self.shown:
                        self.EndModal(wx.ID_CANCEL)
                return self.code
            finally:
                self.modal = self.shown = False

        def Destroy(self):
            self.destroyed = True

    class Sizer:
        def __init__(self, direction):
            pass

        def Add(self, *args):
            pass

    wx.Dialog, wx.BoxSizer = Dialog, Sizer
    wx.StaticText = Control
    wx.TextCtrl = lambda parent, value, style=0: Control(parent, value=value)
    wx.CallAfter = lambda callback, *args: wx.pending.append(lambda: callback(*args))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx


def open_dialog(native, locale, fmt, callback, **kwargs):
    parent = SimpleNamespace(ui_language=locale)
    result = show_publication_options(parent, fmt, on_ready=callback, **kwargs)
    assert native.dialog.destroyed
    assert native.dialog.escape == native.ID_CANCEL
    return result


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
def test_first_reviewed_metadata_is_the_only_settlement(native, locale, fmt):
    def ready(dialog, fields, status):
        fields['language'].value = 'uk-UA'
        fields['creator'].value = 'Автор — author'
        if fmt == 'daisy-2.02':
            fields['publisher'].value = 'Видавець'
        dialog.handler(None)
        fields['creator'].value = 'Not reviewed'
        dialog.handler(None)
    result = open_dialog(native, locale, fmt, ready)
    assert result['creator'] == 'Автор — author'
    assert result['language'] == 'uk-UA'
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
def test_pending_ready_and_confirm_are_inert_after_early_cancel(native, locale, fmt):
    native.early_cancel = True
    invoked = []
    assert open_dialog(native, locale, fmt, lambda *args: invoked.append(args)) is None
    native.pending.pop(0)()
    native.dialog.handler(None)
    assert invoked == []
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale,message', [('en', 'Enter a publisher for DAISY 2.02.'),
                                            ('uk', 'Вкажіть видавця для DAISY 2.02.')])
@pytest.mark.parametrize('blank', ['', ' \t '])
def test_required_publisher_error_is_specific_and_recoverable(native, locale, message, blank):
    def ready(dialog, fields, status):
        fields['publisher'].value = blank
        dialog.handler(None)
        assert dialog.modal
        assert native.focused is status
        assert status.value == message
        fields['publisher'].value = 'Видавець'
        dialog.handler(None)
    result = open_dialog(native, locale, 'daisy-2.02', ready)
    assert result['publisher'] == 'Видавець'
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale,expected', [('en', 'DAISY 2.02 requires'), ('uk', 'DAISY 2.02 потребує')])
def test_daisy_language_validation_keeps_dialog_open(native, locale, expected):
    def ready(dialog, fields, status):
        fields['language'].value = 'zh-Hant-TW'
        fields['publisher'].value = 'Publisher'
        dialog.handler(None)
        assert dialog.modal and native.focused is status
        assert status.value.startswith(expected)
        fields['language'].value = 'uk'
        dialog.handler(None)
    assert open_dialog(native, locale, 'daisy-2.02', ready)['language'] == 'uk'


@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_epub_keeps_extended_language_and_optional_creator(native, locale):
    def ready(dialog, fields, status):
        assert set(fields) == {'language', 'creator'}
        assert native.focused is fields['language']
        assert '&' not in dialog.buttons[native.ID_OK].name
        assert '&' not in dialog.buttons[native.ID_CANCEL].name
        dialog.handler(None)
    assert open_dialog(native, locale, 'epub', ready, language='zh-Hant-TW') == {
        'language': 'zh-Hant-TW', 'creator': ''}


@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_cancel_after_validation_never_returns_metadata(native, locale):
    def ready(dialog, fields, status):
        fields['creator'].value = '\x01'
        dialog.handler(None)
        assert dialog.modal and native.focused is status
        dialog.EndModal(native.ID_CANCEL)
        dialog.handler(None)
    assert open_dialog(native, locale, 'epub', ready) is None
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
def test_ready_queued_after_hide_before_modal_unwind_is_inert(native, locale, fmt):
    native.hide_before_ready = True
    invoked = []
    assert open_dialog(native, locale, fmt, lambda *args: invoked.append(args)) is None
    assert invoked == []
    assert native.pending == []
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
def test_confirm_queued_after_hide_before_modal_unwind_is_inert(native, locale, fmt):
    def ready(dialog, fields, status):
        if fmt == 'daisy-2.02':
            fields['publisher'].value = 'Publisher'
        focus, message = native.focused, status.value
        dialog.EndModal(native.ID_CANCEL)
        assert dialog.modal and not dialog.shown
        def unexpected_read():
            pytest.fail('hidden confirmation read metadata')
        native.read_hook = unexpected_read
        dialog.handler(None)
        assert native.read_hook is unexpected_read
        assert native.focused is focus and status.value == message
    assert open_dialog(native, locale, fmt, ready) is None
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
@pytest.mark.parametrize('valid', [True, False])
def test_hide_during_metadata_read_cannot_settle_or_steal_focus(native, locale, fmt, valid):
    def ready(dialog, fields, status):
        fields['language'].value = 'uk' if valid else 'invalid language!'
        if fmt == 'daisy-2.02':
            fields['publisher'].value = 'Publisher'
        focus, message = native.focused, status.value
        native.read_hook = lambda: dialog.EndModal(native.ID_CANCEL)
        dialog.handler(None)
        assert dialog.modal and not dialog.shown
        assert native.read_hook is None
        assert native.focused is focus and status.value == message
    assert open_dialog(native, locale, fmt, ready) is None
    assert native.dialog.ends == 1


def _require_live_metadata_reads(dialog, fields):
    reads = []
    for key, control in fields.items():
        original = control.GetValue

        def read(key=key, original=original):
            assert dialog.modal and dialog.shown, 'read from inactive publication dialog'
            reads.append(key)
            return original()

        control.GetValue = read
    return reads


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt, field', [
    ('epub', 'language'),
    ('daisy-2.02', 'language'),
    ('daisy-2.02', 'creator'),
])
def test_cancel_during_one_metadata_read_never_touches_later_control(native, locale, fmt, field):
    def ready(dialog, fields, status):
        fields['language'].value = 'uk-UA'
        fields['creator'].value = 'Автор — author'
        if 'publisher' in fields:
            fields['publisher'].value = 'Видавець'
        reads = _require_live_metadata_reads(dialog, fields)
        control = fields[field]
        original = control.GetValue

        def cancel_read():
            value = original()
            dialog.EndModal(native.ID_CANCEL)
            return value

        control.GetValue = cancel_read
        focus, message = native.focused, status.value
        dialog.handler(None)
        assert reads == (['language'] if field == 'language' else ['language', 'creator'])
        assert native.focused is focus and status.value == message

    assert open_dialog(native, locale, fmt, ready) is None
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
def test_reentrant_metadata_confirmation_cannot_begin_second_review(native, locale, fmt):
    def ready(dialog, fields, status):
        fields['language'].value = 'uk-UA'
        fields['creator'].value = 'Автор — author'
        if 'publisher' in fields:
            fields['publisher'].value = 'Видавець'
        reads = _require_live_metadata_reads(dialog, fields)
        native.read_hook = lambda: dialog.handler(None)
        dialog.handler(None)
        assert native.read_hook is None
        assert reads == list(fields)

    expected = dict(language='uk-UA', creator='Автор — author')
    if fmt == 'daisy-2.02':
        expected['publisher'] = 'Видавець'
    assert open_dialog(native, locale, fmt, ready) == expected
    assert native.dialog.ends == 1


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
@pytest.mark.parametrize('primary_type', [OSError, KeyboardInterrupt])
def test_primary_modal_failure_preserved_when_destroy_also_fails(native, locale, fmt, primary_type):
    primary = primary_type('Publication review interrupted')
    secondary = RuntimeError('Native dialog destruction failed')
    destroys = []

    def ready(dialog, fields, status):
        def destroy():
            destroys.append(1)
            dialog.destroyed = True
            dialog.handler(None)
            raise secondary
        dialog.Destroy = destroy
        raise primary

    with pytest.raises(primary_type) as caught:
        show_publication_options(SimpleNamespace(ui_language=locale), fmt, on_ready=ready)
    assert caught.value is primary
    assert destroys == [1]
    assert 'Publication dialog cleanup also failed.' in caught.value.__notes__


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('fmt', ['epub', 'daisy-2.02'])
def test_unacknowledged_destroy_prevents_return_of_accepted_metadata(native, locale, fmt):
    secondary = RuntimeError('Native dialog destruction failed')
    destroys = []

    def ready(dialog, fields, status):
        if 'publisher' in fields:
            fields['publisher'].value = 'Видавець'

        def destroy():
            destroys.append(1)
            dialog.handler(None)
            raise secondary
        dialog.Destroy = destroy
        dialog.handler(None)

    with pytest.raises(RuntimeError) as caught:
        show_publication_options(SimpleNamespace(ui_language=locale), fmt, on_ready=ready)
    assert caught.value is secondary
    assert destroys == [1]
    assert native.dialog.ends == 1
