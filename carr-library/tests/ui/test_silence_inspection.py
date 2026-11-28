"""Existing Studio executor and genuine current completed-audio report ownership."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event, get_ident
from types import SimpleNamespace
import time

import pytest

from carr_library.audio import silence
from carr_library.audio.capture_types import AudioCancelled
from carr_library.ui.audio_studio import AudioStudioDialog
from tests.audio.interchange_fixture import completed_project, assert_unchanged


class Control:
    def __init__(self, value=''):
        self.value = value
        self.enabled = True
    def GetValue(self):
        return self.value
    def Enable(self, value=True):
        self.enabled = bool(value)
    def Disable(self):
        self.enabled = False


def view_for(controller):
    view = AudioStudioDialog.__new__(AudioStudioDialog)
    pending, futures, messages, errors = deque(), [], [], []
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='actual-studio-silence-test')
    submit = executor.submit
    def observed_submit(*args, **kwargs):
        future = submit(*args, **kwargs)
        futures.append(future)
        return future
    executor.submit = observed_submit
    view.controller, view.executor = controller, executor
    view.cancelled = Event()
    view.busy = view.closed = view.close_pending = False
    view.silence_threshold, view.silence_minimum = Control('-60'), Control('0.4')
    view.controls = [view.silence_threshold, view.silence_minimum]
    view.windows_playback_controls = []
    view.cancel_button = Control()
    view.operation_progress = None
    view.dialog = SimpleNamespace()
    # No native widgets are fabricated as evidence: this fixture exercises the
    # real handler/executor/controller. Actual native geometry is a separate gate.
    view.wx = SimpleNamespace(CallAfter=lambda action: pending.append(action))
    view.playback = SimpleNamespace(native=None, stop=lambda: pytest.fail('Read-only inspection stopped playback.'))
    view._capture = lambda: None
    view._message = lambda message, **kwargs: messages.append((message, get_ident()))
    view._error = errors.append
    view._fixture = SimpleNamespace(pending=pending, futures=futures, messages=messages,
                                    errors=errors, executor=executor)
    return view


def settle(view, timeout=20):
    deadline = time.monotonic() + timeout
    while view.busy:
        while view._fixture.pending:
            view._fixture.pending.popleft()()
        if time.monotonic() >= deadline:
            raise TimeoutError('The genuine current Studio worker did not settle.')
        time.sleep(.005)


def finish(view):
    view.cancelled.set()
    view.executor.shutdown(wait=True, cancel_futures=False)
    while view._fixture.pending:
        view._fixture.pending.popleft()()


@pytest.mark.parametrize('threshold,minimum', [('nan', '1'), ('-121', '1'), ('-60', '0'), ('-60', 'text')])
def test_actual_handler_rejects_invalid_criteria_before_worker_or_capture(threshold, minimum):
    view = view_for(SimpleNamespace())
    view.silence_threshold.value, view.silence_minimum.value = threshold, minimum
    view._capture = lambda: pytest.fail('Invalid criteria captured a new project.')
    try:
        view.inspect_silence()
        assert not view._fixture.futures and not view.busy
        assert len(view._fixture.errors) == 1 and isinstance(view._fixture.errors[0], ValueError)
    finally:
        finish(view)


def test_genuine_report_uses_same_worker_and_read_only_status(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    view = view_for(fixture.studio)
    owner = get_ident()
    threads, reports = [], []
    real = fixture.studio.inspect_silence
    def inspect(**kwargs):
        threads.append(get_ident())
        result = real(**kwargs)
        reports.append(result)
        return result
    monkeypatch.setattr(fixture.studio, 'inspect_silence', inspect)
    try:
        view.inspect_silence()
        assert view.busy and len(view._fixture.futures) == 1
        settle(view)
        assert threads and threads[0] != owner
        assert not view._fixture.errors
        assert view._fixture.messages[-1] == (silence.silence_report_text(reports[0]), owner)
        assert 'Frames [800, 4800)' in view._fixture.messages[-1][0]
        assert all(control.enabled for control in view.controls)
        assert not view.cancel_button.enabled
        assert_unchanged(fixture)
    finally:
        finish(view)


def test_current_cancel_handler_stops_genuine_in_progress_scan_without_report(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    view = view_for(fixture.studio)
    entered, released = Event(), Event()
    real = silence.measure_pcm_silence
    def held(*args, **kwargs):
        original_progress = kwargs['progress']
        def progress(message):
            original_progress(message)
            if message.startswith('Inspected '):
                entered.set()
                assert released.wait(10)
        return real(*args, **dict(kwargs, progress=progress))
    monkeypatch.setattr(silence, 'measure_pcm_silence', held)
    try:
        view.inspect_silence()
        assert entered.wait(10) and view.busy and not view._fixture.futures[0].done()
        view.cancel()
        assert view.cancelled.is_set() and view.busy
        released.set()
        settle(view)
        assert len(view._fixture.errors) == 1 and isinstance(view._fixture.errors[0], AudioCancelled)
        assert not any('Completed audio — silence inspection' in item[0] for item in view._fixture.messages)
        assert_unchanged(fixture)
    finally:
        released.set()
        finish(view)


def test_genuine_completed_report_is_discarded_after_owner_withdrawal(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    view = view_for(fixture.studio)
    computed, released = Event(), Event()
    real = fixture.studio.inspect_silence
    reports = []
    def held(**kwargs):
        result = real(**kwargs)
        reports.append(result)
        computed.set()
        assert released.wait(10)
        return result
    monkeypatch.setattr(fixture.studio, 'inspect_silence', held)
    try:
        view.inspect_silence()
        assert computed.wait(10) and view.busy
        messages = tuple(view._fixture.messages)
        view.closed = True
        released.set()
        view.executor.shutdown(wait=True, cancel_futures=False)
        assert view._fixture.futures[0].result() is reports[0]
        callbacks = tuple(view._fixture.pending)
        while view._fixture.pending:
            view._fixture.pending.popleft()()
        assert not view.busy and tuple(view._fixture.messages) == messages
        for callback in callbacks:
            callback()
        assert tuple(view._fixture.messages) == messages and not view._fixture.errors
        assert_unchanged(fixture)
    finally:
        released.set()
        finish(view)


def test_busy_or_closed_owner_has_no_new_inspection_admission():
    view = view_for(SimpleNamespace())
    try:
        for busy, closed in ((True, False), (False, True)):
            view.busy, view.closed = busy, closed
            view.inspect_silence()
            assert not view._fixture.futures
    finally:
        view.busy = False
        finish(view)
