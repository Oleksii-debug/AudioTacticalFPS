"""Actual desktop handlers with headless controls; no native NVDA claim."""
import ast
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.search_model import Hit, SearchModel
from carr_library.search.pagination import SearchPage
from tests.ui.probe_paged_search_panel import load_class


@pytest.fixture
def handlers():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/desktop_app.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name in ('DesktopSearchPanel', 'DesktopFrame')]
    dialog = Mock()
    dialog.ShowModal.return_value = 1
    dialog.GetSelection.return_value = 1
    dialog.FindWindow.return_value = None
    queries = [SimpleNamespace(id='first', name='First search'),
               SimpleNamespace(id='chosen', name='Chosen search')]
    saved = Mock()
    saved.return_value.list_queries.return_value = queries
    base = load_class('search_panel.py', 'SearchPanel', {'wx': SimpleNamespace(Panel=object)})
    environment = {'__name__': 'carr_library.ui.desktop_app', '__package__': 'carr_library.ui',
                   'PagedSearchPanel': base, 'WorkspaceFrame': object, 'Hit': Hit,
                   'wx': SimpleNamespace(ID_OK=1, ID_CANCEL=2, SingleChoiceDialog=Mock(return_value=dialog)),
                   'SavedTopicQueries': saved, 'show_text': Mock(),
                   'format_topic_results': Mock(return_value='Readable saved quotations.')}
    exec(compile(ast.Module(body=classes, type_ignores=[]), str(source), 'exec'), environment)
    return environment


@pytest.fixture
def panel(handlers):
    panel = object.__new__(handlers['DesktopSearchPanel'])
    panel.bound_workspace, panel.bound_topic = 'library', 'topic'
    panel.model = SearchModel()
    panel.model.set_workspace('library')
    panel.query = Mock()
    panel.query.GetValue.return_value = 'history'
    panel.retrieval = Mock()
    panel.retrieval.GetSelection.return_value = 4
    panel.result_mode = Mock()
    panel.result_mode.GetSelection.return_value = 0
    panel.collection = Mock()
    panel.collection.GetSelection.return_value = 0
    panel.collection_ids = [None]
    panel.filters, panel.results = {}, {}
    panel._context_epoch = 0
    panel.grid, panel.details, panel.status = Mock(), Mock(), Mock()
    panel._refresh_details = Mock()
    panel.frame = SimpleNamespace(working=False, cancel_event=Event(), run_job=Mock(),
        library=SimpleNamespace(search_page=Mock(), semantic_ranker=object()), report=Mock())
    panel.bound_library = panel.frame.library
    return panel


def test_empty_semantic_fallback_is_readable_after_background_completion(panel):
    note = 'Semantic search budget exceeded; keyword search used.'
    def search(*args, on_status, cancelled, **kwargs):
        assert not cancelled()
        on_status(note)
        return SearchPage((), None, 0, 0, 'Source order.')
    panel.frame.library.search_page.side_effect = search
    panel.on_search(None)
    panel.frame.library.search_page.assert_not_called()
    _, operation, complete = panel.frame.run_job.call_args.args
    rows = operation()
    panel.status.ChangeValue.assert_not_called()
    complete(rows)
    assert note in panel.status.ChangeValue.call_args.args[0]
    assert '0 results.' in panel.status.ChangeValue.call_args.args[0]
    panel.status.SetFocus.assert_called_once()
    cancelled = panel.frame.library.search_page.call_args.kwargs['cancelled']
    panel.frame.cancel_event.set()
    assert cancelled()


def test_collection_refresh_distinguishes_all_books_and_preserves_selected_id(panel):
    panel.collection_ids = [None, 'selected']
    panel.collection.GetSelection.return_value = 1
    panel.frame.library.collections = Mock(return_value=(
        ('other', 'Research'), ('selected', 'All books in this library')))
    panel.refresh_collections()
    labels = panel.collection.SetItems.call_args.args[0]
    assert labels == ['All books in this library', 'Collection: Research',
                      'Collection: All books in this library']
    assert len(set(labels)) == len(labels)
    assert panel.collection_ids == [None, 'other', 'selected']
    panel.collection.SetSelection.assert_called_once_with(2)
    panel.frame.library.collections.assert_called_once_with('library')


