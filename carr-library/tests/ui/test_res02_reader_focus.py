"""Reader state transitions retain a usable keyboard focus owner.

These controls model native focus invalidation when a focused window is
disabled. The production transition/worker methods run unchanged; actual
Windows/NVDA and physical input remain independent acceptance.
"""
from concurrent.futures import Future
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import Voice
from carr_library.ui.live_reading import LiveReadingDialog
from carr_library.ui.reading_desk import ReadingDialog


class Control:
    def __init__(self, owner, name, *, value='0'):
        self.owner, self.name, self.value = owner, name, value
        self.enabled = True
        self.selection = 0

    def HasFocus(self):
        return self.owner.focus is self

    def IsEnabled(self):
        return self.enabled

    def Enable(self, value=True):
        if not value:
            assert not self.HasFocus(), f'Focused {self.name} was disabled before handoff.'
        self.enabled = bool(value)

    def Disable(self):
        self.Enable(False)

    def SetFocus(self):
        assert self.enabled, f'Cannot focus disabled {self.name}.'
        self.owner.focus = self

    def ChangeValue(self, value):
        self.value = value

    def GetValue(self):
        return self.value

    def GetSelection(self):
        return self.selection


def speech_reader():
    view = LiveReadingDialog.__new__(LiveReadingDialog)
    view.native_alive = True
    view.closed = view.close_pending = view.cleanup_pending = False
    view.playing = view.auto_advance = view.pause_requested = view.through_book = False
    view.future = view.session = None
    view.player = SimpleNamespace(native=object(), path=None)
    view.focus = None
    for name in ('voice', 'language', 'rate', 'pitch', 'volume', 'mode',
                 'playback_speed', 'playback_pitch', 'playback_volume',
                 'playback_pan', 'playback_mib', 'playback_timeout', 'text', 'status', 'device'):
        setattr(view, name, Control(view, name))
    view.voice_rows = [Voice('fixture:voice', 'Selected voice', ('en',), 'fixture',
                            controls=('rate', 'pitch', 'volume'))]
    view.controls = {key: Control(view, key) for key in (
        'voices', 'language_voices', 'read', 'prepare', 'resume',
        'play', 'pause', 'seek', 'stop', 'close', 'where')}
    view._enable()
    return view


@pytest.mark.parametrize('focused', ['voices', 'read', 'prepare', 'resume'])
def test_voice_discovery_or_cursor_worker_preserves_focus_before_disabling_action(focused):
    view = speech_reader()
    view.controls[focused].SetFocus()
    view.future = object()
    view._enable()
    assert view.focus is view.controls['stop']
    assert not view.controls[focused].IsEnabled()
    view.future = None
    view._enable()
    assert view.focus is view.controls['read']


@pytest.mark.parametrize('focused', ['read', 'prepare', 'voice', 'playback_speed'])
def test_speech_preparation_offers_pause_without_losing_the_active_control(focused):
    view = speech_reader()
    control = view.controls.get(focused, getattr(view, focused, None))
    control.SetFocus()
    view.session = SimpleNamespace(current=None)
    view.future, view.auto_advance = object(), True
    view._enable()
    assert view.focus is view.controls['pause']
    assert view.controls['stop'].IsEnabled()
    assert not control.IsEnabled()


def test_prepared_play_and_completed_sequence_handoffs_use_enabled_controls():
    view = speech_reader()
    view.controls['prepare'].SetFocus()
    view.session = SimpleNamespace(current=object())
    view._enable()
    assert view.focus is view.controls['play']
    view.playing = view.auto_advance = True
    view._enable()
    assert view.focus is view.controls['pause']
    view.session = None
    view.playing = view.auto_advance = False
    view._enable()
    assert view.focus is view.controls['read']


@pytest.mark.parametrize('focused', ['text', 'status', 'device', 'close', 'where'])
def test_reader_transition_does_not_take_focus_from_an_unchanged_control(focused):
    view = speech_reader()
    control = view.controls.get(focused, getattr(view, focused, None))
    control.SetFocus()
    view.future = object()
    view._enable()
    assert view.focus is control
    view.future = None
    view._enable()
    assert view.focus is control


def test_closing_reader_hands_pending_action_to_status_without_reopening_commands():
    view = speech_reader()
    view.controls['read'].SetFocus()
    view.close_pending = True
    view._enable()
    assert view.focus is view.status
    assert not view.controls['read'].IsEnabled()
    assert not view.voice.IsEnabled()


def test_voice_capability_change_moves_focus_before_disabling_unsupported_control():
    view = speech_reader()
    view.rate.ChangeValue('3')
    view.rate.SetFocus()
    view.voice_rows = [Voice('fixture:limited', 'Limited controls', ('en',), 'fixture', controls=('volume',))]
    view._voice_controls()
    assert view.focus is view.voice
    assert not view.rate.IsEnabled() and not view.pitch.IsEnabled()
    assert view.volume.IsEnabled()
    assert view.rate.GetValue() == view.pitch.GetValue() == '0'


class DeferredExecutor:
    def __init__(self):
        self.future = Future()

    def submit(self, operation):
        self.operation = operation
        return self.future


def source_reader():
    view = ReadingDialog.__new__(ReadingDialog)
    view.closed = view.busy = False
    view.focus = None
    view.cancelled = Event()
    view.buttons = [Control(view, name) for name in ('next', 'where', 'bookmarks')]
    view.cancel, view.status, view.text = [Control(view, name) for name in ('cancel', 'status', 'text')]
    view.cancel.Disable()
    view.controller = SimpleNamespace(check=lambda: None)
    view.executor = DeferredExecutor()
    view.wx = SimpleNamespace(CallAfter=lambda callback: callback())
    return view


@pytest.mark.parametrize('selected', [0, 1, 2])
def test_book_operation_retains_cancel_focus_until_worker_completes(selected):
    view = source_reader()
    view.buttons[selected].SetFocus()
    completed = []
    view._run('Opening source location', lambda: 'page', completed.append)
    assert view.focus is view.cancel and view.busy
    assert all(not button.IsEnabled() for button in view.buttons)
    view.executor.future.set_result(view.executor.operation())
    assert completed == ['page']
    assert view.focus is view.status
    assert not view.cancel.IsEnabled() and not view.busy
    assert all(button.IsEnabled() for button in view.buttons)


@pytest.mark.parametrize('focused', ['text', 'status'])
def test_book_completion_preserves_focus_chosen_while_worker_was_running(focused):
    view = source_reader()
    view.buttons[0].SetFocus()
    view._run('Loading page bookmarks', lambda: (), lambda result: None)
    target = getattr(view, focused)
    target.SetFocus()
    view.executor.future.set_result(view.executor.operation())
    assert view.focus is target


def test_submit_failure_restores_controls_and_accessible_error_focus():
    view = source_reader()
    view.buttons[0].SetFocus()
    def fail(_):
        raise RuntimeError('Worker unavailable.')
    view.executor.submit = fail
    view._run('Opening source location', lambda: None, lambda result: None)
    assert not view.busy and view.focus is view.status
    assert view.status.GetValue() == 'Worker unavailable.'
    assert all(button.IsEnabled() for button in view.buttons)
    assert not view.cancel.IsEnabled()
