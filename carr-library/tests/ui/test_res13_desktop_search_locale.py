"""Real desktop handlers and caption inheritance; no native wx/NVDA claim."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.search.pagination import SearchPage
from carr_library.ui.scope_bindings import scope_labels
from carr_library.ui.search_labels import search_caption
from carr_library.ui.search_model import Hit
from tests.ui.test_desktop_query_jobs import handlers, panel


def current_hit(panel, language):
    panel.frame.ui_language = language
    hit = Hit('library', 'ref{literal}', 'revision-original', 'Title {literal} & Джерело',
              'Author', 'Edition', 'Page {original}', 'Copied quote {source} & оригінал\r\nLine 2',
              'Citation {literal} & original', True, 'Retrieval information')
    panel.model.replace('library', [hit])
    panel.selected = Mock(return_value=hit)
    return hit


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_completed_page_translates_templates_and_preserves_raw_notes(panel, language):
    hit = current_hit(panel, language)
    note = 'Copied quote {diagnostic} & untranslated'
    ordering = 'Search results {ordering} & original'
    def search(*args, on_status, **kwargs):
        on_status(note)
        return SearchPage((hit,), 'next-source-token', 17, 23, ordering)
    panel.frame.library.search_page.side_effect = search
    panel.on_search(None)
    title, operation, complete = panel.frame.run_job.call_args.args
    assert title == ('Пошук у вибраній бібліотеці' if language == 'uk' else 'Searching the selected library')
    panel.frame.library.search_page.assert_not_called()
    complete(operation())
    call = panel.frame.library.search_page.call_args
    assert call.args == ('library', 'history')
    assert call.kwargs['mode'] == 'semantic' and call.kwargs['result_mode'] == 'short'
    assert call.kwargs['authorized_topic'] == 'topic' and call.kwargs['collection'] is None
    status = panel.status.ChangeValue.call_args.args[0]
    prefix = ('Сторінка пошуку 1: результатів — 1. Перевірено сегментів джерел: 17; '
              'видань у каталозі цього пошуку: 23. ' if language == 'uk' else
              'Search page 1: 1 results. Inspected 17 source segments; the catalog scope contains 23 editions. ')
    assert status.startswith(prefix)
    assert ordering in status and note in status
    assert ('Можуть залишатися інші джерела' if language == 'uk' else 'More sources may remain') in status
    assert panel.model.hit(0).quote == hit.quote and panel.results[hit.ref] is hit
    panel.grid.focus_row.assert_called_once_with(0)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_failed_page_keeps_the_raw_exception_and_navigation_scope(panel, language):
    panel.frame.ui_language = language
    panel.on_search(None)
    failure = ValueError('Copied quote {error} & original')
    panel.frame.run_job.call_args.kwargs['failed'](failure)
    panel.status.ChangeValue.assert_called_once_with(
        ('Не вдалося завантажити сторінку пошуку: ' if language == 'uk' else 'Search page failed: ') + str(failure))
    panel.status.SetFocus.assert_called_once_with()
    assert panel._navigation().number == 0


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_collection_projection_keeps_values_and_selected_identity(panel, language):
    panel.frame.ui_language = language
    panel.collection_ids = [None, 'retained-id']
    panel.collection.GetSelection.return_value = 1
    literal = 'All books in this library {name} & original'
    panel.frame.library.collections = Mock(return_value=(('other-id', 'Title'), ('retained-id', literal)))
    panel.refresh_collections()
    expected = (['Усі книжки цієї бібліотеки', 'Колекція: Title', 'Колекція: ' + literal] if language == 'uk'
                else ['All books in this library', 'Collection: Title', 'Collection: ' + literal])
    panel.collection.SetItems.assert_called_once_with(expected)
    panel.collection.SetSelection.assert_called_once_with(2)
    assert panel.collection_ids == [None, 'other-id', 'retained-id']
    panel.frame.library.collections.assert_called_once_with('library')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('field', ['quote', 'citation'])
@pytest.mark.parametrize('persisted', [True, False])
def test_copy_job_translates_status_but_keeps_verified_clipboard_value(panel, language, field, persisted):
    hit = current_hit(panel, language)
    wx = panel.copy.__func__.__globals__['wx']
    clipboard = Mock()
    clipboard.Open.return_value = clipboard.SetData.return_value = True
    clipboard.Flush.return_value = persisted
    wx.TheClipboard, wx.TextDataObject = clipboard, lambda value: value
    panel.verified_copy_service = Mock(return_value=getattr(hit, field))
    panel.copy(field)
    title, operation, complete = panel.frame.run_job.call_args.args
    assert title == ('Перевірка цитати для копіювання' if language == 'uk' else 'Verifying quotation for copy')
    clipboard.Open.assert_not_called()
    complete(operation())
    panel.verified_copy_service.assert_called_once_with(hit.workspace, hit.ref, hit.revision, field)
    clipboard.SetData.assert_called_once_with(getattr(hit, field))
    clipboard.Close.assert_called_once_with()
    message = ('Цитату скопійовано' if field == 'quote' else 'Бібліографічне посилання скопійовано') if language == 'uk' else 'Copied ' + field
    if not persisted:
        message += ('; вставте перед закриттям, оскільки доступність після виходу не підтверджено.' if language == 'uk'
                    else '; paste before closing because availability after exit is not confirmed.')
    panel.status.ChangeValue.assert_called_once_with(message)
    panel.status.SetFocus.assert_called_once_with()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('cancel', [False, True])
def test_topic_consent_keeps_literal_labels_and_exact_selected_id(panel, language, cancel):
    hit = current_hit(panel, language)
    env = panel.save_selected.__func__.__globals__
    env['scope_labels'] = scope_labels
    topics = (SimpleNamespace(id='topic-a', name='Title {literal} & original'),
              SimpleNamespace(id='topic-b', name='Title {literal} & original'))
    panel.frame.library.topics = Mock(return_value=topics)
    panel.frame.library.save_hit = Mock(return_value='evidence-original')
    panel.frame.active = ('library', None)
    panel.frame.evidence = Mock()
    panel.frame._dirty = Mock(return_value=False)
    dialog = env['wx'].SingleChoiceDialog.return_value
    dialog.ShowModal.return_value = 0 if cancel else env['wx'].ID_OK
    dialog.GetSelection.return_value = 1
    panel.save_selected(None)
    call = env['wx'].SingleChoiceDialog.call_args
    assert call is not None, 'The handler must reach the actual topic consent dialog.'
    assert call.args[:3] == (panel,
        'Виберіть тему дослідження для цієї цитати.' if language == 'uk' else 'Choose the research topic for this quotation.',
        'Зберегти цитату' if language == 'uk' else 'Save quotation')
    assert call.args[3] == [topic.name + (' (бібліотека library; тема ' if language == 'uk' else ' (library library; topic ') + topic.id + ')' for topic in topics]
    dialog.Destroy.assert_called_once_with()
    if cancel:
        panel.frame.run_job.assert_not_called()
        panel.frame.library.save_hit.assert_not_called()
        return
    title, operation, complete = panel.frame.run_job.call_args.args
    assert title == ('Збереження перевіреної цитати' if language == 'uk' else 'Saving verified quotation')
    complete(operation())
    panel.frame.library.save_hit.assert_called_once_with(hit.workspace, 'topic-b', hit.ref, hit.revision,
        authorized_topic='topic', cancelled=panel.frame.cancel_event.is_set)
    panel.frame.evidence.refresh.assert_called_once_with(evidence_id='evidence-original')
    panel.status.ChangeValue.assert_called_once_with(
        'Цитату збережено. Відкрийте її тему, щоб додати дослідницькі нотатки.' if language == 'uk'
        else 'Quotation saved. Open its topic to add research notes.')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('index', [-1, 2, True, 1.0, None])
def test_invalid_topic_selection_reports_localized_refusal_without_saving(panel, language, index):
    hit = current_hit(panel, language)
    env = panel.save_selected.__func__.__globals__
    env['scope_labels'] = scope_labels
    panel.frame.library.topics = Mock(return_value=(
        SimpleNamespace(id='topic-a', name='Original topic A'),
        SimpleNamespace(id='topic-b', name='Original topic B')))
    panel.frame.library.save_hit = Mock()
    panel.frame.active = ('library', None)
    panel.frame.evidence = Mock()
    dialog = env['wx'].SingleChoiceDialog.return_value
    dialog.ShowModal.return_value = env['wx'].ID_OK
    dialog.GetSelection.return_value = index

    panel.save_selected(None)

    env['wx'].SingleChoiceDialog.assert_called_once()
    dialog.GetSelection.assert_called_once_with()
    dialog.Destroy.assert_called_once_with()
    panel.frame.run_job.assert_not_called()
    panel.frame.library.save_hit.assert_not_called()
    panel.frame.evidence.refresh.assert_not_called()
    panel.status.ChangeValue.assert_called_once_with(
        'Цитату не збережено: Виберіть тему дослідження для цієї цитати.' if language == 'uk'
        else 'Quotation not saved: Choose the research topic for this quotation.')
    panel.status.SetFocus.assert_called_once_with()
    assert panel.model.hit(0) is hit


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_scope_label_translator_preserves_names_and_identity_order(language):
    rows = [('library{raw}', 'first', 'Title'), ('library{raw}', 'second', 'Title'),
            ('library{raw}', 'first', 'Title')]
    original = list(rows)
    labels = scope_labels(rows, translate=lambda text, **values: search_caption(text, language).format(**values))
    assert rows == original
    assert labels == ([
        'Title (бібліотека library{raw}; тема first)',
        'Title (бібліотека library{raw}; тема second)',
        'Title (бібліотека library{raw}; тема first) (варіант 2)',
    ] if language == 'uk' else [
        'Title (library library{raw}; topic first)',
        'Title (library library{raw}; topic second)',
        'Title (library library{raw}; topic first) (choice 2)',
    ])
    assert len(set(labels)) == len(rows)
