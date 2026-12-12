"""Exercise the ordinary source picker in both supported interface languages.

Widgets are controlled here; exact source capture still uses the real library.
This does not claim native Windows or NVDA execution.
"""
from copy import deepcopy
import sys
from threading import Event
from types import ModuleType, SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant.translation_structure import source_text
from carr_library.ui.translation_sources import TranslationSourcesDialog


@pytest.fixture
def source_picker(tmp_path, monkeypatch):
    wx = ModuleType('wx')
    for index, name in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL',
            'HORIZONTAL', 'ALL', 'EXPAND', 'LB_SINGLE', 'TE_READONLY', 'TE_MULTILINE',
            'ID_CLOSE', 'ID_ANY', 'ID_OK', 'EVT_BUTTON', 'EVT_CLOSE')):
        setattr(wx, name, 1 << index)

    class Widget:
        def __init__(self, *args, **kwargs):
            self.parent = args[0] if args else None
            self.title = kwargs.get('title', '')
            self.label = kwargs.get('label', '')
            self.value = kwargs.get('value', '')
            self.items = list(kwargs.get('choices', ()))
            self.name, self.selection, self.enabled = '', -1, True
            self.bindings, self.modal_result = {}, None
        def SetName(self, value): self.name = value
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): self.escape_id = value
        def Add(self, *args): pass
        def Bind(self, event, callback): self.bindings[event] = callback
        def Enable(self, value=True): self.enabled = bool(value)
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value
        def SetItems(self, items): self.items = list(items)
        def GetSelection(self): return self.selection
        def SetSelection(self, index): self.selection = index
        def EndModal(self, value): self.modal_result = value
        def GetParent(self): return self.parent

    for name in ('Dialog', 'BoxSizer', 'WrapSizer', 'StaticText', 'TextCtrl', 'ListBox',
                 'Choice', 'CheckBox', 'Button'):
        setattr(wx, name, Widget)
    monkeypatch.setitem(sys.modules, 'wx', wx)

    def create(language):
        app = LibraryApp(tmp_path / language)
        workspace = app.create_workspace('Source {workspace} & literal')
        frame = SimpleNamespace(library=app, active=(workspace, None), ui_language=language,
            working=False, busy=False, _closing=False, cancel_event=Event(), jobs=[])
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
        view = TranslationSourcesDialog(frame, frame)
        view.markdown.value = False
        return view, app, workspace, frame
    return create


@pytest.mark.parametrize('language,title,name,filter_name,choices,capture,initial', [
    ('en', 'Choose translation documents and chapters', 'Translation document selection',
     'Literal title filter; blank shows all available books',
     ['Whole document', 'Inclusive source-location range', 'One actual EPUB chapter'],
     'Capture exact sources', 'Choose books and add them in the intended order.'),
    ('uk', 'Вибір документів і розділів для перекладу', 'Вибір джерел перекладу',
     'Дослівний фільтр назв; порожнє поле показує всі доступні книги',
     ['Увесь документ', 'Діапазон позицій джерела включно', 'Один розділ EPUB'],
     'Підготувати точні джерела', 'Виберіть книги й додайте їх у потрібному порядку.'),
])
def test_ordinary_picker_uses_selected_interface_language(
        source_picker, language, title, name, filter_name, choices, capture, initial):
    view, app, workspace, frame = source_picker(language)
    assert view.dialog.title == title
    assert view.dialog.name == name
    assert view.filter.name == filter_name
    assert view.kind.items == choices
    assert view.buttons['prepare'].label == ('&Capture exact sources' if language == 'en'
                                             else 'Підготувати точні джерела (&C)')
    assert view.buttons['prepare'].name == capture
    assert view.status.value == initial
    assert view.dialog.escape_id == view.wx.ID_CLOSE
    assert frame.jobs == []


