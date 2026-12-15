"""Real saved-search mutations via UI handlers and simulated native dialogs."""
import ast
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.citations.anchors import format_citation
from carr_library.research.query_manager import QueryManager
from carr_library.ui.query_manager import QueryActions


@pytest.fixture
def setup(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research')
    topic = app.create_topic(workspace, 'Topic')
    assert app.add_text(workspace, 'Source', 'Railway source text.')['state'] == 'complete'
    hit, = app.search(workspace, 'Railway')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Independent researcher note.')
    frame = SimpleNamespace(library=app, active=(workspace, topic), working=False, busy=False,
        _closing=False, report=Mock(), run_job=Mock(), status=Mock(), cancel_event=Event(), book=object())
    dialogs = SimpleNamespace(choose=Mock(), definition=Mock(), text=Mock(), show=Mock())
    manager = QueryManager(app, workspace, topic)
    return QueryActions(frame, dialogs), manager, frame, dialogs


def test_create_note_query_and_cancelled_creation_preserve_evidence(setup):
    actions, manager, frame, dialogs = setup
    before = frame.library.evidence(*frame.active)
    dialogs.choose.return_value = 0
    dialogs.definition.return_value = dict(name='My notes', query='researcher', field='note', limit=3)
    actions.manage()
    saved, = manager.list().rows
    assert saved.field == 'note' and saved.limit == 3
    assert manager.run(saved)[0].evidence.note == before[0].note
    assert frame.library.evidence(*frame.active) == before
    dialogs.definition.return_value = None
    actions.manage()
    assert manager.list().rows == (saved,)


def test_edit_archive_restore_and_duplicate_use_existing_query_ids(setup):
    actions, manager, _, dialogs = setup
    original = manager.create('Original', 'Railway')
    dialogs.choose.side_effect = [1, 1]
    dialogs.definition.return_value = dict(name='Changed', query='researcher', field='note', limit=8)
    actions.manage()
    updated = manager.get(original.id)
    assert updated.query == 'researcher' and updated.field == 'note'
    dialogs.choose.side_effect = [1, 3]
    actions.manage()
    assert manager.get(original.id).archived
    dialogs.choose.side_effect = [1, 0]
    actions.manage()
    assert manager.get(original.id) == updated
    dialogs.choose.side_effect = [1, 2]
    dialogs.text.return_value = 'Independent copy'
    actions.manage()
    rows = manager.list().rows
    assert len(rows) == 2 and len({row.id for row in rows}) == 2
    assert {row.query for row in rows} == {'researcher'}


def test_competing_editor_change_is_not_overwritten_after_dialog(setup):
    actions, manager, frame, dialogs = setup
    original = manager.create('Original', 'Railway')
    dialogs.choose.side_effect = [1, 1]
    def competing_edit(*args):
        manager.update(original, 'Another editor', 'note', field='note', limit=4)
        return dict(name='Stale dialog', query='Railway', field='quote', limit=50)
    dialogs.definition.side_effect = competing_edit
    actions.manage()
    assert manager.get(original.id).name == 'Another editor'
    assert 'changed' in frame.report.call_args.args[0]


def test_scope_change_during_dialog_does_not_write_or_drop_notebook(setup):
    actions, manager, frame, dialogs = setup
    notebook = frame.book
    dialogs.choose.return_value = 0
    def changed(*args):
        frame.active = (frame.active[0], frame.library.create_topic(frame.active[0], 'Other'))
        return dict(name='Wrong scope', query='Railway', field='quote', limit=10)
    dialogs.definition.side_effect = changed
    actions.manage()
    assert manager.list().rows == () and frame.book is notebook
    assert 'changed' in frame.report.call_args.args[0]


def test_duplicate_names_remain_distinguishable_without_disclosing_long_ids(setup):
    actions, manager, _, dialogs = setup
    first = manager.create('Same title', 'Railway')
    manager.create('Same title', 'Railway')
    dialogs.choose.return_value = None
    actions.manage()
    choices = dialogs.choose.call_args.args[3]
    assert len(set(choices)) == 3
    assert first.id not in ' '.join(choices)


def test_query_manager_paginates_native_selection_list(setup):
    actions, manager, _, dialogs = setup
    for i in range(51):
        manager.create(f'Query {i:02}', 'Railway')
    dialogs.choose.side_effect = [51, None]
    actions.manage()
    assert dialogs.choose.call_count == 2
    first, second = [call.args[3] for call in dialogs.choose.call_args_list]
    assert 'Next page of saved searches' in first
    assert 'Previous page of saved searches' in second
    assert 'Query 50' in second[1] and 'Query 00' not in ' '.join(second)


def _native_formatter(monkeypatch):
    # Bind the formatter to the imported package in source and installed mode.
    # Native widget construction remains outside this headless test.
    from carr_library import ui as ui_package
    path = Path(ui_package.__file__).resolve().with_name('desktop_app.py')
    nodes = [node for node in ast.parse(path.read_text(encoding='utf-8')).body
             if isinstance(node, ast.FunctionDef) and node.name == 'format_topic_results']
    env = {'format_citation': format_citation}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), env)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app',
                        SimpleNamespace(format_topic_results=env['format_topic_results']))