def test_status_notes_belong_only_to_their_search_and_ignore_stale_completion(panel):
    def first(*args, on_status, **kwargs):
        on_status('Old fallback notice.')
        return SearchPage((), None, 0, 0, 'Source order.')
    panel.frame.library.search_page.side_effect = first
    panel.on_search(None)
    _, old_operation, old_complete = panel.frame.run_job.call_args.args
    old_rows = old_operation()
    panel.frame.library.search_page.side_effect = lambda *args, **kwargs: SearchPage((), None, 0, 0, 'Source order.')
    panel.on_search(None)
    _, operation, complete = panel.frame.run_job.call_args.args
    complete(operation())
    assert 'Old fallback notice.' not in panel.status.ChangeValue.call_args.args[0]
    previous = panel.status.ChangeValue.call_count
    old_complete(old_rows)
    assert panel.status.ChangeValue.call_count == previous


@pytest.fixture
def frame(handlers):
    frame = object.__new__(handlers['DesktopFrame'])
    frame.active = ('library', 'topic')
    frame.working = False
    frame.busy = False
    frame._closing = False
    frame.ui_language = 'en'
    frame.cancel_event = Event()
    frame.library = SimpleNamespace(evidence_transaction=Mock(return_value=nullcontext(object())),
                                    run_query=Mock(return_value=()))
    frame.run_job, frame.report, frame.status = Mock(), Mock(), Mock()
    return frame


def test_saved_query_runs_in_job_and_keeps_chosen_scope_and_title(frame, handlers):
    frame.run_saved_query(None)
    frame.library.run_query.assert_not_called()
    handlers['show_text'].assert_not_called()
    handlers['wx'].SingleChoiceDialog.return_value.Destroy.assert_called_once()
    _, operation, complete = frame.run_job.call_args.args
    frame.active = ('different library', 'different topic')
    result = operation()
    assert frame.library.run_query.call_args.args == ('library', 'topic', 'chosen')
    frame.active = ('library', 'topic')
    handlers['show_text'].assert_not_called()
    complete(result)
    handlers['show_text'].assert_called_once_with(frame, 'Chosen search', 'Readable saved quotations.')
    frame.status.SetFocus.assert_called_once()


def test_saved_query_receives_live_cancellation_and_does_not_show_partial_result(frame, handlers):
    def search(*args, cancelled):
        if cancelled():
            raise TimeoutError('Saved search cancelled.')
        return SearchPage((), None, 0, 0, 'Source order.')
    frame.library.run_query.side_effect = search
    frame.run_saved_query(None)
    _, operation, _ = frame.run_job.call_args.args
    frame.cancel_event.set()
    with pytest.raises(TimeoutError, match='cancelled'):
        operation()
    handlers['show_text'].assert_not_called()


def test_saved_query_completion_does_not_open_results_in_another_scope(frame, handlers):
    frame.run_saved_query(None)
    _, operation, complete = frame.run_job.call_args.args
    result = operation()
    frame.active = ('other library', 'other topic')
    complete(result)
    handlers['show_text'].assert_not_called()
    frame.status.SetFocus.assert_not_called()


def test_cancelled_query_selection_starts_no_job(frame, handlers):
    handlers['wx'].SingleChoiceDialog.return_value.ShowModal.return_value = 0
    frame.run_saved_query(None)
    frame.run_job.assert_not_called()
    frame.library.run_query.assert_not_called()
    handlers['wx'].SingleChoiceDialog.return_value.Destroy.assert_called_once()

@pytest.mark.parametrize('index', [-1, 2, True, 1.0, None])
def test_invalid_saved_query_index_starts_no_job(frame, handlers, index):
    dialog = handlers['wx'].SingleChoiceDialog.return_value
    dialog.GetSelection.return_value = index
    frame.run_saved_query(None)
    frame.run_job.assert_not_called()
    frame.library.run_query.assert_not_called()
    dialog.Destroy.assert_called_once()
    frame.report.assert_called_once()
    assert 'Choose a saved search.' in frame.report.call_args.args[0]


def test_cancelled_completion_does_not_display_or_focus(frame, handlers):
    frame.run_saved_query(None)
    _, operation, complete = frame.run_job.call_args.args
    result = operation()
    frame.cancel_event.set()
    complete(result)
    handlers['show_text'].assert_not_called()
    frame.status.SetFocus.assert_not_called()
    frame.report.assert_called_once_with('Saved search cancelled. No results were displayed.')


def test_duplicate_completion_does_not_reopen_results(frame, handlers):
    frame.run_saved_query(None)
    _, operation, complete = frame.run_job.call_args.args
    result = operation()
    complete(result)
    complete(result)
    handlers['show_text'].assert_called_once()
    frame.status.SetFocus.assert_called_once()


def test_replaced_library_at_same_scope_does_not_display_results(frame, handlers):
    frame.run_saved_query(None)
    _, operation, complete = frame.run_job.call_args.args
    result = operation()
    frame.library = SimpleNamespace()
    complete(result)
    handlers['show_text'].assert_not_called()
    frame.status.SetFocus.assert_not_called()
