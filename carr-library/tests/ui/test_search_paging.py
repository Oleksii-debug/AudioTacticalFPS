"""Installed-compatible paging policy and real service calls through UI handlers."""
import ast
from importlib.util import find_spec
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.ui.search_model import Hit, SearchModel
from carr_library.ui.search_paging import SearchNavigation


def test_navigation_retains_bounded_back_history_without_claiming_full_history():
    nav = SearchNavigation()
    nav.accept('first', None, 'cursor-1')
    for number in range(1, 150):
        nav.accept('next', f'cursor-{number}', f'cursor-{number + 1}')
    assert nav.number == 150 and len(nav.history) == 128
    for _ in range(128):
        target = nav.target('previous')
        later = nav.cursor
        nav.accept('previous', target, later)
    assert nav.number == 22 and not nav.history
    with pytest.raises(ValueError, match='unavailable'):
        nav.target('previous')
    assert nav.target('next') == 'cursor-22'


def test_failed_or_stale_completion_does_not_advance_navigation():
    nav = SearchNavigation()
    nav.accept('first', None, 'next')
    previous = (nav.number, nav.cursor, nav.next_cursor, tuple(nav.history))
    with pytest.raises(ValueError, match='changed'):
        nav.accept('next', 'different', None)
    assert (nav.number, nav.cursor, nav.next_cursor, tuple(nav.history)) == previous
    nav.reset()
    assert nav.number == 0 and nav.cursor is nav.next_cursor is None and not nav.history


@pytest.fixture
def panel(tmp_path):
    # Resolve the actually imported package, including installed-wheel runs.
    origin = Path(find_spec('carr_library.ui.desktop_app').origin)
    tree = ast.parse(origin.read_text(encoding='utf-8'))
    declaration, = [node for node in tree.body if isinstance(node, ast.ClassDef)
                   and node.name == 'DesktopSearchPanel']
    environment = {'PagedSearchPanel': object, 'Hit': Hit}
    exec(compile(ast.Module(body=[declaration], type_ignores=[]), str(origin), 'exec'), environment)
    app = LibraryApp(tmp_path / 'real source library')
    workspace = app.create_workspace('Paging scope')
    texts = [f'Railway source segment {number:04d}.' for number in range(205)]
    imported = app.add_text(workspace, 'Paging original', '\f'.join(texts))
    assert imported['state'] == 'complete'
    panel = object.__new__(environment['DesktopSearchPanel'])
    panel.bound_workspace, panel.bound_topic = workspace, None
    panel.model = SearchModel()
    panel.model.set_workspace(workspace)
    panel.query = Mock()
    panel.query.GetValue.return_value = 'Railway'
    panel.retrieval = Mock()
    panel.retrieval.GetSelection.return_value = 0
    panel.result_mode = Mock()
    panel.result_mode.GetSelection.return_value = 0
    panel.collection = Mock()
    panel.collection.GetSelection.return_value = 0
    panel.collection_ids = [None]
    for name, value in (('search_timeout', '300'), ('search_memory', '64'), ('search_disk', '2048')):
        control = Mock()
        control.GetValue.return_value = value
        setattr(panel, name, control)
    panel.filters, panel.results = {}, {}
    panel._context_epoch = 0
    panel.grid, panel.details, panel.status = Mock(), Mock(), Mock()
    panel._refresh_details = Mock()
    panel.previous_search_page, panel.next_search_page = Mock(), Mock()
    panel.frame = SimpleNamespace(working=False, cancel_event=Event(), run_job=Mock(),
                                  library=app, report=Mock())
    panel.bound_library = app
    try:
        yield panel
    finally:
        assert app.close_search() is True


def submit(panel, direction='first'):
    panel.on_search(None, direction=direction)
    _, operation, complete = panel.frame.run_job.call_args.args
    failed = panel.frame.run_job.call_args.kwargs['failed']
    return operation, complete, failed


def finish(panel, direction='first'):
    operation, complete, _ = submit(panel, direction)
    page = operation()
    complete(page)
    return page


def quotes(panel):
    return tuple(hit.quote for hit in panel.model.hits)


def test_real_desktop_handlers_reach_all_segments_and_go_back_to_exact_page(panel):
    first = finish(panel)
    initial = quotes(panel)
    assert len(initial) == 100 and first.next_cursor
    assert panel._navigation().number == 1
    panel.previous_search_page.Enable.assert_called_with(False)
    panel.next_search_page.Enable.assert_called_with(True)
    finish(panel, 'next')
    second = quotes(panel)
    assert len(second) == 100 and not set(initial).intersection(second)
    finish(panel, 'previous')
    assert quotes(panel) == initial and panel._navigation().number == 1
    finish(panel, 'next')
    assert quotes(panel) == second
    last = finish(panel, 'next')
    assert len(last.results) == 5 and last.complete
    assert len(set(initial + second + quotes(panel))) == 205
    panel.next_search_page.Enable.assert_called_with(False)
    assert 'complete' in panel.status.ChangeValue.call_args.args[0]


def test_failed_next_page_keeps_retry_cursor_and_cannot_display_tampered_original(panel):
    finish(panel)
    nav = panel._navigation()
    before = (nav.number, nav.cursor, nav.next_cursor)
    operation, _, failed = submit(panel, 'next')
    original, = panel.bound_library.assets_dir.glob('*.txt')
    data = original.read_bytes()
    original.write_bytes(data.replace(b'Railway', b'Changed'))
    with pytest.raises(ValueError) as error:
        operation()
    failed(error.value)
    assert (nav.number, nav.cursor, nav.next_cursor) == before
    assert not panel.results and not panel.model.hits
    panel.next_search_page.Enable.assert_called_with(True)
    assert 'failed' in panel.status.ChangeValue.call_args.args[0]
    original.write_bytes(data)
    finish(panel, 'next')
    assert nav.number == 2


