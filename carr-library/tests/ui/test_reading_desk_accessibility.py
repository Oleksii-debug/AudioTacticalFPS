"""Real Reader constructor/handlers with wx boundary doubles, not native evidence."""
from itertools import count
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import reading_desk, reading_shortcuts


@pytest.fixture
def reader_widgets(tmp_path, monkeypatch, request):
    created, focus = [], []
    identifiers = count(300)

    def widget(kind, parent, *args, **kwargs):
        control = Mock()
        control.kind, control.parent = kind, parent
        control.native_name = ''
        control.literal_label = kwargs.get('label', args[1] if len(args) > 1 else '')
        control.value, control.enabled = kwargs.get('value', ''), True
        control.GetName.side_effect = lambda: control.native_name
        control.SetName.side_effect = lambda value: setattr(control, 'native_name', value)
        control.GetLabel.side_effect = lambda: control.literal_label
        control.SetLabel.side_effect = lambda value: setattr(control, 'literal_label', value)
        control.SetLabelText.side_effect = lambda value: setattr(control, 'literal_label', value)
        control.ChangeValue.side_effect = lambda value: setattr(control, 'value', value)
        control.GetValue.side_effect = lambda: control.value
        control.GetWindowStyleFlag.return_value = kwargs.get('style', 0)
        control.SetFocus.side_effect = lambda: focus.append(control)
        control.Enable.side_effect = lambda enabled=True: setattr(control, 'enabled', enabled)
        control.Disable.side_effect = lambda: setattr(control, 'enabled', False)
        control.IsEnabled.side_effect = lambda: control.enabled
        control.IsModal.return_value = False
        created.append(control)
        return control

    names = ('VERTICAL HORIZONTAL TE_READONLY TE_MULTILINE EXPAND ALL LEFT RIGHT TOP '
             'ALIGN_RIGHT EVT_BUTTON EVT_MENU EVT_CLOSE').split()
    wx = SimpleNamespace(**{name: 1 << index for index, name in enumerate(names)})
    for kind in ('Dialog', 'StaticText', 'TextCtrl', 'Button'):
        setattr(wx, kind, Mock(side_effect=lambda *args, _kind=kind, **kwargs:
                              widget(_kind, *args, **kwargs)))
    wx.BoxSizer, wx.WrapSizer = Mock(), Mock()
    wx.ID_CANCEL = 5101
    wx.NewIdRef = lambda: next(identifiers)
    wx.AcceleratorTable = tuple
    monkeypatch.setitem(sys.modules, 'wx', wx)
    # Keep the real ReaderKeyboardAdapter/registry/dispatch; only OS-specific
    # accelerator tuple construction is replaced in this headless constructor.
    monkeypatch.setattr(reading_shortcuts, 'accelerator_tuple',
                        lambda shortcut, identifier: (shortcut, 0, int(identifier)))
    language = getattr(request, 'param', 'en')
    parent = SimpleNamespace(keyboard_commands=reading_shortcuts.KeyboardManager(), ui_language=language)
    if language == 'uk':
        parent.keyboard_commands.frame = parent
    desk = SimpleNamespace(title='Джерело {literal} & AT&T',
                           library=SimpleNamespace(root=tmp_path))
    reader = reading_desk.ReadingDialog(parent, desk, Mock(), lambda: None)
    yield SimpleNamespace(reader=reader, wx=wx, created=created, focus=focus, desk=desk)
    reader.close()


def test_native_labels_precede_their_readonly_edits_without_new_tab_stops(reader_widgets):
    reader, wx = reader_widgets.reader, reader_widgets.wx
    children = [control for control in reader_widgets.created if control.parent is reader.dialog]
    fields = (
        (reader.location_label, reader.location, 'Current source location and verification status'),
        (reader.text_label, reader.text, 'Full source page or text segment'),
        (reader.status_label, reader.status, 'Reading operation status'),
    )
    for label, edit, expected in fields:
        index = children.index(edit)
        assert children[index - 1] is label
        assert label.kind == 'StaticText' and edit.kind == 'TextCtrl'
        label.SetLabelText.assert_called_once_with(expected)
        assert label.GetLabel() == edit.GetName() == expected
        assert edit.GetWindowStyleFlag() == wx.TE_READONLY | wx.TE_MULTILINE
    close = children[-1]
    assert close.kind == 'Button' and close.GetLabel() == 'Close reader'
    # Model the pre-existing native child order independently of layout.Add.
    assert [control for control in children if control.kind != 'StaticText'] == [
        reader.location, reader.text, *reader.buttons, reader.status, reader.cancel, close]
    assert not reader.cancel.IsEnabled()
    assert [control for control in children if control.kind == 'StaticText'] == [
        reader.location_label, reader.text_label, reader.status_label]
    wx.Dialog.assert_called_once_with(reader.parent,
        title='Read book — ' + reader_widgets.desk.title, size=(880, 700))
    reader.dialog.SetEscapeId.assert_called_once_with(wx.ID_CANCEL)


