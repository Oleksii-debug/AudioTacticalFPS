"""Native progress presentation over the shared measured ProgressHub.

The presenter does not decide whether work committed: it observes the current
service result. Optional notification output owns a separate short-lived player.
No source text, rendered master or user recording is altered.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import threading
import time
import weakref

from ..progress import (ProgressHub, ProgressPreferences, display_message,
                        finish_result, load_preferences, save_preferences)
from ..progress_audio import (NotificationWorker, configured_registry,
                              voice_fingerprint)
from .progress_labels import caption, elapsed_text, media_handoff_caption, notification_error, progress_text

_UNSET = object()
_IDLE = 'No operation is running.'
_LANGUAGES = {'en': 'English', 'uk': 'Українська', 'sk': 'Slovenčina'}


def operation_progress_for(window):
    """Find the existing main-window presenter without creating a second hub."""
    seen = set()
    while window is not None and id(window) not in seen:
        seen.add(id(window))
        value = getattr(window, 'operation_progress', None)
        if value is not None:
            return value
        parent = getattr(window, 'GetParent', None)
        window = parent() if callable(parent) else getattr(window, 'parent', None)
    return None


class _AudioHold:
    def __init__(self, presenter, *, recording=False):
        self.presenter, self.closed, self.recording = presenter, False, recording
        self.token = object()
        presenter._holds.add(self.token)
        if recording:
            presenter._recording_holds.add(self.token)
        try:
            presenter._environment()
        except BaseException:
            presenter._holds.discard(self.token)
            presenter._recording_holds.discard(self.token)
            raise

    @property
    def ready(self):
        return (not self.closed and not self.presenter.closed
                and self.presenter.notifications.quiescent
                and (not self.recording or self.presenter._players_quiescent()))

    def close(self):
        if not self.closed:
            self.closed = True
            def release():
                self.presenter._holds.discard(self.token)
                self.presenter._recording_holds.discard(self.token)
                self.presenter._environment()
            wx = self.presenter.wx
            is_main = getattr(wx, 'IsMainThread',
                              lambda: threading.current_thread() is threading.main_thread())
            if is_main():
                release()
            else:
                # Native cleanup callbacks run off the wx thread. Retain the
                # quiet token until the existing event loop observes quiescence.
                try:
                    wx.CallAfter(release)
                except RuntimeError:
                    pass  # A destroyed host cannot safely resume notifications.



class _MediaRequest:
    def __init__(self, presenter, action, *, alive, failed, timeout, on_close=None):
        self.presenter, self.action = presenter, action
        self.alive, self.failed = alive, failed
        self.deadline = presenter.clock() + timeout
        self.hold, self.timer, self.closed = _AudioHold(presenter), None, False
        self.scope = presenter.library
        self._on_close = on_close
        presenter._requests.add(self)
        try:
            self._poll()
        except BaseException:
            self.close()
            raise

    def _current(self):
        return (not self.closed and not self.presenter.closed
                and self.presenter.scope_current and self.presenter.library is self.scope)

    def _poll(self):
        self.timer = None
        if self.closed:
            return
        if not self._current() or not self.alive() or not self._current():
            self.close()
            return
        if self.presenter._recording_holds:
            self.close()
            self.failed(RuntimeError('Stop the microphone recording and confirm cleanup before starting playback.'))
            return
        ready = self.hold.ready
        # Native status access can re-enter the event loop. Do not start or
        # requeue an invalidated request after returning from that boundary.
        if not self._current():
            self.close()
            return
        if not ready:
            if self.presenter.clock() >= self.deadline:
                self.close()
                self.failed(RuntimeError('Progress audio has not released its device. Playback was not started.'))
            else:
                self.timer = self.presenter.wx.CallLater(25, self._poll_deferred)
            return
        try:
            self.action()
        except Exception as exc:
            self.failed(exc)
        finally:
            self.close()

    def _poll_deferred(self):
        # A timer callback no longer has the constructor's cleanup boundary.
        try:
            self._poll()
        except Exception as exc:
            if self.closed:
                raise  # Already settled, e.g. a failure callback itself raised.
            try:
                self.close()
            finally:
                self.failed(exc)

    def close(self):
        if not self.closed:
            self.closed = True
            release, self._on_close = self._on_close, None
            try:
                if self.timer is not None:
                    timer, self.timer = self.timer, None
                    timer.Stop()
            finally:
                self.presenter._requests.discard(self)
                try:
                    self.hold.close()
                finally:
                    if release is not None:
                        release()


class OperationProgress:
    """One native view, current-result token and bounded shared progress history."""
    def __init__(self, frame, gauge, label, *, wx_module, notifications=None,
                 clock=time.monotonic, start_timer=True):
        self.frame, self.gauge, self.label, self.wx = frame, gauge, label, wx_module
        self.clock, self.hub = clock, ProgressHub(clock=clock)
        self.library, self.reporter = frame.library, None
        self.closed, self.session_quiet = False, False
        self._started, self._last_sequence, self._notice_error = None, None, ''
        self._last_language, self._last_text = None, None
        self._panel_labels = ()
        self._players, self._holds, self._requests = {}, set(), set()
        self._recording_holds = set()
        self._voice_cancel = threading.Event()
        self._voice_executor = None
        self.preferences, self.load_notice = self._load()
        self.notifications = notifications or NotificationWorker(self.preferences)
        self.notifications.configure(self.preferences)
        self._applied_preferences = self.preferences
        self.gauge.SetName('Current operation progress; measured work or total unknown')
        self.label.SetName('Current operation status and measured work')
        self.gauge.SetRange(100)
        self.gauge.SetValue(0)
        self.label.SetLabel(_IDLE)
        self.timer = None
        if start_timer:
            self.timer = self.wx.Timer(frame)
            frame.Bind(self.wx.EVT_TIMER, self.tick, self.timer)
            self.timer.Start(250)

    def _load(self):
        try:
            from ..legacy_ui_preferences import migrate_progress
            notice = migrate_progress(self.library.root)
            return load_preferences(self.library.root), notice
        except (OSError, ValueError, RuntimeError) as exc:
            return ProgressPreferences(), 'Progress audio is Off: saved settings need review. ' + display_message(exc)

    @property
    def event(self):
        return self.reporter.event if self.reporter is not None else None

    @property
    def scope_current(self):
        return not self.closed and getattr(self.frame, 'library', None) is self.library

    def _reporter_for(self, token):
        # Capture once: a worker must never re-read self.reporter after admission.
        reporter = self.reporter
        if (not self.scope_current or reporter is None
                or (token is not None and token != reporter.operation_id)):
            return None
        return reporter

    def change_root(self):
        if self.closed:
            return
        for request in tuple(self._requests):
            request.close()
        self._voice_cancel.set()
        self._voice_cancel = threading.Event()
        self.notifications.clear()
        self.notifications.set_registry(None)
        self.library = self.frame.library
        self.hub, self.reporter = ProgressHub(clock=self.clock), None
        self._started, self._last_sequence, self._notice_error = None, None, ''
        self.preferences, self.load_notice = self._load()
        self._applied_preferences = None
        self.gauge.SetValue(0)
        self._last_text = None
        self.label.SetLabel(caption(getattr(self.frame, 'ui_language', 'en'), _IDLE))
        self._environment()

    def start(self, title, *, total=None, unit='items', phase=''):
        if self.closed:
            return None
        if not self.scope_current:
            self.change_root()  # Called from the native start action, never a worker.
        self.notifications.clear()
        self.reporter = self.hub.start(display_message(title), total=total, unit=unit,
                                       phase=display_message(phase))
        self._started, self._last_sequence = self.clock(), None
        return self.reporter.event

    @contextmanager
    def bind(self, token):
        reporter = self._reporter_for(token)
        if reporter is None:
            yield None
        else:
            with reporter.bind():
                yield reporter

    def update(self, completed=_UNSET, total=_UNSET, phase=None, *, token=None,
               message=None, unit=None):
        # This method is intentionally safe for an observer on the worker thread.
        reporter = self._reporter_for(token)
        if reporter is None:
            return None
        event = reporter.event
        if event.terminal:
            return None
        values = {}
        if completed is not _UNSET:
            values['completed'] = completed
        if total is not _UNSET:
            values['total'] = total
            if total != event.total and event.total is not None:
                values['total_changed_reason'] = 'The service reported a revised measured work total.'
        if phase is not None:
            values['phase'] = display_message(phase)
        if message is not None:
            values['message'] = display_message(message)
        if unit is not None and unit != event.unit:
            raise ValueError('Start a new operation when its work unit changes.')
        return reporter.update(**values)

    def finish_result(self, result, *, cancelled=False, token=None):
        reporter = self._reporter_for(token)
        if reporter is None or reporter.event.terminal:
            return None
        return finish_result(reporter, result, cancelled=cancelled)

    def fail(self, error, *, token=None):
        reporter = self._reporter_for(token)
        if reporter is not None and not reporter.event.terminal:
            return reporter.fail(error)

    def cancel(self, message='The operation acknowledged cancellation.', *, token=None):
        reporter = self._reporter_for(token)
        if reporter is not None and not reporter.event.terminal:
            return reporter.cancel(message)

    def pause(self, message='The operation saved its paused checkpoint.', *, token=None):
        reporter = self._reporter_for(token)
        if reporter is not None and not reporter.event.terminal:
            return reporter.pause(message)

    def resume(self, *, token=None):
        reporter = self._reporter_for(token)
        if reporter is not None and reporter.event.state == 'paused':
            return reporter.resume()

    def succeed(self, *, token=None):
        return self.finish_result({'state': 'complete'}, token=token)

    def request_cancel(self):
        reporter = self._reporter_for(None)
        if reporter is not None and not reporter.event.terminal:
            reporter.update(phase='Stopping; waiting for the service result or saved checkpoint.')

    def _foreground(self):
        try:
            active = self.wx.GetActiveWindow()
            seen = set()
            while active is not None and id(active) not in seen:
                if active is self.frame:
                    return True
                seen.add(id(active))
                active = active.GetParent()
            return False
        except (AttributeError, RuntimeError):
            return False

    def register_player(self, player):
        key = object()
        self._players[key] = weakref.ref(player)
        try:
            self._environment()
        except BaseException:
            self._players.pop(key, None)
            raise
        def remove():
            self._players.pop(key, None)
            self._environment()
        return remove

    def _media_active(self):
        if self._holds or self.hub.media_active:
            return True
        for key, reference in tuple(self._players.items()):
            player = reference()
            if player is None:
                self._players.pop(key, None)
                continue
            try:
                state = player.state
            except Exception:
                return True  # A device with unknown status is not known silent.
            if state not in ('idle', 'stopped', 'completed', 'closed', 'paused'):
                return True
        return False

    def _environment(self):
        if not self.closed:
            # A content-start handoff always releases our output first, even
            # when periodic background notices during media were opted into.
            effective = (replace(self.preferences, quiet=True)
                         if self.session_quiet or self._holds else self.preferences)
            if effective != self._applied_preferences:
                self.notifications.configure(effective)
                self._applied_preferences = effective
            self.notifications.environment(foreground=self._foreground(),
                                           media_active=self._media_active())

    def _players_quiescent(self):
        """Recording needs known stopped output, not an inferred idle timer."""
        for key, reference in tuple(self._players.items()):
            player = reference()
            if player is None:
                self._players.pop(key, None)
                continue
            try:
                if player.state not in ('idle', 'stopped', 'completed', 'closed'):
                    return False
            except Exception:
                return False
        return True

    def hold_audio(self, *, recording=False):
        if type(recording) is not bool:
            raise ValueError('The recording quiet reservation must be explicit.')
        if self.closed:
            raise RuntimeError('The progress host has closed.')
        if recording and (self._recording_holds or self._requests):
            raise RuntimeError('Another recording or playback handoff is active. Stop it before recording.')
        return _AudioHold(self, recording=recording)

    def _report_media_error(self, error):
        self.frame.report(media_handoff_caption(getattr(self.frame, 'ui_language', 'en'), str(error)))

    def media_action(self, action, *, alive=lambda: True, failed=None, timeout=5, on_close=None):
        """Wait asynchronously for our cue to stop before starting content.

        A returned request owns on_close, including immediate completion.
        If no request is returned, the caller retains resource ownership.
        """
        if self.closed:
            return None
        if self._recording_holds:
            (failed or self._report_media_error)(
                RuntimeError('Stop the microphone recording and confirm cleanup before starting playback.'))
            return None
        if type(timeout) not in (int, float) or not 0 < timeout <= 30:
            raise ValueError('Content-start waiting must be bounded.')
        return _MediaRequest(self, action, alive=alive,
            failed=failed or self._report_media_error, timeout=timeout,
            on_close=on_close)

    def set_session_quiet(self, quiet):
        self.session_quiet = bool(quiet)
        self._environment()

    def configure(self, preferences, *, registry=None):
        if not isinstance(preferences, ProgressPreferences):
            raise ValueError('Use validated progress preferences.')
        if preferences.mode in ('speech', 'beep_speech') and not preferences.voice_id:
            raise ValueError('Choose an explicit local voice before enabling progress speech.')
        if not self.scope_current:
            raise ValueError('The library changed while progress settings were open.')
        scope = self.library
        try:
            save_preferences(scope.root, preferences)
        except BaseException as primary:
            if getattr(primary, 'progress_preferences_published', False):
                # A known replacement must not leave the live session on the
                # old map. Never apply an old library's settings to a new one.
                if self.scope_current and self.library is scope:
                    try:
                        self._apply_preferences(preferences, registry)
                    except BaseException as secondary:
                        if isinstance(primary, Exception) and not isinstance(secondary, Exception):
                            secondary.progress_preferences_published = True
                            secondary.add_note('Progress settings completion also failed: '
                                               + type(primary).__name__)
                            raise
                        primary.add_note('Progress settings live update also failed: '
                                         + type(secondary).__name__)
            raise
        try:
            if not self.scope_current or self.library is not scope:
                raise ValueError('The library changed while progress settings were open.')
            self._apply_preferences(preferences, registry)
        except BaseException as exc:
            exc.progress_preferences_published = True
            raise
        return preferences

    def _apply_preferences(self, preferences, registry):
        self.preferences = preferences
        if registry is not None:
            self.notifications.set_registry(registry)
        self.notifications.clear()
        self._applied_preferences = None
        self._notice_error = ''
        self._environment()

    def voice_task(self, action, done, failed, *, alive):
        """Discovery/hash work is local, bounded and never runs in the wx loop."""
        if not self.scope_current or not alive() or getattr(self.frame, '_closing', False):
            raise ValueError('The progress settings are no longer active.')
        if self._voice_executor is None:
            self._voice_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='progress-voice')
        scope, stop, deadline = self.library, self._voice_cancel, self.clock() + 20
        local_stop = threading.Event()
        cancelled = lambda: stop.is_set() or local_stop.is_set() or self.clock() >= deadline

        def work():
            # A queued request may expire or be cancelled before a worker starts.
            if cancelled():
                if stop.is_set() or local_stop.is_set():
                    raise InterruptedError('Local progress voice discovery was cancelled.')
                raise TimeoutError('Local progress voice discovery exceeded its time limit.')
            return action(cancelled)

        future = self._voice_executor.submit(work)
        future.cancel_operation = local_stop.set
        def finished(result):
            def apply():
                if (self.closed or not self.scope_current or self.library is not scope
                        or getattr(self.frame, '_closing', False)
                        or stop.is_set() or local_stop.is_set() or not alive()):
                    return
                try:
                    value = result.result()
                    if cancelled():
                        raise TimeoutError('Local progress voice discovery exceeded its time limit.')
                    done(value)
                except Exception as exc:
                    failed(exc)
            self.wx.CallAfter(apply)
        future.add_done_callback(finished)
        return future

    def _refresh_language(self):
        language = getattr(self.frame, 'ui_language', 'en')
        if language != self._last_language:
            self.gauge.SetName(caption(language, 'Current operation progress; measured work or total unknown'))
            self.label.SetName(caption(language, 'Current operation status and measured work'))
            for control, label, name in self._panel_labels:
                control.SetLabel(caption(language, label))
                control.SetName(caption(language, name))
            self._last_language = language
            self._last_text = None
        return language

    def tick(self, event=None):
        if self.closed:
            return
        if not self.scope_current:
            self.change_root()
        self._environment()
        language = self._refresh_language()
        value = self.event
        if value is not None:
            if value.percent is None and value.state == 'running':
                self.gauge.Pulse()
            elif value.percent is not None:
                self.gauge.SetValue(value.percent)
            else:
                self.gauge.SetValue(0)
            self._last_sequence = value.sequence
            selected = {value.operation_id}
            snapshot = self.hub.snapshot()
            for _ in range(len(snapshot)):
                children = {row.operation_id for row in snapshot if row.parent_id in selected}
                if children <= selected:
                    break
                selected.update(children)
            self.notifications.offer(tuple(row for row in snapshot if row.operation_id in selected))
        self._notice_error = self.notifications.error
        text = progress_text(value, language, self._notice_error)
        if text != self._last_text:
            self.label.SetLabel(text)
            self._last_text = text

    def read_status(self, event=None):
        if self.closed or getattr(self.frame, '_closing', False):
            return
        self.tick()
        if self.closed or getattr(self.frame, '_closing', False):
            return
        value = self.event
        language = getattr(self.frame, 'ui_language', 'en')
        text = progress_text(value, language)
        if self._started is not None and value is not None and not value.terminal:
            text += elapsed_text(language, max(0, int(self.clock() - self._started)))
        error = self.notifications.error
        if error:
            text += ' ' + notification_error(language, error)
        self.frame.report(text)  # Explicit user query may move focus to the status text.

    def close(self):
        if self.closed:
            return
        self.closed = True
        errors = []

        def attempt(action):
            try:
                action()
            except BaseException as exc:
                errors.append(exc)

        # Even a failed native release must not strand the other resources.
        for request in tuple(self._requests):
            attempt(request.close)
        if self.timer is not None:
            attempt(self.timer.Stop)
        attempt(self._voice_cancel.set)
        attempt(self.notifications.close)
        if self._voice_executor is not None:
            attempt(lambda: self._voice_executor.shutdown(wait=False, cancel_futures=True))
        if len(errors) == 1:
            raise errors[0]
        if errors:
            raise BaseExceptionGroup('Progress shutdown failed.', errors)


def _parse_progress_number(value, language, error):
    """Use a translatable validation message instead of Python's float diagnostic."""
    try:
        return float(value.replace(',', '.') if language == 'uk' else value)
    except ValueError:
        raise ValueError(error) from None


