"""Execute real recording callbacks; these are not hardware or native UI claims."""
import ast
from concurrent.futures import Future
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.capture_types import AudioCancelled, AudioCleanupPending, AudioUnavailable
from carr_library.audio import windows_recording
from carr_library.audio.recording import DirectShowStartError, RecordingOptions, RecordingState
from carr_library.audio.playback_devices import PlaybackDevice
from carr_library.ui.recording_labels import RECORDING_UK
from carr_library.ui.studio_dialog_language import dialog_translator


class Control:
    def __init__(self, value='', selection=0):
        self.value, self.selection, self.items, self.enabled = value, selection, [], True
    def Enable(self, enabled): self.enabled = enabled
    def GetSelection(self): return self.selection
    def SetSelection(self, selected): self.selection = selected
    def SetItems(self, items): self.items = list(items)
    def GetValue(self): return self.value
    def SetValue(self, value): self.value = value
    def AppendText(self, value): self.value += value
    def GetStringSelection(self): return str(self.value)
    def SetLabel(self, value): self.value = value
    def Pulse(self): pass


class Progress:
    def __init__(self):
        self.ready, self.fail_on, self.holds, self.events = False, None, [], []
    def hold_audio(self, *, recording=False):
        assert recording is True
        if self.fail_on == 'hold':
            raise RuntimeError('Another media owner cannot confirm silence')
        owner = self
        class Hold:
            closed = False
            @property
            def ready(self): return owner.ready
            def close(self): self.closed = True
        hold = Hold()
        self.holds.append(hold)
        return hold
    def start(self, *args, **kwargs):
        if self.fail_on == 'start': raise RuntimeError('Detached progress view')
        return 1
    def update(self, *args, **kwargs): pass
    def succeed(self, *args, **kwargs):
        if self.fail_on == 'succeed': raise RuntimeError('Detached progress view')
        self.events.append('completed')
    def fail(self, *args, **kwargs): self.events.append('failed')
    def cancel(self, *args, **kwargs): self.events.append('cancelled')


class Executor:
    def __init__(self): self.pending = []
    def submit(self, callback):
        future = Future()
        self.pending.append((callback, future))
        return future
    def finish(self):
        callback, future = self.pending.pop(0)
        try:
            result = callback()
        except BaseException as exc:
            future.set_exception(exc)
        else:
            future.set_result(result)


def handlers(values):
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/recording_dialog.py'
    module = ast.parse(source.read_text(encoding='utf-8'))
    window = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == 'show_recording')
    names = {'current', 'operation_cancelled', 'later', 'cancel_content_request', 'controls', 'release_holds', 'release_completed', 'release_when_stopped', 'poll_cleanup', 'display_record', 'show_records', 'run', 'choose_runtime', 'discover_inventory', 'refresh',
             'start', 'close', 'stop_recording', 'cancel_recording', 'refresh_outputs',
             'capture_notice', 'pause_recording', 'resume_recording', 'preview', 'stop_playback', 'use', 'capture_selection_changed'}
    definitions = [node for node in window.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in definitions} == names
    result = ', '.join(repr(name) + ': ' + name for name in sorted(names)) + ", 'detach': detach"
    factory = ast.parse('def build(' + ', '.join(values) + '):\n    return {' + result + '}\n')
    factory.body[0].body[:0] = definitions + ast.parse('def detach():\n    nonlocal alive\n    alive = False\n').body
    namespace = {'RecordingOptions': RecordingOptions, 'RecordingState': RecordingState, 'AudioCancelled': AudioCancelled, 'AudioCleanupPending': AudioCleanupPending, 'time': time, 'threading': threading,
                 'MicrophoneOpenError': windows_recording.MicrophoneOpenError,
                 'DirectShowStartError': DirectShowStartError,
                 'RecordingService': values['runtime_factory'],
                 'tr': dialog_translator(values['frame'], RECORDING_UK)}
    exec(compile(ast.fix_missing_locations(factory), str(source), 'exec'), namespace)
    return SimpleNamespace(**namespace['build'](**values))


@pytest.fixture
def view():
    progress, parent = Progress(), Progress()
    deferred, captures, executor = [], [], Executor()
    device = SimpleNamespace(id='selected-device', name='Explicit microphone')
    result = {'id': 'retained', 'title': 'My recording', 'created': '2026-11-27T01:00:00Z',
              'path': '/private/retained.wav', 'audio': {'duration_seconds': 1.0, 'sample_rate': 24000, 'channels': 1}}
    def capture(device_id, **kwargs):
        captures.append((device_id, kwargs))
        if kwargs['cancelled'](): raise AudioCancelled('User cancelled before capture')
        kwargs['progress'](1.0)
        return result
    output = PlaybackDevice(1, 'Explicit headphones', 'test-output-interface', 1, 2, 3, 2)
    service = SimpleNamespace(devices=Mock(return_value=(device,)), capture=capture,
                              get=Mock(return_value=result),
                              monitoring_outputs=Mock(return_value=(output,)))
    buttons = {name: Control() for name in ('runtime', 'refresh', 'refresh_outputs', 'start', 'pause', 'resume', 'stop', 'cancel', 'preview', 'use', 'stop_preview', 'close')}
    library = SimpleNamespace(root=Path('/synthetic-library'))
    frame = SimpleNamespace(library=library, _closing=False, report=Mock())
    values = dict(library=library, timers=set(), content_request=None, runtime_choice_active=False, start_admission_active=False, runtime_factory=Mock(), gauge=Control(), progress_label=Control(), busy=False, verifying_playback=False, alive=True, closing=False, generation=0, active_future=None, devices=(), records=(), holds=[],
        cleanup_owner=None, cleanup_future=None, cleanup_retry=None, hold_guard=threading.RLock(), frame=frame,
        outputs=(), recording_state='idle', monitor_enabled=Control(False), monitor_output=Control(selection=-1),
        paused=threading.Event(),
        selected_result=None, on_selected=Mock(), controllers=(progress, parent), progress=progress, player=Mock(),
        executor=executor, service=service, cancelled=threading.Event(), stopped=threading.Event(),
        microphone=Control(selection=-1), title=Control('My recording'), minutes=Control(2),
        sample_rate=Control('24000'), channels=Control(selection=0), saved=Control(selection=-1),
        buttons=buttons, details=Control(), status=Control(), dialog=Mock(),
        wx=SimpleNamespace(NOT_FOUND=-1, ID_CANCEL=2, ID_OK=1, CallAfter=lambda callback: callback(),
                           CallLater=lambda delay, callback: deferred.append(callback)))
    return SimpleNamespace(handlers=handlers(values), values=values, progress=progress, parent=parent,
        deferred=deferred, captures=captures, executor=executor, service=service, result=result)


def discovered(view):
    view.handlers.refresh()
    view.executor.finish()
    view.values['microphone'].SetSelection(0)


def test_discovery_never_records_or_automatically_selects_even_a_single_microphone(view):
    view.handlers.start()
    assert view.captures == [] and view.executor.pending == []
    view.handlers.refresh()
    assert view.service.devices.call_count == 0 and view.captures == []
    view.executor.finish()
    assert view.values['microphone'].GetSelection() == -1
    assert view.values['microphone'].items == ['Explicit microphone (selected)']
    view.handlers.start()
    assert view.captures == [] and view.executor.pending == []


def test_start_waits_for_recording_silence_then_passes_explicit_device_and_options(view):
    discovered(view)
    view.handlers.start()
    assert view.captures == [] and view.executor.pending == []
    assert len(view.progress.holds) == len(view.parent.holds) == 1
    view.progress.ready = view.parent.ready = True
    view.deferred.pop(0)()
    assert view.captures == []
    view.handlers.stop_recording()
    view.executor.finish()
    device_id, options = view.captures[0]
    assert device_id == 'selected-device'
    assert options['title'] == 'My recording'
    assert options['options'].max_seconds == 120 and options['options'].sample_rate == 24000
    assert options['stop_requested']() is True and options['cancelled']() is False
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert view.values['status'].value.startswith('Saved and verified.')


@pytest.mark.parametrize('action', ['stop_recording', 'cancel_recording'])
def test_stop_or_cancel_while_waiting_for_silence_never_opens_microphone(view, action):
    discovered(view)
    view.handlers.start()
    getattr(view.handlers, action)()
    view.deferred.pop(0)()
    assert view.captures == [] and view.executor.pending == []
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert view.values['buttons']['refresh'].enabled