def test_saved_search_runs_after_dialogs_and_displays_authenticated_results(setup, monkeypatch):
    actions, manager, frame, dialogs = setup
    _native_formatter(monkeypatch)
    manager.create('Source query', 'Railway')
    dialogs.choose.side_effect = [1, 0]
    actions.manage()
    dialogs.show.assert_not_called()
    _, operation, complete = frame.run_job.call_args.args
    result = operation()
    dialogs.show.assert_not_called()
    complete(result)
    text = dialogs.show.call_args.args[2]
    assert 'Exact quotation:' in text and 'Railway' in text
    assert 'Research note:' in text and 'Independent researcher note.' in text
    frame.status.SetFocus.assert_called_once()


@pytest.mark.parametrize('change', ['scope', 'definition', 'closing', 'late_cancel'])
def test_late_saved_query_results_do_not_appear_after_scope_or_definition_drift(setup, change):
    actions, manager, frame, dialogs = setup
    query = manager.create('Source query', 'Railway')
    dialogs.choose.side_effect = [1, 0]
    actions.manage()
    _, operation, complete = frame.run_job.call_args.args
    result = operation()
    if change == 'scope':
        frame.active = (frame.active[0], 'different')
    elif change == 'definition':
        manager.update(query, 'Changed', 'another')
    elif change == 'late_cancel':
        frame.cancel_event.set()
    else:
        frame._closing = True
    complete(result)
    dialogs.show.assert_not_called()


def test_live_cancellation_prevents_saved_query_results(setup):
    actions, manager, frame, dialogs = setup
    manager.create('Source query', 'Railway')
    dialogs.choose.side_effect = [1, 0]
    actions.manage()
    _, operation, _ = frame.run_job.call_args.args
    frame.cancel_event.set()
    with pytest.raises(TimeoutError):
        operation()
    dialogs.show.assert_not_called()


def test_busy_or_missing_topic_manager_never_opens_dialog(setup):
    actions, _, frame, dialogs = setup
    frame.working = True
    actions.manage()
    frame.working = False
    frame.active = (frame.active[0], None)
    actions.manage()
    dialogs.choose.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['read_stop', 'read_scope', 'read_close',
                                     'final_read_stop', 'final_read_scope', 'final_read_close',
                                     'format_stop', 'format_scope',
                                     'read_root', 'read_database',
                                     'final_read_root', 'final_read_database',
                                     'format_root', 'format_database', 'normal'])
