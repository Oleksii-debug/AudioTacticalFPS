"""OCR dialog settlement and cancellation; synthetic UI, not native accessibility."""
from concurrent.futures import Future
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest
from carr_library.ui.ocr_language_dialog import OcrOptionsActions


class Control:
    def __init__(self):
        self.enabled = True
        self.items = ['old']
        self.label = None

    def Enable(self): self.enabled = True
    def Disable(self): self.enabled = False
    def SetItems(self, items): self.items = list(items)
    def SetLabel(self, label): self.label = label


def catalogue(profile='installed', *, unavailable=False):
    return SimpleNamespace(model_profile=profile,
                           integrity='unavailable' if unavailable else 'system_installation',
                           selectable=() if unavailable else ('eng',), codes=('eng',),
                           engine_version='synthetic OCR')


@pytest.fixture
def view(monkeypatch):
    v = OcrOptionsActions()
    v.busy = v.closed = False
    v.cancel_event = Event()
    v.catalog = catalogue()
    v.visible_codes = ('eng',)
    v.initial = SimpleNamespace(model_profile='installed')
    v.active_pack = None
    v.ok = Control()
    v.rescan_button = Control()
    v.profile = Control()
    v.automatic = Control()
    v.rotation = Control()
    v.available = Control()
    v.pack_stop = Control()
    v.pack_controls = [Control(), Control()]
    v.pending = []
    v._model_profile = lambda: v.initial.model_profile
    v.filter_models = Mock()
    v._show_selected = Mock()
    v._presets = Mock(return_value=None)
    v.report = Mock()
    v.executor = SimpleNamespace(submit=Mock())
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(CallAfter=v.pending.append))
    return v


def assert_idle(v, *, usable):
    assert not v.busy
    assert v.rescan_button.enabled and v.profile.enabled and v.automatic.enabled and v.rotation.enabled
    assert all(c.enabled for c in v.pack_controls)
    assert not v.pack_stop.enabled
    assert v.ok.enabled is usable


def start(v, mode, future=None):
    future = Future() if future is None else future
    v.executor.submit.return_value = future
    v.executor.submit.side_effect = None
    success = Mock(side_effect=lambda result: setattr(v, 'catalog', result))
    if mode == 'scan':
        v.rescan()
    else:
        v._pack_job('Checking pack', lambda: None, success, activation=True)
    return future, success


@pytest.mark.parametrize('profile,pack', [('installed', None), ('fast', None), ('best', None),
                                         ('installed', ('/reviewed', 'a' * 64))])
@pytest.mark.parametrize('previous', [False, True])
@pytest.mark.parametrize('error', [RuntimeError, OSError, ValueError])
def test_failed_scan_submission_unlocks_and_invalidates_inventory(view, profile, pack, previous, error):
    view.initial.model_profile = profile
    view.active_pack = pack
    view.catalog = catalogue(profile) if previous else None
    view.executor.submit.side_effect = error('executor rejected scan')
    view.rescan()
    assert_idle(view, usable=False)
    assert view.catalog is None and view.visible_codes == () and view.available.items == []
    assert 'executor rejected scan' in view.report.call_args.args[0]
    assert view.pending == []
    f, _ = start(view, 'scan')
    f.set_result(catalogue(profile))
    view.pending.pop()()
    assert_idle(view, usable=True)


@pytest.mark.parametrize('outcome', ['success', 'unavailable', 'error'])
@pytest.mark.parametrize('cancel_order', ['before_worker_completion', 'after_worker_completion'])
def test_cancelled_scan_never_enables_old_or_new_inventory(view, outcome, cancel_order):
    f, _ = start(view, 'scan')
    if cancel_order == 'before_worker_completion':
        view.stop_pack()
    if outcome == 'error':
        f.set_exception(RuntimeError('late worker error'))
    else:
        f.set_result(catalogue(unavailable=outcome == 'unavailable'))
    if cancel_order == 'after_worker_completion':
        view.stop_pack()
    view.pending.pop()()
    assert_idle(view, usable=False)
    assert view.catalog is None and view.available.items == []
    assert 'cancelled' in view.report.call_args.args[0]
    assert not view.filter_models.called


@pytest.mark.parametrize('old_mode', ['scan', 'pack'])
@pytest.mark.parametrize('new_mode', ['scan', 'pack'])
@pytest.mark.parametrize('outcome', ['success', 'error'])
def test_duplicate_old_completion_cannot_unlock_or_report_over_new_job(view, old_mode, new_mode, outcome):
    old, success = start(view, old_mode)
    if outcome == 'success':
        old.set_result(catalogue())
    else:
        old.set_exception(ValueError('old failure'))
    callback = view.pending.pop()
    callback()
    new, new_success = start(view, new_mode)
    report_before = view.report.call_count
    success_before = success.call_count
    before = view.catalog
    callback()
    assert view.busy and not view.ok.enabled and not view.rescan_button.enabled and not view.rotation.enabled
    assert not view.profile.enabled and view.pack_stop.enabled
    assert view.catalog is before and view.report.call_count == report_before
    assert success.call_count == success_before
    new.set_result(catalogue())
    view.pending.pop()()
    assert_idle(view, usable=True)
    assert new_success.call_count == (new_mode == 'pack')


class CallbackRegistrationFailure:
    def add_done_callback(self, callback):
        complete = Future()
        complete.set_result(catalogue())
        callback(complete)
        raise RuntimeError('callback registration failed')


@pytest.mark.parametrize('failed_mode', ['scan', 'pack'])
@pytest.mark.parametrize('new_mode', ['scan', 'pack'])
def test_queued_callback_after_registration_failure_is_inert(view, failed_mode, new_mode):
    _, success = start(view, failed_mode, CallbackRegistrationFailure())
    assert_idle(view, usable=failed_mode == 'pack')
    assert 'callback registration failed' in view.report.call_args.args[0]
    late = view.pending.pop()
    new, _ = start(view, new_mode)
    before = view.report.call_count
    late()
    assert view.busy and not view.ok.enabled and not view.rescan_button.enabled
    assert view.report.call_count == before and not success.called
    new.set_result(catalogue())
    view.pending.pop()()
    assert_idle(view, usable=True)


@pytest.mark.parametrize('closed,busy', [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize('already_cancelled', [False, True])
def test_stop_outside_live_operation_does_not_change_state_or_feedback(view, closed, busy, already_cancelled):
    view.closed, view.busy = closed, busy
    if already_cancelled:
        view.cancel_event.set()
    view.stop_pack()
    assert view.cancel_event.is_set() is already_cancelled
    view.report.assert_not_called()


@pytest.mark.parametrize('mode', ['scan', 'pack'])
@pytest.mark.parametrize('closed_before_queue', [False, True])
def test_closed_dialog_drops_async_completion(view, mode, closed_before_queue):
    f, success = start(view, mode)
    before = view.report.call_count
    if closed_before_queue:
        view.closed = True
    f.set_result(catalogue())
    view.closed = True
    for callback in view.pending:
        callback()
    assert view.report.call_count == before and not success.called
    assert not view.ok.enabled and not view.rescan_button.enabled


def test_valid_scan_and_pack_recover_after_stop_request(view):
    old, success = start(view, 'pack')
    view.stop_pack()
    old.set_result(catalogue())
    view.pending.pop()()
    assert not success.called
    assert_idle(view, usable=True)
    new, _ = start(view, 'scan')
    assert not view.cancel_event.is_set()
    new.set_result(catalogue())
    view.pending.pop()()
    assert_idle(view, usable=True)
