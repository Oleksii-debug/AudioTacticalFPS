"""Cursor-only navigation and real service workflows; not native wx/NVDA proof."""
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library.search.pagination import MAX_CURSOR_BYTES
from carr_library.ui.federated_search import SearchCenter, SearchOptions
from carr_library.ui.search_paging import PageHistory


def _fixture_module(name, path):
    """Load only the checked-in peer fixture, also under standalone pytest."""
    spec = spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError('The exact search fixture is unavailable: ' + str(path))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_TESTS = Path(__file__).resolve().parents[1]
_federated = _fixture_module('carr_paging_federated_fixture',
                            _TESTS / 'ui' / 'test_federated_search.py')
Frame, View, Dialogs = _federated.Frame, _federated.View, _federated.Dialogs
publish_text_corpus = _fixture_module('carr_paging_corpus_fixture',
    _TESTS / 'search' / 'test_search_pagination.py').publish_text_corpus


class PagingView(View):
    def __init__(self):
        super().__init__()
        self.navigation = (False, False)
        self.navigation_history = []

    def set_paging(self, previous, following):
        self.navigation = bool(previous), bool(following)
        self.navigation_history.append(self.navigation)


@pytest.fixture
def paged_center(tmp_path):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Paged native workflow source')
    topic = app.create_topic(workspace, 'Unchanged active notebook')
    identities, _ = publish_text_corpus(app, workspace, count=3)
    frame, view = Frame(app, workspace, topic), PagingView()
    controller = SearchCenter(frame, view, dialogs=Dialogs())
    options = SearchOptions((workspace,), 'Needle', limit_per_library=1, paged=True)
    return app, workspace, topic, identities, frame, view, controller, options


def test_next_previous_rerun_source_and_never_reuse_old_result_handles(paged_center):
    app, workspace, topic, identities, frame, view, controller, options = paged_center
    host_note = frame.unsaved_note
    controller.search(options)
    first = controller.rows[0]
    assert first.result.edition_id == identities[0] and view.navigation == (False, True)
    assert 'Page 1:' in view.messages[-1] and 'never a global score' in view.messages[-1]
    controller.next_page()
    second = controller.rows[0]
    assert second.result.edition_id == identities[1] and view.navigation == (True, True)
    with pytest.raises(ValueError, match='latest completed'):
        controller.service.copy(first)
    controller.next_page()
    assert controller.rows[0].result.edition_id == identities[2]
    assert view.navigation == (True, False) and 'All selected source batches examined' in view.messages[-1]
    controller.previous_page()
    current = controller.rows[0]
    assert current.result.edition_id == identities[1] and current is not second
    assert current.result.ref != second.result.ref and view.navigation == (True, True)
    with pytest.raises(ValueError, match='latest completed'):
        controller.service.copy(second)
    controller.copy('quote')
    assert view.copied[-1] == 'Needle source text.'
    assert frame.active == (workspace, topic) and frame.unsaved_note == host_note
    assert app._selections == {}


def test_changed_options_clear_navigation_and_withdraw_previous_actions(paged_center):
    _, _, _, _, _, view, controller, options = paged_center
    controller.search(options)
    previous = controller.rows[0]
    controller.next_page()
    controller.options_changed()
    assert controller.rows == () and view.navigation == (False, False)
    assert not controller.paging.can_previous and not controller.paging.can_next
    with pytest.raises(ValueError, match='latest completed'):
        controller.service.copy(previous)
    controller.next_page()
    assert controller.rows == ()
    controller.search(replace(options, query='absent'))
    assert controller.rows == () and not controller.paging.can_next


def test_stale_page_reports_restart_and_does_not_display_partial_new_results(paged_center):
    app, workspace, _, identities, _, view, controller, options = paged_center
    controller.search(options)
    app.update_metadata(workspace, identities[-1], title='Changed source title')
    controller.next_page()
    assert controller.rows == () and not view.labels and view.navigation == (False, False)
    assert 'changed' in view.messages[-1] and 'Search again' in view.messages[-1]
    assert not controller.running


def test_deferred_navigation_cannot_repopulate_changed_notebook_scope(paged_center):
    _, _, _, _, frame, view, controller, options = paged_center
    controller.search(options)
    frame.deferred = True
    controller.next_page()
    assert controller.running and frame.pending
    frame.active = ('other-library', None)
    frame.finish()
    assert controller.rows == () and not view.labels and not controller.running
    assert 'changed' in view.messages[-1] or 'cancelled' in view.messages[-1].lower()


def test_page_history_bounds_only_cursors_and_retains_forward_continuation():
    history = PageHistory(max_bytes=MAX_CURSOR_BYTES)
    history.accept('first', None, 'a' * 4000, 1)
    for number in range(2, 9):
        requested = history.request('next')
        history.accept('next', requested, str(number) * 4000, number)
        assert history.bytes <= history.max_bytes
        assert all(item is None or type(item) is str for item in history.previous)
    assert history.expired and history.can_next and history.can_previous
    assert 'expired' in history.history_notice
    requested = history.request('previous')
    history.accept('previous', requested, 'following', 7)
    assert history.current_cursor == requested and history.can_next
    history.reset()
    assert history.page_number == 0 and history.bytes == 0 and not history.expired
    assert not history.can_next and not history.can_previous


def test_history_rejects_a_result_for_a_changed_requested_cursor():
    history = PageHistory()
    history.accept('first', None, 'next', 1)
    before = (history.current_cursor, history.next_cursor, tuple(history.previous))
    with pytest.raises(ValueError, match='changed'):
        history.accept('next', 'wrong', None, 2)
    assert (history.current_cursor, history.next_cursor, tuple(history.previous)) == before
    with pytest.raises(ValueError):
        history.accept('next', 'next', 'x' * (MAX_CURSOR_BYTES + 1), 2)
    assert (history.current_cursor, history.next_cursor, tuple(history.previous)) == before


