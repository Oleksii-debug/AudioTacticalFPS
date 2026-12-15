"""Actual source picker construction and retained capture with controlled widgets.

No machine-translation provider, network request, native Windows widget or NVDA run is claimed.
"""
import sys
from threading import Event
from types import ModuleType, SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant.translation_structure import source_text
from carr_library.ui.translation_sources import TranslationSourcesDialog
from tests.ui.test_remaining_dialog_locale import native_double


@pytest.fixture
def source_picker(tmp_path, monkeypatch):
    def create(language):
        wx = ModuleType('wx')
        for index, name in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL',
                'HORIZONTAL', 'ALL', 'EXPAND', 'LB_SINGLE', 'TE_READONLY', 'TE_MULTILINE',
                'ID_CLOSE', 'ID_ANY', 'ID_OK', 'EVT_BUTTON', 'EVT_CLOSE')):
            setattr(wx, name, 1 << index)
        widgets = []

        class Widget:
            def __init__(self, *args, **kwargs):
                self.parent = args[0] if args else None
                self.title, self.label = kwargs.get('title', ''), kwargs.get('label', '')
                self.value = kwargs.get('value', False if type(self).__name__ == 'CheckBox' else '')
                self.items = list(kwargs.get('choices', ()))
                self.style = kwargs.get('style', 0)
                self.name, self.selection, self.enabled = '', -1, True
                self.bindings, self.modal_result = {}, None
                widgets.append(self)

            def SetName(self, value): self.name = value
            def GetParent(self): return self.parent
            def Add(self, *args): pass
            def SetSizer(self, value): pass
            def SetEscapeId(self, value): self.escape_id = value
            def Enable(self, value=True): self.enabled = bool(value)
            def Bind(self, event, callback): self.bindings[event] = callback
            def ChangeValue(self, value): self.value = value
            def SetItems(self, values): self.items = list(values)
            def GetSelection(self): return self.selection
            def SetSelection(self, value): self.selection = value
            def GetValue(self): return self.value
            def EndModal(self, value): self.modal_result = value

        for name in ('Dialog', 'BoxSizer', 'WrapSizer', 'StaticText', 'TextCtrl',
                     'ListBox', 'Choice', 'CheckBox', 'Button'):
            setattr(wx, name, type(name, (Widget,), {}))
        monkeypatch.setitem(sys.modules, 'wx', wx)
        app = LibraryApp(tmp_path / language)
        workspace = app.create_workspace('Source {workspace} & original')
        frame = SimpleNamespace(library=app, active=(workspace, None), ui_language=language,
            working=False, busy=False, _closing=False, cancel_event=Event(), jobs=[])

        def run_job(label, operation, *, done, failed):
            frame.jobs.append(label)
            frame.working = True
            try:
                result = operation()
            except Exception as error:
                failed(error)
            else:
                done(result)
            finally:
                frame.working = False
            return True

        frame.run_job = run_job
        view = TranslationSourcesDialog(frame, frame)
        return view, app, workspace, widgets
    return create


def assert_native_caption(label, name, mnemonic, language):
    # The visible wx caption owns a keyboard accelerator; the spoken name
    # must preserve the literal localized wording without that accelerator.
    assert name and '&' not in name
    if mnemonic is None:
        assert label == name
    elif language == 'uk':
        assert label == f'{name} (&{mnemonic})'
    else:
        assert label.count('&') == 1
        index = label.index('&')
        assert label[index + 1:index + 2].upper() == mnemonic
        assert label[:index] + label[index + 1:] == name


