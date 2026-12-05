"""Actual source capture and provider controller behind controllable UI owners."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant.translation_structure import capture_text, source_text
from carr_library.ui.translation_dialog import TranslationController
from carr_library.ui.translation_sources import TranslationSourcesDialog
from tests.assistant.test_translation import ready, text_calls


class Control:
    def __init__(self, value='', selected=0):
        self.value, self.selection, self.items, self.enabled = value, selected, [], True
    def GetValue(self): return self.value
    def ChangeValue(self, value): self.value = value
    def GetSelection(self): return self.selection
    def SetSelection(self, index): self.selection = index
    def SetItems(self, items): self.items = list(items)
    def Enable(self, enabled=True): self.enabled = bool(enabled)


@pytest.fixture
def picker(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Translation source choices')
    queue, disposed = deque(), []
    executor = ThreadPoolExecutor(max_workers=1)
    frame = SimpleNamespace(library=app, active=(workspace, None),
        working=False, busy=False, _closing=False, cancel_event=Event())
    def run_job(label, operation, done, failed):
        if frame.working:
            return False
        frame.working = True
        future = executor.submit(operation)
        def completed(task):
            def apply():
                frame.working = False
                try:
                    done(task.result())
                except Exception as exc:
                    failed(exc)
            queue.append(apply)
        future.add_done_callback(completed)
        return True
    frame.run_job = run_job
    view = object.__new__(TranslationSourcesDialog)
    view.wx, view.frame = SimpleNamespace(ID_CLOSE=1, ID_OK=2), frame
    view.library, view.scope, view.workspace = app, frame.active, workspace
    view.cancel = Event()
    view.alive, view.busy = True, False
    view.rows, view.selections, view.history = (), [], []
    view.after, view.has_next, view.result, view.query_value = None, False, None, None
    view.dialog = SimpleNamespace(EndModal=disposed.append)
    for name in ('filter', 'books', 'kind', 'first', 'last', 'selected', 'status'):
        setattr(view, name, Control())
    view.first.value = '1'
    view.markdown = Control(False)
    view.buttons = {key: Control() for key in ('search','previous','next','add','remove','up','down','prepare','close')}
    def drain():
        deadline = monotonic() + 30
        while frame.working or queue:
            if monotonic() >= deadline:
                raise AssertionError('The actual source-capture worker did not settle.')
            if queue:
                queue.popleft()()
            else:
                sleep(.001)
    yield view, app, workspace, drain, disposed
    view.cancel.set()
    executor.shutdown(wait=True, cancel_futures=True)
    drain()


def test_current_catalog_pages_and_selected_order_reach_the_exact_immutable_sources(picker):
    view, app, workspace, drain, disposed = picker
    for index in range(61):
        app.add_text(workspace, f'Book {index:02}', f'Exact text {index}.')
    view.load(None, [])
    drain()
    first_ids = [row.edition_id for row in view.rows]
    assert len(first_ids) == 50 and view.has_next
    view.books.selection = 3
    view.add()
    expected = [view.rows[3].title]
    view.next()
    drain()
    assert len(view.rows) == 11 and not view.has_next
    assert not set(first_ids).intersection(row.edition_id for row in view.rows)
    view.books.selection = 0
    view.add()
    expected.append(view.rows[0].title)
    view.selected.selection = 1
    view.move(-1)
    view.capture()
    assert view.busy and not view.buttons['add'].enabled
    drain()
    assert disposed == [2] and not view.alive
    assert [item['title'] for item in view.result['documents']] == list(reversed(expected))
    assert all(item['context']['source_anchor']['quotation_authority'] is False
               for item in view.result['documents'])


def test_changed_filter_cannot_reuse_another_catalog_cursor(picker):
    view, app, workspace, drain, disposed = picker
    app.add_text(workspace, 'Original source', 'Exact text.')
    view.load(None, [])
    drain()
    before = view.rows
    view.has_next = True
    view.filter.value = 'Different'
    view.next()
    assert not view.busy and view.rows == before
    assert 'changed title filter' in view.status.value


def test_source_range_and_document_are_distinct_current_capture_choices(picker):
    view, app, workspace, drain, disposed = picker
    app.add_text(workspace, 'Three positions', 'First.\fSecond.\fThird.')
    view.load(None, [])
    drain()
    view.kind.selection = 1
    view.first.value, view.last.value = '2', '3'
    view.add()
    view.capture()
    drain()
    item, = view.result['documents']
    assert item['kind'] == 'range'
    assert ''.join(section['text'] for section in item['sections']) == 'Second.\n\nThird.'
    assert [position['ordinal'] for position in item['context']['source_anchor']['positions']] == [2, 3]


def test_current_source_guard_rejects_changed_library_before_capture(picker):
    view, app, workspace, drain, disposed = picker
    app.add_text(workspace, 'Exact source', 'Unchanged.')
    view.load(None, [])
    drain()
    view.add()
    view.frame.active = ('another-workspace', None)
    view.capture()
    assert not view.busy and view.result is None and not disposed
    assert 'library changed' in view.status.value


def test_structure_and_source_context_are_bound_to_the_current_controller_review(ready):
    service, profile, vault, transport = ready
    controller = TranslationController(service.root, service=service)
    document = capture_text('# Original\n\nText.', markdown=True)
    value = source_text(document)
    controller.preview(profile, value, 'en', 'uk', '1', title='Review', structure=document)
    changed = deepcopy(document)
    changed['documents'][0]['title'] = 'A different reviewed document identity'
    with pytest.raises(PermissionError):
        controller.submit(profile, value, 'en', 'uk', '1', title='Review',
                          structure=changed, approved=True)
    assert not text_calls(transport) and service.list() == ()
    identity = controller.submit(profile, value, 'en', 'uk', '1', title='Review',
                                 structure=document, approved=True)
    assert service.jobs.load(identity)['structure'] == document and not text_calls(transport)


def test_shared_operation_cancel_stops_the_real_retained_source_capture(picker):
    view, app, workspace, drain, disposed = picker
    app.add_text(workspace, 'Cancellable source', 'Exact source text.')
    view.load(None, [])
    drain()
    view.add()
    view.frame.cancel_event.set()
    view.capture()
    drain()
    assert not view.result and not disposed
    assert 'cancelled' in view.status.value.lower()


def translation_run_callbacks():
    """Execute the real native closures with only the wx widget boundary replaced."""
    import ast
    from decimal import Decimal
    from pathlib import Path
    from carr_library.ui import translation_dialog
    source = Path(translation_dialog.__file__)
    show = next(node for node in ast.parse(source.read_text(encoding='utf-8')).body
                if isinstance(node, ast.FunctionDef) and node.name == 'show_translation')
    helpers = {node.name: node for node in show.body if isinstance(node, ast.FunctionDef)}
    factory = ast.parse('''
def callbacks(frame, controller, service, chosen, document, wx, completed):
    alive, busy, current_job = True, False, None
    scoped_library, structured_source = frame.library, document
    cancel = Event()
    status = Control()
    dialog = SimpleNamespace(EndModal=lambda code: None)
    job_title, rate, glossary = Control('Worker source'), Control(''), Control('')
    values = lambda: chosen
    widget_threads = []
    controls = lambda: widget_threads.append(get_ident())
    def state():
        return current_job, busy, status.value, widget_threads
    return run, close, state
''').body[0]
    factory.body[-1:-1] = [helpers[name] for name in ('report', 'stopped', 'begin', 'run', 'close')]
    namespace = dict(Decimal=Decimal, Path=Path, Event=Event, Control=Control,
                     SimpleNamespace=SimpleNamespace,
                     t=translation_dialog.dialog_translator(None, translation_dialog.UK),
                     HYMT3_TRANSLATION_PROVIDER=translation_dialog.HYMT3_TRANSLATION_PROVIDER,
                     hymt3_view=translation_dialog.hymt3_view)
    from threading import get_ident
    namespace['get_ident'] = get_ident
    exec(compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])),
                 str(source), 'exec'), namespace)
    return namespace['callbacks']


@pytest.mark.parametrize('outcome', ['cancel-before-commit', 'resume-failure', 'inspection-failure'])
def test_actual_translation_submit_uses_shared_worker_and_keeps_committed_identity(
        ready, monkeypatch, outcome):
    from threading import get_ident
    from carr_library.assistant.translation_structure import capture_library
    service, profile, vault, transport = ready
    app = LibraryApp(service.root)
    workspace = app.create_workspace('Worker-bound immutable source')
    book = app.add_text(workspace, 'Retained original', 'Exact retained paragraph.')
    document = capture_library(app, [{'workspace': workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None}])
    chosen = (profile, source_text(document), 'en', 'uk', '1')
    controller = TranslationController(app.root, service=service)
    controller.preview(*chosen, title='Worker source', structure=document)
    entered, release = Event(), Event()
    main_thread = get_ident()
    original_check = service._verify_structure_sources
    def checked(value, *, cancelled=lambda: False):
        assert get_ident() != main_thread
        entered.set()
        assert release.wait(10), 'Test worker release was not delivered.'
        return original_check(value, cancelled=cancelled)
    monkeypatch.setattr(service, '_verify_structure_sources', checked)
    if outcome == 'resume-failure':
        def unavailable(*args, **kwargs):
            raise RuntimeError('Synthetic failure after a durable queue commit.')
        monkeypatch.setattr(service, 'resume', unavailable)
    callbacks, results = deque(), []
    frame = SimpleNamespace(library=app, cancel_event=Event(), working=False, _closing=False)
    executor = ThreadPoolExecutor(max_workers=1)
    def run_job(label, operation, done, failed):
        if frame.working:
            return False
        frame.working = True
        future = executor.submit(operation)
        def settled(task):
            def apply():
                frame.working = False
                try:
                    done(task.result())
                except Exception as error:
                    failed(error)
            callbacks.append(apply)
        future.add_done_callback(settled)
        return True
    frame.run_job = run_job
    wx = SimpleNamespace(YES=1, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8, ID_CLOSE=42,
                         MessageBox=lambda *a, **k: 1,
                         CallAfter=lambda action, *a: callbacks.append(lambda: action(*a)))
    def completed(result):
        assert get_ident() == main_thread
        results.append(result)
        if outcome == 'inspection-failure':
            raise OSError('Synthetic final inspection failure.')
    run, close, state = translation_run_callbacks()(
        frame, controller, service, chosen, document, wx, completed)
    try:
        run(None)
        assert frame.working and entered.wait(3)
        assert state()[0] is None and state()[1] is True
        assert not text_calls(transport)
        if outcome == 'cancel-before-commit':
            frame.cancel_event.set()
        release.set()
        until = monotonic() + 20
        while frame.working or callbacks:
            assert monotonic() < until, 'Translation worker did not settle.'
            if callbacks:
                callbacks.popleft()()
            else:
                sleep(.001)
        identity, busy, message, widget_threads = state()
        assert not busy and all(thread == main_thread for thread in widget_threads)
        if outcome == 'cancel-before-commit':
            assert identity is None and service.list() == () and not text_calls(transport)
            assert 'cancel' in message.lower()
        else:
            assert identity and identity in message and 'Synthetic' in message
            saved = service.jobs.load(identity)
            assert saved['status'] == ('queued' if outcome == 'resume-failure' else 'complete')
            assert len(text_calls(transport)) == (0 if outcome == 'resume-failure' else 1)
    finally:
        release.set()
        frame.cancel_event.set()
        executor.shutdown(wait=True, cancel_futures=True)
        close()


@pytest.fixture
def constructed_source_picker(picker, monkeypatch):
    """Construct the real picker over the existing actual-library/worker fixture."""
    import sys
    from types import ModuleType
    old_view, app, workspace, drain, disposed = picker
    frame = old_view.frame
    frame.jobs = []
    original_run = frame.run_job
    def run_job(label, operation, done, failed):
        frame.jobs.append(label)
        return original_run(label, operation, done, failed)
    frame.run_job = run_job
    wx = ModuleType('wx')
    for index, name in enumerate((
            'DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
            'ALL', 'EXPAND', 'LB_SINGLE', 'TE_READONLY', 'TE_MULTILINE',
            'ID_CLOSE', 'ID_ANY', 'ID_OK', 'EVT_BUTTON', 'EVT_CLOSE')):
        setattr(wx, name, 1 << index)
    widgets, views = [], []

    class Widget(Control):
        def __init__(self, parent=None, *args, **kwargs):
            super().__init__(kwargs.get('value', ''), selected=-1)
            self.parent, self.title = parent, kwargs.get('title', '')
            self.label, self.name = kwargs.get('label', ''), ''
            self.items = list(kwargs.get('choices', ()))
            self.bindings, self.modal_result, self.destroyed = {}, None, False
            widgets.append(self)
        def Add(self, *args): pass
        def SetName(self, value): self.name = value
        def GetName(self): return self.name
        def GetParent(self): return self.parent
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): self.escape_id = value
        def Bind(self, event, callback): self.bindings[event] = callback
        def EndModal(self, value): self.modal_result = value
        def Destroy(self): self.destroyed = True

    class CheckBox(Widget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.value = False

    for name in ('Dialog', 'BoxSizer', 'WrapSizer', 'StaticText', 'TextCtrl',
                 'ListBox', 'Choice', 'Button'):
        setattr(wx, name, Widget)
    wx.CheckBox = CheckBox
    monkeypatch.setitem(sys.modules, 'wx', wx)

    def create(language):
        frame.ui_language = language
        parent = SimpleNamespace(GetParent=lambda: frame)
        view = TranslationSourcesDialog(frame, parent)
        views.append(view)
        def click(key):
            button = view.buttons[key]
            assert button.enabled
            button.bindings[wx.EVT_BUTTON](None)
        return SimpleNamespace(view=view, frame=frame, app=app, workspace=workspace,
                               drain=drain, click=click, wx=wx, widgets=widgets)

    yield create
    for view in views:
        view.close()
    drain()
    for view in views:
        view.dialog.Destroy()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_constructed_source_picker_localizes_chrome_and_captures_literal_originals(
        constructed_source_picker, language):
    scene = constructed_source_picker(language)
    view = scene.view
    title, author, raw = 'Book {title} & Україна', 'Author {kind} & literal', 'Exact {kind} & джерело.'
    book = scene.app.add_text(scene.workspace, title, raw, authors=(author,))
    assert view.dialog.title == ('Choose translation documents and chapters' if language == 'en'
                                 else 'Вибір документів і розділів для перекладу')
    assert view.dialog.name == ('Translation document selection' if language == 'en'
                                else 'Вибір документів для перекладу')
    assert view.kind.items == (
        ['Whole document', 'Inclusive source-location range', 'One actual EPUB chapter']
        if language == 'en' else
        ['Увесь документ', 'Діапазон позицій у джерелі включно з межами', 'Один наявний розділ EPUB'])
    assert view.first.value == '1' and view.last.value == '' and view.markdown.value is False
    scene.click('search')
    scene.drain()
    assert len(view.rows) == 1
    assert view.books.items == [title + ' — ' + author + ' — ' + book['edition']]
    assert view.status.value == ('1 editions on this page. End of the current title selection.'
        if language == 'en' else 'Видань на цій сторінці: 1. Кінець поточного переліку назв.')
    scene.click('add')
    assert view.selections == [{'workspace': scene.workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None, 'title': title, 'topic': None}]
    assert view.selected.items == [
        '1. ' + title + (' — document — 1..end' if language == 'en' else ' — документ — 1..кінець')]
    scene.click('prepare')
    scene.drain()
    assert view.dialog.modal_result == scene.wx.ID_OK and not view.alive
    document, = view.result['documents']
    assert document['title'] == title and document['kind'] == 'document'
    assert ''.join(section['text'] for section in document['sections']) == raw
    assert document['context']['source_anchor']['quotation_authority'] is False
    assert scene.frame.jobs == (
        ['Loading translation source choices', 'Capturing exact ordered translation sources']
        if language == 'en' else
        ['Завантаження джерел для перекладу', 'Підготовка точних упорядкованих джерел для перекладу'])


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind,index,last', [('range', 1, 3), ('chapter', 2, None)])
def test_localized_source_type_display_keeps_exact_selection_values_and_order(
        constructed_source_picker, language, kind, index, last):
    scene = constructed_source_picker(language)
    view = scene.view
    title = 'Authored range {chapter} & end'
    book = scene.app.add_text(scene.workspace, title, 'First.\fSecond.\fThird.')
    scene.click('search')
    scene.drain()
    view.kind.SetSelection(index)
    view.first.ChangeValue('2')
    view.last.ChangeValue('3')
    scene.click('add')
    selection = dict(view.selections[0])
    assert selection == {'workspace': scene.workspace, 'edition': book['edition'],
        'kind': kind, 'first': 2, 'last': last, 'title': title, 'topic': None}
    display_kind = kind if language == 'en' else {'range': 'діапазон', 'chapter': 'розділ'}[kind]
    ending = str(last) if last is not None else ('end' if language == 'en' else 'кінець')
    assert view.selected.items == ['1. ' + title + ' — ' + display_kind + ' — 2..' + ending]
    view.kind.SetSelection(0)
    scene.click('add')
    whole = dict(view.selections[1])
    scene.click('up')
    assert view.selections == [whole, selection]
    scene.click('remove')
    assert view.selections == [selection]
    assert view.selections[0]['kind'] == kind and view.result is None
    assert view.dialog.modal_result is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('changed', ['library-object', 'workspace'])
def test_localized_source_picker_refuses_changed_scope_before_capture(
        constructed_source_picker, language, changed):
    scene = constructed_source_picker(language)
    view = scene.view
    scene.app.add_text(scene.workspace, 'Exact source', 'Original unchanged.')
    scene.click('search')
    scene.drain()
    scene.click('add')
    selections = deepcopy(view.selections)
    jobs = list(scene.frame.jobs)
    if changed == 'library-object':
        scene.frame.library = SimpleNamespace(root=scene.app.root)
    else:
        scene.frame.active = ('other-workspace', None)
    scene.click('prepare')
    assert view.status.value == ('The source library changed. Open document selection again.'
        if language == 'en' else 'Бібліотека джерел змінилася. Повторно відкрийте вибір документів.')
    assert view.selections == selections and view.result is None
    assert scene.frame.jobs == jobs and view.dialog.modal_result is None


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_localized_source_cancel_keeps_no_result_and_ignores_late_handler(
        constructed_source_picker, language):
    scene = constructed_source_picker(language)
    view = scene.view
    scene.app.add_text(scene.workspace, 'Cancelled source', 'Exact source.')
    scene.click('search')
    scene.drain()
    scene.click('add')
    jobs = list(scene.frame.jobs)
    scene.frame.cancel_event.set()
    scene.click('prepare')
    assert view.status.value == ('Translation source selection cancelled.' if language == 'en'
                                else 'Вибір джерел для перекладу скасовано.')
    scene.click('close')
    message = view.status.value
    view.buttons['prepare'].bindings[scene.wx.EVT_BUTTON](None)
    assert view.result is None and not view.alive and view.cancel.is_set()
    assert view.status.value == message and scene.frame.jobs == jobs
    assert view.dialog.modal_result == scene.wx.ID_CLOSE


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_localized_source_picker_preserves_unknown_worker_diagnostic(
        constructed_source_picker, monkeypatch, language):
    scene = constructed_source_picker(language)
    diagnostic = 'Backend {title}: literal & Ångström — Україна'
    def fail(*args, **kwargs):
        raise RuntimeError(diagnostic)
    monkeypatch.setattr(scene.app, 'browse', fail)
    scene.click('search')
    scene.drain()
    assert scene.view.status.value == diagnostic
    assert scene.view.rows == () and scene.view.result is None and not scene.view.busy
    assert scene.view.dialog.modal_result is None
