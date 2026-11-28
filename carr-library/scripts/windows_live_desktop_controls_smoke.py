"""Actual Windows temporary-text entry and owned controls for the current reader.

Synthetic clipboard text and native command events exercise real Windows APIs,
the existing desktop executor and selected SAPI preparation. No physical key,
output device, listening quality, clipboard history or NVDA claim is made.
"""
from argparse import ArgumentParser
import faulthandler
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import socket
import shutil
import sys
from tempfile import mkdtemp
from time import monotonic, sleep
import traceback

MODULES = (
    'carr_library.ui.reading_input', 'carr_library.ui.live_desktop_controls',
    'carr_library.ui.live_reading', 'carr_library.ui.productivity',
    'carr_library.ui.audio_effects', 'carr_library.reader.live_speech',
    'carr_library.audio.engines', 'carr_library.operations.broker',
)


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source', type=Path)
    mode.add_argument('--expect-installed', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows required.'}))
        return 77
    source = args.source.resolve(strict=True) if args.source is not None else None
    if source is not None:
        sys.path.insert(0, str(source / 'src'))
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    import wx.adv
    from carr_library.application import LibraryApp
    from carr_library.audio.engines import SAPI5Engine, VoiceRegistry
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.operations import ResourceBroker
    from carr_library.reader.live_speech import SpeechPositionStore
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import reading_input, live_reading, live_desktop_controls

    def inventory():
        result = {}
        for name in MODULES:
            path = Path(importlib.import_module(name).__file__).resolve(strict=True)
            if source is not None:
                assert path == source / 'src' / (name.replace('.', '/') + '.py'), name
            else:
                assert 'site-packages' in [part.casefold() for part in path.parts], name
            result[name] = {'path': str(path), 'size': path.stat().st_size,
                            'sha256': sha256(path.read_bytes()).hexdigest()}
        return result

    origins = inventory()
    old_connect = socket.create_connection, socket.socket.connect, socket.socket.connect_ex
    def offline(*args, **kwargs):
        raise OSError('Network disabled during temporary local reader acceptance.')
    socket.create_connection = socket.socket.connect = socket.socket.connect_ex = offline
    gui, checks, errors, metrics = wx.App(False), [], [], {}
    deadline = monotonic() + 180
    faulthandler.dump_traceback_later(180, exit=True)
    frame, temporary, windows, captures = None, None, [], []
    clipboard_owned = [None]
    original_input, original_reader = reading_input.show_reading_input, live_reading.show_live_reader
    clip_first = 'Explicit clipboard source. First synthetic sentence.'
    clip_second = 'Changed clipboard candidate. Second synthetic sentence.'
    text_identity = sha256(clip_second.encode('utf-8')).hexdigest()
    result = None

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        if name in checks:
            raise AssertionError('Duplicate native check label: ' + name)
        checks.append(name)
        print('PASS:', name, flush=True)

    def pump(predicate):
        while not predicate():
            if monotonic() >= deadline:
                raise TimeoutError('The bounded native desktop reading sequence did not settle.')
            gui.Yield()
            sleep(.01)

    def press(button):
        if not isinstance(button, wx.Button) or not button.IsEnabled():
            raise AssertionError('Expected an enabled current native reader button.')
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        if not button.GetEventHandler().ProcessEvent(event):
            raise AssertionError('The current native button did not handle its command.')

    def toggle(control, value):
        if not isinstance(control, wx.CheckBox) or not control.IsEnabled():
            raise AssertionError('Expected an enabled native session control.')
        control.SetValue(value)
        event = wx.CommandEvent(wx.EVT_CHECKBOX.typeId, control.GetId())
        event.SetEventObject(control)
        if not control.GetEventHandler().ProcessEvent(event):
            raise AssertionError('The session control did not handle its native command.')

    def key_event(window, action):
        identity, = [identity for identity, name, _ in live_desktop_controls.HOTKEYS if name == action]
        event = wx.KeyEvent(wx.EVT_HOTKEY.typeId)
        event.SetId(identity)
        if not window.dialog.GetEventHandler().ProcessEvent(event):
            raise AssertionError('The owned global-key native event was not handled.')

    def put_clipboard(text):
        if not wx.TheClipboard.Open():
            raise OSError('The native synthetic clipboard fixture could not open Windows clipboard.')
        try:
            if not wx.TheClipboard.SetData(wx.TextDataObject(text)):
                raise OSError('The native synthetic clipboard fixture could not set Unicode text.')
        finally:
            wx.TheClipboard.Close()
        clipboard_owned[0] = reading_input.clipboard_sequence()

    def released_keys():
        holder = wx.Frame(frame, title='Owned hotkey release check')
        identities = []
        try:
            for offset, (_, _, key) in enumerate(live_desktop_controls.HOTKEYS):
                identity = 0x4d00 + offset
                if not holder.RegisterHotKey(identity, wx.MOD_CONTROL | wx.MOD_ALT, getattr(wx, key)):
                    return False
                identities.append(identity)
            return True
        finally:
            for identity in identities:
                if not holder.UnregisterHotKey(identity):
                    raise OSError('The independent release verifier retained its own key.')
            holder.Destroy()

    def observe_tray(tray):
        removed, destroyed = [], []
        real_remove, real_destroy = tray.RemoveIcon, tray.Destroy
        def remove():
            value = real_remove()
            removed.append(value)
            return value
        def destroy():
            value = real_destroy()
            destroyed.append(True)
            return value
        tray.RemoveIcon, tray.Destroy = remove, destroy
        return removed, destroyed

    try:
        temporary = Path(mkdtemp(prefix='carr-native-live-desktop-'))
        library = LibraryApp(temporary / 'library')
        workspace = library.create_workspace('Synthetic temporary reading')
        added = library.add_text(workspace, 'Untouched original', 'Immutable original source sentence.')
        desk = ReadingDesk(library, workspace, added['edition'])
        original_text = desk.page(1).raw_text
        frame = DesktopFrame(library)
        frame.Show()
        gui.SetTopWindow(frame)
        item, = [item for index in range(frame.menu_bar.GetMenuCount())
                 for item in frame.menu_bar.GetMenu(index).GetMenuItems()
                 if item.GetItemLabelText() == 'Manual or clipboard text...']
        check('actual desktop exposes one named temporary reading menu action', item.GetId() != wx.ID_ANY and item.IsEnabled())
        history = SpeechPositionStore(library.root)
        check('temporary route begins with no source cursor history', not history.path.exists())

        def input_ready(dialog, text, preview, watch, buttons, capture):
            captures.append(capture)
            try:
                check('manual entry uses four named native buttons and editable Unicode text',
                      isinstance(text, wx.TextCtrl) and text.IsEditable()
                      and not preview.IsEditable() and set(buttons) == {'paste', 'use', 'open', 'cancel'}
                      and all(isinstance(button, wx.Button) and button.GetName() for button in buttons.values()))
                check('clipboard watch begins off without a read request',
                      not watch.GetValue() and capture.future is None
                      and not text.GetValue() and not preview.GetValue())
                text.ChangeValue('An unsaved manual draft.')
                put_clipboard(clip_first)
                press(buttons['paste'])
                pump(lambda: capture.future is None)
                check('explicit Paste reads the exact native Unicode clipboard text',
                      text.GetValue() == preview.GetValue() == clip_first)
                check('clipboard capture uses only the existing desktop executor',
                      capture.executor is frame.executor and not frame.working and not history.path.exists())
                toggle(watch, True)
                pump(lambda: capture.future is None)
                put_clipboard(clip_second)
                pump(lambda: preview.GetValue() == clip_second and capture.future is None)
                check('watch stages a changed candidate without changing chosen text or speaking',
                      text.GetValue() == clip_first and preview.GetValue() == clip_second
                      and not history.path.exists() and not windows)
                press(buttons['use'])
                check('only explicit Use selects the watched candidate', text.GetValue() == clip_second)
                toggle(watch, False)
                check('turning watch off revokes its pending generation', not watch.GetValue() and capture.cancelled.is_set())
                press(buttons['open'])
            except BaseException:
                errors.append(traceback.format_exc())
                dialog.EndModal(wx.ID_CANCEL)

        first_cleanup = {}
        registry = VoiceRegistry((SAPI5Engine(),))
        def reader_ready(window):
            windows.append(window)
            try:
                controls = window.desktop_controls
                check('temporary reader has exact text identity without book location or history authority',
                      window.source == clip_second and sha256(window.source.encode('utf-8')).hexdigest() == text_identity
                      and window.location is None and window.source_loader is None
                      and not window.remember_position and window.session is None and window.future is None)
                check('native tray and global controls are named and initially inactive',
                      controls.global_keys.GetName() and controls.tray_choice.GetName()
                      and controls.minimize_button.GetName() and not controls.global_keys.GetValue()
                      and not controls.tray_choice.GetValue() and controls.tray is None
                      and not controls.hotkeys.owned and not controls.minimize_button.IsEnabled())
                check('temporary text cannot restore any saved source cursor', not window.controls['resume'].IsEnabled())
                foreign = 0x4c60
                if not frame.RegisterHotKey(foreign, wx.MOD_CONTROL | wx.MOD_ALT, wx.WXK_F10):
                    raise OSError('The synthetic foreign hotkey could not be registered.')
                try:
                    toggle(controls.global_keys, True)
                    check('real global-key conflict rolls back only this readers successful registrations',
                          not controls.global_keys.GetValue() and not controls.hotkeys.owned
                          and not controls.hotkeys.enabled)
                finally:
                    foreign_removed = frame.UnregisterHotKey(foreign)
                check('conflicting foreign registration remains owned by its original window', foreign_removed)
                toggle(controls.global_keys, True)
                check('four nonreserved global keys are registered to the current native window',
                      controls.hotkeys.enabled
                      and controls.hotkeys.owned == {identity for identity, _, _ in live_desktop_controls.HOTKEYS}
                      and {key for _, _, key in live_desktop_controls.HOTKEYS}
                          == {'WXK_F8', 'WXK_F9', 'WXK_F10', 'WXK_F11'})
                key_event(window, 'read')
                check('global Read preserves explicit current voice selection',
                      window.session is None and window.future is None and 'voice' in window.status.GetValue().lower())
                toggle(controls.tray_choice, True)
                tray = controls.tray
                first_cleanup['removed'], first_cleanup['destroyed'] = observe_tray(tray)
                check('actual wx tray icon is installed only after explicit selection',
                      isinstance(tray, wx.adv.TaskBarIcon) and tray.IsIconInstalled()
                      and controls.minimize_button.IsEnabled())
                menu = tray.CreatePopupMenu()
                try:
                    labels = [entry.GetItemLabelText() for entry in menu.GetMenuItems()]
                    check('native tray menu exposes only current reader controls',
                          labels == ['Show current reader', 'Read current selection', 'Pause or resume reading',
                                     'Stop reading', 'Close current reader'])
                finally:
                    menu.Destroy()
                press(controls.minimize_button)
                pump(window.dialog.IsIconized)
                check('native minimize retains an installed tray route back to the reader',
                      window.dialog.IsIconized() and tray.IsIconInstalled())
                original_guard = window.guard
                def revoked():
                    raise PermissionError('Synthetic source authority was revoked.')
                window.guard = revoked
                try:
                    key_event(window, 'show')
                    pump(lambda: not window.dialog.IsIconized())
                    check('Show restores the exact current native window after source revocation',
                          not window.dialog.IsIconized() and window.dialog.IsShown())
                    key_event(window, 'read')
                    check('revoked source still refuses new reading', window.session is None and window.future is None
                          and 'revoked' in window.status.GetValue())
                finally:
                    window.guard = original_guard
                press(window.controls['voices'])
                pump(lambda: window.future is None)
                choices = [(index, voice) for index, voice in enumerate(window.voice_rows)
                           if voice.available and any(language.lower().split('-')[0] == 'en'
                                                     for language in voice.languages)]
                check('temporary reader discovers actual current SAPI voices', bool(choices))
                index, voice = choices[0]
                window.voice.SetSelection(index)
                window.language.ChangeValue(voice.languages[0])
                window._voice_controls()
                press(window.controls['prepare'])
                pump(lambda: window.future is None)
                session = window.session
                if session is None or session.current is None:
                    raise AssertionError('Actual selected SAPI preparation did not produce a current utterance.')
                excerpt = session.current
                info = wav_info(excerpt.path)
                metrics['sapi'] = {'frames': info.frames, 'sample_rate': info.rate,
                    'channels': info.channels, 'source_start': excerpt.selection.start,
                    'source_end': excerpt.selection.end, 'source_sha256': text_identity}
                check('actual selected SAPI PCM is prepared through the existing ephemeral session',
                      info.frames > 0 and info.frames == excerpt.frames and not session.remember_position
                      and excerpt.selection.start == 0 and excerpt.selection.end <= len(clip_second))
                directory = session.directory
                key_event(window, 'stop')
                pump(lambda: window.future is None and window.session is None)
                check('global Stop settles actual preparation and releases its retained temporary PCM',
                      not directory.exists() and ResourceBroker.for_app(library.root).snapshot()['leases'] == [])
                check('completed temporary preparation and Stop leave cursor history absent', not history.path.exists())
                check('manual and clipboard reading preserve the active original source bytes',
                      desk.page(1).raw_text == original_text)
                toggle(controls.global_keys, False)
                check('explicit global-key disable releases every current registration',
                      not controls.hotkeys.enabled and not controls.hotkeys.owned and released_keys())
                toggle(controls.global_keys, True)
                press(window.controls['close'])
            except BaseException:
                errors.append(traceback.format_exc())
                window.close()

        reading_input.show_reading_input = lambda parent, **options: original_input(
            parent, on_ready=input_ready, **options)
        live_reading.show_live_reader = lambda parent, root, text, **options: original_reader(
            parent, root, text, registry=registry, on_ready=reader_ready, **options)
        # Invoke the real current menu binding. It captures the current library
        # and opens both native modals through the production callback.
        event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
        event.SetEventObject(frame)
        if not frame.GetEventHandler().ProcessEvent(event):
            raise AssertionError('The actual temporary reading menu command was not handled.')
        check('normal reader Close releases actual keys and requests its own tray deletion',
              len(windows) == 1 and windows[0].closed and windows[0].session is None
              and not windows[0].desktop_controls.hotkeys.owned
              and first_cleanup.get('removed') == [True] and first_cleanup.get('destroyed') == [True])
        check('normal modal exit makes all four actual native keys available again', released_keys())
        if errors:
            raise AssertionError('The native temporary reading visit failed.')

        second_cleanup = {}
        def destroy_ready(window):
            windows.append(window)
            try:
                controls = window.desktop_controls
                check('second reader starts without inherited session controls or speech',
                      not controls.hotkeys.enabled and controls.tray is None and window.session is None)
                toggle(controls.global_keys, True)
                toggle(controls.tray_choice, True)
                second_cleanup['removed'], second_cleanup['destroyed'] = observe_tray(controls.tray)
                check('second native reader independently owns its selected controls',
                      len(controls.hotkeys.owned) == 4 and controls.tray.IsIconInstalled())
                window.dialog.Destroy()
            except BaseException:
                errors.append(traceback.format_exc())
                window.close()
        second = live_reading.LiveReadingDialog(frame, library.root, 'Another temporary source.',
            registry=registry, remember_position=False, on_ready=destroy_ready)
        second.show()
        check('direct native Destroy revokes only its reader and settles the current owner',
              second.destroyed and second.closed and second.future is None and second.session is None
              and not second.desktop_controls.hotkeys.owned
              and second_cleanup.get('removed') == [True] and second_cleanup.get('destroyed') == [True])
        check('direct Destroy leaves every actual selected global key available', released_keys())
        check('neither native visit records temporary text or cursor history', not history.path.exists())
        if errors:
            raise AssertionError('A native callback failed.')
        check('loaded current-owner module bytes are unchanged by both native visits', inventory() == origins)
        result = {'schema': 'carr-native-live-desktop-controls/1', 'status': 'PASS',
            'mode': 'source' if source is not None else 'installed', 'checks': checks,
            'metrics': metrics, 'origins': origins, 'native_clipboard': 'EXECUTED_SYNTHETIC_TEXT',
            'native_hotkey_registration': 'EXECUTED', 'hotkey_dispatch': 'SYNTHETIC_NATIVE_EVENT',
            'native_tray_set_remove': 'EXECUTED', 'tray_object_deletion': 'REQUESTED_THROUGH_WX',
            'existing_desktop_worker': 'EXECUTED', 'actual_sapi_pcm': 'EXECUTED',
            'physical_keyboard': 'NOT_RUN', 'physical_playback': 'NOT_RUN', 'manual_nvda': 'NOT_RUN'}
    except BaseException:
        errors.append(traceback.format_exc())
        result = {'schema': 'carr-native-live-desktop-controls/1', 'status': 'FAIL',
                  'checks': checks, 'metrics': metrics, 'origins': origins, 'errors': errors}
    finally:
        reading_input.show_reading_input, live_reading.show_live_reader = original_input, original_reader
        quiet = False
        try:
            for capture in captures:
                capture.close()
            for window in windows:
                if not window.closed:
                    window.close()
            pump(lambda: all(window.closed and window.future is None and window.session is None
                             for window in windows)
                         and all(capture.future is None or capture.future.done() for capture in captures))
            quiet = True
        except BaseException:
            result['status'] = 'FAIL'
            errors.append(traceback.format_exc())
            result['errors'] = errors
        # Reader and clipboard work use different existing executors. Never
        # destroy the host or unlink this explicit root before both are quiet.
        # A failed drain retains the root and the original watchdog; it does not
        # let an automatic temporary-directory finalizer race a native owner.
        result['cleanup'] = 'QUIESCENT' if quiet else 'PENDING_ROOT_RETAINED'
        if quiet:
            if frame is not None:
                frame._closing = True
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                gui.Yield()
            if clipboard_owned[0] is not None and reading_input.clipboard_sequence() == clipboard_owned[0]:
                if wx.TheClipboard.Open():
                    try:
                        wx.TheClipboard.Clear()
                    finally:
                        wx.TheClipboard.Close()
            if temporary is not None:
                shutil.rmtree(temporary)
            faulthandler.cancel_dump_traceback_later()
        socket.create_connection, socket.socket.connect, socket.socket.connect_ex = old_connect
    final = inventory()
    if final != origins:
        result['status'] = 'FAIL'
        result.setdefault('errors', []).append('Loaded source bytes changed during native cleanup.')
    result['origins_after'] = final
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True) + '\n'
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(encoded)
    print(encoded, flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