def page():
    return SimpleNamespace(
        raw_text='AT&T {literal} <source>\nУкраїнський абзац 🚂.\n',
        title='Title & raw', author='Author & raw', ordinal=1, total=2,
        locator=SimpleNamespace(display=lambda: 'segment 1; unpaginated'),
        status='Unverified source & literal status')


def test_page_display_preserves_literal_source_and_returns_focus_to_text(reader_widgets):
    reader = reader_widgets.reader
    current = page()
    navigation = SimpleNamespace(page=current)
    reader.controller.accept = Mock()
    reader._page(navigation)
    assert reader.text.GetValue() == current.raw_text
    assert reader.location.GetValue() == reading_desk.location_text(current)
    assert 'Title & raw; author Author & raw.' in reader.location.GetValue()
    reader.text.SetInsertionPoint.assert_called_once_with(0)
    reader.controller.accept.assert_called_once_with(navigation)
    assert reader_widgets.focus[-1] is reader.text
    assert reader.status.GetValue() == (
        'Source location loaded. Page-level resume saved. Use F1 for reader shortcuts.')


def test_where_and_status_handlers_keep_literal_values_and_focus_targets(reader_widgets):
    reader = reader_widgets.reader
    reader._run = Mock()
    reader.where()
    title, operation, done = reader._run.call_args.args
    assert title == 'Checking current source location'
    assert operation == reader.controller.where
    current = page()
    done(current)
    assert reader.location.GetValue() == reading_desk.location_text(current)
    reader.location.SetInsertionPoint.assert_called_once_with(0)
    assert reader.status.GetValue() == 'Current source location checked.'
    reader.status.SetInsertionPoint.assert_called_once_with(0)
    assert reader_widgets.focus[-1] is reader.location
    for method, value in ((reader._message, 'Saved {literal} & source'),
                          (reader._error, ValueError('Failure & {literal}'))):
        method(value)
        assert reader.status.GetValue() == str(value)
        assert reader_widgets.focus[-1] is reader.status


def test_labels_leave_real_reader_shortcut_bindings_and_dispatch_unchanged(reader_widgets):
    reader, wx = reader_widgets.reader, reader_widgets.wx
    expected = {'reader.next': 'Ctrl+PageDown', 'reader.previous': 'Ctrl+PageUp',
                'reader.where': 'Ctrl+Shift+L', 'reader.help': 'F1'}
    assert {key: reader.keyboard.shortcut(key) for key in expected} == expected
    entries = reader.dialog.SetAcceleratorTable.call_args.args[0]
    identifier = next(item[2] for item in entries if item[0] == 'Ctrl+PageDown')
    callback = next(call.args[1] for call in reader.dialog.Bind.call_args_list
                    if call.args[0] == wx.EVT_MENU and call.kwargs.get('id') == identifier)
    reader.navigate = Mock()
    assert callback(None) is True
    reader.navigate.assert_called_once_with(1)
    reader.busy = True
    assert callback(None) is False
    assert reader.navigate.call_count == 1


@pytest.mark.parametrize('reader_widgets', ['uk'], indirect=True)
def test_ukrainian_reader_labels_and_status_keep_original_source_and_shortcuts(reader_widgets):
    reader, wx = reader_widgets.reader, reader_widgets.wx
    for label, edit, expected in (
        (reader.location_label, reader.location, 'Поточна позиція джерела та стан перевірки'),
        (reader.text_label, reader.text, 'Повна сторінка джерела або текстовий сегмент'),
        (reader.status_label, reader.status, 'Стан операції читання'),
    ):
        assert label.GetLabel() == edit.GetName() == expected
    wx.Dialog.assert_called_once_with(reader.parent,
        title='Читати книжку — ' + reader_widgets.desk.title, size=(880, 700))
    assert reader.cancel.GetName() == 'Скасувати операцію читання'
    assert reader_widgets.created[-1].GetName() == 'Закрити читач'
    assert any(button.GetName() == 'Створити редаговану копію для читання...' for button in reader.buttons)
    assert reader.command_buttons['reader.next'][0].GetName() == 'Наступна позиція джерела'
    assert reader.keyboard.shortcut('reader.next') == 'Ctrl+PageDown'
    current = page()
    reader.controller.accept = Mock()
    reader._page(SimpleNamespace(page=current))
    assert reader.text.GetValue() == current.raw_text
    assert 'F1' in reader.status.GetValue()
    assert reader.status.GetValue().startswith('Позицію джерела завантажено.')
    assert reader_widgets.focus[-1] is reader.text
    reader._message('Page bookmark saved.')
    assert reader.status.GetValue() == 'Закладку сторінки збережено.'
    reader._error(TimeoutError('Reading operation cancelled.'))
    assert reader.status.GetValue() == 'Операцію читання скасовано.'
    reader._error(ValueError('disk {literal} & error'))
    assert reader.status.GetValue() == 'disk {literal} & error'