def test_options_change_withdraws_cursor_and_ignores_already_queued_completion(panel):
    finish(panel)
    operation, complete, failed = submit(panel, 'next')
    page = operation()
    panel.on_options_changed()
    before = panel.status.ChangeValue.call_count
    complete(page)
    failed(ValueError('old request'))
    assert panel.status.ChangeValue.call_count == before
    assert panel._navigation().number == 0 and not panel.results
    panel.next_search_page.Enable.assert_called_with(False)


def test_late_success_and_failure_after_library_change_cannot_update_panel(panel):
    operation, complete, failed = submit(panel)
    page = operation()
    panel.frame.library = object()
    before = panel.status.ChangeValue.call_count
    complete(page)
    failed(ValueError('old library'))
    assert panel.status.ChangeValue.call_count == before
    assert panel._navigation().number == 0 and not panel.results


def test_actual_full_scope_ranking_returns_to_the_same_completed_first_page(panel, monkeypatch):
    from carr_library.search.ranking import SearchCursor
    from carr_library.search.ranked_scope import RankedScope

    panel.retrieval.GetSelection.return_value = panel.MODES.index('thematic')
    first = finish(panel)
    initial = quotes(panel)
    assert first.ranking_scope == 'all' and first.total_results == 205
    assert first.scanned_segments == 205 and first.index_bytes > 0
    assert len(initial) == 100 and isinstance(first.current_cursor, SearchCursor)
    assert panel._navigation().cursor is first.current_cursor
    assert 'Complete selected-scope keyword relevance order' in panel.status.ChangeValue.call_args.args[0]
    second = finish(panel, 'next')
    later = quotes(panel)
    assert len(later) == 100 and not set(initial).intersection(later)
    assert panel._navigation().target('previous') is first.current_cursor

    def rebuild(*args, **kwargs):
        pytest.fail('Previous must reuse the completed order rather than start a new ranking.')

    monkeypatch.setattr(RankedScope, 'build', rebuild)
    returned = finish(panel, 'previous')
    assert quotes(panel) == initial and panel._navigation().number == 1
    assert returned.total_results == first.total_results == second.total_results
    assert returned.index_bytes == first.index_bytes == second.index_bytes
    finish(panel, 'next')
    assert quotes(panel) == later
    final = finish(panel, 'next')
    assert final.complete and len(final.results) == 5
    assert len(set(initial + later + quotes(panel))) == 205


@pytest.mark.parametrize('field,value', [
    ('search_timeout', 'nan'), ('search_timeout', '0'), ('search_timeout', '86401'),
    ('search_memory', '15'), ('search_memory', '64.5'), ('search_disk', '0'),
])
def test_invalid_native_resource_choice_starts_no_worker(panel, field, value):
    getattr(panel, field).GetValue.return_value = value
    panel.on_search(None)
    panel.frame.run_job.assert_not_called()
    assert panel._navigation().number == 0
    panel.status.SetFocus.assert_called_once()


def test_actual_deferred_search_uses_the_resource_values_captured_before_submission(panel, monkeypatch):
    app = panel.bound_library
    actual = app.search_page
    calls = []

    def search(*args, **kwargs):
        calls.append(kwargs['resources'])
        return actual(*args, **kwargs)

    monkeypatch.setattr(app, 'search_page', search)
    operation, complete, _ = submit(panel)
    for name in ('search_timeout', 'search_memory', 'search_disk'):
        getattr(panel, name).GetValue.side_effect = AssertionError('A worker read a native control.')
    page = operation()
    complete(page)
    assert len(calls) == 1
    assert (calls[0].timeout, calls[0].memory_bytes, calls[0].disk_bytes) == (
        300.0, 64 * 1024**2, 2048 * 1024**2)
    assert len(quotes(panel)) == 100


@pytest.mark.parametrize('withdrawal', ['options', 'workspace', 'library', 'root', 'panel', 'frame', 'topic', 'cancel'])
def test_withdrawn_search_owner_cannot_start_deferred_source_work(panel, monkeypatch, withdrawal):
    app = panel.bound_library
    original_root = app.root
    actual = app.search_page
    observed = Mock(wraps=actual)
    monkeypatch.setattr(app, 'search_page', observed)
    operation, _, _ = submit(panel)
    try:
        if withdrawal == 'options':
            panel.on_options_changed()
        elif withdrawal == 'workspace':
            panel.model.set_workspace('different-workspace')
        elif withdrawal == 'library':
            panel.frame.library = object()
        elif withdrawal == 'root':
            app.root = original_root / 'different-root'
        elif withdrawal == 'panel':
            panel._search_closed = True
        elif withdrawal == 'frame':
            panel.frame._closing = True
        elif withdrawal == 'topic':
            panel.bound_topic = 'different-topic'
        else:
            panel.frame.cancel_event.set()
        with pytest.raises(InterruptedError, match='changed'):
            operation()
        observed.assert_not_called()
    finally:
        app.root = original_root


def test_previous_owner_cleanup_must_complete_before_a_new_query(panel, monkeypatch):
    app = panel.bound_library
    actual_close = app.close_search
    actual_search = Mock(wraps=app.search_page)
    monkeypatch.setattr(app, 'search_page', actual_search)
    with monkeypatch.context() as patch:
        patch.setattr(app, 'close_search', lambda: False)
        operation, _, failed = submit(panel)
        with pytest.raises(RuntimeError, match='still releasing') as error:
            operation()
        failed(error.value)
        actual_search.assert_not_called()
        assert panel._navigation().number == 0 and not panel.model.hits
    assert actual_close() is True
    finish(panel)
    assert len(quotes(panel)) == 100
