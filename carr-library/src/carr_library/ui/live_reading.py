"""Native live reading using current voices, resource admission and WavePlayer."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
import threading

from ..audio.player import WavePlayer
from ..audio.capture_types import AudioBudget
from ..audio.playback_processing import PlaybackControls
from ..audio.playback import output_devices
from ..audio.jobs import checked_directory
from ..reader.language_routing import language_base
from ..reader.live_speech import (MODES, SpeechPositionStore, SpeechSelection, SpeechSession,
                                 SpeechSettings, select_range, text_hash, MAX_TEXT_CHARACTERS)
from ..reader.reading_state import ReadingLocation
from .live_reading_labels import reader_translator, reading_text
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
        self.wx, self.guard = wx, guard
        self._translate = reader_translator(parent)
        self.source, self.location = text, location
        self.source_loader, self.ordinal, self.total = source_loader, ordinal, total
        self.registry, self.on_ready = registry, on_ready
        self._configured_registry = registry is None
        self.appearance = None
        self.paced_view = None
        self.dialog = wx.Dialog(parent, title=reading_text(self, 'Read aloud — {title}', title=title),
                                size=(920, 780), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(reading_text(self, 'Live source reading'))
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='live-reading')
        self.cancelled = threading.Event()
        self.future = self.session = self.media_request = None
        self.closed = self.close_pending = self.playing = self.through_book = False
        self.showing = self.destroyed = False
        self.auto_advance = False
        self.pause_requested = False
        self.cleanup_pending = False
        self.warning = ''
        self._saved_choice = None
        self._choice_dirty = False
        self._choice_save_warning = ''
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
            label = reading_text(self, label)
            if 'choices' in options:
                options['choices'] = [reading_text(self, value) for value in options['choices']]
            sizer.Add(wx.StaticText(parent, label=label), 0, wx.ALL, 4)
            control = factory(parent, **options)
            control.SetName(accessible_caption(label))
            sizer.Add(control, proportion, wx.EXPAND | wx.ALL, 4)
            return control

        self.text = field('Read-only &text; the highlighted utterance is an exact source range',
                          value=text, proportion=2, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetMinSize((-1, 140))
        settings_panel = wx.ScrolledWindow(self.dialog, style=wx.TAB_TRAVERSAL | wx.VSCROLL)
        settings_panel.SetName(reading_text(self, 'Local voice and reading settings'))
        settings_panel.SetScrollRate(0, 12)
        settings_panel.SetMinSize((-1, 140))
        settings_grid = wx.FlexGridSizer(cols=2, vgap=0, hgap=4)
        settings_grid.AddGrowableCol(1, 1)
        def setting(label, factory=wx.TextCtrl, **options):
            return field(label, factory, parent=settings_panel, sizer=settings_grid, **options)
        self.voice = setting('Explicit local &voice', wx.Choice, choices=[])
        self.language = setting('&Language code for the selected voice', value='en')
        self.rate = setting('Synthesis r&ate, -10 to 10', value='0')
        self.pitch = setting('Voice-native p&itch, -12 to 12; when supported', value='0')
        self.volume = setting('Synthesis vol&ume, 0 to 1', value='0.8')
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
        self.mode = setting('Reading ran&ge', wx.Choice, choices=labels)
        self.mode.SetSelection(0 if selection is not None and selection[0] != selection[1] else 1)
        self.device = setting('Audio output &device', wx.Choice, choices=['System default output'])
        self.device.SetSelection(0)
        self.seek_seconds = setting('Seek in the original utterance, seconds', value='0')
        settings_panel.SetSizer(settings_grid)
        layout.Add(settings_panel, 1, wx.EXPAND | wx.ALL, 4)
        self.status = field('Reading status; sentence-level highlight, no synthesized word timing',
            value=reading_text(self, 'Choose Refresh voices, then explicitly choose a voice and reading range. '
                  'Source text stays unchanged. Pause and precise seeking require native Windows playback.'),
            style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetMinSize((-1, 64))
        self.controls = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label, action in (
                ('voices', 'Re&fresh voices and output devices', self.reload),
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
            label = reading_text(self, label)
            button = wx.Button(self.dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=label)
            button.SetName(accessible_caption(label))
            button.Bind(wx.EVT_BUTTON, action)
            row.Add(button, 0, wx.ALL, 3)
            self.controls[name] = button
        self.appearance_button = wx.Button(self.dialog, label=reading_text(self, 'Reader appearance...'))
        self.appearance_button.SetName(reading_text(self, 'Reader appearance'))
        self.appearance_button.Bind(wx.EVT_BUTTON, self.show_appearance)
        row.Add(self.appearance_button, 0, wx.ALL, 3)
        self.pacing_button = wx.Button(self.dialog, label=reading_text(self, 'Paced reading...'))
        self.pacing_button.SetName(reading_text(self, 'Paced reading'))
        self.pacing_button.Bind(wx.EVT_BUTTON, self.show_pacing)
        row.Add(self.pacing_button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 4)
        self.dialog.SetSizer(layout)
        self.dialog.SetEscapeId(wx.ID_CLOSE)
        self.dialog.Bind(wx.EVT_CLOSE, self.close)
        self.voice.Bind(wx.EVT_CHOICE, self._voice_controls)
        for control in (self.language, self.rate, self.pitch, self.volume,
                        self.playback_speed, self.playback_pitch,
                        self.playback_volume, self.playback_pan):
            control.Bind(wx.EVT_TEXT, self._choices_changed)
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
            self.dialog.Destroy()
            raise
        self._enable()
        try:
            from ..preferences import selected_live_reader
            self._saved_choice = selected_live_reader()
        except (OSError, ValueError, RuntimeError) as error:
            self._choice_save_warning = reading_text(self,
                'Saved reading choices could not be loaded: {error}', error=str(error))
            self._say(self._choice_save_warning)
        if self._saved_choice is not None:
            self.reload()

    def show_pacing(self, event=None):
        if self.closed or self.close_pending:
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
        if not self.closed and not self.close_pending and self.appearance is not None:
            self.appearance.show()

    def _say(self, message):
        if not self.closed:
            message = reading_text(self, str(message))
            warning = getattr(self, '_choice_save_warning', '')
            if warning and warning not in message:
                message += '\n' + warning
            self.status.ChangeValue(message)

    def _error(self, error):
        if self.session is None and self.future is None:
            self.playing = self.through_book = self.auto_advance = self.pause_requested = False
        self._say(str(error))
        self._enable()

    def _select(self, selected):
        first, last = selected
        self.text.SetSelection(native_offset(self.text, self.source, first),
                               native_offset(self.text, self.source, last))

    def _stopped(self):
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
        if self.closed:
            return
        idle = self.future is None and self.session is None and not self.close_pending
        for control in (self.voice, self.language, self.rate, self.pitch, self.volume, self.mode,
                        self.playback_speed, self.playback_pitch, self.playback_volume,
                        self.playback_pan, self.playback_mib, self.playback_timeout):
            control.Enable(idle)
        for key in ('voices', 'language_voices', 'read', 'prepare', 'resume'):
            self.controls[key].Enable(idle)
        ready = self.session is not None and self.session.current is not None and self.future is None
        self.controls['play'].Enable(ready and not self.playing and not self.close_pending)
        active = self.session is not None or self.through_book and self.future is not None
        pausable = active and (self.playing or self.auto_advance or self.through_book or self.pause_requested)
        self.controls['pause'].Enable(pausable and self.player.native is not None
                                      and not self.close_pending and not self.cleanup_pending)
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
            # An explicit voice choice may supply its sole advertised language.
            # Saved choices restore an exact prior language separately. Passive
            # control updates never infer one for a multilingual voice.
            if (event is not None and self.session is None and self.future is None
                    and not getattr(self, 'closed', False) and not getattr(self, 'close_pending', False)):
                self._choice_dirty = True
                language = self.language.GetValue().strip()
                if not any(language_base(language) == language_base(code) for code in voice.languages):
                    if len(voice.languages) == 1:
                        self.language.ChangeValue(voice.languages[0])
                        self._say(reading_text(self,
                            'Selected voice language set to {language}. Review the reading language before starting.',
                            language=voice.languages[0]))
                    else:
                        self._say(reading_text(self,
                            'Selected voice supports {languages}. Choose its reading language explicitly.',
                            languages=', '.join(voice.languages)))

    def _choices_changed(self, event=None):
        if not self.closed and not self.close_pending and self.session is None and self.future is None:
            self._choice_dirty = True
        if event is not None:
            event.Skip()

    def _remember_choices(self):
        if not getattr(self, '_choice_dirty', False):
            return True
        try:
            self.guard()
            speech = self._settings()
            playback, _ = self._playback_settings()
            from ..preferences import remember_live_reader
            remember_live_reader(speech, playback)
        except (OSError, ValueError, RuntimeError) as error:
            self._choice_save_warning = reading_text(self,
                'Reading choices could not be saved: {error}', error=str(error))
            self._say(self._choice_save_warning)
            return False
        self._saved_choice = {'speech': asdict(speech), 'playback': asdict(playback)}
        self._choice_dirty = False
        self._choice_save_warning = ''
        return True

    def _restore_choice(self, previous_voice=None):
        """Apply only the exact prior choice admitted by this fresh catalogue."""
        saved = getattr(self, '_saved_choice', None)
        identity = previous_voice or (saved['speech']['voice'] if saved is not None else None)
        if identity is None or previous_voice is None and getattr(self, '_choice_dirty', False):
            return ''
        index = next((index for index, voice in enumerate(self.voice_rows)
                      if voice.id == identity and voice.available), None)
        if index is None:
            return reading_text(self,
                'The previously selected voice is unavailable in this library. Choose an available voice; no substitute was selected.')
        if previous_voice is not None:
            self.voice.SetSelection(index)
            return reading_text(self, 'The current explicit voice choice was retained.')
        try:
            speech = SpeechSettings(**saved['speech'])
            speech.check_voice(self.voice_rows[index])
            playback = PlaybackControls(**saved['playback'])
        except (TypeError, ValueError) as error:
            return reading_text(self,
                'The saved voice settings are no longer supported: {error}. Choose the voice settings again.',
                error=str(error))
        self.language.ChangeValue(speech.language)
        for control, value in ((self.rate, speech.rate), (self.pitch, speech.pitch),
                               (self.volume, speech.volume),
                               (self.playback_speed, playback.speed),
                               (self.playback_pitch, playback.pitch_semitones),
                               (self.playback_volume, playback.volume),
                               (self.playback_pan, playback.pan)):
            control.ChangeValue(format(value, 'g'))
        self.voice.SetSelection(index)
        return reading_text(self,
            'Your explicit voice, language and speed choices were restored. Speech has not started.')

    def _work(self, action, done):
        if self.future is not None or self.closed:
            return False
        self.future = self.executor.submit(action)
        self._enable()
        def completed(future):
            def apply():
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
        if (self.closed or self.close_pending or self.cleanup_pending
                or self.future is not None or self.session is not None):
            return
        index = self.voice.GetSelection()
        previous_voice = self.voice_rows[index].id if 0 <= index < len(self.voice_rows) else None
        self.cancelled.clear()
        self._say('Discovering explicitly configured local voices and output devices…')
        def discover():
            self.guard()
            if self.registry is None or getattr(self, '_configured_registry', False):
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
            choice_notice = self._restore_choice(previous_voice)
            self.device_ids = [None] + [device.id for device in result[1]]
            self.device.SetItems([reading_text(self, 'System default output')] + [device.name for device in result[1]])
            self.device.SetSelection(0)
            if self.voice_rows:
                message = reading_text(self, '{count} usable local voices found. Choose one explicitly. '
                           'Voice controls are independent of playback speed and pitch.', count=len(self.voice_rows))
            else:
                message = reading_text(self, 'No usable local voices found. Install or configure a local voice, then refresh. '
                           'No substitute was used.')
            if choice_notice:
                if 0 <= self.voice.GetSelection() < len(self.voice_rows):
                    message = reading_text(self,
                        '{count} usable local voices found. Voice controls are independent of playback speed and pitch.',
                        count=len(self.voice_rows))
                message = choice_notice + '\n' + message
            if result[2]:
                message += reading_text(self, '\nUnavailable local routes:\n') + '\n'.join(
                    f'{identity}: {reading_text(self, reason)}' for identity, reason in result[2])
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
        if self.future is not None or self.session is not None or self.close_pending:
            return
        rows = [(voice.id, locale, f'{locale} — {voice.name} — {voice.id}')
                for voice in self.voice_rows if voice.available for locale in voice.languages]
        if not rows:
            self._error(ValueError('Refresh installed voices before choosing automatic language voices.'))
            return
        wx = self.wx
        dialog = wx.MultiChoiceDialog(self.dialog,
            reading_text(self, 'Choose one voice per additional language. Short or uncertain excerpts use the default voice. A clearly detected unassigned language stops reading. '
            'Each voice uses its supported synthesis controls. Playback speed and pitch apply across voices.'),
            reading_text(self, 'Automatic language voices'), [label for _, _, label in rows])
        dialog.SetSelections([index for index, (voice, locale, _) in enumerate(rows)
                              if (voice, locale) in self.language_voices])
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            choices = tuple(rows[index][:2] for index in dialog.GetSelections())
        finally:
            dialog.Destroy()
        if len({language_base(locale) for _, locale in choices}) != len(choices):
            self._error(ValueError('Choose only one automatic voice for each language.'))
            return
        self.language_voices = choices
        self._say(reading_text(self, 'Automatic language switching has {count} additional voices for this reading window.', count=len(choices))
                  if choices else 'Automatic language switching is off.')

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
                raise ValueError(reading_text(self, 'Refresh and choose the automatic voice again for {language}.', language=locale))
            defaults = {control: value for control, value in (('rate', 0), ('pitch', 0), ('volume', 1))
                        if control not in voice.controls}
            routes.append(replace(settings, voice=voice_id, language=locale, **defaults))
        return tuple(routes)

    def read(self, event=None, *, play=True):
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
            first, last = selected_source_offsets(self.text, self.source)
            cursor = source_offset(self.source, _native_prefix(self.text, self.text.GetInsertionPoint()))
            self.cancelled.clear()
            self.pause_requested = False
            self.through_book = mode == 'book' and play
            if mode == 'book':
                self._remember_choices()
                self._load_page(1, settings, play)
            else:
                selected = select_range(self.source, mode, cursor=cursor, selection=(first, last))
                self._remember_choices()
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
            language = reading_text(self, 'Local voice language {language}. ', language=result.language) if session.language_voices else ''
            self._say(reading_text(self, 'Prepared characters {start}–{end}. {seconds:.2f} measured seconds. ',
                      start=result.selection.start, end=result.selection.end, seconds=result.frames / result.sample_rate)
                      + language + reading_text(self, 'Highlight covers this utterance; word timings are unavailable.')
                      + (reading_text(self, ' Reading is paused. Choose Pause / resume or Play prepared excerpt to continue.')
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
                or self.closed or self.close_pending or self.cleanup_pending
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
            return (not self.closed and not self.close_pending and not self.cleanup_pending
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
        if (self.closed or self.close_pending or self.cleanup_pending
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
                        raise RuntimeError(reading_text(self, '{error} The next utterance will wait; use Stop to end playback.', error=str(exc))) from exc
                    paused = False
                if paused:
                    self._say('Reading paused. The current utterance and source range are retained.')
                else:
                    self._say('Reading paused between utterances. No further excerpt will play until resumed.')
            self._enable()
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
                mapped = reading_text(self, 'Original utterance position {seconds:.2f} seconds; mapping: {accuracy}. ',
                    seconds=original, accuracy=reading_text(self, self.session.source_time_accuracy))
            self._say(reading_text(self, 'Source location {ordinal} of {total}. ', ordinal=self.ordinal, total=self.total)
                      + (reading_text(self, 'Utterance characters {start}–{end}. ', start=span.start, end=span.end) if span is not None else '')
                      + reading_text(self, 'Playback {state}; {position:.2f} of {duration:.2f} seconds; position: {accuracy}. ',
                        state=reading_text(self, status.state), position=status.position_seconds,
                        duration=status.duration_seconds, accuracy=reading_text(self, status.position_accuracy))
                      + mapped + reading_text(self, 'This is an utterance highlight, not word-level alignment.'))
        except Exception as exc:
            self._error(exc)

    def restore_cursor(self, event=None):
        if (self.closed or self.close_pending or self.cleanup_pending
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
            self._say(reading_text(self, 'Saved text cursor {cursor} restored. Choose a local voice explicitly; '
                      'restoring a cursor does not start speech or activate an old runtime.', cursor=row['cursor']))
        self._work(load, restored)

    def tick(self, event=None):
        if self.closed or self.future is not None or not self.playing or self.session is None:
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
        self._play_intent = None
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
                warning = reading_text(self, 'The last completed cursor could not be saved: {error}', error=str(exc))
            session.close()
            return warning
        def released(warning):
            self.session = None
            self.warning = '\n'.join(part for part in (warning, getattr(self, '_choice_save_warning', '')) if part)
            self._say(self.warning or 'Reading stopped; the current source text is unchanged.')
            if self.close_pending:
                self._close_now()
        self._work(release, released)

    def close(self, event=None):
        if self.closed:
            return
        if not self.close_pending and not self._remember_choices():
            self.warning = self._choice_save_warning
        self.close_pending = True
        self.stop()

    def _close_now(self):
        if self.closed:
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
