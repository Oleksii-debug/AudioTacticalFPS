"""Actual current source A–B, sleep and independent playback controls on Windows.

The installed current SpeechSession, WavePlayer, Desktop and live-reading
executor are used. Native controls/keys and selected SAPI synthesis are real.
Only PCM device progress and a hold after a genuine completed result are
controlled. No physical output, voice quality, NVDA or picker claim is made.
"""
import argparse
from dataclasses import replace
import faulthandler
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
from tempfile import mkdtemp
from time import monotonic, sleep
from types import SimpleNamespace as N
import traceback


def _helper():
    path = Path(__file__).with_name('windows_speech_preparation_smoke.py')
    spec = importlib.util.spec_from_file_location('_current_live_owned_modals', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps(dict(result='NOT_RUN', reason='Actual native Windows is required.')), flush=True)
        return 77
    if not args.native_child:
        from carr_library.audio.capture_types import AudioBudget
        from carr_library.audio.capture_process import run_process
        result = run_process(
            [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()), '--native-child'],
            budget=AudioBudget(timeout=360, max_log_bytes=2 * 1024 * 1024),
            owned_tree=True, allow_failure=True)
        sys.stdout.write(result.stdout.decode('utf-8', errors='replace')); sys.stdout.flush()
        sys.stderr.write(result.stderr.decode('utf-8', errors='replace')); sys.stderr.flush()
        return result.returncode
    faulthandler.dump_traceback_later(330, exit=True)
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    try:
        return _native()
    finally:
        try:
            if runtime is not None:
                runtime.close()
        finally:
            faulthandler.cancel_dump_traceback_later()


