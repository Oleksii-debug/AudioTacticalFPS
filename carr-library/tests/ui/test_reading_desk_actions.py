"""Real-library reader/controller checks with explicit native-dialog doubles."""
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.reader.reading_state import ReadingState
from carr_library.ui.reading_desk import (
    ReaderController, ReadingActions, _chosen, location_text,
)


@pytest.fixture
def source(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Reading library')
    raw = 'Перший сегмент.\r\nPreserved line.\fSecond source segment.\fTretí segment.'
    book = app.add_text(workspace, 'Source book', raw, authors=('Reader test author',))
    desk = ReadingDesk(app, workspace, book['edition'])
    return app, workspace, book, desk, raw


def test_full_source_reading_resume_and_session_history(source):
    app, workspace, book, desk, raw = source
    state = ReadingState(app.root)
    reader = ReaderController(desk, state)
    assert reader.start().raw_text == raw.split('\f')[0]
    assert reader.move(1).ordinal == 2
    assert reader.go(3).raw_text == raw.split('\f')[2]
    assert reader.history_move(-1).ordinal == 2
    assert reader.history_move(-1).ordinal == 1
    assert reader.history_move(1).ordinal == 2
    reopened = ReaderController(ReadingDesk(app, workspace, book['edition']), ReadingState(app.root))
    assert reopened.start().ordinal == 2
    assert 'screen reader cursor' in location_text(reopened.current)
    assert app._selections == {}


def test_reading_copy_preparation_is_background_and_preserves_exact_source(source, monkeypatch):
    from unittest.mock import Mock
    from carr_library.ui.reading_desk import ReadingDialog
    from carr_library.ui import narration_editor
    app, workspace, book, desk, raw = source
    controller = ReaderController(desk, ReadingState(app.root))
    controller.start()
    dialog = object.__new__(ReadingDialog)
    dialog.controller = controller
    dialog.dialog, dialog.text = Mock(), Mock()
    dialog._run = Mock()
    opened = Mock()
    monkeypatch.setattr(narration_editor, 'open_narration_editor', opened)
    dialog.edit_reading_copy()
    opened.assert_not_called()
    title, prepare, finish = dialog._run.call_args.args
    assert title == 'Preparing editable reading copy'
    page = prepare()
    page = replace(page, metadata=replace(page.metadata, title='A' * 400))
    finish(page)
    project = opened.call_args.args[2]
    assert len(project.title) == 200
    assert project.original_text == raw.split('\f')[0]
    assert project.source_location == controller.current.location
    assert project.current_text == project.original_text
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw
    dialog.text.SetFocus.assert_called_once()


def test_history_forward_tail_is_replaced_after_new_navigation(source):
    app, _, _, desk, _ = source
    reader = ReaderController(desk, ReadingState(app.root))
    reader.start()
    reader.go(2)
    reader.go(3)
    reader.history_move(-1)
    reader.go(1)
    with pytest.raises(ValueError, match='no further'):
        reader.history_move(1)
    assert [location.index for location in reader.history] == [1, 2, 1]


@pytest.mark.parametrize('bad', [-1, 0, 4, True, 1.0, '1', None])
def test_invalid_reading_position_does_not_change_resume(source, bad):
    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    reader = ReaderController(desk, state)
    first = reader.start()
    with pytest.raises(ValueError):
        reader.go(bad)
    assert reader.current == first
    assert state.resume(workspace, book['edition']) == first.location
    assert reader.history == [first.location]


def test_stale_resume_is_not_silently_retargeted(source):
    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    stale = replace(desk.page(2).location, revision='old-revision')
    state.remember(stale)
    reader = ReaderController(desk, state)
    with pytest.raises(ValueError, match='different'):
        reader.start()
    assert reader.current is None
    assert state.resume(workspace, book['edition']) == stale
    assert reader.go(1).ordinal == 1  # Explicit Start at first source location.
    assert state.resume(workspace, book['edition']) == reader.current.location


def test_failed_resume_save_keeps_reading_available_without_claiming_saved(source, monkeypatch):
    app, workspace, book, desk, raw = source
    state = ReadingState(app.root)
    reader = ReaderController(desk, state)
    reader.start()
    previous = state.resume(workspace, book['edition'])

    def failed(_location, **kwargs):
        raise OSError('Synthetic disk full')
    monkeypatch.setattr(state, 'remember', failed)
    assert reader.go(2).raw_text == raw.split('\f')[1]
    assert 'could not be saved' in reader.save_warning
    assert state.resume(workspace, book['edition']) == previous


def test_late_cancel_before_native_display_never_moves_resume_or_history(source):
    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    cancelled = Event()
    reader = ReaderController(desk, state, cancelled=cancelled.is_set, defer_display=True)
    first = reader.start()
    assert state.resume(workspace, book['edition']) is None
    reader.accept(first)  # Native _page calls accept only after showing text.
    pending = reader.go(2)
    assert reader.current.ordinal == 1 and len(reader.history) == 1
    cancelled.set()
    with pytest.raises(TimeoutError):
        reader.accept(pending)
    assert reader.current.ordinal == 1 and len(reader.history) == 1
    assert state.resume(workspace, book['edition']).index == 1


def test_scope_change_before_native_display_never_saves_unseen_page(source):
    app, workspace, book, desk, _ = source
    reader = ReaderController(desk, ReadingState(app.root), defer_display=True)
    pending = reader.start()

    def changed():
        raise ValueError('Library changed')
    reader.guard = changed
    with pytest.raises(ValueError, match='Library changed'):
        reader.accept(pending)
    assert reader.current is None and not reader.history
    assert ReadingState(app.root).resume(workspace, book['edition']) is None


def test_archived_workspace_cannot_list_or_modify_existing_bookmark(source):
    app, workspace, _, desk, _ = source
    reader = ReaderController(desk, ReadingState(app.root))
    location = reader.start().location
    bookmark = reader.add_bookmark('Private bookmark', location)
    app.archive_workspace(workspace)
    with pytest.raises(ValueError, match='archived'):
        reader.bookmarks()
    with pytest.raises(ValueError, match='archived'):
        reader.rename_bookmark(bookmark, 'Changed')


def test_bookmark_lifecycle_preserves_source_and_binds_exact_location(source):
    app, workspace, book, desk, raw = source
    reader = ReaderController(desk, ReadingState(app.root))
    second = reader.go(2)
    bookmark = reader.add_bookmark('Review this section', second.location)
    reader.go(1)
    assert reader.open_bookmark(bookmark) == second
    renamed = reader.rename_bookmark(bookmark, 'Seminar reading')
    assert renamed.location == second.location and renamed.label == 'Seminar reading'
    with pytest.raises(ValueError, match='changed'):
        reader.delete_bookmark(bookmark)
    reader.delete_bookmark(renamed)
    assert reader.bookmarks() == ()
    assert [desk.page(index).raw_text for index in range(1, 4)] == raw.split('\f')
    assert app._selections == {}


def test_changed_selection_cannot_save_bookmark_for_different_page(source):
    app, _, _, desk, _ = source
    reader = ReaderController(desk, ReadingState(app.root))
    first = reader.start()
    reader.go(2)
    with pytest.raises(ValueError, match='position changed'):
        reader.add_bookmark('Wrong page', first.location)
    assert reader.bookmarks() == ()


def test_cancelled_or_changed_scope_never_saves_or_changes_history(source):
    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    cancelled = Event()
    reader = ReaderController(desk, state, cancelled=cancelled.is_set)
    initial = reader.start()
    cancelled.set()
    with pytest.raises(TimeoutError):
        reader.go(2)
    assert reader.current == initial and len(reader.history) == 1
    cancelled.clear()

    def changed():
        raise ValueError('Library changed')
    reader.guard = changed
    with pytest.raises(ValueError, match='Library changed'):
        reader.go(2)
    assert state.resume(workspace, book['edition']) == initial.location


@pytest.mark.parametrize('index', [-1, 2, True, 0.0, None])
def test_native_choice_cannot_use_negative_or_coerced_selection(index):
    with pytest.raises(ValueError, match='Choose'):
        _chosen(index, ('first', 'second'))


class Control:
    def __init__(self):
        self.focused = False
    def SetFocus(self):
        self.focused = True


class Frame:
    def __init__(self, app, workspace):
        self.library, self.active = app, (workspace, None)
        self.working = self.busy = self._closing = False
        self.cancel_event = Event()
        self.choice, self.status, self.books = Control(), Control(), Control()
        rows = {row.edition_id: row for row in app.browse(workspace)}
        self.selected = next(iter(rows), None)
        self.catalog = SimpleNamespace(workspace=workspace, ready=True, rows=rows, books=self.books,
                                       _selection=lambda: (None, None, self.selected))
        self.book = SimpleNamespace(GetPage=lambda _i: self.catalog)
        self.evidence = SimpleNamespace(note='Unsaved private note')
        self.messages, self.jobs, self.pending = [], [], None
        self.before_operation = None

    def report(self, message):
        self.messages.append(message)

    def run_job(self, title, operation, done=None):
        self.jobs.append(title)
        self.cancel_event.clear()
        if self.before_operation is not None:
            callback, self.before_operation = self.before_operation, None
            callback()
        result = operation()
        if done is not None:
            done(result)


class Dialogs:
    def __init__(self, answer=None, path=None, during=None):
        self.answer, self.chosen_path, self.during = answer, path, during
    def choose(self, *args):
        if self.during:
            callback, self.during = self.during, None
            callback()
        return self.answer
    def path(self, *args, **kwargs):
        if self.during:
            callback, self.during = self.during, None
            callback()
        return self.chosen_path


def test_open_selected_book_preserves_unsaved_notes_and_restores_focus(source):
    app, workspace, _, _, raw = source
    frame = Frame(app, workspace)
    opened = []

    class Reader:
        def __init__(self, parent, desk, state, guard):
            self.reader = ReaderController(desk, state, guard)
        def show(self):
            opened.append(self.reader.start().raw_text)
    ReadingActions(frame, reader_factory=Reader).open_book()
    assert opened == [raw.split('\f')[0]]
    assert frame.evidence.note == 'Unsaved private note'
    assert frame.books.focused


def test_stale_scope_cannot_open_previous_library(source):
    app, workspace, _, _, _ = source
    frame = Frame(app, workspace)
    frame.before_operation = lambda: setattr(frame, 'active', ('another', None))
    ReadingActions(frame, reader_factory=lambda *args: pytest.fail('Must not show stale reader')).open_book()
    assert 'changed' in frame.messages[-1]
    assert not frame.books.focused


def test_negative_book_chooser_does_not_open_last_book(source):
    app, workspace, _, _, _ = source
    frame = Frame(app, workspace)
    frame.selected = None
    ReadingActions(frame, dialogs=Dialogs(-1),
                   reader_factory=lambda *args: pytest.fail('No book was selected')).open_book()
    assert 'Choose one item' in frame.messages[-1]


@pytest.fixture(scope='module')
def paged_books(tmp_path_factory):
    app = LibraryApp(tmp_path_factory.mktemp('reader-book-pages') / 'library')
    workspace = app.create_workspace('Large reading library')
    originals = {}
    for index in range(205):
        raw = f'Original source {index}: Українська й English, без змін.'
        book = app.add_text(workspace, f'Book {index:03}', raw)
        originals[book['edition']] = raw
    rows = app.browse(workspace, limit=500)
    assert len(rows) == 205
    return app, workspace, rows, originals


def test_read_menu_pages_forward_back_and_opens_exact_book_after_200(paged_books, monkeypatch):
    app, workspace, rows, originals = paged_books
    frame = Frame(app, workspace)
    frame.selected = None
    opened, requests, pages = [], [], []
    original_browse = app.browse

    def browse(scope, **filters):
        requests.append((scope, filters))
        return original_browse(scope, **filters)
    monkeypatch.setattr(app, 'browse', browse)

    class PagedDialogs:
        def choose(self, parent, title, prompt, labels):
            pages.append((prompt, tuple(labels)))
            if len(pages) in (1, 3):
                return labels.index('Next page of books')
            if len(pages) == 2:
                assert 'Next page of books' not in labels
                return labels.index('Previous page of books')
            assert len(pages) == 4
            assert labels[4].endswith('ID ' + rows[204].edition_id)
            return 4

    class Reader:
        def __init__(self, parent, desk, state, guard):
            self.controller = ReaderController(desk, state, guard)
        def show(self):
            page = self.controller.start()
            opened.append((page.location.edition, page.raw_text))

    ReadingActions(frame, dialogs=PagedDialogs(), reader_factory=Reader).open_book()
    assert opened == [(rows[204].edition_id, originals[rows[204].edition_id])]
    assert [filters['after'] for _, filters in requests] == [None, rows[199].edition_id, None, rows[199].edition_id]
    assert all(scope == workspace and filters['limit'] == 201 for scope, filters in requests)
    assert [len(labels) for _, labels in pages] == [201, 6, 201, 6]
    assert pages[0] == pages[2] and pages[1] == pages[3]
    assert frame.books.focused and frame.evidence.note == 'Unsaved private note'
    assert app._selections == {}
    assert all(app.assets.resolve(row.asset).read_bytes().decode('utf-8') == originals[row.edition_id]
               for row in rows)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_read_menu_cancel_on_second_page_restores_focus(paged_books, language):
    app, workspace, _, _ = paged_books
    frame = Frame(app, workspace)
    frame.selected, frame.ui_language = None, language
    prompts = []

    class PagedDialogs:
        def choose(self, parent, title, prompt, labels):
            prompts.append(prompt)
            if len(prompts) == 1:
                return labels.index('Наступна сторінка книг' if language == 'uk' else 'Next page of books')
            assert len(prompts) == 2
            assert labels[-1] == ('Попередня сторінка книг' if language == 'uk' else 'Previous page of books')
            return None

    ReadingActions(frame, dialogs=PagedDialogs(),
                   reader_factory=lambda *args: pytest.fail('Cancelled chooser must not open a reader')).open_book()
    assert prompts == (['Виберіть книгу. Сторінка списку 1.', 'Виберіть книгу. Сторінка списку 2.']
                       if language == 'uk' else ['Choose a book. List page 1.', 'Choose a book. List page 2.'])
    assert len(frame.jobs) == 2
    assert frame.books.focused and not frame.messages


@pytest.mark.parametrize('change', ['cancel', 'workspace', 'closing'])
def test_read_menu_paging_refuses_stale_or_cancelled_modal(paged_books, change):
    app, workspace, _, _ = paged_books
    frame = Frame(app, workspace)
    frame.selected = None

    class ChangedDialogs:
        def choose(self, parent, title, prompt, labels):
            if change == 'cancel':
                frame.cancel_event.set()
            elif change == 'workspace':
                frame.active = ('another-library', None)
            else:
                frame._closing = True
            return labels.index('Next page of books')

    ReadingActions(frame, dialogs=ChangedDialogs(),
                   reader_factory=lambda *args: pytest.fail('Stale chooser must not open a reader')).open_book()
    assert len(frame.jobs) == 1
    assert ('cancelled' if change == 'cancel' else 'changed') in frame.messages[-1]


def test_read_menu_new_attempt_does_not_inherit_previous_operation_cancel(source):
    app, workspace, _, _, _ = source
    frame = Frame(app, workspace)
    frame.selected = None
    frame.cancel_event.set()
    ReadingActions(frame, dialogs=Dialogs(None),
                   reader_factory=lambda *args: pytest.fail('Cancelled chooser must not open a reader')).open_book()
    assert frame.jobs == ['Loading books for reading']
    assert frame.books.focused and not frame.messages


def test_reading_export_import_uses_real_guarded_writer_and_retains_notes(source, tmp_path):
    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    state.remember(desk.page(2).location)
    item = state.add_bookmark(desk.page(3).location, 'Seminar')
    target = tmp_path / 'reading.json'
    frame = Frame(app, workspace)
    actions = ReadingActions(frame, dialogs=Dialogs(path=target))
    actions.export_state()
    assert target.is_file() and 'Seminar' in target.read_text(encoding='utf-8')
    state.delete_bookmark(workspace, book['edition'], item.id)
    assert not state.bookmarks(workspace, book['edition'])
    actions.import_state()
    assert state.bookmarks(workspace, book['edition'])[0].label == 'Seminar'
    assert frame.evidence.note == 'Unsaved private note'


def test_state_export_does_not_overwrite_private_database(source):
    app, workspace, _, _, _ = source
    before = app.database.read_bytes()
    frame = Frame(app, workspace)
    ReadingActions(frame, dialogs=Dialogs(path=app.database)).export_state()
    assert app.database.read_bytes() == before
    assert 'outside' in frame.messages[-1]


def test_import_rejects_stale_source_before_bookmark_publication(source, tmp_path):
    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    item = state.add_bookmark(desk.page(3).location, 'Stale bookmark')
    target = tmp_path / 'stale.json'
    target.write_text(state.export_state(workspace), encoding='utf-8')
    state.delete_bookmark(workspace, book['edition'], item.id)
    app.archive_workspace(workspace)
    frame = Frame.__new__(Frame)
    frame.library, frame.active = app, (workspace, None)
    frame.working = frame.busy = frame._closing = False
    frame.cancel_event, frame.messages, frame.jobs = Event(), [], []
    frame.before_operation = None
    ReadingActions(frame, dialogs=Dialogs(path=target)).import_state()
    assert 'archived' in frame.messages[-1]
    assert state.bookmarks(workspace, book['edition']) == ()


@pytest.mark.parametrize('existing', [False, True], ids=['new', 'confirmed-existing'])
def test_reading_state_export_keeps_destination_changes_after_selection(
        source, tmp_path, monkeypatch, existing):
    app, workspace, _, _, _ = source
    frame = Frame(app, workspace)
    target = tmp_path / 'reading-state.json'
    if existing:
        target.write_bytes(b'Approved previous reading state')
    monkeypatch.setattr('carr_library.ui.export_destination._confirm_replace', lambda *_: True)
    frame.before_operation = lambda: target.write_bytes(b'Externally changed reading state')
    ReadingActions(frame, dialogs=Dialogs(path=target)).export_state()
    assert target.read_bytes() == b'Externally changed reading state'
    assert 'destination changed' in frame.messages[-1]


def test_reading_export_reports_saved_receipt_without_losing_cleanup_notice(source, tmp_path, monkeypatch):
    from carr_library.research.export_file import ExportReceipt
    from carr_library.ui import reading_desk as ui
    app, workspace, _, _, _ = source
    target = tmp_path / 'reading.json'
    frame = Frame(app, workspace)
    writer, receipts = ui.write_export, []
    def saved(*args, **kwargs):
        receipt = writer(*args, **kwargs)
        receipts.append(receipt)
        return ExportReceipt(receipt.path, 'Saved; temporary cleanup needs attention.')
    monkeypatch.setattr(ui, 'write_export', saved)
    ReadingActions(frame, dialogs=Dialogs(path=target)).export_state()
    assert len(receipts) == 1 and target.is_file()
    assert 'Saved; temporary cleanup needs attention.' in frame.messages[-1]


def test_reading_export_honours_cancellation_during_final_staging(source, tmp_path, monkeypatch):
    from carr_library.research import export_file
    app, workspace, _, _, _ = source
    target = tmp_path / 'reading.json'
    frame = Frame(app, workspace)
    original = export_file.os.fsync
    def flush_then_cancel(descriptor):
        original(descriptor)
        frame.cancel_event.set()
    monkeypatch.setattr(export_file.os, 'fsync', flush_then_cancel)
    ReadingActions(frame, dialogs=Dialogs(path=target)).export_state()
    assert not target.exists() and not list(tmp_path.glob('.research-export-*'))
    assert 'cancelled' in frame.messages[-1]


def _queued_state_transfer(source, tmp_path, action):
    app, workspace, book, desk, raw = source
    state = ReadingState(app.root)
    state.remember(desk.page(2).location)
    bookmark = state.add_bookmark(desk.page(3).location, 'Retained seminar bookmark')
    target = tmp_path / 'reading-state.json'
    if action == 'import':
        target.write_text(state.export_state(workspace), encoding='utf-8')
        state.delete_bookmark(workspace, book['edition'], bookmark.id)
    frame = Frame(app, workspace)
    pending = []

    def enqueue(title, operation, done):
        frame.jobs.append(title)
        frame.cancel_event.clear()
        pending.append((operation, done))

    frame.run_job = enqueue
    actions = ReadingActions(frame, dialogs=Dialogs(path=target))
    getattr(actions, action + '_state')()
    assert len(pending) == 1
    return frame, target, pending[0], bookmark


@pytest.mark.parametrize('action', ['export', 'import'])
@pytest.mark.parametrize('change', ['workspace', 'topic', 'library', 'closed'])
def test_state_transfer_keeps_committed_result_without_reporting_to_a_new_context(
        source, tmp_path, action, change):
    app, workspace, book, desk, raw = source
    frame, target, (operation, done), bookmark = _queued_state_transfer(source, tmp_path, action)
    result = operation()
    exported_bytes = target.read_bytes()
    state_bytes = (app.root / 'reading-state.json').read_bytes()
    if change == 'workspace':
        frame.active = ('another-library', None)
    elif change == 'topic':
        frame.active = (workspace, 'another-topic')
    elif change == 'library':
        frame.library = SimpleNamespace(root=tmp_path / 'another-root')
    else:
        frame._closing = True
    frame.report('Current context has its own status.')
    done(result)
    assert frame.messages == ['Current context has its own status.']
    assert target.read_bytes() == exported_bytes
    assert (app.root / 'reading-state.json').read_bytes() == state_bytes
    assert ReadingState(app.root).resume(workspace, book['edition']) == desk.page(2).location
    assert ReadingState(app.root).bookmarks(workspace, book['edition']) == (bookmark,)
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw
    assert frame.evidence.note == 'Unsaved private note'


@pytest.mark.parametrize('action', ['export', 'import'])
def test_state_transfer_reports_a_committed_result_after_late_cancel(source, tmp_path, action):
    app, workspace, book, _, _ = source
    frame, target, (operation, done), bookmark = _queued_state_transfer(source, tmp_path, action)
    result = operation()
    frame.cancel_event.set()
    done(result)
    assert len(frame.messages) == 1
    assert ('exported.' if action == 'export' else 'imported: 1 entries.') in frame.messages[0]
    assert 'not exported' not in frame.messages[0] and 'not imported' not in frame.messages[0]
    assert target.is_file()
    assert ReadingState(app.root).bookmarks(workspace, book['edition']) == (bookmark,)


@pytest.mark.parametrize('existing', [False, True], ids=['new', 'approved-replacement'])
def test_reading_export_rechecks_context_before_final_publication(
        source, tmp_path, monkeypatch, existing):
    from carr_library.research import export_file

    app, workspace, book, desk, raw = source
    state = ReadingState(app.root)
    state.remember(desk.page(2).location)
    frame = Frame(app, workspace)
    target = tmp_path / 'reading-state.json'
    previous = b'Approved existing external bytes'
    if existing:
        target.write_bytes(previous)
    monkeypatch.setattr('carr_library.ui.export_destination._confirm_replace', lambda *_: True)
    original = export_file.os.fsync
    switched = []

    def flush_then_switch(descriptor):
        original(descriptor)
        if not switched:
            switched.append(True)
            frame.active = (workspace, 'different-topic')

    monkeypatch.setattr(export_file.os, 'fsync', flush_then_switch)
    ReadingActions(frame, dialogs=Dialogs(path=target)).export_state()
    assert switched
    if existing:
        assert target.read_bytes() == previous
    else:
        assert not target.exists()
    assert not list(tmp_path.glob('.research-export-*'))
    assert not any('page bookmarks exported.' in message for message in frame.messages)
    assert state.resume(workspace, book['edition']) == desk.page(2).location
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw


def test_reading_state_import_uses_the_bounded_document_snapshot_before_state_changes(
        source, tmp_path, monkeypatch):
    from carr_library.reader import narration_text
    from carr_library.reader.reading_state import MAX_BYTES

    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    bookmark = state.add_bookmark(desk.page(3).location, 'Exact selected state')
    target = tmp_path / 'reading-state.json'
    target.write_text(state.export_state(workspace), encoding='utf-8')
    state.delete_bookmark(workspace, book['edition'], bookmark.id)
    before = state.path.read_bytes()
    reads = []

    def changed_document(path, *, byte_budget):
        reads.append((path, byte_budget))
        raise ValueError('The selected document changed while reading.')

    monkeypatch.setattr(narration_text, 'read_document', changed_document)
    frame = Frame(app, workspace)
    ReadingActions(frame, dialogs=Dialogs(path=target)).import_state()
    assert reads == [(target, MAX_BYTES)]
    assert state.path.read_bytes() == before
    assert not state.bookmarks(workspace, book['edition'])
    assert 'changed while reading' in frame.messages[-1]


@pytest.mark.parametrize('payload', [b'', b'\xff', b'{}'])
def test_reading_state_import_keeps_current_state_after_invalid_selected_bytes(
        source, tmp_path, payload):
    app, workspace, book, desk, _ = source
    state = ReadingState(app.root)
    position = desk.page(2).location
    state.remember(position)
    item = state.add_bookmark(position, 'Keep current reading state')
    before = state.path.read_bytes()
    target = tmp_path / 'invalid-state.json'
    target.write_bytes(payload)
    frame = Frame(app, workspace)
    ReadingActions(frame, dialogs=Dialogs(path=target)).import_state()
    assert state.path.read_bytes() == before
    assert state.resume(workspace, book['edition']) == position
    assert state.bookmarks(workspace, book['edition']) == (item,)
    assert target.read_bytes() == payload
    assert not any('Reading state imported:' in message for message in frame.messages)
