"""Source-picker language and real retained-source handoff; wx is a test double.

These checks do not claim a native Windows or NVDA run.
"""
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant.translation_structure import source_text
from carr_library.ui.translation_sources import TranslationSourcesDialog
from tests.ui.test_remaining_dialog_locale import native_double, preceding_label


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
    ('uk', 'Вибір документів і розділів для перекладу', 'Вибір документів для перекладу',
     'Точний текст для пошуку в назвах; порожнє поле показує всі доступні книжки',
     ['Увесь документ', 'Діапазон позицій у джерелі, включно з межами', 'Один розділ EPUB'],
     'Підготувати точні джерела'),
])
def test_native_constructor_labels_and_spoken_names_use_the_owner_language(
        source_view, language, title, spoken_name, filter_name, selection_kinds, capture_name):
    view, wx = source_view(language)
    assert view.dialog.title == title and view.dialog.name == spoken_name
    assert view.filter.name == filter_name and view.kind.items == selection_kinds
    assert view.buttons['prepare'].name == view.buttons['prepare'].label == capture_name
    for field in (view.filter, view.books, view.kind, view.first, view.last, view.selected, view.status):
        preceding_label(field)
    assert all(button.name and button.name == button.label for button in view.buttons.values())
    assert view.status.style & wx.TE_MULTILINE and view.status.style & wx.TE_READONLY
    assert view.dialog.escape == wx.ID_CLOSE
    assert view.result is None and not view.frame.jobs
    view.close()
    assert view.cancel.is_set() and not view.alive


@pytest.mark.parametrize('language,range_word,loading,capturing', [
    ('en', 'range', 'Loading translation source choices', 'Capturing exact ordered translation sources'),
    ('uk', 'діапазон', 'Завантаження джерел для вибору перекладу', 'Підготовка точних джерел у порядку перекладу'),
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
        if language == 'en' else 'Видань на цій сторінці: 1. Це остання сторінка поточного пошуку.')
    view.kind.SetSelection(1)
    view.first.ChangeValue('2')
    view.last.ChangeValue('3')
    view.add()
    assert view.selected.items == [f'1. {TITLE} — {range_word} — 2..3']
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
    assert view.status.value == ('Choose a positive inclusive source-location range.' if language == 'en'
        else 'Укажіть додатні цілі номери позицій; кінцева позиція має бути не меншою за початкову.')


def test_ukrainian_selection_errors_and_unknown_diagnostic_preserve_literal_values(source_view):
    view, wx = source_view('uk')
    diagnostic = 'Source {title} & unknown diagnostic'
    view.say(ValueError(diagnostic))
    assert view.status.value == diagnostic
    view.load(None, [])
    view.add()
    assert view.selected.items == [f'1. {TITLE} — документ — 1..кінець']
    view.frame.active = ('different-workspace', None)
    view.capture()
    assert view.result is None and view.alive
    assert view.status.value == 'Бібліотека джерел змінилася. Відкрийте вибір документів знову.'


def test_ukrainian_open_admission_explains_the_required_next_step(source_view):
    view, wx = source_view('uk')
    view.frame.active = None
    with pytest.raises(ValueError, match='Відкрийте бібліотеку й завершіть поточну операцію'):
        TranslationSourcesDialog(view.frame, view.frame)