def assert_picker_captions(view, label_for, language):
    fields = ((view.filter, 'F'), (view.books, 'B'), (view.kind, 'T'),
              (view.first, 'I'), (view.last, 'L'), (view.selected, 'O'),
              (view.status, None))
    for field, mnemonic in fields:
        assert_native_caption(label_for(field), field.name, mnemonic, language)
    keys = {'search': 'S', 'previous': 'P', 'next': 'N', 'add': 'A',
            'remove': 'R', 'up': 'U', 'down': 'D', 'prepare': 'C', 'close': 'E'}
    assert set(view.buttons) == set(keys)
    for key, button in view.buttons.items():
        assert_native_caption(button.label, button.name, keys[key], language)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_real_picker_builds_localized_controls_and_accessible_names(source_picker, language):
    view, app, workspace, widgets = source_picker(language)
    if language == 'uk':
        assert view.dialog.title == 'Вибір документів і розділів для перекладу'
        assert view.dialog.name == 'Вибір джерел перекладу'
        assert view.filter.name == 'Дослівний фільтр назв; порожнє поле показує всі доступні книги'
        assert view.kind.items == ['Увесь документ', 'Діапазон позицій джерела включно', 'Один розділ EPUB']
        assert view.selected.name == 'Джерела перекладу в заданому порядку; до 32'
        assert [button.name for button in view.buttons.values()] == [
            'Шукати за назвами', 'Попередні книги', 'Наступні книги',
            'Додати вибраний документ або діапазон', 'Видалити вибраний діапазон',
            'Перемістити вибране вгору', 'Перемістити вибране вниз', 'Підготувати точні джерела', 'Скасувати вибір']
        assert view.markdown.name == 'Профіль структури Markdown'
        assert view.status.value == 'Виберіть книги й додайте їх у потрібному порядку.'
    else:
        assert view.dialog.title == 'Choose translation documents and chapters'
        assert view.dialog.name == 'Translation document selection'
        assert view.filter.name == 'Literal title filter; blank shows all available books'
        assert view.kind.items == ['Whole document', 'Inclusive source-location range', 'One actual EPUB chapter']
        assert view.buttons['prepare'].name == 'Capture exact sources'
        assert view.status.value == 'Choose books and add them in the intended order.'
    assert view.dialog.escape_id == view.wx.ID_CLOSE
    assert not view.buttons['prepare'].enabled and view.buttons['close'].enabled
    assert all('&' not in widget.name for widget in widgets)
    def label_for(field):
        label = widgets[widgets.index(field) - 1]
        assert isinstance(label, view.wx.StaticText)
        return label.label
    assert_picker_captions(view, label_for, language)
    assert view.status.style & view.wx.TE_MULTILINE and view.status.style & view.wx.TE_READONLY
    assert view.result is None and not view.frame.jobs
    view.close()
    assert view.cancel.is_set() and not view.alive


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_localized_selection_keeps_exact_source_title_kind_range_and_capture(source_picker, language):
    view, app, workspace, widgets = source_picker(language)
    title = 'Whole document {title} & оригінал'
    book = app.add_text(workspace, title, 'First.\fДругий & second.\fТретій {last}.')
    # An existing picker retains its owner's language even if the frame setting changes.
    view.frame.ui_language = 'uk' if language == 'en' else 'en'
    view.load(None, [])
    assert title in view.books.items[0]
    assert view.rows[0].edition_id == book['edition']
    assert view.status.value == (
        'Видань на цій сторінці: 1. Кінець поточного переліку назв.' if language == 'uk' else
        '1 editions on this page. End of the current title selection.')
    view.kind.SetSelection(1)
    view.first.ChangeValue('2')
    view.last.ChangeValue('3')
    view.add()
    assert view.selections[0]['title'] == title
    assert view.selections[0]['kind'] == 'range'
    assert view.selections[0]['first'] == 2 and view.selections[0]['last'] == 3
    range_caption = 'Позиції джерела 2–3' if language == 'uk' else 'Source locations 2–3'
    assert view.selected.items == [f'1. {title} — {range_caption}']
    view.capture()
    assert view.dialog.modal_result == view.wx.ID_OK and not view.alive
    item, = view.result['documents']
    assert item['title'] == title and item['kind'] == 'range'
    assert source_text(view.result) == 'Другий & second.\n\nТретій {last}.'
    assert item['context']['source_anchor']['quotation_authority'] is False
    assert view.frame.jobs == (
        ['Завантаження джерел перекладу', 'Підготовка точних джерел перекладу в заданому порядку']
        if language == 'uk' else
        ['Loading translation source choices', 'Capturing exact ordered translation sources'])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('first,last', [('two', '3'), ('2', ''), ('3', '2')])
