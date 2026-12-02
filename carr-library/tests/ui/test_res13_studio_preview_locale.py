"""Shared Studio text preview: localized chrome, verbatim content and modal lifetime."""
from types import SimpleNamespace

import pytest

from carr_library.ui.audio_studio import AudioStudioDialog
from carr_library.ui.studio_labels import studio_text


class Control:
    def __init__(self, events, kind, value=None, **kw):
        self.events = events
        self.kind = kind
        self.value = value
        self.name = None
        self.kw = kw
        self.events.append(('create', kind, value))

    def SetName(self, value):
        self.name = value

    def SetInsertionPoint(self, value):
        self.events.append(('insertion', value))

    def SetFocus(self):
        self.events.append(('focus', self.kind))

    def Add(self, *args):
        pass

    def SetSizer(self, layout):
        pass

    def SetEscapeId(self, value):
        self.events.append(('escape', value))

    def ShowModal(self):
        self.events.append(('show', self.kind))
        if self.kw.get('fail'):
            raise RuntimeError('synthetic modal failure')
        return 2

    def Destroy(self):
        self.events.append(('destroy', self.kind))


class FakeWx:
    DEFAULT_DIALOG_STYLE = 1
    RESIZE_BORDER = 2
    TE_READONLY = 4
    TE_MULTILINE = 8
    VERTICAL = 16
    EXPAND = 32
    ALL = 64
    ID_CANCEL = 2

    def __init__(self, fail=False):
        self.events = []
        self.controls = {}
        self.fail = fail

    def make(self, kind, value=None, **kw):
        ctrl = Control(self.events, kind, value, **kw)
        self.controls[kind] = ctrl
        return ctrl

    def Dialog(self, parent, *, title, size, style):
        return self.make('dialog', title, fail=self.fail)

    def BoxSizer(self, orientation):
        return self.make('layout')

    def StaticText(self, parent, *, label):
        return self.make('label', label)

    def TextCtrl(self, parent, *, value, style):
        return self.make('reader', value, style=style)

    def Button(self, parent, ident, label):
        return self.make('button', label, ident=ident)


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('title', ['Review {scene} & Ω', 'Перегляд імпортованого виробничого сценарію'])
def test_preview_preserves_content_and_labels(locale, title):
    wx = FakeWx()
    h = SimpleNamespace(wx=wx, dialog=object(), parent=SimpleNamespace(ui_language=locale))
    value = '  Рядок {title} & Ω\r\nNext line\n'
    AudioStudioDialog._show_text(h, title, value)
    assert wx.controls['dialog'].value == title
    assert wx.controls['label'].value == title.replace('&', '&&')
    assert wx.controls['reader'].value == value
    assert wx.controls['reader'].name == title
    assert wx.controls['reader'].kw['style'] == wx.TE_READONLY | wx.TE_MULTILINE
    assert wx.controls['button'].value == ('Закрити' if locale == 'uk' else 'Close')
    assert wx.controls['button'].name == (f'Закрити: {title}' if locale == 'uk' else f'Close {title}')
    assert wx.controls['button'].kw['ident'] == wx.ID_CANCEL
    assert wx.events.index(('create', 'label', title.replace('&', '&&'))) < wx.events.index(('create', 'reader', value))
    assert ('escape', wx.ID_CANCEL) in wx.events
    assert wx.events.index(('insertion', 0)) < wx.events.index(('focus', 'reader')) < wx.events.index(('show', 'dialog'))
    assert wx.events[-1] == ('destroy', 'dialog')


@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_preview_destroys_modal_even_on_failure(locale):
    wx = FakeWx(fail=True)
    h = SimpleNamespace(wx=wx, dialog=object(), parent=SimpleNamespace(ui_language=locale))
    with pytest.raises(RuntimeError, match='synthetic modal failure'):
        AudioStudioDialog._show_text(h, 'Title', 'Text')
    assert wx.events[-1] == ('destroy', 'dialog')


@pytest.mark.parametrize('locale,expected', [
    ('en', 'Immutable original text — not edited by narration preparation'),
    ('uk', 'Незмінний початковий текст — підготовка озвучення його не редагує'),
])
def test_original_preview_localizes_title_only(locale, expected):
    calls = []
    original = 'Original {title} & Ω\r\n  текст'
    h = SimpleNamespace(parent=SimpleNamespace(ui_language=locale),
        controller=SimpleNamespace(draft=SimpleNamespace(source_text=original)),
        _show_text=lambda title, value: calls.append((title, value)))
    AudioStudioDialog.show_original(h)
    assert calls == [(expected, original)]


@pytest.mark.parametrize('key,expected', [
    ('Reviewed Ukrainian stress proposal', 'Перевірена пропозиція українських наголосів'),
    ('Audio Studio script and keyboard guide', 'Посібник зі сценарію та клавіатури аудіостудії'),
])
def test_internal_preview_caption_dictionary(key, expected):
    assert studio_text('en', key) == key
    assert studio_text('uk', key) == expected