def test_ukrainian_picker_preserves_literal_titles_and_exact_source_capture(source_picker):
    view, app, workspace, frame = source_picker('uk')
    title = 'Whole document {count} & Власна назва'
    app.add_text(workspace, title, 'Перший.\fSecond {target} & literal.\fТретій.')
    view.load(None, [])
    assert title in view.books.items[0]
    assert view.status.value == 'Видань на цій сторінці: 1. Кінець поточного переліку назв.'
    assert frame.jobs == ['Завантаження джерел перекладу']
    view.kind.SetSelection(1)
    view.first.value, view.last.value = '2', '3'
    view.add()
    saved = deepcopy(view.selections)
    assert saved[0]['title'] == title and saved[0]['kind'] == 'range'
    assert (saved[0]['first'], saved[0]['last']) == (2, 3)
    assert title in view.selected.items[0]
    assert view.selected.items[0] == f'1. {title} — Позиції джерела 2–3'
    view.capture()
    assert view.selections == saved
    assert view.result['documents'][0]['title'] == title
    assert view.result['documents'][0]['kind'] == 'range'
    assert source_text(view.result) == 'Second {target} & literal.\n\nТретій.'
    assert frame.jobs[-1] == 'Підготовка точних джерел перекладу в заданому порядку'
    assert view.dialog.modal_result == view.wx.ID_OK


def test_ukrainian_picker_localizes_recoverable_errors_but_keeps_unknown_details(source_picker):
    view, app, workspace, frame = source_picker('uk')
    view.add()
    assert view.status.value == 'Виберіть доступну книгу; у пакеті може бути до 32 документів.'
    diagnostic = 'Unknown source {title} & literal Ångström'
    view.say(ValueError(diagnostic))
    assert view.status.value == diagnostic
    assert frame.jobs == [] and view.selections == []


def test_ukrainian_source_page_status_and_selection_order_do_not_modify_source_data(source_picker):
    view, app, workspace, frame = source_picker('uk')
    rows = [SimpleNamespace(title=f'Exact {{title}} & {i}', authors=('Raw {author}',),
                            edition_id=f'edition-{i}') for i in range(51)]
    app.browse = lambda *args, **kwargs: rows
    view.load(None, [])
    assert len(view.rows) == 50 and view.has_next
    assert view.status.value == 'Видань на цій сторінці: 50. Є ще книги.'
    view.add()
    view.books.SetSelection(1)
    view.add()
    view.selected.SetSelection(1)
    view.move(-1)
    assert [row['edition'] for row in view.selections] == ['edition-1', 'edition-0']
    assert [row['title'] for row in view.selections] == ['Exact {title} & 1', 'Exact {title} & 0']
    assert all(row['kind'] == 'document' and row['last'] is None for row in view.selections)
    assert view.selected.items[0] == '1. Exact {title} & 1 — Увесь документ'

@pytest.mark.parametrize('language,loading,capturing', [
    ('en', 'Loading translation source choices…', 'Capturing exact ordered translation sources…'),
    ('uk', 'Завантаження джерел перекладу…', 'Підготовка точних джерел перекладу в заданому порядку…'),
])
def test_pending_picker_worker_has_readable_localized_status(
        source_picker, language, loading, capturing):
    view, app, workspace, frame = source_picker(language)
    app.add_text(workspace, 'Exact title', 'First.\fSecond.')
    pending = []

    def queue(label, operation, *, done, failed):
        pending.append((operation, done, failed))
        return True

    frame.run_job = queue
    view.load(None, [])
    assert view.busy and view.status.value == loading
    assert view.status.enabled and view.buttons['close'].enabled
    assert not view.filter.enabled and not view.buttons['prepare'].enabled
    operation, done, failed = pending.pop()
    done(operation())
    assert not view.busy and view.status.value != loading
    assert view.filter.enabled and view.buttons['add'].enabled
    view.add()

    view.capture()
    assert view.busy and view.status.value == capturing
    assert view.status.enabled and view.buttons['close'].enabled
    assert not view.selected.enabled and not view.buttons['prepare'].enabled
    operation, done, failed = pending.pop()
    failed(ValueError('Literal diagnostic {source}'))
    assert not view.busy and view.status.value == 'Literal diagnostic {source}'
    assert view.buttons['prepare'].enabled

    # A closed dialog must never announce a delayed completion as success.
    view.capture()
    operation, done, failed = pending.pop()
    view.close()
    assert view.dialog.modal_result == view.wx.ID_CLOSE
    done({'documents': []})
    assert view.result is None and view.status.value == capturing