def test_invalid_source_range_has_actionable_localized_feedback(source_picker, language, first, last):
    view, app, workspace, widgets = source_picker(language)
    app.add_text(workspace, 'Original', 'Exact source.')
    view.load(None, [])
    view.kind.SetSelection(1)
    view.first.ChangeValue(first)
    view.last.ChangeValue(last)
    view.add()
    assert not view.selections and not view.busy and view.result is None
    if (first, last) == ('3', '2'):
        assert view.status.value == (
            'Укажіть діапазон позицій джерела з додатними номерами, включно з обома межами.'
            if language == 'uk' else 'Choose a positive inclusive source-location range.')
    else:
        assert view.status.value == (
            'Введіть цілі номери позицій для вибраного діапазону або розділу.' if language == 'uk' else
            'Enter whole-number source positions for the selected range or chapter.')
    assert len(view.frame.jobs) == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_owned_feedback_is_localized_and_external_error_payload_stays_literal(source_picker, language, monkeypatch):
    view, app, workspace, widgets = source_picker(language)
    view.frame.active = ('another-workspace', None)
    view.capture()
    assert view.status.value == (
        'Бібліотека джерел змінилася. Відкрийте вибір документів ще раз.' if language == 'uk' else
        'The source library changed. Open document selection again.')
    assert not view.result and not view.frame.jobs
    view.frame.active = (workspace, None)
    payload = 'Choose translation documents and chapters'
    def failed_browse(*args, **kwargs):
        raise RuntimeError(payload)
    monkeypatch.setattr(app, 'browse', failed_browse)
    view.load(None, [])
    assert view.status.value == payload
    assert not view.busy and view.alive


def test_ukrainian_open_admission_requires_an_active_library(source_picker):
    view, app, workspace, widgets = source_picker('uk')
    view.frame.active = None
    with pytest.raises(ValueError, match='Відкрийте бібліотеку й завершіть поточну дію'):
        TranslationSourcesDialog(view.frame, view.frame)


# Retain the independently authored e538 label/structure predicates alongside
# the receiver's exact external-error and source-admission checks above.
TITLE = 'Книжка {title} & Source'
SOURCE = 'Точний {source} & first.\fДругий & second.\fТретій {last}.'


@pytest.fixture
def source_view(tmp_path, monkeypatch):
    wx = native_double()
    wx.LB_SINGLE = 1 << 29
    monkeypatch.setitem(sys.modules, 'wx', wx)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source language')
    app.add_text(workspace, TITLE, SOURCE)

    def create(language):
        frame = SimpleNamespace(library=app, active=(workspace, None),
            ui_language=language, working=False, busy=False, _closing=False,
            cancel_event=Event(), jobs=[])

        def run_job(label, operation, *, done, failed):
            frame.jobs.append(label)
            try:
                result = operation()
            except Exception as error:
                failed(error)
            else:
                done(result)
            return True

        frame.run_job = run_job
        return TranslationSourcesDialog(frame, frame), wx

    return create


@pytest.mark.parametrize('language,title,spoken_name,filter_name,selection_kinds,capture_name', [
    ('en', 'Choose translation documents and chapters', 'Translation document selection',
     'Literal title filter; blank shows all available books',
     ['Whole document', 'Inclusive source-location range', 'One actual EPUB chapter'],
     'Capture exact sources'),
    ('uk', 'Вибір документів і розділів для перекладу', 'Вибір джерел перекладу',
     'Дослівний фільтр назв; порожнє поле показує всі доступні книги',
     ['Увесь документ', 'Діапазон позицій джерела включно', 'Один розділ EPUB'],
     'Підготувати точні джерела'),
])
def test_native_constructor_labels_and_spoken_names_use_the_owner_language(
        source_view, language, title, spoken_name, filter_name, selection_kinds, capture_name):
    view, wx = source_view(language)
    assert view.dialog.title == title and view.dialog.name == spoken_name
    assert view.filter.name == filter_name and view.kind.items == selection_kinds
    assert view.buttons['prepare'].name == capture_name
    def label_for(field):
        siblings = field.parent.children
        previous = siblings[siblings.index(field) - 1]
        assert previous.kind == 'StaticText'
        return previous.label
    assert_picker_captions(view, label_for, language)
    assert view.status.style & wx.TE_MULTILINE and view.status.style & wx.TE_READONLY
    assert view.dialog.escape == wx.ID_CLOSE
    assert view.result is None and not view.frame.jobs
    view.close()
    assert view.cancel.is_set() and not view.alive