def _native():
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library import application, backup_files
    from carr_library.ingest import retained_assets
    from carr_library.reader import live_speech, reading_desk, reading_state
    from carr_library.ui import desktop_app, live_reading, operation_progress, reader_appearance
    from carr_library.audio import (engines, player, playback, playback_processing,
                                    capture_process, capture_types, jobs, ffmpeg, cleanup)
    from carr_library.operations import ResourceBroker

    helpers = _helper()
    modules = (application, backup_files, retained_assets, live_speech, reading_desk,
        reading_state, desktop_app, live_reading, operation_progress, reader_appearance,
        engines, player, playback, playback_processing, capture_process, capture_types,
        jobs, ffmpeg, cleanup)
    identities = helpers._installed_sources(*modules)
    scripts = tuple(Path(__file__).with_name(name).resolve(strict=True) for name in (
        Path(__file__).name, 'windows_speech_preparation_smoke.py'))
    script_hashes = {str(path): sha256(path.read_bytes()).hexdigest() for path in scripts}
    checks, criteria, errors, readers, renderings, deaths = [], [], [], [], [], []
    frame = timer = failure_handler = None
    state = N(view=None, returned=True, waiting=None, description='', entered=False,
              finished=False, started=monotonic(), queue_view=None, queued=[], queue_replayed=False)
    hold = N(view=None, ready=threading.Event(), release=threading.Event(), result=None)
    hold.release.set()
    original_render = live_speech.SpeechSession.render_next
    original_call_after = wx.CallAfter

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def criterion(label, condition):
        check(label, condition)
        criteria.append(label)

    def failed(detail):
        errors.append(detail)
        print('FAIL: current live range\n' + detail, file=sys.stderr, flush=True)

    def release_queued():
        state.queue_view = None
        if not state.queue_replayed:
            for action, args, options in state.queued:
                original_call_after(action, *args, **options)
            state.queue_replayed = True

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            detail = traceback.format_exc()
            if failure_handler is not None:
                failure_handler(detail)
            else:
                failed(detail)
                hold.release.set()
                release_queued()
                if timer is not None:
                    timer.Stop()
                abort.request()
            return True

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = wintypes.HWND

    def inside(peer, ancestor):
        for _ in range(64):
            if peer is None or not peer:
                return False
            if peer is ancestor:
                return True
            peer = peer.GetParent()
        raise ValueError('Native owner chain exceeds its bound.')

    def owners():
        windows = tuple(wx.GetTopLevelWindows())
        if len(windows) > 256:
            raise ValueError('Native owner inventory exceeds its bound.')
        modals = [peer for peer in windows if peer and isinstance(peer, wx.Dialog) and peer.IsModal()
                  and frame and inside(peer, frame)]
        hidden = [peer for peer in modals if not peer.IsShown()]
        if hidden:
            chosen = hidden[0]
        elif modals:
            focused = wx.Window.FindFocus()
            top = wx.GetTopLevelParent(focused) if focused else None
            active = [peer for peer in modals if peer.IsEnabled()]
            chosen = next((peer for peer in active if peer is top), None)
            if chosen is None:
                if len(active) != 1:
                    raise RuntimeError('The current owned modal is still returning.')
                chosen = active[0]
        else:
            return ()
        owner = next((item for item in readers if item.dialog is chosen), None)
        return (N(dialog=chosen, close=(owner.close if owner is not None
                  else lambda value=chosen: value.EndModal(wx.ID_CANCEL))),)

    abort = helpers._OwnedModalAbort(wx, gui, owners, failed)

    def select_failure(value):
        nonlocal failure_handler
        failure_handler = value
    helpers._nested_modal_failure_acceptance(wx, gui, check, select_failure)

    def pump(predicate, message, seconds=8):
        deadline = monotonic() + seconds
        while not predicate():
            if errors:
                raise RuntimeError('A native callback failed.')
            if monotonic() >= deadline:
                raise TimeoutError(message)
            gui.Yield()
            sleep(.01)

    def focus(control):
        check('named control is alive, shown and enabled',
              bool(control) and control.IsShownOnScreen() and control.IsEnabled() and bool(control.GetName()))
        parent = control.GetParent()
        if isinstance(parent, wx.ScrolledWindow):
            logical = parent.CalcUnscrolledPosition(control.GetPosition())
            step = parent.GetScrollPixelsPerUnit()[1]
            if step:
                parent.Scroll(-1, max(0, (logical.y - 12) // step))
        top = wx.GetTopLevelParent(control)
        top.Raise()
        user32.SetForegroundWindow(top.GetHandle())
        control.SetFocus()
        pump(lambda: wx.Window.FindFocus() is control and user32.GetForegroundWindow() == top.GetHandle()
             and control.GetParent().GetClientRect().Contains(control.GetRect()),
             'The complete named control did not receive visible foreground focus.')

    def key(code, modifiers=()):
        pressed = []
        try:
            for modifier in modifiers:
                check('native modifier down', simulator.KeyDown(modifier))
                pressed.append(modifier)
            check('native key down', simulator.KeyDown(code))
            pressed.append(code)
            sleep(.015)
        finally:
            for code in reversed(pressed):
                check('native key released', simulator.KeyUp(code))

    def press(control):
        focus(control)
        key(wx.WXK_SPACE)

    def choose(control, index):
        focus(control)
        top = wx.GetTopLevelParent(control)
        key(wx.WXK_HOME)
        for _ in range(index):
            key(wx.WXK_DOWN)
        key(wx.WXK_TAB)
        pump(lambda: control.GetSelection() == index and wx.Window.FindFocus() is not control
             and wx.Window.FindFocus() and wx.GetTopLevelParent(wx.Window.FindFocus()) is top,
             'The actual choice and queued Tab event did not settle.')

    def enter(control, value):
        focus(control)
        top = wx.GetTopLevelParent(control)
        key(ord('A'), (wx.WXK_CONTROL,))
        check('native ASCII typing accepted', simulator.Text(value.encode('ascii')))
        key(wx.WXK_TAB)
        pump(lambda: control.GetValue() == value and wx.Window.FindFocus() is not control
             and wx.Window.FindFocus() and wx.GetTopLevelParent(wx.Window.FindFocus()) is top,
             'The actual numeric value and queued Tab event did not settle.')

    def waiting(predicate, message, seconds=25):
        return predicate, message, monotonic() + seconds

    class ControlledPCM:
        """Disclosed output-device state, holding the actual selected PCM file."""
        def __init__(self):
            self.stream = None
            self.value = playback.PlaybackStatus()
            self.opened, self.closed_streams = [], []
            self.resume_count = 0
            self.closed = False

        def play(self, path, *, start_seconds=0, end_seconds=None, device_id=None):
            self.stop()
            info = ffmpeg.wav_info(path)
            self.stream = Path(path).open('rb')
            self.opened.append(Path(path))
            self.value = playback.PlaybackStatus(state='playing', path=str(path),
                position_frames=round(start_seconds * info.rate), total_frames=info.frames,
                sample_rate=info.rate, channels=info.channels, device_id=device_id,
                device_name='CONTROLLED_PCM_TEST_DEVICE', position_accuracy='controlled_fixture')
            self.closed = False

        def status(self):
            return self.value

        def pause(self):
            assert self.value.state == 'playing' and self.stream is not None
            self.value = replace(self.value, state='paused')

        def resume(self):
            assert self.value.state == 'paused' and self.stream is not None
            self.resume_count += 1
            self.value = replace(self.value, state='playing')

        def stop(self):
            if self.stream is not None:
                assert Path(self.value.path).is_file(), 'PCM disappeared before the actual device handle closed.'
                self.stream.close()
                self.closed_streams.append(self.stream)
                self.stream = None
            self.value = replace(self.value, state='stopped', position_frames=0)

        def complete(self):
            assert self.value.state == 'playing' and self.stream is not None
            # Drain the real fixture handle before exposing the controlled EOF.
            self.stream.read()
            self.stream.close()
            self.closed_streams.append(self.stream)
            self.stream = None
            self.value = replace(self.value, state='completed', position_frames=self.value.total_frames)

        def close(self):
            self.stop()
            self.closed = True

    def rendered(session):
        result = original_render(session)
        if result is not None:
            renderings.append((session, session.navigation_status().pass_number, result,
                               session.text[result.selection.start:result.selection.end]))
        if hold.view is not None and hold.view.session is session and result is not None:
            hold.result = result
            hold.ready.set()
            if not hold.release.wait(25):
                raise TimeoutError('The genuine live-reading result hold was not released.')
        return result

    def call_after(action, *args, **options):
        view = state.queue_view
        cells = getattr(action, '__closure__', None) or ()
        captured = []
        for cell in cells:
            try:
                captured.append(cell.cell_contents)
            except ValueError:
                pass
        if (view is not None and getattr(action, '__name__', '') == 'apply'
                and threading.current_thread().name.startswith('live-reading')
                and any(value is view for value in captured)):
            state.queued.append((action, args, options))
            return None
        return original_call_after(action, *args, **options)

    raw_root = Path(mkdtemp(prefix='resonance-current-live-range-'))
    raw_stat = raw_root.lstat()
    root = backup_files.local_path(raw_root, exists=True)
    check('authored canonical root retains its actual directory identity',
          (raw_stat.st_dev, raw_stat.st_ino) == (root.stat().st_dev, root.stat().st_ino))
    library = application.LibraryApp(root / 'private-library')
    workspace = library.create_workspace('Native current source A-B')
    original = 'Prefix 😀.\r\nFirst source sentence.\r\nSecond source sentence!\r\nSuffix Ї.'
    imported = library.add_text(workspace, 'Actual source range', original)
    desk = reading_desk.ReadingDesk(library, workspace, imported['edition'])
    page = desk.page(1)
    asset = library.assets.resolve(imported['asset'])
    original_bytes = asset.read_bytes()
    first, last = original.index('First'), original.index('Suffix')
    check('actual source retains authored Unicode and CRLF bytes', page.raw_text == original)
    registry = engines.VoiceRegistry((engines.SAPI5Engine(),))
    frame = desktop_app.DesktopFrame(library)
    frame.SetSize((1180, 980))
    frame.Show()
    gui.SetTopWindow(frame)
    desktop_executor = frame.executor
    live_speech.SpeechSession.render_next = rendered
    wx.CallAfter = call_after

    def source_guard():
        if frame.library is not library or frame._closing:
            raise InterruptedError('The actual Desktop source owner changed.')

    def source_loader(ordinal, cancelled):
        if cancelled():
            raise InterruptedError('Actual source reading cancelled.')
        value = desk.page(ordinal)
        if cancelled():
            raise InterruptedError('Actual source reading cancelled.')
        return value

    def opened(view):
        state.view = view
        view.dialog.SetSize((1050, 920))
        view.dialog.Layout()
        view.player.native.close()
        view.probe_pcm = ControlledPCM()
        view.player.native = view.probe_pcm
        readers.append(view)
        native_id = view.dialog.GetId()
        def destroyed(event):
            if event.GetId() == native_id:
                deaths.append(native_id)
            event.Skip()
        view.dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)

    def open_reader():
        check('previous actual modal has returned', state.returned)
        state.view, state.returned = None, False
        def launch():
            try:
                live_reading.show_live_reader(frame, library.root, original, title='Current source A-B',
                    cursor=0, location=page.location, guard=source_guard, source_loader=source_loader,
                    ordinal=page.ordinal, total=page.total, registry=registry, on_ready=opened)
            finally:
                state.returned = True
        wx.CallAfter(launch)

    def loaded():
        return state.view is not None and state.view.dialog and state.view.dialog.IsModal()

    def configure():
        view = state.view
        press(view.controls['voices'])
        yield waiting(lambda: view.future is None and bool(view.voice_rows), 'Actual local voice discovery did not finish.')
        eligible = [index for index, voice in enumerate(view.voice_rows)
                    if voice.available and any(code.casefold().split('-')[0] == 'en' for code in voice.languages)]
        check('actual installed English SAPI voice requires explicit selection',
              eligible and view.voice.GetSelection() == wx.NOT_FOUND)
        choose(view.voice, eligible[0])
        enter(view.language, next(code for code in view.voice_rows[eligible[0]].languages
                                 if code.casefold().split('-')[0] == 'en'))
        enter(view.playback_speed, '1.25')
        enter(view.playback_pitch, '2')
        enter(view.playback_volume, '0.6')
        enter(view.playback_pan, '-0.25')
        check('voice-native and independent playback controls remain distinct',
              not view.pitch.IsEnabled() and view.playback_pitch.IsEnabled())
        choose(view.mode, view.modes.index('page'))

    def mark_range():
        view = state.view
        focus(view.text)
        key(wx.WXK_HOME, (wx.WXK_CONTROL,))
        key(wx.WXK_DOWN)
        key(wx.WXK_HOME)
        pump(lambda: live_reading.selected_source_offsets(view.text, original) == (first, first),
             'The actual Unicode-aware keyboard caret did not reach A.')
        press(view.controls['mark_a'])
        yield waiting(lambda: view.range_a == first and view.range_b is None, 'Actual A handler did not settle.')
        focus(view.text)
        key(wx.WXK_END, (wx.WXK_CONTROL,))
        key(wx.WXK_HOME)
        pump(lambda: live_reading.selected_source_offsets(view.text, original) == (last, last),
             'The actual Unicode-aware keyboard caret did not reach B.')
        press(view.controls['mark_b'])
        yield waiting(lambda: view.range_b == last and view.controls['repeat'].IsEnabled(),
                      'Actual B handler did not settle.')

    def idle(view):
        return view.future is None and view.session is None and not view.cleanup_pending

    def unchanged():
        return asset.read_bytes() == original_bytes and desk.page(1).raw_text == original

    def close_reader(view):
        press(view.controls['close'])
        yield waiting(lambda: state.returned and view.closed and not view.dialog
                      and deaths.count(view._native_id) == 1,
                      'The actual live reader did not close its one native peer.', 20)
        check('actual reader executor and output are closed', view.executor._shutdown and view.probe_pcm.closed)

    def scenario():
        open_reader()
        yield waiting(loaded, 'The current source live reader did not open.')
        view = state.view
        owner_executor, owner_player = view.executor, view.player
        criterion('current_named_native_source_controls',
                  set(view.controls) == {'voices', 'read', 'prepare', 'play', 'pause', 'stop', 'seek',
                    'mark_a', 'mark_b', 'repeat', 'sleep', 'resume', 'where', 'close'}
                  and not view.text.IsEditable() and view.native_alive)
        yield from configure()
        yield from mark_range()
        criterion('native_unicode_source_endpoints', (view.range_a, view.range_b) == (first, last))
        press(view.controls['repeat'])
        yield waiting(lambda: view.future is None and view.playing and view.session is not None
                      and view.session.current is not None, 'Actual first repeated SAPI excerpt did not start.')
        session = view.session
        first_excerpt = session.current
        prepared = session._prepared_playback
        criterion('actual_selected_sapi_and_independent_playback',
                  first_excerpt.frames > 0 and prepared is not None
                  and prepared.audio != first_excerpt.path
                  and prepared.source_sha256 == first_excerpt.sha256
                  and prepared.audio_frames == round(first_excerpt.frames / 1.25)
                  and view.probe_pcm.opened[-1] == prepared.audio
                  and session.source_time_accuracy == 'estimated_after_time_stretch')
        view.probe_pcm.complete()
        yield waiting(lambda: view.future is None and view.playing and session.current is not None
                      and session.current is not first_excerpt, 'The actual second source chunk did not start.')
        second_excerpt = session.current
        check('first actual chunk released before second playback', not first_excerpt.path.exists())
        view.probe_pcm.complete()
        yield waiting(lambda: view.future is None and view.playing
                      and session.navigation_status().pass_number == 2,
                      'The same current source owner did not begin its second pass.')
        rows = [row for row in renderings if row[0] is session]
        criterion('two_source_chunks_repeat_on_same_owner',
                  len(rows) == 3 and [row[1] for row in rows] == [1, 1, 2]
                  and [row[3] for row in rows] == [
                    'First source sentence.', 'Second source sentence!', 'First source sentence.']
                  and all(first <= row[2].selection.start < row[2].selection.end <= last for row in rows)
                  and view.session is session and view.executor is owner_executor and view.player is owner_player
                  and not second_excerpt.path.exists())
        press(view.controls['pause'])
        yield waiting(lambda: view.probe_pcm.status().state == 'paused', 'Actual Pause did not reach the selected device.')
        paused_cursor, paused_excerpt = session.cursor, session.current
        enter(view.sleep_seconds, '1')
        press(view.controls['sleep'])
        yield waiting(lambda: view.sleep_deadline is not None and session.navigation_status().sleep_remaining is not None,
                      'The current sleep deadline was not admitted.')
        yield waiting(lambda: view.sleep_expired and idle(view), 'Paused reading did not stop at its monotonic deadline.')
        criterion('paused_sleep_drains_same_owner',
                  session.closed and session.cursor == paused_cursor and not session.repeat
                  and not paused_excerpt.path.exists() and not session.directory.exists()
                  and view.probe_pcm.stream is None and view.probe_pcm.resume_count == 0
                  and ResourceBroker.for_app(library.root).snapshot()['leases'] == [])
        enter(view.sleep_seconds, '0')
        press(view.controls['sleep'])
        yield waiting(lambda: view.sleep_deadline is None and not view.sleep_expired, 'Sleep disable did not settle.')
        press(view.controls['prepare'])
        yield waiting(lambda: view.future is None and view.session is not None and view.session.current is not None,
                      'An ordinary real preparation did not finish.')
        ordinary = view.session
        criterion('ordinary_read_does_not_inherit_repeat',
                  not ordinary.repeat and ordinary.navigation_status().pass_number == 1
                  and not view.playing and view.executor is owner_executor and view.player is owner_player)
        press(view.controls['stop'])
        yield waiting(lambda: idle(view), 'Ordinary current preparation did not release.')
        hold.view, hold.result = view, None
        hold.ready.clear(); hold.release.clear()
        press(view.controls['prepare'])
        yield waiting(hold.ready.is_set, 'The genuine current result was not held.')
        held_session, held_future, held_result = view.session, view.future, hold.result
        check('held result is genuine and its existing worker remains active',
              held_result is held_session.current and held_result.path.is_file() and not held_future.done())
        enter(view.sleep_seconds, '1')
        press(view.controls['sleep'])
        yield waiting(lambda: view.sleep_expired and view.cancelled.is_set(),
                      'Sleep did not cancel the genuine outstanding operation.')
        check('sleep retains the current future and PCM until the owner returns',
              view.future is held_future and not held_future.done() and held_result.path.exists())
        hold.view = None
        hold.release.set()
        yield waiting(lambda: idle(view), 'The held current operation did not drain after its deadline.')
        criterion('sleep_during_genuine_preparation_retains_cleanup',
                  held_session.closed and held_future.done() and not held_result.path.exists()
                  and not held_session.directory.exists() and view.probe_pcm.stream is None)
        enter(view.sleep_seconds, '0')
        press(view.controls['sleep'])
        yield waiting(lambda: not view.sleep_expired, 'The actual sleep reset did not settle.')
        hold.view, hold.result = view, None
        hold.ready.clear(); hold.release.clear()
        press(view.controls['prepare'])
        yield waiting(hold.ready.is_set, 'The actual Stop scenario did not obtain a genuine result.')
        stopped_session, stopped_future, stopped_result = view.session, view.future, hold.result
        press(view.controls['stop'])
        yield waiting(view.cancelled.is_set, 'The actual Stop button was not acknowledged.')
        check('Stop has not released a still-running genuine worker result',
              not stopped_future.done() and stopped_result.path.exists())
        hold.view = None
        hold.release.set()
        yield waiting(lambda: idle(view), 'The genuine Stop scenario did not settle.')
        criterion('native_stop_acknowledges_and_drains_real_work',
                  stopped_session.closed and stopped_future.done() and not stopped_result.path.exists()
                  and ResourceBroker.for_app(library.root).snapshot()['leases'] == [])
        yield from close_reader(view)
        open_reader()
        yield waiting(loaded, 'The fresh source reader did not open.')
        view = state.view
        yield from configure()
        state.queue_view = view
        press(view.controls['prepare'])
        yield waiting(lambda: len(state.queued) == 1 and view.future is not None and view.future.done(),
                      'The actual completed worker callback was not captured.')
        dead_session, dead_future = view.session, view.future
        dead_result = dead_future.result()
        check('queued result came from the genuine current producer',
              dead_result is dead_session.current and dead_result.path.is_file())
        view.dialog.Destroy()
        yield waiting(lambda: state.returned and not view.native_alive and not view.dialog
                      and deaths.count(view._native_id) == 1 and view.closed
                      and view._native_cleanup is not None and view._native_cleanup.quiescent,
                      'Direct native death did not retain and settle the actual owner.', 20)
        criterion('direct_native_death_retains_current_owner',
                  dead_session.closed and dead_future.done() and not dead_result.path.exists()
                  and not dead_session.directory.exists() and view.probe_pcm.closed
                  and view.executor._shutdown and not view.timer.IsRunning())
        state.queue_view = None
        for action, args, options in state.queued:
            action(*args, **options)
        state.queue_replayed = True
        criterion('genuine_late_callback_has_no_dead_peer_grant',
                  len(state.queued) == 1 and view.closed and view.session is None
                  and view.future is None and not errors)
        criterion('original_source_and_all_current_owners_remain_exact',
                  unchanged() and all(item.closed and item.executor._shutdown for item in readers)
                  and len(deaths) == len(readers) == 2 and frame.executor is desktop_executor
                  and ResourceBroker.for_app(library.root).snapshot()['leases'] == [])
        state.finished = True

    sequence = scenario()
    timer = wx.Timer(gui)

    def drive(event=None):
        if state.entered or state.finished:
            return
        state.entered = True
        try:
            if monotonic() - state.started > 270:
                raise TimeoutError('The current live range scenario exceeded its finite bound.')
            if state.waiting is not None:
                predicate, state.description, deadline = state.waiting
                if not predicate():
                    if monotonic() > deadline:
                        raise TimeoutError(state.description)
                    return
                state.waiting = None
            try:
                state.waiting = next(sequence)
            except StopIteration:
                if not state.finished:
                    raise AssertionError('The current live scenario ended before its final proof.')
                timer.Stop()
                gui.ExitMainLoop()
        except (Exception, KeyboardInterrupt):
            failed(traceback.format_exc() + '\nWaiting: ' + state.description)
            timer.Stop()
            hold.release.set()
            release_queued()
            abort.request()
        finally:
            state.entered = False

    gui.Bind(wx.EVT_TIMER, drive, timer)
    successful = False
    try:
        timer.Start(30)
        gui.MainLoop()
        if errors or not state.finished:
            raise RuntimeError('Current live-range acceptance failed; see retained diagnostics.')
        check('all actual installed modules remain byte-identical', helpers._installed_sources(*modules) == identities)
        check('actual probe and owned-modal helper remain byte-identical',
              {str(path): sha256(path.read_bytes()).hexdigest() for path in scripts} == script_hashes)
        successful = True
    finally:
        timer.Stop()
        timer.SetOwner(None)
        abort.stop()
        hold.release.set()
        release_queued()
        wx.CallAfter = original_call_after
        live_speech.SpeechSession.render_next = original_render
        for view in readers:
            if view.native_alive and not view.closed:
                view.close()
                deadline = monotonic() + 20
                while not view.closed:
                    if monotonic() >= deadline:
                        raise RuntimeError('The existing current reader refused final cleanup.')
                    gui.Yield()
                    sleep(.01)
            elif view._native_cleanup is not None:
                view._native_cleanup.close()
                if not view._native_cleanup.quiescent_event.wait(20):
                    raise RuntimeError('The retained current reader owner remains pending.')
            view.executor.shutdown(wait=True, cancel_futures=False)
            if view.dialog:
                view.dialog.Destroy()
        frame._closing = True
        frame.cancel_event.set()
        desktop_executor.shutdown(wait=True, cancel_futures=False)
        close_search = getattr(library, 'close_search', None)
        if close_search is not None and not close_search():
            raise RuntimeError('The actual search owner did not confirm closure.')
        frame.operation_progress.close()
        frame.Destroy()
        gui.Yield()
        if successful:
            import shutil
            shutil.rmtree(root)
        else:
            print('RETAINED_FAILED_NATIVE_FIXTURE ' + str(root), file=sys.stderr, flush=True)
    print(json.dumps(dict(result='PASS', checks=criteria, native_key_checks=len(checks),
        source_identity=identities, script_identity=script_hashes,
        actual_sapi='PASS', actual_independent_playback_processing='PASS',
        native_keyboard_automation='PASS', source_ranges='PASS', monotonic_sleep='PASS',
        physical_audio='NOT_RUN', voice_quality='NOT_RUN', NVDA='NOT_RUN',
        controlled_seams=['authored imported text', 'PCM device progress with real file handle',
                          'hold after genuine current result', 'hold genuine queued completion']),
        ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
