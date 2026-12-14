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
from carr_library.research.span_snapshot import EvidenceReference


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


@pytest.fixture
def ui():
    pending = Queue()
    clipboard = Mock()
    clipboard.Open.return_value = clipboard.SetData.return_value = clipboard.Flush.return_value = True
    wx = SimpleNamespace(Dialog=object, ID_OK=1, ID_CANCEL=2, TheClipboard=clipboard,
        TextDataObject=lambda text: text, CallAfter=lambda fn, *args: pending.put((fn, args)),
        CallLater=lambda delay, fn, *args: pending.put((fn, args)))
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


def referenced_hit():
    selected = hit()
    source = Identity('library', 'another-edition', 'b' * 64, 'old-revision')
    text = 'A separate source explains the archive procedure.'
    anchor = make_anchor(source, Locator('logical_segment', 7), text, 0, len(text),
                         Metadata('Second author', 'Independent source', edition='Second edition'),
                         text_verified=True)
    references = (
        EvidenceReference('topic', 'original-primary', 'c' * 64, selected.evidence.anchors),
        EvidenceReference('topic', 'original-secondary', 'd' * 64, (anchor,)),
    )
    selected.evidence = replace(selected.evidence, references=references)
    return selected, anchor


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_secondary_source_is_individually_visible_and_copied_after_fresh_verification(dialog, ui, language):
    selected, secondary = referenced_hit()
    dialog.frame.ui_language = language
    dialog.show_results(result(selected))
    assert len(dialog.parts.items) == 3 and dialog.parts.enabled
    expected_label = ('Referenced quotation' if language == 'en' else 'Цитата з пов’язаного джерела')
    assert expected_label in dialog.parts.items[2]
    assert secondary.metadata.title in dialog.parts.items[2]
    dialog.parts.index = 2
    dialog.show_part()
    assert dialog.quote.value == secondary.quote
    assert secondary.metadata.title in dialog.citation.value
    assert 'Second edition' in dialog.citation.value
    assert dialog.note.value == selected.evidence.note
    dialog.library.get_notebook_hit.return_value = selected
    dialog.verify_selected('copy')
    ui[2].Open.assert_not_called()
    finish(dialog, ui)
    payload = ui[2].SetData.call_args.args[0]
    for anchor in selected.evidence.source_anchors:
        assert payload.count(anchor.quote) == 1
    assert selected.evidence.note not in payload
    assert secondary.metadata.title in payload and 'Second edition' in payload


def test_reference_selection_opens_the_same_saved_note_and_primary_span(dialog, ui):
    selected, _ = referenced_hit()
    dialog.show_results(result(selected))
    dialog.parts.index = 2
    dialog.show_part()
    dialog.library.get_notebook_hit.return_value = selected
    dialog.verify_selected('open')
    finish(dialog, ui)
    assert dialog.open_target == (selected, 0)
    assert ui[0].evidence_key(dialog.open_target[0]) == ('topic', 'same-id')


def test_changed_secondary_reference_prevents_clipboard_publication(dialog, ui):
    selected, _ = referenced_hit()
    dialog.show_results(result(selected))
    fresh, _ = referenced_hit()
    reference = fresh.evidence.references[-1]
    fresh.evidence = replace(fresh.evidence,
        references=(*fresh.evidence.references[:-1], replace(reference, checksum='e' * 64)))
    dialog.library.get_notebook_hit.return_value = fresh
    dialog.verify_selected('copy')
    finish(dialog, ui)
    ui[2].Open.assert_not_called()
    assert dialog.hits == () and dialog.quote.value == dialog.citation.value == ''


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


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['copy', 'open'])
def test_undispatched_notebook_selection_requires_fresh_review(dialog, ui, tmp_path, language, action):
    from carr_library.application import LibraryApp

    module, _, clipboard = ui
    app = LibraryApp(tmp_path / 'old-library')
    workspace = app.create_workspace('Retained research')
    topics = []
    for name in ('First', 'Second'):
        topic = app.create_topic(workspace, name + ' topic')
        topics.append(topic)
        phrase = name + ' railway quotation'
        app.add_text(workspace, name + ' source', phrase + ' and context.',
                     authors=(name + ' author',), edition_id=name.lower())
        source, = app.search(workspace, phrase, edition_id=name.lower())
        app.save_hit(workspace, topic, source.ref, source.revision,
                     note='research marker ' + name)
    # The dialog consumes a reopened on-disk library, not synthetic hit objects.
    app = LibraryApp(app.root)
    def original_bytes():
        return {p.relative_to(app.assets_dir).as_posix(): p.read_bytes()
                for p in app.assets_dir.rglob('*') if p.is_file()}
    before = {topic: app.evidence(workspace, topic) for topic in topics}
    assets = original_bytes()
    assert len(assets) >= 2
    dialog.library = dialog.frame.library = app
    dialog.workspace = workspace
    dialog.frame.active = (workspace, None)
    dialog.frame.ui_language = language
    dialog.query.value = 'research marker'
    dialog.field.index = 2
    dialog.on_search()
    finish(dialog, ui)
    assert len(dialog.hits) == 2
    first, second = dialog.hits
    assert first.evidence.note != second.evidence.note
    assert dialog.note.value == first.evidence.note
    assert dialog.quote.value == first.evidence.anchors[0].quote
    previous_future = dialog._future

    # The list selection is already new while the old detail panel is visible.
    dialog.items.SetSelection(1)
    dialog.verify_selected(action)
    if dialog._future is not previous_future:
        finish(dialog, ui)
    assert clipboard.SetData.call_count == 0, 'unreviewed source was copied'
    assert dialog.open_target is None, 'unreviewed saved note was opened'
    assert not dialog._busy and dialog._future is previous_future
    dialog.EndModal.assert_not_called()
    assert dialog.note.value == second.evidence.note
    assert dialog.quote.value == second.evidence.anchors[0].quote
    assert dialog.status.value == dialog.text(
        'Selection changed. Review the current saved research before copying or opening.')
    assert dialog.status.focused
    assert original_bytes() == assets
    reopened = LibraryApp(app.root)
    assert {topic: reopened.evidence(workspace, topic) for topic in topics} == before

    # Explicit retry after reviewing the newly displayed evidence succeeds.
    dialog.verify_selected(action)
    finish(dialog, ui)
    fresh = app.get_notebook_hit(workspace, *module.evidence_key(second))
    if action == 'copy':
        clipboard.SetData.assert_called_once_with(module.quotation_payload(fresh))
        assert first.evidence.anchors[0].quote not in clipboard.SetData.call_args.args[0]
        assert second.evidence.note not in clipboard.SetData.call_args.args[0]
        assert dialog.open_target is None
    else:
        clipboard.SetData.assert_not_called()
        assert dialog.open_target == (fresh, 0)
        dialog.EndModal.assert_called_once_with(module.wx.ID_OK)
    reopened = LibraryApp(app.root)
    assert {topic: reopened.evidence(workspace, topic) for topic in topics} == before
    assert original_bytes() == assets