def test_close_active_capture_waits_for_cleanup_without_releasing_recording_hold(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    event = Mock()
    view.handlers.close(event)
    event.Veto.assert_called_once()
    assert view.values['cancelled'].is_set() and not view.progress.holds[0].closed
    view.values['dialog'].EndModal.assert_not_called()
    view.executor.finish()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    view.values['dialog'].EndModal.assert_called_once_with(2)
    assert view.progress.events[-1] == 'cancelled'


def test_partial_silence_admission_failure_releases_existing_holds_and_does_not_record(view):
    discovered(view)
    view.parent.fail_on = 'hold'
    view.handlers.start()
    assert view.progress.holds[0].closed
    assert view.captures == [] and view.executor.pending == []
    assert 'cannot confirm silence' in view.values['status'].value


def test_exceptional_modal_exit_retains_audio_hold_until_capture_future_completes(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.values['cancelled'].set()
    view.handlers.release_when_stopped()
    assert not view.progress.holds[0].closed and not view.parent.holds[0].closed
    view.executor.finish()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed


@pytest.mark.parametrize('failure', ['start', 'succeed'])
def test_progress_observer_failure_cannot_turn_retained_recording_into_failed_work(view, failure):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.progress.fail_on = failure
    view.handlers.start()
    view.executor.finish()
    assert view.values['status'].value.startswith('Saved and verified.')
    assert view.values['saved'].items == ['My recording (2026-11-27T01:00:00)']
    assert len(view.captures) == 1 and view.progress.holds[0].closed
    assert 'Detached progress view' in view.progress.reporting_error


@pytest.mark.parametrize('action', ['preview', 'use'])
@pytest.mark.parametrize('interrupt', ['cancel_recording', 'close'])
def test_cancel_after_saved_recording_verification_prevents_queued_use_or_playback(view, action, interrupt):
    view.handlers.show_records((view.result,), view.result['id'])
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.progress.media_action = Mock()
    getattr(view.handlers, action)()
    view.executor.finish()  # Read-only verification finished; its UI callback has not run.
    view.service.get.assert_called_once()
    assert len(queued) == 1
    assert view.values['buttons']['cancel'].enabled
    getattr(view.handlers, interrupt)()
    queued.pop(0)()
    view.progress.media_action.assert_not_called()
    view.values['on_selected'].assert_not_called()
    view.values['player'].play.assert_not_called()
    assert all(call.args != (1,) for call in view.values['dialog'].EndModal.call_args_list)
    assert view.progress.events == ['cancelled']
    assert view.values['buttons']['refresh'].enabled
    assert view.values['saved'].items == ['My recording (2026-11-27T01:00:00)']


@pytest.mark.parametrize('worker_completed', [False, True])
def test_playback_stop_remains_available_during_saved_take_verification(view, worker_completed):
    view.handlers.show_records((view.result,), view.result['id'])
    queued = []
    if worker_completed:
        view.values['wx'].CallAfter = queued.append
    view.progress.media_action = Mock()
    view.progress.tick = Mock()
    view.handlers.preview()
    assert view.values['buttons']['stop_preview'].enabled
    assert not view.values['buttons']['start'].enabled
    assert not view.values['saved'].enabled
    if worker_completed:
        view.executor.finish()
        assert len(queued) == 1
    view.handlers.stop_playback()
    view.values['player'].stop.assert_called_once()
    assert not view.values['cancelled'].is_set() and not view.values['stopped'].is_set()
    if worker_completed:
        queued.pop(0)()
    else:
        view.executor.finish()
    view.progress.media_action.assert_not_called()
    view.values['player'].play.assert_not_called()
    assert view.progress.events == ['cancelled']
    assert view.values['buttons']['refresh'].enabled
    assert view.values['buttons']['stop_preview'].enabled
    assert view.values['saved'].items == ['My recording (2026-11-27T01:00:00)']


def test_playback_stop_during_recording_cannot_cancel_its_microphone_generation(view):
    view.progress.tick = Mock()
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    assert not view.values['buttons']['stop_preview'].enabled
    stopped_before = view.values['player'].stop.call_count
    view.handlers.stop_playback()
    assert view.values['player'].stop.call_count == stopped_before
    assert not view.values['cancelled'].is_set() and not view.values['stopped'].is_set()
    view.executor.finish()
    assert len(view.captures) == 1
    assert view.values['status'].value.startswith('Saved and verified.')


def test_playback_stop_during_record_selection_cannot_discard_the_selected_result(view):
    view.progress.tick = Mock()
    view.handlers.show_records((view.result,), view.result['id'])
    view.handlers.use()
    assert not view.values['buttons']['stop_preview'].enabled
    view.handlers.stop_playback()
    view.values['player'].stop.assert_not_called()
    view.executor.finish()
    view.values['on_selected'].assert_called_once_with(view.result)
    view.values['dialog'].EndModal.assert_called_once_with(1)


@pytest.mark.parametrize('action', ['preview', 'use'])
def test_saved_recording_verification_keeps_ordinary_successful_selection(view, action):
    view.handlers.show_records((view.result,), view.result['id'])
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.progress.media_action = Mock()
    getattr(view.handlers, action)()
    view.executor.finish()
    queued.pop(0)()
    if action == 'preview':
        view.progress.media_action.assert_called_once()
        request = view.progress.media_action.call_args
        assert request.kwargs['alive']()
        request.args[0]()
        view.values['player'].play.assert_called_once_with(view.result['path'])
    else:
        view.values['on_selected'].assert_called_once_with(view.result)
        view.values['dialog'].EndModal.assert_called_once_with(1)
    assert view.progress.events == ['completed']


def test_cancel_after_committed_capture_keeps_verified_recording_visible(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.handlers.start()
    view.executor.finish()  # Capture already published its immutable WAV and receipt.
    view.handlers.cancel_recording()
    for callback in queued:
        callback()
    assert view.values['saved'].items == ['My recording (2026-11-27T01:00:00)']
    assert view.values['status'].value.startswith('Saved and verified.')
    assert view.progress.events[-1] == 'completed'


@pytest.mark.parametrize('interrupt', ['cancel_recording', 'close'])
def test_saved_preview_rechecks_cancellation_after_native_audio_readiness(view, interrupt):
    from carr_library.ui.operation_progress import _MediaRequest

    class Notifications:
        @property
        def quiescent(self):
            # A native status query may dispatch a pending user event before
            # the real media handoff invokes its action.
            getattr(view.handlers, interrupt)()
            return True

    presenter = SimpleNamespace(closed=False, library=view.values['library'],
        scope_current=True, clock=time.monotonic, _requests=set(), _holds=set(),
        _recording_holds=set(), _environment=lambda: None,
        notifications=Notifications(), wx=view.values['wx'])
    view.progress.media_action = lambda action, **kwargs: _MediaRequest(
        presenter, action, timeout=5, **kwargs)
    view.handlers.show_records((view.result,), view.result['id'])
    view.handlers.preview()
    view.executor.finish()
    view.values['player'].play.assert_not_called()
    assert not presenter._requests and not presenter._holds
    assert view.values['saved'].items == ['My recording (2026-11-27T01:00:00)']


class PendingOwner:
    def __init__(self):
        self.quiescent_event = threading.Event()
        self.callbacks = []
        self.retries = 0
    @property
    def quiescent(self):
        return self.quiescent_event.is_set()
    def add_quiescent_callback(self, callback):
        if self.quiescent:
            callback()
        else:
            self.callbacks.append(callback)
    def close(self):
        self.retries += 1
        return self.quiescent
    def confirm(self):
        self.quiescent_event.set()
        callbacks, self.callbacks = self.callbacks, []
        for callback in callbacks:
            callback()


def test_detached_waiting_prepare_never_touches_destroyed_controls_or_opens_capture(view):
    discovered(view)
    view.handlers.start()
    view.handlers.detach()
    for value in view.values.values():
        if isinstance(value, Control):
            value.Enable = value.SetValue = lambda *a: pytest.fail('Detached native control accessed')
    view.handlers.release_when_stopped()
    for callback in tuple(view.deferred):
        callback()
    assert view.captures == [] and view.executor.pending == []
    assert view.progress.holds[0].closed and view.parent.holds[0].closed


def test_pending_native_cleanup_retains_holds_after_future_and_modal_completion(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    owner = PendingOwner()
    def pending(*args, **kwargs):
        raise AudioCleanupPending('Native cleanup is not confirmed', cleanup_owner=owner)
    view.service.capture = pending
    view.handlers.start()
    view.executor.finish()
    assert not view.progress.holds[0].closed and not view.parent.holds[0].closed
    assert 'not confirmed silence' in view.values['status'].value
    assert not view.values['buttons']['start'].enabled
    view.handlers.detach()
    view.handlers.release_when_stopped()
    for value in view.values.values():
        if isinstance(value, Control):
            value.Enable = value.SetValue = lambda *a: pytest.fail('Detached native control accessed')
    for callback in tuple(view.deferred):
        callback()
    assert not view.progress.holds[0].closed
    owner.confirm()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed


def test_cleanup_retry_start_failure_keeps_existing_owner_and_quiet_holds(view, monkeypatch):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    owner = PendingOwner()
    def pending(*args, **kwargs):
        raise AudioCleanupPending('Native cleanup is not confirmed', cleanup_owner=owner)
    view.service.capture = pending
    view.handlers.start()
    view.executor.finish()
    def no_thread(self):
        raise RuntimeError('Synthetic retry thread unavailable')
    monkeypatch.setattr(threading.Thread, 'start', no_thread)
    view.handlers.stop_recording()
    assert 'remain retained' in view.values['status'].value
    assert not view.progress.holds[0].closed and not view.parent.holds[0].closed
    owner.confirm()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed



def test_library_switch_cancels_capture_and_ignores_saved_result_on_new_root(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.values['frame'].library = SimpleNamespace(root=Path('/different-library'))
    view.executor.finish()
    assert view.values['cancelled'].is_set()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert view.values['saved'].items == []
    view.values['dialog'].EndModal.assert_called_once_with(2)


def test_cancelled_pending_playback_cannot_open_during_recording(view):
    request = Mock()
    # The extracted production closure owns the same explicit request slot.
    view.values['content_request'] = request
    values = dict(view.values)
    values['content_request'] = request
    bound = handlers(values)
    bound.refresh()
    request.close.assert_called_once()


def pending_preview(view):
    second = {**view.result, 'id': 'second', 'title': 'Second recording',
              'path': '/private/second.wav'}
    rows = (view.result, second)
    view.handlers.show_records(rows, view.result['id'])
    view.service.get = Mock(side_effect=lambda identity, **options:
                            next(row for row in rows if row['id'] == identity))
    requests = []

    def media_action(action, *, alive, failed):
        request = SimpleNamespace(action=action, alive=alive, failed=failed, close=Mock())
        requests.append(request)
        return request

    view.progress.media_action = media_action
    view.handlers.preview()
    view.executor.finish()
    assert len(requests) == 1
    view.values['player'].play.assert_not_called()
    return rows, requests[0]


def test_unchanged_verified_selection_starts_only_after_media_handoff(view):
    _, request = pending_preview(view)
    assert request.alive()
    request.action()
    view.service.get.assert_called_once()
    assert view.service.get.call_args.args == ('retained',)
    view.values['player'].play.assert_called_once_with('/private/retained.wav')


@pytest.mark.parametrize('selection', [1, -1])
def test_changed_or_cleared_recording_choice_retires_queued_preview(view, selection):
    _, request = pending_preview(view)
    view.values['saved'].SetSelection(selection)
    view.handlers.display_record(object())
    assert not request.alive()
    request.close.assert_called_once()
    # Native quiet-state access may re-enter after the original alive check.
    request.action()
    view.values['player'].play.assert_not_called()
    view.values['player'].stop.assert_not_called()


def test_returning_to_the_same_recording_does_not_revive_queued_preview(view):
    _, request = pending_preview(view)
    for selected in (1, 0):
        view.values['saved'].SetSelection(selected)
        view.handlers.display_record(object())
    assert not request.alive()
    request.action()
    request.close.assert_called_once()
    view.values['player'].play.assert_not_called()


def test_replacing_saved_inventory_retires_preview_even_with_same_id_and_index(view):
    rows, request = pending_preview(view)
    replacement = ({**rows[0]}, rows[1])
    view.handlers.show_records(replacement, rows[0]['id'])
    assert view.values['saved'].GetSelection() == 0
    assert not request.alive()
    request.action()
    request.close.assert_called_once()
    view.values['player'].play.assert_not_called()


def test_use_selected_recording_retires_pending_preview_before_verification(view):
    _, request = pending_preview(view)
    view.handlers.use()
    assert not request.alive()
    request.action()
    request.close.assert_called_once()
    view.values['player'].play.assert_not_called()
    view.executor.finish()
    view.values['dialog'].EndModal.assert_called_once_with(1)


def test_preview_verifies_original_record_id_if_inventory_changes_before_worker(view):
    rows, request = pending_preview(view)
    view.handlers.preview()
    view.handlers.show_records((rows[1], rows[0]), rows[1]['id'])
    view.executor.finish()
    assert [call.args[0] for call in view.service.get.call_args_list] == ['retained', 'retained']
    request.action()
    view.values['player'].play.assert_not_called()


def test_handoff_action_rechecks_selection_even_without_a_choice_event(view):
    _, request = pending_preview(view)
    assert request.alive()
    view.values['saved'].SetSelection(1)
    request.action()
    view.values['player'].play.assert_not_called()


def test_native_selection_read_cannot_revive_a_request_closed_during_that_read(view):
    _, request = pending_preview(view)
    original = view.values['saved'].GetSelection

    def close_during_read():
        value = original()
        view.handlers.close()
        return value

    view.values['saved'].GetSelection = close_during_read
    assert not request.alive()
    request.action()
    view.values['player'].play.assert_not_called()



@pytest.mark.parametrize('selection', [1, -1])
def test_use_rejects_changed_native_choice_after_verification_without_event(view, selection):
    second = {**view.result, 'id': 'second', 'title': 'Second recording'}
    view.handlers.show_records((view.result, second), view.result['id'])
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.handlers.use()
    view.executor.finish()
    view.values['saved'].SetSelection(selection)
    queued.pop(0)()
    view.service.get.assert_called_once()
    assert view.service.get.call_args.args == ('retained',)
    view.values['on_selected'].assert_not_called()
    view.values['dialog'].EndModal.assert_not_called()
    assert view.progress.events == ['cancelled']
    assert view.values['buttons']['refresh'].enabled


def test_use_rejects_close_reentered_during_final_native_selection_read(view):
    view.handlers.show_records((view.result,), view.result['id'])
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.handlers.use()
    view.executor.finish()
    saved = view.values['saved']
    original = saved.GetSelection

    def close_once():
        saved.GetSelection = original
        selection = original()
        view.handlers.close()
        return selection

    saved.GetSelection = close_once
    queued.pop(0)()
    view.values['on_selected'].assert_not_called()
    assert all(call.args != (1,) for call in view.values['dialog'].EndModal.call_args_list)
    assert view.progress.events == ['cancelled']


def test_native_installer_uses_shared_semantic_registry_and_is_idempotent(monkeypatch):
    import sys
    from carr_library.ui.recording_dialog import install_recording_actions
    from carr_library.ui import keyboard_settings
    from carr_library.ui.command_registry import CommandSpec
    menu = SimpleNamespace(Append=Mock(return_value=object()))
    bar = SimpleNamespace(GetMenuCount=lambda: 1, GetMenuLabel=lambda index: 'A&udio',
                          GetMenu=lambda index: menu)
    frame = SimpleNamespace(menu_bar=bar, Bind=Mock())
    registered = []
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    monkeypatch.setattr(keyboard_settings, 'register_menu_command',
                        lambda owner, spec, item: registered.append((owner, spec, item)))
    first = install_recording_actions(frame)
    assert install_recording_actions(frame) is first
    assert menu.Append.call_count == 1 and frame.Bind.call_count == 1
    assert len(registered) == 1 and isinstance(registered[0][1], CommandSpec)
    assert registered[0][1].command_id == 'audio.recording'
    assert registered[0][1].default_shortcut == ''



def test_detached_quiet_wait_releases_new_hold_without_reusing_old_completed_future(view):
    discovered(view)  # Leave the completed discovery future in the old slot.
    view.handlers.start()
    assert view.executor.pending == [] and not view.progress.holds[0].closed
    view.handlers.detach()
    view.handlers.release_when_stopped()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert view.captures == []


def test_monitoring_requires_checkbox_and_explicit_fresh_output_without_automatic_selection(view):
    discovered(view)
    view.handlers.refresh_outputs()
    assert view.service.monitoring_outputs.call_count == 0
    view.executor.finish()
    assert view.values['monitor_output'].items == ['Explicit headphones (1)']
    assert view.values['monitor_output'].selection == -1
    assert view.values['monitor_enabled'].value is False
    assert not view.values['monitor_output'].enabled
    view.values['monitor_enabled'].SetValue(True)
    view.handlers.controls()
    assert view.values['monitor_output'].enabled and not view.values['buttons']['start'].enabled
    view.handlers.start()
    assert view.captures == [] and view.progress.holds == []
    view.values['monitor_output'].SetSelection(0)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    assert not view.values['monitor_enabled'].enabled and not view.values['monitor_output'].enabled
    assert not view.values['buttons']['refresh_outputs'].enabled
    view.executor.finish()
    assert view.captures[0][1]['monitor_output'].interface == 'test-output-interface'


def test_default_capture_passes_pause_controls_but_no_output_authority(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.executor.finish()
    options = view.captures[0][1]
    assert options['monitor_output'] is None
    assert callable(options['pause_requested']) and callable(options['state_changed'])
    assert not options['pause_requested']()


def test_pause_request_is_not_acknowledged_until_actual_worker_notice(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    assert view.values['buttons']['pause'].enabled
    view.handlers.pause_recording()
    assert view.values['paused'].is_set()
    assert not view.values['buttons']['resume'].enabled
    assert 'Pause requested' in view.values['status'].value
    # Refresh incremented generation once and Start incremented it once.
    view.handlers.capture_notice(RecordingState('paused', 2400, 24000, 1), 2)
    assert view.values['buttons']['resume'].enabled
    assert 'are closed' in view.values['status'].value
    assert not view.progress.holds[0].closed
    view.handlers.resume_recording()
    assert not view.values['paused'].is_set()
    assert view.values['buttons']['pause'].enabled
    assert 'same runtime' in view.values['status'].value
    view.executor.finish()


def test_stop_while_paused_disables_resume_and_keeps_hold_until_worker_completion(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.handlers.pause_recording()
    view.handlers.capture_notice(RecordingState('paused', 2400, 24000, 1), 2)
    view.handlers.stop_recording()
    view.handlers.resume_recording()
    assert view.values['stopped'].is_set() and not view.values['buttons']['resume'].enabled
    assert not view.progress.holds[0].closed
    view.executor.finish()
    assert view.progress.holds[0].closed


@pytest.mark.parametrize('invalid', ['generation', 'library', 'detached'])
def test_stale_recording_phase_does_not_touch_native_controls_or_clear_retained_holds(view, invalid):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    expected = 1 if invalid == 'generation' else 2
    if invalid == 'library':
        view.values['frame'].library = object()
    elif invalid == 'detached':
        view.handlers.detach()
    old_status = view.values['status'].value
    view.handlers.capture_notice(RecordingState('paused', 2400, 24000, 1), expected)
    assert view.values['status'].value == old_status
    assert not view.values['buttons']['resume'].enabled
    assert not view.progress.holds[0].closed
    view.values['cancelled'].set()
    view.handlers.release_when_stopped()
    view.executor.finish()
    assert view.progress.holds[0].closed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_recording_language_preserves_explicit_device_and_saved_title(view, language):
    view.values['frame'].ui_language = language
    view.handlers = handlers(view.values)
    tr = dialog_translator(view.values['frame'], RECORDING_UK)
    view.handlers.start()
    assert view.values['status'].value == tr('Select a microphone before Start.')
    discovered(view)
    assert view.values['microphone'].items == ['Explicit microphone (selected)']
    assert view.values['status'].value == tr('Choose a microphone explicitly, then Start. Device discovery did not record audio.')
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.executor.finish()
    assert view.values['status'].value == tr('Saved and verified. The recording is retained as a new Studio input.')
    assert view.captures[0][1]['title'] == 'My recording'
    assert '/private/retained.wav' in view.values['details'].value
    assert view.values['saved'].items == ['My recording (2026-11-27T01:00:00)']


@pytest.mark.parametrize('language, guidance', [
    ('en', 'Windows could not open the selected microphone.'),
    ('uk', 'Не вдалося відкрити вибраний мікрофон у Windows.'),
])
def test_microphone_open_failure_gives_recovery_steps_and_keeps_raw_diagnostic(view, language, guidance):
    view.values['frame'].ui_language = language
    view.handlers = handlers(view.values)
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.progress.fail = Mock()
    detail = 'Undefined external error. {device}'
    def describe(code, target, count):
        assert code == 1
        target.value = detail
        return 0
    api = SimpleNamespace(waveInOpen=Mock(return_value=1), waveInGetErrorTextW=describe)
    def unavailable(device_id, **kwargs):
        assert device_id == 'selected-device'
        windows_recording._Input(api).open(0, 'selected-interface', 24000, 1)
    view.service.capture = unavailable
    view.handlers.start()
    view.executor.finish()
    api.waveInOpen.assert_called_once()
    view.progress.fail.assert_called_once()
    notice = view.progress.fail.call_args.args[0]
    assert notice.startswith(guidance)
    assert ('Refresh microphones' if language == 'en' else 'Оновити список мікрофонів') in notice
    assert detail not in notice
    assert view.values['status'].value == notice + ' Opening the selected Windows microphone failed (1): ' + detail
    assert not view.values['busy'] and not view.values['holds']
    assert all(hold.closed for owner in (view.progress, view.parent) for hold in owner.holds)
    assert not view.values['saved'].items and view.values['buttons']['start'].enabled


@pytest.mark.parametrize('language, connection, access', [
    ('en', 'microphone is connected', 'desktop apps'),
    ('uk', 'мікрофон підключено', 'класичних програм'),
])
def test_open_error_has_line_navigable_recovery_and_preserves_selected_take(view, language, connection, access):
    view.values['frame'].ui_language = language
    view.handlers = handlers(view.values)
    view.handlers.show_records((view.result,), view.result['id'])
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.progress.fail = Mock()
    raw = 'Opening the selected Windows microphone failed (1): Undefined external error.'
    view.service.capture = Mock(side_effect=windows_recording.MicrophoneOpenError(raw))
    view.handlers.start()
    view.executor.finish()
    view.progress.fail.assert_called_once()
    notice = view.progress.fail.call_args.args[0]
    lines = notice.splitlines()
    assert len(lines) >= 3 and connection in lines[0] and access in lines[1]
    assert ('Refresh microphones' if language == 'en' else 'Оновити список мікрофонів') in lines[2]
    assert raw not in notice and view.values['status'].GetValue().endswith(raw)
    assert view.values['saved'].GetSelection() == 0 and len(view.values['saved'].items) == 1
    assert view.values['microphone'].GetSelection() == 0 and view.service.devices.call_count == 1
    assert view.values['buttons']['refresh'].enabled and view.values['buttons']['start'].enabled
    assert view.service.capture.call_count == 1 and not view.executor.pending
    view.values['dialog'].EndModal.assert_not_called()
    view.values['player'].play.assert_not_called()


@pytest.mark.parametrize('language, start, access, refresh', [
    ('en', 'before recording started', 'desktop apps', 'Refresh microphones'),
    ('uk', 'до початку запису', 'класичні програми', 'Оновити список мікрофонів'),
])
def test_directshow_first_open_recovery_is_navigable_without_automatic_retry(
        view, language, start, access, refresh):
    view.values['frame'].ui_language = language
    view.handlers = handlers(view.values)
    view.handlers.show_records((view.result,), view.result['id'])
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.progress.fail = Mock()
    view.service.capture = Mock(side_effect=DirectShowStartError(4294967274))
    view.handlers.start()
    view.executor.finish()
    view.progress.fail.assert_called_once()
    notice = view.progress.fail.call_args.args[0]
    lines = view.values['status'].GetValue().splitlines()
    assert len(lines) == 4 and lines[:3] == notice.splitlines()
    assert start in lines[0] and access in lines[1] and refresh in lines[2]
    assert lines[3] == 'Local audio worker failed (exit 4294967274).'
    assert '4294967274' not in notice and 'selected-device' not in notice
    assert view.values['saved'].GetSelection() == 0 and len(view.values['saved'].items) == 1
    assert view.values['microphone'].GetSelection() == 0 and view.service.devices.call_count == 1
    assert view.values['buttons']['refresh'].enabled and view.values['buttons']['start'].enabled
    assert not view.values['busy'] and not view.values['holds']
    assert all(hold.closed for owner in (view.progress, view.parent) for hold in owner.holds)
    assert view.service.capture.call_count == 1 and not view.executor.pending
    view.values['dialog'].EndModal.assert_not_called()
    view.values['player'].play.assert_not_called()


def test_directshow_late_worker_error_with_same_code_keeps_ordinary_status(view):
    from carr_library.audio.capture_process import AudioWorkerExit

    view.values['frame'].ui_language = 'uk'
    view.handlers = handlers(view.values)
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.progress.fail = Mock()
    view.service.capture = Mock(side_effect=AudioWorkerExit(4294967274))
    view.handlers.start()
    view.executor.finish()
    assert view.progress.fail.call_args.args[0] == 'Помилка операції запису'
    assert view.values['status'].GetValue() == 'Local audio worker failed (exit 4294967274).'


def test_monitor_inventory_failure_does_not_offer_microphone_access_steps(view):
    view.service.monitoring_outputs.side_effect = AudioUnavailable('Monitoring output unavailable.')
    view.handlers.refresh_outputs()
    view.executor.finish()
    assert view.values['status'].GetValue() == 'Monitoring output unavailable.'
    assert view.progress.events[-1] == 'failed' and not view.captures


def test_unrelated_failure_with_same_external_text_is_not_a_microphone_open_error(view):
    view.values['frame'].ui_language = 'uk'
    view.handlers = handlers(view.values)
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.progress.fail = Mock()
    message = 'Opening the selected Windows microphone failed (1): external text'
    view.service.capture = Mock(side_effect=AudioUnavailable(message))
    view.handlers.start()
    view.executor.finish()
    assert view.values['status'].value == message
    assert view.progress.fail.call_args.args[0] == 'Помилка операції запису'


def test_recording_translation_catalog_and_format_fields():
    from string import Formatter
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/recording_dialog.py'
    module = ast.parse(source.read_text(encoding='utf-8'))
    keys = {node.args[0].value for node in ast.walk(module)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == 'tr' and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)}
    assert keys <= RECORDING_UK.keys()
    assert {'Local microphone recording', 'Recording operation progress', 'Start recording',
            'Pause recording', 'Resume recording', 'Stop and save recording',
            'Cancel unfinished recording', 'Close'} <= keys
    for key, translation in RECORDING_UK.items():
        assert key != translation
        fields = lambda text: sorted((name, spec, conv or '') for _, name, spec, conv in
                                     Formatter().parse(text) if name is not None)
        assert fields(key) == fields(translation)
    key = 'Windows executable (*.exe)|*.exe|All files|*'
    assert RECORDING_UK[key].split('|')[1::2] == key.split('|')[1::2]


@pytest.fixture
def recording_action(monkeypatch):
    import sys
    from carr_library.ui import recording_dialog

    library = SimpleNamespace(root=Path('/synthetic-library'))
    frame = SimpleNamespace(library=library, _closing=False, busy=False,
                            working=False, ui_language='en',
                            cancel_event=threading.Event(), report=Mock(), run_job=Mock())
    selected = {'id': 'retained', 'title': 'Original take'}
    picker = Mock(return_value=selected)
    prompt = Mock()
    prompt.ShowModal.return_value = 1
    prompt.GetValue.return_value = 'Editable copy'
    constructor = Mock(return_value=prompt)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_OK=1, TextEntryDialog=constructor))
    monkeypatch.setattr(recording_dialog, 'show_recording', picker)
    create = Mock(return_value='controller')
    monkeypatch.setattr(recording_dialog, 'create_recording_project', create)
    actions = recording_dialog.RecordingActions(frame)
    return SimpleNamespace(actions=actions, frame=frame, library=library,
                           selected=selected, picker=picker, prompt=prompt,
                           constructor=constructor, create=create)


@pytest.mark.parametrize('point', ['selection', 'construct', 'show', 'read', 'destroy'])
def test_recording_project_modal_reentry_is_not_second_authority(recording_action, point):
    v = recording_action
    reentered = False

    def reenter(result):
        def event(*args, **kwargs):
            nonlocal reentered
            if not reentered:
                reentered = True
                v.actions.open()
            return result
        return event

    control, result = {
        'selection': (v.picker, v.selected),
        'construct': (v.constructor, v.prompt),
        'show': (v.prompt.ShowModal, 1),
        'read': (v.prompt.GetValue, 'Editable copy'),
        'destroy': (v.prompt.Destroy, None),
    }[point]
    control.side_effect = reenter(result)
    v.actions.open()
    assert reentered
    v.picker.assert_called_once_with(v.frame)
    v.constructor.assert_called_once()
    v.prompt.Destroy.assert_called_once()
    v.frame.run_job.assert_called_once()
    assert v.frame.run_job.call_args.args[1]() == 'controller'
    assert v.create.call_args.args == (v.library.root, 'retained')
    assert v.create.call_args.kwargs['title'] == 'Editable copy'


@pytest.mark.parametrize('point', ['selection', 'construct', 'show', 'read', 'destroy'])
@pytest.mark.parametrize('invalidation', ['library', 'closing', 'working', 'busy'])
def test_recording_project_modal_rejects_retired_desktop(recording_action, point, invalidation):
    v = recording_action

    def invalidate(result):
        def event(*args, **kwargs):
            if invalidation == 'library':
                v.frame.library = SimpleNamespace(root=Path('/different-library'))
            else:
                setattr(v.frame, '_closing' if invalidation == 'closing' else invalidation, True)
            return result
        return event

    control, result = {
        'selection': (v.picker, v.selected),
        'construct': (v.constructor, v.prompt),
        'show': (v.prompt.ShowModal, 1),
        'read': (v.prompt.GetValue, 'Editable copy'),
        'destroy': (v.prompt.Destroy, None),
    }[point]
    control.side_effect = invalidate(result)
    v.actions.open()
    v.frame.run_job.assert_not_called()
    v.create.assert_not_called()
    if point == 'selection':
        v.constructor.assert_not_called()
    else:
        v.prompt.Destroy.assert_called_once()


def test_recording_project_modal_cancel_releases_owner_for_next_selection(recording_action):
    v = recording_action
    v.prompt.ShowModal.return_value = 0
    v.actions.open()
    v.frame.run_job.assert_not_called()
    v.prompt.Destroy.assert_called_once()
    v.prompt.ShowModal.return_value = 1
    v.actions.open()
    v.frame.run_job.assert_called_once()
    assert v.picker.call_count == 2 and v.prompt.Destroy.call_count == 2


def test_recording_project_modal_error_releases_owner_for_next_selection(recording_action):
    v = recording_action
    v.prompt.ShowModal.side_effect = RuntimeError('Native modal failed')
    v.actions.open()
    v.frame.run_job.assert_not_called()
    v.frame.report.assert_called_once()
    v.prompt.Destroy.assert_called_once()
    v.prompt.ShowModal.side_effect = None
    v.actions.open()
    v.frame.run_job.assert_called_once()
    assert v.picker.call_count == 2 and v.prompt.Destroy.call_count == 2


def runtime_chooser(view, hook=lambda point: None):
    wx = view.values['wx']
    wx.FD_OPEN, wx.FD_FILE_MUST_EXIST = 1, 2
    chooser = Mock()
    new_service = Mock()
    new_service.devices.return_value = (SimpleNamespace(id='replacement', name='Replacement microphone'),)

    def invoke(point, value=None):
        hook(point)
        return value

    wx.FileDialog = Mock(side_effect=lambda *a, **k: invoke('construct', chooser))
    chooser.ShowModal.side_effect = lambda: invoke('show', wx.ID_OK)
    chooser.GetPath.side_effect = lambda: invoke('read', '/local/ffmpeg.exe')
    chooser.Destroy.side_effect = lambda: invoke('destroy')
    view.values['runtime_factory'].side_effect = lambda *a, **k: invoke('factory', new_service)
    new_service._runtime.side_effect = lambda: invoke('validate')
    return chooser, new_service


@pytest.mark.parametrize('point', ['construct', 'show', 'read', 'factory', 'validate', 'destroy'])
def test_recording_runtime_modal_reentry_is_not_second_authority(view, point):
    discovered(view)
    chooser, replacement = runtime_chooser(view, lambda stage: view.handlers.choose_runtime() if stage == point else None)
    view.handlers.choose_runtime()
    view.values['wx'].FileDialog.assert_called_once()
    chooser.Destroy.assert_called_once()
    view.values['runtime_factory'].assert_called_once_with(view.values['library'].root, ffmpeg='/local/ffmpeg.exe')
    replacement._runtime.assert_called_once()
    assert view.values['microphone'].GetSelection() == -1
    view.handlers.refresh()
    view.executor.finish()
    replacement.devices.assert_called_once()
    assert view.values['microphone'].items == ['Replacement microphone (replacem)']


@pytest.mark.parametrize('point', ['construct', 'show', 'read', 'factory', 'validate', 'destroy'])
@pytest.mark.parametrize('invalidation', ['library', 'close', 'refresh', 'start'])
def test_recording_runtime_modal_rejects_retired_authority(view, point, invalidation):
    discovered(view)
    def invalidate(stage):
        if stage != point:
            return
        if invalidation == 'library':
            view.values['frame'].library = SimpleNamespace(root=Path('/other-library'))
        elif invalidation == 'close':
            view.handlers.close()
        elif invalidation == 'refresh':
            view.handlers.refresh()
            view.executor.finish()
        else:
            view.progress.ready = view.parent.ready = True
            view.handlers.start()

    chooser, replacement = runtime_chooser(view, invalidate)
    view.handlers.choose_runtime()
    chooser.Destroy.assert_called_once()
    if invalidation == 'start':
        view.executor.finish()
        assert len(view.captures) == 1
        assert view.values['status'].value.startswith('Saved and verified.')
    elif invalidation == 'refresh':
        assert view.values['microphone'].items == ['Explicit microphone (selected)']
        assert view.values['microphone'].GetSelection() == -1
    else:
        assert view.values['microphone'].GetSelection() == 0
    assert not view.values['status'].value.startswith('Local FFmpeg selected.')
    replacement.devices.assert_not_called()
    if invalidation == 'close':
        view.values['dialog'].EndModal.assert_called_once_with(view.values['wx'].ID_CANCEL)


def test_recording_runtime_modal_cancel_releases_owner(view):
    discovered(view)
    chooser, replacement = runtime_chooser(view)
    chooser.ShowModal.side_effect = None
    chooser.ShowModal.return_value = view.values['wx'].ID_CANCEL
    view.handlers.choose_runtime()
    view.values['runtime_factory'].assert_not_called()
    assert view.values['microphone'].GetSelection() == 0
    chooser.ShowModal.return_value = view.values['wx'].ID_OK
    view.handlers.choose_runtime()
    replacement._runtime.assert_called_once()
    assert view.values['microphone'].GetSelection() == -1


def test_recording_runtime_modal_validation_error_preserves_old_service(view):
    discovered(view)
    chooser, replacement = runtime_chooser(view)
    replacement._runtime.side_effect = ValueError('Invalid local FFmpeg')
    view.handlers.choose_runtime()
    chooser.Destroy.assert_called_once()
    assert view.values['microphone'].GetSelection() == 0
    assert view.values['status'].value == 'Invalid local FFmpeg'
    view.handlers.refresh()
    view.executor.finish()
    assert view.service.devices.call_count == 2
    replacement.devices.assert_not_called()
    replacement._runtime.side_effect = None
    view.handlers.choose_runtime()
    assert view.values['status'].value.startswith('Local FFmpeg selected.')


START_ADMISSION_POINTS = ('microphone', 'minutes', 'rate', 'channels', 'title', 'monitor',
                          'output', 'final_monitor', 'final_output', 'final_microphone')


def prepare_start_admission(view):
    discovered(view)
    view.handlers.refresh_outputs()
    view.executor.finish()
    view.values['monitor_enabled'].SetValue(True)
    view.values['monitor_output'].SetSelection(0)
    view.progress.ready = view.parent.ready = True


def hook_start_admission(view, point, action):
    control, name, target = {
        'microphone': ('microphone', 'GetSelection', 1),
        'minutes': ('minutes', 'GetValue', 1),
        'rate': ('sample_rate', 'GetStringSelection', 1),
        'channels': ('channels', 'GetSelection', 1),
        'title': ('title', 'GetValue', 1),
        'monitor': ('monitor_enabled', 'GetValue', 1),
        'output': ('monitor_output', 'GetSelection', 1),
        'final_monitor': ('monitor_enabled', 'GetValue', 2),
        'final_output': ('monitor_output', 'GetSelection', 2),
        'final_microphone': ('microphone', 'GetSelection', 2),
    }[point]
    obj = view.values[control]
    original = getattr(obj, name)
    hits = []
    calls = 0

    def getter():
        nonlocal calls
        calls += 1
        if calls == target:
            hits.append(point)
            action()
        return original()

    setattr(obj, name, getter)
    return hits


@pytest.mark.parametrize('point', START_ADMISSION_POINTS)
def test_recording_start_admission_reentry_is_not_second_capture(view, point):
    prepare_start_admission(view)
    hits = hook_start_admission(view, point, view.handlers.start)
    view.handlers.start()
    assert hits == [point]
    assert len(view.progress.holds) == len(view.parent.holds) == 1
    assert len(view.executor.pending) == 1
    view.executor.finish()
    assert len(view.captures) == 1 and view.captures[0][0] == 'selected-device'
    assert view.captures[0][1]['monitor_output'].name == 'Explicit headphones'
    assert view.progress.holds[0].closed and view.parent.holds[0].closed


@pytest.mark.parametrize('point', START_ADMISSION_POINTS)
@pytest.mark.parametrize('invalidation', ['library', 'close', 'refresh', 'stop', 'cancel', 'busy', 'working'])
def test_recording_start_admission_refuses_retired_authority(view, point, invalidation):
    prepare_start_admission(view)

    def invalidate():
        if invalidation == 'library':
            view.values['frame'].library = SimpleNamespace(root=Path('/other-library'))
        elif invalidation == 'close':
            view.handlers.close()
        elif invalidation == 'refresh':
            view.handlers.refresh()
            view.executor.finish()
        elif invalidation == 'stop':
            view.handlers.stop_recording()
        elif invalidation == 'cancel':
            view.handlers.cancel_recording()
        else:
            setattr(view.values['frame'], invalidation, True)

    hits = hook_start_admission(view, point, invalidate)
    view.handlers.start()
    assert hits == [point]
    assert view.captures == [] and view.executor.pending == []
    assert view.progress.holds == view.parent.holds == []
    if invalidation == 'close':
        view.values['dialog'].EndModal.assert_called_once_with(view.values['wx'].ID_CANCEL)


@pytest.mark.parametrize('point,control,value', [
    ('final_microphone', 'microphone', -1),
    ('final_output', 'monitor_output', -1),
    ('final_monitor', 'monitor_enabled', False),
])
def test_recording_start_admission_refuses_changed_native_choice(view, point, control, value):
    prepare_start_admission(view)
    obj = view.values[control]
    action = (lambda: obj.SetValue(value)) if control == 'monitor_enabled' else (lambda: obj.SetSelection(value))
    hits = hook_start_admission(view, point, action)
    view.handlers.start()
    assert hits == [point]
    assert view.captures == [] and view.executor.pending == []
    assert view.progress.holds == view.parent.holds == []


def test_recording_start_admission_respects_native_selection_event(view):
    prepare_start_admission(view)
    hits = hook_start_admission(view, 'title', view.handlers.capture_selection_changed)
    view.handlers.start()
    assert hits == ['title']
    assert view.captures == [] and view.executor.pending == []
    assert view.progress.holds == view.parent.holds == []
    view.handlers.start()
    view.executor.finish()
    assert len(view.captures) == 1


def test_recording_start_after_idle_close_cannot_open_microphone(view):
    prepare_start_admission(view)
    view.handlers.close()
    view.handlers.start()
    assert view.captures == [] and view.executor.pending == []
    assert view.progress.holds == view.parent.holds == []
    view.values['dialog'].EndModal.assert_called_once_with(view.values['wx'].ID_CANCEL)


@pytest.mark.parametrize('stage', ['initial', 'deferred'])
@pytest.mark.parametrize('invalidation', ['stop', 'cancel', 'close', 'library', 'detach', 'busy', 'working', 'selection'])
def test_recording_quiet_read_refuses_retired_authority(view, stage, invalidation):
    discovered(view)
    view.parent.ready = True
    if stage == 'deferred':
        view.handlers.start()
        callback = view.deferred.pop(0)
    else:
        callback = view.handlers.start
    hits = []

    class ReenteredReady:
        def __bool__(self):
            hits.append(invalidation)
            if invalidation == 'stop':
                view.handlers.stop_recording()
            elif invalidation == 'cancel':
                view.handlers.cancel_recording()
            elif invalidation == 'close':
                view.handlers.close()
            elif invalidation == 'library':
                view.values['frame'].library = SimpleNamespace(root=Path('/other-library'))
            elif invalidation == 'detach':
                view.handlers.detach()
            elif invalidation == 'selection':
                view.handlers.display_record(object())
            else:
                setattr(view.values['frame'], invalidation, True)
            return True

    view.progress.ready = ReenteredReady()
    callback()
    assert hits == [invalidation]
    assert view.executor.pending == [] and view.captures == []
    assert len(view.progress.holds) == len(view.parent.holds) == 1
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    if invalidation in ('close', 'library'):
        view.values['dialog'].EndModal.assert_called_once_with(view.values['wx'].ID_CANCEL)
    elif invalidation == 'detach':
        view.values['dialog'].EndModal.assert_not_called()
    else:
        assert view.values['buttons']['refresh'].enabled


@pytest.mark.parametrize('stage', ['initial', 'deferred'])
def test_recording_quiet_read_failure_releases_holds_and_allows_retry(view, stage):
    discovered(view)
    view.parent.ready = True
    if stage == 'deferred':
        view.handlers.start()
        callback = view.deferred.pop(0)
    else:
        callback = view.handlers.start

    class FailedReady:
        def __bool__(self):
            raise RuntimeError('Native quiet readiness failed')

    view.progress.ready = FailedReady()
    callback()
    assert view.executor.pending == [] and view.captures == []
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert view.values['buttons']['refresh'].enabled
    assert 'Native quiet readiness failed' in view.values['status'].value
    view.progress.ready = True
    view.handlers.start()
    assert len(view.executor.pending) == 1
    if stage == 'deferred':
        # A stale timer may be delivered twice; it cannot touch the new hold.
        callback()
    assert not view.progress.holds[1].closed and not view.parent.holds[1].closed
    view.executor.finish()
    assert len(view.captures) == 1
    assert all(hold.closed for hold in (*view.progress.holds, *view.parent.holds))


def test_recording_deferred_quiet_dispatch_failure_settles_without_capture(view):
    discovered(view)
    view.handlers.start()
    view.progress.ready = view.parent.ready = True
    view.executor.submit = Mock(side_effect=RuntimeError('Recording executor unavailable'))
    view.deferred.pop(0)()
    assert view.captures == [] and view.executor.pending == []
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert view.values['buttons']['refresh'].enabled
    assert 'Recording executor unavailable' in view.values['status'].value


@pytest.mark.parametrize('stage', ['controls', 'progress', 'status'])
@pytest.mark.parametrize('invalidation', ['stop', 'cancel', 'close', 'library', 'detach', 'busy', 'working', 'selection'])
def test_recording_dispatch_refuses_retired_authority(view, stage, invalidation):
    discovered(view)
    assert view.progress.events == ['completed']  # Device discovery is a distinct completed operation.
    view.handlers.start()
    view.progress.ready = view.parent.ready = True
    hits = []

    def retire():
        if hits:
            return
        hits.append(invalidation)
        if invalidation == 'stop':
            view.handlers.stop_recording()
        elif invalidation == 'cancel':
            view.handlers.cancel_recording()
        elif invalidation == 'close':
            view.handlers.close()
        elif invalidation == 'library':
            view.values['frame'].library = SimpleNamespace(root=Path('/other-library'))
        elif invalidation == 'detach':
            view.handlers.detach()
        elif invalidation == 'selection':
            view.handlers.display_record(object())
        else:
            setattr(view.values['frame'], invalidation, True)

    if stage == 'controls':
        control = view.values['microphone']
        original = control.Enable
        def enable(value):
            original(value)
            retire()
        control.Enable = enable
    elif stage == 'progress':
        original = view.progress.start
        def start(*args, **kwargs):
            value = original(*args, **kwargs)
            retire()
            return value
        view.progress.start = start
    else:
        control = view.values['status']
        original = control.SetValue
        def set_value(value):
            original(value)
            retire()
        control.SetValue = set_value
    view.deferred.pop(0)()
    assert hits == [invalidation]
    assert view.executor.pending == [] and view.captures == []
    assert len(view.progress.holds) == len(view.parent.holds) == 1
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    if stage in ('progress', 'status'):
        assert view.progress.events == ['completed', 'cancelled']
    else:
        assert view.progress.events == ['completed']  # No capture progress token was admitted.
    if invalidation in ('close', 'library'):
        view.values['dialog'].EndModal.assert_called_once_with(view.values['wx'].ID_CANCEL)
    elif invalidation == 'detach':
        view.values['dialog'].EndModal.assert_not_called()
    else:
        assert view.values['buttons']['refresh'].enabled


@pytest.mark.parametrize('stop_at_flush', (False, True))
def test_recording_project_stop_during_final_stage_flush(tmp_path, monkeypatch, stop_at_flush):
    """Actual local WAV, receipt and publication, no physical capture claim."""
    from dataclasses import asdict
    from hashlib import sha256
    import json
    import wave
    from carr_library.application import LibraryApp
    from carr_library.audio import jobs
    from carr_library.audio.recording import RecordingService
    from carr_library.ui.recording_dialog import create_recording_project

    app = LibraryApp(tmp_path / 'library')
    service = RecordingService(app.root)
    identity = 'a' * 32
    options = RecordingOptions(max_seconds=1, sample_rate=24000)
    original = service.root / (identity + '.wav')
    with wave.open(str(original), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 2400)
    audio = original.read_bytes()
    receipt = {
        'schema': 'carr-recording/1', 'id': identity, 'filename': original.name,
        'title': 'Saved synthetic test input', 'created': '2026-01-01T00:00:00+00:00',
        'source': {'kind': 'microphone', 'backend': 'dshow',
                   'device_id': 'b' * 64, 'name': 'Synthetic fixture'},
        'ffmpeg_sha256': 'c' * 64, 'limits': asdict(options), 'completion': 'stopped',
        'audio': {'sha256': sha256(audio).hexdigest(), 'size_bytes': len(audio),
                  'sample_rate': 24000, 'channels': 1, 'frames': 2400,
                  'sample_width': 2, 'duration_seconds': 0.1},
    }
    receipt_path = service.root / (identity + '.json')
    receipt_path.write_text(json.dumps(receipt), encoding='utf-8')
    receipt_bytes = receipt_path.read_bytes()
    assert service.get(identity)['audio'] == receipt['audio']
    stopped = threading.Event()
    real_sync = jobs._sync_directory
    observed = []

    def sync(path):
        real_sync(path)
        # Only the final top-level Studio stage, not the inner asset or JSON
        # flushes. The real no-replace helper still performs the publication.
        if Path(path).name.startswith('.recording-project-'):
            observed.append(Path(path))
            if stop_at_flush:
                stopped.set()

    monkeypatch.setattr(jobs, '_sync_directory', sync)
    if stop_at_flush:
        with pytest.raises(jobs.RenderCancelled):
            create_recording_project(app.root, identity, title='New Studio input',
                                     cancelled=stopped.is_set)
        assert not list((app.root / 'audio-projects').iterdir())
    else:
        controller = create_recording_project(app.root, identity, title='New Studio input',
                                              cancelled=stopped.is_set)
        assert controller.project_path.is_file()
        asset = controller.output_dir / 'assets' / ('recording-' + identity + '.wav')
        assert asset.read_bytes() == audio
    assert len(observed) == 1
    assert not observed[0].exists()
    assert original.read_bytes() == audio
    assert receipt_path.read_bytes() == receipt_bytes
    assert service.get(identity)['audio'] == receipt['audio']


@pytest.mark.parametrize('action', ['preview', 'use'])
@pytest.mark.parametrize('interrupt', ['close', 'choice', 'stop_playback', 'cancel_recording'])
def test_saved_action_rejects_reentered_initial_native_choice(view, action, interrupt):
    # The real Stop callback refreshes playback progress; retain its full path.
    view.progress.tick = Mock()
    second = {**view.result, 'id': 'second', 'title': 'Second recording'}
    view.handlers.show_records((view.result, second), view.result['id'])
    saved = view.values['saved']
    original = saved.GetSelection

    def interrupted_read():
        saved.GetSelection = original
        stale = original()
        if interrupt == 'choice':
            saved.SetSelection(1)
            view.handlers.display_record(object())
        else:
            getattr(view.handlers, interrupt)()
        return stale

    saved.GetSelection = interrupted_read
    getattr(view.handlers, action)()
    assert not view.executor.pending
    view.service.get.assert_not_called()
    view.values['on_selected'].assert_not_called()
    view.values['player'].play.assert_not_called()
    assert all(call.args != (1,) for call in view.values['dialog'].EndModal.call_args_list)
    if interrupt == 'stop_playback':
        view.progress.tick.assert_called_once_with()


@pytest.mark.parametrize('action', ['preview', 'use'])
def test_saved_action_after_settled_cancel_can_verify_new_explicit_choice(view, action):
    view.handlers.show_records((view.result,), view.result['id'])
    view.values['cancelled'].set()
    getattr(view.handlers, action)()
    assert len(view.executor.pending) == 1
    assert not view.values['cancelled'].is_set()


@pytest.mark.parametrize('action, interrupt', [
    ('preview', 'stop_playback'), ('preview', 'cancel_recording'),
    ('preview', 'close'), ('preview', 'choice'), ('preview', 'library'), ('preview', 'detach'),
    ('use', 'cancel_recording'), ('use', 'close'), ('use', 'choice'),
    ('use', 'library'), ('use', 'detach'),
])
@pytest.mark.parametrize('stage', ['controls', 'progress', 'status'])
def test_saved_action_refuses_retired_dispatch_and_settles(view, action, interrupt, stage):
    view.progress.tick = Mock()
    view.progress.media_action = Mock()
    second = {**view.result, 'id': 'second', 'title': 'Second recording'}
    view.handlers.show_records((view.result, second), view.result['id'])
    hits = []

    def retire():
        if hits:
            return
        hits.append(interrupt)
        if interrupt == 'choice':
            view.values['saved'].SetSelection(1)
            view.handlers.display_record(object())
        elif interrupt == 'library':
            view.values['frame'].library = SimpleNamespace(root=Path('/other-library'))
        else:
            getattr(view.handlers, interrupt)()

    if stage == 'controls':
        control = view.values['microphone']
        original = control.Enable

        def enable(value):
            original(value)
            retire()

        control.Enable = enable
    elif stage == 'progress':
        original = view.progress.start

        def start(*args, **kwargs):
            result = original(*args, **kwargs)
            retire()
            return result

        view.progress.start = start
    else:
        control = view.values['status']
        original = control.SetValue

        def set_value(value):
            original(value)
            retire()

        control.SetValue = set_value

    getattr(view.handlers, action)()
    assert hits == [interrupt]
    assert not view.executor.pending
    view.service.get.assert_not_called()
    view.values['on_selected'].assert_not_called()
    view.values['player'].play.assert_not_called()
    assert view.progress.events == ([] if stage == 'controls' else ['cancelled'])
    if interrupt in ('close', 'library'):
        view.values['dialog'].EndModal.assert_called_once_with(view.values['wx'].ID_CANCEL)
    elif interrupt == 'detach':
        view.values['dialog'].EndModal.assert_not_called()
    else:
        view.values['dialog'].EndModal.assert_not_called()
        assert view.values['buttons'][action].enabled
        # The retired dispatch must not strand the modal in busy state.
        getattr(view.handlers, action)()
        assert len(view.executor.pending) == 1
        view.executor.finish()
        expected = second['id'] if interrupt == 'choice' else view.result['id']
        assert view.service.get.call_args.args == (expected,)


# Device discovery must not acquire or publish a selection after a native
# callback retires its authority. Test both input and output independently.
_DISCOVERY_TARGETS = (
    ('refresh', 'microphone', 'devices'),
    ('refresh_outputs', 'monitor_output', 'monitoring_outputs'),
)


@pytest.mark.parametrize('action,control,method', _DISCOVERY_TARGETS)
@pytest.mark.parametrize('interrupt', ('close', 'cancel_recording', 'detach', 'library'))
def test_device_discovery_refuses_retirement_during_native_clear(view, action, control, method, interrupt):
    choice = view.values[control]
    original = choice.SetItems

    def clear(items):
        original(items)
        if interrupt == 'library':
            view.values['frame'].library = SimpleNamespace(root=Path('/other-library'))
        else:
            getattr(view.handlers, interrupt)()

    choice.SetItems = clear
    getattr(view.handlers, action)()
    assert view.executor.pending == []
    assert getattr(view.service, method).call_count == 0
    assert view.captures == []


@pytest.mark.parametrize('action,control,method', _DISCOVERY_TARGETS)
@pytest.mark.parametrize('interrupt', ('close', 'cancel_recording', 'library'))
def test_device_discovery_refuses_retirement_before_worker_entry(view, action, control, method, interrupt):
    getattr(view.handlers, action)()
    assert len(view.executor.pending) == 1
    if interrupt == 'library':
        view.values['frame'].library = SimpleNamespace(root=Path('/other-library'))
    else:
        getattr(view.handlers, interrupt)()
    view.executor.finish()
    assert getattr(view.service, method).call_count == 0
    assert view.values[control].items == []
    assert view.captures == []


@pytest.mark.parametrize('action,control,method', _DISCOVERY_TARGETS)
def test_cancel_during_native_discovery_publication_keeps_inventory_unselectable(view, action, control, method):
    if control == 'monitor_output':
        discovered(view)
        view.values['monitor_enabled'].SetValue(True)
    choice = view.values[control]
    original = choice.SetItems

    def publish(items):
        original(items)
        if items:
            view.handlers.cancel_recording()

    choice.SetItems = publish
    getattr(view.handlers, action)()
    view.executor.finish()
    assert getattr(view.service, method).call_count == 1
    choice.SetSelection(0)
    view.handlers.capture_selection_changed()
    assert not view.values['buttons']['start'].enabled
    view.handlers.start()
    assert view.executor.pending == [] and view.captures == []


@pytest.mark.parametrize('next_operation', ['start', 'refresh'])
def test_retired_recording_progress_cannot_replace_new_operation_feedback(view, next_operation):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.handlers.start()
    view.executor.finish()
    assert len(queued) == 2
    old_progress, completed = queued
    queued.clear()
    completed()
    getattr(view.handlers, next_operation)()
    assert len(view.executor.pending) == 1
    view.values['progress_label'].SetLabel('New operation')
    view.values['gauge'].Pulse = Mock()
    old_progress()
    view.values['gauge'].Pulse.assert_not_called()
    assert view.values['progress_label'].value == 'New operation'


def test_recording_progress_rechecks_authority_after_native_gauge_reentry(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.handlers.start()
    view.executor.finish()
    assert len(queued) == 2
    view.values['progress_label'].SetLabel('Cancellation feedback')
    view.values['gauge'].Pulse = view.handlers.cancel_recording
    queued[0]()
    assert view.values['cancelled'].is_set()
    assert view.values['progress_label'].value == 'Cancellation feedback'


def test_current_recording_progress_still_updates_native_feedback(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    queued = []
    view.values['wx'].CallAfter = queued.append
    view.handlers.start()
    view.executor.finish()
    assert len(queued) == 2
    view.values['gauge'].Pulse = Mock()
    queued[0]()
    view.values['gauge'].Pulse.assert_called_once_with()
    assert 'Recorded 1.0 seconds' in view.values['progress_label'].value


@pytest.mark.parametrize('boundary', ['observer-refresh', 'gauge-refresh', 'gauge-close'])
def test_recording_completion_feedback_cannot_replace_new_owner(view, boundary):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()

    def reenter():
        if boundary.endswith('refresh'):
            view.handlers.refresh()
        else:
            view.handlers.close()
        view.values['progress_label'].SetLabel('New owner feedback')

    if boundary.startswith('observer'):
        original = view.progress.succeed

        def succeed(*args, **kwargs):
            original(*args, **kwargs)
            reenter()

        view.progress.succeed = succeed
    else:
        original = view.values['gauge'].SetValue

        def set_value(value):
            original(value)
            reenter()

        view.values['gauge'].SetValue = set_value

    view.executor.finish()
    assert view.values['progress_label'].value == 'New owner feedback'
    assert len(view.executor.pending) == (1 if boundary.endswith('refresh') else 0)
    assert view.values['saved'].GetSelection() == 0
    assert view.values['saved'].items == ['My recording (2026-11-27T01:00:00)']
    assert view.progress.events[-1] == 'completed'


def test_current_recording_completion_still_reports_verified_success(view):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.executor.finish()
    assert view.executor.pending == []
    assert view.values['saved'].GetSelection() == 0
    assert view.values['gauge'].value == 100
    assert view.values['progress_label'].value.endswith(': complete')
    assert view.progress.events[-1] == 'completed'


@pytest.mark.parametrize('kind', ['failure', 'cancel'])
@pytest.mark.parametrize('boundary', ['refresh', 'close', 'ordinary'])
def test_recording_terminal_error_feedback_preserves_owner_and_saved_take(view, kind, boundary):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.executor.finish()
    previous = list(view.values['saved'].items)
    assert previous == ['My recording (2026-11-27T01:00:00)']

    error = (AudioCancelled('Stop before new recording') if kind == 'cancel'
             else RuntimeError('Damaged new recording'))
    view.service.capture = Mock(side_effect=error)
    method = 'cancel' if kind == 'cancel' else 'fail'
    original = getattr(view.progress, method)

    if boundary != 'ordinary':
        def terminal(*args, **kwargs):
            original(*args, **kwargs)
            getattr(view.handlers, boundary)()
            view.values['status'].SetValue('New owner feedback')

        setattr(view.progress, method, terminal)

    view.handlers.start()
    if kind == 'cancel':
        view.handlers.cancel_recording()
    view.executor.finish()
    assert view.progress.events[-1] == ('cancelled' if kind == 'cancel' else 'failed')
    assert view.values['saved'].items == previous
    assert len(view.executor.pending) == (1 if boundary == 'refresh' else 0)

    if boundary == 'ordinary':
        expected = ('Cancelled. Previous saved recordings are preserved.'
                    if kind == 'cancel' else 'Damaged new recording')
        assert view.values['status'].value == expected
    else:
        assert view.values['status'].value == 'New owner feedback'

    if boundary == 'close':
        return
    if boundary == 'refresh':
        view.executor.finish()
        view.values['microphone'].SetSelection(0)
    view.service.capture = Mock(return_value=dict(view.result, id='retry', title='Retried recording'))
    view.handlers.start()
    assert len(view.executor.pending) == 1
    view.executor.finish()
    assert view.values['saved'].items == previous + ['Retried recording (2026-11-27T01:00:00)']
    assert view.values['saved'].GetSelection() == 1
    assert view.progress.events[-1] == 'completed'


@pytest.mark.parametrize('boundary', ['refresh', 'close', 'ordinary'])
def test_quiescent_cleanup_feedback_cannot_retire_new_operation(view, boundary):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.executor.finish()
    previous = list(view.values['saved'].items)
    owner = PendingOwner()
    owner.confirm()
    view.service.capture = Mock(side_effect=AudioCleanupPending('Cleanup pending', cleanup_owner=owner))
    original = view.progress.fail

    def terminal(*args, **kwargs):
        original(*args, **kwargs)
        if boundary != 'ordinary':
            getattr(view.handlers, boundary)()
            view.values['status'].SetValue('New owner feedback')

    view.progress.fail = terminal
    view.handlers.start()
    view.executor.finish()
    assert view.progress.events[-1] == 'failed'
    assert view.values['saved'].items == previous
    assert all(hold.closed for hold in view.progress.holds + view.parent.holds)
    assert len(view.executor.pending) == (1 if boundary == 'refresh' else 0)
    assert not view.deferred
    if boundary == 'ordinary':
        assert 'cleanup confirmed' in view.values['status'].value
    else:
        assert view.values['status'].value == 'New owner feedback'
    if boundary == 'refresh':
        assert not view.values['buttons']['refresh'].enabled
        view.executor.finish()
        view.values['microphone'].SetSelection(0)
    if boundary == 'close':
        return
    view.service.capture = Mock(return_value=dict(view.result, id='retry', title='Retried recording'))
    view.handlers.start()
    assert len(view.executor.pending) == 1
    view.executor.finish()
    assert view.values['saved'].items == previous + ['Retried recording (2026-11-27T01:00:00)']


@pytest.mark.parametrize('late_callback', ['timer', 'owner-notification'])
def test_retired_cleanup_callback_cannot_release_new_capture_holds(view, late_callback):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    owner = PendingOwner()
    view.service.capture = Mock(side_effect=AudioCleanupPending('Cleanup pending', cleanup_owner=owner))
    view.handlers.start()
    view.executor.finish()
    assert len(view.deferred) == 1 and len(owner.callbacks) == 1
    assert not view.progress.holds[0].closed and not view.parent.holds[0].closed
    assert not view.values['buttons']['start'].enabled
    poll = view.deferred.pop(0)
    notify = owner.callbacks.pop(0)
    # The real CleanupOwner publishes the quiescent event before its notifications.
    owner.quiescent_event.set()
    if late_callback == 'timer':
        notify()
    poll()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert view.values['buttons']['start'].enabled
    view.service.capture = Mock(return_value=view.result)
    view.handlers.start()
    assert len(view.executor.pending) == 1
    assert not view.progress.holds[1].closed and not view.parent.holds[1].closed
    view.values['status'].SetValue('New capture owns feedback')
    (poll if late_callback == 'timer' else notify)()
    assert not view.progress.holds[1].closed and not view.parent.holds[1].closed
    assert not view.values['buttons']['start'].enabled
    assert view.values['status'].value == 'New capture owns feedback'
    assert len(view.executor.pending) == 1
    view.executor.finish()
    assert view.progress.holds[1].closed and view.parent.holds[1].closed
    assert view.values['saved'].GetSelection() == 0


@pytest.mark.parametrize('boundary', ['ordinary', 'close'])
def test_nonquiescent_cleanup_retains_holds_until_confirmation(view, boundary):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    owner = PendingOwner()
    view.service.capture = Mock(side_effect=AudioCleanupPending('Cleanup pending', cleanup_owner=owner))
    view.handlers.start()
    view.executor.finish()
    assert 'not confirmed silence' in view.values['status'].value
    assert not view.progress.holds[0].closed and not view.parent.holds[0].closed
    assert not view.values['buttons']['start'].enabled
    poll = view.deferred.pop(0)
    poll()
    assert len(view.deferred) == 1
    assert not view.progress.holds[0].closed and not view.parent.holds[0].closed
    if boundary == 'close':
        view.handlers.close()
        view.handlers.detach()
        view.values['dialog'].EndModal.assert_called_once_with(2)
    owner.confirm()
    view.deferred.pop(0)()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed
    assert not view.executor.pending
    if boundary == 'ordinary':
        assert view.values['buttons']['start'].enabled
        assert 'cleanup confirmed' in view.values['status'].value


@pytest.mark.parametrize('boundary', ['status', 'label'])
@pytest.mark.parametrize('action', ['resume_recording', 'stop_recording', 'cancel_recording',
                                     'close', 'detach', 'ordinary'])
def test_retired_pause_notice_cannot_publish_native_feedback(view, boundary, action):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    view.handlers.pause_recording()
    log = []
    status = view.values['status']
    label = view.values['progress_label']
    start_button = view.values['buttons']['start']
    original_status, original_label = status.SetValue, label.SetLabel
    original_enable = start_button.Enable

    def retire():
        if action != 'ordinary':
            getattr(view.handlers, action)()
            log.append('retired')

    def report(message):
        original_status(message)
        log.append('status')
        if boundary == 'status' and message.startswith('Paused.'):
            retire()

    def set_label(message):
        original_label(message)
        log.append('label')
        if boundary == 'label':
            retire()

    def enable(value):
        original_enable(value)
        log.append('controls')

    status.SetValue, label.SetLabel, start_button.Enable = report, set_label, enable
    view.handlers.capture_notice(RecordingState('paused', 2400, 24000, 1), 2)
    if action == 'ordinary':
        assert 'Paused at 0.10 retained seconds' in label.value
        assert view.values['buttons']['resume'].enabled
        assert log[-1] == 'controls'
    else:
        assert log[-1] == 'retired'
        if boundary == 'status':
            assert 'label' not in log
    assert not view.progress.holds[0].closed and not view.parent.holds[0].closed

    status.SetValue, label.SetLabel, start_button.Enable = original_status, original_label, original_enable
    if action == 'detach':
        view.values['cancelled'].set()
        view.handlers.release_when_stopped()
    view.executor.finish()
    assert view.progress.holds[0].closed and view.parent.holds[0].closed


@pytest.mark.parametrize('boundary', ['items', 'selection', 'details'])
@pytest.mark.parametrize('action', ['refresh', 'close'])
def test_retired_saved_recording_publication_preserves_new_owner(view, boundary, action):
    discovered(view)
    view.progress.ready = view.parent.ready = True
    view.handlers.start()
    saved, details = view.values['saved'], view.values['details']
    calls = []
    original_items, original_selection, original_details = saved.SetItems, saved.SetSelection, details.SetValue

    def retire():
        getattr(view.handlers, action)()
        view.values['status'].SetValue('New owner status')
        view.values['progress_label'].SetLabel('New owner progress')
        calls.append('retired')

    def set_items(items):
        original_items(items)
        calls.append('items')
        if boundary == 'items':
            retire()

    def set_selection(index):
        original_selection(index)
        calls.append('selection')
        if boundary == 'selection':
            retire()

    def set_details(value):
        original_details(value)
        calls.append('details')
        if boundary == 'details':
            retire()

    saved.SetItems, saved.SetSelection, details.SetValue = set_items, set_selection, set_details
    view.executor.finish()
    assert calls[-1] == 'retired'
    assert view.values['status'].value == 'New owner status'
    assert view.values['progress_label'].value == 'New owner progress'
    assert saved.items == ['My recording (2026-11-27T01:00:00)']
    assert view.progress.events[-1] == 'completed'
    assert all(hold.closed for hold in view.progress.holds + view.parent.holds)
    assert len(view.executor.pending) == (1 if action == 'refresh' else 0)


@pytest.mark.parametrize('action', ['refresh', 'close', 'ordinary'])
def test_retired_silence_wait_feedback_preserves_new_owner(view, action):
    discovered(view)
    view.handlers.start()
    view.handlers.stop_recording()
    button = view.values['buttons']['refresh']
    original_enable = button.Enable
    entered = False

    def enable(value):
        nonlocal entered
        original_enable(value)
        if value and not entered and action != 'ordinary':
            entered = True
            getattr(view.handlers, action)()
            view.values['status'].SetValue('New owner status')

    button.Enable = enable
    view.deferred.pop(0)()
    assert not view.captures
    assert all(hold.closed for hold in view.progress.holds + view.parent.holds)
    assert len(view.executor.pending) == (1 if action == 'refresh' else 0)
    if action == 'ordinary':
        assert 'Stopped before opening the microphone.' in view.values['status'].value
    else:
        assert entered and view.values['status'].value == 'New owner status'
