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


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_reading_export_import_uses_real_guarded_writer_and_retains_notes(source, tmp_path, language):
    app, workspace, book, desk, raw = source
    state = ReadingState(app.root)
    state.remember(desk.page(2).location)
    item = state.add_bookmark(desk.page(3).location, 'Seminar')
    target = tmp_path / 'reading.json'
    frame = Frame(app, workspace)
    frame.ui_language = language
    actions = ReadingActions(frame, dialogs=Dialogs(path=target))
    actions.export_state()
    assert target.is_file() and 'Seminar' in target.read_text(encoding='utf-8')
    exported = target.read_bytes()
    assert frame.messages[-1] == (
        'Позиції читання та закладки сторінок експортовано.' if language == 'uk' else
        'Reading positions and page bookmarks exported.')
    state.delete_bookmark(workspace, book['edition'], item.id)
    assert not state.bookmarks(workspace, book['edition'])
    actions.import_state()
    assert state.bookmarks(workspace, book['edition'])[0].label == 'Seminar'
    assert target.read_bytes() == exported
    assert frame.jobs == (['Експорт стану читання', 'Імпорт і перевірка стану читання'] if language == 'uk' else
                          ['Exporting reading state', 'Importing and validating reading state'])
    assert frame.messages[-1].startswith('Стан читання імпортовано:' if language == 'uk' else
                                         'Reading state imported:')
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw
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


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_reading_export_reports_saved_receipt_without_losing_cleanup_notice(source, tmp_path, monkeypatch, language):
    from carr_library.research.export_file import ExportReceipt
    from carr_library.ui import reading_desk as ui
    app, workspace, _, _, _ = source
    target = tmp_path / 'reading.json'
    frame = Frame(app, workspace)
    frame.ui_language = language
    writer, receipts = ui.write_export, []
    def saved(*args, **kwargs):
        receipt = writer(*args, **kwargs)
        receipts.append(receipt)
        return ExportReceipt(receipt.path, 'Saved; temporary cleanup needs attention.')
    monkeypatch.setattr(ui, 'write_export', saved)
    ReadingActions(frame, dialogs=Dialogs(path=target)).export_state()
    assert len(receipts) == 1 and target.is_file()
    assert frame.messages[-1] == (
        'Позиції читання та закладки сторінок експортовано.' if language == 'uk' else
        'Reading positions and page bookmarks exported.') + ' Saved; temporary cleanup needs attention.'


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


@pytest.fixture
def native_reader_form(source, monkeypatch):
    """Record actual constructor siblings; this double is not an MSAA client."""
    import sys
    from carr_library.ui import reading_shortcuts
    from carr_library.ui.reading_desk import ReadingDialog

    app, _, _, desk, _ = source
    created, readers, focus_events = [], [], []

    class NativeControl:
        def __init__(self, kind, parent, *args, **options):
            self.kind, self.parent, self.options = kind, parent, options
            self.children, self.bindings = [], {}
            self.name, self.value = '', options.get('value', '')
            self.label = options.get('label', args[1] if len(args) > 1 else '')
            self.enabled, self.focused, self.shown = True, False, False
            self.focus_events = focus_events
            if isinstance(parent, NativeControl):
                parent.children.append(self)
            created.append(self)

        def GetParent(self): return self.parent
        def SetName(self, value): self.name = value
        def GetName(self): return self.name
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value
        def SetFocus(self):
            self.focused = True
            focus_events.append((self, self.value))
        def SetInsertionPoint(self, value): self.insertion = value
        def SetMinSize(self, value): self.minimum = value
        def SetSizer(self, value): self.sizer = value
        def SetEscapeId(self, value): self.escape = value
        def Bind(self, event, handler, **options): self.bindings[event] = handler
        def Enable(self, value=True): self.enabled = value
        def Disable(self): self.enabled = False
        def Destroy(self): self.destroyed = True
        def IsShown(self): return self.shown
        def IsModal(self): return False
        def ShowModal(self): return 2

    def factory(kind):
        return lambda parent, *args, **options: NativeControl(kind, parent, *args, **options)

    wx = SimpleNamespace(
        **{kind: factory(kind) for kind in ('Dialog', 'StaticText', 'TextCtrl', 'Button')},
        **{key: 1 << index for index, key in enumerate((
            'VERTICAL', 'HORIZONTAL', 'ALL', 'EXPAND', 'LEFT', 'RIGHT', 'TOP',
            'ALIGN_RIGHT', 'TE_READONLY', 'TE_MULTILINE'))},
        ID_CANCEL=2, EVT_BUTTON=1, EVT_CLOSE=2,
        BoxSizer=lambda *args: SimpleNamespace(Add=lambda *args: None),
        WrapSizer=lambda *args: SimpleNamespace(Add=lambda *args: None))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setattr(reading_shortcuts, 'ReaderKeyboardAdapter',
        lambda *args: SimpleNamespace(close=lambda: None,
            shortcut=lambda command_id: 'F1' if command_id == 'reader.help' else None,
            guide=lambda: 'Shortcut text {literal} & unchanged.'))

    def build(language):
        view = ReadingDialog(SimpleNamespace(ui_language=language),
                             desk, ReadingState(app.root), lambda: None)
        readers.append(view)
        return view, created

    yield build
    for view in readers:
        view.close()
        view.executor.shutdown(wait=True, cancel_futures=True)


