"""Current desktop worker and actual prepared-process lifetime, without wx.

The native controls and event queue are inert observers. The loaded production
run_job/on_close/finalizer bodies, ThreadPoolExecutor, Future, subprocess and
installation lease are real. These cases do not qualify a native window.
"""
import ast
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from queue import Empty, Queue
import threading
import time
from types import SimpleNamespace

import pytest

from carr_library.installation_lease import application_lease, installation_lease
from carr_library.security._files import TrustError
from carr_library.security import update_handoff as handoff

from .test_update_handoff import configuration, owned_handoff
from .test_update_controller_actions import _controller


class Controls:
    def __init__(self):
        self.enabled = True
        self.value = ''
    def Enable(self, value=True):
        self.enabled = value
    def Disable(self):
        self.enabled = False
    def SetValue(self, value):
        self.value = value


class Menus:
    def __init__(self):
        self.enabled = [True, True]
    def GetMenuCount(self):
        return len(self.enabled)
    def FindMenu(self, name):
        assert name == 'Help'
        return 1
    def EnableTop(self, index, value):
        self.enabled[index] = value


class CloseEvent:
    def __init__(self, can_veto):
        self.can_veto, self.veto, self.skipped = can_veto, False, False
    def CanVeto(self):
        return self.can_veto
    def Veto(self):
        assert self.can_veto
        self.veto = True
    def GetVeto(self):
        return self.veto
    def Skip(self):
        self.skipped = True


class EventQueue:
    def __init__(self):
        self.calls = Queue()
    def CallAfter(self, callback, *args, **kwargs):
        self.calls.put((callback, args, kwargs))
    def drain(self):
        while True:
            try:
                callback, args, kwargs = self.calls.get_nowait()
            except Empty:
                return
            callback(*args, **kwargs)


def _source(module):
    origin = Path(find_spec(module).origin)
    return origin, ast.parse(origin.read_text(encoding='utf-8'), filename=str(origin))


def _current_bodies(queue):
    origin, desktop = _source('carr_library.ui.desktop_app')
    classes = [item for item in desktop.body if isinstance(item, ast.ClassDef)
               and item.name == 'DesktopFrame']
    assert len(classes) == 1
    wanted = {'run_job', '_finish_job_controls', 'on_close'}
    methods = [item for item in classes[0].body if isinstance(item, ast.FunctionDef)
               and item.name in wanted]
    assert {item.name for item in methods} == wanted and len(methods) == 3

    class BaseFrame:
        def on_close(self, event):
            if self.native_veto and event.CanVeto():
                event.Veto()
            else:
                event.Skip()

    namespace = {'__name__': 'carr_library.ui.desktop_app',
        '__package__': 'carr_library.ui', 'wx': queue, 'BaseFrame': BaseFrame}
    node = ast.ClassDef(name='DesktopFrame', bases=[ast.Name(id='BaseFrame', ctx=ast.Load())],
                       keywords=[], body=methods, decorator_list=[])
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                 str(origin), 'exec'), namespace)
    origin, source = _source('carr_library.ui.trust_status')
    wanted = {'_scope_current', '_update_scope_current',
              'prepare_update_apply', 'run_update_aware_desktop'}
    functions = [item for item in source.body if isinstance(item, ast.FunctionDef)
                 and item.name in wanted]
    assert len(functions) == len(wanted) and {item.name for item in functions} == wanted
    ui = {'__name__': 'carr_library.ui.trust_status', '__package__': 'carr_library.ui',
          'wx': queue, 'TrustError': TrustError}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(origin), 'exec'), ui)
    return namespace['DesktopFrame'], ui


@pytest.fixture
def desktop(configuration):
    queue = EventQueue()
    frame_class, ui = _current_bodies(queue)
    frame = frame_class()
    frame.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='actual-current-desktop-test')
    frame.cancel_event = threading.Event()
    frame.working = frame.busy = frame._closing = frame.native_veto = False
    frame.choice, frame.cancel_button, frame.status = Controls(), Controls(), Controls()
    frame.book, frame.operation_progress, frame._save_coordinator = None, None, None
    frame.menu_bar = Menus()
    frame.trust_controller = _controller(configuration)
    frame.library = frame.trust_controller.update_library
    frame.messages, frame.closes, frame.shown = [], [], []
    frame.report = frame.messages.append
    frame.Show = lambda: frame.shown.append(True)
    def close(force=False):
        event = CloseEvent(not force)
        frame.closes.append(event)
        frame.on_close(event)
        return not event.GetVeto()
    frame.Close = close
    try:
        yield frame, queue, ui
    finally:
        manager = getattr(frame, '_update_owners', None)
        if manager is not None:
            manager.close()
        else:
            frame.executor.shutdown(wait=True, cancel_futures=True)


