"""Real notebook-search handlers and worker threads; controlled native controls.

These assertions do not claim native focus or NVDA acceptance.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import importlib.util
from pathlib import Path
from queue import Queue
import sys
from threading import Event, get_ident
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.research.anchored_export import SavedEvidence


class Control:
    def __init__(self, value=''):
        self.value, self.items, self.index = value, [], -1
        self.enabled, self.focused = True, False
    def GetValue(self): return self.value
    def SetValue(self, value): self.value = value
    def GetSelection(self): return self.index
    def SetSelection(self, index): self.index = index
    def Append(self, value): self.items.append(value)
    def Clear(self): self.items.clear(); self.index = -1
    def Enable(self, value=True): self.enabled = value
    def Disable(self): self.enabled = False
    def SetFocus(self): self.focused = True


class Widget(Control):
    """Only the native widget boundary is controlled; dialog methods stay real."""
    modal_hook = None

    def __init__(self, parent=None, *args, **kwargs):
        super().__init__(kwargs.get('value', ''))
        self.parent = parent
        self.label = kwargs.get('label', args[1] if len(args) > 1 else '')
        self.title = kwargs.get('title', '')
        self.items = list(kwargs.get('choices', ()))
        self.name, self.bindings = '', {}
        self.modal, self.destroyed = False, False
        self.children = []
        if isinstance(parent, Widget):
            parent.children.append(self)

    def SetName(self, value): self.name = value
    def GetLabel(self): return self.label
    def GetParent(self): return self.parent
    def Bind(self, event, handler): self.bindings[event] = handler
    def Wrap(self, value): pass
    def Add(self, *args): pass
    def AddGrowableCol(self, *args): pass
    def SetSizer(self, *args): pass
    def SetMinSize(self, *args): pass
    def SetEscapeId(self, value): self.escape = value
    def SetDefault(self): self.default = True
    def IsModal(self): return self.modal
    def EndModal(self, value): self.modal_result = value; self.modal = False
    def Hide(self): self.hidden = True
    def Destroy(self): self.destroyed = True
    def ShowModal(self):
        self.modal = True
        type(self).modal_hook(self)
        return self.modal_result


@pytest.fixture
def ui():
    pending = Queue()
    clipboard = Mock()
    clipboard.Open.return_value = clipboard.SetData.return_value = clipboard.Flush.return_value = True
    wx = SimpleNamespace(Dialog=Widget, ID_OK=1, ID_CANCEL=2, TheClipboard=clipboard,
        TextDataObject=lambda text: text, CallAfter=lambda fn, *args: pending.put((fn, args)),
        CallLater=lambda delay, fn, *args: pending.put((fn, args)))
    for name in ('BoxSizer', 'StaticText', 'FlexGridSizer', 'TextCtrl', 'Choice',
                 'CheckBox', 'Button', 'ListBox'):
        setattr(wx, name, Widget)
    for index, name in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
        'TE_PROCESS_ENTER', 'TE_MULTILINE', 'TE_READONLY', 'ALIGN_CENTER_VERTICAL', 'LEFT', 'RIGHT',
        'TOP', 'BOTTOM', 'ALL', 'EXPAND', 'LB_SINGLE', 'EVT_BUTTON', 'EVT_TEXT_ENTER', 'EVT_LISTBOX',
        'EVT_CHOICE', 'EVT_CLOSE', 'EVT_WINDOW_DESTROY', 'EVT_TEXT', 'EVT_CHECKBOX')):
        setattr(wx, name, 1 << (index + 2))
    path = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/notebook_search.py'
    spec = importlib.util.spec_from_file_location('carr_library.ui._notebook_search_test', path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'wx': wx}):
        spec.loader.exec_module(module)
    return module, pending, clipboard


def hit(topic='topic', identity='same-id', *, archived=False, note='A separate research note.'):
    source = Identity('library', 'edition', 'a' * 64, 'revision')
    metadata = Metadata('Synthetic author', 'Source title')
    first = make_anchor(source, Locator('physical_page', 2), 'First exact page.',
                        0, len('First exact page.'), metadata, text_verified=True)
    second = make_anchor(source, Locator('physical_page', 3), 'Second exact page.',
                         0, 12, metadata, text_verified=True)
    row = SavedEvidence(topic, identity, first, note, (first, second))
    return SimpleNamespace(evidence=row, topic_path=('Parent', topic), tags=('History',),
                           archived=archived, matched_fields=('quote', 'note'))


def result(*hits, total=None, truncated=False):
    return SimpleNamespace(hits=hits, total_matches=len(hits) if total is None else total,
                           evidence_scanned=75, topics_scanned=3, truncated=truncated)


@pytest.fixture
def dialog(ui):
    module, pending, _ = ui
    value = object.__new__(module.NotebookSearchDialog)
    value.library = SimpleNamespace(search_notebook=Mock(return_value=result(hit())),
                                    get_notebook_hit=Mock(return_value=hit()))
    value.frame = SimpleNamespace(library=value.library, active=('library', None), _closing=False)
    value.tr = module.dialog_translator(value.frame, module._UK)
    value.workspace, value.hits, value.open_target = 'library', (), None
    value._closed = value._busy = False
    value._epoch, value._cancel, value._future = 0, Event(), None
    value._executor = ThreadPoolExecutor(max_workers=1)
    for name in ('query', 'field', 'tag', 'archived', 'search', 'cancel', 'items', 'parts',
                 'quote', 'citation', 'note', 'status', 'copy', 'open'):
        setattr(value, name, Control())
    value.query.value = 'page'
    value.archived.value = False
    value.field.index = 0
    value.IsModal, value.EndModal, value.Hide = Mock(return_value=True), Mock(), Mock()
    yield value
    value.shutdown()
    value._executor.shutdown(wait=True, cancel_futures=True)


def finish(dialog, ui):
    dialog._future.exception(timeout=5)
    function, args = ui[1].get(timeout=5)
    function(*args)


def test_search_runs_in_worker_and_reports_honest_count_and_truncation(dialog, ui):
    thread = get_ident()
    def search(workspace, query, **options):
        assert get_ident() != thread
        assert workspace == 'library' and query == 'page'
        assert options['field'] == 'both' and options['tag'] is None
        assert options['include_archived'] is False and options['limit'] == 50
        assert options['timeout'] == 60 and not options['cancelled']()
        return result(hit(), total=60, truncated=True)
    dialog.library.search_notebook.side_effect = search
    dialog.on_search()
    assert dialog._busy and dialog.cancel.enabled and not dialog.search.enabled
    assert dialog.items.items == []
    finish(dialog, ui)
    assert not dialog._busy and not dialog.cancel.enabled
    assert 'Showing 1 of 60' in dialog.status.value
    assert '75 saved items in 3 topics' in dialog.status.value
    assert 'result limit' in dialog.status.value
    assert dialog.status.focused


def test_empty_query_requires_exact_tag_and_tag_only_is_explicit(dialog, ui):
    dialog.query.value = ''
    dialog.on_search()
    dialog.library.search_notebook.assert_not_called()
    assert 'Enter search words or an exact tag' in dialog.status.value
    dialog.tag.value = 'History'
    dialog.on_search()
    finish(dialog, ui)
    assert dialog.library.search_notebook.call_args.args == ('library', '')
    assert dialog.library.search_notebook.call_args.kwargs['tag'] == 'History'


def test_duplicate_evidence_ids_in_different_topics_are_distinct_results(dialog):
    dialog.show_results(result(hit('first'), hit('second')))
    assert len(dialog.items.items) == 2
    assert 'Topic: Parent / first' in dialog.items.items[0]
    assert 'Topic: Parent / second' in dialog.items.items[1]
    assert 'Source:' in dialog.items.items[0] and 'Matched quotation and note' in dialog.items.items[0]


def test_multi_page_quotes_citations_and_research_note_remain_separate(dialog):
    selected = hit()
    dialog.show_results(result(selected))
    assert dialog.quote.value == selected.evidence.anchors[0].quote
    assert 'PDF page 2' in dialog.citation.value
    dialog.parts.index = 1
    dialog.show_part()
    assert dialog.quote.value == selected.evidence.anchors[1].quote
    assert 'PDF page 3' in dialog.citation.value and 'PDF page 2' not in dialog.citation.value
    assert dialog.note.value == selected.evidence.note


def test_copy_freshly_verifies_composite_identity_and_never_copies_note(dialog, ui):
    selected = hit('chosen-topic')
    dialog.show_results(result(selected))
    fresh = SimpleNamespace(**{**vars(selected), 'matched_fields': ()})
    dialog.library.get_notebook_hit.return_value = fresh
    dialog.verify_selected('copy')
    ui[2].Open.assert_not_called()
    finish(dialog, ui)
    call = dialog.library.get_notebook_hit.call_args
    assert call.args == ('library', 'chosen-topic', 'same-id')
    assert call.kwargs['include_archived'] is False
    payload = ui[2].SetData.call_args.args[0]
    assert all(anchor.quote in payload for anchor in selected.evidence.anchors)
    assert 'PDF page 2' in payload and 'PDF page 3' in payload
    assert selected.evidence.note not in payload
    assert dialog.status.focused


@pytest.mark.parametrize('changed', ['source', 'note', 'selection'])
def test_stale_verification_or_selection_clears_untrusted_details(dialog, ui, changed):
    first, second = hit('first'), hit('second')
    dialog.show_results(result(first, second))
    if changed == 'source':
        dialog.library.get_notebook_hit.side_effect = ValueError('Retained source checksum mismatch.')
    elif changed == 'note':
        dialog.library.get_notebook_hit.return_value = hit('first', note='Saved elsewhere.')
    else:
        dialog.library.get_notebook_hit.return_value = first
    dialog.verify_selected('copy')
    if changed == 'selection':
        dialog.items.index = 1
    finish(dialog, ui)
    ui[2].Open.assert_not_called()
    assert dialog.hits == () and dialog.quote.value == dialog.citation.value == ''
    assert dialog.status.focused


def test_archive_is_explicit_read_only_and_copy_reauthorizes_it(dialog, ui):
    selected = hit(archived=True)
    dialog.archived.value = True
    dialog.library.get_notebook_hit.return_value = selected
    dialog.show_results(result(selected))
    assert 'Archived topic, read only' in dialog.items.items[0]
    assert not dialog.open.enabled and dialog.copy.enabled
    dialog.verify_selected('open')
    dialog.library.get_notebook_hit.assert_not_called()
    dialog.verify_selected('copy')
    finish(dialog, ui)
    assert dialog.library.get_notebook_hit.call_args.kwargs['include_archived'] is True
    assert dialog.open_target is None


def test_cancelled_worker_has_no_late_results_and_keeps_modal_close_available(dialog, ui):
    started, release = Event(), Event()
    def search(*args, cancelled, **kwargs):
        started.set()
        assert release.wait(3)
        assert cancelled()
        return result(hit())
    dialog.library.search_notebook.side_effect = search
    dialog.on_search()
    assert started.wait(3)
    dialog.on_cancel()
    release.set()
    finish(dialog, ui)
    assert dialog.hits == () and not dialog._busy
    assert 'cancelled' in dialog.status.value
    ui[2].Open.assert_not_called()


def test_close_does_not_wait_for_worker_or_queue_late_controls(dialog, ui):
    started, release = Event(), Event()
    def search(*args, **kwargs):
        started.set()
        assert release.wait(3)
        return result(hit())
    dialog.library.search_notebook.side_effect = search
    dialog.on_search()
    assert started.wait(3)
    dialog.on_close()
    assert dialog._closed and dialog._cancel.is_set()
    dialog.EndModal.assert_called_once_with(ui[0].wx.ID_CANCEL)
    assert not dialog._future.done()
    release.set()
    dialog._future.result(timeout=3)
    assert ui[1].empty()


def test_scope_change_before_delivery_clears_results(dialog, ui):
    dialog.on_search()
    dialog.frame.active = ('other-library', None)
    finish(dialog, ui)
    assert not dialog.hits and dialog.quote.value == ''
    assert 'library changed' in dialog.status.value and dialog.status.focused


def test_open_uses_fresh_record_and_remembers_selected_source_part(dialog, ui):
    selected = hit()
    dialog.show_results(result(selected))
    dialog.parts.index = 1
    dialog.verify_selected('open')
    assert dialog.open_target is None
    finish(dialog, ui)
    assert dialog.open_target == (selected, 1)
    dialog.EndModal.assert_called_once_with(ui[0].wx.ID_OK)
    ui[2].Open.assert_not_called()


def test_refused_scope_switch_never_overwrites_draft_even_in_same_topic(ui):
    module = ui[0]
    selected = hit()
    panel = SimpleNamespace(refresh=Mock(), note=Control('unsaved draft'))
    frame = SimpleNamespace(library=object(), active=('library', 'topic'), working=False,
                            book=object(), evidence=panel, report=Mock(), _open_workspace=Mock())
    assert not module.open_notebook_hit(frame, frame.library, 'library', selected)
    frame._open_workspace.assert_called_once_with('library', 'topic')
    panel.refresh.assert_not_called()
    assert panel.note.value == 'unsaved draft'


def test_open_targets_exact_evidence_and_page_after_async_refresh(ui):
    module, pending, _ = ui
    selected = hit('destination')
    panel = SimpleNamespace(refresh=Mock(return_value=True), displayed=selected.evidence,
                            page_choice=Control(), show_page=Mock(), note=Control())
    book = SimpleNamespace(GetPageCount=lambda: 2, GetPage=lambda i: panel if i == 1 else object(),
                           ChangeSelection=Mock())
    frame = SimpleNamespace(library=object(), active=('library', 'old-topic'), working=False,
                            book=object(), evidence=None, report=Mock())
    def open_scope(workspace, topic):
        frame.active, frame.book, frame.evidence = (workspace, topic), book, panel
    frame._open_workspace = open_scope
    assert module.open_notebook_hit(frame, frame.library, 'library', selected, 1)
    panel.refresh.assert_called_once_with(evidence_id='same-id')
    callback, args = pending.get(timeout=1)
    callback(*args)
    book.ChangeSelection.assert_called_once_with(1)
    assert panel.page_choice.index == 1 and panel.note.focused


def test_late_navigation_callback_cannot_clear_or_focus_a_new_evidence_selection(ui):
    module, pending, _ = ui
    chosen, newer = hit('destination'), hit('destination', 'new-user-selection')
    panel = SimpleNamespace(refresh=Mock(return_value=True), displayed=chosen.evidence,
        _evidence_epoch=1, page_choice=Control(), show_page=Mock(), note=Control('new draft'),
        _clear_source=Mock())
    book = SimpleNamespace(GetPageCount=lambda: 1, GetPage=lambda i: panel, ChangeSelection=Mock())
    frame = SimpleNamespace(library=object(), active=('library', 'old-topic'), working=False,
                            book=object(), evidence=None, report=Mock())
    def open_scope(workspace, topic):
        frame.active, frame.book, frame.evidence = (workspace, topic), book, panel
    frame._open_workspace = open_scope
    assert module.open_notebook_hit(frame, frame.library, 'library', chosen)
    # The user starts a different selection before the queued focus callback.
    panel._evidence_epoch += 1
    panel.displayed = newer.evidence
    callback, args = pending.get(timeout=1)
    callback(*args)
    panel._clear_source.assert_not_called()
    book.ChangeSelection.assert_not_called()
    panel.show_page.assert_not_called()
    frame.report.assert_not_called()
    assert panel.note.value == 'new draft' and not panel.note.focused



def test_uk_result_counts_and_source_are_separate(dialog, ui):
    dialog.frame.ui_language = 'uk'
    row = hit('Тема {1} & джерело', note='Нотатка {x} — без змін')
    dialog.show_results(result(row, total=60, truncated=True))
    assert 'Показано 1 із 60' in dialog.status.value
    assert '75 збережених записів у 3 темах' in dialog.status.value
    assert 'Досягнуто ліміту' in dialog.status.value
    assert 'Тема {1} & джерело' in dialog.items.items[0]
    assert 'Збіг: цитата і нотатка' in dialog.items.items[0]
    assert dialog.note.value == row.evidence.note
    assert dialog.quote.value == row.evidence.anchors[0].quote
    assert dialog.citation.value == ui[0].format_citation(row.evidence.anchors[0])
    assert dialog.parts.items[0].startswith('Частина джерела 1 з 2;')
    assert dialog.status.focused


def test_uk_empty_query_and_worker_diagnostic(dialog, ui):
    dialog.frame.ui_language = 'uk'
    dialog.query.value = ''
    dialog.on_search()
    assert dialog.status.value == 'Введіть слова пошуку або точну мітку.'
    assert dialog.status.focused
    dialog.library.search_notebook.assert_not_called()
    dialog.query.value = 'дані'
    dialog.library.search_notebook.side_effect = ValueError('raw diagnostic {path} & Ω')
    dialog.on_search()
    finish(dialog, ui)
    assert dialog.status.value == 'Збережені дослідження недоступні: raw diagnostic {path} & Ω'
    assert not dialog._busy and dialog.status.focused


def test_uk_cancel_and_busy_states(dialog, ui):
    dialog.frame.ui_language = 'uk'
    dialog.on_search()
    assert dialog._busy and dialog.cancel.enabled and not dialog.search.enabled
    assert 'Скасування поточної операції' in dialog.status.value
    dialog.on_cancel()
    assert dialog.status.value.startswith('Запитано скасування.')
    finish(dialog, ui)
    assert dialog.status.value.startswith('Операцію скасовано.')
    assert dialog.status.focused and dialog.search.enabled and not dialog.cancel.enabled
    assert not dialog.items.items


def test_uk_archived_open_stays_read_only(dialog, ui):
    dialog.frame.ui_language = 'uk'
    dialog.archived.value = True
    row = hit(archived=True)
    dialog.show_results(result(row))
    assert 'Архівна тема, лише читання' in dialog.items.items[0]
    assert dialog.copy.enabled and not dialog.open.enabled
    dialog.verify_selected('open')
    assert dialog.status.value.startswith('Ця архівна тема доступна лише для читання.')
    dialog.library.get_notebook_hit.assert_not_called()


@pytest.mark.parametrize('persisted', [True, False])
def test_uk_copy_keeps_canonical_payload_and_reports_persistence(dialog, ui, persisted):
    module, _, clipboard = ui
    dialog.frame.ui_language = 'uk'
    row = hit(note='Моя приватна нотатка {1}')
    dialog.library.get_notebook_hit.return_value = row
    clipboard.Flush.return_value = persisted
    dialog.show_results(result(row))
    dialog.verify_selected('copy')
    finish(dialog, ui)
    clipboard.SetData.assert_called_once_with(module.quotation_payload(row))
    assert row.evidence.note not in module.quotation_payload(row)
    assert dialog.status.value.startswith('Перевірені цитати й посилання скопійовано.')
    assert ('доступність після виходу не підтверджено' in dialog.status.value) is (not persisted)
    assert dialog.status.focused


def test_notebook_template_parameters_match(ui):
    from string import Formatter
    module = ui[0]
    def fields(text):
        return sorted(field for _, field, _, _ in Formatter().parse(text) if field is not None)
    for english, ukrainian in module._NOTEBOOK_LABELS.items():
        assert fields(english) == fields(ukrainian), english



@pytest.mark.parametrize('language, search, close', [
    ('en', 'Search saved research', 'Close'),
    ('uk', 'Шукати збережені дослідження (S)', 'Закрити (C)'),
])
def test_notebook_native_button_name_retains_visible_mnemonic_suffix(ui, language, search, close):
    module = ui[0]
    tr = module.dialog_translator(SimpleNamespace(ui_language=language), module._NOTEBOOK_LABELS)
    assert module._native_button_name(tr('&Search saved research')) == search
    assert module._native_button_name(tr('&Close')) == close
    assert tr('&Search saved research').count('&') == 1
    assert tr('&Close').count('&') == 1


@pytest.mark.parametrize('language,title,query_name,choices', [
    ('en', 'Search saved research', 'Search words',
     ['Quotations and notes', 'Quotations only', 'Notes only']),
    ('uk', 'Пошук збережених досліджень', 'Слова пошуку',
     ['Цитати й нотатки', 'Лише цитати', 'Лише нотатки']),
], ids=['en', 'uk'])
def test_real_modal_route_localizes_controls_and_preserves_saved_source(
        ui, monkeypatch, tmp_path, language, title, query_name, choices):
    """Real route, constructor, worker, LibraryApp and exact source/copy checks."""
    from carr_library.application import LibraryApp

    module, pending, clipboard = ui
    library = LibraryApp(tmp_path / 'library')
    workspace = library.create_workspace('Бібліотека {raw}')
    topic = library.create_topic(workspace, 'Тема & Étude {raw}')
    raw = 'Railway {raw} — дослівний текст.\nДругий рядок.'
    note = 'Особиста примітка {note} — exact research note.'
    library.add_text(workspace, 'Source title {raw}', raw, authors=('Автор & Étude',))
    source, = library.search(workspace, raw)
    identity = library.save_hit(workspace, topic, source.ref, source.revision, note)
    saved, = library.evidence(workspace, topic)
    frame = SimpleNamespace(ui_language=language, library=library, active=(workspace, None),
                            working=False, busy=False, _closing=False, report=Mock())
    observed = []

    def modal(dialog):
        observed.append(dialog)
        assert dialog.title == dialog.name == title
        assert dialog.query.name == query_name and dialog.query.focused
        assert dialog.field.items == choices and dialog.field.index == 0
        assert dialog.escape == module.wx.ID_CANCEL and dialog.search.default
        assert dialog.search.name and '&' not in dialog.search.name
        assert dialog.close.name == ('Закрити (C)' if language == 'uk' else 'Close')
        assert '&S' in dialog.search.label.upper() and '&C' in dialog.close.label.upper()
        for index, field in enumerate(('both', 'quote', 'note')):
            dialog.field.SetSelection(index)
            assert dialog.settings()[1] == field
        dialog.field.SetSelection(0)
        dialog.query.SetValue('Railway')
        dialog.on_search()
        finish(dialog, ui)
        assert len(dialog.hits) == 1 and dialog.hits[0].evidence.evidence_id == identity
        assert dialog.quote.GetValue() == saved.anchor.quote == raw
        assert dialog.citation.GetValue() == module.format_citation(saved.anchor)
        assert dialog.note.GetValue() == note
        assert 'Тема & Étude {raw}' in dialog.items.items[0]
        assert 'Source title {raw}' in dialog.items.items[0]
        assert dialog.parts.items[0].endswith(saved.anchor.locator.display())
        assert dialog.status.focused
        if language == 'uk':
            assert dialog.items.items[0].startswith('1. Тема: ')
            assert dialog.parts.items[0].startswith('Частина джерела 1 з 1; ')
            assert dialog.status.value.startswith('Показано 1 із 1 ')
            assert dialog.quote.name == 'Точна цитата з джерела (лише читання)'
            assert dialog.note.name == 'Збережена дослідницька нотатка (лише читання)'
            assert dialog.archived.name == 'Включити архівні теми (лише читання)'
        else:
            assert dialog.items.items[0].startswith('1. Topic: ')
            assert dialog.status.value.startswith('Showing 1 of 1 ')
        dialog.verify_selected('copy')
        finish(dialog, ui)
        payload = clipboard.SetData.call_args.args[0]
        assert raw in payload and module.format_citation(saved.anchor) in payload
        assert note not in payload
        assert 'Exact quotation:' in payload
        assert dialog.status.value == ('Перевірені цитати й посилання скопійовано.' if language == 'uk'
                                      else 'Verified quotations and citations copied.')
        assert library.evidence(workspace, topic)[0] == saved
        dialog.on_close()

    monkeypatch.setattr(module.NotebookSearchDialog, 'modal_hook', staticmethod(modal))
    try:
        module.search_saved_research(frame)
    finally:
        for dialog in observed:
            dialog.shutdown()
            dialog._executor.shutdown(wait=True, cancel_futures=True)
    dialog, = observed
    assert dialog._closed and dialog.destroyed and frame.ui_language == language
    assert pending.empty()
    frame.report.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_localized_worker_notices_keep_diagnostics_and_read_only_state(dialog, ui, language):
    module = ui[0]
    dialog.frame.ui_language = language
    dialog.tr = module.dialog_translator(dialog.frame, module._UK)
    dialog.query.value = ''
    dialog.on_search()
    assert dialog.status.value == ('Введіть слова пошуку або точну мітку.' if language == 'uk'
                                   else 'Enter search words or an exact tag.')
    dialog.query.value = 'page'
    diagnostic = 'Retained source {raw} / Étude mismatch.'
    dialog.library.search_notebook.side_effect = ValueError(diagnostic)
    dialog.on_search()
    finish(dialog, ui)
    assert dialog.status.value == (('Збережені дослідження недоступні: ' if language == 'uk'
                                   else 'Saved research unavailable: ') + diagnostic)
    assert not dialog.hits and dialog.quote.value == '' and dialog.status.focused
    selected = hit(archived=True, note='Оригінальна примітка {raw}')
    dialog.archived.value = True
    dialog.show_results(result(selected, total=51, truncated=True))
    assert dialog.note.value == selected.evidence.note and not dialog.open.enabled
    dialog.verify_selected('open')
    assert dialog.status.value.startswith('Ця архівна тема' if language == 'uk' else 'This archived topic')
    dialog.on_cancel()
    assert dialog._cancel.is_set()
    assert dialog.status.value == ('Запитано скасування. Можна негайно закрити пошук.'
                                   if language == 'uk' else
                                   'Cancellation requested. You can close this search immediately.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_entry_route_localizes_busy_and_missing_library(ui, language):
    module = ui[0]
    frame = SimpleNamespace(ui_language=language, working=True, busy=False, report=Mock())
    module.search_saved_research(frame)
    assert frame.report.call_args.args[0] == ('Операція вже виконується. Дочекайтеся завершення або виберіть скасування поточної операції.'
        if language == 'uk' else 'An operation is already running. Wait or choose Cancel current operation.')
    frame.working, frame.active = False, None
    module.search_saved_research(frame)
    assert frame.report.call_args.args[0] == ('Відкрийте бібліотеку перед пошуком збережених досліджень.'
        if language == 'uk' else 'Open a library before searching saved research.')
