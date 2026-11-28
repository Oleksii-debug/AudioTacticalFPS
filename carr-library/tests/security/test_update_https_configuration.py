"""Actual current updater configuration, consent and borrowed-worker controls.

Only native widgets and the HTTPS metadata contact are controlled observers.
Owner documents, TUF packages, filesystem guards, current controller bodies,
ThreadPoolExecutor, progress receipts and saved preferences remain real.
No public site, production credential, native picker or installer is qualified.
"""
import ast
from hashlib import sha256
import json
from pathlib import Path
import socket
import subprocess
import threading
from types import SimpleNamespace

import pytest

from carr_library import progress as measured
from carr_library.security import controller as controllers
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.controller import configured_update_controller, release_text
from carr_library.security.update_handoff import ConfiguredRepositoryClient, OwnerUpdateConfiguration
from carr_library.security.update_runtime import UpdateHostProvisioning
from carr_library.security.updates import LocalRepositoryClient

from .test_update_handoff import configuration
from .test_update_runtime import recipe, _portable_bootstrap
from .test_update_controller_actions import _controller
from .test_update_ui import desktop, _finish_worker, _source, Controls


SITE = 'https://updates.invalid/approved/'


def _rewrite(selected, **repository):
    value = json.loads(selected.raw)
    value['repository'].update(repository)
    raw = json_bytes(value)
    selected.path.write_bytes(raw)
    result = type(selected)(selected.path, sha256(raw).hexdigest())
    for name in ('fixture_library', 'fixture_workspace'):
        if hasattr(selected, name):
            setattr(result, name, getattr(selected, name))
    return result


def _online(selected):
    return _rewrite(selected, endpoint=SITE)


def _preference(selected):
    return selected.work / 'update-check-preferences.json'


def _snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def _no_child(*args, **kwargs):
    pytest.fail('This configuration or metadata action must not create a child.')


def _frame_controller(frame, configuration):
    selected = _online(configuration)
    frame.trust_controller = configured_update_controller(
        selected.path, selected.sha256, frame.library)
    return selected, frame.trust_controller


class _Control(Controls):
    def __init__(self, value=False):
        super().__init__()
        self.value = value
        self.name = self.label = ''
        self.focused = self.default = False

    def GetValue(self):
        return self.value

    def SetName(self, value):
        self.name = value

    def SetLabel(self, value):
        self.label = value

    def SetDefault(self):
        self.default = True

    def SetFocus(self):
        self.focused = True


class _Modal:
    def __init__(self, observer, owner, **options):
        self.observer, self.owner, self.options = observer, owner, options
        self.buttons, self.destroyed = {}, False
        observer.dialogs.append(self)

    def CreateStdDialogButtonSizer(self, flags):
        return object()

    def FindWindow(self, identity):
        return self.buttons.setdefault(identity, _Control())

    def SetSizer(self, value):
        self.layout = value

    def ShowModal(self):
        if self.observer.modal_action is not None:
            self.observer.modal_action()
        return self.observer.modal_result

    def Destroy(self):
        self.destroyed = True


class _NativeObserver:
    ID_OK, ID_CANCEL, YES, NO = 101, 102, 103, 104
    DEFAULT_DIALOG_STYLE, RESIZE_BORDER, VERTICAL = 1, 2, 4
    TE_MULTILINE, TE_READONLY, EXPAND, ALL = 8, 16, 32, 64
    OK, CANCEL, ALIGN_RIGHT, YES_NO, NO_DEFAULT, ICON_QUESTION = 128, 256, 512, 1024, 2048, 4096
    EVT_TIMER, EVT_WINDOW_DESTROY = 'timer', 'destroy'

    def __init__(self, queue):
        self.CallAfter = queue.CallAfter
        self.dialogs, self.questions, self.timers, self.bindings, self.texts = [], [], [], [], []
        self.modal_result, self.answer, self.modal_action = self.ID_CANCEL, self.NO, None

    def Dialog(self, owner, **options):
        return _Modal(self, owner, **options)

    def TextCtrl(self, owner, *, value, style):
        control = _Control(value)
        self.texts.append(control)
        return control

    def BoxSizer(self, direction):
        return SimpleNamespace(Add=lambda *args: None)

    def MessageBox(self, message, title, flags, owner):
        self.questions.append((message, title, flags, owner))
        return self.answer

    def Timer(self, owner):
        timer = SimpleNamespace(owner=owner, starts=[], stopped=False)
        timer.Start = timer.starts.append
        timer.Stop = lambda: setattr(timer, 'stopped', True)
        self.timers.append(timer)
        return timer