def _finish_worker(frame, future):
    result = future.result(timeout=10)
    # Future.done alone precedes its callbacks. This barrier runs on the exact
    # same executor after the operation and its original finish callback.
    frame.executor.submit(lambda: None).result(timeout=10)
    return result


@contextmanager
def _held_application(configuration):
    root = configuration.root
    prefix = root / 'app' / '.venv'
    prefix.mkdir(parents=True)
    (prefix / '.installation-complete').write_bytes(b'')
    (root / 'managed-install.ini').write_text('[installation]\nstate=complete\n', encoding='utf-8')
    (root / 'installation.lease').write_bytes(b'')
    with application_lease(prefix=prefix):
        with pytest.raises(RuntimeError):
            with installation_lease(root, exclusive=True):
                pytest.fail('The actual application lease was not held.')
        yield
    with installation_lease(root, exclusive=True) as owner:
        owner.check(root, True)


def _observe_abort_under_lease(monkeypatch, configuration):
    original = handoff.UpdateHandoff.abort
    observations = []
    def observed(owner):
        active = not owner.closed and not owner.transferred
        if active:
            with pytest.raises(RuntimeError):
                with installation_lease(configuration.root, exclusive=True):
                    pytest.fail('The application lease was released before owned-child settlement.')
        try:
            return original(owner)
        finally:
            if active:
                observations.append((owner, owner.process.poll(), owner.closed))
    monkeypatch.setattr(handoff.UpdateHandoff, 'abort', observed)
    return observations


def _prepare(frame, owned_handoff, *, entered=None, release=None):
    prepared = []
    def prepare(repository, package, *, restart=False, cancelled):
        assert repository == 'explicit reviewed local repository'
        assert package is prepared
        assert restart is False
        if entered is not None:
            entered.set()
            assert release.wait(10), 'The controlled prepare worker did not receive its test release.'
        owner = owned_handoff().wait_ready(timeout=5)
        prepared.append(owner)
        return owner
    frame.trust_controller.prepare_apply = prepare
    return prepared


def _start(frame, ui, prepared):
    return ui['prepare_update_apply'](frame, frame.trust_controller,
        'explicit reviewed local repository', prepared)


@pytest.mark.parametrize('fails', [False, True])
def test_current_run_job_returns_its_real_future_and_preserves_delivery(desktop, fails):
    frame, queue, ui = desktop
    failure, result = RuntimeError('Original worker failure'), object()
    done, failed, workers = [], [], []
    caller = threading.get_ident()
    def operation():
        workers.append(threading.get_ident())
        if fails:
            raise failure
        return result
    future = frame.run_job('Actual current worker', operation, done=done.append, failed=failed.append)
    if fails:
        with pytest.raises(RuntimeError) as caught:
            future.result(timeout=10)
        assert caught.value is failure
    else:
        assert future.result(timeout=10) is result
    frame.executor.submit(lambda: None).result(timeout=10)
    assert workers and workers[0] != caller
    assert frame.working and frame.busy and not done and not failed
    queue.drain()
    assert not frame.working and not frame.busy
    assert done == ([] if fails else [result])
    assert failed == ([failure] if fails else [])
    assert frame.choice.enabled and not frame.cancel_button.enabled


def test_normal_close_commits_once_and_final_drain_does_not_abort_transferred_host(
        desktop, configuration, owned_handoff):
    frame, queue, ui = desktop
    prepared = _prepare(frame, owned_handoff)
    with _held_application(configuration):
        future = _start(frame, ui, prepared)
        owner = _finish_worker(frame, future)
        assert not owner.transferred and not frame._closing
        ui['run_update_aware_desktop'](SimpleNamespace(MainLoop=queue.drain), frame)
        assert frame.shown == [True] and frame._closing and len(frame.closes) == 1
        assert owner.transferred and not owner.closed
        assert frame.update_handoff_receipt['status'] == 'HANDED_OFF'
        assert frame._update_owners.closed and not frame._update_owners.owners
        owner.process.wait(timeout=6)
        assert (owner.path / 'fixture-applied').read_bytes()
        assert owner.receipt()['activation'] == 'NOT_ESTABLISHED'


