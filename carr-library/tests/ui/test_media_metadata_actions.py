"""Bound metadata handlers with real current workers and immutable input files."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, SimpleQueue
import runpy
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui import media_metadata as ui
from carr_library.ui.transcription_dialog import TranscriptionSession

_helpers = runpy.run_path(str(Path(__file__).parents[1] / 'audio' / 'test_media_metadata.py'))
actual, encoded = _helpers['actual'], _helpers['encoded']


class Control:
    def __init__(self, value='', selection=0):
        self.value, self.selection, self.enabled = value, selection, True
        self.changes = []
    def GetValue(self):
        return self.value
    def SetValue(self, value):
        self.value = value
        self.changes.append(value)
    ChangeValue = SetValue
    def GetSelection(self):
        return self.selection
    def Enable(self, value=True):
        self.enabled = bool(value)


class Frame:
    def __init__(self, app):
        self.library = app
        self.cancel_event = Event()
        self.working = self._closing = False
        self.queue = SimpleQueue()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future, self.callbacks, self.calls = None, [], []
        self.delivery_ready = Event()
        self.operation_progress = SimpleNamespace(request_cancel=lambda: None)
    def dispatch(self, function, *args):
        self.queue.put((function, args))
    def run_job(self, title, operation, *, done, failed, **options):
        if self.working:
            return False
        self.working = True
        self.cancel_event.clear()
        self.calls.append((title, options))
        future = self.executor.submit(operation)
        self.future = future
        ready = self.delivery_ready = Event()
        self.callbacks.append((done, failed))
        def delivered():
            self.working = False
            try:
                value = future.result()
            except BaseException as error:
                failed(error)
            else:
                done(value)
        def queued(ignored):
            self.dispatch(delivered)
            ready.set()
        future.add_done_callback(queued)
        return True
    def drain(self):
        while True:
            try:
                callback, args = self.queue.get_nowait()
            except Empty:
                return
            callback(*args)
    def finish(self):
        self.future.result(timeout=45)
        assert self.delivery_ready.wait(5)
        self.drain()
    def shutdown(self):
        self.executor.shutdown(wait=True)
        self.drain()


@pytest.fixture
def viewer(actual):
    frame = Frame(actual.app)
    view = object.__new__(ui.MediaMetadataDialog)
    view.frame, view.root, view.service = frame, actual.app.root, actual.service
    view._native_alive, view._native_id = True, 101
    view._withdrawn = view._destroy_requested = False
    view._action = None
    view.plan = view.reviewed = view.result = None
    source = encoded(actual)
    view.fields = {name: Control() for name in ui.TAG_FIELDS}
    view.selected = {name: Control(False) for name in ui.TAG_FIELDS}
    view.fields.update(source=Control(str(source)), parent=Control(str(actual.exports)),
        folder=Control('reviewed-from-ui'), cover=Control(str(actual.cover)),
        cover_mode=Control(selection=1), work_mib=Control('32'), timeout=Control('120'))
    view.fields['title'].value = 'Reviewed current UI title'
    view.selected['title'].value = True
    view.buttons = {name: Control() for name in ('source', 'parent', 'cover', 'review',
                    'export', 'cancel', 'close')}
    view.ack = Control(False)
    view.review_text, view.status = Control(), Control()
    view.dialog = SimpleNamespace(IsModal=lambda: True, EndModal=Mock())
    view.wx = SimpleNamespace(CallAfter=frame.dispatch, ID_CLOSE=1)
    view.session = TranscriptionSession(frame, dispatch=frame.dispatch,
        changed=view.controls, report=view.report, close=view._finish_close)
    view.controls()
    yield view, frame, actual, source
    frame.shutdown()


def ready(view, frame):
    view.review()
    frame.finish()
    assert view.plan is not None
    view.ack.SetValue(True)
    view.controls()


def test_actual_review_and_separate_export_use_one_current_executor(viewer):
    view, frame, actual, source = viewer
    original, cover = source.read_bytes(), actual.cover.read_bytes()
    view.export()
    assert frame.future is None and not (actual.exports / 'reviewed-from-ui').exists()
    view.review()
    first_future = frame.future
    frame.finish()
    assert view.plan is first_future.result()
    assert 'Reviewed current UI title' in view.review_text.GetValue()
    assert not view.buttons['export'].enabled and not view.ack.GetValue()
    assert not view.plan.destination.target.exists()
    view.ack.SetValue(True)
    view.controls()
    assert view.buttons['export'].enabled
    view.export()
    second_future = frame.future
    frame.finish()
    assert second_future is not first_future and len(frame.calls) == 2
    assert view.result is second_future.result() and view.plan is None
    _helpers['assert_complete'](actual, view.result)
    assert source.read_bytes() == original and actual.cover.read_bytes() == cover
    retained = view.result
    view.fields['title'].SetValue('Another unreviewed choice')
    view.edited()
    text = view.review_text.GetValue()
    frame.callbacks[-1][0](retained)
    assert view.result is retained and view.plan is None and not view.ack.GetValue()
    assert view.review_text.GetValue() == text


@pytest.mark.parametrize('end', ['cancel', 'close', 'native-death', 'root-change'])
def test_genuine_review_result_cannot_grant_after_owner_withdrawal(viewer, monkeypatch, end):
    view, frame, actual, source = viewer
    computed, release = Event(), Event()
    original = actual.service.review_metadata
    results = []
    def hold(*args, **kwargs):
        result = original(*args, **kwargs)
        results.append(result)
        computed.set()
        assert release.wait(30)
        return result
    monkeypatch.setattr(actual.service, 'review_metadata', hold)
    try:
        view.review()
        assert computed.wait(30) and not frame.future.done()
        if end == 'cancel':
            view.cancel()
            assert view.session.cancel.is_set() and view.session.busy
        elif end == 'close':
            view.close()
            assert view.session.close_requested and view.session.cancel.is_set()
            view.dialog.EndModal.assert_not_called()
        elif end == 'native-death':
            foreign = SimpleNamespace(GetId=lambda: 999, Skip=Mock())
            view._destroyed(foreign)
            assert not view.session.closed
            event = SimpleNamespace(GetId=lambda: 101, Skip=Mock())
            view._destroyed(event)
            assert view.session.closed and not view._native_alive
        else:
            frame.library = SimpleNamespace(root=actual.exports)
        release.set()
        frame.finish()
        assert frame.future.result() is results[0]
        assert view.plan is None and view.result is None and not view.ack.GetValue()
        before = view.review_text.GetValue()
        frame.callbacks[-1][0](results[0])
        assert view.review_text.GetValue() == before and view.plan is None
        assert not (actual.exports / 'reviewed-from-ui').exists()
    finally:
        release.set()


@pytest.mark.parametrize('end', ['close', 'native-death'])
def test_genuine_committed_export_survives_closed_observer(viewer, monkeypatch, end):
    view, frame, actual, source = viewer
    ready(view, frame)
    original = actual.service.publish_metadata
    computed, release, results = Event(), Event(), []
    def hold(*args, **kwargs):
        result = original(*args, **kwargs)
        results.append(result)
        computed.set()
        assert release.wait(30)
        return result
    monkeypatch.setattr(actual.service, 'publish_metadata', hold)
    try:
        view.export()
        assert computed.wait(30) and not frame.future.done()
        _helpers['assert_complete'](actual, results[0])
        if end == 'close':
            view.close()
            assert view.session.close_requested and view.session.cancel.is_set()
        else:
            view._destroyed(SimpleNamespace(GetId=lambda: 101, Skip=Mock()))
            assert view.session.closed
        release.set()
        frame.finish()
        assert frame.future.result() is results[0]
        _helpers['assert_complete'](actual, results[0])
        assert view.result is None
        view.review_text.ChangeValue = Mock(side_effect=AssertionError('dead native write'))
        frame.callbacks[-1][0](results[0])
        view.review_text.ChangeValue.assert_not_called()
    finally:
        release.set()


@pytest.mark.parametrize('failure', [KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('admitted', [False, True])
def test_admission_control_signal_retains_only_its_current_worker(viewer, monkeypatch, failure, admitted):
    view, frame, actual, source = viewer
    original_submit = frame.run_job
    original_review = actual.service.review_metadata
    computed, release = Event(), Event()
    def hold(*args, **kwargs):
        result = original_review(*args, **kwargs)
        computed.set()
        assert release.wait(30)
        return result
    monkeypatch.setattr(actual.service, 'review_metadata', hold)
    frame.cancel_event.set()
    def interrupted(*args, **kwargs):
        if admitted:
            original_submit(*args, **kwargs)
            assert computed.wait(30)
        raise failure('real admission boundary')
    monkeypatch.setattr(frame, 'run_job', interrupted)
    try:
        with pytest.raises(failure):
            view.review()
        assert view.session.cancel.is_set()
        assert frame.cancel_event.is_set() is (not admitted)
        if admitted:
            assert not frame.future.done() and view.session.close_requested
            release.set()
            frame.finish()
        else:
            assert frame.future is None
        assert view.session.closed and view.plan is None
        assert not (actual.exports / 'reviewed-from-ui').exists()
    finally:
        release.set()


def test_refused_admission_does_not_cancel_another_desktop_operation(viewer, monkeypatch):
    view, frame, actual, source = viewer
    frame.cancel_event.set()
    monkeypatch.setattr(frame, 'run_job', lambda *args, **kwargs: False)
    view.review()
    assert frame.future is None and frame.cancel_event.is_set()
    assert not view.session.busy and view.plan is None


@pytest.mark.parametrize('death', ['picker', 'parent'])
def test_dead_picker_is_not_read_or_destroyed_after_modal_return(viewer, death):
    view, frame, actual, source = viewer
    handlers = {}
    peer = SimpleNamespace(GetId=lambda: 202,
        Bind=lambda event, callback: handlers.setdefault(event, callback),
        GetPath=Mock(side_effect=AssertionError('dead path read')),
        Destroy=Mock(side_effect=AssertionError('dead peer destruction')))
    event_key = object()
    def modal():
        if death == 'parent':
            view._destroyed(SimpleNamespace(GetId=lambda: 101, Skip=Mock()))
        handlers[event_key](SimpleNamespace(GetId=lambda: 202, Skip=Mock()))
        return 1
    peer.ShowModal = modal
    view.wx = SimpleNamespace(FileDialog=lambda *args, **kwargs: peer,
        EVT_WINDOW_DESTROY=event_key, FD_OPEN=1, FD_FILE_MUST_EXIST=2, ID_OK=1)
    before = view.fields['source'].GetValue()
    view.choose('source')
    assert view.fields['source'].GetValue() == before
    peer.GetPath.assert_not_called()
    peer.Destroy.assert_not_called()


@pytest.mark.parametrize('labels', [['&Tools'], ['&File', '&Edit', '&Tools']])
def test_actual_installer_registers_one_unique_shared_command(monkeypatch, labels):
    menus = [SimpleNamespace(items=[]) for ignored in labels]
    for menu in menus:
        def append(identifier, caption, selected=menu):
            item = SimpleNamespace(identifier=100 + len(selected.items), caption=caption)
            selected.items.append(item)
            return item
        menu.Append = append
    frame = SimpleNamespace(menu_bar=SimpleNamespace(GetMenuCount=lambda: len(labels),
        GetMenuLabel=lambda index: labels[index], GetMenu=lambda index: menus[index]), Bind=Mock())
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    show = Mock()
    monkeypatch.setattr(ui, 'show_media_metadata', show)
    actions = ui.install_media_metadata_actions(frame)
    assert ui.install_media_metadata_actions(frame) is actions
    assert sum(len(menu.items) for menu in menus) == 1
    spec, item = frame._pending_keyboard_commands[0]
    assert spec.command_id == 'conversion.metadata' and spec.default_shortcut == ''
    assert item.caption == 'Review audio metadata and cover...'
    show.assert_not_called()
    actions.open()
    show.assert_called_once_with(frame)


@pytest.mark.parametrize('labels', [[], ['&File'], ['&Tools', 'Tools'], ['&Tools'] * 65])
def test_ambiguous_menu_refuses_before_any_installer_mutation(monkeypatch, labels):
    append = Mock()
    frame = SimpleNamespace(menu_bar=SimpleNamespace(GetMenuCount=lambda: len(labels),
        GetMenuLabel=lambda index: labels[index], GetMenu=lambda index: SimpleNamespace(Append=append)),
        Bind=Mock())
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    with pytest.raises(ValueError):
        ui.install_media_metadata_actions(frame)
    append.assert_not_called()
    frame.Bind.assert_not_called()
    assert not hasattr(frame, 'media_metadata_actions')


@pytest.mark.parametrize('name', ['Reviewed audio', 'reviewed-from-ui', 'Український альбом'])
def test_choices_keep_the_validated_exact_export_folder_name(viewer, name):
    view, frame, actual, source = viewer
    view.fields['folder'].SetValue(name)
    selected_source, target, changes, budget = ui.choices(view.fields, view.selected)
    assert selected_source == str(source)
    assert target == actual.exports / name
    assert changes.tags == (('title', 'Reviewed current UI title'),)
    assert changes.cover_mode == 'replace' and changes.cover_path == str(actual.cover)
    assert budget.timeout == 120 and budget.max_output_bytes == 32 * 1024**2
    assert frame.future is None and not target.exists()


@pytest.mark.parametrize('name', ['', '../escape', 'CON', 'trailing.'])
def test_choices_refuse_invalid_export_folder_before_any_worker(viewer, name):
    view, frame, actual, source = viewer
    view.fields['folder'].SetValue(name)
    with pytest.raises(ValueError, match='export filename'):
        ui.choices(view.fields, view.selected)
    assert frame.future is None and not frame.calls


@pytest.mark.parametrize('failure', ['preview', 'native-write', 'changed-during-write', 'new-generation'])
def test_unpresented_metadata_review_cannot_authorize_export_and_retry_persists(viewer, monkeypatch, failure):
    view, frame, actual, source = viewer
    original, cover = source.read_bytes(), actual.cover.read_bytes()
    write = view.review_text.ChangeValue
    def fail_preview(*args, **kwargs):
        raise RuntimeError('preview presentation failed')
    def affected_write(text):
        if text:
            if failure == 'native-write':
                raise RuntimeError('native preview write failed')
            if failure == 'changed-during-write':
                view.fields['title'].SetValue('Changed during presentation')
            if failure == 'new-generation':
                view.session.generation += 1
        write(text)

    with monkeypatch.context() as scoped:
        if failure == 'preview':
            scoped.setattr(ui, 'preview', fail_preview)
        else:
            scoped.setattr(view.review_text, 'ChangeValue', affected_write)
        view.review()
        frame.finish()
        assert view.plan is None and view.reviewed is None
        assert not view.ack.GetValue() and not view.buttons['export'].enabled
        # Even a queued acknowledgement/export event cannot authorize work.
        view.ack.SetValue(True)
        view.controls()
        assert not view.buttons['export'].enabled
        view.export()
        assert len(frame.calls) == 1
        assert not (actual.exports / 'reviewed-from-ui').exists()

    view.edited()
    ready(view, frame)
    assert view.fields['title'].GetValue() in view.review_text.GetValue()
    view.export()
    frame.finish()
    assert len(frame.calls) == 3 and view.plan is None
    retained = view.result
    _helpers['assert_complete'](actual, retained)
    # Reopen the ordinary published files independently of the dialog state.
    import json
    from hashlib import sha256
    receipt = json.loads(retained.receipt_path.read_text(encoding='utf-8'))
    assert receipt['output']['sha256'] == sha256(retained.output.read_bytes()).hexdigest()
    assert source.read_bytes() == original and actual.cover.read_bytes() == cover


def test_queued_acknowledgement_during_metadata_preview_requires_fresh_confirmation(viewer, monkeypatch):
    view, frame, actual, source = viewer
    original, cover = source.read_bytes(), actual.cover.read_bytes()
    write = view.review_text.ChangeValue
    def queued_acknowledgement(text):
        if text:
            view.ack.SetValue(True)
            view.controls()
        write(text)

    with monkeypatch.context() as scoped:
        scoped.setattr(view.review_text, 'ChangeValue', queued_acknowledgement)
        view.review()
        frame.finish()
    assert view.plan is not None and view.reviewed == ui.choices(view.fields, view.selected)
    assert 'Reviewed current UI title' in view.review_text.GetValue()
    assert not view.ack.GetValue() and not view.buttons['export'].enabled
    view.export()
    assert len(frame.calls) == 1
    assert not (actual.exports / 'reviewed-from-ui').exists()

    view.ack.SetValue(True)
    view.controls()
    assert view.buttons['export'].enabled
    view.export()
    frame.finish()
    assert len(frame.calls) == 2 and view.plan is None
    _helpers['assert_complete'](actual, view.result)
    assert source.read_bytes() == original and actual.cover.read_bytes() == cover
