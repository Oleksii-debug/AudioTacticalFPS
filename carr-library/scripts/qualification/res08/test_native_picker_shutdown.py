"""Exercise the actual scoped retirement and final cleanup, without native claims."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import os
from pathlib import Path
import subprocess
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[3]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


route = load('res08_shutdown_route', ROOT / 'scripts/windows_res08_native_picker_export.py')
reader = load('res08_shutdown_reader', ROOT / 'scripts/windows_nvda_reader_smoke.py')


@pytest.fixture
def lifetime(monkeypatch, tmp_path):
    queued, actions = deque(), []
    entered, dispatched = Event(), Event()
    state = SimpleNamespace(running=False, live=True, top='frame', worker=None, exit_code=0)
    process = SimpleNamespace(pid=1234, returncode=None)
    process.poll = lambda: process.returncode

    def wait(timeout):
        state.worker = get_ident()
        assert timeout == 15 and state.running and state.live
        entered.set()
        if not dispatched.wait(1):
            raise subprocess.TimeoutExpired('GUI accessibility callback was not dispatched', timeout)
        process.returncode = state.exit_code
        return process.returncode

    process.wait = wait
    process.terminate = Mock(side_effect=lambda: setattr(process, 'returncode', -15))
    native = SimpleNamespace(FindWindowW=Mock(return_value=68),
        PostMessageW=Mock(return_value=True), IsWindow=lambda hwnd: hwnd == 12345 and state.live)
    monkeypatch.setattr(reader, 'window_pid', lambda *_: process.pid)
    gui = SimpleNamespace(IsMainLoopRunning=lambda: state.running,
        GetExitOnFrameDelete=lambda: False,
        SetTopWindow=lambda window: setattr(state, 'top', window),
        ExitMainLoop=lambda: setattr(state, 'running', False))

    def main_loop():
        state.running = True
        deadline = monotonic() + 3
        while state.running:
            assert monotonic() < deadline, 'The fixture dispatcher exceeded its bound'
            if entered.is_set() and not dispatched.is_set():
                actions.append('GUI dispatched outstanding accessibility call')
                dispatched.set()
            if queued:
                queued.popleft()()
            sleep(.001)

    gui.MainLoop = main_loop
    wx = SimpleNamespace(CallAfter=lambda callback: queued.append(callback),
                         CallLater=lambda milliseconds, callback: queued.append(callback))
    progress = SimpleNamespace(closed=False, timer=SimpleNamespace(IsRunning=lambda: True))
    with ThreadPoolExecutor(max_workers=1) as executor:
        frame = SimpleNamespace(executor=executor, cancel_event=Event(), GetHandle=lambda: 12345,
                                operation_progress=progress, _closing=False)

        def close():
            assert state.running and process.returncode == 0
            actions.append('frame close after normal reader exit')
            frame._closing, progress.closed = True, True
            progress.timer.IsRunning = lambda: False
            queued.append(lambda: setattr(state, 'live', False))
            return True

        frame.Close = close
        report = dict(checks=[], selected_render_endpoint={'endpoint_id': 'owned endpoint'})

        def observe(endpoint, actual):
            assert endpoint == 'owned endpoint' and actual is process and process.poll() is None
            actions.append('live audio session observation')
            return dict(status='OBSERVED_WHILE_ALIVE', owned_pid=process.pid)

        monkeypatch.setattr(reader, 'observe_owned_audio', Mock(side_effect=observe))
        yield SimpleNamespace(wx=wx, gui=gui, frame=frame, process=process, native=native,
                              state=state, actions=actions, report=report, root=tmp_path)
        dispatched.set()


def retire(f):
    route.retire_reader_with_dispatch(f.wx, f.gui, f.frame, f.process, f.native, reader, f.report)


def finish(f, monkeypatch, *, primary=None):
    from carr_library.audio import capture_process
    events, output = f.root / 'events.ndjson', f.root / 'retained'
    events.write_text('{"sequence":1,"kind":"stopped"}\n')
    output.mkdir()
    close_family = Mock()
    monkeypatch.setattr(capture_process, 'stop_owned_process', close_family)
    monkeypatch.setattr(reader, 'shutdown_owned_nvda', Mock(
        side_effect=AssertionError('An already-retired reader received a second quit')))
    sampler = SimpleNamespace(collect=Mock())
    monkeypatch.setenv('RES08_TEST_LOCATION', 'temporary')
    try:
        reader.finish_owned_reader(f.process, f.native, events, f.report, output,
            {'RES08_TEST_LOCATION': 'original'}, primary, sampler=sampler)
    finally:
        assert os.environ['RES08_TEST_LOCATION'] == 'original'
        assert (output / 'nvda-events.ndjson').read_bytes() == events.read_bytes()
        close_family.assert_called_once_with(f.process)
        sampler.collect.assert_called_once_with()
        reader.shutdown_owned_nvda.assert_not_called()


def test_gui_dispatch_remains_live_until_owned_exit_and_native_frame_retirement(lifetime, monkeypatch):
    f = lifetime
    retire(f)
    assert f.state.worker != get_ident()
    assert f.actions[0] == 'live audio session observation'
    assert 'GUI dispatched outstanding accessibility call' in f.actions
    assert f.actions[-1] == 'frame close after normal reader exit'
    assert not f.state.live and f.state.top is None
    assert f.report['nvda_shutdown']['status'] == 'PASS'
    assert f.report['nvda_shutdown']['exit_code'] == 0
    assert f.report['nvda_shutdown']['forced_termination'] is False
    assert f.report['nvda_shutdown_dispatch'] == 'native_main_loop'
    assert f.report['desktop_retirement']['main_loop_running'] is True
    finish(f, monkeypatch)
    reader.observe_owned_audio.assert_called_once()
    assert f.report['audio_session_diagnostics']['before_shutdown']['status'] == 'OBSERVED_WHILE_ALIVE'
    assert f.report['checks'] == ['only the owned NVDA process shut down normally']


def test_nonzero_native_exit_remains_failure_and_records_numeric_code(lifetime):
    f = lifetime
    f.state.exit_code = 0xC0000005
    with pytest.raises(AssertionError, match='successfully'):
        retire(f)
    assert f.state.live and not f.frame._closing
    assert f.report['nvda_shutdown']['status'] == 'FAIL'
    assert f.report['nvda_shutdown']['exit_code'] == 0xC0000005
    assert f.report['nvda_shutdown']['forced_termination'] is False
    assert 'desktop_retirement' not in f.report


def completed_retirement_fixture(f, monkeypatch):
    """Settle the synthetic worker before its delayed GUI callback arrives."""
    clock = [0.0]
    future = SimpleNamespace(done=lambda: True, result=lambda: None)

    def submit(function, process, native, observation):
        assert function is reader.shutdown_owned_nvda and process is f.process
        observation.update(status='PASS', owned_pid=process.pid,
                           forced_termination=False, exit_code=0)
        process.returncode = 0
        return future

    monkeypatch.setattr(f.frame.executor, 'submit', submit)
    monkeypatch.setattr(route, 'monotonic', lambda: clock[0])
    later = f.wx.CallLater

    def callbacks_at(*times):
        planned = iter(times)

        def delayed(milliseconds, callback):
            when = next(planned)

            def dispatch():
                clock[0] = when
                callback()

            later(milliseconds, dispatch)

        f.wx.CallLater = delayed

    return clock, future, callbacks_at


@pytest.mark.parametrize('callback_time', [27.0, 28.0])
def test_completed_shutdown_cannot_pass_at_or_after_its_dispatch_deadline(
        lifetime, monkeypatch, callback_time):
    f = lifetime
    _, future, callbacks_at = completed_retirement_fixture(f, monkeypatch)
    future.done = Mock(return_value=True)
    callbacks_at(callback_time)
    with pytest.raises(AssertionError, match='Native retirement timed out: owned NVDA shutdown'):
        retire(f)
    future.done.assert_not_called()
    assert not f.frame._closing and 'desktop_retirement' not in f.report


def test_completed_predicate_cannot_cross_the_shutdown_deadline(lifetime, monkeypatch):
    f = lifetime
    clock, future, callbacks_at = completed_retirement_fixture(f, monkeypatch)

    def ready_too_late():
        clock[0] = 28.0
        return True

    future.done = ready_too_late
    callbacks_at(26.0)
    with pytest.raises(AssertionError, match='Native retirement timed out: owned NVDA shutdown'):
        retire(f)
    assert not f.frame._closing and 'desktop_retirement' not in f.report


def test_destroyed_frame_cannot_pass_after_its_retirement_deadline(lifetime, monkeypatch):
    f = lifetime
    _, _, callbacks_at = completed_retirement_fixture(f, monkeypatch)
    callbacks_at(1.0, 22.0)
    with pytest.raises(AssertionError, match='Native retirement timed out: desktop completed'):
        retire(f)
    assert not f.state.live and 'desktop_retirement' not in f.report


def test_final_success_cannot_cross_the_retirement_deadline(lifetime, monkeypatch):
    f = lifetime
    clock, _, callbacks_at = completed_retirement_fixture(f, monkeypatch)
    callbacks_at(1.0, 20.0)

    def checked_too_late():
        clock[0] = 22.0
        return False

    f.gui.GetExitOnFrameDelete = checked_too_late
    with pytest.raises(AssertionError, match='Native retirement timed out: desktop completed'):
        retire(f)
    assert not f.state.live and not f.state.running


@pytest.mark.parametrize('fault', ['status', 'pid', 'forced', 'receipt-exit', 'actual-exit',
                                  'dispatcher', 'destroyed', 'progress', 'timer',
                                  'native-loop', 'auto-exit', 'initiation', 'live-hwnd'])
def test_prior_retirement_requires_complete_exact_receipt_before_cleanup(lifetime, monkeypatch, fault):
    f = lifetime
    retire(f)
    shutdown, desktop = f.report['nvda_shutdown'], f.report['desktop_retirement']
    if fault == 'status':
        shutdown['status'] = 'FAIL'
    elif fault == 'pid':
        shutdown['owned_pid'] += 1
    elif fault == 'forced':
        shutdown['forced_termination'] = True
    elif fault == 'receipt-exit':
        shutdown['exit_code'] = 1
    elif fault == 'actual-exit':
        f.process.returncode = 1
    elif fault == 'dispatcher':
        f.report['nvda_shutdown_dispatch'] = 'stopped'
    elif fault == 'destroyed':
        desktop['destroyed'] = False
    elif fault == 'progress':
        desktop['progress_closed'] = False
    elif fault == 'timer':
        desktop['progress_timer_stopped'] = False
    elif fault == 'native-loop':
        desktop['main_loop_running'] = False
    elif fault == 'auto-exit':
        desktop['exit_on_frame_delete'] = True
    elif fault == 'initiation':
        desktop['initiation'] = 'forced destroy'
    elif fault == 'live-hwnd':
        f.state.live = True
    with pytest.raises(AssertionError, match='exact live-dispatch retirement'):
        finish(f, monkeypatch)
    assert not f.report['checks']


def test_primary_failure_survives_retirement_refusal_and_all_remaining_cleanup(lifetime, monkeypatch):
    f = lifetime
    retire(f)
    f.report['nvda_shutdown']['forced_termination'] = True
    primary = RuntimeError('Original native scenario failure')
    finish(f, monkeypatch, primary=primary)
    assert 'exact live-dispatch retirement' in ' '.join(primary.__notes__)
    assert f.report['cleanup_errors'] and not f.report['checks']


def test_route_cleanup_after_reader_exit_keeps_primary_and_closes_every_resource():
    actions, result = [], {}
    primary = AssertionError('Owned NVDA did not shut down successfully')
    window = SimpleNamespace(closed=False)

    def close_window():
        actions.append('window')
        window.closed = True

    window.close = close_window
    player = SimpleNamespace(close=Mock(side_effect=OSError('Player close failed')))
    frame = SimpleNamespace(GetHandle=lambda: 12345,
                            Close=lambda: actions.append('frame'))
    native = SimpleNamespace(IsWindow=lambda hwnd: False)

    def dispatch_only(predicate, seconds=10):
        actions.append('GUI cleanup dispatch')
        return predicate()

    route.close_route_resources(window, player, frame, native, dispatch_only, result, primary)
    assert actions == ['window', 'GUI cleanup dispatch', 'frame', 'GUI cleanup dispatch']
    player.close.assert_called_once()
    assert 'Player close failed' in ' '.join(primary.__notes__)
    assert result['cleanup_errors'] == ['OSError: Player close failed']


def test_route_cleanup_failure_cannot_turn_an_otherwise_successful_route_green():
    result = {}
    failure = OSError('Player close failed')
    player = SimpleNamespace(close=Mock(side_effect=failure))
    with pytest.raises(OSError) as caught:
        route.close_route_resources(None, player, None, None, None, result)
    assert caught.value is failure
    assert result['cleanup_errors'] == ['OSError: Player close failed']