class _MeasuredProgress:
    """Delegate all receipt and context behavior to the actual shared domain."""
    def __init__(self):
        self.hub, self.reporter = measured.ProgressHub(), None

    def start(self, title, **options):
        self.reporter = self.hub.start(title, **options)
        return self.reporter.event

    def bind(self, token):
        assert token == self.reporter.event.token
        return self.reporter.bind()

    def finish_result(self, result, *, cancelled, token):
        assert token == self.reporter.event.token
        return measured.finish_result(self.reporter, result, cancelled=cancelled)

    def fail(self, error, *, token):
        assert token == self.reporter.event.token
        return self.reporter.fail(error)

    def cancel(self, message, *, token):
        assert token == self.reporter.event.token
        return self.reporter.cancel(message)

    def tick(self):
        pass


def _ui(frame, queue):
    origin, source = _source('carr_library.ui.trust_status')
    names = {'_scope_current', '_update_scope_current', '_run_update_job',
             'show_update_review', 'install_update_check_timer'}
    functions = [node for node in source.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(functions) == len(names)
    status = next(node for node in source.body
                  if isinstance(node, ast.ClassDef) and node.name == 'TrustStatusDialog')
    methods = [node for node in status.body if isinstance(node, ast.FunctionDef)
               and node.name in {'on_background_checks', 'on_online_update'}]
    assert len(methods) == 2
    shell = ast.ClassDef(name='StatusMethods', bases=[], keywords=[], body=methods,
                         decorator_list=[])
    observer = _NativeObserver(queue)
    prepared = []
    namespace = {'__name__': 'carr_library.ui.trust_status', '__package__': 'carr_library.ui',
                 'wx': observer, 'TrustError': TrustError, 'release_text': release_text,
                 'show_prepared_update': lambda *args: prepared.append(args)}
    exec(compile(ast.fix_missing_locations(
        ast.Module(body=functions + [shell], type_ignores=[])), str(origin), 'exec'), namespace)
    frame.GetId = lambda: 437
    frame.Bind = lambda event, callback, *rest: observer.bindings.append((event, callback, rest))
    original = frame.run_job
    frame.test_futures = []

    def run_job(*args, **kwargs):
        future = original(*args, **kwargs)
        if future is not None:
            frame.test_futures.append(future)
        return future

    frame.run_job = run_job
    return namespace, observer, prepared


def _timer_callback(observer, event):
    values = [callback for kind, callback, rest in observer.bindings if kind == event]
    assert len(values) == 1
    return values[0]


@pytest.mark.parametrize('kind', ['configuration', 'recipe'])
def test_explicit_https_configuration_is_lazy_and_keeps_actual_offline_tuf_import(
        request, kind, repository, monkeypatch):
    selected = _online(request.getfixturevalue(kind))
    monkeypatch.setattr(socket, 'create_connection', _no_child)
    # Keep the actual Popen class and any cached asyncio subclass identity.
    monkeypatch.setattr(subprocess.Popen, '__init__', _no_child)
    controller = _controller(selected)
    assert type(controller.updates) is ConfiguredRepositoryClient
    assert type(controller.updates.local) is LocalRepositoryClient
    assert controller.update_endpoint == SITE and controller.updates.online.endpoint == SITE
    assert controller.updates.online.timeout == 60
    assert not controller.background_update_checks and not _preference(selected).exists()
    original = b'Current offline TUF target remains explicitly selectable.'
    repository.publish(original)
    review = controller.check_repository(repository.root)
    package = controller.download_review(repository.root, review)
    assert package.release == review and package.path.read_bytes() == original
    assert package.path.parent == controller.updates.local.downloads
    assert not list(controller.updates.online.downloads.glob('*.zip'))
    assert not (selected.work / 'handoffs').exists()


@pytest.mark.parametrize('kind', ['configuration', 'recipe'])
@pytest.mark.parametrize('fault', [
    'insecure', 'credentials', 'zero-port', 'unbound-ca', 'empty-ca', 'boolean-timeout', 'long-timeout'])
def test_invalid_transport_configuration_refuses_before_child_or_network(
        request, kind, fault, monkeypatch):
    selected = request.getfixturevalue(kind)
    monkeypatch.setattr(socket, 'create_connection', _no_child)
    monkeypatch.setattr(subprocess.Popen, '__init__', _no_child)
    options = {
        'insecure': dict(endpoint='http://updates.invalid/approved/'),
        'credentials': dict(endpoint='https://owner:secret@updates.invalid/approved/'),
        'zero-port': dict(endpoint='https://updates.invalid:0/approved/'),
        'unbound-ca': dict(endpoint=None, tls_ca_pem='not authorized without a site'),
        'empty-ca': dict(endpoint=SITE, tls_ca_pem=''),
        'boolean-timeout': dict(endpoint=SITE, timeout=True),
        'long-timeout': dict(endpoint=SITE, timeout=3601),
    }[fault]
    with pytest.raises(TrustError):
        _rewrite(selected, **options)
    assert not (selected.work / 'download-cache').exists()
    assert not _preference(selected).exists()


@pytest.mark.parametrize('other', [
    'https://another.invalid/approved/', 'https://updates.invalid/other/',
    'https://updates.invalid/approved', 'http://updates.invalid/approved/'])
def test_only_exact_configured_site_can_select_the_https_client(
        configuration, other, monkeypatch):
    controller = _controller(_online(configuration))
    monkeypatch.setattr(controller.updates.online, 'check', _no_child)
    monkeypatch.setattr(controller.updates.local, 'check', _no_child)
    with pytest.raises(TrustError, match='not configured'):
        controller.check_repository(other)
    assert controller.updates._client(SITE) is controller.updates.online
    assert not controller.background_update_checks


def test_explicit_saved_consent_is_configuration_bound_manual_by_default_and_hourly(
        configuration, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(controllers, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    selected = _online(configuration)
    controller = _controller(selected)
    assert not controller.background_update_due(now=10**9)
    with pytest.raises(TrustError, match='explicit consent'):
        controller.set_background_update_checks(True)
    assert not _preference(selected).exists()
    assert controller.set_background_update_checks(True, accepted=True) is True
    assert json.loads(_preference(selected).read_bytes()) == {
        'schema': 1, 'configuration_sha256': selected.sha256, 'enabled': True}
    loaded = _controller(selected)
    assert loaded.background_update_checks
    now[0] = 3699.0
    assert not loaded.reserve_background_update_check()
    now[0] = 3700.0
    assert loaded.reserve_background_update_check()
    assert not loaded.reserve_background_update_check()
    assert loaded.set_background_update_checks(False) is False
    assert not _controller(selected).background_update_checks
    invalid = json.loads(_preference(selected).read_bytes())
    invalid['configuration_sha256'] = '0' * 64
    _preference(selected).write_bytes(json_bytes(invalid))
    assert not _controller(selected).background_update_checks


@pytest.mark.parametrize('mutation', ['saved-consent', 'configuration', 'endpoint'])
def test_idle_metadata_guard_rechecks_returning_observer_mutations(
        configuration, repository, monkeypatch, mutation):
    selected = _online(configuration)
    controller = _controller(selected)
    repository.publish(b'Synthetic release metadata only.')
    review = controller.check_repository(repository.root)
    controller.set_background_update_checks(True, accepted=True)
    calls = []

    def contact(site, target, *, cancelled):
        calls.append((site, target))
        assert site == SITE and not cancelled()
        if mutation == 'saved-consent':
            value = json.loads(_preference(selected).read_bytes())
            value['enabled'] = False
            _preference(selected).write_bytes(json_bytes(value))
        elif mutation == 'configuration':
            selected.path.write_bytes(selected.raw + b'\n')
        else:
            controller.updates.endpoint = 'https://another.invalid/approved/'
        cancelled()
        pytest.fail('The returning observer mutation must refuse before a metadata result.')

    monkeypatch.setattr(controller.updates, 'check', contact)
    monkeypatch.setattr(controller.updates, 'download', _no_child)
    with pytest.raises(TrustError):
        controller.check_background_repository()
    assert calls == [(SITE, controller.target)]
    assert not list(controller.updates.online.downloads.glob('*.zip'))
    assert not (selected.work / 'handoffs').exists()
    assert review.sha256 and review.length


@pytest.mark.parametrize('exceptional', [False, True])
def test_idle_metadata_initial_stop_or_original_exception_never_contacts_site(
        configuration, monkeypatch, exceptional):
    selected = _online(configuration)
    controller = _controller(selected)
    controller.set_background_update_checks(True, accepted=True)
    original = RuntimeError('Original caller stop observer failure')
    monkeypatch.setattr(controller.updates, 'check', _no_child)

    def stop():
        if exceptional:
            raise original
        return True

    with pytest.raises(RuntimeError if exceptional else InterruptedError) as caught:
        controller.check_background_repository(cancelled=stop)
    if exceptional:
        assert caught.value is original
    assert not list(controller.updates.online.downloads.glob('*.zip'))


def test_actual_preparation_changes_authority_and_does_not_inherit_recipe_consent(
        recipe, monkeypatch):
    selected = _online(recipe)
    before = _snapshot(selected.fixture_library.root)
    calls = _portable_bootstrap(monkeypatch, selected)
    controller = _controller(selected)
    controller.set_background_update_checks(True, accepted=True)
    saved = _preference(selected).read_bytes()
    result = controller.prepare_update_host()
    assert len(calls) == 2 and result['status'] == 'PREPARED'
    assert controller.provisioning is None and controller.handoff is not None
    assert controller.handoff.configuration.sha256 != selected.sha256
    assert controller.update_endpoint == SITE
    assert not controller.background_update_checks
    assert _preference(selected).read_bytes() == saved
    assert _snapshot(selected.fixture_library.root) == before
    assert not (selected.work / 'handoffs').exists()


@pytest.mark.parametrize('observer_fails', [False, True])
def test_actual_borrowed_worker_preserves_verified_package_after_late_stop_and_progress_failure(
        desktop, configuration, repository, monkeypatch, observer_fails):
    frame, queue, unused = desktop
    selected, controller = _frame_controller(frame, configuration)
    ui, observer, prepared = _ui(frame, queue)
    frame.operation_progress = _MeasuredProgress()
    original = b'Only an actually verified current TUF package can finish progress.'
    repository.publish(original)
    review = controller.check_repository(repository.root)
    received, workers, failures = [], [], []
    report = measured.report_progress

    def observed(**values):
        if observer_fails and values.get('completed') == len(original) // 2:
            failures.append('observer only')
            raise RuntimeError('Unavailable progress observer')
        return report(**values)

    monkeypatch.setattr(measured, 'report_progress', observed)

    def operation(cancelled, progress):
        workers.append(threading.get_ident())
        assert not cancelled()
        progress(0, len(original), 'Unverified bytes')
        progress(len(original) // 2, len(original), 'Unverified bytes')
        package = controller.download_review(repository.root, review, cancelled=cancelled)
        progress(len(original), len(original), 'Signed package verified and saved')
        assert frame.operation_progress.reporter.event.percent == 99
        frame.cancel_event.set()
        return {'status': 'verified', 'package': package}

    future = ui['_run_update_job'](frame, controller, 'Measured current download', operation,
                                  done=received.append, progress_unit='bytes')
    result = _finish_worker(frame, future)
    assert result['package'].path.read_bytes() == original and not received
    assert len(workers) == 1 and workers[0] != threading.get_ident()
    queue.drain()
    event = frame.operation_progress.reporter.event
    assert received == [result] and event.state == 'complete'
    assert event.verified and event.percent == 100 and event.completed == len(original)
    assert event.unit == 'bytes' and failures == (['observer only'] if observer_fails else [])
    assert frame.cancel_event.is_set() and not frame.working
    assert not observer.dialogs and not observer.questions and not prepared
    assert not (selected.work / 'handoffs').exists()


@pytest.mark.parametrize('choice', ['cancel', 'changed-library', 'download'])
def test_actual_review_body_requires_current_modal_acceptance_before_download(
        desktop, configuration, repository, choice):
    frame, queue, unused = desktop
    selected, controller = _frame_controller(frame, configuration)
    ui, observer, prepared = _ui(frame, queue)
    repository.publish(b'Explicit review required before the actual signed target download.')
    review = controller.check_repository(repository.root)
    observer.modal_result = observer.ID_CANCEL if choice == 'cancel' else observer.ID_OK
    if choice == 'changed-library':
        observer.modal_action = lambda: setattr(frame, 'library', SimpleNamespace(root=selected.library))
    ui['show_update_review'](frame, controller, repository.root, review)
    assert len(observer.dialogs) == 1 and observer.dialogs[0].destroyed
    assert observer.dialogs[0].buttons[observer.ID_OK].label == 'Download or resume verified package'
    assert review.sha256 in observer.texts[0].value
    if choice != 'download':
        assert not frame.test_futures and not prepared
        assert not list(controller.updates.local.downloads.glob('*.zip'))
    else:
        assert len(frame.test_futures) == 1
        result = _finish_worker(frame, frame.test_futures[0])
        queue.drain()
        assert prepared == [(frame, controller, repository.root, result['package'])]
        assert result['status'] == 'verified' and result['package'].release == review
        assert result['package'].path.read_bytes() == b'Explicit review required before the actual signed target download.'
    assert not (selected.work / 'handoffs').exists()


@pytest.mark.parametrize('state', ['manual', 'busy', 'changed-library', 'saved-revocation', 'enabled'])
def test_idle_timer_uses_only_the_current_serial_worker_and_never_downloads_or_opens_review(
        desktop, configuration, repository, monkeypatch, state):
    frame, queue, unused = desktop
    selected, controller = _frame_controller(frame, configuration)
    ui, observer, prepared = _ui(frame, queue)
    repository.publish(b'Background action may inspect only this signed metadata.')
    workers = []
    original_check = controller.updates.local.check

    def contact(site, target, *, cancelled):
        workers.append(threading.get_ident())
        assert site == SITE and not cancelled()
        return original_check(repository.root, target, cancelled=cancelled)

    monkeypatch.setattr(controller.updates.online, 'check', contact)
    monkeypatch.setattr(controller.updates, 'download', _no_child)
    monkeypatch.setattr(controller.handoff, 'prepare', _no_child)
    if state != 'manual':
        controller.set_background_update_checks(True, accepted=True)
    controller._next_update_check = 0
    if state == 'busy':
        frame.working = True
    elif state == 'changed-library':
        frame.library = SimpleNamespace(root=selected.library)
    elif state == 'saved-revocation':
        value = json.loads(_preference(selected).read_bytes())
        value['enabled'] = False
        _preference(selected).write_bytes(json_bytes(value))
    before_controls = (frame.choice.enabled, frame.cancel_button.enabled, frame.status.value)
    ui['install_update_check_timer'](frame)
    ui['install_update_check_timer'](frame)
    assert len(observer.timers) == 1 and observer.timers[0].starts == [60000]
    tick = _timer_callback(observer, observer.EVT_TIMER)
    tick()
    if state == 'enabled':
        future = frame.update_check_future
        result = _finish_worker(frame, future)
        queue.drain()
        assert result.version and len(workers) == 1 and workers[0] != threading.get_ident()
        assert 'signed update is available' in controller._notice
        tick()
        assert frame.update_check_future is future and len(workers) == 1
    else:
        frame.executor.submit(lambda: None).result(timeout=10)
        queue.drain()
        assert not hasattr(frame, 'update_check_future') and workers == []
    assert not frame.test_futures and not prepared and not observer.dialogs and not observer.questions
    assert (frame.choice.enabled, frame.cancel_button.enabled, frame.status.value) == before_controls
    assert not frame.messages and not list(controller.updates.online.downloads.glob('*.zip'))
    assert not (selected.work / 'handoffs').exists()
    skipped = []
    destroy = _timer_callback(observer, observer.EVT_WINDOW_DESTROY)
    destroy(SimpleNamespace(GetId=lambda: 999, Skip=lambda: skipped.append('other')))
    assert not observer.timers[0].stopped
    destroy(SimpleNamespace(GetId=lambda: 437, Skip=lambda: skipped.append('host')))
    assert observer.timers[0].stopped and skipped == ['other', 'host']


def test_queued_idle_check_rereads_saved_consent_before_any_contact(
        desktop, configuration, monkeypatch):
    frame, queue, unused = desktop
    selected, controller = _frame_controller(frame, configuration)
    ui, observer, prepared = _ui(frame, queue)
    controller.set_background_update_checks(True, accepted=True)
    controller._next_update_check = 0
    entered, release = threading.Event(), threading.Event()

    def occupied():
        entered.set()
        assert release.wait(10), 'Release the existing serial worker in every test path.'

    blocker = frame.executor.submit(occupied)
    try:
        assert entered.wait(10)
        monkeypatch.setattr(controller.updates, 'check', _no_child)
        ui['install_update_check_timer'](frame)
        _timer_callback(observer, observer.EVT_TIMER)()
        future = frame.update_check_future
        assert not future.done()
        controller.set_background_update_checks(False)
    finally:
        release.set()
        blocker.result(timeout=10)
    with pytest.raises(TrustError, match='consent'):
        future.result(timeout=10)
    frame.executor.submit(lambda: None).result(timeout=10)
    queue.drain()
    assert 'unavailable' in controller._notice
    assert not frame.test_futures and not observer.dialogs and not prepared
    assert not (selected.work / 'handoffs').exists()


@pytest.mark.parametrize('accept', [False, True])
def test_idle_checkbox_requires_default_no_confirmation_and_persists_via_current_worker(
        desktop, configuration, accept):
    frame, queue, unused = desktop
    selected, controller = _frame_controller(frame, configuration)
    ui, observer, prepared = _ui(frame, queue)
    ended = []
    panel = SimpleNamespace(frame=frame, controller=controller,
        _current=ui['_update_scope_current'](frame, controller),
        background_checks=_Control(True), EndModal=ended.append)
    observer.answer = observer.YES if accept else observer.NO
    ui['StatusMethods'].on_background_checks(panel)
    assert len(observer.questions) == 1
    assert observer.questions[0][2] & observer.NO_DEFAULT
    if not accept:
        assert panel.background_checks.GetValue() is False
        assert not ended and not frame.test_futures and not _preference(selected).exists()
        assert not controller.background_update_checks
    else:
        assert ended == [observer.ID_OK] and len(frame.test_futures) == 1
        assert _finish_worker(frame, frame.test_futures[0]) is True
        queue.drain()
        assert controller.background_update_checks
        assert json.loads(_preference(selected).read_bytes())['configuration_sha256'] == selected.sha256
        assert json.loads(_preference(selected).read_bytes())['enabled'] is True
        assert len(observer.timers) == 1 and 'enabled' in frame.messages[-1]
    assert not prepared and not list(controller.updates.online.downloads.glob('*.zip'))
    assert not (selected.work / 'handoffs').exists()