def _preceding_native_label(control, expected):
    siblings = control.parent.children
    index = siblings.index(control)
    assert index > 0, 'A native edit control needs its own preceding static label.'
    label = siblings[index - 1]
    assert label.kind == 'StaticText' and label.parent is control.parent
    assert label.label == expected == control.GetName()


@pytest.mark.parametrize('language,completed', [
    ('en', 'Current source location checked.'),
    ('uk', 'Поточне місце в джерелі перевірено.'),
])
def test_where_success_replaces_busy_status_and_focuses_exact_location(
        native_reader_form, source, monkeypatch, language, completed):
    from queue import Queue

    view, _ = native_reader_form(language)
    navigation = view.controller.start()
    page = view.controller.accept(navigation)
    view.text.ChangeValue(page.raw_text)
    pending = Queue()
    monkeypatch.setattr(view.wx, 'CallAfter', pending.put, raising=False)

    view.where()
    assert view.busy
    assert view.status.GetValue() == view._caption('Checking current source location') + '…'
    # The real worker validates the retained source. Its queued UI completion
    # remains separate so the test observes both the busy and finished states.
    finish = pending.get(timeout=10)
    assert view.busy
    finish()

    assert not view.busy and not view.cancel.enabled
    assert view.status.GetValue() == completed and view.status.insertion == 0
    assert view.location.GetValue() == location_text(page, view.parent)
    assert view.location.focused and view.location.insertion == 0
    assert not view.status.focused and not view.text.focused
    assert view.text.GetValue() == page.raw_text
    assert view.controller.current is page
    app, _, book, _, raw = source
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw


@pytest.mark.parametrize('language,progress', [
    ('en', 'Opening source location…'),
    ('uk', 'Відкриття місця в джерелі…'),
])
def test_visible_navigation_focuses_pending_cancel_then_the_exact_source(
        native_reader_form, source, monkeypatch, language, progress):
    from queue import Queue

    view, _ = native_reader_form(language)
    first = view.controller.accept(view.controller.start())
    view.text.ChangeValue(first.raw_text)
    view.dialog.shown = True
    view.text.SetFocus()
    pending = Queue()
    monkeypatch.setattr(view.wx, 'CallAfter', pending.put, raising=False)

    view.navigate(1)
    assert view.busy and view.cancel.enabled
    assert view.cancel.GetName() == view._caption('Cancel reader operation')
    assert view.status.GetValue() == progress
    assert view.cancel.focus_events[-1][0] is view.cancel
    assert view.controller.current is first and view.text.GetValue() == first.raw_text
    finish = pending.get(timeout=10)
    assert view.busy and view.controller.current is first
    finish()

    app, workspace, book, _, raw = source
    assert not view.busy and not view.cancel.enabled
    assert view.controller.current.ordinal == 2
    assert view.text.GetValue() == raw.split('\f')[1] and view.text.insertion == 0
    assert [control for control, _ in view.text.focus_events] == [
        view.text, view.cancel, view.text]
    assert view.controller.state.resume(workspace, book['edition']).index == 2
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw


def test_initial_show_never_focuses_the_cancel_button_before_the_dialog_is_visible(
        native_reader_form, source, monkeypatch):
    from queue import Queue

    view, _ = native_reader_form('en')
    pending = Queue()
    monkeypatch.setattr(view.wx, 'CallAfter', pending.put, raising=False)

    def show_modal():
        assert not view.dialog.IsShown()
        assert view.busy and view.cancel.enabled
        assert view.cancel.focus_events == []
        assert view.controller.current is None
        view.dialog.shown = True
        pending.get(timeout=10)()
        assert [control for control, _ in view.text.focus_events] == [view.text]
        view.dialog.shown = False
        return view.wx.ID_CANCEL

    monkeypatch.setattr(view.dialog, 'ShowModal', show_modal)
    view.show()
    assert view.closed and view.dialog.destroyed
    assert view.controller.current.ordinal == 1
    assert view.text.GetValue() == source[-1].split('\f')[0]