@pytest.mark.parametrize('language,range_word,loading,capturing', [
    ('en', 'Source locations 2–3', 'Loading translation source choices',
     'Capturing exact ordered translation sources'),
    ('uk', 'Позиції джерела 2–3', 'Завантаження джерел перекладу',
     'Підготовка точних джерел перекладу в заданому порядку'),
])
def test_localized_ordered_selection_preserves_actual_source_and_capture_contract(
        source_view, language, range_word, loading, capturing):
    view, wx = source_view(language)
    # Changing the frame setting does not mix languages inside an existing dialog.
    view.frame.ui_language = 'uk' if language == 'en' else 'en'
    view.load(None, [])
    assert view.frame.jobs == [loading]
    assert TITLE in view.books.items[0]
    assert view.status.value == ('1 editions on this page. End of the current title selection.'
        if language == 'en' else 'Видань на цій сторінці: 1. Кінець поточного переліку назв.')
    view.kind.SetSelection(1)
    view.first.ChangeValue('2')
    view.last.ChangeValue('3')
    view.add()
    assert view.selected.items == [f'1. {TITLE} — {range_word}']
    assert view.selections[0]['first'] == 2 and view.selections[0]['last'] == 3
    assert view.selections[0]['title'] == TITLE and view.selections[0]['kind'] == 'range'
    view.capture()
    assert view.frame.jobs == [loading, capturing]
    assert wx.dialog_result == wx.ID_OK and not view.alive
    assert source_text(view.result) == 'Другий & second.\n\nТретій {last}.'
    document, = view.result['documents']
    assert document['kind'] == 'range' and document['title'] == TITLE
    assert document['context']['source_anchor']['quotation_authority'] is False


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('first,last', [('word', '3'), ('2', ''), ('3', '2')])
def test_invalid_range_has_localized_actionable_feedback_without_selecting_a_source(
        source_view, language, first, last):
    view, wx = source_view(language)
    view.load(None, [])
    view.kind.SetSelection(1)
    view.first.ChangeValue(first)
    view.last.ChangeValue(last)
    view.add()
    assert not view.selections and view.result is None
    if first == 'word' or not last:
        expected = ('Enter whole-number source positions for the selected range or chapter.' if language == 'en'
            else 'Введіть цілі номери позицій для вибраного діапазону або розділу.')
    else:
        expected = ('Choose a positive inclusive source-location range.' if language == 'en'
            else 'Укажіть діапазон позицій джерела з додатними номерами, включно з обома межами.')
    assert view.status.value == expected


def test_ukrainian_selection_errors_and_unknown_diagnostic_preserve_literal_values(source_view):
    view, wx = source_view('uk')
    diagnostic = 'Source {title} & unknown diagnostic'
    view.say(ValueError(diagnostic))
    assert view.status.value == diagnostic
    view.load(None, [])
    view.add()
    assert view.selected.items == [f'1. {TITLE} — Увесь документ']
    assert view.selections[0]['kind'] == 'document'
    view.frame.active = ('different-workspace', None)
    view.capture()
    assert view.result is None and view.alive
    assert view.status.value == 'Бібліотека джерел змінилася. Відкрийте вибір документів ще раз.'


def test_ukrainian_open_admission_explains_the_required_next_step(source_view):
    view, wx = source_view('uk')
    view.frame.active = None
    with pytest.raises(ValueError, match='Відкрийте бібліотеку й завершіть поточну дію'):
        TranslationSourcesDialog(view.frame, view.frame)
