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


@pytest.fixture
def handlers():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/desktop_app.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name in ('DesktopSearchPanel', 'DesktopFrame')]
    dialog = Mock()
    dialog.ShowModal.return_value = 1
    dialog.GetSelection.return_value = 1
    queries = [SimpleNamespace(id='first', name='First search'),
               SimpleNamespace(id='chosen', name='Chosen search')]
    saved = Mock()
    saved.return_value.list_queries.return_value = queries
    environment = {'PagedSearchPanel': object, 'WorkspaceFrame': object, 'Hit': Hit,
                   'wx': SimpleNamespace(ID_OK=1, SingleChoiceDialog=Mock(return_value=dialog)),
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
    frame._topic = Mock(return_value=frame.active)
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
    frame._topic.return_value = ('different library', 'different topic')
    result = operation()
    assert frame.library.run_query.call_args.args == ('library', 'topic', 'chosen')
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


def _corpus_status(state='complete', *, windows=7):
    return SimpleNamespace(state=state, complete=state == 'complete', reason='Measured fixture checkpoint.',
        scope_editions=3, indexed_sources=2, indexed_windows=windows)


@pytest.mark.parametrize('build', (False, True), ids=('status', 'resume'))
def test_semantic_index_actions_freeze_filters_and_use_only_the_existing_worker(panel, build):
    panel.filters = {name: Mock() for name in ('title', 'author', 'language', 'edition')}
    for name, control in panel.filters.items():
        control.GetValue.return_value = '  ' + name + '  '
    panel.collection_ids = [None, 'selected-collection']
    panel.collection.GetSelection.return_value = 1
    service = Mock(return_value=_corpus_status())
    setattr(panel.bound_library, 'index_semantic' if build else 'semantic_index_status', service)
    (panel.on_semantic_resume if build else panel.on_semantic_status)()
    service.assert_not_called()
    _, operation, done = panel.frame.run_job.call_args.args
    for control in panel.filters.values():
        control.GetValue.return_value = 'Later control text without an event'
    value = operation()
    service.assert_called_once()
    args, options = service.call_args
    assert args == ('library',)
    assert {name: options[name] for name in ('collection', 'title', 'author', 'language', 'edition')} == {
        'collection': 'selected-collection', 'title': 'title', 'author': 'author',
        'language': 'language', 'edition': 'edition'}
    assert not options['cancelled']()
    panel.status.ChangeValue.assert_not_called()
    assert value['status'] == 'complete' and value['index'].complete
    done(value)
    assert 'Semantic index: complete.' in panel.status.ChangeValue.call_args.args[0]
    assert '7 source windows' in panel.status.ChangeValue.call_args.args[0]
    panel.frame.cancel_event.set()
    assert options['cancelled']()


@pytest.mark.parametrize('state', ('building', 'blocked'))
def test_incomplete_index_checkpoint_is_paused_in_the_real_progress_classifier(panel, state):
    from carr_library.progress import ProgressHub, finish_result
    status = _corpus_status(state)
    panel.bound_library.index_semantic = Mock(return_value=status)
    panel.on_semantic_resume()
    _, operation, done = panel.frame.run_job.call_args.args
    result = operation()
    reporter = ProgressHub().start('Index build', unit='source windows')
    event = finish_result(reporter, result)
    assert event.state == 'paused' and result['index'] is status
    done(result)
    text = panel.status.ChangeValue.call_args.args[0]
    assert f'Semantic index: {state}.' in text
    assert 'partial indexes are not searched' in text
    assert 'Choose Indexed semantic to rank' not in text


def test_durable_index_progress_uses_actual_bound_reporter_without_touching_controls(panel):
    from carr_library.progress import ProgressHub
    callbacks = []
    def build(*args, progress, **kwargs):
        callbacks.append(progress)
        progress(_corpus_status('building', windows=4))
        return _corpus_status()
    panel.bound_library.index_semantic = Mock(side_effect=build)
    panel.on_semantic_resume()
    _, operation, _ = panel.frame.run_job.call_args.args
    reporter = ProgressHub().start('Index build', unit='source windows')
    with reporter.bind():
        result = operation()
        assert reporter.event.completed == 4 and reporter.event.total is None
        assert 'building' in reporter.event.message
        panel.frame.cancel_event.set()
        before = reporter.event
        callbacks[0](_corpus_status(windows=999))
        assert reporter.event == before
    panel.status.ChangeValue.assert_not_called()
    assert result['index'].complete


@pytest.mark.parametrize('change', ('options', 'workspace', 'root', 'closing', 'destroy'))
def test_stale_semantic_worker_and_callbacks_cannot_use_another_or_destroyed_panel(panel, change):
    panel.bound_library.index_semantic = Mock(return_value=_corpus_status())
    panel._semantic_alive, panel._semantic_window_id = True, 57
    panel.on_semantic_resume()
    _, operation, done = panel.frame.run_job.call_args.args
    failed = panel.frame.run_job.call_args.kwargs['failed']
    if change == 'options':
        panel.on_options_changed()
    elif change == 'workspace':
        panel.model.set_workspace('another-library')
    elif change == 'root':
        panel.frame.library = object()
    elif change == 'closing':
        panel.frame._closing = True
    else:
        event = SimpleNamespace(GetId=lambda: 57, Skip=Mock())
        panel._semantic_destroy(event)
        event.Skip.assert_called_once()
    panel.status.reset_mock()
    panel.grid.reset_mock()
    with pytest.raises(InterruptedError, match='cancelled'):
        operation()
    panel.bound_library.index_semantic.assert_not_called()
    done({'status': 'complete', 'index': _corpus_status()})
    failed(RuntimeError('late fixture completion'))
    panel.status.ChangeValue.assert_not_called()
    panel.status.SetFocus.assert_not_called()
    panel.grid.refresh.assert_not_called()


def test_index_status_is_available_without_model_but_build_requires_it(panel):
    panel.bound_library.semantic_ranker = None
    panel.bound_library.semantic_index_status = Mock(return_value=_corpus_status('absent', windows=0))
    panel.on_semantic_status()
    _, operation, done = panel.frame.run_job.call_args.args
    done(operation())
    assert 'Semantic index: absent.' in panel.status.ChangeValue.call_args.args[0]
    panel.frame.run_job.reset_mock()
    panel.on_semantic_resume()
    panel.frame.run_job.assert_not_called()
    assert 'verified local semantic model is required' in panel.status.ChangeValue.call_args.args[0]


@pytest.mark.parametrize('selection', (-1, 1))
def test_index_action_rejects_invalid_collection_before_dispatch(panel, selection):
    panel.collection.GetSelection.return_value = selection
    panel.on_semantic_resume()
    panel.frame.run_job.assert_not_called()
    panel.collection.SetFocus.assert_called_once()


def _indexed_panel(panel, *, limit=1000):
    panel.retrieval.GetSelection.return_value = panel.MODES.index('indexed')
    panel.index_limit = Mock()
    panel.index_limit.GetValue.return_value = limit
    page = SimpleNamespace(results=(), next_cursor=None, scanned_segments=1234, scope_editions=400,
        ordering='Whole-scope deterministic ranking.', generation='fixture-generation',
        indexed_windows=1500, requested_limit=limit)
    panel.bound_library.search_indexed = Mock(return_value=page)
    return page


def test_indexed_search_uses_whole_scope_limit_without_source_cursor_or_legacy_ceiling(panel):
    page = _indexed_panel(panel, limit=1000)
    assert panel.MODES[:6] == ('phrase', 'word', 'terms', 'thematic', 'semantic', 'advanced')
    panel.on_search(None)
    panel.bound_library.search_indexed.assert_not_called()
    _, operation, done = panel.frame.run_job.call_args.args
    assert operation() is page
    panel.bound_library.search_page.assert_not_called()
    args, options = panel.bound_library.search_indexed.call_args
    assert args == ('library', 'history')
    assert options['limit'] == 1000 and options['authorized_topic'] == 'topic'
    assert options['result_mode'] == 'short' and options['collection'] is None
    assert 'cursor' not in options and 'mode' not in options
    done(page)
    text = panel.status.ChangeValue.call_args.args[0]
    assert 'at most 1000 results' in text and 'all 1500 indexed source windows' in text
    assert 'not a source page' in text and panel._navigation().next_cursor is None


@pytest.mark.parametrize('direction', ('next', 'previous'))
def test_indexed_search_never_reuses_a_source_page_cursor(panel, direction):
    _indexed_panel(panel)
    panel.on_search(None, direction=direction)
    panel.frame.run_job.assert_not_called()
    panel.bound_library.search_indexed.assert_not_called()
    assert 'instead of paging' in panel.status.ChangeValue.call_args.args[0]


@pytest.mark.parametrize('limit', (0, 10001, True))
def test_indexed_result_limit_is_bounded_before_dispatch(panel, limit):
    _indexed_panel(panel, limit=limit)
    panel.on_search(None)
    panel.frame.run_job.assert_not_called()
    panel.index_limit.SetFocus.assert_called_once()


def test_owner_native_destroy_id_revokes_indexed_completion_while_child_id_does_not(panel):
    page = _indexed_panel(panel)
    panel._semantic_alive, panel._semantic_window_id = True, 78
    panel.on_search(None)
    _, operation, done = panel.frame.run_job.call_args.args
    assert operation() is page
    child = SimpleNamespace(GetId=lambda: 79, Skip=Mock())
    panel._semantic_destroy(child)
    assert panel._semantic_alive
    child.Skip.assert_called_once()
    done(page)
    panel.status.reset_mock()
    replacement_owner = SimpleNamespace(GetId=lambda: 78, Skip=Mock())
    panel._semantic_destroy(replacement_owner)
    assert not panel._semantic_alive
    done(page)
    panel.status.ChangeValue.assert_not_called()
    panel.on_search(None)
    assert panel.frame.run_job.call_count == 1
    replacement_owner.Skip.assert_called_once()


def test_actual_indexed_panel_builds_current_scope_and_keeps_verified_copy_authority(panel, tmp_path):
    from tests.search.corpus_fixtures import make_app, seed
    app, _ = make_app(tmp_path)
    workspace = app.create_workspace('Actual indexed panel')
    collection = app.create_collection(workspace, 'Selected sources')
    texts = ['Railway first source.', 'Rare railway final source.']
    editions = seed(app, workspace, texts, collection=collection)
    seed(app, workspace, ['Railway excluded source.'])
    panel.frame.library = panel.bound_library = app
    panel.bound_workspace, panel.bound_topic = workspace, None
    panel.model.set_workspace(workspace)
    panel.collection_ids = [None, collection]
    panel.collection.GetSelection.return_value = 1
    panel.filters = {'language': Mock()}
    panel.filters['language'].GetValue.return_value = 'uk'
    panel.on_semantic_resume()
    _, build, built = panel.frame.run_job.call_args.args
    result = build()
    assert result['status'] == 'complete' and result['index'].indexed_sources == 2
    built(result)
    assert 'Semantic index: complete' in panel.status.ChangeValue.call_args.args[0]
    panel.retrieval.GetSelection.return_value = panel.MODES.index('indexed')
    panel.index_limit = Mock()
    panel.index_limit.GetValue.return_value = 150
    panel.query.GetValue.return_value = 'rare railway'
    panel.on_search(None)
    _, search, found = panel.frame.run_job.call_args.args
    page = search()
    assert page.requested_limit == 150 and page.next_cursor is None
    found(page)
    assert {row.edition_id for row in page.results} == set(editions)
    assert {hit.quote for hit in panel.model.hits} == set(texts)
    assert all(app.copy(row.workspace, row.ref, row.revision, 'quote') == row.quote
               for row in page.results)
    old = page.results[0]
    with app.catalog_transaction(workspace) as catalog:
        catalog.remove(collection, old.edition_id)
    with pytest.raises(ValueError):
        app.copy(old.workspace, old.ref, old.revision, 'quote')
    panel.on_options_changed()
    panel.on_search(None)
    _, stale_search, _ = panel.frame.run_job.call_args.args
    with pytest.raises(ValueError, match='exact selected scope'):
        stale_search()
    assert not panel.model.hits and not panel.results


@pytest.mark.parametrize('operation_name', ('index', 'search'))
def test_semantic_cancelled_admission_preserves_cause_and_existing_cancel_classification(panel, operation_name):
    from carr_library.operations import ResourceCancelled
    error = ResourceCancelled('Owned semantic lease stopped.')
    def stop(*args, **kwargs):
        panel.frame.cancel_event.set()
        raise error
    if operation_name == 'index':
        panel.bound_library.index_semantic = Mock(side_effect=stop)
        panel.on_semantic_resume()
    else:
        _indexed_panel(panel)
        panel.bound_library.search_indexed.side_effect = stop
        panel.on_search(None)
    _, operation, _ = panel.frame.run_job.call_args.args
    with pytest.raises(InterruptedError, match='cancelled') as stopped:
        operation()
    assert stopped.value.__cause__ is error
    panel.status.ChangeValue.assert_not_called()
