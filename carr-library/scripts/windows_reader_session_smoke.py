"""Actual Windows clipboard/current-reader tray and global-key acceptance.

The real current editor, LiveReadingDialog, SpeechSession, WavePlayer, SAPI,
User32 registration and wx tray are used. PCM device progress is controlled
while retaining the actual synthesized file. WM_HOTKEY is posted to the real
registered receiver; physical keyboard, physical audio and NVDA are NOT_RUN.
"""
from dataclasses import replace
import ctypes
from ctypes import wintypes
import faulthandler
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace as N
import traceback


def main():
    if os.name != 'nt':
        raise RuntimeError('This native current-reader gate requires Windows.')
    faulthandler.dump_traceback_later(330, exit=True)
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    try:
        return native()
    finally:
        faulthandler.cancel_dump_traceback_later()
        if runtime is not None:
            runtime.close()


def native():
    import wx
    from carr_library.application import LibraryApp
    from carr_library.audio import engines, playback, ffmpeg
    from carr_library.reader import live_speech, narration
    from carr_library.ui import (desktop_app, live_reading, reader_background,
                                 clipboard_reading, narration_editor, productivity)

    checks, errors, timers, readers, reservations = [], [], [], [], {}
    state = N(waiting=None, entered=False, done=False, clipboard_done=False,
              clipboard_project=None, reader_returned=True)
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)

    class App(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if window and isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            gui.ExitMainLoop()
            return True

    gui = App(False)
    gui.SetExitOnFrameDelete(False)
    check('actual Windows native runtime', wx.Platform == '__WXMSW__')
    modules = (live_speech, narration, live_reading, reader_background, clipboard_reading,
               narration_editor, productivity)
    origins = {module.__name__: str(Path(module.__file__).resolve()) for module in modules}
    check('all selected current owners are installed',
          all('site-packages' in [part.casefold() for part in Path(value).parts]
              for value in origins.values()))

    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.PostMessageW.restype = wintypes.BOOL
    modifiers = 7
    reservation_id = 0x3000

    def click(button):
        check('native control is named and enabled', bool(button) and button.IsEnabled() and bool(button.GetName()))
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        check('native button dispatch: ' + button.GetName(), button.GetEventHandler().ProcessEvent(event))

    class ControlledPCM:
        def __init__(self):
            self.stream = None
            self.value = playback.PlaybackStatus()
            self.opened, self.closed_streams = [], []
        def play(self, path, *, start_seconds=0, end_seconds=None, device_id=None):
            self.stop()
            info = ffmpeg.wav_info(path)
            self.stream = Path(path).open('rb')
            self.opened.append(Path(path))
            self.value = playback.PlaybackStatus(state='playing', path=str(path),
                position_frames=round(start_seconds * info.rate), total_frames=info.frames,
                sample_rate=info.rate, channels=info.channels, device_id=device_id,
                device_name='CONTROLLED_PCM_TEST_DEVICE', position_accuracy='controlled_fixture')
        def status(self):
            return self.value
        def pause(self):
            assert self.value.state == 'playing' and self.stream is not None
            self.value = replace(self.value, state='paused')
        def resume(self):
            assert self.value.state == 'paused' and self.stream is not None
            self.value = replace(self.value, state='playing')
        def stop(self):
            if self.stream is not None:
                assert Path(self.value.path).is_file()
                self.stream.close()
                self.closed_streams.append(self.stream)
                self.stream = None
            self.value = replace(self.value, state='stopped', position_frames=0)
        def close(self):
            self.stop()

    temporary = TemporaryDirectory(prefix='current-reader-session-native-')
    root = Path(temporary.name)
    library = LibraryApp(root / 'library')
    workspace = library.create_workspace('Synthetic clipboard and reader controls')
    text = 'An explicit reader keeps this exact source. Pause and stop remain yours.'
    imported = library.add_text(workspace, 'Session source', text)
    source = library.assets.resolve(imported['asset'])
    source_bytes = source.read_bytes()
    frame = desktop_app.DesktopFrame(library)
    frame.Show()
    gui.SetTopWindow(frame)
    sentinel = wx.Panel(frame)
    sentinel.Hide()
    original_editor = narration_editor.open_narration_editor

    def reserve(key):
        nonlocal reservation_id
        reservation_id += 1
        if user32.RegisterHotKey(sentinel.GetHandle(), reservation_id, modifiers | 0x4000, key):
            reservations[reservation_id] = key
            return reservation_id
        return None
    def release(identity):
        check('owned native key reservation releases',
              identity in reservations and bool(user32.UnregisterHotKey(sentinel.GetHandle(), identity)))
        del reservations[identity]
    def available(keys):
        for key in keys:
            identity = reserve(key)
            check('actual native combination is free after cleanup', identity is not None)
            release(identity)

    def waiting(predicate, label, timeout=45):
        return predicate, label, monotonic() + timeout

    def prefs():
        paths = []
        for name in ('state/ui', 'state/speech'):
            path = library.root / name
            if path.exists():
                paths.extend(item for item in path.rglob('*') if item.is_file())
        paths += [library.root / name for name in ('keyboard-shortcuts.json', 'progress-preferences.json')
                  if (library.root / name).is_file()]
        return {p.relative_to(library.root).as_posix(): p.read_bytes() for p in paths}

    def post(owner, action):
        native_owner = owner.native
        bindings = list(owner.options.bindings)
        position = [name for name, _ in bindings].index(action)
        identity = list(native_owner.keys)[position]
        key = int(bindings[position][1].rsplit('F', 1)[1]) + 0x70 - 1
        check('post actual registered WM_HOTKEY: ' + action,
              bool(user32.PostMessageW(native_owner.panel.GetHandle(), 0x0312,
                                       identity, modifiers | (key << 16))))

    def launch_reader():
        check('prior reader modal returned', state.reader_returned)
        view = live_reading.LiveReadingDialog(frame, library.root, text,
            title='Current session controls', registry=engines.VoiceRegistry((engines.SAPI5Engine(),)),
            guard=lambda: None)
        readers.append(view)
        view.player.native.close()
        view.probe_pcm = ControlledPCM()
        view.player.native = view.probe_pcm
        state.reader_returned = False
        def launch():
            try:
                view.show()
            finally:
                state.reader_returned = True
        wx.CallAfter(launch)
        return view

    def settings(view, values):
        def locate():
            try:
                dialogs = [w for w in wx.GetTopLevelWindows() if w and isinstance(w, wx.Dialog)
                           and w.GetTitle() == 'Tray and session hotkeys' and w.IsModal()]
                if not dialogs:
                    timers.append(wx.CallLater(20, locate))
                    return
                dialog, = dialogs
                dialog.tray.SetValue(True)
                dialog.hotkeys.SetValue(True)
                for action, shortcut in values.items():
                    dialog.fields[action].SetValue(shortcut)
                apply = wx.Window.FindWindowByName('Apply for this reader', dialog)
                click(apply)
                check('actual native settings enabled this exact current owner',
                      view._background_controls.enabled)
                click(wx.Window.FindWindowByName('Close', dialog))
            except BaseException:
                errors.append(traceback.format_exc())
                for w in wx.GetTopLevelWindows():
                    if w and isinstance(w, wx.Dialog) and w.IsModal():
                        w.EndModal(wx.ID_CANCEL)
        timers.append(wx.CallLater(20, locate))
        wx.CallAfter(view.show_session_controls)

    def scenario():
        yield waiting(lambda: not frame.working, 'Current Desktop did not become idle')
        captured_text = 'Clipboard reading.\r\nУкраїнська мова. Slovenská veta.'
        check('native clipboard acquired for authored fixture', wx.TheClipboard.Open())
        try:
            check('native authored clipboard text written', wx.TheClipboard.SetData(wx.TextDataObject(captured_text)))
        finally:
            wx.TheClipboard.Close()
        exact = clipboard_reading.read_clipboard_text()
        check('actual clipboard preserves authored Unicode', exact.replace('\r\n', '\n') == captured_text.replace('\r\n', '\n'))
        def editor(parent, store, project, **options):
            def ready(dialog, controller, controls):
                try:
                    check('actual clipboard menu opens current editor with exact captured text',
                          project.original_text == exact and project.source_location is None
                          and project.original_path is None and parent is frame)
                    click(controls['save'])
                    state.clipboard_project = store.load(project.id)[0]
                    click(controls['close'])
                except BaseException:
                    errors.append(traceback.format_exc())
                    if dialog.IsModal():
                        dialog.EndModal(wx.ID_CANCEL)
            try:
                return original_editor(parent, store, project, **options, on_ready=ready)
            finally:
                state.clipboard_done = True
        narration_editor.open_narration_editor = editor
        binding = frame.keyboard_commands.bindings['reading.clipboard']
        check('clipboard command has a stable discoverable identity',
              frame.keyboard_commands.registry.get('reading.clipboard').default_shortcut == '')
        event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
        wx.CallAfter(frame.GetEventHandler().ProcessEvent, event)
        yield waiting(lambda: state.clipboard_done, 'Native clipboard editor did not close')
        narration_editor.open_narration_editor = original_editor
        check('explicit native save retains exact clipboard original and copy',
              state.clipboard_project.original_text == state.clipboard_project.current_text == exact)
        check('reading clipboard never rewrites the clipboard', clipboard_reading.read_clipboard_text() == exact)

        baseline = prefs()
        view = launch_reader()
        yield waiting(lambda: view.dialog and view.dialog.IsModal(), 'Actual reader did not open')
        check('no tray or global keys are enabled automatically', not hasattr(view, '_background_controls'))
        player, executor = view.player, view.executor
        click(view.controls['voices'])
        yield waiting(lambda: view.future is None and bool(view.voice_rows), 'Actual SAPI discovery failed')
        indices = [i for i, voice in enumerate(view.voice_rows)
                   if voice.available and any(code.casefold().split('-')[0] == 'en' for code in voice.languages)]
        check('installed SAPI voice is explicitly selected', bool(indices) and view.voice.GetSelection() == wx.NOT_FOUND)
        view.voice.SetSelection(indices[0])
        selected = view.voice_rows[indices[0]]
        view.language.SetValue(next(code for code in selected.languages if code.casefold().split('-')[0] == 'en'))
        view._voice_controls()
        view.mode.SetSelection(view.modes.index('page'))
        keys = []
        occupied = reader_background._local_shortcuts(view)
        for number in range(1, 12):
            shortcut = 'Ctrl+Alt+Shift+F' + str(number)
            if shortcut.casefold() in occupied:
                continue
            identity = reserve(0x70 + number - 1)
            if identity is not None:
                release(identity)
                keys.append(0x70 + number - 1)
            if len(keys) == 4:
                break
        check('four actual unassigned native combinations selected', len(keys) == 4)
        shortcuts = ['Ctrl+Alt+Shift+F' + str(key - 0x70 + 1) for key in keys]
        values = dict(zip(('show', 'pause', 'stop'), shortcuts))
        settings(view, values)
        yield waiting(lambda: getattr(view, '_background_controls', None) is not None
                      and view._background_controls.enabled
                      and not any(w and isinstance(w, wx.Dialog) and w.IsModal()
                                  and w.GetTitle() == 'Tray and session hotkeys'
                                  for w in wx.GetTopLevelWindows()), 'Native session settings did not settle')
        owner = view._background_controls
        check('actual tray icon is installed', owner.native.tray is not None and owner.native.tray.IsIconInstalled())
        check('native registration belongs to three unique positive owned IDs',
              len(owner.native.keys) == 3 and all(0x5000 <= key <= 0xBFFF for key in owner.native.keys))
        for key in keys[:3]:
            identity = reserve(key)
            if identity is not None:
                release(identity)
            check('active global key cannot be reserved by another native owner', identity is None)
        post(owner, 'show')
        yield waiting(lambda: view.dialog.IsShown(), 'Show hotkey did not retain native window')
        check('Show does not start synthesis', view.session is None and view.future is None)
        click(view.controls['read'])
        yield waiting(lambda: view.future is None and view.playing and view.probe_pcm.stream is not None,
                      'Current real SAPI did not reach the controlled PCM device', 75)
        check('actual SAPI produced a measured current utterance',
              view.session is not None and view.session.current is not None
              and view.probe_pcm.value.total_frames > 0)
        menu = owner.native.tray.CreatePopupMenu()
        pause_item = next(item for item in menu.GetMenuItems()
                          if item.GetItemLabel() == 'Pause or resume voice reading')
        check('actual tray pause action is enabled only for the playing current owner', pause_item.IsEnabled())
        post(owner, 'pause')
        yield waiting(lambda: view.player.status().state == 'paused', 'Global pause did not reach current player')
        post(owner, 'pause')
        yield waiting(lambda: view.future is None and view.player.status().state == 'playing',
                      'Global resume did not reverify current source and resume')
        post(owner, 'stop')
        yield waiting(lambda: view.future is None and view.session is None, 'Global Stop did not release actual utterance')
        check('stop releases real PCM before temporary files are removed',
              view.probe_pcm.stream is None and all(stream.closed for stream in view.probe_pcm.closed_streams))
        stale = wx.CommandEvent(wx.EVT_MENU.typeId, pause_item.GetId())
        menu.ProcessEvent(stale)
        menu.Destroy()
        check('old tray generation cannot target new or stopped speech',
              view.session is None and not view.playing and view.future is None)
        check('all background actions reused original player and executor',
              view.player is player and view.executor is executor)

        owner.disable()
        available(keys[:3])
        collision = reserve(keys[1])
        check('foreign native collision fixture acquired', collision is not None)
        try:
            owner.configure(reader_background.SessionOptions(show=shortcuts[0], stop=shortcuts[1]))
        except ValueError as exc:
            check('actual collision is an actionable refusal', 'unavailable' in str(exc))
        else:
            raise AssertionError('Native foreign registration was overwritten')
        check('partial native registration rolls back without another owner',
              owner.native is None and owner.slot.owner is None and not owner.enabled)
        available([keys[0]])
        release(collision)
        owner.configure(reader_background.SessionOptions(tray=True, **values))
        callbacks = tuple(owner.native.keys.values())
        view.close()
        yield waiting(lambda: view.closed and state.reader_returned and not view.dialog,
                      'Normal reader close did not settle native session controls')
        check('normal close clears exact app session slot', owner.slot.owner is None and owner.native is None)
        available(keys[:3])
        for callback in callbacks:
            callback(wx.CommandEvent(wx.EVT_HOTKEY.typeId, 0x5000))
        check('late callbacks cannot reactivate a closed current reader',
              owner.closed and not owner.enabled and view.player is player and view.executor is executor)
        check('session options never persist in typed preferences', prefs() == baseline)

        second = launch_reader()
        yield waiting(lambda: second.dialog and second.dialog.IsModal(), 'Second actual reader did not open')
        settings(second, values)
        yield waiting(lambda: getattr(second, '_background_controls', None) is not None
                      and second._background_controls.enabled
                      and not any(w and isinstance(w, wx.Dialog) and w.IsModal()
                                  and w.GetTitle() == 'Tray and session hotkeys'
                                  for w in wx.GetTopLevelWindows()), 'Second native settings did not settle')
        last = second._background_controls
        second.dialog.Destroy()
        yield waiting(lambda: not second.native_alive and second.closed and state.reader_returned
                      and last.native is None, 'Forced reader deletion did not settle retained existing owners')
        check('native destruction revokes current controls before late actions',
              last.closed and not last.enabled and last.slot.owner is None)
        available(keys[:3])
        check('all original source bytes remain unchanged', source.read_bytes() == source_bytes)
        check('second session still writes no preferences', prefs() == baseline)
        state.done = True

    steps = scenario()
    timer = wx.Timer(frame)
    def drive(event):
        if state.entered:
            return
        state.entered = True
        try:
            if errors:
                raise RuntimeError('\n'.join(errors))
            if state.waiting is not None:
                predicate, label, deadline = state.waiting
                if not predicate():
                    if monotonic() >= deadline:
                        raise TimeoutError(label)
                    return
                state.waiting = None
            try:
                state.waiting = next(steps)
            except StopIteration:
                check('all current clipboard/session scenarios completed', state.done)
                timer.Stop()
                gui.ExitMainLoop()
        except BaseException:
            errors.append(traceback.format_exc())
            timer.Stop()
            for view in readers:
                if view.native_alive and not view.closed:
                    view.close()
            for window in wx.GetTopLevelWindows():
                if window and isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            gui.ExitMainLoop()
        finally:
            state.entered = False
    frame.Bind(wx.EVT_TIMER, drive, timer)
    try:
        timer.Start(25)
        gui.MainLoop()
        if errors or not state.done:
            raise RuntimeError('\n'.join(errors) or 'Current native scenario did not finish.')
    finally:
        narration_editor.open_narration_editor = original_editor
        timer.Stop()
        timer.SetOwner(None)
        for identity in tuple(reservations):
            release(identity)
        for view in readers:
            if view.native_alive and not view.closed:
                view.close()
            if view._native_cleanup is not None:
                view._native_cleanup.close()
                if not view._native_cleanup.quiescent_event.wait(15):
                    raise RuntimeError('Current forced reader cleanup remains pending.')
            if not view.closed:
                raise RuntimeError('Current reader did not settle before probe teardown.')
            view.executor.shutdown(wait=True, cancel_futures=False)
            if view.dialog:
                view.dialog.Destroy()
        frame._closing = True
        frame.cancel_event.set()
        frame.executor.shutdown(wait=True, cancel_futures=False)
        close_search = getattr(library, 'close_search', None)
        if close_search is not None and close_search() is not True:
            raise RuntimeError('Current Desktop reader did not release.')
        frame.operation_progress.close()
        frame.Destroy()
        gui.Yield()
        temporary.cleanup()
    print(json.dumps(dict(result='PASS', checks=len(checks), origins=origins,
        actual_clipboard_menu='PASS', actual_native_settings='PASS', actual_tray='PASS',
        actual_registered_hotkeys='PASS', actual_sapi_pause_resume_stop='PASS',
        exact_player_executor='PASS', actual_collision_rollback='PASS',
        stale_and_destroyed_owner='PASS', preferences_unmodified='PASS', source_preserved='PASS',
        physical_keyboard='NOT_RUN', physical_audio='NOT_RUN', NVDA='NOT_RUN',
        controlled_seams=['authored clipboard', 'existing editor on_ready observer',
                          'PCM device progress with real file handle', 'posted WM_HOTKEY notifications']),
        sort_keys=True), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