@pytest.mark.parametrize('refusal', ['native-veto', 'missing-closing-ack'])
def test_close_refusal_reaps_real_prepared_host_without_commit(
        desktop, configuration, owned_handoff, monkeypatch, refusal):
    frame, queue, ui = desktop
    if refusal == 'native-veto':
        frame.native_veto = True
    else:
        frame.Close = lambda: True
    prepared = _prepare(frame, owned_handoff)
    observed = _observe_abort_under_lease(monkeypatch, configuration)
    with _held_application(configuration):
        owner = _finish_worker(frame, _start(frame, ui, prepared))
        ui['run_update_aware_desktop'](SimpleNamespace(MainLoop=queue.drain), frame)
        assert owner.closed and not owner.transferred and owner.process.poll() == 0
        assert observed and all(row[1] is not None and row[2] for row in observed)
        assert not (owner.path / 'fixture-applied').exists()
        assert not hasattr(frame, 'update_handoff_receipt')
        if refusal == 'native-veto':
            assert frame.closes[0].GetVeto() and not frame._closing


@pytest.mark.parametrize('change', ['library-object', 'library-root', 'controller', 'closed'])
def test_suppressed_current_callback_cannot_drop_or_transfer_prepared_owner(
        desktop, configuration, owned_handoff, monkeypatch, change):
    frame, queue, ui = desktop
    prepared = _prepare(frame, owned_handoff)
    observed = _observe_abort_under_lease(monkeypatch, configuration)
    with _held_application(configuration):
        owner = _finish_worker(frame, _start(frame, ui, prepared))
        if change == 'library-object':
            frame.library = SimpleNamespace(root=frame.library.root)
        elif change == 'library-root':
            frame.library.root = frame.library.root.with_name('another-library')
        elif change == 'controller':
            frame.trust_controller = object()
        else:
            assert frame.Close(force=True)
        ui['run_update_aware_desktop'](SimpleNamespace(MainLoop=queue.drain), frame)
        assert owner.closed and owner.process.poll() is not None and not owner.transferred
        assert observed and all(row[1] is not None for row in observed)
        assert not (owner.path / 'fixture-applied').exists()
        assert not hasattr(frame, 'update_handoff_receipt')


@pytest.mark.parametrize('phase', ['preparing', 'result-awaiting-native-callback'])
def test_forced_close_drains_the_actual_current_worker_before_application_lease_exit(
        desktop, configuration, owned_handoff, monkeypatch, phase):
    frame, queue, ui = desktop
    entered, release = threading.Event(), threading.Event()
    prepared = _prepare(frame, owned_handoff,
        entered=entered if phase == 'preparing' else None, release=release)
    observed = _observe_abort_under_lease(monkeypatch, configuration)
    with _held_application(configuration):
        future = _start(frame, ui, prepared)
        if phase == 'preparing':
            assert entered.wait(10)
        else:
            _finish_worker(frame, future)
        def loop():
            assert frame.Close(force=True)
            assert frame._closing and frame.cancel_event.is_set()
            release.set()
        ui['run_update_aware_desktop'](SimpleNamespace(MainLoop=loop), frame)
        assert future.done() and frame._update_owners.closed
        assert len(prepared) == 1
        owner = prepared[0]
        assert owner.closed and not owner.transferred and owner.process.poll() is not None
        assert observed and not (owner.path / 'fixture-applied').exists()
        if phase == 'preparing':
            with pytest.raises(InterruptedError):
                future.result()
        queue.drain()
        assert not hasattr(frame, 'update_handoff_receipt')


def test_cancellation_after_prepare_and_before_delivery_never_commits(
        desktop, configuration, owned_handoff, monkeypatch):
    frame, queue, ui = desktop
    prepared = _prepare(frame, owned_handoff)
    observed = _observe_abort_under_lease(monkeypatch, configuration)
    with _held_application(configuration):
        owner = _finish_worker(frame, _start(frame, ui, prepared))
        frame.cancel_event.set()
        ui['run_update_aware_desktop'](SimpleNamespace(MainLoop=queue.drain), frame)
        assert owner.closed and not owner.transferred and observed
        assert not (owner.path / 'fixture-applied').exists()


