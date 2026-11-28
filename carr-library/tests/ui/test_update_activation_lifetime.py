"""Portable activation view lifetime with real signed state and owned children.

The imported fixtures build actual TUF/configuration/package state and spawn a
genuine isolated stdin-held child. That child is deliberately not the Windows
maintenance host. ready=True and returning it from prepare_handoff are disclosed
consent/withdrawal seams. wx peers and queues below represent only event order;
they do not claim native focus, modal destruction or installed activation.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import subprocess
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.security import activation
from carr_library.security._files import TrustError
from carr_library.ui import update_activation as view
from carr_library.ui import update_download as download
from tests.security.conftest import clock, repository
from tests.security.test_installed_activation import (
    activation_case, configured, managed, maintenance, real_handoff, review,
)


class Ticket:
    def __init__(self, callback):
        self.callback, self.stopped = callback, False

    def Stop(self):
        self.stopped = True


class NativeQueue:
    """Explicit callbacks, never a substitute for a native acceptance result."""
    def __init__(self):
        self.posted, self.delayed = [], []
        self.post_error = None

    def after(self, callback, *args, **kwargs):
        if self.post_error is not None:
            raise self.post_error('actual scheduling admission was interrupted')
        self.posted.append(lambda: callback(*args, **kwargs))

    def later(self, delay, callback):
        assert delay == 10
        ticket = Ticket(callback)
        self.delayed.append(ticket)
        return ticket

    def post(self):
        assert self.posted
        callback = self.posted.pop(0)
        callback()
        return callback

    def tick(self):
        assert self.delayed
        ticket = self.delayed.pop(0)
        assert not ticket.stopped
        ticket.callback()
        return ticket


class Control:
    def __init__(self, *args, **kwargs):
        self.value = kwargs.get('value', '')
        self.enabled = True

    def SetName(self, value):
        pass

    def SetLabel(self, value):
        pass

    def SetFocus(self):
        pass

    def Disable(self):
        self.enabled = False

    def Enable(self, value):
        self.enabled = value

    def Bind(self, *args, **kwargs):
        pass

    def GetValue(self):
        return self.value


class Acknowledgement(Control):
    def GetValue(self):
        # Explicit portable consent seam; real keyboard consent is a native gate.
        return True


class Layout:
    def __init__(self, *args):
        pass

    def Add(self, *args):
        pass


class Peer:
    def __init__(self, *args, **kwargs):
        self.alive, self.deleting = True, False
        self.ends, self.destroy_calls = [], 0
        self._native_destroyed = Event()
        self.after_destroy = None

    def __bool__(self):
        return self.alive

    def IsBeingDeleted(self):
        return self.deleting

    def CreateStdDialogButtonSizer(self, value):
        return object()

    def FindWindow(self, value):
        return Control()

    def SetSizer(self, value):
        pass

    def ShowModal(self):
        return 1

    def EndModal(self, answer):
        self.ends.append(answer)

    def Destroy(self):
        self.destroy_calls += 1
        self.alive = False
        self._native_destroyed.set()
        if self.after_destroy is not None:
            self.after_destroy()
        return True


class Frame:
    """One real executor; the facade exposes only the current Desktop interface."""
    def __init__(self, library):
        self.library = library
        self.cancel_event = Event()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.working = self._closing = False
        self.alive, self.deleting = True, False
        self.pending, self.delivered = [], []
        self.bindings, self.messages, self.native_calls = [], [], []
        self.admitted = self.close_calls = 0
        self.accept_close = True
        self.admission_error = self.admission_stage = None
        self.admission_entered = None
        self.native_error = self.native_error_at = None
        self._pending_update_handoff = None

    def __bool__(self):
        return self.alive

    def IsBeingDeleted(self):
        return self.deleting

    def GetId(self):
        self.native_calls.append('GetId')
        if self.native_error_at == 'GetId':
            raise self.native_error('native id setup interrupted')
        return 801

    def Bind(self, event, handler):
        self.native_calls.append('Bind')
        if self.native_error_at == 'Bind':
            raise self.native_error('native binding interrupted')
        self.bindings.append((event, handler))

    def Unbind(self, event, *, handler):
        self.bindings = [item for item in self.bindings if item != (event, handler)]

    def report(self, message):
        self.messages.append(message)

    def Close(self):
        self.close_calls += 1
        if self.accept_close:
            self._closing = True
        return self.accept_close

    def run_job(self, title, operation, *, done, failed):
        if self.admission_stage == 'before':
            raise self.admission_error('before the executor owns a future')
        assert not self.working and not self._closing
        self.working = True
        self.cancel_event.clear()
        self.admitted += 1
        future = self.executor.submit(operation)
        self.pending.append((future, done, failed))
        if self.admission_stage == 'after':
            assert self.admission_entered.wait(5)
            raise self.admission_error('after the actual executor admitted its future')

    def deliver(self):
        assert self.pending
        future, done, failed = self.pending.pop(0)
        try:
            value = future.result(timeout=5)
        except BaseException as error:
            self.working = False
            failed(error)
            self.delivered.append((future, done, failed, None, error))
        else:
            self.working = False
            done(value)
            self.delivered.append((future, done, failed, value, None))
        return self.delivered[-1]


@pytest.fixture
def ui_case(activation_case, real_handoff, monkeypatch):
    c = activation_case
    queue = NativeQueue()
    wx = SimpleNamespace(Dialog=Peer, TextCtrl=Control, CheckBox=Acknowledgement,
        BoxSizer=Layout, CallAfter=queue.after, CallLater=queue.later,
        EVT_WINDOW_DESTROY=object(), EVT_CHECKBOX=object(),
        ID_OK=1, ID_CANCEL=2, OK=4, CANCEL=8, DEFAULT_DIALOG_STYLE=16,
        RESIZE_BORDER=32, TE_MULTILINE=64, TE_READONLY=128, VERTICAL=256,
        EXPAND=512, ALL=1024, ALIGN_RIGHT=2048)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    frame = Frame(c.configured.data.app)
    notifications = []
    session = download.DownloadSession(frame, c.controller, c.source.repository,
        c.package.release, changed=lambda value: notifications.append(value.message))
    session.package = c.package  # The genuine fixture's already-verified package.
    dialog = Peer()
    dialog.session = session
    action = view.ActivationAction(dialog, session)
    session.activation = action
    real_handoff.ready = True  # Consent tests only, never a native READY claim.
    value = SimpleNamespace(case=c, owner=real_handoff, queue=queue, wx=wx,
        frame=frame, session=session, dialog=dialog, action=action,
        plan=review(c), notifications=notifications, releases=[])
    value.request_bytes = (real_handoff.root / 'request.json').read_bytes()
    data = c.configured.data
    original_data = data.app.database.read_bytes()
    original_anchor = data.anchor.load()
    original_program = maintenance.inventory(data.root / 'app')
    try:
        yield value
    finally:
        for release in value.releases:
            release.set()
        session.close()
        frame.cancel_event.set()
        frame.executor.shutdown(wait=True, cancel_futures=True)
        # An accepted portable handoff still has a real live child. The test,
        # not a pretend exited application, retains and withdraws that child.
        if not real_handoff.closed:
            real_handoff.abort()
        close = getattr(frame.library, 'close_search', None)
        if callable(close):
            assert close()
        assert data.app.database.read_bytes() == original_data
        assert data.anchor.load() == original_anchor
        assert maintenance.inventory(data.root / 'app') == original_program
        assert not data.tx.journal.exists()


def admit(case, monkeypatch, *, entered=None, release=None):
    def prepare(plan, *, cancelled):
        assert plan is case.plan
        assert not cancelled()
        if entered is not None:
            entered.set()
        if release is not None:
            assert release.wait(5), 'the genuine handoff result was not released'
        return case.owner
    monkeypatch.setattr(view, 'prepare_handoff', prepare)
    case.action._review_plan(case.plan, case.session.package)


def take_completed(case, monkeypatch):
    admit(case, monkeypatch)
    record = case.frame.deliver()
    assert record[0].done() and record[3] is case.owner and record[4] is None
    assert case.dialog.ends == [case.wx.ID_OK]
    assert case.action.take() is case.owner
    case.session.close()
    assert not case.owner.closed and case.owner.process.poll() is None
    return record


def closed_child(case):
    assert case.owner.closed and not case.owner.transferred
    assert case.owner.process.poll() is not None
    assert (case.owner.root / 'request.json').read_bytes() == case.request_bytes


def begin_wait(case):
    view.after_download_closed(case.frame, case.frame.library, case.session.root,
        case.owner, case.dialog, case.dialog._native_destroyed)


@contextmanager
def another_child(owner):
    """A second real owner, never a fabricated abort spy."""
    root = owner.root.parent / 'another-owned-child'
    root.mkdir()
    request = dict(owner.request, nonce='2' * 64)
    activation._fresh(root / 'request.json', request)
    checksum = sha256((root / 'request.json').read_bytes()).hexdigest()
    child = subprocess.Popen([sys.executable, '-I', '-B', '-c',
        'import sys; sys.stdout.buffer.write(b"other-child-ready\\n"); sys.stdout.buffer.flush(); sys.stdin.buffer.read()'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    other = activation.Handoff(child, root, request, checksum, owner.configuration)
    try:
        assert child.stdout.readline() == b'other-child-ready\n'
        assert child.poll() is None
        yield other
    finally:
        other.abort()
        child.communicate(timeout=5)


@pytest.mark.parametrize('state', ['dead', 'deleting'])
def test_post_take_parent_death_refuses_before_native_access(ui_case, monkeypatch, state):
    c = ui_case
    take_completed(c, monkeypatch)
    if state == 'dead':
        c.frame.alive = False
    else:
        c.frame.deleting = True
    with pytest.raises(TrustError, match='closed or changed'):
        begin_wait(c)
    closed_child(c)
    assert c.frame.native_calls == [] and c.frame.close_calls == 0
    assert not (c.owner.root / 'activate.json').exists()


@pytest.mark.parametrize('point', ['GetId', 'Bind', 'CallAfter'])
@pytest.mark.parametrize('error', [KeyboardInterrupt, SystemExit])
def test_post_take_native_setup_interruption_withdraws_real_child(
        ui_case, monkeypatch, point, error):
    c = ui_case
    take_completed(c, monkeypatch)
    if point == 'CallAfter':
        c.queue.post_error = error
    else:
        c.frame.native_error_at, c.frame.native_error = point, error
    with pytest.raises(error):
        begin_wait(c)
    closed_child(c)
    assert c.frame._pending_update_handoff is None
    assert c.frame.close_calls == 0 and not c.frame.bindings
    assert not (c.owner.root / 'activate.json').exists()


def test_two_death_conditions_precede_separate_close_and_duplicate_callbacks(
        ui_case, monkeypatch):
    c = ui_case
    record = take_completed(c, monkeypatch)
    begin_wait(c)
    first = c.queue.post()
    assert c.frame.close_calls == 0 and len(c.queue.delayed) == 1
    c.dialog._native_destroyed.set()  # Matching event, but peer still alive.
    c.queue.tick()
    assert c.frame.close_calls == 0 and len(c.queue.delayed) == 1
    c.dialog._native_destroyed.clear()
    c.dialog.alive = False  # False peer alone is also insufficient.
    c.queue.tick()
    assert c.frame.close_calls == 0 and len(c.queue.delayed) == 1
    c.dialog._native_destroyed.set()
    c.queue.tick()
    assert c.frame.close_calls == 0 and len(c.queue.posted) == 1
    separate = c.queue.post()
    assert c.frame.close_calls == 1 and c.frame._accepted_update_handoff is c.owner
    assert c.owner.transferred and c.owner.process.poll() is None
    consent = (c.owner.root / 'activate.json').read_bytes()
    assert json.loads(consent) == {'schema': 'carr-activation-consent/1',
        'request_sha256': c.owner.checksum, 'nonce': c.owner.request['nonce']}
    record[1](record[3])  # Genuine worker completion, delivered for a second time.
    first()
    separate()
    assert c.dialog.ends == [c.wx.ID_OK] and c.frame.close_calls == 1
    assert (c.owner.root / 'activate.json').read_bytes() == consent
    assert c.frame._pending_update_handoff is None and not c.frame.bindings


@pytest.mark.parametrize('point', ['admission', 'observed', 'posted-close'])
def test_another_real_pending_owner_is_preserved_when_old_owner_is_withdrawn(
        ui_case, monkeypatch, point):
    c = ui_case
    take_completed(c, monkeypatch)
    with another_child(c.owner) as other:
        if point == 'admission':
            c.frame._pending_update_handoff = other
            with pytest.raises(TrustError, match='Another activation'):
                begin_wait(c)
        else:
            begin_wait(c)
            if point == 'posted-close':
                c.dialog._native_destroyed.set()
                c.dialog.alive = False
                c.queue.post()
                assert c.frame.close_calls == 0 and len(c.queue.posted) == 1
            c.frame._pending_update_handoff = other
            c.queue.post()
        closed_child(c)
        assert c.frame._pending_update_handoff is other
        assert not other.closed and other.process.poll() is None
        assert not (other.root / 'activate.json').exists()
        assert c.frame.close_calls == 0


def test_ordinary_close_veto_aborts_only_this_child_and_retains_consent_record(
        ui_case, monkeypatch):
    c = ui_case
    take_completed(c, monkeypatch)
    c.frame.accept_close = False
    c.dialog.alive = False
    c.dialog._native_destroyed.set()
    begin_wait(c)
    c.queue.post()
    c.queue.post()
    closed_child(c)
    assert c.frame.close_calls == 1 and not c.frame._closing
    assert c.frame._pending_update_handoff is None and not c.frame.bindings
    assert not hasattr(c.frame, '_accepted_update_handoff')
    consent = json.loads((c.owner.root / 'activate.json').read_bytes())
    assert consent['request_sha256'] == c.owner.checksum
    assert c.frame.messages and 'remains open' in c.frame.messages[-1]


@pytest.mark.parametrize('stage', ['before', 'after'])
@pytest.mark.parametrize('error', [KeyboardInterrupt, SystemExit])
def test_actual_executor_admission_interruption_keeps_ownership_and_settles(
        ui_case, monkeypatch, stage, error):
    c = ui_case
    entered, release = Event(), Event()
    c.releases.append(release)
    c.frame.admission_stage, c.frame.admission_error = stage, error
    c.frame.admission_entered = entered
    with pytest.raises(error):
        admit(c, monkeypatch, entered=entered, release=release)
    assert c.session.cancelled.is_set() and not c.session.busy
    assert not c.frame.cancel_event.is_set()
    release.set()
    if stage == 'before':
        assert not entered.is_set() and c.frame.admitted == 0
        assert not c.owner.closed and c.owner.process.poll() is None
        assert c.action._owner is None  # The UI never acquired this fixture owner.
    else:
        assert entered.is_set() and c.frame.admitted == 1
        record = c.frame.deliver()
        assert isinstance(record[4], InterruptedError)
        closed_child(c)
        record[2](record[4])
    assert c.dialog.ends == [] and c.frame.close_calls == 0
    assert not (c.owner.root / 'activate.json').exists()


def test_real_prepared_result_is_withdrawn_before_queued_delivery(ui_case, monkeypatch):
    c = ui_case
    admit(c, monkeypatch)
    future = c.frame.pending[0][0]
    assert future.result(timeout=5) is c.owner
    c.session.close()
    closed_child(c)
    record = c.frame.deliver()
    assert record[3] is c.owner
    record[1](c.owner)
    assert c.dialog.ends == [] and c.frame.close_calls == 0
    assert not (c.owner.root / 'activate.json').exists()


@pytest.mark.parametrize('error', [KeyboardInterrupt, SystemExit])
def test_download_wrapper_aborts_taken_owner_when_handoff_setup_raises(
        ui_case, monkeypatch, error):
    c = ui_case
    admit(c, monkeypatch)
    c.frame.deliver()
    monkeypatch.setattr(download, 'create_download_dialog', lambda *args: c.dialog)

    def interrupted(*args):
        assert args[3] is c.owner
        assert c.action._released and c.session.closed
        assert not c.owner.closed and c.owner.process.poll() is None
        raise error('after actual modal return and taken ownership')

    monkeypatch.setattr(view, 'after_download_closed', interrupted)
    with pytest.raises(error):
        download.show_download(c.frame, c.session.controller, c.session.repository, c.session.release)
    closed_child(c)
    assert c.dialog.destroy_calls == 1 and c.frame.close_calls == 0
    assert not (c.owner.root / 'activate.json').exists()
