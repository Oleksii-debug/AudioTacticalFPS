"""Keyboard-addressable explicit microphone capture; no capture on dialog open."""
from concurrent.futures import ThreadPoolExecutor
import threading
import time

from ..audio.capture_types import AudioCancelled, AudioCleanupPending
from ..audio.recording import (DirectShowStartError, RecordingOptions, RecordingService,
                               RecordingState, unverified_recording_files)
from ..audio.player import WavePlayer
from ..audio.windows_recording import MicrophoneOpenError
from .operation_progress import operation_progress_for
from .recording_labels import RECORDING_UK
from .studio_dialog_language import dialog_translator


def show_recording(frame, *, on_selected=None):
    import wx
    tr = dialog_translator(frame, RECORDING_UK)
    if getattr(frame, 'working', False) or getattr(frame, 'busy', False) or getattr(frame, '_closing', False):
        frame.report(tr('Finish the current operation before opening microphone recording.'))
        return None
    library = frame.library
    progress = operation_progress_for(frame)
    if progress is None or progress.closed:
        frame.report(tr('Open recording from the active desktop progress host.'))
        return None
    dialog = wx.Dialog(frame, title=tr('Local microphone recording'), size=(820, 740))
    dialog.library = library
    body = wx.ScrolledWindow(dialog, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
    body.SetScrollRate(0, 12)
    layout = wx.BoxSizer(wx.VERTICAL)
    introduction = wx.StaticText(body, label=tr('Refresh devices and select a microphone, then choose Start. '
        'Stop saves a verified recording; Cancel discards an unfinished recording. '
        'Pause closes the microphone; Resume reopens the same selection. Paused wall time is omitted. '
        'Dry monitoring is optional and off by default; use headphones to reduce feedback. '
        'No microphone or output opens automatically.'))
    introduction.Wrap(760)
    layout.Add(introduction, 0, wx.EXPAND | wx.ALL, 8)

    def field(name, factory, **kwargs):
        layout.Add(wx.StaticText(body, label=name), 0, wx.LEFT | wx.TOP, 8)
        control = factory(body, **kwargs)
        control.SetName(name)
        layout.Add(control, 0, wx.EXPAND | wx.ALL, 6)
        return control

    microphone = field(tr('Microphone device (explicit selection required)'), wx.Choice, choices=[])
    title = field(tr('Recording title'), wx.TextCtrl, value=tr('Microphone recording'))
    minutes = field(tr('Maximum recording duration in minutes'), wx.SpinCtrl, min=1, max=180, initial=10)
    sample_rate = field(tr('Recorded 16-bit PCM WAV sample rate'), wx.Choice, choices=['48000', '44100', '24000', '16000'])
    sample_rate.SetSelection(0)
    channels = field(tr('Recorded WAV channels'), wx.Choice, choices=[tr('Mono'), tr('Stereo')])
    channels.SetSelection(0)
    monitor_enabled = field(tr('Enable dry microphone monitoring'), wx.CheckBox,
                            label=tr('Monitor the same capture through the explicitly selected output'))
    monitor_enabled.SetValue(False)
    monitor_output = field(tr('Monitoring output (explicit selection required)'), wx.Choice, choices=[])
    notice = wx.StaticText(body, label=tr('Monitoring queues at most 200 ms; actual device latency is not measured. '
        'Dropped monitoring frames never remove recorded samples. Paused takes retain up to 128 segments '
        'and one hour of total paused time; their joined copy needs additional staging space.'))
    notice.Wrap(760)
    layout.Add(notice, 0, wx.EXPAND | wx.ALL, 8)
    saved = field(tr('Saved recordings'), wx.Choice, choices=[])
    details = field(tr('Recording result and retained input path'), wx.TextCtrl,
                    value='', style=wx.TE_MULTILINE | wx.TE_READONLY)
    status = field(tr('Recording status'), wx.TextCtrl, value=tr('No microphone selected.'),
                   style=wx.TE_READONLY | wx.TE_MULTILINE)
    gauge = wx.Gauge(body, range=100)
    gauge.SetName(tr('Recording operation progress'))
    progress_label = wx.StaticText(body, label=tr('Ready'))
    layout.Add(gauge, 0, wx.EXPAND | wx.ALL, 6)
    layout.Add(progress_label, 0, wx.EXPAND | wx.ALL, 6)
    buttons = {}
    for row in ((('runtime', tr('Choose local FFmpeg...')), ('refresh', tr('Refresh microphones')),
                 ('refresh_outputs', tr('Refresh monitoring outputs'))),
                (('start', tr('Start recording')), ('pause', tr('Pause recording')), ('resume', tr('Resume recording'))),
                (('stop', tr('Stop and save recording')),
                 ('cancel', tr('Cancel unfinished recording'))),
                (('preview', tr('Listen to saved recording')), ('stop_preview', tr('Stop playback')),
                 ('use', tr('Use selected recording')), ('close', tr('Close')))):
        box = wx.BoxSizer(wx.HORIZONTAL)
        for key, label in row:
            button = wx.Button(body, label=label)
            button.SetName(label)
            buttons[key] = button
            box.Add(button, 0, wx.ALL, 4)
        layout.Add(box, 0, wx.EXPAND)
    body.SetSizer(layout)
    body.FitInside()
    outer = wx.BoxSizer(wx.VERTICAL)
    outer.Add(body, 1, wx.EXPAND)
    dialog.SetSizer(outer)
    dialog.SetEscapeId(buttons['close'].GetId())
    dialog.status = status
    dialog.report = lambda message: status.SetValue(message)
    controllers = (progress,)
    service = RecordingService(library.root)
    player = WavePlayer()
    unregister_players = tuple(controller.register_player(player) for controller in controllers)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='carr-recording')
    cancelled, stopped, paused = threading.Event(), threading.Event(), threading.Event()
    busy, alive, closing, devices, records, holds, selected_result = False, True, False, (), (), [], None
    generation = 0
    verifying_playback = False
    outputs, recording_state = (), 'idle'
    active_future = None
    cleanup_owner = cleanup_future = cleanup_retry = None
    hold_guard = threading.RLock()
    timers = set()
    content_request = None
    runtime_choice_active = False
    start_admission_active = False

    def current():
        return alive and not getattr(frame, '_closing', False) and frame.library is library

    def operation_cancelled():
        return cancelled.is_set() or not current()

    def later(milliseconds, callback):
        retained = []
        def fired():
            if retained:
                timers.discard(retained[0])
            if alive:
                callback()
        timer = wx.CallLater(milliseconds, fired)
        retained.append(timer)
        timers.add(timer)
        return timer

    def cancel_content_request():
        nonlocal content_request
        if content_request is not None:
            content_request.close()
            content_request = None

    def controls():
        for control in (microphone, title, minutes, sample_rate, channels, saved, monitor_enabled):
            control.Enable(not busy)
        buttons['runtime'].Enable(not busy)
        buttons['refresh'].Enable(not busy)
        buttons['refresh_outputs'].Enable(not busy)
        monitor_output.Enable(not busy and monitor_enabled.GetValue())
        valid_monitor = not monitor_enabled.GetValue() or 0 <= monitor_output.GetSelection() < len(outputs)
        buttons['start'].Enable(not busy and valid_monitor and 0 <= microphone.GetSelection() < len(devices))
        controllable = (busy and bool(holds) and not stopped.is_set() and not cancelled.is_set()
                        and (cleanup_owner is None or cleanup_owner.quiescent))
        buttons['pause'].Enable(controllable and recording_state in ('opening', 'recording'))
        buttons['resume'].Enable(controllable and recording_state == 'paused')
        buttons['stop'].Enable(busy and bool(holds))
        buttons['cancel'].Enable(busy)
        for key in ('preview', 'use'):
            buttons[key].Enable(not busy and 0 <= saved.GetSelection() < len(records))
        buttons['stop_preview'].Enable(not busy or verifying_playback)

    def release_holds(expected=None):
        nonlocal holds
        with hold_guard:
            if expected is not None and holds is not expected:
                return
            current, holds = holds, []
        for hold in current:
            try:
                hold.close()
            except Exception as exc:
                progress.reporting_error = tr('Progress audio release needs attention: ') + str(exc)

    def release_completed(future):
        nonlocal cleanup_owner, cleanup_future
        with hold_guard:
            if cleanup_future is future:
                return
            cleanup_future = future
            owned_holds = holds
        try:
            future.result()
        except AudioCleanupPending as exc:
            cleanup_owner = exc.cleanup_owner
            # This plain callback keeps the existing local/parent holds alive
            # after modal destruction. Only the runner establishes silence.
            cleanup_owner.add_quiescent_callback(lambda: release_holds(owned_holds))
            return
        except BaseException:
            pass
        release_holds()

    def release_when_stopped():
        if active_future is not None:
            if active_future.done():
                release_completed(active_future)
            else:
                active_future.add_done_callback(release_completed)
        else:
            release_holds()

    def poll_cleanup(owner, future):
        nonlocal busy

        def owned():
            return (alive and cleanup_owner is owner and cleanup_future is future
                    and active_future is future)

        if not owned() or not busy:
            return
        if owner.quiescent:
            release_holds()
            if not owned():
                return
            busy = False
            if current() and not closing:
                status.SetValue(tr('Microphone cleanup confirmed. No unfinished recording was published.'))
            if owned() and not busy:
                controls()
                if owned() and closing and not busy:
                    dialog.EndModal(wx.ID_CANCEL)
        else:
            later(100, lambda: poll_cleanup(owner, future))

    def display_record(event=None, *, publication_current=lambda: True):
        nonlocal generation
        if event is not None:
            generation += 1
            cancel_content_request()
        if not publication_current():
            return
        index = saved.GetSelection()
        if not publication_current():
            return
        if 0 <= index < len(records):
            value = records[index]
            audio = value['audio']
            details.SetValue(tr("{title}\n{seconds:.2f} seconds; {rate} Hz; {channels} channel(s).\n{path}\nPlayback and selection verify the retained bytes before use.", title=value['title'], seconds=audio['duration_seconds'], rate=audio['sample_rate'], channels=audio['channels'], path=value['path']))
            if not publication_current():
                return
            if value.get('schema') in ('carr-recording/2', 'carr-recording/3'):
                monitoring = value['monitoring']
                details.AppendText(tr("\n{timeline}\n{segments} retained segment(s). Monitoring {enabled}; {submitted} frames submitted, {dropped} frames dropped from monitoring only. Submitted frames do not prove audible delivery.", timeline=value['timeline'], segments=len(value['segments']), enabled=tr('enabled' if monitoring['enabled'] else 'disabled'), submitted=monitoring['submitted_frames'], dropped=monitoring['dropped_frames']))
        if publication_current():
            controls()

    def show_records(values, select_id=None):
        nonlocal records, generation
        generation += 1
        publication_generation = generation
        publication_future = active_future
        publication_busy = busy

        def authorized():
            return (current() and not closing and generation == publication_generation
                    and active_future is publication_future and busy == publication_busy)

        cancel_content_request()
        if not authorized():
            return False
        records = tuple(values)
        saved.SetItems([f"{row['title']} ({row['created'][:19]})" for row in records])
        if not authorized():
            return False
        selected = next((index for index, row in enumerate(records) if row['id'] == select_id), wx.NOT_FOUND)
        saved.SetSelection(selected)
        if not authorized():
            return False
        display_record(publication_current=authorized)
        return authorized()

    def run(operation, complete, phase, *, prepared=False, measured=False, playback=False, admission=None):
        nonlocal busy, active_future, verifying_playback
        if (busy and not prepared) or not current() or (admission is not None and not admission()):
            return
        busy = True
        verifying_playback = playback

        def settle_retired():
            nonlocal busy, verifying_playback
            # The prepared capture caller owns its quiet holds and settlement.
            # An ordinary saved-take verification has no such caller.
            if prepared:
                return
            if current() and not closing:
                status.SetValue(tr('Cancelled. Previous saved recordings are preserved.'))
            busy = False
            verifying_playback = False
            if not alive:
                return
            if closing or not current():
                dialog.EndModal(wx.ID_CANCEL)
            else:
                controls()

        controls()
        # Native control updates may synchronously deliver Stop/Close or retire the desktop.
        if admission is not None and not admission():
            settle_retired()
            return
        def observe(method, *args, **kwargs):
            try:
                return getattr(progress, method)(*args, **kwargs)
            except Exception as exc:
                progress.reporting_error = tr('Recording progress feedback is unavailable: ') + str(exc)
        event = observe('start', phase, total=None, unit='milliseconds' if measured else 'items')
        token = getattr(event, 'operation_id', event)

        def retired_before_submit():
            if admission is None or admission():
                return False
            if token is not None:
                observe('cancel', tr('Recording operation cancelled; unfinished audio discarded.'), token=token)
            settle_retired()
            return True

        if retired_before_submit():
            return
        operation_generation = generation

        def measured_progress(seconds):
            if token is not None:
                observe('update', int(seconds * 1000), None,
                        tr("Recorded {seconds:.1f} seconds; final duration is not known yet", seconds=seconds), token=token)
            def display_current():
                return (current() and busy and not closing and not cancelled.is_set()
                        and generation == operation_generation)

            def display():
                # A deferred native progress event belongs to this take only.
                # Gauge updates can also dispatch nested native handlers.
                if display_current():
                    gauge.Pulse()
                    if display_current():
                        progress_label.SetLabel(tr("Recorded {seconds:.1f} seconds; waiting for verified finalization", seconds=seconds))
            wx.CallAfter(display)
        status.SetValue(phase)
        if retired_before_submit():
            return
        try:
            future = executor.submit(lambda: operation(measured_progress)) if measured else executor.submit(operation)
            active_future = future
        except Exception:
            busy = False
            verifying_playback = False
            release_holds()
            controls()
            raise

        def finished(future):
            release_completed(future)
            def apply():
                nonlocal busy, closing, recording_state, verifying_playback
                if not alive:
                    return
                busy = False
                verifying_playback = False
                recording_state = 'idle'
                paused.clear()
                if not current():
                    closing = True
                    cancelled.set()
                    dialog.EndModal(wx.ID_CANCEL)
                    return
                def feedback_current(expected_generation):
                    return (current() and not busy and not closing
                            and active_future is future and generation == expected_generation)

                try:
                    result = future.result()
                    published = complete(result)
                    completion_generation = generation

                    def completion_current():
                        return (published is not False and feedback_current(completion_generation)
                                and not cancelled.is_set())

                    if token is not None:
                        observe('succeed', token=token)
                    if completion_current():
                        gauge.SetValue(100)
                        if completion_current():
                            progress_label.SetLabel(tr("{phase}: complete", phase=phase))
                except AudioCleanupPending as exc:
                    owner = exc.cleanup_owner
                    settlement_generation = generation
                    pending = not owner.quiescent
                    busy = True
                    if not pending:
                        release_holds()
                        busy = False

                    def cleanup_current():
                        return (alive and cleanup_owner is owner and cleanup_future is future
                                and active_future is future)

                    if token is not None:
                        observe('fail', tr('Microphone cleanup needs confirmation'), token=token)
                    if (cleanup_current() and current() and not closing
                            and generation == settlement_generation):
                        if pending:
                            status.SetValue(tr('Microphone cleanup has not confirmed silence. Media remains muted. '
                                            'Stop retries cleanup; Close retains the cleanup owner in the background.'))
                        else:
                            status.SetValue(tr('Microphone cleanup confirmed. No unfinished recording was published.'))
                    if pending and cleanup_current() and busy:
                        later(100, lambda: poll_cleanup(owner, future))
                except (AudioCancelled, InterruptedError):
                    settlement_generation = generation
                    if token is not None:
                        observe('cancel', tr('Recording operation cancelled; unfinished audio discarded.'), token=token)
                    if feedback_current(settlement_generation):
                        status.SetValue(tr('Cancelled. Previous saved recordings are preserved.'))
                except Exception as exc:
                    notice = tr('Recording operation failed')
                    diagnostic = tr(str(exc))
                    if isinstance(exc, MicrophoneOpenError):
                        notice = tr('Windows could not open the selected microphone. Check that your microphone is connected.\n'
                                    'Check microphone access for desktop apps in Windows settings.\n'
                                    'Choose Refresh microphones, then select the device again.')
                        # Only the owned guidance goes to progress speech. Keep
                        # the original Windows code and text in the dialog.
                        diagnostic = notice + ' ' + str(exc)
                    elif isinstance(exc, DirectShowStartError):
                        notice = tr('FFmpeg stopped before recording started.\n'
                                    'Check that the microphone is connected and that desktop apps can use it.\n'
                                    'Choose Refresh microphones, then select the device again.')
                        diagnostic = notice + '\n' + str(exc)
                    settlement_generation = generation
                    if token is not None:
                        observe('fail', notice, token=token)
                    if feedback_current(settlement_generation):
                        status.SetValue(diagnostic)
                controls()
                if closing and not busy:
                    dialog.EndModal(wx.ID_CANCEL)
            if alive:
                try:
                    wx.CallAfter(apply)
                except RuntimeError:
                    pass  # The plain cleanup callback already owns every release.
        future.add_done_callback(finished)

    def choose_runtime(event=None):
        nonlocal service, devices, generation, runtime_choice_active
        expected_generation = generation

        def authorized():
            return (current() and not closing and not busy and generation == expected_generation
                    and not getattr(frame, 'working', False) and not getattr(frame, 'busy', False))

        if runtime_choice_active or not authorized():
            return
        runtime_choice_active = True
        chooser = selected = error = None
        try:
            chooser = wx.FileDialog(dialog, tr('Select the installed local FFmpeg executable'),
                wildcard=tr('Windows executable (*.exe)|*.exe|All files|*'),
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            if authorized() and chooser.ShowModal() == wx.ID_OK and authorized():
                path = chooser.GetPath()
                if authorized():
                    selected = RecordingService(library.root, ffmpeg=path)
                    if authorized():
                        selected._runtime()  # Local path validation only, no process launch.
                    else:
                        selected = None
        except Exception as exc:
            error = exc
        finally:
            try:
                if chooser is not None:
                    chooser.Destroy()
            except Exception as exc:
                if error is None:
                    error = exc
            finally:
                runtime_choice_active = False

        # Native construction, modal result, path read, validation and destruction
        # can re-enter recording/desktop handlers. Never replace the service or
        # clear a newer device selection after the original authority is retired.
        if not authorized():
            return
        if error is not None:
            status.SetValue(tr(str(error)))
            return
        if selected is not None:
            service = selected
            devices = ()
            generation += 1
            cancel_content_request()
            microphone.SetItems([])
            microphone.SetSelection(wx.NOT_FOUND)
            status.SetValue(tr('Local FFmpeg selected. Refresh microphones, then explicitly choose a device.'))
            controls()

    def discover_inventory(*, output=False):
        nonlocal devices, outputs, generation, busy
        if busy or closing or not current():
            return
        generation += 1
        expected_generation = generation
        selected_service = service
        cancelled.clear()

        def authorized():
            return (current() and not closing and not cancelled.is_set()
                    and generation == expected_generation and service is selected_service)

        # Native choice and media-request callbacks may deliver a newer
        # refresh, cancellation, runtime replacement or Close synchronously.
        # Never clear a newer selection or enumerate a retired runtime.
        cancel_content_request()
        if busy or not authorized():
            return
        choice = monitor_output if output else microphone
        if output:
            outputs = ()
        else:
            devices = ()
        choice.SetItems([])
        if busy or not authorized():
            return
        choice.SetSelection(wx.NOT_FOUND)
        if busy or not authorized():
            return

        def operation():
            if not authorized():
                raise AudioCancelled('Device discovery cancelled before execution.')
            discover = selected_service.monitoring_outputs if output else selected_service.devices
            return discover(cancelled=lambda: not authorized())

        def complete(values):
            nonlocal busy, devices, outputs
            if not authorized():
                raise AudioCancelled('Device discovery cancelled before publication.')
            # Keep this publication exclusive while native choice/status
            # setters can re-enter the dialog. The internal selectable
            # inventory stays empty until every native step is still current.
            busy = True
            try:
                candidates = (tuple(item for item in values if item.selectable)
                              if output else tuple(values))
                labels = ([item.name + ' (' + str(item.index) + ')' for item in candidates]
                          if output else [item.name + ' (' + item.id[:8] + ')' for item in candidates])
                choice.SetItems(labels)
                if not authorized():
                    raise AudioCancelled('Device discovery cancelled before publication.')
                choice.SetSelection(wx.NOT_FOUND)
                if not authorized():
                    raise AudioCancelled('Device discovery cancelled before publication.')
                if output:
                    message = tr('Choose a monitoring output explicitly if monitoring is enabled. '
                        'Output discovery did not open audio.') if candidates else tr(
                        'No output with a stable identity is available. Monitoring cannot be enabled; no default was selected.')
                else:
                    message = tr('Choose a microphone explicitly, then Start. Device discovery did not record audio.')
                status.SetValue(message)
                if not authorized():
                    raise AudioCancelled('Device discovery cancelled before publication.')
                if output:
                    outputs = candidates
                else:
                    devices = candidates
            finally:
                busy = False

        run(operation, complete,
            tr('Listing local monitoring outputs' if output else 'Listing local microphones'),
            admission=authorized)

    def refresh(event=None):
        discover_inventory()

    def refresh_outputs(event=None):
        discover_inventory(output=True)

    def capture_notice(value, expected_generation):
        if not isinstance(value, RecordingState):
            return
        def apply():
            nonlocal recording_state
            def notice_current():
                return (current() and not closing and busy and bool(holds)
                        and expected_generation == generation
                        and not cancelled.is_set() and not stopped.is_set())

            if not notice_current():
                return
            recording_state = value.state
            descriptions = {
                'opening': tr('Opening the explicitly selected input and optional monitoring output.'),
                'recording': tr('Recording microphone. Pause closes the current input; Stop saves the take.'),
                'pausing': tr('Pause requested. Waiting for the input process and monitoring buffers to release.'),
                'paused': tr('Paused. The microphone and monitoring output are closed. Resume reopens the same selections.'),
                'finalizing': tr('Finalizing unchanged PCM segments and their retained source receipts.'),
            }
            status.SetValue(descriptions.get(value.state, tr('Recording state needs review.')))
            # Native feedback can dispatch Resume, Stop, Cancel or Close. A
            # retired phase cannot publish a later label or update controls.
            if not notice_current() or recording_state != value.state:
                return
            if value.state == 'paused':
                progress_label.SetLabel(tr("Paused at {seconds:.2f} retained seconds; {segments} completed segment(s).", seconds=value.frames / value.sample_rate, segments=value.segments))
                if not notice_current() or recording_state != value.state:
                    return
            controls()
        try:
            wx.CallAfter(apply)
        except RuntimeError:
            pass  # The plain capture future retains actual resource ownership.

    def pause_recording(event=None):
        nonlocal recording_state
        if not current() or not busy or not holds or recording_state not in ('opening', 'recording'):
            return
        paused.set()
        recording_state = 'pausing'
        status.SetValue(tr('Pause requested. Waiting for microphone and monitoring cleanup before acknowledgement.'))
        controls()

    def resume_recording(event=None):
        nonlocal recording_state
        if (not current() or not busy or not holds or recording_state != 'paused'
                or stopped.is_set() or cancelled.is_set()):
            return
        paused.clear()
        recording_state = 'opening'
        status.SetValue(tr('Resume requested. Rechecking the same runtime, microphone and optional monitoring output.'))
        controls()

    def start(event=None):
        nonlocal busy, generation, holds, active_future, recording_state, start_admission_active
        expected_generation = generation

        def authorized():
            return (current() and not closing and not busy and generation == expected_generation
                    and not getattr(frame, 'working', False) and not getattr(frame, 'busy', False))

        def read(getter):
            if not authorized():
                raise AudioCancelled('Recording start authority retired.')
            value = getter()
            if not authorized():
                raise AudioCancelled('Recording start authority retired.')
            return value

        if start_admission_active or not authorized():
            return
        start_admission_active = True
        try:
            index = read(microphone.GetSelection)
            if not 0 <= index < len(devices):
                status.SetValue(tr('Select a microphone before Start.'))
                return
            device = devices[index]
            seconds = read(minutes.GetValue) * 60
            rate = int(read(sample_rate.GetStringSelection))
            channel_count = read(channels.GetSelection) + 1
            options = RecordingOptions(max_seconds=seconds, sample_rate=rate, channels=channel_count,
                max_bytes=min(2 * 1024**3, seconds * rate * channel_count * 2 + 1024**2))
            requested_title = read(title.GetValue)
            device_id = device.id
            selected_monitor = None
            monitor_requested = read(monitor_enabled.GetValue)
            if monitor_requested:
                output_index = read(monitor_output.GetSelection)
                if not 0 <= output_index < len(outputs):
                    raise ValueError(tr('Explicitly select a currently enumerated monitoring output before Start.'))
                selected_monitor = outputs[output_index]
            # Native getters can re-enter handlers. Refuse changed choices
            # before clearing any Stop/Cancel state or acquiring audio holds.
            if read(monitor_enabled.GetValue) != monitor_requested:
                return
            if monitor_requested and (read(monitor_output.GetSelection) != output_index
                    or not 0 <= output_index < len(outputs) or outputs[output_index] is not selected_monitor):
                return
            if (read(microphone.GetSelection) != index or not 0 <= index < len(devices)
                    or devices[index] is not device or not authorized()):
                return
        except AudioCancelled:
            return
        except Exception as exc:
            if authorized():
                status.SetValue(tr(str(exc)))
            return
        finally:
            start_admission_active = False

        try:
            cancelled.clear()
            stopped.clear()
            paused.clear()
            recording_state = 'waiting'
            generation += 1
            current_generation = generation
            active_future = None  # A waiting quiet hold belongs to no old completed future.
            busy = True
            controls()
            cancel_content_request()
            player.stop()
            for controller in controllers:
                holds.append(controller.hold_audio(recording=True))
            controls()
            status.SetValue(tr('Waiting for playback and progress audio to confirm silence before opening the microphone.'))
            deadline = time.monotonic() + 3

            waiting = True

            def wait_current():
                return (current() and not closing and busy and current_generation == generation
                        and not cancelled.is_set() and not stopped.is_set()
                        and not getattr(frame, 'working', False) and not getattr(frame, 'busy', False))

            def settle_wait(message):
                nonlocal waiting, busy, recording_state
                if not waiting:
                    return
                waiting = False
                # Keep admission exclusive until this attempt's quiet holds are
                # released. A repeated timer must not release a newer attempt.
                release_holds()
                busy = False
                recording_state = 'idle'
                if not current() or closing:
                    cancelled.set()
                    if alive:
                        dialog.EndModal(wx.ID_CANCEL)
                    return
                settlement_generation = generation
                settlement_future = active_future
                controls()
                if (current() and not closing and not busy and generation == settlement_generation
                        and active_future is settlement_future):
                    status.SetValue(message)

            def prepare():
                nonlocal waiting, recording_state
                if not waiting:
                    return
                stopped_message = tr('Stopped before opening the microphone. No recording was created.')
                try:
                    if not wait_current():
                        settle_wait(stopped_message)
                        return
                    # Quiescence reads native playback state and may re-enter
                    # the event loop. Recheck authority before dispatch or retry.
                    ready = bool(holds) and all(hold.ready for hold in tuple(holds))
                    if not wait_current():
                        settle_wait(stopped_message)
                        return
                    if not ready:
                        if time.monotonic() >= deadline:
                            settle_wait(tr('Progress playback has not confirmed silence; no microphone was opened.'))
                        else:
                            later(25, prepare)
                        return

                    def operation(report):
                        # Confirm output silence without disposing the dialog's
                        # reusable Windows player. Saved takes use it for preview;
                        # permanent close belongs to the modal cleanup below.
                        player.stop()
                        return service.capture(device_id, title=requested_title, options=options,
                            cancelled=operation_cancelled, stop_requested=stopped.is_set,
                            progress=report, pause_requested=paused.is_set,
                            state_changed=lambda value: capture_notice(value, current_generation),
                            monitor_output=selected_monitor)

                    def complete(value):
                        if not show_records((*records, value), value['id']):
                            return False
                        status.SetValue(tr('Saved and verified. The recording is retained as a new Studio input.'))
                        return True
                    recording_state = 'opening'
                    run(operation, complete, tr('Recording microphone; Stop saves, Cancel discards'),
                        prepared=True, measured=True, admission=wait_current)
                    if active_future is None:
                        settle_wait(stopped_message)
                    else:
                        waiting = False
                except Exception as exc:
                    # Deferred timer callbacks no longer have Start's enclosing
                    # exception boundary. Settle only a not-yet-dispatched take.
                    if active_future is None:
                        settle_wait(tr(str(exc)))
                    else:
                        waiting = False
                        cancelled.set()
                        release_when_stopped()
            prepare()
        except Exception as exc:
            busy = False
            release_holds()
            controls()
            status.SetValue(tr(str(exc)))

    def preview(event=None):
        nonlocal generation
        if busy or closing or not current():
            return
        entry_generation = generation
        was_cancelled = cancelled.is_set()
        index = saved.GetSelection()
        # Native choice reads may synchronously deliver Close, Stop or a
        # different selection. Never turn an abandoned read into a new job.
        if (busy or closing or not current() or generation != entry_generation
                or (cancelled.is_set() and not was_cancelled)
                or not 0 <= index < len(records)):
            return
        selected = records[index]
        selected_id = selected['id']
        generation += 1
        cancelled.clear()
        current_generation = generation
        cancel_content_request()
        if (busy or closing or not current() or cancelled.is_set()
                or generation != current_generation):
            return

        def selected_current():
            if not current() or closing or busy:
                return False
            selection = saved.GetSelection()
            return (current() and not closing and not busy and not cancelled.is_set()
                    and generation == current_generation and selection == index
                    and 0 <= index < len(records) and records[index] is selected
                    and selected['id'] == selected_id)

        def complete(value):
            nonlocal content_request
            if operation_cancelled() or generation != current_generation:
                raise AudioCancelled('Saved recording playback cancelled before use.')
            if not selected_current():
                return

            def play_selected():
                # Quiet-output readiness can re-enter native choice handlers.
                # Retiring a pending request does not stop existing playback.
                if selected_current():
                    player.play(value['path'])

            content_request = progress.media_action(play_selected, alive=selected_current,
                failed=lambda exc: status.SetValue(tr(str(exc))) if selected_current() else None)
        run(lambda: service.get(selected_id, cancelled=operation_cancelled), complete,
            tr('Verifying saved recording'), playback=True,
            admission=lambda: (current() and not closing and not cancelled.is_set()
                               and generation == current_generation))

    def use(event=None):
        nonlocal generation
        if busy or closing or not current():
            return
        entry_generation = generation
        was_cancelled = cancelled.is_set()
        index = saved.GetSelection()
        # Native choice reads may synchronously deliver Close, Stop or a
        # different selection. Never turn an abandoned read into a new job.
        if (busy or closing or not current() or generation != entry_generation
                or (cancelled.is_set() and not was_cancelled)
                or not 0 <= index < len(records)):
            return
        selected = records[index]
        selected_id = selected['id']
        generation += 1
        current_generation = generation
        cancelled.clear()
        cancel_content_request()
        if (busy or closing or not current() or cancelled.is_set()
                or generation != current_generation):
            return
        def complete(value):
            nonlocal selected_result
            if operation_cancelled() or closing or generation != current_generation:
                raise AudioCancelled('Saved recording selection cancelled before use.')
            # The native choice read may re-enter Close or selection handlers.
            # Do not publish a verified row that is no longer the user's choice.
            selection = saved.GetSelection()
            if (operation_cancelled() or closing or generation != current_generation
                    or selection != index or not 0 <= index < len(records)
                    or records[index] is not selected or selected['id'] != selected_id):
                raise AudioCancelled('Saved recording selection cancelled before use.')
            if on_selected is not None:
                on_selected(value)
            selected_result = value
            dialog.EndModal(wx.ID_OK)
        run(lambda: service.get(selected_id, cancelled=operation_cancelled), complete, tr('Verifying selected recording'),
            admission=lambda: (current() and not closing and not cancelled.is_set()
                               and generation == current_generation))

    def close(event=None):
        nonlocal closing, generation
        closing = True
        generation += 1
        cancel_content_request()
        if busy:
            cancelled.set()
            if cleanup_owner is not None and not cleanup_owner.quiescent:
                frame.report(tr('Microphone cleanup is still pending. Its capture owner and media quiet reservation are retained.'))
                dialog.EndModal(wx.ID_CANCEL)
                return
            status.SetValue(tr('Closing the microphone and discarding unfinished audio before leaving.'))
            if event is not None and hasattr(event, 'Veto'):
                event.Veto()
        else:
            dialog.EndModal(wx.ID_CANCEL)

    def stop_playback(event=None):
        nonlocal generation
        # A queued native button event may arrive after capture or selection
        # started. Only playback verification shares this stop intent.
        if not current() or busy and not verifying_playback:
            return
        generation += 1
        cancel_content_request()
        player.stop()
        progress.tick()

    def stop_recording(event=None):
        nonlocal cleanup_retry, generation
        if start_admission_active:
            generation += 1
            return
        stopped.set()
        paused.clear()
        if not current():
            return
        controls()
        if cleanup_owner is not None and not cleanup_owner.quiescent:
            if cleanup_retry is None or not cleanup_retry.is_alive():
                try:
                    cleanup_retry = threading.Thread(target=cleanup_owner.close,
                        name='recording-cleanup-retry', daemon=True)
                    cleanup_retry.start()
                except (OSError, RuntimeError) as exc:
                    status.SetValue(tr('Cleanup retry could not start. The native owner and quiet reservation '
                                    'remain retained. ') + str(exc))
                    return
            status.SetValue(tr('Retrying microphone cleanup. Media stays muted until silence is confirmed.'))
        elif busy:
            status.SetValue(tr('Stop requested. Waiting for WAV finalization and owned process cleanup.'))

    def cancel_recording(event=None):
        nonlocal generation
        if start_admission_active:
            generation += 1
            return
        cancelled.set()
        paused.clear()
        if not current():
            return
        controls()
        if busy:
            status.SetValue(tr('Cancellation requested. Waiting for the microphone and owned processes to stop.'))

    for key, callback in (('runtime', choose_runtime), ('refresh', refresh), ('refresh_outputs', refresh_outputs),
            ('start', start), ('pause', pause_recording), ('resume', resume_recording), ('stop', stop_recording),
            ('cancel', cancel_recording), ('preview', preview), ('stop_preview', stop_playback),
            ('use', use), ('close', close)):
        buttons[key].Bind(wx.EVT_BUTTON, callback)
    def capture_selection_changed(event=None):
        nonlocal generation
        if start_admission_active:
            generation += 1
        controls()

    microphone.Bind(wx.EVT_CHOICE, capture_selection_changed)
    monitor_enabled.Bind(wx.EVT_CHECKBOX, capture_selection_changed)
    monitor_output.Bind(wx.EVT_CHOICE, capture_selection_changed)
    saved.Bind(wx.EVT_CHOICE, display_record)
    dialog.Bind(wx.EVT_CLOSE, close)
    try:
        controls()
        cancelled.clear()
        def loaded_records(result):
            values, unverified = result
            if not show_records(values):
                return False
            if unverified:
                status.SetValue(tr("{count} retained original(s) lack a verified receipt or a finalized capture. They remain unselected and unplayed in {root}. Complete backups preserve them for explicit recovery.", count=len(unverified), root=service.root))
            else:
                status.SetValue(tr('Saved recording receipts loaded. Refresh microphones and choose a device explicitly before Start.'))
        run(lambda: (service.list(cancelled=operation_cancelled), unverified_recording_files(library.root, cancelled=operation_cancelled)),
            loaded_records, tr('Loading saved recording receipts'))
        buttons['refresh'].SetFocus()
        dialog.ShowModal()
    finally:
        alive = False
        cancelled.set()
        generation += 1
        executor.shutdown(wait=False, cancel_futures=True)
        cancel_content_request()
        for timer in tuple(timers):
            timer.Stop()
        timers.clear()
        silence_confirmed = False
        try:
            player.close()
            silence_confirmed = True
        except (OSError, RuntimeError) as exc:
            try:
                frame.report(tr('Recording preview device could not confirm silence: ') + str(exc))
            except Exception:
                pass
        finally:
            if silence_confirmed:
                for unregister in unregister_players:
                    unregister()
            else:
                from ..audio.cleanup import pending_cleanup
                def remove_player():
                    for unregister in unregister_players:
                        unregister()
                # The shared cleanup owner strongly retains the existing
                # player until it confirms output silence.
                pending_cleanup(player.close,
                    message=tr('Recording preview cleanup is pending.'),
                    callbacks=(lambda: wx.CallAfter(remove_player),))
            release_when_stopped()
            dialog.Destroy()
    return selected_result




def create_recording_project(library_root, identity, *, title, cancelled=lambda: False):
    """Copy one verified recording into the existing managed Studio atomically.

    The capture and receipt remain immutable in their own typed namespace. This
    independent asset is an editable-production input, never a device authority.
    """
    import os
    from pathlib import Path
    import shutil
    from tempfile import mkdtemp

    from ..audio.jobs import (checked_directory, file_identity, regular_file,
                              sha256_file, publish_new, publish_noreplace)
    from ..audio.managed import ManagedProjects
    from ..audio.recording import recording_reference
    from ..ingest.writer_guard import exclusive_writer
    from ..operations._state import atomic_json
    from .audio_studio import StudioController

    root = checked_directory(library_root)
    service = RecordingService(root)
    selected = service.get(identity, cancelled=cancelled)
    reference = recording_reference(selected)
    asset = reference['asset']
    script = '[sound ' + asset + ']\n'
    controller = StudioController(private_root=root)
    controller.new(script, title=title, input_kind='script', source_reference=reference,
                   source_id='recording:' + identity + ':' + selected['audio']['sha256'])
    managed = ManagedProjects(root)
    destination, document, output = managed.paths(controller.project_id)
    controller.output_dir = output
    source = Path(selected['path'])
    expected = file_identity(regular_file(source))
    if sha256_file(source, cancelled=cancelled, expected_identity=expected) != selected['audio']['sha256']:
        raise ValueError('The selected recording changed before creating its Studio input.')
    stage = None
    with exclusive_writer(root, timeout=0):
        base = checked_directory(root / 'audio-projects', create=True)
        if os.path.lexists(destination):
            raise FileExistsError('The new managed project identity already exists.')
        try:
            stage = Path(mkdtemp(prefix='.recording-project-', dir=base))
            stage_info = stage.stat()
            assets = checked_directory(stage / 'audio' / 'assets', create=True)
            checked_directory(stage / 'studio', create=True)
            publish_new(source, assets / asset, cancelled=cancelled, expected_identity=expected)
            if sha256_file(assets / asset, cancelled=cancelled) != selected['audio']['sha256']:
                raise ValueError('The copied Studio input differs from the selected recording.')
            atomic_json(stage / 'studio' / 'project.json', controller.to_dict())
            if cancelled():
                raise InterruptedError('Creating the recording project was cancelled before publication.')
            # Stop can arrive while the final stage is flushed. Preserve the
            # publication helper's last pre-commit cancellation boundary.
            publish_noreplace(stage, destination, cancelled=cancelled)
            stage = None
        finally:
            if stage is not None and os.path.lexists(stage):
                current = checked_directory(stage).stat()
                if (current.st_dev, current.st_ino) != (stage_info.st_dev, stage_info.st_ino):
                    raise ValueError('The private recording project stage changed identity.')
                shutil.rmtree(stage)
    return controller.open(document)


class RecordingActions:
    def __init__(self, frame):
        self.frame = frame
        self._opening = False

    def open(self, event=None):
        # The saved-take chooser and title prompt both run nested native event
        # loops. A second menu event must not acquire another project authority.
        if self._opening:
            return
        tr = dialog_translator(self.frame, RECORDING_UK)
        self._opening = True
        try:
            return self._open(event)
        except Exception as exc:
            self.frame.report(tr('Recording could not open: ') + str(exc))
        finally:
            self._opening = False

    def _open(self, event=None):
        import wx
        frame, library = self.frame, self.frame.library
        tr = dialog_translator(frame, RECORDING_UK)
        def current():
            return frame.library is library and not getattr(frame, '_closing', False)

        def idle():
            return (current() and not getattr(frame, 'working', False)
                    and not getattr(frame, 'busy', False))

        selected = show_recording(frame)
        if selected is None or not idle():
            return
        # A legacy receipt may have a longer title than the current Studio.
        # Confirm the new project title without altering the original receipt.
        prompt = wx.TextEntryDialog(frame, tr('Title of the new editable Audio Studio project'),
                                    tr('Use the verified microphone recording'),
                                    value=selected['title'][:256])
        try:
            if not idle() or prompt.ShowModal() != wx.ID_OK or not idle():
                return
            title = prompt.GetValue()
            if not idle():
                return
        finally:
            prompt.Destroy()
        # Destruction can dispatch a native event before run_job is admitted.
        # Never dispatch a stale recording into a closing or busy desktop.
        if not idle():
            return

        def cancelled():
            return frame.cancel_event.is_set() or not current()

        def created(controller):
            if current() and not frame.cancel_event.is_set():
                from .audio_studio import AudioStudioDialog
                AudioStudioDialog(frame, controller).show()

        frame.run_job(tr('Preparing a separate Studio input from the verified recording'),
            lambda: create_recording_project(library.root, selected['id'], title=title,
                                             cancelled=cancelled),
            created)


def install_recording_actions(frame):
    """Use one semantic command and the current Audio menu, with no hotkey clash."""
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'recording_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                 if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() in ('audio', 'audio studio')), None)
    if menu is None:
        raise ValueError('Install the shared Audio menu before recording actions.')
    actions = RecordingActions(frame)
    item = menu.Append(wx.ID_ANY, 'Record &microphone and manage saved inputs...')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    register_menu_command(frame, CommandSpec('audio.recording', 'Record microphone and manage saved inputs', 'main'), item)
    frame.recording_actions = actions
    return actions
