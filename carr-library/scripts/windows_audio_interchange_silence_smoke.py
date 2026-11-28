"""Actual current Studio silence controls and measured CUE/LRC outputs on Windows.

Uses the real Desktop Audio menu, saved-project chooser, current Studio worker,
PublicationService, resource broker and FFmpeg-produced master. Synthetic
constant PCM and its enumerated fixture voice are disclosed; no speech quality,
physical audio, native file-picker or NVDA acceptance is claimed.
"""
import argparse
from contextlib import contextmanager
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
import wave


def _helper():
    path = Path(__file__).with_name('windows_speech_preparation_smoke.py')
    spec = importlib.util.spec_from_file_location('_current_audio_owned_modals', path)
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
    from carr_library import application, backup_files, native_file_metadata
    from carr_library.ui import desktop_app, audio_studio, operation_progress
    from carr_library.audio import (production, publishing, interchange, silence, models,
        jobs, managed, backup, runtime, ffmpeg, engines, player, capture_process, capture_types, cleanup)
    from carr_library.operations import broker as broker_module, models as resource_models

    helpers = _helper()
    modules = (application, backup_files, native_file_metadata, desktop_app, audio_studio,
        operation_progress, production, publishing, interchange, silence, models, jobs,
        managed, backup, runtime, ffmpeg, engines, player, capture_process, capture_types,
        cleanup, broker_module, resource_models)
    identities = helpers._installed_sources(*modules)
    scripts = tuple(Path(__file__).with_name(name).resolve(strict=True) for name in (
        Path(__file__).name, 'windows_speech_preparation_smoke.py'))
    script_hashes = {str(path): sha256(path.read_bytes()).hexdigest() for path in scripts}
    checks, criteria, errors, views, inspected, callbacks, playback_calls = [], [], [], [], [], [], []
    frame = timer = failure_handler = None
    state = N(view=None, returned=True, waiting=None, description='', entered=False,
              finished=False, started=monotonic(), deaths=[], menu_open=[], menu_highlight=[])
    hold = N(mode=None, ready=threading.Event(), release=threading.Event(), result=None)
    hold.release.set()
    original_measure = silence.measure_pcm_silence
    original_inspect = audio_studio.StudioController.inspect_silence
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
        print('FAIL: current Studio silence/interchange\n' + detail, file=sys.stderr, flush=True)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            detail = traceback.format_exc()
            if failure_handler is not None:
                failure_handler(detail)
            else:
                failed(detail)
                hold.release.set()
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
        return (N(dialog=chosen, close=lambda value=chosen: value.EndModal(wx.ID_CANCEL)),)

    abort = helpers._OwnedModalAbort(wx, gui, owners, failed)
    def select_failure_handler(value):
        nonlocal failure_handler
        failure_handler = value
    helpers._nested_modal_failure_acceptance(wx, gui, check, select_failure_handler)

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
        check('named control is alive, visible and enabled',
              bool(control) and control.IsShownOnScreen() and control.IsEnabled() and bool(control.GetName()))
        top = wx.GetTopLevelParent(control)
        top.Raise()
        user32.SetForegroundWindow(top.GetHandle())
        control.SetFocus()
        pump(lambda: wx.Window.FindFocus() is control and user32.GetForegroundWindow() == top.GetHandle()
             and control.GetParent().GetClientRect().Contains(control.GetRect()),
             'The complete named control did not receive visible foreground focus.')

    def raw_key(code, modifiers=()):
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
        raw_key(wx.WXK_SPACE)

    def enter(control, value):
        focus(control)
        top = wx.GetTopLevelParent(control)
        raw_key(ord('A'), (wx.WXK_CONTROL,))
        check('native ASCII typing accepted', simulator.Text(value.encode('ascii')))
        raw_key(wx.WXK_TAB)
        pump(lambda: control.GetValue() == value and wx.Window.FindFocus() is not control
             and wx.Window.FindFocus() and wx.GetTopLevelParent(wx.Window.FindFocus()) is top,
             'Actual numeric typing and queued Tab did not settle.')

    def choose(control, index):
        focus(control)
        top = wx.GetTopLevelParent(control)
        raw_key(wx.WXK_HOME)
        for _ in range(index):
            raw_key(wx.WXK_DOWN)
        raw_key(wx.WXK_TAB)
        pump(lambda: control.GetSelection() == index and wx.Window.FindFocus() is not control
             and wx.Window.FindFocus() and wx.GetTopLevelParent(wx.Window.FindFocus()) is top,
             'Actual saved-project selection and queued Tab did not settle.')

    def waiting(predicate, message, seconds=20):
        return predicate, message, monotonic() + seconds

    def descendants(parent):
        result, pending = [], list(parent.GetChildren())
        while pending:
            if len(result) + len(pending) > 512:
                raise ValueError('The actual control tree exceeds its finite bound.')
            child = pending.pop(0)
            result.append(child)
            pending.extend(child.GetChildren())
        return result

    def button(parent, label):
        rows = [peer for peer in descendants(parent)
                if isinstance(peer, wx.Button) and peer.GetLabel() == label]
        check('one actual named button: ' + label, len(rows) == 1 and bool(rows[0].GetName()))
        return rows[0]

    def modal(title):
        rows = [peer for peer in wx.GetTopLevelWindows()
                if peer and isinstance(peer, wx.Dialog) and peer.IsModal()
                and peer.GetTitle() == title and inside(peer, frame)]
        if len(rows) > 1:
            raise AssertionError('The actual modal owner is ambiguous.')
        return rows[0] if rows else None

    class ConstantPCM:
        """An authored signal only; current synthesis assembly/FFmpeg remain real."""
        def __init__(self):
            self.calls = []
            self.allow = True
        def cache_identity(self, voice):
            return {'fixture': 'native-measured-interchange-pcm-v1', 'voice': voice}
        def voices(self, *, cancelled=lambda: False):
            if cancelled():
                raise InterruptedError('Fixture voice enumeration cancelled.')
            return ({'id': 'fixture:constant-pcm', 'name': 'Authored PCM fixture',
                     'languages': ('uk', 'sk'), 'engine': 'authored-pcm', 'available': True},)
        def synthesize(self, text, output, **kwargs):
            if not self.allow:
                raise AssertionError('Read-only inspection attempted to render new audio.')
            self.calls.append(text)
            with wave.open(str(output), 'wb') as stream:
                stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(b'\x00\x10' * 800)
            return output

    raw_root = Path(mkdtemp(prefix='carr-current-silence-native-'))
    raw_identity = raw_root.lstat()
    root = backup_files.local_path(raw_root, exists=True)
    current_identity = root.lstat()
    check('the authored root retains the actual ordinary directory identity',
          (raw_identity.st_dev, raw_identity.st_ino) == (current_identity.st_dev, current_identity.st_ino))
    library = application.LibraryApp(root / 'private-library')
    library.create_workspace('Native audio inspection fixture')
    selected_ffmpeg = runtime.resolve_ffmpeg()
    check('the provisioned current FFmpeg is a real local executable',
          selected_ffmpeg is not None and Path(selected_ffmpeg).is_file())
    ffmpeg_identity = (str(Path(selected_ffmpeg).resolve(strict=True)),
                       sha256(Path(selected_ffmpeg).read_bytes()).hexdigest())
    engine = ConstantPCM()
    initial = audio_studio.StudioController(private_root=library.root, registry=engine, ffmpeg=selected_ffmpeg)
    source = ('[output sample_rate=8000 stems=false]\n# First\n'
        'Narrator: Ahoj čitateľ.\n[pause 0.5]\n# Second\nNarrator: Привіт читачу.')
    initial.new(source, title='Native measured Unicode project', input_kind='script')
    initial.configure(voice='fixture:constant-pcm')
    saved = initial.save_in_library()
    completed = initial.render()
    engine.allow = False
    directory = Path(completed['output']).parent
    saved_bytes = saved.read_bytes()
    files = {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}
    plan_path = initial.output_dir / ('plan-' + completed['run_key'] + '.json')
    plan_bytes = plan_path.read_bytes()
    timeline = json.loads(files['timeline.json'])
    check('the genuine current render produced the expected authored frame graph',
          completed['status'] == 'complete' and completed['frames'] == 5600
          and len(engine.calls) == 2 and timeline['sample_rate'] == 8000)
    frame = desktop_app.DesktopFrame(library)
    frame.SetSize((1180, 980))
    frame.Show()
    gui.SetTopWindow(frame)
    desktop_executor = frame.executor
    original_factory = frame.audio_studio_actions.studio_factory

    def observe_factory(parent, controller):
        # Only the authored saved-project/voice selection is controlled. Opening,
        # rendering, receipt reading, the native chooser and all results are real.
        controller.registry, controller._owns_registry = engine, False
        controller.ffmpeg = Path(selected_ffmpeg)
        controller.open(saved)
        view = original_factory(parent, controller)
        view.dialog.SetSize((1160, 940))
        state.view, state.returned = view, False
        native_id = view.dialog.GetId()
        def destroyed(event):
            if event.GetId() == native_id:
                state.deaths.append(native_id)
            event.Skip()
        view.dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        views.append(view)
        submit = view.executor.submit
        view._probe_futures = []
        def observed_submit(*args, **kwargs):
            future = submit(*args, **kwargs)
            view._probe_futures.append(future)
            return future
        view.executor.submit = observed_submit
        actual_show = view.show
        def show():
            try:
                return actual_show()
            finally:
                state.returned = True
        view.show = show
        actual_play = view.playback.play
        def played(*args, **kwargs):
            playback_calls.append((args, kwargs))
            return actual_play(*args, **kwargs)
        view.playback.play = played
        return view
    frame.audio_studio_actions.studio_factory = observe_factory

    def observed_after(action, *args, **kwargs):
        if (threading.get_ident() != gui_thread
                and 'AudioStudioDialog._run.<locals>.complete.<locals>.apply'
                in getattr(action, '__qualname__', '')):
            callbacks.append((action, args, kwargs))
        return original_call_after(action, *args, **kwargs)
    gui_thread = threading.get_ident()
    wx.CallAfter = observed_after

    def measured(*args, **kwargs):
        if hold.mode != 'scan':
            return original_measure(*args, **kwargs)
        actual_progress = kwargs['progress']
        def progress(message):
            actual_progress(message)
            if message.startswith('Inspected '):
                hold.ready.set()
                if not hold.release.wait(30):
                    raise TimeoutError('The actual PCM scan hold was not released.')
        return original_measure(*args, **dict(kwargs, progress=progress))
    silence.measure_pcm_silence = measured

    def inspected_report(controller, **kwargs):
        report = original_inspect(controller, **kwargs)
        inspected.append(N(controller=controller, result=report, thread=threading.get_ident()))
        if hold.mode == 'completed':
            hold.result = report
            hold.ready.set()
            if not hold.release.wait(30):
                raise TimeoutError('The actual completed inspection hold was not released.')
        return report
    audio_studio.StudioController.inspect_silence = inspected_report

    def menu_opened(event):
        menu = event.GetMenu()
        state.menu_open.append(tuple(item.GetId() for item in menu.GetMenuItems()) if menu else None)
        event.Skip()
    def menu_highlighted(event):
        state.menu_highlight.append(event.GetId())
        event.Skip()
    frame.Bind(wx.EVT_MENU_OPEN, menu_opened)
    frame.Bind(wx.EVT_MENU_HIGHLIGHT, menu_highlighted)

    def open_studio():
        bar = frame.GetMenuBar()
        count = bar.GetMenuCount()
        check('native menu inventory is finite', 1 <= count <= 64)
        matches = [bar.GetMenu(index) for index in range(count)
                   if bar.GetMenuLabel(index).replace('&', '') == 'Audio']
        check('exactly one actual Audio menu exists', len(matches) == 1)
        menu = matches[0]
        items = list(menu.GetMenuItems())
        selected = [index for index, item in enumerate(items)
                    if item.GetItemLabelText() == 'Open Audio Studio...']
        check('the actual Audio Studio command is unique', len(selected) == 1 and len(items) <= 128)
        frame.Raise()
        user32.SetForegroundWindow(frame.GetHandle())
        previous = len(state.menu_open)
        raw_key(ord('U'), (wx.WXK_ALT,))
        yield waiting(lambda: len(state.menu_open) > previous
             and state.menu_open[-1] == tuple(item.GetId() for item in items),
             'The actual Audio menu did not open.', 8)
        raw_key(wx.WXK_HOME)
        for _ in range(selected[0]):
            raw_key(wx.WXK_DOWN)
        yield waiting(lambda: state.menu_highlight and state.menu_highlight[-1] == items[selected[0]].GetId(),
             'The exact Studio menu command was not highlighted.', 8)
        raw_key(wx.WXK_RETURN)

    def unchanged():
        return (saved.read_bytes() == saved_bytes and initial.script == source
                and plan_path.read_bytes() == plan_bytes
                and {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()} == files
                and len(engine.calls) == 2 and not playback_calls
                and frame.executor is desktop_executor)

    def ready():
        return (state.view is not None and state.view.dialog and state.view.dialog.IsModal()
                and not state.view.busy and len(state.view.voice_rows) == 1)

    def scenario():
        yield from open_studio()
        yield waiting(ready, 'The actual Audio command did not open its current Studio owner.')
        view = state.view
        criterion('current_menu_and_named_controls', view.parent is frame
                  and view.executor is not desktop_executor and view.playback.path is None)
        executor = view.executor
        press(button(view.dialog, 'Saved library projects'))
        yield waiting(lambda: modal('Library audio projects') is not None,
                      'The actual saved-project chooser did not open.')
        chooser = modal('Library audio projects')
        lists = [peer for peer in descendants(chooser) if isinstance(peer, wx.ListBox)]
        check('the actual saved-project list contains the authored current project',
              len(lists) == 1 and lists[0].GetCount() == 1
              and lists[0].GetString(0).startswith(initial.title + ' — project '))
        choose(lists[0], 0)
        press(chooser.FindWindow(wx.ID_OK))
        yield waiting(lambda: not chooser and ready(), 'The saved-project chooser did not return.')
        criterion('actual_saved_project_and_complete_graph', view.controller.project_path == saved
                  and view.controller.script == source and view.controller.result is None
                  and unchanged())
        focus(view.notebook)
        raw_key(wx.WXK_HOME)
        raw_key(wx.WXK_RIGHT)
        raw_key(wx.WXK_RIGHT)
        yield waiting(lambda: view.notebook.GetSelection() == 2,
                      'Native notebook keys did not choose Production.')
        inspect_button = button(view.dialog, 'Inspect completed audio for silence')
        check('both explicit silence criteria have exact accessible names',
              view.silence_threshold.GetName() == 'Silence inspection threshold in dBFS'
              and view.silence_minimum.GetName() == 'Minimum silence duration in seconds')
        before_jobs = len(view._probe_futures)
        enter(view.silence_threshold, 'nan')
        press(inspect_button)
        yield waiting(lambda: view.status.GetValue() == 'Silence threshold in dBFS is outside the inspection range.',
                      'The actual numeric refusal did not reach the read-only status.')
        criterion('invalid_criteria_before_admission', not view.busy
                  and len(view._probe_futures) == before_jobs and not inspected and unchanged())
        enter(view.silence_threshold, '-60')
        enter(view.silence_minimum, '0.4')
        press(inspect_button)
        yield waiting(lambda: len(inspected) == 1 and not view.busy,
                      'The genuine first silence inspection did not return.')
        report = inspected[-1].result
        criterion('typed_criteria_exact_intervals',
                  report['intervals'] == [{'start_frame': 800, 'end_frame': 4800, 'frames': 4000}]
                  and report['criteria']['threshold_dbfs'] == -60
                  and report['criteria']['minimum_seconds'] == .4
                  and report['frames'] == 5600)
        focus(view.status)
        criterion('complete_readonly_report_identity', not view.status.IsEditable()
                  and view.status.GetValue() == silence.silence_report_text(report)
                  and report['master_sha256'] == sha256(files['master.wav']).hexdigest()
                  and report['timeline_sha256'] == sha256(files['timeline.json']).hexdigest()
                  and report['source_sha256'] == sha256(source.encode()).hexdigest())
        enter(view.silence_minimum, '2')
        press(inspect_button)
        yield waiting(lambda: len(inspected) == 2 and not view.busy,
                      'The real second silence criterion did not return.')
        criterion('minimum_duration_excludes_spans', inspected[-1].result['interval_count'] == 0
                  and inspected[-1].result['intervals'] == []
                  and view.status.GetValue() == silence.silence_report_text(inspected[-1].result))

        enter(view.silence_minimum, '0.4')
        hold.mode = 'scan'
        hold.ready.clear()
        hold.release.clear()
        press(inspect_button)
        yield waiting(hold.ready.is_set, 'The genuine PCM read did not reach its controlled hold.')
        active = view._probe_futures[-1]
        check('actual cancellation begins while the same Studio worker owns the scan',
              view.busy and not active.done() and view.executor is executor)
        press(view.cancel_button)
        yield waiting(view.cancelled.is_set, 'The actual native Cancel event was not acknowledged.')
        check('cancellation is acknowledged before actual scan release', view.busy and not active.done())
        hold.release.set()
        yield waiting(lambda: not view.busy and active.done(), 'The actual cancelled scan did not settle.')
        criterion('actual_cancel_has_no_report', isinstance(active.exception(), capture_types.AudioCancelled)
                  and len(inspected) == 2 and 'cancel' in view.status.GetValue().lower()
                  and 'Completed audio — silence inspection' not in view.status.GetValue()
                  and unchanged())

        hold.mode = 'completed'
        hold.ready.clear()
        hold.release.clear()
        hold.result = None
        press(inspect_button)
        yield waiting(hold.ready.is_set, 'The genuine completed report did not reach its controlled hold.')
        active = view._probe_futures[-1]
        press(button(view.dialog, 'Close Audio Studio'))
        yield waiting(lambda: view.close_pending and view.cancelled.is_set(),
                      'The actual Close event did not retain and cancel the pending Studio owner.')
        check('Close retains the genuine unfinished worker and native owner',
              view.busy and not active.done() and bool(view.dialog) and view.executor is executor)
        hold.release.set()
        yield waiting(lambda: state.returned and not view.dialog and len(state.deaths) == 1
                      and active.done(), 'The actual Studio worker and requested native close did not settle.')
        criterion('close_retains_genuine_worker_until_completion', active.result() is hold.result
                  and view.closed and not view.busy and len(inspected) == 3)
        for action, args, kwargs in tuple(callbacks):
            action(*args, **kwargs)
        criterion('one_current_studio_executor_and_late_callback', callbacks
                  and all(row.thread != gui_thread for row in inspected)
                  and view.executor is executor and not view.dialog and unchanged())
        manifest = json.loads(files['complete.json'])
        interchange_report = json.loads(files['interchange.json'])
        criterion('unchanged_audio_source_and_cue_lrc', unchanged()
                  and 'chapters-0001.cue' in files and 'subtitles.lrc' in files
                  and interchange_report['cue']['status'] == 'ready'
                  and interchange_report['lrc']['status'] == 'ready'
                  and all(len(files[row['name']]) == row['size']
                          and sha256(files[row['name']]).hexdigest() == row['sha256']
                          for row in manifest['files']))
        criterion('current_owner_cleanup', not view.timer.IsRunning()
                  and not view.playback_timer.IsRunning()
                  and not view.controller._resource_broker().snapshot()['leases']
                  and view.playback.state == 'closed' and len(state.deaths) == 1)
        state.finished = True

    sequence = scenario()
    timer = wx.Timer(gui)
    def drive(event=None):
        if state.entered or state.finished:
            return
        state.entered = True
        try:
            if monotonic() - state.started > 270:
                raise TimeoutError('The current Studio native scenario exceeded its finite bound.')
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
                    raise AssertionError('Native Studio inspection ended before all criteria.')
                timer.Stop()
                gui.ExitMainLoop()
        except (Exception, KeyboardInterrupt):
            failed(traceback.format_exc() + '\nWaiting: ' + state.description)
            timer.Stop()
            hold.release.set()
            abort.request()
        finally:
            state.entered = False

    gui.Bind(wx.EVT_TIMER, drive, timer)
    successful = False
    try:
        timer.Start(30)
        gui.MainLoop()
        if errors or not state.finished:
            raise RuntimeError('Native Studio silence/interchange failed; see retained records.')
        check('all selected installed module bytes remain exact', helpers._installed_sources(*modules) == identities)
        check('the selected probe and owned-modal helper remain exact',
              {str(path): sha256(path.read_bytes()).hexdigest() for path in scripts} == script_hashes)
        check('the same real FFmpeg executable remains exact',
              (str(Path(selected_ffmpeg).resolve(strict=True)),
               sha256(Path(selected_ffmpeg).read_bytes()).hexdigest()) == ffmpeg_identity)
        successful = True
    finally:
        timer.Stop()
        timer.SetOwner(None)
        abort.stop()
        hold.release.set()
        silence.measure_pcm_silence = original_measure
        audio_studio.StudioController.inspect_silence = original_inspect
        wx.CallAfter = original_call_after
        if frame:
            frame.audio_studio_actions.studio_factory = original_factory
        for view in views:
            view.cancelled.set()
            view.executor.shutdown(wait=True, cancel_futures=False)
            view.timer.Stop()
            view.playback_timer.Stop()
            view.playback.close()
        if frame:
            frame._closing = True
            frame.cancel_event.set()
        desktop_executor.shutdown(wait=True, cancel_futures=False)
        close_search = getattr(library, 'close_search', None)
        if close_search is not None and not close_search():
            raise RuntimeError('The actual library search owner has not confirmed closure.')
        if frame:
            progress = getattr(frame, 'operation_progress', None)
            if progress is not None:
                progress.close()
            frame.Destroy()
        gui.Yield()
        if successful:
            import shutil
            shutil.rmtree(root)
        else:
            print('RETAINED_FAILED_NATIVE_FIXTURE ' + str(root), file=sys.stderr, flush=True)
    print(json.dumps({'result': 'PASS', 'checks': criteria, 'native_key_checks': len(checks),
        'native_keyboard_automation': 'PASS', 'current_completed_graph': 'PASS',
        'explicit_silence_criteria': 'PASS', 'same_studio_worker': 'PASS',
        'source_identity': identities, 'script_identity': script_hashes, 'ffmpeg_identity': ffmpeg_identity,
        'speech_quality': 'NOT_RUN', 'physical_audio': 'NOT_RUN', 'native_file_picker': 'NOT_RUN',
        'editor_application_import': 'NOT_RUN', 'NVDA': 'NOT_RUN',
        'controlled_seams': ['authored constant PCM and enumerated fixture voice',
            'initial actual saved-project selection', 'hold during genuine scan and after genuine completed report']},
        ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
