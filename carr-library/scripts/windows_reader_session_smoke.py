"""Actual Windows clipboard/current-reader tray and global-key acceptance.

The source current editor, LiveReadingDialog, SpeechSession, WavePlayer,
User32 registration and wx tray are used. An explicitly authored PCM fixture
stands in for synthesis; device progress is controlled with its real file
handle held. WM_HOTKEY is posted to the actual registered receiver. No model,
SAPI, physical keyboard/audio, installed application or NVDA claim is made.
"""
from dataclasses import replace
import ctypes
from ctypes import wintypes
import faulthandler
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace as N
import traceback


def main():
    if os.name != 'nt':
        raise RuntimeError('This native current-reader gate requires Windows.')
    faulthandler.dump_traceback_later(330, exit=True)
    try:
        return native()
    finally:
        faulthandler.cancel_dump_traceback_later()


def native():
    import wx
    import metadata_native_probe_support as modal_helpers
    from carr_library.application import LibraryApp
    from carr_library.audio import engines, playback, ffmpeg
    from carr_library.reader import live_speech, narration
    from carr_library.ui import (desktop_app, live_reading, reader_background,
                                 clipboard_reading, narration_editor, productivity)
    from carr_library.ui.reader_session_labels import session_translator
    from carr_library.ui import reader_session_labels, command_registry, keyboard_settings, menu_localization
    from carr_library.audio import player
    locale = os.environ.get('RES13_UI_LOCALE', 'en')
    if locale not in ('en', 'uk'):
        raise ValueError('This probe requires one supported explicit UI locale.')

    checks, errors, timers, readers, reservations = [], [], [], [], {}
    state = N(waiting=None, entered=False, done=False, clipboard_done=False,
              clipboard_project=None, reader_returned=True, pcm_generations=0,
              clipboard_live_boundary=False, editor_owner=None, settings_owner=None,
              iconized_reader=None, failure_handler=None)
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)

    class App(wx.App):
        def OnExceptionInMainLoop(self):
            detail = traceback.format_exc()
            if state.failure_handler is not None:
                state.failure_handler(detail)
            else:
                request_abort(detail)
            return True

    gui = App(False)
    gui.SetExitOnFrameDelete(False)
    def owned_modals():
        return (state.settings_owner, *reversed(readers), state.editor_owner)
    abort = modal_helpers._OwnedModalAbort(wx, gui, owned_modals, errors.append)
    def request_abort(detail):
        errors.append(detail)
        iconized = state.iconized_reader
        if iconized is not None and iconized.native_alive and not iconized.closed and not iconized.close_pending:
            iconized.dialog.Iconize(False)
            state.iconized_reader = None
        abort.request()
    def select_failure_handler(handler):
        state.failure_handler = handler
    modal_helpers._nested_modal_failure_acceptance(wx, gui, check, select_failure_handler)
    check('actual Windows native runtime', wx.Platform == '__WXMSW__')
    modules = (live_speech, narration, live_reading, reader_background, clipboard_reading,
               narration_editor, productivity, reader_session_labels, command_registry,
               keyboard_settings, menu_localization, player)
    origins = {module.__name__: str(Path(module.__file__).resolve()) for module in modules}
    source_root = Path(__file__).resolve().parents[1] / 'src'
    check('all selected current owners are exact checkout source',
          all(Path(value).is_relative_to(source_root) for value in origins.values()))
    repository = source_root.parents[1]
    tested_commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repository, text=True).strip()
    check('native source matches the requested CI commit',
          tested_commit == os.environ.get('GITHUB_SHA', tested_commit))
    def source_bindings():
        result = []
        for module, path in origins.items():
            path = Path(path)
            relative = path.relative_to(repository).as_posix()
            expected = subprocess.check_output(['git', 'rev-parse', tested_commit + ':' + relative],
                                               cwd=repository, text=True).strip()
            raw = path.read_bytes()
            actual = subprocess.check_output(['git', 'hash-object', str(path)], cwd=repository, text=True).strip()
            if expected != actual:
                raise AssertionError('Changed native source module: ' + module)
            result.append(dict(module=module, path=relative, git_blob=actual, sha256=sha256(raw).hexdigest()))
        return result
    bound_sources = source_bindings()

    class FixtureRegistry:
        """Authored deterministic PCM; never discovers a provider or a model."""
        def voices(self, *, refresh=False, cancelled=lambda: False):
            if cancelled():
                raise InterruptedError('Fixture voice discovery cancelled.')
            return (engines.Voice('fixture:reader-controls', 'Authored PCM fixture', ('en',),
                                  'fixture', controls=('rate', 'pitch', 'volume')),)
        def cache_identity(self, voice, *, cancelled):
            if cancelled():
                raise InterruptedError('Fixture identity cancelled.')
            return {'voice': voice, 'authored_pcm_fixture': 1}
        def synthesize(self, text, output, *, cancelled, **settings):
            if cancelled():
                raise InterruptedError('Fixture rendering cancelled.')
            state.pcm_generations += 1
            ffmpeg.silence(output, 1000, sample_rate=24000)
            if cancelled():
                raise InterruptedError('Fixture rendering cancelled.')
            return output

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
    text = 'Read 😀 here.\r\nУкраїнська e\u0301. Second line 🦉.'
    imported = library.add_text(workspace, 'Session source', text)
    source = library.assets.resolve(imported['asset'])
    source_bytes = source.read_bytes()
    frame = desktop_app.DesktopFrame(library, ui_language=locale)
    tr = session_translator(frame)
    frame.Show()
    gui.SetTopWindow(frame)
    sentinel = wx.Panel(frame)
    sentinel.Hide()
    original_editor = narration_editor.open_narration_editor
    original_show_live = live_reading.show_live_reader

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
        view = live_reading.LiveReadingDialog(frame, library.root, state.clipboard_project.current_text,
            title='Current session controls', registry=FixtureRegistry(),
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
                           and w.GetTitle() == tr('Tray and session hotkeys') and w.IsModal()]
                if not dialogs:
                    timers.append(wx.CallLater(20, locate))
                    return
                dialog, = dialogs
                state.settings_owner = N(dialog=dialog, close=dialog.closing)
                dialog.tray.SetValue(True)
                dialog.hotkeys.SetValue(True)
                for action, shortcut in values.items():
                    dialog.fields[action].SetValue(shortcut)
                apply = wx.Window.FindWindowByName(tr('Apply for this reader'), dialog)
                click(apply)
                check('actual native settings enabled this exact current owner',
                      view._background_controls.enabled)
                click(wx.Window.FindWindowByName(tr('Close'), dialog))
            except BaseException:
                request_abort(traceback.format_exc())
        timers.append(wx.CallLater(20, locate))
        wx.CallAfter(view.show_session_controls)

    def scenario():
        yield waiting(lambda: not frame.working, 'Current Desktop did not become idle')
        captured_text = text
        check('native clipboard acquired for authored fixture', wx.TheClipboard.Open())
        try:
            check('native authored clipboard text written', wx.TheClipboard.SetData(wx.TextDataObject(captured_text)))
        finally:
            wx.TheClipboard.Close()
        exact = clipboard_reading.read_clipboard_text()
        check('actual clipboard preserves authored Unicode', exact.replace('\r\n', '\n') == captured_text.replace('\r\n', '\n'))
        def editor(parent, store, project, **options):
            def ready(dialog, controller, controls):
                state.editor_owner = N(dialog=dialog, close=lambda: click(controls['close']))
                try:
                    check('actual clipboard menu opens current editor with exact captured text',
                          project.original_text == exact and project.source_location is None
                          and project.original_path is None and parent is frame)
                    click(controls['save'])
                    state.clipboard_project = store.load(project.id)[0]
                    displayed = controls['editor'].GetValue()
                    retained = controller.pending_text
                    first, last = retained.index('😀'), retained.index('🦉') + 1
                    controls['editor'].SetSelection(
                        live_reading.native_offset(controls['editor'], retained, first),
                        live_reading.native_offset(controls['editor'], retained, last))
                    check('native editable copy selects emoji CRLF and combining range exactly',
                          live_reading.selected_source_offsets(controls['editor'], retained) == (first, last)
                          and live_reading._normalized(displayed) == live_reading._normalized(exact))

                    def current_reader(reader_parent, root, source_text, **reader_options):
                        check('existing narration Read aloud route keeps source and exact selected offsets',
                              reader_parent is dialog and source_text == retained
                              and reader_options['selection'] == (first, last)
                              and reader_options['location'] is None)
                        def reader_ready(view):
                            readers.append(view)
                            try:
                                check('actual live native control preserves selected Unicode source boundaries',
                                      view.source == retained
                                      and live_reading.selected_source_offsets(view.text, view.source) == (first, last))
                                check('clipboard original remains unchanged through native reader handoff',
                                      project.original_text == exact
                                      and store.load(project.id)[0].original_text == exact)
                                state.clipboard_live_boundary = True
                            except BaseException:
                                errors.append(traceback.format_exc())
                            finally:
                                view.close()
                        return original_show_live(reader_parent, root, source_text,
                            **reader_options, registry=FixtureRegistry(), on_ready=reader_ready)
                    live_reading.show_live_reader = current_reader
                    try:
                        click(controls['live_reading'])
                    finally:
                        live_reading.show_live_reader = original_show_live
                    check('clipboard to narration to live reader completed without synthesis',
                          state.clipboard_live_boundary and state.pcm_generations == 0)
                    click(controls['close'])
                except BaseException:
                    request_abort(traceback.format_exc())
            try:
                return original_editor(parent, store, project, **options, on_ready=ready)
            finally:
                state.clipboard_done = True
        narration_editor.open_narration_editor = editor
        binding = frame.keyboard_commands.bindings['reading.clipboard']
        check('clipboard command has a stable discoverable identity',
              frame.keyboard_commands.registry.get('reading.clipboard').default_shortcut == ''
              and len([entry for entry in frame.keyboard_commands.bindings.values()
                       if entry.item.GetId() == binding.item.GetId()]) == 1)
        event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
        wx.CallAfter(frame.GetEventHandler().ProcessEvent, event)
        yield waiting(lambda: state.clipboard_done, 'Native clipboard editor did not close')
        narration_editor.open_narration_editor = original_editor
        check('explicit native save retains exact clipboard original and normalized native copy',
              state.clipboard_project.original_text == exact
              and live_reading._normalized(state.clipboard_project.current_text) == live_reading._normalized(exact))
        check('reading clipboard never rewrites the clipboard', clipboard_reading.read_clipboard_text() == exact)

        baseline = prefs()
        view = launch_reader()
        yield waiting(lambda: view.dialog and view.dialog.IsModal(), 'Actual reader did not open')
        check('no tray or global keys are enabled automatically', not hasattr(view, '_background_controls'))
        player, executor = view.player, view.executor
        click(view.controls['voices'])
        yield waiting(lambda: view.future is None and bool(view.voice_rows), 'Authored fixture voice discovery failed')
        indices = [i for i, voice in enumerate(view.voice_rows)
                   if voice.available and any(code.casefold().split('-')[0] == 'en' for code in voice.languages)]
        check('authored fixture voice is explicitly selected', bool(indices) and view.voice.GetSelection() == wx.NOT_FOUND)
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
                                  and w.GetTitle() == tr('Tray and session hotkeys')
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
        # Hiding a wx modal dialog exits ShowModal and closes this reader.
        # Minimize its real native window without ending the current owner.
        state.iconized_reader = view
        check('current reader exposes the ordinary native minimize control',
              bool(view.dialog.GetWindowStyleFlag() & wx.MINIMIZE_BOX))
        check('ordinary native minimize system command posted',
              bool(user32.PostMessageW(view.dialog.GetHandle(), 0x0112, 0xF020, 0)))
        yield waiting(lambda: view.native_alive and view.dialog.IsIconized(),
                      'Native reader did not minimize before the Show notification')
        check('native reader remains modal and minimized before the Show notification',
              view.dialog.IsModal() and view.dialog.IsIconized() and not view.closed)
        post(owner, 'show')
        yield waiting(lambda: view.native_alive and view.dialog.IsShown() and not view.dialog.IsIconized(),
                      'Show hotkey did not restore the current native window')
        state.iconized_reader = None
        check('Show retains the same active modal reader owner',
              view.dialog.IsModal() and not view.closed and owner.available()
              and view._background_controls is owner)
        check('Show does not start synthesis', view.session is None and view.future is None)
        click(view.controls['read'])
        yield waiting(lambda: view.future is None and view.playing and view.probe_pcm.stream is not None,
                      'Current source reader did not reach the controlled PCM device', 75)
        check('current SpeechSession owns a measured authored PCM utterance',
              view.session is not None and view.session.current is not None
              and view.probe_pcm.value.total_frames > 0)
        menu = owner.native.tray.CreatePopupMenu()
        pause_item = next(item for item in menu.GetMenuItems()
                          if item.GetItemLabel() == tr('Pause or resume voice reading'))
        check('actual tray pause action is enabled only for the playing current owner', pause_item.IsEnabled())
        tray_pause = wx.CommandEvent(wx.EVT_MENU.typeId, pause_item.GetId())
        check('actual tray menu delivers Pause to its current owner', menu.ProcessEvent(tray_pause))
        yield waiting(lambda: view.player.status().state == 'paused', 'Tray pause did not reach current player')
        post(owner, 'pause')
        yield waiting(lambda: view.future is None and view.player.status().state == 'playing',
                      'Global resume did not reverify current source and resume')
        post(owner, 'pause')
        yield waiting(lambda: view.player.status().state == 'paused', 'Global pause did not reach current player')
        check('actual tray menu delivers Resume to its current owner',
              menu.ProcessEvent(wx.CommandEvent(wx.EVT_MENU.typeId, pause_item.GetId())))
        yield waiting(lambda: view.player.status().state == 'playing', 'Tray resume did not reach current player')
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
            check('actual collision is an actionable localized refusal', str(exc) == tr(
                '{shortcut} is unavailable. Choose another session hotkey.', shortcut=shortcuts[1]))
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
                                  and w.GetTitle() == tr('Tray and session hotkeys')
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
            timer.Stop()
            request_abort(traceback.format_exc())
        finally:
            state.entered = False
    frame.Bind(wx.EVT_TIMER, drive, timer)
    try:
        timer.Start(25)
        gui.MainLoop()
        if errors or not state.done:
            raise RuntimeError('\n'.join(errors) or 'Current native scenario did not finish.')
    finally:
        abort.stop()
        narration_editor.open_narration_editor = original_editor
        live_reading.show_live_reader = original_show_live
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
    check('all native source modules remain exact after the scenario', source_bindings() == bound_sources)
    print(json.dumps(dict(result='PASS', checks=len(checks), origins=origins, locale=locale,
        tested_commit=tested_commit, source_bindings=bound_sources,
        actual_clipboard_menu='PASS', actual_native_settings='PASS', actual_tray='PASS',
        clipboard_narration_live_unicode_boundary='PASS',
        actual_registered_hotkeys='PASS', actual_source_pause_resume_stop='PASS',
        exact_player_executor='PASS', actual_collision_rollback='PASS',
        stale_and_destroyed_owner='PASS', preferences_unmodified='PASS', source_preserved='PASS',
        physical_keyboard='NOT_RUN', physical_audio='NOT_RUN', NVDA='NOT_RUN',
        application_installation='NOT_RUN', model_inference='NOT_RUN', sapi='NOT_RUN',
        authored_pcm_generations=state.pcm_generations,
        controlled_seams=['authored clipboard', 'existing editor on_ready observer',
                          'posted native minimize system command',
                          'authored PCM through current SpeechSession',
                          'PCM device progress with real file handle', 'posted WM_HOTKEY notifications']),
        sort_keys=True), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