def _checked_progress_choice(control, values):
    """Reject absent, stale and non-integer native selections before indexing."""
    index = control.GetSelection()
    if type(index) is not int or not 0 <= index < len(values):
        raise ValueError('Choose one item from the list.')
    return values[index]


def _choose_progress_value(wx, parent, frame, message, title, name, labels, values, alive):
    """Keep the explicit native choice and its values bound to one live context."""
    from .research_actions import localize_dialog_buttons
    if not alive():
        return None
    selector = wx.SingleChoiceDialog(parent, message, title, labels)
    try:
        selector.SetName(name)
        localize_dialog_buttons(selector, frame, wx)
        if selector.ShowModal() != wx.ID_OK or not alive():
            return None
        return _checked_progress_choice(selector, values)
    finally:
        selector.Destroy()


def show_progress_settings(presenter):
    """Actual named native controls; Cancel publishes no preference changes."""
    wx, frame, initial = presenter.wx, presenter.frame, presenter.preferences
    if not presenter.scope_current or getattr(frame, '_closing', False):
        return False
    language = getattr(frame, 'ui_language', 'en')
    tr = lambda value: caption(language, value)
    dialog = wx.Dialog(frame, title=tr('Progress feedback'), size=(620, 590),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    values = {}
    def text(label, value):
        label = tr(label)
        layout.Add(wx.StaticText(dialog, label=label), 0, wx.ALL, 5)
        field = wx.TextCtrl(dialog, value=str(value))
        field.SetName(label)
        layout.Add(field, 0, wx.EXPAND | wx.ALL, 5)
        return field
    layout.Add(wx.StaticText(dialog, label=tr('Optional local progress audio')), 0, wx.ALL, 5)
    mode = wx.Choice(dialog, choices=[tr(item) for item in ('Off', 'Beep', 'Speech', 'Beep and speech')])
    mode.SetName(tr('Progress audio mode'))
    modes = ('off', 'beep', 'speech', 'beep_speech')
    mode.SetSelection(modes.index(initial.mode))
    layout.Add(mode, 0, wx.EXPAND | wx.ALL, 5)
    interval = text('Notification interval in seconds, 0.5 to 120', initial.interval_seconds)
    volume = text('Notification volume, 0 to 1', initial.volume)
    for key, label in (('muted', 'Mute all progress audio'), ('quiet', 'Quiet mode'),
                       ('background', 'Allow progress audio while this application is in the background'),
                       ('suppress_during_media', 'Suppress progress audio during playback or recording')):
        field = wx.CheckBox(dialog, label=tr(label))
        field.SetName(tr(label))
        field.SetValue(getattr(initial, key))
        values[key] = field
        layout.Add(field, 0, wx.ALL, 5)
    selected = [initial.voice_id, initial.voice_language, initial.voice_fingerprint]
    registry = [None]
    voice_label = wx.StaticText(dialog, label=tr('Selected voice: ') + (initial.voice_id or tr('none')))
    voice_label.SetName(tr('Explicitly selected local progress voice and language'))
    layout.Add(voice_label, 0, wx.EXPAND | wx.ALL, 5)
    choose = wx.Button(dialog, label=tr('Choose local progress voice'))
    choose.SetName(tr('Choose local progress voice'))
    layout.Add(choose, 0, wx.ALL, 5)
    status = wx.StaticText(dialog, label=tr('No voice is selected automatically. Settings apply only to progress feedback.'))
    status.SetName(tr('Progress settings status'))
    layout.Add(status, 0, wx.EXPAND | wx.ALL, 5)
    layout.Add(dialog.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 8)
    dialog.SetSizer(layout)
    for identifier, label in ((wx.ID_OK, 'OK'), (wx.ID_CANCEL, 'Cancel')):
        button = dialog.FindWindow(identifier)
        if button is not None:
            button.SetLabel(tr(label))
            button.SetName(tr(label))
    scope, active, futures = presenter.library, [True], []
    voice_busy = [False]
    alive = lambda: (active[0] and presenter.scope_current and presenter.library is scope
                     and not getattr(frame, '_closing', False))
    def finish_choice(message):
        voice_busy[0] = False
        if alive():
            choose.Enable()
            status.SetLabel(tr(message))
    def failure(exc):
        finish_choice(display_message(exc))
    def choose_voice(event):
        if not alive() or voice_busy[0]:
            return
        voice_busy[0] = True
        choose.Disable()
        status.SetLabel(tr('Discovering existing local voices; no downloads or provider requests.'))
        def discover(cancelled):
            current = configured_registry()
            rows = [voice for voice in current.voices(cancelled=cancelled)
                    if voice.available and 'volume' in voice.controls
                    and any(language.lower().replace('_', '-').split('-')[0] in _LANGUAGES
                            for language in voice.languages)]
            return current, rows
        def loaded(value):
            if not alive():
                return
            current, rows = value
            rows = tuple(rows)
            if not rows:
                finish_choice('No compatible local English, Ukrainian or Slovak voice is available.')
                return
            voice = _choose_progress_value(wx, dialog, frame,
                tr('Choose the exact local voice to use for short notices.'), tr('Local progress voice'),
                tr('Explicit local progress voice'),
                [f'{voice.name} — {", ".join(voice.languages)} — {voice.id}' for voice in rows], rows, alive)
            if voice is None:
                finish_choice('Voice selection cancelled. Previous selection retained.')
                return
            languages = tuple(language for language in _LANGUAGES
                              if language in {item.lower().replace('_', '-').split('-')[0] for item in voice.languages})
            language = _choose_progress_value(wx, dialog, frame,
                tr('Choose the language of progress notices.'), tr('Progress notice language'),
                tr('Progress notice language'), [_LANGUAGES[item] for item in languages], languages, alive)
            if language is None:
                finish_choice('Voice selection cancelled. Previous selection retained.')
                return
            status.SetLabel(tr('Checking the selected voice and local runtime identity.'))
            def verified(fingerprint):
                if not alive():
                    return
                selected[:] = (voice.id, language, fingerprint)
                registry[0] = current
                voice_label.SetLabel(tr('Selected voice: ') + voice.id + ' — ' + _LANGUAGES[language])
                finish_choice('Voice checked. Choose OK to save; Cancel keeps the previous settings.')
            try:
                futures.append(presenter.voice_task(
                    lambda cancelled: voice_fingerprint(current, voice.id, language, cancelled=cancelled),
                    verified, failure, alive=alive))
            except Exception as exc:
                failure(exc)
        try:
            futures.append(presenter.voice_task(discover, loaded, failure, alive=alive))
        except Exception as exc:
            failure(exc)
    choose.Bind(wx.EVT_BUTTON, choose_voice)
    def save(event):
        try:
            if not alive():
                raise ValueError('The library changed while progress settings were open.')
            if voice_busy[0]:
                raise ValueError('Wait for voice verification to finish or cancel these settings.')
            preferences = ProgressPreferences(mode=_checked_progress_choice(mode, modes),
                interval_seconds=_parse_progress_number(interval.GetValue(), language, 'Enter a valid notification interval.'),
                volume=_parse_progress_number(volume.GetValue(), language, 'Enter a valid notification volume.'),
                **{key: field.GetValue() for key, field in values.items()},
                voice_id=selected[0], voice_language=selected[1], voice_fingerprint=selected[2])
            presenter.configure(preferences, registry=registry[0])
        except (ValueError, OSError, RuntimeError) as exc:
            if alive():
                prefix = (tr('Progress settings file was updated, but completion failed. ')
                          if getattr(exc, 'progress_preferences_published', False) else '')
                status.SetLabel(prefix + tr(display_message(exc)))
            return
        if alive():
            dialog.EndModal(wx.ID_OK)
    dialog.Bind(wx.EVT_BUTTON, save, id=wx.ID_OK)
    try:
        mode.SetFocus()
        return dialog.ShowModal() == wx.ID_OK
    finally:
        active[0] = False
        for future in futures:
            future.cancel_operation()
            future.cancel()
        dialog.Destroy()


def install_operation_progress(frame):
    import wx
    panel = wx.Panel(frame.host)
    layout = wx.BoxSizer(wx.VERTICAL)
    label = wx.StaticText(panel, label=_IDLE)
    gauge = wx.Gauge(panel, range=100)
    layout.Add(label, 0, wx.EXPAND | wx.ALL, 3)
    layout.Add(gauge, 0, wx.EXPAND | wx.ALL, 3)
    actions = wx.BoxSizer(wx.HORIZONTAL)
    query = wx.Button(panel, label='Read current progress')
    query.SetName('Read current operation progress')
    quiet = wx.CheckBox(panel, label='Quiet now (this session)')
    quiet.SetName('Quiet progress feedback for this session')
    actions.Add(query, 0, wx.ALL, 3)
    actions.Add(quiet, 0, wx.ALL, 3)
    layout.Add(actions, 0, wx.ALL, 1)
    panel.SetSizer(layout)
    frame.layout.Insert(1, panel, 0, wx.EXPAND | wx.ALL, 3)
    presenter = OperationProgress(frame, gauge, label, wx_module=wx)
    frame.operation_progress = presenter
    presenter._panel_labels = (
        (query, 'Read current progress', 'Read current operation progress'),
        (quiet, 'Quiet now (this session)', 'Quiet progress feedback for this session'),
    )
    query.Bind(wx.EVT_BUTTON, presenter.read_status)
    quiet.Bind(wx.EVT_CHECKBOX, lambda event: presenter.set_session_quiet(quiet.GetValue()))
    help_index = frame.menu_bar.FindMenu('Help')
    if help_index < 0:
        help_index = frame.menu_bar.GetMenuCount() - 1
    menu = frame.menu_bar.GetMenu(help_index)
    item = menu.Append(wx.ID_ANY, 'Current operation progress\tCtrl+Alt+P')
    frame.Bind(wx.EVT_MENU, presenter.read_status, item)
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    register_menu_command(frame, CommandSpec('progress.current', 'Current operation progress',
                                             'main', 'Ctrl+Alt+P'), item)
    settings = menu.Append(wx.ID_ANY, 'Progress feedback settings...')
    frame.Bind(wx.EVT_MENU, lambda event: show_progress_settings(presenter), settings)
    register_menu_command(frame, CommandSpec('progress.settings', 'Progress feedback settings', 'main'), settings)
    frame.Layout()
    if presenter.load_notice:
        frame.report(presenter.load_notice)
    return presenter