@pytest.mark.parametrize('language,save,title', [
    ('en', True, 'Export reading positions and bookmarks'),
    ('en', False, 'Import reading positions and bookmarks'),
    ('uk', True, 'Експорт позицій читання та закладок'),
    ('uk', False, 'Імпорт позицій читання та закладок'),
])
def test_reading_state_file_dialog_localization_preserves_cancel_and_json_filter(monkeypatch, language, save, title):
    native = Mock()
    native.ShowModal.return_value = 0
    wx = SimpleNamespace(FileDialog=Mock(return_value=native), FD_SAVE=1,
                         FD_OPEN=2, FD_FILE_MUST_EXIST=4, ID_OK=5)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    parent = SimpleNamespace(ui_language=language)
    assert reading_desk.ReadingDialogs().path(parent, save=save) is None
    args, kwargs = wx.FileDialog.call_args
    assert args == (parent, title)
    assert kwargs['wildcard'].endswith('|*.json')
    assert kwargs['style'] == (1 if save else 6)
    assert kwargs['defaultFile'] == ('reading-bookmarks.json' if save else '')
    native.GetPath.assert_not_called()
    native.Destroy.assert_called_once_with()


@pytest.mark.parametrize('kind,index,printed,verified,expected,not_expected', [
    ('logical_segment', 4, None, False, 'Сегмент 4 (без поділу на сторінки)', 'сторінка PDF'),
    ('physical_page', 9, 'candidate 83', False, 'Сторінка PDF 9 (друковану сторінку не перевірено)', 'candidate 83'),
    ('physical_page', 9, 'x{iv} & 83', True, 'с. x{iv} & 83 (сторінка PDF 9)', 'не перевірено'),
])
def test_ukrainian_source_location_never_invents_printed_pagination(kind, index, printed, verified, expected, not_expected):
    from carr_library.citations.anchors import Locator
    current = page()
    current.locator = Locator(kind, index, printed, verified)
    current.title = 'AT&T {literal} title'
    current.author = None
    current.status = 'Source text verified. Reading does not create or change a quotation.'
    parent = SimpleNamespace(ui_language='uk')
    rendered = reading_desk.location_text(current, parent)
    assert expected in rendered and not_expected not in rendered
    assert 'AT&T {literal} title; автор: невідомий.' in rendered
    assert 'Текст джерела перевірено.' in rendered
    assert current.locator.display() in reading_desk.location_text(current)


@pytest.mark.parametrize('reader_widgets', ['uk'], indirect=True)
def test_ukrainian_reader_help_and_go_to_keep_keyboard_and_source_order(reader_widgets):
    reader = reader_widgets.reader
    reader.dialogs = Mock()
    reader.help()
    parent, title, guide = reader.dialogs.show.call_args.args
    assert parent is reader.dialog and title == 'Посібник зі скорочень читача'
    assert 'Ctrl+PageDown: Наступна позиція джерела.' in guide
    assert 'Невідома друкована нумерація залишається невідомою.' in guide
    assert reader_widgets.focus[-1] is reader.text
    reader.controller.desk.pages = [1, 2, 3]
    reader.dialogs.text.return_value = None
    reader.go_to()
    parent, title, prompt, default = reader.dialogs.text.call_args.args
    assert title == 'Перейти до позиції читання'
    assert 'від 1 до 3' in prompt and 'не підтверджений номер друкованої сторінки' in prompt
    assert default == '1' and parent is reader.dialog
    assert reader_widgets.focus[-1] is reader.text


@pytest.mark.parametrize('reader_widgets', ['uk'], indirect=True)
def test_ukrainian_reader_boundary_error_keeps_numeric_range_and_source_focus(reader_widgets):
    reader = reader_widgets.reader
    reader.controller.desk.pages = [1, 2, 3]
    with pytest.raises(ValueError, match='Enter a reading position from 1 to 3') as captured:
        reader.controller.go(4)
    reader._error(captured.value)
    assert reader.status.GetValue() == 'Введіть позицію читання від 1 до 3.'
    assert reader_widgets.focus[-1] is reader.status