@pytest.mark.parametrize('outcome', ['failure', 'cancel', 'closed'])
def test_pending_operation_failure_cancel_and_late_close_do_not_publish_unseen_source(
        native_reader_form, source, monkeypatch, outcome):
    from queue import Queue

    view, _ = native_reader_form('en')
    first = view.controller.accept(view.controller.start())
    view.text.ChangeValue(first.raw_text)
    view.dialog.shown = True
    view.text.SetFocus()
    pending = Queue()
    monkeypatch.setattr(view.wx, 'CallAfter', pending.put, raising=False)

    view.navigate(-1 if outcome == 'failure' else 1)
    assert view.cancel.focus_events[-1][0] is view.cancel
    finish = pending.get(timeout=10)
    if outcome == 'cancel':
        # The actual cancel button owns this event; apply still has to reject
        # an already-computed page before display and persistence.
        view.cancel.bindings[view.wx.EVT_BUTTON](None)
    elif outcome == 'closed':
        view.close()
    focus_before_apply = list(view.cancel.focus_events)
    finish()

    if outcome == 'closed':
        assert view.closed and view.cancel.focus_events == focus_before_apply
        view.navigate(1)
        assert view.cancel.focus_events == focus_before_apply and pending.empty()
    else:
        assert not view.busy and not view.cancel.enabled
        expected = ('Enter a reading position from 1 to 3.' if outcome == 'failure'
                    else 'Reading operation cancelled.')
        assert view.status.GetValue() == expected
        assert [control for control, _ in view.status.focus_events] == [
            view.text, view.cancel, view.status]
    app, workspace, book, _, raw = source
    assert view.controller.current is first and view.controller.history == [first.location]
    assert view.text.GetValue() == first.raw_text
    assert view.controller.state.resume(workspace, book['edition']).index == 1
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw


def test_pending_bookmark_completion_moves_from_cancel_to_the_real_saved_status(
        native_reader_form, source, monkeypatch):
    from queue import Queue

    view, _ = native_reader_form('en')
    first = view.controller.accept(view.controller.start())
    view.text.ChangeValue(first.raw_text)
    view.dialog.shown = True
    view.text.SetFocus()
    pending = Queue()
    monkeypatch.setattr(view.wx, 'CallAfter', pending.put, raising=False)
    monkeypatch.setattr(view.dialogs, 'text', lambda *args: 'Accessible bookmark')

    view.add_bookmark()
    assert view.cancel.focus_events[-1][0] is view.cancel and view.busy
    pending.get(timeout=10)()

    assert not view.busy and not view.cancel.enabled
    assert view.status.GetValue() == 'Page bookmark saved.'
    assert [control for control, _ in view.status.focus_events] == [
        view.text, view.cancel, view.status]
    bookmarks = view.controller.bookmarks()
    assert len(bookmarks) == 1 and bookmarks[0].label == 'Accessible bookmark'
    assert bookmarks[0].location == first.location
    app, _, book, _, raw = source
    assert view.controller.current is first and view.text.GetValue() == first.raw_text
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw


@pytest.mark.parametrize('language,names', [
    ('en', ('Current source location and verification status',
            'Full source page or text segment', 'Reading operation status')),
    ('uk', ('Поточне місце в джерелі та стан перевірки',
            'Повна сторінка або фрагмент тексту джерела', 'Стан операції читання')),
])
def test_reader_constructs_native_labels_without_changing_focusable_order(
        native_reader_form, source, language, names):
    view, _ = native_reader_form(language)
    for control, name in zip((view.location, view.text, view.status), names):
        _preceding_native_label(control, name)
        assert control.options['style'] & view.wx.TE_READONLY
        assert control.options['style'] & view.wx.TE_MULTILINE
    focusable = [control for control in view.dialog.children
                 if control.kind in ('TextCtrl', 'Button')]
    assert focusable == [view.location, view.text, *view.buttons,
                         view.status, view.cancel, view.dialog.children[-1]]
    app, _, book, _, raw = source
    assert app.assets.resolve(book['asset']).read_bytes().decode('utf-8') == raw


@pytest.mark.parametrize('language,title', [
    ('en', 'Reader keyboard guide'), ('uk', 'Посібник з клавіатури читача'),
])
def test_actual_reader_help_caller_labels_its_text_and_restores_source(
        native_reader_form, source, language, title):
    view, created = native_reader_form(language)
    raw = source[-1]
    view.text.ChangeValue(raw)
    view.help()
    guide = [control for control in created if control.kind == 'Dialog'][-1]
    assert guide is not view.dialog and guide.options['title'] == title
    focusable = [control for control in guide.children
                 if control.kind in ('TextCtrl', 'Button')]
    assert [control.kind for control in focusable] == ['TextCtrl', 'Button']
    text = focusable[0]
    _preceding_native_label(text, title)
    assert 'Shortcut text {literal} & unchanged.' in text.GetValue()
    assert text.options['style'] & view.wx.TE_READONLY
    assert text.focused and text.insertion == 0 and guide.destroyed
    assert view.text.GetValue() == raw and view.text.focused
