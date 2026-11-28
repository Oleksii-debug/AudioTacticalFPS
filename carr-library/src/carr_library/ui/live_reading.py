"""Native live reading using current voices, resource admission and WavePlayer."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
from time import monotonic

from ..audio.player import WavePlayer
from ..audio.capture_types import AudioBudget
from ..audio.playback_processing import PlaybackControls
from ..audio.playback import output_devices
from ..audio.jobs import checked_directory
from ..reader.live_speech import (MODES, SpeechPositionStore, SpeechSelection, SpeechSession,
                                 SpeechSettings, select_range, text_hash, MAX_TEXT_CHARACTERS,
                                 checked_sleep_seconds)
from ..reader.reading_state import ReadingLocation


def _normalized(text):
    return text.replace('\r\n', '\n').replace('\r', '\n')


def source_offset(source, displayed_prefix):
    """Translate native UTF-16/CRLF cursor prefixes to exact Python offsets."""
    prefix = _normalized(displayed_prefix)
    if not _normalized(source).startswith(prefix):
        raise ValueError('The visible reader text changed; reopen the selected source.')
    count = offset = 0
    while count < len(prefix):
        if source[offset:offset + 2] == '\r\n':
            offset += 2
        else:
            offset += 1
        count += 1
    return offset


def selected_source_offsets(control, source):
    if _normalized(control.GetValue()) != _normalized(source):
        raise ValueError('The visible reader text changed; reopen the selected source.')
    start, end = control.GetSelection()
    return (source_offset(source, control.GetRange(0, start)),
            source_offset(source, control.GetRange(0, end)))


def native_offset(control, source, offset):
    """Verify actual native prefixes; never split an emoji or CRLF boundary.

    Supported native text controls count Unicode characters or UTF-16 units,
    and may expose LF, CR or CRLF positions. Candidate counts are only hints:
    the control must return the exact prefix before any position is accepted.
    Probing arbitrary binary-search midpoints can cut a UTF-16 surrogate pair.
    """
    if type(offset) is not int or not 0 <= offset <= len(source):
        raise ValueError('Choose a character offset inside the current source.')
    expected = _normalized(source[:offset])
    candidates = set()
    for newline in ('\n', '\r', '\r\n'):
        prefix = expected.replace('\n', newline)
        candidates.update((len(prefix), len(prefix.encode('utf-16-le')) // 2))
    last = control.GetLastPosition()
    for position in sorted(candidates):
        if not 0 <= position <= last:
            continue
        try:
            actual = control.GetRange(0, position)
            if (_normalized(actual) == expected and source_offset(source, actual) == offset):
                return position
        except UnicodeError:
            continue
    raise ValueError('This native text control cannot identify the exact source offset.')


def validate_input(text, cursor, selection, location, source_loader, ordinal, total):
    """Validate before creating native controls, a timer or a worker owner."""
    if (not isinstance(text, str) or len(text) > MAX_TEXT_CHARACTERS or '\x00' in text
            or not text.strip() and source_loader is None):
        raise ValueError('Choose a nonempty source section of at most two million characters.')
    try:
        text.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Reading requires valid Unicode text.') from exc
    if type(cursor) is not int or not 0 <= cursor <= len(text):
        raise ValueError('The text cursor is outside the source.')
    if selection is not None and (not isinstance(selection, (tuple, list)) or len(selection) != 2
            or any(type(value) is not int for value in selection)
            or not 0 <= selection[0] <= selection[1] <= len(text)):
        raise ValueError('The selected text range is outside the source.')
    if location is not None and (type(location) is not ReadingLocation
            or location.text_sha256 != text_hash(text)):
        raise ValueError('The reader text does not match its exact source location.')
    if source_loader is not None and not callable(source_loader):
        raise ValueError('A callable source reader is required for book reading.')
    if (type(ordinal) is not int or type(total) is not int or not 1 <= ordinal <= total <= 1000000):
        raise ValueError('The source location is outside the selected book.')


class LiveReadingDialog:
    def __init__(self, parent, root, text, *, title='Read aloud', cursor=0, selection=None,
                 location=None, guard=lambda: None, source_loader=None, ordinal=1, total=1,
                 registry=None, on_ready=None):
        validate_input(text, cursor, selection, location, source_loader, ordinal, total)
        if not callable(guard) or on_ready is not None and not callable(on_ready):
            raise ValueError('A valid reader owner is required.')
        self.root = checked_directory(Path(root).absolute())
        guard()
        import wx
        self.wx, self.guard = wx, guard
        self._session_host = parent
        self.source, self.location = text, location
        self.source_loader, self.ordinal, self.total = source_loader, ordinal, total
        self.registry, self.on_ready = registry, on_ready
        self.appearance = None
        self.paced_view = None
        self.dialog = wx.Dialog(parent, title='Read aloud — ' + title,
                                size=(920, 780), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName('Live source reading')
        self._native_id = self.dialog.GetId()
        self.native_alive = True
        self._native_cleanup = None
        self._native_cleanup_lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='live-reading')
        self.cancelled = threading.Event()
        self.future = self.session = self.media_request = None
        self.closed = self.close_pending = self.playing = self.through_book = False
        self.showing = self.destroyed = False
        self.auto_advance = False
        self.pause_requested = False
        self.repeat_requested = False
        self.range_a = self.range_b = self.range_binding = None
        self.sleep_deadline = None
        self.sleep_expired = False
        self.cleanup_pending = False
        self.warning = ''
        self.voice_rows, self.device_ids = [], [None]
        self.player = WavePlayer()
        from .operation_progress import operation_progress_for
        self.progress = operation_progress_for(parent)
        self.unregister_player = (self.progress.register_player(self.player)
                                  if self.progress is not None else lambda: None)
        layout = wx.BoxSizer(wx.VERTICAL)

        def field(label, factory=wx.TextCtrl, proportion=0, *, parent=None, sizer=None, **options):
            parent = self.dialog if parent is None else parent
            sizer = layout if sizer is None else sizer
            sizer.Add(wx.StaticText(parent, label=label), 0, wx.ALL, 4)
            control = factory(parent, **options)
            control.SetName(label.replace('&', ''))
            sizer.Add(control, proportion, wx.EXPAND | wx.ALL, 4)
            return control

        self.text = field('Read-only &text; the highlighted utterance is an exact source range',
                          value=text, proportion=2, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetMinSize((-1, 140))
        settings_panel = wx.ScrolledWindow(self.dialog, style=wx.TAB_TRAVERSAL | wx.VSCROLL)
        settings_panel.SetName('Local voice and reading settings')
        settings_panel.SetScrollRate(0, 12)
        settings_panel.SetMinSize((-1, 140))
        settings_grid = wx.FlexGridSizer(cols=2, vgap=0, hgap=4)
        settings_grid.AddGrowableCol(1, 1)
        def setting(label, factory=wx.TextCtrl, **options):
            return field(label, factory, parent=settings_panel, sizer=settings_grid, **options)
        self.voice = setting('Explicit local &voice', wx.Choice, choices=[])
        self.language = setting('&Language code for the selected voice', value='en')
        self.rate = setting('Synthesis &rate, -10 to 10', value='0')
        self.pitch = setting('Voice-native &pitch, -12 to 12; when supported', value='0')
        self.volume = setting('Synthesis &volume, 0 to 1', value='0.8')
        self.playback_speed = setting('Playback speed, 0.25 to 4', value='1')
        self.playback_pitch = setting('Playback pitch, -12 to 12 semitones', value='0')
        self.playback_volume = setting('Playback volume, 0 to 1', value='1')
        self.playback_pan = setting('Playback balance, -1 left to 1 right', value='0')
        self.playback_mib = setting('Temporary playback PCM allowance, MiB', value='256')
        self.playback_timeout = setting('Playback preparation time allowance, seconds', value='120')
        self.modes = list(MODES) + (['book'] if source_loader is not None else [])
        labels = ['Selected text', 'From cursor', 'Current word', 'Current line',
                  'Current sentence (punctuation boundaries)', 'Current paragraph',
                  'Whole current source location']
        if source_loader is not None:
            labels.append('Whole book from its first source location')
        self.mode = setting('Reading &range', wx.Choice, choices=labels)
        self.mode.SetSelection(0 if selection is not None and selection[0] != selection[1] else 1)
        self.device = setting('Audio output &device', wx.Choice, choices=['System default output'])
        self.device.SetSelection(0)
        self.seek_seconds = setting('Seek in the original utterance, seconds', value='0')
        self.sleep_seconds = setting('Sleep timer, seconds; 0 disables, maximum 86400', value='0')
        settings_panel.SetSizer(settings_grid)
        layout.Add(settings_panel, 1, wx.EXPAND | wx.ALL, 4)
        self.status = field('Reading status; sentence-level highlight, no synthesized word timing',
            value='Choose Refresh voices, then explicitly choose a voice and reading range. '
                  'Source text stays unchanged. Pause and precise seeking require native Windows playback.',
            style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetMinSize((-1, 64))
        self.controls = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label, action in (
                ('voices', '&Refresh voices and output devices', self.reload),
                ('read', '&Read aloud', self.read),
                ('prepare', 'Prepare first &excerpt', lambda event: self.read(event, play=False)),
                ('play', 'Play prepared excerpt', self.play),
                ('pause', '&Pause / resume', self.pause),
                ('stop', '&Stop reading', self.stop),
                ('seek', 'Seek within utterance', self.seek),
                ('mark_a', 'Set source A', lambda event: self.mark_range('a')),
                ('mark_b', 'Set source B', lambda event: self.mark_range('b')),
                ('repeat', 'Repeat source A–B', lambda event: self.read(event, repeat=True)),
                ('sleep', 'Apply sleep timer', self.apply_sleep),
                ('resume', 'Restore saved text cursor', self.restore_cursor),
                ('where', 'Where am I?', self.where),
                ('close', '&Close reader', self.close)):
            button = wx.Button(self.dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=label)
            button.SetName(label.replace('&', ''))
            button.Bind(wx.EVT_BUTTON, action)
            row.Add(button, 0, wx.ALL, 3)
            self.controls[name] = button
        self.appearance_button = wx.Button(self.dialog, label='Reader appearance...')
        self.appearance_button.SetName('Reader appearance')
        self.appearance_button.Bind(wx.EVT_BUTTON, self.show_appearance)
        row.Add(self.appearance_button, 0, wx.ALL, 3)
        self.pacing_button = wx.Button(self.dialog, label='Paced reading...')
        self.pacing_button.SetName('Paced reading')
        self.pacing_button.Bind(wx.EVT_BUTTON, self.show_pacing)
        row.Add(self.pacing_button, 0, wx.ALL, 3)
        self.session_controls_button = wx.Button(self.dialog, label='Tray and session hotkeys...')
        self.session_controls_button.SetName('Tray and session hotkeys for this reader')
        self.session_controls_button.Bind(wx.EVT_BUTTON, self.show_session_controls)
        row.Add(self.session_controls_button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 4)
        self.dialog.SetSizer(layout)
        self.dialog.SetEscapeId(wx.ID_CLOSE)
        self.dialog.Bind(wx.EVT_CLOSE, self.close)
        self.dialog.Bind(wx.EVT_WINDOW_DESTROY, self._native_destroyed)
        self.voice.Bind(wx.EVT_CHOICE, self._voice_controls)
        self.timer = wx.Timer(self.dialog)
        self.dialog.Bind(wx.EVT_TIMER, self.tick, self.timer)
        self.timer.Start(100)
        try:
            self._select(selection or (cursor, cursor))
            from .reader_appearance import ReaderAppearance
            self.appearance = ReaderAppearance(self.dialog, self.text, self.root,
                guard=self.guard, alive=lambda: not self.closed, report=self._say, wx_module=wx)
            if self.appearance.notice:
                self._say(self.appearance.notice)
        except BaseException:
            if self.appearance is not None:
                self.appearance.close()
            self.timer.Stop()
            self.player.close()
            self.unregister_player()
            self.executor.shutdown(wait=False, cancel_futures=True)
            self.closed = True
            self.dialog.Destroy()
            raise
        self._enable()

    def show_session_controls(self, event=None):
        if self.closed or self.close_pending or not self.native_alive:
            return
        from .reader_background import show_session_controls
        show_session_controls(self, event)

    def show_pacing(self, event=None):
        if self.closed or self.close_pending:
            return
        if (self.future is not None or self.session is not None or self.playing
                or self.through_book or self.auto_advance):
            self._say('Stop the current speech operation before starting visual paced reading.')
            return
        from .paced_reading import show_paced_reader
        source, initial_native = self.source, self.text.GetSelection()
        try:
            selection = selected_source_offsets(self.text, source)

            def current():
                self.guard()
                if self.closed or self.close_pending:
                    raise ValueError('The source reader is closing.')
                if _normalized(self.text.GetValue()) != _normalized(self.source):
                    raise ValueError('The visible source changed. Reopen paced reading.')
                return self.source

            def highlight(first, last):
                if current() != source:
                    raise ValueError('The source changed. Reopen paced reading.')
                self._select((first, last))

            def restore():
                if current() != source:
                    raise ValueError('The source changed. The current selection was kept.')
                self.text.SetSelection(*initial_native)

            def opened(view):
                self.paced_view = view

            show_paced_reader(self.dialog, self.root, source, selection,
                current_text=current, highlight=highlight, restore_selection=restore,
                guard=self.guard, on_ready=opened)
        except Exception as exc:
            self._say(str(exc))
        finally:
            self.paced_view = None

    def show_appearance(self, event=None):
        if not self.closed and not self.close_pending and self.appearance is not None:
            self.appearance.show()

    def _say(self, message):
        if not self.closed and self.native_alive:
            self.status.ChangeValue(str(message))

    def _error(self, error):
        self._say(str(error))
        self._enable()

    def _select(self, selected):
        if not self.native_alive:
            return
        first, last = selected
        self.text.SetSelection(native_offset(self.text, self.source, first),
                               native_offset(self.text, self.source, last))

    def _stopped(self):
        if not self.native_alive:
            return True
        self.guard()
        if self.sleep_deadline is not None and monotonic() >= self.sleep_deadline:
            self.sleep_expired = True
        return self.cancelled.is_set() or self.closed or self.sleep_expired

    def _source_guard(self):
        self.guard()
        if self.source_loader is not None:
            page = self.source_loader(self.ordinal, self._stopped)
            if page.location != self.location or page.raw_text != self.source:
                raise ValueError('The source changed during live reading. Reopen it explicitly.')

    def _enable(self):
        if self.closed or not self.native_alive:
            return
        idle = self.future is None and self.session is None and not self.close_pending
        for control in (self.voice, self.language, self.rate, self.pitch, self.volume, self.mode,
                        self.playback_speed, self.playback_pitch, self.playback_volume,
                        self.playback_pan, self.playback_mib, self.playback_timeout):
            control.Enable(idle)
        for key in ('voices', 'read', 'prepare', 'resume', 'mark_a', 'mark_b'):
            self.controls[key].Enable(idle)
        self.controls['repeat'].Enable(idle and self.range_a is not None and self.range_b is not None)
        self.controls['sleep'].Enable(not self.close_pending and not self.cleanup_pending)
        self.sleep_seconds.Enable(not self.close_pending and not self.cleanup_pending)
        ready = self.session is not None and self.session.current is not None and self.future is None
        self.controls['play'].Enable(ready and not self.playing and not self.close_pending)
        self.controls['pause'].Enable(self.playing and self.player.native is not None)
        self.controls['seek'].Enable(ready and self.player.native is not None and self.player.path is not None)
        self.controls['stop'].Enable(self.session is not None or self.future is not None)
        if idle:
            self._voice_controls()

    def _voice_controls(self, event=None):
        index = self.voice.GetSelection()
        if 0 <= index < len(self.voice_rows):
            voice = self.voice_rows[index]
            for name, control, default in (('rate', self.rate, '0'), ('pitch', self.pitch, '0'),
                                            ('volume', self.volume, '1')):
                supported = name in voice.controls
                control.Enable(supported and self.session is None and self.future is None)
                if not supported:
                    control.ChangeValue(default)

    def _work(self, action, done):
        if self.future is not None or self.closed or not self.native_alive:
            return False
        self.future = self.executor.submit(action)
        self._enable()
        def completed(future):
            if not self.native_alive:
                self._retain_native_cleanup()
                return
            def apply():
                if not self.native_alive:
                    self._retain_native_cleanup()
                    return
                if self.closed:
                    return
                self.future = None
                try:
                    result = future.result()
                    done(result)
                except Exception as exc:
                    if self.sleep_expired or (self.session is not None and self.session.sleep_expired):
                        self.sleep_expired = True
                        self.stop()
                    self._error(exc)
                finally:
                    if self.cleanup_pending and self.future is None:
                        self._cleanup()
                    self._enable()
            self.wx.CallAfter(apply)
        self.future.add_done_callback(completed)
        return True

    def reload(self, event=None):
        self.cancelled.clear()
        self._say('Discovering explicitly configured local voices and output devices…')
        def discover():
            self.guard()
            if self.registry is None:
                from ..runtime_settings import configured_voice_registry
                self.registry = configured_voice_registry(self.root)
            voices = self.registry.voices(refresh=True, cancelled=self._stopped)
            devices = output_devices() if self.player.native is not None else ()
            return voices, devices
        def discovered(result):
            self.voice_rows = list(result[0])
            self.voice.SetItems([voice.name + ' — ' + ', '.join(voice.languages) + ' — ' + voice.id
                                for voice in self.voice_rows])
            self.voice.SetSelection(self.wx.NOT_FOUND)
            self.device_ids = [None] + [device.id for device in result[1]]
            self.device.SetItems(['System default output'] + [device.name for device in result[1]])
            self.device.SetSelection(0)
            self._say(f'{len(self.voice_rows)} local voices found. Choose one explicitly. '
                      'Voice controls are independent of playback speed and pitch.')
        self._work(discover, discovered)

    def _settings(self):
        index = self.voice.GetSelection()
        if not 0 <= index < len(self.voice_rows):
            raise ValueError('Refresh local voices and explicitly choose one before reading.')
        result = SpeechSettings(self.voice_rows[index].id, self.language.GetValue().strip(),
                                float(self.rate.GetValue()), float(self.pitch.GetValue()),
                                float(self.volume.GetValue()))
        result.check_voice(self.voice_rows[index])
        return result

    def _playback_settings(self):
        controls = PlaybackControls(float(self.playback_speed.GetValue()),
            float(self.playback_pitch.GetValue()), float(self.playback_volume.GetValue()),
            float(self.playback_pan.GetValue()))
        budget = AudioBudget(max_output_bytes=int(self.playback_mib.GetValue()) * 1024**2,
            timeout=float(self.playback_timeout.GetValue()))
        return controls, budget

    def _range_identity(self):
        return self.source, self.location, self.ordinal, self.total

    def mark_range(self, endpoint):
        if self.future is not None or self.session is not None or self.close_pending or not self.native_alive:
            return
        try:
            self.guard()
            selected_source_offsets(self.text, self.source)
            cursor = source_offset(self.source, self.text.GetRange(0, self.text.GetInsertionPoint()))
            binding = self._range_identity()
            if endpoint == 'a':
                if cursor >= len(self.source):
                    raise ValueError('Place A before the end of this source.')
                self.range_a, self.range_b, self.range_binding = cursor, None, binding
            elif endpoint == 'b':
                if self.range_binding != binding or self.range_a is None or cursor <= self.range_a:
                    raise ValueError('Set A first, then place B after A in the same exact source.')
                self.range_b = cursor
            else:
                raise ValueError('Choose source endpoint A or B.')
            self._say(f'Source A={self.range_a}; B={self.range_b}. '
                      'Repeat source A–B explicitly to start; original text stays unchanged.')
            self._enable()
        except Exception as exc:
            self._error(exc)

    def _selected_sleep(self):
        seconds = float(self.sleep_seconds.GetValue())
        return None if seconds == 0 else checked_sleep_seconds(seconds)

    def apply_sleep(self, event=None):
        if self.closed or self.close_pending or not self.native_alive:
            return
        try:
            self.guard()
            seconds = self._selected_sleep()
            if self.session is not None:
                self.session.set_sleep(seconds)
            self.sleep_deadline = None if seconds is None else monotonic() + seconds
            self.sleep_expired = False
            self._say('Sleep timer disabled.' if seconds is None else
                      f'Sleep timer set to {seconds:g} seconds; it also stops paused or preparing speech.')
        except Exception as exc:
            self._error(exc)

    def read(self, event=None, *, play=True, repeat=False):
        if self.future is not None or self.session is not None or self.close_pending:
            return
        try:
            self.guard()
            settings = self._settings()
            self._playback_settings()  # Reject invalid controls before book navigation or synthesis.
            index = self.mode.GetSelection()
            if not 0 <= index < len(self.modes):
                raise ValueError('Choose a reading range.')
            mode = self.modes[index]
            seconds = self._selected_sleep()
            first, last = selected_source_offsets(self.text, self.source)
            cursor = source_offset(self.source, self.text.GetRange(0, self.text.GetInsertionPoint()))
            if repeat:
                if (self.range_binding != self._range_identity() or self.range_a is None
                        or self.range_b is None):
                    raise ValueError('Set A and B in this exact source before repeating.')
                selected = select_range(self.source, 'selection', selection=(self.range_a, self.range_b))
            self.cancelled.clear()
            self.repeat_requested = repeat
            self.sleep_deadline = None if seconds is None else monotonic() + seconds
            self.sleep_expired = False
            self.through_book = mode == 'book' and play and not repeat
            if repeat:
                self._new_session(settings, selected, play)
            elif mode == 'book':
                self._load_page(1, settings, play)
            else:
                selected = select_range(self.source, mode, cursor=cursor, selection=(first, last))
                self._new_session(settings, selected, play)
        except Exception as exc:
            self._error(exc)

    def _new_session(self, settings, selected, play):
        controls, budget = self._playback_settings()
        remaining = None if self.sleep_deadline is None else self.sleep_deadline - monotonic()
        if remaining is not None and remaining <= 0:
            self.sleep_expired = True
            self.cancelled.set()
            raise InterruptedError('The live reading sleep timer expired.')
        self.session = SpeechSession(self.root, self.source, settings, selected,
                                     registry=self.registry, guard=self.guard, location=self.location,
                                     validate_source=self._source_guard,
                                     playback_controls=controls, playback_budget=budget,
                                     repeat=self.repeat_requested, sleep_seconds=remaining)
        self.auto_advance = play
        self._prepare(play)

    def _load_page(self, ordinal, settings, play):
        def loaded(page):
            if self.cleanup_pending or self.close_pending or self.cancelled.is_set():
                return
            self.source, self.location, self.ordinal, self.total = page.raw_text, page.location, page.ordinal, page.total
            self.range_a = self.range_b = self.range_binding = None
            self.text.ChangeValue(self.source)
            if not self.source.strip():
                if self.through_book and ordinal < self.total:
                    self._load_page(ordinal + 1, settings, play)
                else:
                    self._say('The selected source location has no text to speak.')
                return
            self._new_session(settings, SpeechSelection(0, len(self.source)), play)
        self._work(lambda: self.source_loader(ordinal, self._stopped), loaded)

    def _prepare(self, play):
        session = self.session
        self._say('Preparing the next bounded utterance with the selected local voice…')
        def prepared(result):
            if self.session is not session or self.cleanup_pending or self.cancelled.is_set():
                return
            if result is None:
                self.playing = False
                settings, following = session.settings, self.ordinal + 1
                self._finish_source(settings, following)
                return
            self._select((result.selection.start, result.selection.end))
            navigation = session.navigation_status()
            self._say(f'Prepared characters {result.selection.start}–{result.selection.end}; '
                      f'pass {navigation.pass_number}; '
                      f'{result.frames / result.sample_rate:.2f} measured seconds. '
                      'Highlight covers this utterance; word timings are unavailable.')
            if play:
                self.play()
        self._work(session.render_next, prepared)

    def _finish_source(self, settings, following):
        session = self.session
        def finish():
            session.checkpoint()
            session.close()
        def finished(_):
            self.session = None
            if self.through_book and following <= self.total and not self.close_pending:
                self._load_page(following, settings, True)
            else:
                self.sleep_deadline = None
                self.repeat_requested = False
                self._say('Selected reading completed. The exact completed text cursor was saved.')
        self._work(finish, finished)

    def play(self, event=None):
        if self.session is None or self.session.current is None or self.future is not None:
            return
        session, excerpt = self.session, self.session.current
        def begin():
            if self.session is not session or self.cleanup_pending or self.closed:
                return
            try:
                session.check_playback()
                index = self.device.GetSelection()
                if not 0 <= index < len(self.device_ids):
                    raise ValueError('Choose an available audio output device.')
                self.player.play(session.playback_path, device_id=self.device_ids[index])
                self.playing = True
                self.pause_requested = False
                self._enable()
            except Exception as exc:
                self._error(exc)
        def pinned(result):
            if (self.session is not session or result is not excerpt or self.cleanup_pending
                    or self.close_pending or self.cancelled.is_set()):
                return
            if self.media_request is not None:
                self.media_request.close()
            if self.progress is None:
                begin()
            else:
                self.media_request = self.progress.media_action(begin,
                    alive=lambda: self.native_alive and not self.closed and self.session is session and not self.cleanup_pending,
                    failed=self._error)
        self._say('Verifying the prepared utterance before audio playback…')
        self._work(session.pin_playback, pinned)

    def pause(self, event=None):
        try:
            if self.player.status().state == 'paused':
                self.guard()
                if self.session is None:
                    raise ValueError('The paused reader no longer owns its prepared utterance.')
                if self.future is not None:
                    return
                session, excerpt = self.session, self.session.current
                def resume(result):
                    if (self.session is not session or result is not excerpt or self.close_pending
                            or self.cleanup_pending or self.cancelled.is_set()):
                        return
                    session.check_playback()
                    self.player.resume()
                    self.pause_requested = False
                    self._say('Reading resumed after current-source verification.')
                self._say('Rechecking the original source before resuming paused speech…')
                self._work(session.pin_playback, resume)
            else:
                self.player.pause()
                self.pause_requested = True
                self._say('Reading paused. The current utterance and source range are retained.')
        except Exception as exc:
            self._error(exc)

    def seek(self, event=None):
        try:
            if self.session is None:
                raise ValueError('Prepare an utterance before seeking.')
            self.guard()
            self.session.check_playback()
            self.player.seek(self.session.source_to_audio(float(self.seek_seconds.GetValue())))
            self.where()
        except Exception as exc:
            self._error(exc)

    def where(self, event=None):
        try:
            status = self.player.status()
            span = None if self.session is None or self.session.current is None else self.session.current.selection
            mapped = ''
            if span is not None:
                observed = min(self.session.playback_duration, max(0.0, status.position_seconds))
                original = self.session.audio_to_source(observed)
                mapped = (f'Original utterance position {original:.2f} seconds; '
                          f'mapping: {self.session.source_time_accuracy}. ')
            navigation = None if self.session is None else self.session.navigation_status()
            range_status = ('' if navigation is None else
                f'Source A–B {navigation.start}–{navigation.end}; pass {navigation.pass_number}; '
                f'repeating={navigation.repeat}; '
                + ('sleep disabled. ' if navigation.sleep_remaining is None else
                   f'sleep remaining {navigation.sleep_remaining:.1f} seconds. '))
            self._say(f'Source location {self.ordinal} of {self.total}. ' + range_status
                      + (f'Utterance characters {span.start}–{span.end}. ' if span is not None else '')
                      + f'Playback {status.state}; {status.position_seconds:.2f} of '
                        f'{status.duration_seconds:.2f} seconds; position: {status.position_accuracy}. '
                      + mapped + 'This is an utterance highlight, not word-level alignment.')
        except Exception as exc:
            self._error(exc)

    def restore_cursor(self, event=None):
        text, location = self.source, self.location
        self.cancelled.clear()
        def load():
            self._source_guard()
            if self._stopped():
                raise InterruptedError('Restoring the saved text cursor was stopped.')
            row = SpeechPositionStore(self.root).load(text, location)
            self._source_guard()
            if self._stopped():
                raise InterruptedError('Restoring the saved text cursor was stopped.')
            return row
        def restored(row):
            if (self.cleanup_pending or self.close_pending or self.cancelled.is_set()
                    or (self.source, self.location) != (text, location)):
                return
            if row is None:
                self._say('There is no saved cursor for this exact source text.')
                return
            self._select((row['cursor'], row['cursor']))
            self.mode.SetSelection(self.modes.index('cursor'))
            self._say(f'Saved text cursor {row["cursor"]} restored. Choose a local voice explicitly; '
                      'restoring a cursor does not start speech or activate an old runtime.')
        self._work(load, restored)

    def tick(self, event=None):
        if self.closed or not self.native_alive or self.cancelled.is_set():
            return
        try:
            if self.sleep_deadline is not None and monotonic() >= self.sleep_deadline:
                self.sleep_expired = True
                self.stop()
                self._say('The live reading sleep timer expired; current output is stopping.')
                return
            if self.session is not None:
                self.session.check_navigation()
            if self.future is not None or not self.playing or self.session is None:
                return
            status = self.player.status()
            if status.state == 'completed':
                self.player.stop()
                self.playing = False
                self.session.release(completed=True)
                session = self.session
                def remembered(_):
                    if self.cleanup_pending:
                        return
                    if self.auto_advance:
                        self._prepare(True)
                    else:
                        self.stop()
                self._work(session.checkpoint, remembered)
            elif status.state in ('error', 'unavailable'):
                self.player.stop()
                self.playing = False
                self._error(status.error or 'Audio output is unavailable. The prepared excerpt was retained.')
        except Exception as exc:
            self._error(exc)

    def stop(self, event=None):
        self.playing = self.through_book = self.repeat_requested = False
        self.sleep_deadline = None
        self.cancelled.set()
        if self.session is not None:
            self.session.cancel_navigation()
        if self.media_request is not None:
            self.media_request.close()
            self.media_request = None
        try:
            self.player.stop()
        except Exception as exc:
            self._error(exc)
            return
        self.cleanup_pending = True
        self._say('Stopping the selected voice and releasing audio. The last completed text cursor is retained.')
        if self.future is None:
            self._cleanup()

    def _cleanup(self):
        if self.future is not None:
            return
        self.cleanup_pending = False
        session = self.session
        if session is None:
            if self.close_pending:
                self._close_now()
            return
        def release():
            warning = ''
            try:
                session.checkpoint()
            except Exception as exc:
                warning = 'The last completed cursor could not be saved: ' + str(exc)
            session.close()
            return warning
        def released(warning):
            self.session = None
            self.warning = warning
            self._say(warning or ('Sleep timer stopped reading; the current source text is unchanged.'
                                  if self.sleep_expired else
                                  'Reading stopped; the current source text is unchanged.'))
            if self.close_pending:
                self._close_now()
        self._work(release, released)

    def _native_destroyed(self, event):
        try:
            if event.GetId() == self._native_id:
                background = getattr(self, '_background_controls', None)
                if background is not None:
                    background.detach()
                self.native_alive = False
                self.destroyed = True
                if not self.closed:
                    self.close_pending = True
                    self.cancelled.set()
                    if self.session is not None:
                        self.session.cancel_navigation()
                    try:
                        self.timer.Stop()
                        if self.media_request is not None:
                            self.media_request.close()
                            self.media_request = None
                        if self.appearance is not None:
                            self.appearance.close()
                    finally:
                        self._retain_native_cleanup()
        finally:
            event.Skip()

    def _retain_native_cleanup(self):
        # Native destruction can outlive the GUI loop. Reuse the existing
        # process/file cleanup owner; its retry never accesses a widget.
        with self._native_cleanup_lock:
            if self._native_cleanup is not None or self.closed:
                return
            self.cancelled.set()
            if self.session is not None:
                self.session.cancel_navigation()
            def finish():
                future = self.future
                if future is not None:
                    if not future.done():
                        return False
                    try:
                        future.result()
                    except BaseException as exc:
                        self.warning = str(exc)
                self.player.close()
                if self.session is not None:
                    self.session.close()
                    self.session = None
                self.future = None
                self.executor.shutdown(wait=False, cancel_futures=True)
                self.playing = self.through_book = self.repeat_requested = False
                self.sleep_deadline = None
                self.closed = True
                return True
            from ..audio.cleanup import pending_cleanup
            pending = pending_cleanup(finish, message='The closed reader is still releasing its existing audio owner.')
            self._native_cleanup = pending.cleanup_owner

    def close(self, event=None):
        if self.closed:
            return
        if not self.native_alive:
            self._retain_native_cleanup()
            return
        self.close_pending = True
        self.stop()

    def _close_now(self):
        if self.closed:
            return
        from .reader_background import close_session_controls
        if not close_session_controls(self):
            self.close_pending = False
            self._say('Session controls are inactive but their native cleanup is pending. Close the reader again to retry.')
            self._enable()
            return
        if getattr(self, 'paced_view', None) is not None:
            self.paced_view.on_close()
        self.player.close()
        self.unregister_player()
        self.timer.Stop()
        if getattr(self, 'appearance', None) is not None:
            self.appearance.close()
        self.closed = True
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)
        elif not self.showing:
            self._destroy()

    def _destroy(self):
        if not self.destroyed:
            self.dialog.Destroy()
            self.destroyed = True

    def show(self):
        self.showing = True
        try:
            self.guard()
            if self.on_ready is not None:
                self.wx.CallAfter(self.on_ready, self)
            self.dialog.ShowModal()
        finally:
            # Normal close keeps the dialog alive until all native owners have
            # settled. Never delete a live utterance from a late UI callback.
            self.showing = False
            if not self.closed:
                self.close()
            if self.closed:
                self._destroy()
        return self.warning


def show_live_reader(parent, root, text, **options):
    return LiveReadingDialog(parent, root, text, **options).show()
