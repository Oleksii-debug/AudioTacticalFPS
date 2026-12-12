"""Native live reading using current voices, resource admission and WavePlayer."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import threading

from ..audio.player import WavePlayer
from ..audio.capture_types import AudioBudget
from ..audio.playback_processing import PlaybackControls
from ..audio.playback import output_devices
from ..audio.jobs import checked_directory
from ..audio.models import speech_language
from ..reader.language_routing import language_base
from ..reader.live_speech import (MODES, SpeechPositionStore, SpeechSelection, SpeechSession,
                                 SpeechSettings, select_range, text_hash, MAX_TEXT_CHARACTERS)
from ..reader.reading_state import ReadingLocation
from .reader_labels import reader_text, reader_translator
from .studio_dialog_language import accessible_caption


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


def _native_prefix(control, position):
    """Reject a native position between the two units of a CRLF newline."""
    last = control.GetLastPosition()
    if type(position) is not int or not 0 <= position <= last:
        raise ValueError('The native cursor is outside the visible text.')
    prefix = control.GetRange(0, position)
    if prefix.endswith(('\r', '\n')) and position < last:
        try:
            following = control.GetRange(0, position + 1)
        except UnicodeError:
            # The next unit may be the first half of a supplementary character.
            following = None
        if following is not None and _normalized(prefix) == _normalized(following):
            raise ValueError('The native cursor splits a newline; choose an exact source offset.')
    return prefix


def selected_source_offsets(control, source):
    if _normalized(control.GetValue()) != _normalized(source):
        raise ValueError('The visible reader text changed; reopen the selected source.')
    start, end = control.GetSelection()
    return (source_offset(source, _native_prefix(control, start)),
            source_offset(source, _native_prefix(control, end)))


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
            actual = _native_prefix(control, position)
            if (_normalized(actual) == expected and source_offset(source, actual) == offset):
                return position
        except (UnicodeError, ValueError):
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
        self.wx, self.guard, self.parent = wx, guard, parent
        self._session_host = parent
        self._translate = reader_translator(parent)
        self.source, self.location = text, location
        self.source_loader, self.ordinal, self.total = source_loader, ordinal, total
        self.registry, self.on_ready = registry, on_ready
        self.appearance = None
        self.paced_view = None
        self.dialog = wx.Dialog(parent, title=self._text('Read aloud — {title}', title=title),
                                size=(920, 780),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MINIMIZE_BOX)
        self.dialog.SetName(self._text('Live source reading'))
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
        self.cleanup_pending = False
        self.warning = ''
        self.voice_rows, self.device_ids = [], [None]
        self.language_voices = ()
        self.player = WavePlayer()
        from .operation_progress import operation_progress_for
        self.progress = operation_progress_for(parent)
        self.unregister_player = (self.progress.register_player(self.player)
                                  if self.progress is not None else lambda: None)
        layout = wx.BoxSizer(wx.VERTICAL)

        def field(label, factory=wx.TextCtrl, proportion=0, *, parent=None, sizer=None, **options):
            parent = self.dialog if parent is None else parent
            sizer = layout if sizer is None else sizer
            label = self._text(label)
            sizer.Add(wx.StaticText(parent, label=label), 0, wx.ALL, 4)
            control = factory(parent, **options)
            control.SetName(accessible_caption(label))
            sizer.Add(control, proportion, wx.EXPAND | wx.ALL, 4)
            return control

        self.text = field('Read-only &text; the highlighted utterance is an exact source range',
                          value=text, proportion=2, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetMinSize((-1, 140))
        settings_panel = wx.ScrolledWindow(self.dialog, style=wx.TAB_TRAVERSAL | wx.VSCROLL)
        settings_panel.SetName(self._text('Local voice and reading settings'))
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
        self.mode = setting('Reading &range', wx.Choice, choices=[self._text(label) for label in labels])
        self.mode.SetSelection(0 if selection is not None and selection[0] != selection[1] else 1)
        self.device = setting('Audio output &device', wx.Choice, choices=[self._text('System default output')])
        self.device.SetSelection(0)
        self.seek_seconds = setting('Seek in the original utterance, seconds', value='0')
        settings_panel.SetSizer(settings_grid)
        layout.Add(settings_panel, 1, wx.EXPAND | wx.ALL, 4)
        self.status = field('Reading status; sentence-level highlight, no synthesized word timing',
            value=self._text('Choose Refresh voices, then explicitly choose a voice and reading range. '
                  'Source text stays unchanged. Pause and precise seeking require native Windows playback.'),
            style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetMinSize((-1, 64))
        self.controls = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label, action in (
                ('voices', '&Refresh voices and output devices', self.reload),
                ('language_voices', 'Automatic language voices...', self.choose_language_voices),
                ('read', '&Read aloud', self.read),
                ('prepare', 'Prepare first &excerpt', lambda event: self.read(event, play=False)),
                ('play', 'Play prepared excerpt', self.play),
                ('pause', '&Pause / resume', self.pause),
                ('stop', '&Stop reading', self.stop),
                ('seek', 'Seek within utterance', self.seek),
                ('resume', 'Restore saved text cursor', self.restore_cursor),
                ('where', 'Where am I?', self.where),
                ('close', '&Close reader', self.close)):
            label = self._text(label)
            button = wx.Button(self.dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=label)
            button.SetName(accessible_caption(label))
            button.Bind(wx.EVT_BUTTON, action)
            row.Add(button, 0, wx.ALL, 3)
            self.controls[name] = button
        self.appearance_button = wx.Button(self.dialog, label=self._text('Reader appearance...'))
        self.appearance_button.SetName(self._text('Reader appearance'))
        self.appearance_button.Bind(wx.EVT_BUTTON, self.show_appearance)
        row.Add(self.appearance_button, 0, wx.ALL, 3)
        self.pacing_button = wx.Button(self.dialog, label=self._text('Paced reading...'))
        self.pacing_button.SetName(self._text('Paced reading'))
        self.pacing_button.Bind(wx.EVT_BUTTON, self.show_pacing)
        row.Add(self.pacing_button, 0, wx.ALL, 3)
        from .reader_session_labels import session_translator
        session_text = session_translator(parent)
        self.session_button = wx.Button(self.dialog, label=session_text('Tray and session hotkeys...'))
        self.session_button.SetName(session_text('Tray and session hotkeys'))
        self.session_button.Bind(wx.EVT_BUTTON, self.show_session_controls)
        row.Add(self.session_button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 4)
        self.dialog.SetSizer(layout)
        self.dialog.SetEscapeId(wx.ID_CLOSE)
        self.dialog.Bind(wx.EVT_CLOSE, self.close)
        self.dialog.Bind(wx.EVT_WINDOW_DESTROY, self._native_destroyed)
        self._language_edited = False
        self.language.Bind(wx.EVT_TEXT, self._on_language_edit)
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
        if self.closed or self.close_pending or not self.native_alive:
            return
        if (self.future is not None or self.session is not None or self.playing
                or self.cleanup_pending):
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
        if not self.closed and self.native_alive and not self.close_pending and self.appearance is not None:
            self.appearance.show()

    def _text(self, message, **values):
        translate = getattr(self, '_translate', None)
        if translate is None:
            translate = reader_translator(getattr(self, 'parent', None))
        return translate(message, **values)

    def _say(self, message):
        if not self.closed and self.native_alive:
            self.status.ChangeValue(self._text(str(message)))

    def _error(self, error):
        if self.session is None and self.future is None:
            self.playing = self.through_book = self.auto_advance = self.pause_requested = False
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
        return self.cancelled.is_set() or self.closed

    def _source_guard(self, *, allow_stopped=False):
        self.guard()
        if self.source_loader is not None:
            def stopped():
                self.guard()
                return self.closed or (self.cancelled.is_set() and not allow_stopped)
            page = self.source_loader(self.ordinal, stopped)
            if page.location != self.location or page.raw_text != self.source:
                raise ValueError('The source changed during live reading. Reopen it explicitly.')
        self.guard()

    def _enable(self):
        if self.closed or not self.native_alive:
            return
        idle = self.future is None and self.session is None and not self.close_pending
        states = [(control, idle) for control in (
            self.voice, self.language, self.mode, self.playback_speed, self.playback_pitch,
            self.playback_volume, self.playback_pan, self.playback_mib, self.playback_timeout)]
        states.extend(self._voice_states(idle))
        states.extend((self.controls[key], idle)
                      for key in ('voices', 'language_voices', 'read', 'prepare', 'resume'))
        ready = self.session is not None and self.session.current is not None and self.future is None
        actions = {
            'play': ready and not self.playing and not self.close_pending,
            'pause': self.can_pause(),
            'seek': ready and self.player.native is not None and self.player.path is not None,
            'stop': self.session is not None or self.future is not None,
        }
        states.extend((self.controls[key], enabled) for key, enabled in actions.items())
        destination = (self.status if self.close_pending else
                       self.controls['pause'] if actions['pause'] else
                       self.controls['play'] if actions['play'] else
                       self.controls['stop'] if actions['stop'] else
                       self.controls['read'] if idle else self.status)
        self._apply_enabled(states, destination)

    def can_pause(self):
        """One current sequence-level availability rule for native and tray UI."""
        if self.closed or not self.native_alive or self.close_pending or self.cleanup_pending:
            return False
        active = self.session is not None or self.through_book and self.future is not None
        return bool(active and (self.playing or self.auto_advance or self.through_book or self.pause_requested)
                    and self.player.native is not None)

    def _apply_enabled(self, states, destination):
        # A native focused control must keep an enabled successor before it is
        # disabled. Preserve focus on text/status/settings that remain usable.
        lost_focus = any(not enabled and control.HasFocus() for control, enabled in states)
        for control, enabled in states:
            if enabled:
                control.Enable(True)
        if lost_focus:
            destination.SetFocus()
        for control, enabled in states:
            if not enabled:
                control.Enable(False)

    def _voice_states(self, idle):
        index = self.voice.GetSelection()
        voice = self.voice_rows[index] if 0 <= index < len(self.voice_rows) else None
        states = []
        for name, control, default in (('rate', self.rate, '0'), ('pitch', self.pitch, '0'),
                                      ('volume', self.volume, '1')):
            supported = voice is None or name in voice.controls
            states.append((control, idle and supported))
            if idle and not supported:
                control.ChangeValue(default)
        return states

    def _on_language_edit(self, event):
        # Keep even an empty field or a retyped default across voice refreshes.
        self._language_edited = True
        event.Skip()

    def _fill_voice_language(self, event):
        index = self.voice.GetSelection()
        if (self._language_edited or event.GetEventObject() is not self.voice
                or event.GetSelection() != index or not 0 <= index < len(self.voice_rows)):
            return
        voice = self.voice_rows[index]
        if not voice.available or len(voice.languages) != 1:
            return
        try:
            locale = speech_language(voice.languages[0])
        except ValueError:
            return
        # wx.ChangeValue does not emit EVT_TEXT. A later explicit voice choice
        # can still update this suggestion until the user edits it.
        self.language.ChangeValue(locale)

    def _voice_controls(self, event=None):
        if self.closed or not self.native_alive:
            return
        idle = self.session is None and self.future is None and not self.close_pending
        if idle and not self.cleanup_pending and event is not None and self.voice.IsEnabled():
            self._fill_voice_language(event)
        self._apply_enabled(self._voice_states(idle),
                            self.voice if self.voice.IsEnabled() else self.status)

    def _work(self, action, done):
        if self.future is not None or self.closed or not self.native_alive:
            return False
        # An admitted worker supersedes any automatic-voice picker still in
        # a nested native event loop, even if the worker settles before it closes.
        if getattr(self, '_language_picker', None) is not None:
            self._language_picker = False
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
                    self._error(exc)
                finally:
                    if self.cleanup_pending and self.future is None:
                        self._cleanup()
                    self._enable()
            self.wx.CallAfter(apply)
        self.future.add_done_callback(completed)
        return True

    def reload(self, event=None):
        if (self.closed or not self.native_alive or self.close_pending or self.cleanup_pending
                or self.future is not None or self.session is not None):
            return
        self.cancelled.clear()
        self._say('Discovering explicitly configured local voices and output devices…')
        def discover():
            self.guard()
            if self.registry is None:
                from ..runtime_settings import configured_voice_registry
                self.registry = configured_voice_registry(self.root)
            voices = self.registry.voices(refresh=True, cancelled=self._stopped)
            usable = tuple(voice for voice in voices if voice.available)
            available_engines = {voice.engine for voice in usable}
            notes = {}
            for row in getattr(self.registry, 'notices', ()):
                identity = row['engine']
                if row.get('available') is False and identity not in available_engines:
                    notes.setdefault(identity, row['reason'])
            for identity in getattr(self.registry, 'engines', {}):
                if identity not in available_engines:
                    notes.setdefault(identity, 'No usable installed voices were enumerated.')
            for voice in voices:
                if not voice.available:
                    notes.setdefault(voice.id, voice.reason or 'Voice unavailable.')
            devices = output_devices() if self.player.native is not None else ()
            return usable, devices, tuple(notes.items())
        def discovered(result):
            if (self.closed or self.close_pending or self.cleanup_pending
                    or self.cancelled.is_set()):
                return
            self.voice_rows = list(result[0])
            self.voice.SetItems([voice.name + ' — ' + ', '.join(voice.languages) + ' — ' + voice.id
                                for voice in self.voice_rows])
            self.voice.SetSelection(self.wx.NOT_FOUND)
            self.device_ids = [None] + [device.id for device in result[1]]
            self.device.SetItems([self._text('System default output')] + [device.name for device in result[1]])
            self.device.SetSelection(0)
            if self.voice_rows:
                message = self._text('{count} usable local voices found. Choose one explicitly. '
                           'Voice controls are independent of playback speed and pitch.', count=len(self.voice_rows))
            else:
                message = self._text('No usable local voices found. Install or configure a local voice, then refresh. '
                           'No substitute was used.')
            if result[2]:
                message += self._text('\nUnavailable local routes:\n') + '\n'.join(
                    f'{identity}: {self._text(reason)}' for identity, reason in result[2])
            self._say(message)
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

    def choose_language_voices(self, event=None):
        if (self.closed or not self.native_alive or self.close_pending or self.cleanup_pending
                or self.future is not None or self.session is not None
                or getattr(self, '_language_picker', None) is not None):
            return
        token = self._language_picker = object()
        try:
            self.guard()
            catalog_owner = self.voice_rows
            catalog, previous = tuple(catalog_owner), self.language_voices
            rows = [(voice.id, locale, f'{locale} — {voice.name} — {voice.id}')
                    for voice in catalog if voice.available for locale in voice.languages]
            if not rows:
                raise ValueError('Refresh installed voices before choosing automatic language voices.')
            self.cancelled.clear()
            wx = self.wx
            dialog = wx.MultiChoiceDialog(self.dialog,
                self._text('Choose one voice per additional language. Short or uncertain excerpts use the default voice. A clearly detected unassigned language stops reading. '
                'Each voice uses its supported synthesis controls. Playback speed and pitch apply across voices.'),
                self._text('Automatic language voices'), [label for _, _, label in rows])
            try:
                from .research_actions import localize_dialog_buttons
                dialog.SetName(self._text('Automatic language voices'))
                localize_dialog_buttons(dialog, self.parent, wx)
                dialog.SetSelections([index for index, (voice, locale, _) in enumerate(rows)
                                      if (voice, locale) in previous])
                accepted = dialog.ShowModal() == wx.ID_OK
                indices = tuple(dialog.GetSelections()) if accepted else ()
            finally:
                dialog.Destroy()
            # A native modal runs a nested event loop. Its result belongs only
            # to the same idle reader, explicit assignments and voice catalog.
            if (self.closed or not self.native_alive or self.close_pending or self.cleanup_pending
                    or self.future is not None or self.session is not None
                    or self._language_picker is not token):
                return
            self.guard()
            if not accepted or self.cancelled.is_set():
                self._say('Automatic language voice selection cancelled. Existing language voices were kept.')
                self.controls['language_voices'].SetFocus()
                return
            if (self.voice_rows is not catalog_owner or tuple(self.voice_rows) != catalog
                    or self.language_voices != previous):
                raise ValueError('The local voice choices changed. Reopen automatic language voices.')
            if any(type(index) is not int or not 0 <= index < len(rows) for index in indices):
                raise ValueError('Choose valid voices from the current list.')
            choices = tuple(rows[index][:2] for index in indices)
            if len({language_base(locale) for _, locale in choices}) != len(choices):
                raise ValueError('Choose only one automatic voice for each language.')
            self.language_voices = choices
            self._say(self._text('Automatic language switching has {count} additional voices for this reading window.', count=len(choices))
                      if choices else 'Automatic language switching is off.')
            self.controls['language_voices'].SetFocus()
        except Exception as exc:
            if (self._language_picker is token and self.native_alive and not self.closed
                    and not self.close_pending and not self.cleanup_pending
                    and self.future is None and self.session is None):
                self._error(exc)
        finally:
            self._language_picker = None

    def _playback_settings(self):
        controls = PlaybackControls(float(self.playback_speed.GetValue()),
            float(self.playback_pitch.GetValue()), float(self.playback_volume.GetValue()),
            float(self.playback_pan.GetValue()))
        budget = AudioBudget(max_output_bytes=int(self.playback_mib.GetValue()) * 1024**2,
            timeout=float(self.playback_timeout.GetValue()))
        return controls, budget

    def _automatic_settings(self, settings):
        primary = language_base(settings.language)
        voices = {(voice.id, locale): voice for voice in self.voice_rows if voice.available
                  for locale in voice.languages}
        routes = []
        for voice_id, locale in self.language_voices:
            if language_base(locale) == primary:
                continue
            voice = voices.get((voice_id, locale))
            if voice is None:
                raise ValueError(self._text('Refresh and choose the automatic voice again for {language}.', language=locale))
            defaults = {control: value for control, value in (('rate', 0), ('pitch', 0), ('volume', 1))
                        if control not in voice.controls}
            routes.append(replace(settings, voice=voice_id, language=locale, **defaults))
        return tuple(routes)

    def read(self, event=None, *, play=True):
        if self.closed or not self.native_alive or self.future is not None or self.session is not None or self.close_pending:
            return
        try:
            self.guard()
            settings = self._settings()
            self._playback_settings()  # Reject invalid controls before book navigation or synthesis.
            index = self.mode.GetSelection()
            if not 0 <= index < len(self.modes):
                raise ValueError('Choose a reading range.')
            mode = self.modes[index]
            first, last = selected_source_offsets(self.text, self.source)
            cursor = source_offset(self.source, _native_prefix(self.text, self.text.GetInsertionPoint()))
            self.cancelled.clear()
            self.pause_requested = False
            self.through_book = mode == 'book' and play
            if mode == 'book':
                self._load_page(1, settings, play)
            else:
                selected = select_range(self.source, mode, cursor=cursor, selection=(first, last))
                self._new_session(settings, selected, play)
        except Exception as exc:
            self._error(exc)

    def _new_session(self, settings, selected, play):
        controls, budget = self._playback_settings()
        language_voices = self._automatic_settings(settings)
        self.session = SpeechSession(self.root, self.source, settings, selected,
                                     registry=self.registry, guard=self.guard, location=self.location,
                                     validate_source=self._source_guard,
                                     checkpoint_source=lambda: self._source_guard(allow_stopped=True),
                                     playback_controls=controls, playback_budget=budget,
                                     language_voices=language_voices)
        self.auto_advance = play
        self._prepare(play)

    def _load_page(self, ordinal, settings, play):
        def loaded(page):
            if self.cleanup_pending or self.close_pending or self.cancelled.is_set():
                return
            self.source, self.location, self.ordinal, self.total = page.raw_text, page.location, page.ordinal, page.total
            self.text.ChangeValue(self.source)
            if not self.source.strip():
                if self.through_book and ordinal < self.total:
                    self._load_page(ordinal + 1, settings, play)
                else:
                    self.playing = self.through_book = self.auto_advance = self.pause_requested = False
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
            language = self._text('Local voice language {language}. ', language=result.language) if session.language_voices else ''
            self._say(self._text('Prepared characters {start}–{end}. {seconds:.2f} measured seconds. ',
                      start=result.selection.start, end=result.selection.end, seconds=result.frames / result.sample_rate)
                      + language + self._text('Highlight covers this utterance; word timings are unavailable.')
                      + (self._text(' Reading is paused. Choose Pause / resume or Play prepared excerpt to continue.')
                         if self.pause_requested else ''))
            if play and not self.pause_requested:
                self.play()
        self._work(session.render_next, prepared)

    def _finish_source(self, settings, following):
        session = self.session
        def finish():
            session.checkpoint()
            session.close()
        def finished(_):
            self.session = None
            if self.cleanup_pending or self.close_pending or self.cancelled.is_set():
                return
            if self.through_book and following <= self.total:
                self._load_page(following, settings, True)
            else:
                self.playing = self.through_book = self.auto_advance = self.pause_requested = False
                self._say('Selected reading completed. The exact completed text cursor was saved.')
        self._work(finish, finished)

    def play(self, event=None):
        if (self.session is None or self.session.current is None or self.future is not None
                or self.closed or not self.native_alive or self.close_pending or self.cleanup_pending
                or self.cancelled.is_set() or self.playing):
            return
        self._play_intent = None
        index = self.device.GetSelection()
        devices = tuple(self.device_ids)
        if not 0 <= index < len(devices):
            self._error(ValueError('Choose an available audio output device.'))
            return
        self.pause_requested = False
        session, excerpt = self.session, self.session.current
        player, native, device = self.player, self.player.native, self.device
        progress = self.progress
        intent = self._play_intent = object()
        def alive():
            return (self.native_alive and not self.closed and not self.close_pending and not self.cleanup_pending
                    and not self.cancelled.is_set() and not self.playing and not self.pause_requested
                    and self.future is None and self.session is session and session.current is excerpt
                    and self._play_intent is intent and self.player is player and player.native is native
                    and self.progress is progress and self.device is device
                    and tuple(self.device_ids) == devices and device.GetSelection() == index)
        def failed(exc):
            if alive():
                self._play_intent = None
                self._error(exc)
        def begin():
            if not alive():
                return
            try:
                session.check_playback()
                if not alive():
                    return
                self._play_intent = None  # Consume before the device boundary.
                player.play(session.playback_path, device_id=devices[index])
                self.playing = True
                self.pause_requested = False
                self._enable()
            except Exception as exc:
                if self._play_intent is intent:
                    self._play_intent = None
                self._error(exc)
        def pinned(result):
            if result is not excerpt or not alive():
                return
            if self.media_request is not None:
                self.media_request.close()
            if progress is None:
                begin()
            else:
                self.media_request = progress.media_action(begin, alive=alive, failed=failed)
        self._say('Verifying the prepared utterance before audio playback…')
        self._work(session.pin_playback, pinned)

    def pause(self, event=None):
        if (self.closed or not self.native_alive or self.close_pending or self.cleanup_pending
                or self.session is None and not (self.through_book and self.future is not None)):
            return
        try:
            if self.player.native is None:
                raise ValueError('Pause and resume require native Windows playback.')
            self._play_intent = None
            status = self.player.status()
            if self.pause_requested or status.state == 'paused':
                self.guard()
                if status.state == 'paused':
                    if self.session is None:
                        raise ValueError('The paused reader no longer owns its prepared utterance.')
                    self.pause_requested = True
                    self.session.check_playback()
                    if not self.player.resume():
                        raise RuntimeError('The audio player did not accept Resume. Reading remains paused.')
                    self.pause_requested = False
                    self._say('Reading resumed.')
                elif self.playing and status.state in ('starting', 'playing'):
                    self._say('Reading has not paused yet. Use Stop to end playback or wait for the utterance boundary.')
                else:
                    self.pause_requested = False
                    if (not self.playing and self.future is None and self.session is not None
                            and self.session.current is not None):
                        self.play()
                    else:
                        self._say('Reading will continue when the next utterance is ready.')
            else:
                # This is the user's sequence-level intent even if the native
                # command is refused while the current output is settling.
                self.pause_requested = True
                try:
                    paused = self.player.pause() if self.playing else False
                except Exception as exc:
                    # Completion may close the native command queue after its
                    # state was read. Keep Pause as the next excerpt's intent.
                    if self.player.status().state != 'completed':
                        raise RuntimeError(self._text('{error} The next utterance will wait; use Stop to end playback.', error=str(exc))) from exc
                    paused = False
                if paused:
                    self._say('Reading paused. The current utterance and source range are retained.')
                else:
                    self._say('Reading paused between utterances. No further excerpt will play until resumed.')
            self._enable()
        except Exception as exc:
            self._error(exc)

    def seek(self, event=None):
        if self.closed or not self.native_alive or self.close_pending:
            return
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
        if self.closed or not self.native_alive:
            return
        try:
            status = self.player.status()
            span = None if self.session is None or self.session.current is None else self.session.current.selection
            mapped = ''
            if span is not None:
                observed = min(self.session.playback_duration, max(0.0, status.position_seconds))
                original = self.session.audio_to_source(observed)
                mapped = self._text('Original utterance position {seconds:.2f} seconds; mapping: {accuracy}. ',
                                    seconds=original, accuracy=self.session.source_time_accuracy)
            self._say(self._text('Source location {ordinal} of {total}. ', ordinal=self.ordinal, total=self.total)
                      + (self._text('Utterance characters {start}–{end}. ', start=span.start, end=span.end) if span is not None else '')
                      + self._text('Playback {state}; {position:.2f} of {duration:.2f} seconds; position: {accuracy}. ',
                                   state=status.state, position=status.position_seconds,
                                   duration=status.duration_seconds, accuracy=status.position_accuracy)
                      + mapped + self._text('This is an utterance highlight, not word-level alignment.'))
        except Exception as exc:
            self._error(exc)

    def restore_cursor(self, event=None):
        if (self.closed or not self.native_alive or self.close_pending or self.cleanup_pending
                or self.future is not None or self.session is not None):
            return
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
            self.text.SetFocus()
            self._say(self._text('Saved text cursor {cursor} restored. Choose a local voice explicitly; '
                      'restoring a cursor does not start speech or activate an old runtime.', cursor=row['cursor']))
        self._work(load, restored)

    def tick(self, event=None):
        if self.closed or not self.native_alive or self.future is not None or not self.playing or self.session is None:
            return
        try:
            status = self.player.status()
            if status.state == 'completed':
                self.player.stop()
                self.playing = False
                session = self.session
                def complete():
                    # Source validation may read retained files and SQLite.
                    # Keep completion and its checkpoint on the existing worker
                    # so Stop/Close remain responsive during that validation.
                    session.release(completed=True)
                    return session.checkpoint()
                def remembered(_):
                    if (self.session is not session or self.cleanup_pending
                            or self.close_pending or self.cancelled.is_set()):
                        return
                    if self.auto_advance:
                        self._prepare(True)
                    else:
                        self.stop()
                self._work(complete, remembered)
            elif status.state in ('error', 'unavailable'):
                self.player.stop()
                self.playing = False
                self._error(status.error or 'Audio output is unavailable. The prepared excerpt was retained.')
        except Exception as exc:
            self._error(exc)

    def stop(self, event=None):
        if self.closed:
            return
        if not self.native_alive:
            self._retain_native_cleanup()
            return
        self._play_intent = None
        if getattr(self, '_language_picker', None) is not None:
            self._language_picker = False
        self.playing = self.through_book = self.auto_advance = self.pause_requested = False
        self.cancelled.set()
        if self.session is not None:
            self.session.cancel.set()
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
            else:
                self._say('Reading stopped; the current source text is unchanged.')
            return
        def release():
            warning = ''
            try:
                session.checkpoint()
            except Exception as exc:
                warning = self._text('The last completed cursor could not be saved: {error}', error=str(exc))
            session.close()
            return warning
        def released(warning):
            self.session = None
            self.warning = warning
            self._say(warning or 'Reading stopped; the current source text is unchanged.')
            if self.close_pending:
                self._close_now()
        self._work(release, released)

    def _native_destroyed(self, event):
        try:
            if event.GetId() != self._native_id:
                return
            background = getattr(self, '_background_controls', None)
            if background is not None:
                background.detach()
            self.native_alive = False
            self.destroyed = True
            if not self.closed:
                self.close_pending = True
                self._play_intent = None
                self.cancelled.set()
                if self.session is not None:
                    self.session.cancel.set()
                try:
                    self.timer.Stop()
                    if self.media_request is not None:
                        self.media_request.close()
                        self.media_request = None
                    if self.appearance is not None:
                        self.appearance.close()
                    self.unregister_player()
                finally:
                    self._retain_native_cleanup()
        finally:
            event.Skip()

    def _retain_native_cleanup(self):
        # A forced native deletion can outlive the GUI loop. Retain the same
        # worker, player and PCM until their existing cleanup confirms release.
        # This callback never reads or writes a widget or checkpoints a cursor.
        with self._native_cleanup_lock:
            if self._native_cleanup is not None or self.closed:
                return
            self.cancelled.set()
            if self.session is not None:
                self.session.cancel.set()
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
                self.playing = self.through_book = self.auto_advance = self.pause_requested = False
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
            from .reader_session_labels import session_translator
            self._say(session_translator(self.parent)(
                'Session controls are inactive but their native cleanup is pending. Close the reader again to retry.'))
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
