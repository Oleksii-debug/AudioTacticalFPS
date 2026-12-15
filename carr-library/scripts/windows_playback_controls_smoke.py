"""Installed native playback controls with real local FFmpeg preparation.

This probe does not start an output device. Existing native player acceptance
covers that owner separately; physical sound and screen-reader use are NOT_RUN.
"""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import sysconfig
import tempfile
from time import monotonic
import traceback
import wave


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--focus', action='store_true',
                        help='Also exercise actual native focus and wx navigation; not physical keys or NVDA.')
    parser.add_argument('--source', type=Path,
                        help='Explicit checkout override; the default tests the installed package.')
    args = parser.parse_args()
    if os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows required.'}))
        return 77
    source = None
    if args.source is not None:
        source = (args.source.resolve() / 'src').resolve()
        if not (source / 'carr_library' / 'audio' / 'playback_processing.py').is_file():
            parser.error('--source must name the carr-library checkout.')
        sys.path.insert(0, str(source))
    import wx
    from carr_library.audio import playback_processing
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.player import WavePlayer
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations import ResourceBroker
    from carr_library.ui.playback_controls import PlaybackControlsDialog, PlaybackWorkspace

    checks, failures, timers = [], [], []
    state = {'window': None, 'phase': 'ready', 'active': True, 'done': False}
    deadline = monotonic() + 90
    gui = wx.App(False)
    frame = wx.Frame(None, title='Synthetic independent playback acceptance')
    opener = None
    if args.focus:
        panel = wx.Panel(frame)
        layout = wx.BoxSizer(wx.VERTICAL)
        opener = wx.Button(panel, label='Open independent playback controls')
        opener.SetName('Open independent playback controls')
        following = wx.Button(panel, label='Next parent control')
        layout.Add(opener, 0, wx.ALL, 8)
        layout.Add(following, 0, wx.ALL, 8)
        panel.SetSizer(layout)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        frame.SetSizer(outer)
    frame.Show()
    gui.SetTopWindow(frame)

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def focused(control):
        # A native spin control may delegate focus to its embedded edit.
        current = wx.Window.FindFocus()
        while current is not None:
            if current == control:
                return True
            current = current.GetParent()
        return False

    def press(button):
        if not isinstance(button, wx.Button) or not button.IsEnabled():
            raise AssertionError('Expected an enabled native playback button.')
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        if not button.GetEventHandler().ProcessEvent(event):
            raise AssertionError('Native playback action was not handled.')

    def schedule():
        timers.append(wx.CallLater(25, drive))

    with tempfile.TemporaryDirectory(prefix='carr-native-independent-playback-') as temporary:
        root = Path(temporary).resolve()
        library = root / 'library'
        library.mkdir()
        original = root / 'Україна — original.wav'
        with wave.open(str(original), 'wb') as stream:
            stream.setparams((1, 2, 8000, 8000, 'NONE', 'PCM'))
            stream.writeframes(b'\x20\x00' * 8000)
        before = sha256(original.read_bytes()).hexdigest()
        player = WavePlayer()
        player.set_playlist([original])
        ffmpeg = resolve_ffmpeg()
        check('the prepared reviewed local FFmpeg runtime is available', ffmpeg is not None)
        installed = Path(sysconfig.get_paths()['purelib']).resolve()
        expected = installed if source is None else source
        check('the selected installed or checkout playback core is used',
              Path(playback_processing.__file__).resolve().is_relative_to(expected))
        workspace = PlaybackWorkspace(player, original, library_root=library, ffmpeg=ffmpeg)

        def drive():
            if not state['active']:
                return
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('Native playback preparation exceeded its bounded acceptance deadline.')
                window, phase = state['window'], state['phase']
                if window is None or not window.dialog.IsModal():
                    schedule()
                    return
                if phase == 'ready':
                    check('owned native modal and Unicode source label',
                          window.dialog.GetParent() is frame
                          and window.dialog.GetName() == 'Independent playback controls for the selected recording'
                          and window.workspace.source.name == original.name)
                    check('six typed numeric controls have accessible names',
                          len(window.fields) == 6 and all(isinstance(field, wx.SpinCtrlDouble)
                          and field.GetName() for field in window.fields.values()))
                    check('all eight actions are real named native buttons',
                          len(window.buttons) == 8 and all(isinstance(button, wx.Button)
                          and button.GetName() for button in window.buttons.values()))
                    if args.focus:
                        check('modal disables its parent while independent controls own it',
                              not frame.IsEnabled())
                        window.fields['speed'].SetFocus()
                        state['phase'] = 'focus_initial'
                    else:
                        state['phase'] = 'configure'
                elif phase == 'focus_initial':
                    check('actual native focus reaches the named speed control',
                          focused(window.fields['speed']))
                    window.fields['speed'].Navigate(wx.NavigationKeyEvent.IsForward)
                    state['phase'] = 'focus_forward'
                elif phase == 'focus_forward':
                    check('forward native navigation reaches pitch',
                          focused(window.fields['pitch']))
                    window.fields['pitch'].Navigate(wx.NavigationKeyEvent.IsBackward)
                    state['phase'] = 'focus_backward'
                elif phase == 'focus_backward':
                    check('backward native navigation returns to speed',
                          focused(window.fields['speed']))
                    state['phase'] = 'configure'
                elif phase == 'configure':
                    window.fields['speed'].SetValue(1.25)
                    window.fields['pitch'].SetValue(3)
                    window.fields['volume'].SetValue(.5)
                    window.fields['pan'].SetValue(-.25)
                    window.fields['bytes'].SetValue(8)
                    window.fields['seconds'].SetValue(20)
                    press(window.buttons['prepare'])
                    state['phase'] = 'prepared'
                elif phase == 'prepared':
                    if window.busy:
                        schedule()
                        return
                    selected = workspace.selection
                    if selected is None:
                        raise AssertionError('Actual preparation did not produce a checked derivative: ' +
                                             window.status.GetValue()[:1000])
                    pcm = selected.prepared
                    check('actual FFmpeg PCM has the exact independent speed frame mapping',
                          (wav_info(pcm.audio).frames, wav_info(pcm.audio).channels) == (6400, 2))
                    check('typed requested pitch volume and balance survived native controls',
                          (pcm.controls.pitch_semitones, pcm.controls.volume, pcm.controls.pan) == (3, .5, -.25))
                    check('prepared PCM is pinned without automatic playback',
                          pcm.ready() == pcm.audio and player.path is None
                          and player.status().state == 'stopped')
                    check('original-time endpoints remain inclusive with an honest qualification',
                          pcm.source_to_audio(1) == .8 and pcm.audio_to_source(.8) == 1
                          and pcm.source_time_accuracy == 'estimated_after_time_stretch')
                    check('prepared fields freeze until explicit New settings',
                          all(not field.IsEnabled() for field in window.fields.values()))
                    window.position.ChangeValue('.25')
                    if args.focus:
                        window.position.SetFocus()
                        state['phase'] = 'focus_prepared'
                    else:
                        state['phase'] = 'seek_before_play'
                elif phase == 'focus_prepared':
                    check('prepared original-time position accepts native focus', focused(window.position))
                    window.report('Synthetic status update without a focus request.')
                    window.tick()
                    check('status refresh neither steals focus nor changes the typed position',
                          focused(window.position) and window.position.GetValue() == '.25')
                    state['phase'] = 'seek_before_play'
                elif phase == 'seek_before_play':
                    selected_pcm = workspace.selection
                    press(window.buttons['seek'])
                    check('seeking before explicit Play is rejected through native status',
                          'Start the prepared recording' in window.status.GetValue())
                    # Invalid positions must be rejected before the native output
                    # owner is called. Do not start a physical device in CI.
                    for invalid in ('not a number', 'nan', 'inf', '-0.01', '1.01'):
                        window.position.ChangeValue(invalid)
                        press(window.buttons['play'])
                        check('invalid native Play position rejected: ' + invalid,
                              ('could not convert string to float' in window.status.GetValue()
                               if invalid == 'not a number'
                               else 'Original recording position' in window.status.GetValue())
                              and player.path is None and player.status().state == 'stopped')
                        check('invalid position retains the pinned PCM: ' + invalid,
                              workspace.selection is selected_pcm
                              and selected_pcm.prepared.ready() == selected_pcm.prepared.audio)
                    window.position.ChangeValue('.25')
                    press(window.buttons['pause'])
                    check('Pause before Play is rejected without opening a device',
                          'Start the prepared recording' in window.status.GetValue()
                          and player.path is None and player.status().state == 'stopped')
                    press(window.buttons['stop'])
                    check('native Stop before Play preserves checked PCM and the stopped state',
                          'Prepared playback stopped' in window.status.GetValue()
                          and workspace.selection is selected_pcm
                          and selected_pcm.prepared.ready() == selected_pcm.prepared.audio
                          and player.path is None and player.status().state == 'stopped')
                    check('Stop does not overwrite the typed original position',
                          window.position.GetValue() == '.25')
                    state['pcm'] = workspace.selection.prepared.audio
                    press(window.buttons['reset'])
                    state['phase'] = 'reset'
                elif phase == 'reset':
                    if window.busy:
                        schedule()
                        return
                    check('discard waits for owned Stop then releases private PCM',
                          workspace.selection is None and not state['pcm'].exists())
                    check('New settings re-enables all six typed fields',
                          all(field.IsEnabled() for field in window.fields.values()))
                    press(window.buttons['prepare'])
                    check('second preparation starts as an owned background operation', window.busy)
                    check('busy preparation disables competing media actions and permits Cancel',
                          window.buttons['cancel'].IsEnabled()
                          and all(not window.buttons[name].IsEnabled()
                                  for name in ('prepare', 'reset', 'play', 'pause', 'seek', 'stop')))
                    # This runs in the same GUI callback as Prepare. The worker's
                    # CallAfter cannot adopt its result until this callback returns.
                    press(window.buttons['cancel'])
                    check('explicit native Cancel records cancellation without closing the modal',
                          window.cancelled.is_set() and window.dialog.IsModal()
                          and not window.close_requested)
                    state['phase'] = 'cancelled'
                elif phase == 'cancelled':
                    if window.busy:
                        schedule()
                        return
                    check('cancelled preparation never publishes a private playback selection',
                          workspace.selection is None and player.path is None
                          and player.status().state == 'stopped')
                    check('cancelled preparation releases all shared resource reservations',
                          ResourceBroker.for_app(library).snapshot()['leases'] == [])
                    check('settled cancellation restores editable settings and permits retry',
                          all(field.IsEnabled() for field in window.fields.values())
                          and window.buttons['prepare'].IsEnabled()
                          and not window.buttons['cancel'].IsEnabled())
                    press(window.buttons['prepare'])
                    check('retry clears cancellation and starts a fresh owned operation',
                          window.busy and not window.cancelled.is_set())
                    state['phase'] = 'closing'
                    press(window.buttons['close'])
                    check('Close waits for the actual background operation',
                          window.dialog.IsModal() and window.close_requested)
                    state['done'] = True
                    return
                schedule()
            except BaseException:
                failures.append(traceback.format_exc())
                state['active'] = False
                if state['window'] is not None:
                    state['window'].close()

        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='native-playback-controls') as executor:
            window = PlaybackControlsDialog(frame, workspace, executor=executor)
            state['window'] = window
            try:
                if args.focus:
                    frame.Raise()
                    opener.SetFocus()
                    gui.Yield()
                    check('native focus is on the originating parent control before the modal',
                          focused(opener))
                window.show(on_ready=lambda _: schedule())
            finally:
                state['active'] = False
                for timer in timers:
                    timer.Stop()
        if args.focus:
            gui.Yield()
            check('closing the modal returns actual native focus to its originating parent control',
                  frame.IsEnabled() and focused(opener))
        check('native Close settles file and worker owners before returning',
              window.closed and workspace.closed and workspace.selection is None and not window.busy)
        check('the exact original queue is restored without an automatic start',
              player.playlist == (original,) and player.path is None
              and player.status().state == 'stopped')
        check('the source recording is byte-identical',
              sha256(original.read_bytes()).hexdigest() == before)
        check('preparation released the shared resource reservation',
              ResourceBroker.for_app(library).snapshot()['leases'] == [])
        player.close()
    # Exercise the production Studio refresh against actual native wx.Choice
    # controls and the real localization table, without constructing a studio
    # project or starting an audio output device. This is a control-boundary
    # probe, not full Studio dialog or physical keyboard/NVDA acceptance.
    from types import SimpleNamespace
    from carr_library.ui import audio_studio
    check('studio segment refresh uses the selected checkout or installed implementation',
          Path(audio_studio.__file__).resolve().is_relative_to(expected))
    choice_owner = wx.Dialog(frame, title='Synthetic studio segment choice')
    try:
        playlist_choice = wx.Choice(choice_owner)
        segment_choice = wx.Choice(choice_owner)
        player_model = SimpleNamespace(playlist=(original,), playlist_index=0,
                                       path=original, segments=())
        locale = SimpleNamespace(ui_language='en')
        studio_view = SimpleNamespace(parent=locale, playback=player_model,
                                      playlist_choice=playlist_choice, segment_choice=segment_choice)
        for rate in (8000, 44100, 48000, 96000, 192000):
            for language in ('en', 'uk'):
                locale.ui_language = language
                player_model.path = original
                player_model.segments = ((0.0, 'Початок'), (1 / rate, 'Мітка'),
                                         (2 / rate, 'Мітка'), (1.0, 'End'))
                tag = f'{language}/{rate}'
                audio_studio.AudioStudioDialog._refresh_playback_choices(studio_view)
                unit = 'с' if language == 'uk' else 'seconds'
                raw = [f'{seconds:.2f} {unit} — {title}' for seconds, title in player_model.segments]
                check('native studio segment labels distinguish adjacent frames: ' + tag,
                      segment_choice.GetItems() == [raw[0], '2. ' + raw[1], '3. ' + raw[2], raw[3]])
                for index in (1, 2):
                    segment_choice.SetSelection(index)
                    audio_studio.AudioStudioDialog._refresh_playback_choices(studio_view)
                    check(f'native studio refresh retains exact segment {index}: ' + tag,
                          segment_choice.GetSelection() == index)
                player_model.path = original.with_name('Replacement.wav')
                audio_studio.AudioStudioDialog._refresh_playback_choices(studio_view)
                check('native studio resets selection for a new source: ' + tag,
                      segment_choice.GetSelection() == 0)
                player_model.segments = ()
                audio_studio.AudioStudioDialog._refresh_playback_choices(studio_view)
                check('native studio clears unavailable segments: ' + tag,
                      segment_choice.GetCount() == 0 and segment_choice.GetSelection() == wx.NOT_FOUND)

        # Qualify the integrated playlist selection fix using actual wx.Choice.
        # Only the queue state is synthetic; no recording is opened here.
        paths = (original.parent / 'a' / 'Одна.wav',
                 original.parent / 'b' / 'Одна.wav',
                 original.parent / 'c' / 'Третя.wav')
        cases = (
            (None, 1, 'unchanged', 1),
            (None, 2, 'unchanged', 2),
            (0, 1, 'unchanged', 1),
            (0, 2, 'unchanged', 2),
            (0, 2, 'active-change', 1),
            (0, 2, 'replacement', 0),
            (0, 2, 'reorder', 0),
            (0, 2, 'new-owner', 0),
            (0, 2, 'empty', wx.NOT_FOUND),
            (0, 2, 'changed-labels', 2),
            (0, 2, 'invalid-selection', 0),
            (0, 2, 'invalid-active', 0),
        )
        for active, selected, change, expected_selection in cases:
            tag = f'{active}/{selected}/{change}'
            model = SimpleNamespace(playlist=paths, playlist_index=active,
                                    _queue=tuple(object() for _ in paths),
                                    path=original, segments=())
            view = SimpleNamespace(parent=locale, playback=model,
                                   playlist_choice=playlist_choice, segment_choice=segment_choice)
            audio_studio.AudioStudioDialog._refresh_playback_choices(view)
            check('native playlist initializes explicit numbered Unicode names: ' + tag,
                  playlist_choice.GetItems() == ['1. Одна.wav', '2. Одна.wav', '3. Третя.wav']
                  and playlist_choice.GetSelection() == (0 if active is None else active))
            playlist_choice.SetSelection(selected)
            if change == 'active-change':
                model.playlist_index = 1
            elif change == 'replacement':
                model._queue = tuple(object() for _ in paths)
            elif change == 'reorder':
                model.playlist = tuple(reversed(paths))
                model._queue = tuple(reversed(model._queue))
            elif change == 'new-owner':
                view.playback = SimpleNamespace(**vars(model))
            elif change == 'empty':
                model.playlist, model._queue, model.playlist_index = (), (), None
            elif change == 'changed-labels':
                playlist_choice.SetString(1, 'Stale displayed label')
            elif change == 'invalid-selection':
                playlist_choice.SetSelection(wx.NOT_FOUND)
            elif change == 'invalid-active':
                model.playlist_index = 99
            audio_studio.AudioStudioDialog._refresh_playback_choices(view)
            check('native playlist retains or resets exact choice: ' + tag,
                  playlist_choice.GetSelection() == expected_selection)
            check('native playlist matches current recording order: ' + tag,
                  playlist_choice.GetItems() == [
                      f'{index + 1}. {path.name}' for index, path in enumerate(view.playback.playlist)])
            audio_studio.AudioStudioDialog._refresh_playback_choices(view)
            check('native playlist repeated refresh is stable: ' + tag,
                  playlist_choice.GetSelection() == expected_selection)

        # Native device choice admission from Studio's production methods.
        # The device owner below only records calls: no hardware is opened.
        from carr_library.audio.playback_devices import PlaybackDevice
        named_output = PlaybackDevice(7, 'Synthetic named output', 'synthetic-interface-7', 1, 2, 3, 2)
        changed_output = PlaybackDevice(7, 'Synthetic named output', 'synthetic-interface-8', 1, 2, 3, 2)

        def output_view():
            selector = wx.Choice(choice_owner, choices=['System default', 'Synthetic named output'])
            selector.SetSelection(1)
            calls, errors, pending, cancellations = [], [], [], []
            output = SimpleNamespace(native=object(),
                                     play=lambda *args, **kwargs: calls.append((args, kwargs)))
            view = SimpleNamespace(
                parent=locale, closed=False, editing_dirty=False, playback=output,
                playback_device=selector, playback_device_ids=[None, 7],
                playback_device_bindings=[None, named_output],
                controller=SimpleNamespace(result={
                    'output': str(original),
                    'chapters': [{'start_frame': 0, 'title': 'Початок'}],
                    'playback_markers': [{'frame': 1, 'label': 'Boundary'}]}),
                _with_quiet_output=pending.append, _error=errors.append,
                _cancel_content_request=lambda: cancellations.append(True),
                _refresh_playback_choices=lambda: None, refresh_playback=lambda: None,
                _message=lambda *args, **kwargs: None)
            view._selected_playback_binding = lambda selected: audio_studio.AudioStudioDialog._selected_playback_binding(view, selected)
            view._play_after_progress = lambda event: audio_studio.AudioStudioDialog._play_after_progress(view, event)
            return view, selector, calls, errors, pending, cancellations

        for invalid in ('no-selection', 'empty-control', 'short-inventory'):
            view, selector, calls, errors, pending, cancellations = output_view()
            if invalid == 'no-selection':
                selector.SetSelection(wx.NOT_FOUND)
            elif invalid == 'empty-control':
                selector.Clear()
            else:
                view.playback_device_ids = [None]
                view.playback_device_bindings = [None]
            audio_studio.AudioStudioDialog.play(view)
            check('native Studio rejects missing output before scheduling: ' + invalid,
                  not pending and not calls and cancellations == [True])
            check('native Studio reports invalid output explicitly: ' + invalid,
                  len(errors) == 1 and str(errors[0]) == 'Choose an available playback output.')
            selector.Destroy()

        for change in ('selection', 'cleared-selection', 'cleared-control',
                       'inventory-value', 'inventory-owner', 'binding-value', 'binding-owner',
                       'native-owner', 'closed'):
            view, selector, calls, errors, pending, cancellations = output_view()
            audio_studio.AudioStudioDialog.play(view)
            check('native Studio defers explicit named output: ' + change,
                  len(pending) == 1 and not calls and not errors)
            if change == 'selection':
                selector.SetSelection(0)
            elif change == 'cleared-selection':
                selector.SetSelection(wx.NOT_FOUND)
            elif change == 'cleared-control':
                selector.Clear()
            elif change == 'inventory-value':
                view.playback_device_ids[1] = 9
            elif change == 'inventory-owner':
                view.playback_device_ids = [None, 7]
            elif change == 'binding-value':
                view.playback_device_bindings[1] = changed_output
            elif change == 'binding-owner':
                view.playback_device_bindings = [None, named_output]
            elif change == 'native-owner':
                view.playback.native = object()
            else:
                view.closed = True
            pending[0]()
            check('native Studio does not retarget deferred output: ' + change,
                  not calls and len(errors) == 1 and 'Playback changed' in str(errors[0]))
            selector.Destroy()

        # The preceding segment-label matrix ends in Ukrainian. Explicitly
        # exercise both locales instead of assuming its last locale is English.
        for language, marker_label in (('en', 'Marker: Boundary'),
                                       ('uk', 'Маркер: Boundary')):
            locale.ui_language = language
            for index, device in ((0, None), (1, named_output)):
                tag = f'{language}/{index}'
                view, selector, calls, errors, pending, cancellations = output_view()
                selector.SetSelection(index)
                audio_studio.AudioStudioDialog.play(view)
                check('native Studio schedules explicit output without opening it: ' + tag,
                      len(pending) == 1 and not calls and not errors)
                pending[0]()
                check('native Studio preserves output and exact chapter/marker frames: ' + tag,
                      calls == [((original,), {'device_id': device,
                                 'segment_frames': [(0, 'Початок'), (1, marker_label)]})]
                      and calls[0][1]['device_id'] is device
                      and not errors and not cancellations)
                selector.Destroy()

        # Native pause/resume uses the production button factory, event handler,
        # quiet-output request ownership, and session admission. Only the PCM
        # device and progress scheduler are synthetic; no hardware is opened.
        from threading import RLock

        class PendingResume:
            def __init__(self, action, alive, failed):
                self.action, self.alive, self.failed = action, alive, failed
                self.closed = False

            def close(self):
                self.closed = True

        resume_cases = ('unchanged', 'queue', 'thread', 'stop-generation',
                        'project', 'device', 'segments', 'state', 'playing', 'starting')
        for language in ('en', 'uk'):
            locale.ui_language = language
            for change in resume_cases:
                tag = f'{language}/{change}'
                calls, errors, messages = [], [], []
                owner = audio_studio.AudioStudioDialog.__new__(audio_studio.AudioStudioDialog)
                owner.parent, owner.wx, owner.controls = locale, wx, []
                owner.closed = owner.busy = False
                owner.controller = SimpleNamespace(result=None)
                owner._content_request = None
                owner._error, owner._message = errors.append, messages.append
                status = SimpleNamespace(state=change if change in ('playing', 'starting') else 'paused',
                                         path=str(original), device_id=7)
                model = SimpleNamespace(
                    native=SimpleNamespace(_lock=RLock(), _thread=object(), _stop_generation=0),
                    path=original, _queue=(original,), playlist_index=0,
                    segments=((0.0, 'Початок'),), _device_id=7, process=None,
                    status=lambda: status,
                    resume=lambda: calls.append('resume') or True,
                    pause=lambda: calls.append('pause') or True)
                owner.playback = model
                owner.operation_progress = SimpleNamespace(media_action=PendingResume)
                layout = wx.BoxSizer(wx.VERTICAL)
                button = owner._button(choice_owner, layout, 'Pause / resume playback', owner.pause_resume)
                try:
                    label = ('Призупинити або продовжити відтворення' if language == 'uk'
                             else 'Pause / resume playback')
                    check('native Studio pause button has the localized accessible name: ' + tag,
                          isinstance(button, wx.Button) and button.GetName() == label
                          and button.GetLabel() == label and owner.controls == [button])
                    press(button)
                    if change in ('playing', 'starting'):
                        check('native Studio pauses immediately without scheduling a resume: ' + tag,
                              calls == ['pause'] and owner._content_request is None and not errors)
                        check('native Studio reports the requested pause: ' + tag,
                              messages == [('Запитано паузу відтворення.' if language == 'uk'
                                            else 'Playback pause requested.')])
                        continue
                    request = owner._content_request
                    check('native Studio schedules a paused session without dispatching it: ' + tag,
                          isinstance(request, PendingResume) and request.alive()
                          and not calls and not errors)
                    if change == 'queue':
                        model._queue = tuple(list(model._queue))
                    elif change == 'thread':
                        model.native._thread = object()
                    elif change == 'stop-generation':
                        model.native._stop_generation += 1
                    elif change == 'project':
                        owner.controller.project_id = 'replacement'
                    elif change == 'device':
                        model._device_id = 8
                    elif change == 'segments':
                        model.segments = ((.25, 'Replacement'),)
                    elif change == 'state':
                        status.state = 'playing'
                    # Exercise late and duplicate delivery at the real action
                    # boundary, not a mock of the production resume method.
                    request.action()
                    request.action()
                    if change == 'unchanged':
                        check('native Studio resumes the unchanged session exactly once: ' + tag,
                              calls == ['resume'] and not errors
                              and messages == [('Запитано продовження відтворення.' if language == 'uk'
                                                else 'Playback resume requested.')])
                    elif change == 'state':
                        check('native Studio never turns a delayed resume into a pause: ' + tag,
                              not calls and not errors and not messages)
                    else:
                        check('native Studio refuses a replaced session exactly once: ' + tag,
                              not calls and not messages and len(errors) == 1
                              and 'Playback changed' in str(errors[0]))
                    check('native Studio consumes the quiet-output ownership once: ' + tag,
                          owner._content_request is None and owner._content_token is None
                          and not request.alive())
                finally:
                    layout.Detach(button)
                    button.Destroy()

        # Explicit chapter/marker selection and loop/timer values are captured
        # at the native command boundary. The scheduler/device are synthetic.
        nav_cases = (
            ('selected', 'choice', (('segment', 1),)),
            ('selected', 'segments', ()),
            ('selected', 'invalid', ()),
            ('previous', 'unchanged', (('previous',),)),
            ('next', 'unchanged', (('next',),)),
            ('next', 'queue', ()),
            ('loop', 'edit', (('loop', 0.125, 0.875),)),
            ('loop', 'thread', ()),
            ('clear', 'unchanged', (('clear',),)),
            ('clear', 'device', ()),
            ('sleep', 'edit', (('sleep', 90.0),)),
            ('sleep', 'zero', (('sleep', None),)),
            ('sleep', 'project', ()),
        )
        nav_labels = {
            'selected': ('Go to selected segment', 'Перейти до вибраного сегмента', 'selected_segment'),
            'previous': ('Previous segment', 'Попередній сегмент', 'previous_segment'),
            'next': ('Next segment', 'Наступний сегмент', 'next_segment'),
            'loop': ('Repeat A–B range', 'Повторювати діапазон A–B', 'apply_loop'),
            'clear': ('Clear A–B repeat', 'Очистити повтор A–B', 'clear_loop'),
            'sleep': ('Apply sleep timer', 'Застосувати таймер сну', 'apply_sleep'),
        }
        for language in ('en', 'uk'):
            locale.ui_language = language
            for command, change, expected_calls in nav_cases:
                tag = f'{language}/{command}/{change}'
                calls, errors, messages, refreshed = [], [], [], []
                owner = audio_studio.AudioStudioDialog.__new__(audio_studio.AudioStudioDialog)
                owner.parent, owner.wx, owner.controls = locale, wx, []
                owner.closed = owner.busy = False
                owner.controller = SimpleNamespace(result=None)
                owner._content_request = None
                owner._error, owner._message = errors.append, messages.append
                owner._refresh_playback_choices = lambda: refreshed.append('choices')
                owner.read_playback_status = lambda: refreshed.append('status')
                model = SimpleNamespace(
                    native=SimpleNamespace(_lock=RLock(), _thread=object(), _stop_generation=0),
                    path=original, _queue=(original,), playlist_index=0,
                    segments=((0.0, 'Chapter'), (1 / 48000, 'Мітка'), (2 / 48000, 'Мітка')),
                    _device_id=7, process=None,
                    seek_segment=lambda index: calls.append(('segment', index)) or True,
                    previous_segment=lambda: calls.append(('previous',)) or True,
                    next_segment=lambda: calls.append(('next',)) or True,
                    set_ab_loop=lambda a, b: calls.append(('loop', a, b)) or True,
                    clear_ab_loop=lambda: calls.append(('clear',)) or True,
                    set_sleep_timer=lambda seconds: calls.append(('sleep', seconds)) or True)
                owner.playback = model
                owner.operation_progress = SimpleNamespace(media_action=PendingResume)
                owner.segment_choice = wx.Choice(choice_owner, choices=['Chapter', '2. Мітка', '3. Мітка'])
                owner.segment_choice.SetSelection(wx.NOT_FOUND if change == 'invalid' else 1)
                owner.loop_start = wx.TextCtrl(choice_owner, value='0.125')
                owner.loop_end = wx.TextCtrl(choice_owner, value='0.875')
                owner.sleep_minutes = wx.TextCtrl(choice_owner, value='0' if change == 'zero' else '1.5')
                layout = wx.BoxSizer(wx.VERTICAL)
                en, uk, method = nav_labels[command]
                button = owner._button(choice_owner, layout, en, getattr(owner, method))
                try:
                    label = uk if language == 'uk' else en
                    check('native navigation localized button: ' + tag,
                          button.GetName() == label and button.GetLabel() == label)
                    press(button)
                    if change == 'invalid':
                        check('native unselected segment is refused before scheduling: ' + tag,
                              owner._content_request is None and not calls and len(errors) == 1)
                        continue
                    request = owner._content_request
                    check('native navigation schedules without early dispatch: ' + tag,
                          isinstance(request, PendingResume) and request.alive()
                          and not calls and not errors)
                    if change == 'choice':
                        owner.segment_choice.SetSelection(2)
                    elif change == 'segments':
                        model.segments = ((0.0, 'Replacement'),)
                    elif change == 'queue':
                        model._queue = tuple(list(model._queue))
                    elif change == 'edit':
                        owner.loop_start.ChangeValue('0.25')
                        owner.loop_end.ChangeValue('0.5')
                        owner.sleep_minutes.ChangeValue('5')
                    elif change == 'thread':
                        model.native._thread = object()
                    elif change == 'device':
                        model._device_id = 8
                    elif change == 'project':
                        owner.controller.project_id = 'replacement'
                    request.action()
                    request.action()
                    check('native navigation dispatches only the original admitted command: ' + tag,
                          tuple(calls) == expected_calls)
                    check('native navigation reports stale session or refreshes exactly once: ' + tag,
                          (not errors and refreshed == ['choices', 'status'] and not messages)
                          if expected_calls else (len(errors) == 1 and not refreshed and not messages))
                    check('native navigation consumes request ownership: ' + tag,
                          owner._content_request is None and owner._content_token is None
                          and not request.alive())
                finally:
                    layout.Detach(button)
                    button.Destroy()
                    for control in (owner.segment_choice, owner.loop_start, owner.loop_end, owner.sleep_minutes):
                        control.Destroy()

        # Actual installed queue buttons and native selections; the receipt,
        # verification worker, scheduler and device remain controlled fixtures.
        from threading import Event
        from carr_library.ui.playback_queue import install_queue_controls
        queue_labels = {
            'en': ('Save queue and position', 'Restore saved queue', 'Resume saved position'),
            'uk': ('Зберегти чергу й позицію', 'Відновити збережену чергу',
                   'Продовжити відтворення зі збереженої позиції'),
        }
        queue_cases = ('restore', 'default', 'named', 'invalid', 'end',
                       'no-cursor', 'changed-selection', 'changed-session',
                       'changed-binding', 'changed-binding-owner')
        for language in ('en', 'uk'):
            locale.ui_language = language
            for case in queue_cases:
                tag = f'{language}/{case}'
                calls, errors, messages, installs, jobs = [], [], [], [], []
                owner = audio_studio.AudioStudioDialog.__new__(audio_studio.AudioStudioDialog)
                owner.parent, owner.wx, owner.controls = locale, wx, []
                owner.closed = owner.busy = False
                owner.cancelled = Event()
                owner.controller = SimpleNamespace(project_id='queue', project_path='queue.json', result=None)
                owner._content_request = None
                owner._error = errors.append
                owner._message = lambda message, **kw: messages.append(message)
                owner._refresh_playback_choices = lambda: None
                owner.read_playback_status = lambda: None
                owner.operation_progress = SimpleNamespace(media_action=PendingResume)
                owner.playback_device = wx.Choice(choice_owner, choices=['Default', 'Named'])
                owner.playback_device.SetSelection(wx.NOT_FOUND if case in ('restore', 'invalid')
                                                   else (0 if case == 'default' else 1))
                owner.playback_device_ids = [None, 7]
                owner.playback_device_bindings = [None, named_output]
                owner.playlist_choice = wx.Choice(choice_owner, choices=['Україна'])
                model = SimpleNamespace(
                    native=SimpleNamespace(_lock=RLock(), _thread=object(), _stop_generation=0),
                    path=None, _queue=(), playlist_index=None, segments=(), _device_id=None, process=None,
                    play_index=lambda index, **kw: calls.append((index, kw)) or True)

                def install(paths):
                    installs.append(paths)
                    model._queue = tuple(list(paths))

                model.set_playlist = install
                owner.playback = model

                def run(label, action, done, **kw):
                    jobs.append(label)
                    done(action())
                    return True

                owner._run = run
                layout = wx.BoxSizer(wx.VERTICAL)
                manager = install_queue_controls(owner, choice_owner, layout)
                store = SimpleNamespace()
                cursor = None if case == 'no-cursor' else (8000 if case == 'end' else 4000)
                receipt = SimpleNamespace(owner=store, state=SimpleNamespace(
                    index=0, frame=cursor, accuracy='historical_cursor', controls=manager.controls,
                    items=(SimpleNamespace(frames=8000, sample_rate=8000),)))
                store.review = lambda **kw: receipt
                store.paths = lambda value: (original,)
                manager.key, manager.store = ('queue', 'queue.json'), store
                manager._managed = lambda: store
                buttons = owner.controls[:3]
                try:
                    check('native retained queue has three localized named actions: ' + tag,
                          tuple(b.GetName() for b in buttons) == queue_labels[language]
                          and tuple(b.GetLabel() for b in buttons) == queue_labels[language])
                    press(buttons[1] if case == 'restore' else buttons[2])
                    if case == 'invalid':
                        check('native retained resume rejects missing output before verification: ' + tag,
                              not jobs and not installs and not calls and len(errors) == 1)
                        continue
                    check('native retained queue installs exact verified receipt stopped: ' + tag,
                          len(jobs) == 1 and installs == [(original,)] and not calls
                          and manager.review is receipt and owner.playlist_choice.GetSelection() == 0)
                    if case in ('restore', 'end', 'no-cursor'):
                        check('native retained queue requires an explicit admissible resume: ' + tag,
                              owner._content_request is None and not calls
                              and ((len(errors) == 1 and not messages) if case == 'no-cursor'
                                   else (not errors and len(messages) == 1)))
                        continue
                    request = owner._content_request
                    check('native retained resume awaits quiet output: ' + tag,
                          isinstance(request, PendingResume) and request.alive() and not errors and not messages)
                    if case == 'changed-selection':
                        owner.playback_device.SetSelection(0)
                    elif case == 'changed-session':
                        model.native._stop_generation += 1
                    elif case == 'changed-binding':
                        owner.playback_device_bindings[1] = changed_output
                    elif case == 'changed-binding-owner':
                        owner.playback_device_bindings = [None, named_output]
                    request.action()
                    request.action()
                    stale = case.startswith('changed-')
                    check('native retained resume dispatches the exact cursor or refuses stale intent: ' + tag,
                          (not calls and len(errors) == 1 and not messages) if stale else
                          (calls == [(0, {'device_id': None if case == 'default' else named_output,
                                          'start_seconds': 0.5})]
                           and calls[0][1]['device_id'] is (None if case == 'default' else named_output)
                           and not errors and len(messages) == 1))
                    check('native retained resume consumes its request once: ' + tag,
                          owner._content_request is None and owner._content_token is None
                          and not request.alive())
                finally:
                    layout.Clear(False)
                    for control in (*owner.controls, owner.playback_device, owner.playlist_choice):
                        control.Destroy()
    finally:
        choice_owner.Destroy()
    frame.Destroy()
    if failures:
        print('\n'.join(failures), flush=True)
    result = {'status': 'PASS' if state['done'] and not failures else 'FAIL',
              'checks': checks, 'actual_ffmpeg_pcm': 'EXECUTED', 'actual_wx_controls': 'EXECUTED',
              'native_focus': 'EXECUTED' if args.focus and state['done'] and not failures else 'NOT_RUN',
              'physical_keyboard': 'NOT_RUN', 'physical_playback': 'NOT_RUN',
              'nvda': 'NOT_RUN', 'word_alignment': 'NOT_CLAIMED'}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