@pytest.mark.parametrize('cleanup_error', [False, True])
def test_original_native_loop_error_survives_real_owned_cleanup(
        desktop, configuration, owned_handoff, monkeypatch, cleanup_error):
    frame, queue, ui = desktop
    observed = _observe_abort_under_lease(monkeypatch, configuration)
    original = RuntimeError('Original MainLoop failure')
    with _held_application(configuration):
        owner = owned_handoff().wait_ready(timeout=5)
        frame._update_owners = handoff.DesktopUpdateOwners(frame.executor)
        frame._update_owners.remember(owner)
        def loop():
            if cleanup_error:
                configuration.path.write_bytes(b'Actual changed authority during native loop failure')
            raise original
        with pytest.raises(RuntimeError) as caught:
            ui['run_update_aware_desktop'](SimpleNamespace(MainLoop=loop), frame)
        assert caught.value is original
        assert owner.closed and not owner.transferred and owner.process.poll() is not None
        assert observed and not (owner.path / 'fixture-applied').exists()
        if cleanup_error:
            assert isinstance(original.update_handoff_cleanup_error, TrustError)
        else:
            assert not hasattr(original, 'update_handoff_cleanup_error')


def test_primary_entrypoint_retains_its_real_lease_around_the_finalizer_bridge():
    _, tree = _source('carr_library.__main__')
    main = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == 'main']
    assert len(main) == 1
    decorators = [node.func.id if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                  else node.id if isinstance(node, ast.Name) else None
                  for node in main[0].decorator_list]
    assert 'installed_entrypoint' in decorators
    calls = [node for node in ast.walk(main[0]) if isinstance(node, ast.Call)]
    bridges = [node for node in calls if isinstance(node.func, ast.Name)
               and node.func.id == 'run_update_aware_desktop']
    assert len(bridges) == 1
    assert [node.id for node in bridges[0].args] == ['desktop', 'frame']
    assert not [node for node in calls if isinstance(node.func, ast.Attribute)
                and node.func.attr == 'MainLoop']


def test_finished_future_observer_waits_for_original_native_delivery_on_the_same_worker(
        desktop, configuration, owned_handoff, monkeypatch):
    frame, queue, ui = desktop
    entered, release_operation = threading.Event(), threading.Event()
    posting, release_post = threading.Event(), threading.Event()
    prepared = _prepare(frame, owned_handoff, entered=entered, release=release_operation)
    real_add, real_post = Future.add_done_callback, queue.CallAfter
    state = {'interleaved': False, 'observer_thread': None}
    caller = threading.get_ident()

    def post(callback, *args, **kwargs):
        if callback.__name__ == 'apply' and threading.get_ident() != caller:
            posting.set()
            assert release_post.wait(10), 'The test did not release original native delivery.'
        return real_post(callback, *args, **kwargs)

    def add_callback(future, callback):
        if callback.__name__ != 'settled' or state['interleaved']:
            return real_add(future, callback)
        state['interleaved'] = True
        release_operation.set()
        assert posting.wait(10), 'The real run_job callback did not reach native delivery.'
        assert future.done() and future.exception() is None
        assert queue.calls.empty()
        state['observer_thread'] = threading.get_ident()
        # The actual Future now invokes this second callback immediately while
        # its original callback is still blocked before wx.CallAfter(apply).
        try:
            result = real_add(future, callback)
            queue.drain()
            return result
        finally:
            release_post.set()

    monkeypatch.setattr(queue, 'CallAfter', post)
    monkeypatch.setattr(Future, 'add_done_callback', add_callback)
    with _held_application(configuration):
        try:
            future = _start(frame, ui, prepared)
            owner = _finish_worker(frame, future)
            assert state == {'interleaved': True, 'observer_thread': caller}
            # The old early observer would already have aborted this real
            # prepared child before original apply could be delivered.
            assert not owner.closed and not owner.transferred and owner.process.poll() is None
            assert frame.closes == []
            ui['run_update_aware_desktop'](SimpleNamespace(MainLoop=queue.drain), frame)
            assert owner.transferred and not owner.closed and frame._closing
            assert frame.update_handoff_receipt['status'] == 'HANDED_OFF'
            owner.process.wait(timeout=6)
            assert (owner.path / 'fixture-applied').read_bytes()
        finally:
            release_operation.set()
            release_post.set()
            manager = getattr(frame, '_update_owners', None)
            if manager is not None:
                manager.close()