@pytest.mark.parametrize('maximum', (True, 0, MAX_CURSOR_BYTES - 1, 64 * 1024 * 1024 + 1))
def test_history_metadata_budget_is_explicit(maximum):
    with pytest.raises(ValueError):
        PageHistory(max_bytes=maximum)


def test_native_options_allow_explicitly_selected_libraries_beyond_20():
    ids = tuple(f'library-{number}' for number in range(25))
    assert SearchOptions(ids, 'Needle', paged=True).validate().workspaces == ids
    with pytest.raises(ValueError, match='20 libraries'):
        SearchOptions(ids, 'Needle').validate()

# Incoming desktop paging regressions use the existing PageHistory owner.
import ast
from importlib.util import find_spec
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from carr_library.ui.search_model import Hit, SearchModel


def test_navigation_retains_bounded_back_history_without_claiming_full_history():
    nav = PageHistory(max_bytes=MAX_CURSOR_BYTES)
    nav.accept('first', None, '1' * 1000, 1)
    for number in range(2, 150):
        requested = nav.request('next')
        nav.accept('next', requested, str(number).zfill(4) * 250, number)
        assert nav.bytes <= MAX_CURSOR_BYTES
    assert nav.page_number == 149 and nav.expired and nav.previous
    count = len(nav.previous)
    for _ in range(count):
        target, later = nav.request('previous'), nav.current_cursor
        nav.accept('previous', target, later, nav.page_number - 1)
    assert not nav.can_previous and nav.can_next and nav.page_number == 149 - count
    with pytest.raises(ValueError, match='unavailable'):
        nav.request('previous')


def test_failed_or_stale_completion_does_not_advance_navigation():
    nav = PageHistory()
    nav.accept('first', None, 'next', 1)
    previous = (nav.page_number, nav.current_cursor, nav.next_cursor, tuple(nav.previous))
    with pytest.raises(ValueError, match='changed'):
        nav.accept('next', 'different', None, 2)
    assert (nav.page_number, nav.current_cursor, nav.next_cursor, tuple(nav.previous)) == previous
    nav.reset()
    assert nav.page_number == 0 and nav.current_cursor is nav.next_cursor is None and not nav.previous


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
    panel.filters, panel.results = {}, {}
    panel._context_epoch = 0
    panel.grid, panel.details, panel.status = Mock(), Mock(), Mock()
    panel._refresh_details = Mock()
    panel.paging = PageHistory()
    panel.previous_page_button, panel.next_page_button = Mock(), Mock()
    panel.frame = SimpleNamespace(working=False, cancel_event=Event(), run_job=Mock(),
                                  library=app, report=Mock())
    panel.bound_library = app
    return panel


def submit(panel, direction='first'):
    panel.on_search(None, direction=direction)
    _, operation, complete, failed = panel.frame.run_job.call_args.args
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
    assert panel.paging.page_number == 1
    panel.previous_page_button.Enable.assert_called_with(False)
    panel.next_page_button.Enable.assert_called_with(True)
    finish(panel, 'next')
    second = quotes(panel)
    assert len(second) == 100 and not set(initial).intersection(second)
    finish(panel, 'previous')
    assert quotes(panel) == initial and panel.paging.page_number == 1
    finish(panel, 'next')
    assert quotes(panel) == second
    last = finish(panel, 'next')
    assert len(last.results) == 5 and last.next_cursor is None
    assert len(set(initial + second + quotes(panel))) == 205
    panel.next_page_button.Enable.assert_called_with(False)
    assert 'All selected source batches examined' in panel.status.ChangeValue.call_args.args[0]


def test_failed_next_page_keeps_retry_cursor_and_cannot_display_tampered_original(panel):
    finish(panel)
    nav = panel.paging
    before = (nav.page_number, nav.current_cursor, nav.next_cursor)
    operation, _, failed = submit(panel, 'next')
    original, = panel.bound_library.assets_dir.glob('*.txt')
    data = original.read_bytes()
    original.write_bytes(data.replace(b'Railway', b'Changed'))
    with pytest.raises(ValueError) as error:
        operation()
    failed(error.value)
    assert (nav.page_number, nav.current_cursor, nav.next_cursor) == before
    assert not panel.results and not panel.model.hits
    panel.next_page_button.Enable.assert_called_with(True)
    assert 'Search page not completed' in panel.status.ChangeValue.call_args.args[0]
    original.write_bytes(data)
    finish(panel, 'next')
    assert nav.page_number == 2


def test_options_change_withdraws_cursor_and_ignores_already_queued_completion(panel):
    finish(panel)
    operation, complete, failed = submit(panel, 'next')
    page = operation()
    panel.on_options_changed()
    before = panel.status.ChangeValue.call_count
    complete(page)
    failed(ValueError('old request'))
    assert panel.status.ChangeValue.call_count == before
    assert panel.paging.page_number == 0 and not panel.results
    panel.next_page_button.Enable.assert_called_with(False)


def test_late_success_and_failure_after_library_change_cannot_update_panel(panel):
    operation, complete, failed = submit(panel)
    page = operation()
    panel.frame.library = object()
    before = panel.status.ChangeValue.call_count
    complete(page)
    failed(ValueError('old library'))
    assert panel.status.ChangeValue.call_count == before
    assert panel.paging.page_number == 0 and not panel.results