def test_saved_search_rechecks_delivery_after_final_read_and_format(setup, monkeypatch, language, boundary):
    from contextlib import contextmanager
    from carr_library.ui.saved_search_labels import saved_search_translator
    actions, manager, frame, dialogs = setup
    query = manager.create('Previously saved search', 'Railway')
    scope = frame.active
    retained = frame.library.evidence(*scope)
    other = frame.library.create_topic(scope[0], 'Other topic')
    # Reopen the already persisted evidence and definition, not a mock store.
    frame.library = LibraryApp(frame.library.root)
    manager = QueryManager(frame.library, *scope)
    assert manager.get(query.id) == query
    assert frame.library.evidence(*scope) == retained
    frame.ui_language = language
    _native_formatter(monkeypatch)
    formatter = sys.modules['carr_library.ui.desktop_app'].format_topic_results
    dialogs.choose.side_effect = [1, 0]
    actions.manage()
    _, operation, complete = frame.run_job.call_args.args
    rows = operation()
    assert len(rows) == 1 and rows[0].evidence == retained[0]
    tr = saved_search_translator(frame)
    expected = formatter(rows, tr=tr)
    read = frame.library.read
    original_location = (frame.library.root, frame.library.database)
    observed = []

    def interrupt():
        observed.append(boundary)
        if boundary.endswith('_stop'):
            frame.cancel_event.set()
        elif boundary.endswith('_scope'):
            frame.active = (scope[0], other)
        elif boundary.endswith('_close'):
            frame._closing = True
        elif boundary.endswith('_root'):
            frame.library.root = original_location[0].with_name('other-library')
        elif boundary.endswith('_database'):
            frame.library.database = original_location[1].with_name('other.sqlite')

    read_count = 0

    @contextmanager
    def observed_read(*args, **kwargs):
        nonlocal read_count
        with read(*args, **kwargs) as db:
            yield db
        read_count += 1
        target_read = 2 if boundary.startswith('final_read_') else 1
        if read_count == target_read:
            interrupt()  # The real SQLite read has completely settled.

    def observed_format(*args, **kwargs):
        value = formatter(*args, **kwargs)
        interrupt()
        return value

    with monkeypatch.context() as patch:
        if boundary.startswith(('read_', 'final_read_')):
            patch.setattr(frame.library, 'read', observed_read)
        elif boundary.startswith('format_'):
            patch.setattr(sys.modules['carr_library.ui.desktop_app'], 'format_topic_results', observed_format)
        complete(rows)
    if boundary != 'normal':
        assert observed == [boundary]
        dialogs.show.assert_not_called()
        frame.status.SetFocus.assert_not_called()
        if boundary.endswith('_stop'):
            assert frame.report.call_args.args[0] == tr('Saved search cancelled. No results were displayed.')
        frame.cancel_event.clear()
        frame.active = scope
        frame._closing = False
        frame.library.root, frame.library.database = original_location
        complete(rows)  # A duplicate late callback cannot resurrect the result.
        dialogs.show.assert_not_called()
        dialogs.choose.side_effect = [1, 0]
        actions.manage()
        _, retry, accepted = frame.run_job.call_args.args
        accepted(retry())
    dialogs.show.assert_called_once_with(frame, query.name, expected)
    frame.status.SetFocus.assert_called_once_with()
    reopened = LibraryApp(frame.library.root)
    assert QueryManager(reopened, *scope).get(query.id) == query
    assert reopened.evidence(*scope) == retained


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_saved_search_definition_edited_during_format_requires_fresh_run(setup, monkeypatch, language):
    from carr_library.ui.saved_search_labels import saved_search_translator
    actions, manager, frame, dialogs = setup
    query = manager.create('Previously saved search', 'Railway')
    scope = frame.active
    retained = frame.library.evidence(*scope)
    frame.library = LibraryApp(frame.library.root)
    manager = QueryManager(frame.library, *scope)
    assert manager.get(query.id) == query
    frame.ui_language = language
    _native_formatter(monkeypatch)
    native = sys.modules['carr_library.ui.desktop_app']
    formatter = native.format_topic_results
    dialogs.choose.side_effect = [1, 0]
    actions.manage()
    _, operation, complete = frame.run_job.call_args.args
    rows = operation()
    assert len(rows) == 1 and rows[0].evidence == retained[0]
    edits = []

    def format_then_edit(*args, **kwargs):
        presentation = formatter(*args, **kwargs)
        # A separate editor commits to the actual reopened SQLite library.
        editor = QueryManager(LibraryApp(frame.library.root), *scope)
        edits.append(editor.update(query, 'Edited search', 'unmatched-new-criterion'))
        return presentation

    with monkeypatch.context() as patch:
        patch.setattr(native, 'format_topic_results', format_then_edit)
        complete(rows)
    edited, = edits
    assert manager.get(query.id) == edited
    dialogs.show.assert_not_called()
    frame.status.SetFocus.assert_not_called()
    tr = saved_search_translator(frame)
    assert frame.report.call_args.args[0] == tr('The saved search changed. Run its current definition again.')
    complete(rows)
    dialogs.show.assert_not_called()
    dialogs.choose.side_effect = [1, 0]
    actions.manage()
    _, retry, accepted = frame.run_job.call_args.args
    result = retry()
    assert result == ()
    accepted(result)
    dialogs.show.assert_called_once_with(frame, edited.name, formatter(result, tr=tr))
    frame.status.SetFocus.assert_called_once_with()
    reopened = LibraryApp(frame.library.root)
    assert QueryManager(reopened, *scope).get(query.id) == edited
    assert reopened.evidence(*scope) == retained
