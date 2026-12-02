"""RES-13: Studio output presentation must not change canonical format/stem settings."""
from types import SimpleNamespace

import pytest

from carr_library.audio.models import FORMATS
from carr_library.ui import audio_studio
from carr_library.ui.studio_labels import studio_text


class Node:
    def __init__(self):
        self.items = []

    def Add(self, *args):
        self.items.append(args[0])


class Modal:
    def __init__(self, wx, title):
        self.wx, self.title = wx, title
        self.destroyed = False

    def CreateStdDialogButtonSizer(self, flags):
        self.flags = flags
        return Node()

    def SetSizerAndFit(self, layout):
        self.layout = layout

    def SetEscapeId(self, ident):
        self.escape = ident

    def ShowModal(self):
        for choice, selected in zip(self.wx.choices, self.wx.new_selection):
            choice.selection = selected
        return self.wx.result

    def Destroy(self):
        self.destroyed = True


class Choice:
    def __init__(self, labels):
        self.labels = labels
        self.focused = False

    def SetName(self, name):
        self.name = name

    def SetSelection(self, selected):
        self.initial = self.selection = selected

    def GetSelection(self):
        return self.selection

    def SetFocus(self):
        self.focused = True


class FakeWx:
    VERTICAL, ALL, LEFT, RIGHT, TOP, EXPAND = 1, 2, 4, 8, 16, 32
    OK, CANCEL, ID_OK, ID_CANCEL = 64, 128, 1, 2

    def __init__(self, result, new_selection):
        self.result = result
        self.new_selection = new_selection
        self.choices = []
        self.labels = []
        self.events = []

    def Dialog(self, parent, *, title):
        self.modal = Modal(self, title)
        return self.modal

    def BoxSizer(self, direction):
        return Node()

    def StaticText(self, parent, *, label):
        self.labels.append(label)
        self.events.append(('label', label))
        return Node()

    def Choice(self, parent, *, choices):
        self.events.append(('choice',))
        choice = Choice(choices)
        self.choices.append(choice)
        return choice


def harness(monkeypatch, locale, previous, selection, cancel=False, book=False):
    monkeypatch.setattr(audio_studio, 'is_book_part', lambda value: book)
    wx = FakeWx(FakeWx.ID_CANCEL if cancel else FakeWx.ID_OK, selection)
    events = []
    controller = SimpleNamespace(
        source_reference=None, output_settings=previous,
        configure=lambda **kw: events.append(('configure', kw)),
    )
    h = SimpleNamespace(
        parent=SimpleNamespace(ui_language=locale), dialog=object(), wx=wx,
        controller=controller, _capture=lambda: events.append(('capture',)),
        _error=lambda exc: events.append(('error', str(exc))),
        _message=lambda value, **kw: events.append(('message', value, kw)),
        _changed=lambda: events.append(('changed',)),
        plan_text=SimpleNamespace(ChangeValue=lambda value: events.append(('plan', value))),
    )
    audio_studio.AudioStudioDialog.choose_audio_output(h)
    return wx, events


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('format_code', FORMATS)
def test_output_format_selection_preserves_code(monkeypatch, locale, format_code):
    wx, events = harness(monkeypatch, locale, {}, (FORMATS.index(format_code) + 1, 1))
    assert ('configure', {'output_options': {'output_format': format_code, 'export_stems': True}}) in events
    assert wx.choices[0].labels[1:] == [item.upper() for item in FORMATS]
    assert wx.choices[0].focused
    assert wx.modal.escape == wx.ID_CANCEL
    assert wx.modal.destroyed
    assert ('plan', '') in events and ('changed',) in events


@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_output_dialog_localizes_native_labels_and_preserves_order(monkeypatch, locale):
    wx, events = harness(monkeypatch, locale, {'output_format': 'mp3', 'export_stems': False}, (0, 0), cancel=True)
    expected = (
        ('Output format and stems', 'The WAV master is always kept.', 'Audio output format', 'Separate WAV stems',
         'From script or project default', 'Keep separate WAV stems', 'Master only')
        if locale == 'en' else
        ('Формат результату й окремі доріжки', 'Майстер-файл WAV завжди зберігається.',
         'Формат аудіорезультату', 'Окремі доріжки WAV', 'Зі сценарію або типових налаштувань проєкту',
         'Зберігати окремі доріжки WAV', 'Лише майстер-файл')
    )
    title, note, fmt, stems, default, keep, master = expected
    assert wx.modal.title == title
    assert wx.labels == [note, fmt, stems]
    assert [c.name for c in wx.choices] == [fmt, stems]
    assert wx.events == [('label', note), ('label', fmt), ('choice',), ('label', stems), ('choice',)]
    assert wx.choices[0].labels[0] == default
    assert wx.choices[1].labels == [default, keep, master]
    assert wx.choices[0].initial == FORMATS.index('mp3') + 1
    assert wx.choices[1].initial == 2
    assert events == [('capture',)]
    assert wx.modal.destroyed


@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('previous,selection,expected', [
    ({'output_format': 'mp3', 'export_stems': False}, (0, 0), {}),
    ({}, (0, 2), {'export_stems': False}),
    ({'export_stems': False}, (0, 2), None),
])
def test_output_defaults_false_and_noop(monkeypatch, locale, previous, selection, expected):
    wx, events = harness(monkeypatch, locale, previous, selection)
    if expected is None:
        assert events == [('capture',)]
    else:
        assert ('configure', {'output_options': expected}) in events
        message = next(value for kind, value, *rest in events if kind == 'message')
        assert message == studio_text(locale, 'Output settings changed. Preview the plan to review them or press Ctrl+S to save.')
        if locale == 'uk':
            assert message.startswith('Налаштування результату змінено.')
    assert wx.modal.destroyed


@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_saved_book_part_still_rejects_output_edit(monkeypatch, locale):
    wx, events = harness(monkeypatch, locale, {}, (1, 1), book=True)
    assert not hasattr(wx, 'modal')
    assert events == [('capture',), ('error', studio_text(locale,
        'Review a new book plan to change output for this saved book part.'))]
    if locale == 'uk':
        assert events[-1][1].startswith('Перегляньте новий план книги')
