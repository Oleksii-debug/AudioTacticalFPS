"""Native local transcription workflow over the existing supervised service.

Preparing a job retains owned inputs and freezes its settings. Running it is a
separate action. A completed status is never accepted without the service's
byte-bound receipt validation; no engine or private model ships in this module.
"""
from copy import deepcopy
from pathlib import Path
import threading

from ..transcription_receipt import DEFAULT_SETTINGS, WHISPER_LANGUAGE_NAMES, validate_settings
from ..transcription_service import TranscriptionService, reading_copy_eligible
from ..transcription_subtitles import timed_output_eligible
from .studio_dialog_language import accessible_caption
from .transcription_labels import transcription_translator

_CHOICES = {
    'output_mode': (('separate', 'Separate text for each input'),
                    ('one_per_folder', 'One text for each selected folder'),
                    ('one_whole_job', 'One text for the whole job')),
    'task': (('transcribe', 'Transcribe in the original language'),
             ('translate', 'Translate speech to English')),
    'translation_target': (('en', 'English'),),
    'language': (('auto', 'Detect language'), ('uk', 'Українська (uk)'),
                 ('en', 'English (en)'), ('sk', 'Slovenčina (sk)')) +
                tuple((code, f'{name} ({code})')
                      for code, name in sorted(WHISPER_LANGUAGE_NAMES.items(), key=lambda item: item[1].casefold())
                      if code not in {'uk', 'en', 'sk'}),
    'device': (('cpu', 'CPU'), ('cuda', 'CUDA'), ('auto', 'Automatic local device')),
    'compute_type': (('int8', 'INT8'), ('auto', 'Automatic local compute'),
                     ('float16', 'Float16'), ('float32', 'Float32')),
}
_LABELS = {
    'output_mode': 'Text output grouping', 'task': 'Speech task',
    'translation_target': 'Speech translation target', 'language': 'Input language',
    'model': 'Local model directory name', 'device': 'Local processing device',
    'compute_type': 'Local compute type', 'beam_size': 'Beam size, 1 to 10',
    'parallel_files': 'Parallel input files, 1 to 20',
    'vad_filter': 'Filter non-speech with VAD', 'include_headers': 'Include source headers',
    'output_txt': 'Write TXT', 'output_srt': 'Write SRT', 'output_vtt': 'Write VTT',
    'output_json': 'Write JSON transcript', 'multilingual': 'Multilingual inference',
    'condition_on_previous_text': 'Condition on previous text',
}


def settings_from_controls(controls, *, translate=None):
    """Read native typed controls and apply the same 17-field service contract."""
    values = {}
    for name in DEFAULT_SETTINGS:
        control = controls[name]
        if name in _CHOICES:
            selection = control.GetSelection()
            if type(selection) is not int or not 0 <= selection < len(_CHOICES[name]):
                label = _LABELS[name] if translate is None else translate(_LABELS[name])
                message = ('Choose a value for ' + label + '.' if translate is None else
                           translate('Choose a value for {setting}.', setting=label))
                raise ValueError(message)
            values[name] = _CHOICES[name][selection][0]
        else:
            values[name] = control.GetValue()
    return validate_settings(values)


def apply_settings(controls, settings):
    values = validate_settings(settings)
    for name, value in values.items():
        if name in _CHOICES:
            controls[name].SetSelection(tuple(code for code, _ in _CHOICES[name]).index(value))
        else:
            controls[name].SetValue(value)


def _error_text(error, translate=None):
    def t(message, **values):
        return translate(message, **values) if translate is not None else (
            message.format(**values) if values else message)
    if isinstance(error, InterruptedError):
        return t('Stopped. Prepared inputs and completed files remain available for review.')
    # The media dialog shares this session. Its per-item deadline is a
    # TimeoutError (an OSError subclass), not a failure to access the file.
    if isinstance(error, TimeoutError) and error.args == ('The media item exceeded its selected time allowance.',):
        return t('The media item exceeded its selected time allowance.')
    if isinstance(error, ValueError) and str(error) == 'The reviewed transcription changed. Verify the current outputs first.':
        return t('The reviewed transcription changed. Verify the current outputs first.')
    if isinstance(error, ValueError) and str(error) == 'Choose a verified text output of at most 8 MiB for the reading editor.':
        return t('Choose a verified text output of at most 8 MiB for the reading editor.')
    if isinstance(error, ValueError) and str(error) == 'The selected transcript changed before opening the editor.':
        return t('The selected transcript changed before opening the editor.')
    if isinstance(error, ValueError) and str(error) in (
            'Verify and select one per-recording JSON transcript first.',
            'Choose a subtitle file of at most 16 MiB.',
            'The subtitle file grew beyond 16 MiB.',
            'The verified transcript changed before the editor opened.'):
        return t(str(error))
    if isinstance(error, OSError):
        return t('A local file could not be accessed: {details}',
                 details=error.strerror or t('check the selected files and available space.'))
    # Service/worker details are external data, not translation keys.
    return ' '.join(str(error).split())[:500] or t('The local transcription operation could not complete.')


class TranscriptionSession:
    """Keep a modal alive until its owned operation has actually settled."""
    def __init__(self, frame, *, dispatch, changed, report, close, request_stop=lambda: None,
                 announce_admission=False):
        self.frame, self.library = frame, frame.library
        self.t = transcription_translator(frame)
        self.root = Path(self.library.root).absolute()
        self.dispatch, self.changed, self.report = dispatch, changed, report
        self.close_dialog, self.request_stop = close, request_stop
        self.announce_admission = announce_admission
        self.cancel = threading.Event()
        self.busy = self.closed = self.close_requested = self.operation_finished = False
        self.generation, self.kind = 0, None

    def current(self):
        try:
            return (not self.closed and getattr(self.frame, 'library', None) is self.library
                    and Path(self.library.root).absolute() == self.root
                    and not getattr(self.frame, '_closing', False))
        except (TypeError, ValueError, OSError):
            return False

    def guard(self):
        if not self.current():
            raise InterruptedError('The selected library or transcription window changed.')

    def stopped(self):
        return (self.cancel.is_set() or not self.current()
                or self.frame.cancel_event.is_set())

    def _close(self):
        if not self.closed:
            self.closed = True
            self.cancel.set()
            self.close_dialog()

    def _settled(self, generation):
        if self.closed or not self.busy or generation != self.generation:
            return
        self.operation_finished = True
        if self.close_requested or not self.current():
            self.busy = False
            self._close()

    def submit(self, title, operation, complete, *, kind, total=None, still_current=None,
               delivery_current=None):
        if not self.current():
            self._close()
            return False
        if self.busy or getattr(self.frame, 'working', False):
            self.report(self.t('Finish or stop the current operation before starting another.'))
            return False
        self.busy, self.operation_finished, self.kind = True, False, kind
        self.generation += 1
        generation = self.generation
        self.cancel.clear()
        self.changed()

        def admission_current():
            return (generation == self.generation and self.busy
                    and self.current() and not self.cancel.is_set()
                    and not getattr(self.frame, 'working', False))

        def retire_unstarted():
            if generation != self.generation or not self.busy or self.closed:
                return
            self.busy, self.operation_finished, self.kind = False, True, None
            self.cancel.set()
            if self.close_requested or not self.current():
                self._close()
                return
            self.changed()
            if generation == self.generation and self.current():
                self.report(self.t('The local operation did not start.'))

        def delivery_active():
            return generation == self.generation and self.current() and not self.busy

        def arrived(result=None, error=None):
            if self.closed or not self.busy or generation != self.generation:
                return
            self.busy, self.operation_finished, self.kind = False, True, None
            if self.close_requested or not self.current():
                self._close()
                return
            self.changed()
            # Native control updates may reenter the dialog and accept another
            # generation or close this window before the old result is delivered.
            if not delivery_active():
                if generation == self.generation and not self.current():
                    self._close()
                return
            # Source ownership may expire while this same window/library stays
            # alive. Settle the accepted operation and close first; only its
            # result/error presentation depends on the optional source guard.
            if still_current is not None and not still_current():
                return
            # Native draft fields belong to the UI arrival path only. Never
            # call this predicate from perform() or the worker close observer.
            if delivery_current is not None and not delivery_current():
                return
            if not delivery_active():
                return
            if error is not None:
                self.report(_error_text(error, self.t))
                return
            try:
                complete(result)
            except Exception as exc:
                if delivery_active():
                    self.report(self.t('The operation returned; its result needs review. {details}',
                                       details=_error_text(exc, self.t)))

        def perform():
            try:
                self.guard()
                if generation != self.generation or not self.busy or self.stopped():
                    raise InterruptedError('The transcription operation is no longer active.')
                if still_current is not None and not still_current():
                    raise InterruptedError('The reviewed transcription source is no longer current.')
                return operation()
            finally:
                # This callback also settles a close if the main frame suppresses
                # its ordinary completion callback after a root/window change.
                try:
                    self.dispatch(self._settled, generation)
                except RuntimeError:
                    pass

        try:
            # The main frame's progress may be hidden behind its modal. Publish
            # the already localized operation phase before dispatch, so a fast
            # completion or synchronous rejection can still replace it exactly once.
            if not admission_current():
                retire_unstarted()
                return False
            if self.announce_admission:
                self.report(title)
            # Publishing the phase can itself deliver a native Stop/Close or
            # retire the library. Do not start a worker after that boundary.
            if not admission_current():
                retire_unstarted()
                return False
            started = self.frame.run_job(title, perform,
                done=lambda value: arrived(value), failed=lambda error: arrived(error=error),
                progress_total=total, progress_unit='files')
        except Exception as exc:
            arrived(error=exc)
            return False
        if started is False or (self.busy and not getattr(self.frame, 'working', False)
                                and not self.operation_finished):
            retire_unstarted()
            return False
        return True

    def stop(self):
        if not self.busy or self.closed or self.operation_finished or self.cancel.is_set():
            return
        self.cancel.set()
        notice = self.t('Stopping; waiting for the current worker and file checks to finish.')
        try:
            self.request_stop()
        except Exception as exc:
            notice += self.t(' Stop command needs review. {details}', details=_error_text(exc, self.t))
        progress = getattr(self.frame, 'operation_progress', None)
        if progress is not None:
            progress.request_cancel()
        self.report(notice)

    def request_close(self):
        if self.closed:
            return True
        self.close_requested = True
        if self.busy:
            self.stop()
            if not self.operation_finished:
                return False
        self._close()
        return True


class _RunPause:
    """Latch one run's pause intent until the supervisor owns its controls."""
    def __init__(self, service, identity):
        self.service, self.identity = service, identity
        self.lock = threading.Lock()
        self.ready = self.requested = False

    def set(self, requested):
        with self.lock:
            if self.ready:
                self.service.control(self.identity, 'pause' if requested else 'resume')
            self.requested = requested

    def admitted(self):
        with self.lock:
            if self.requested:
                self.service.control(self.identity, 'pause')
            self.ready = True


class TranscriptionDialog:
    def __init__(self, frame, *, service=None):
        import wx
        self.wx, self.frame = wx, frame
        self.t = transcription_translator(frame)
        self.root = Path(frame.library.root).absolute()
        self.service = service or TranscriptionService(self.root)
        if Path(self.service.library_root).absolute() != self.root:
            raise ValueError(self._t('Transcription must belong to the selected library.'))
        self.sources, self.manifest_path, self.current_job = (), '', None
        self.media_batch = None
        self.retained_job_id = None
        self.runtime_profile = None
        self.definition, self.summary, self.rows = None, None, ()
        self.pause_requested = False
        self._run_pause = None
        self.dialog = wx.Dialog(frame, title=self._t('Local speech transcription'), size=(960, 870),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(self._t('Local speech transcription workspace'))
        self.fields, self.buttons = {}, {}
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=self.controls,
                report=self.report, close=self._finish_close, request_stop=self._request_stop,
                announce_admission=True)
            self._bind()
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _t(self, message, **values):
        translate = getattr(self, 't', None)
        if translate is None:
            translate = transcription_translator(getattr(self, 'frame', None))
        return translate(message, **values)

    def _build(self):
        from .transcription_setup import setup_label
        wx, dialog = self.wx, self.dialog
        layout = wx.BoxSizer(wx.VERTICAL)
        body = wx.ScrolledWindow(dialog, style=wx.VSCROLL)
        body.SetScrollRate(0, 12)
        content = wx.BoxSizer(wx.VERTICAL)

        def text(label, *, value='', readonly=False):
            label = self._t(label)
            content.Add(wx.StaticText(body, label=label), 0, wx.ALL, 4)
            control = wx.TextCtrl(body, value=value, style=wx.TE_READONLY if readonly else 0)
            control.SetName(accessible_caption(label))
            content.Add(control, 0, wx.EXPAND | wx.ALL, 4)
            return control

        self.title = text('Job t&itle', value=self._t('Local transcription'))
        self.title.SetMaxLength(200)
        self.manifest = text('Explicitly selected local runtime manifest', readonly=True)
        self.runtime_identity = text('Prepared runtime identity; exact match required at Start', readonly=True)
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label in (('files', 'Add audio/video &files...'), ('folder', 'Add fol&der...'),
                            ('media_batch', 'Choose converted audio &queue...'),
                            ('remove', '&Remove selected input'), ('manifest', 'Choose runtime &manifest...'),
                            ('profiles', 'Pic&k saved runtime...'), ('engine_settings', 'Engine settin&gs...'),
                            ('runtime_setup', setup_label(self.frame))):
            button = wx.Button(body, label=self._t(label))
            button.SetName(accessible_caption(self._t(label)).replace('...', ''))
            self.buttons[name] = button
            row.Add(button, 0, wx.ALL, 3)
        content.Add(row, 0, wx.EXPAND)
        self.source_list = wx.ListBox(body, style=wx.LB_SINGLE, size=(-1, 90))
        self.source_list.SetName(self._t('Selected sources; prepared jobs show retained relative input names'))
        content.Add(self.source_list, 0, wx.EXPAND | wx.ALL, 4)
        content.Add(wx.StaticText(body, label=self._t('Settings are frozen when Prepare succeeds. '
                    'Translate speech supports English as its explicit target.')), 0, wx.ALL, 4)
        grid = wx.FlexGridSizer(cols=2, vgap=5, hgap=10)
        grid.AddGrowableCol(1, 1)
        for name in DEFAULT_SETTINGS:
            if type(DEFAULT_SETTINGS[name]) is bool:
                continue
            grid.Add(wx.StaticText(body, label=self._t(_LABELS[name])), 0, wx.ALIGN_CENTER_VERTICAL)
            if name in _CHOICES:
                field = wx.Choice(body, choices=[self._t(label) for _, label in _CHOICES[name]])
            elif name in ('beam_size', 'parallel_files'):
                field = wx.SpinCtrl(body, min=1, max=10 if name == 'beam_size' else 20, initial=1)
            else:
                field = wx.TextCtrl(body, value=str(DEFAULT_SETTINGS[name]))
                field.SetMaxLength(64)
            field.SetName(self._t(_LABELS[name]))
            self.fields[name] = field
            grid.Add(field, 1, wx.EXPAND)
        content.Add(grid, 0, wx.EXPAND | wx.ALL, 6)
        boolean_grid = wx.FlexGridSizer(cols=2, vgap=4, hgap=10)
        for name in DEFAULT_SETTINGS:
            if type(DEFAULT_SETTINGS[name]) is not bool:
                continue
            field = wx.CheckBox(body, label=self._t(_LABELS[name]))
            field.SetName(self._t(_LABELS[name]))
            self.fields[name] = field
            boolean_grid.Add(field, 0, wx.ALL, 2)
        content.Add(boolean_grid, 0, wx.EXPAND | wx.ALL, 4)
        body.SetSizer(content)
        layout.Add(body, 1, wx.EXPAND | wx.ALL, 4)
        self.jobs_list = wx.ListBox(dialog, style=wx.LB_SINGLE, size=(-1, 70))
        self.jobs_list.SetName(self._t('Saved local transcription jobs'))
        layout.Add(wx.StaticText(dialog, label=self._t('Saved jobs; review their frozen settings before starting')), 0, wx.ALL, 3)
        layout.Add(self.jobs_list, 0, wx.EXPAND | wx.ALL, 3)
        self.outputs = wx.ListBox(dialog, style=wx.LB_SINGLE, size=(-1, 75))
        self.outputs.SetName(self._t('Outputs accepted after receipt and byte verification'))
        layout.Add(wx.StaticText(dialog, label=self._t('Verified outputs')), 0, wx.ALL, 3)
        layout.Add(self.outputs, 0, wx.EXPAND | wx.ALL, 3)
        status_label = self._t('Transcription operation status and measured progress')
        layout.Add(wx.StaticText(dialog, label=status_label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 4)
        self.status = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 65))
        self.status.SetName(status_label)
        layout.Add(self.status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 4)
        buttons = wx.WrapSizer(wx.HORIZONTAL)
        for name, label in (
                ('new', '&New job'), ('refresh', 'Refresh saved &jobs'), ('load', 'Re&view selected job'),
                ('reprepare', 'New job from these inputs (&Y)'),
                ('historical', 'Earlier transcription &history...'),
                ('prepare', '&Prepare retained inputs'), ('start', '&Start prepared job'),
                ('pause', 'Pa&use'), ('resume', 'R&esume'), ('stop', 'S&top'),
                ('verify', 'Verify &outputs'), ('reading', 'Edit reading &copy'),
                ('subtitles', 'Edit timed su&btitles...'),
                ('subtitle_open', 'Open s&aved subtitle project...'),
                ('export', 'E&xport verified outputs...'),
                ('compare', 'Compare expected &words...'), ('close', 'C&lose')):
            button = wx.Button(dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=self._t(label))
            button.SetName(accessible_caption(self._t(label)))
            self.buttons[name] = button
            buttons.Add(button, 0, wx.ALL, 3)
        layout.Add(buttons, 0, wx.EXPAND | wx.ALL, 3)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CLOSE)
        apply_settings(self.fields, dict(DEFAULT_SETTINGS))

    def _bind(self):
        handlers = dict(files=self.add_files, folder=self.add_folder, remove=self.remove_source,
            media_batch=self.choose_media_batch, manifest=self.choose_manifest, profiles=self.choose_profile, engine_settings=self.engine_settings,
            runtime_setup=self.setup_runtime,
            new=self.new, refresh=self.refresh, load=self.load, reprepare=self.reprepare, historical=self.historical,
            prepare=self.prepare, start=self.start, pause=self.pause, resume=self.resume,
            stop=lambda event: self.session.stop(), verify=self.verify, reading=self.reading,
            export=self.export, compare=self.compare_words, subtitles=self.subtitles,
            subtitle_open=self.open_subtitles, close=self.close)
        for name, handler in handlers.items():
            self.buttons[name].Bind(self.wx.EVT_BUTTON, handler)
        self.jobs_list.Bind(self.wx.EVT_LISTBOX, lambda event: self.controls())
        self.outputs.Bind(self.wx.EVT_LISTBOX, lambda event: self.controls())
        self.source_list.Bind(self.wx.EVT_LISTBOX, lambda event: self.controls())
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)
        def destroyed(event):
            if event.GetEventObject() is self.dialog:
                self.session.closed = True
                self.session.cancel.set()
            event.Skip()
        self.dialog.Bind(self.wx.EVT_WINDOW_DESTROY, destroyed)

    def report(self, message):
        if not self.session.closed:
            self.status.ChangeValue(str(message))
            self.status.SetInsertionPoint(0)

    def controls(self):
        if self.session.closed:
            return
        idle = not self.session.busy and self.session.current()
        editable = idle and self.current_job is None
        self.title.Enable(editable)
        for field in self.fields.values():
            field.Enable(editable)
        batch = getattr(self, 'media_batch', None)
        retained = getattr(self, 'retained_job_id', None)
        for name in ('files', 'folder'):
            self.buttons[name].Enable(editable and batch is None and retained is None)
        if 'media_batch' in self.buttons:
            self.buttons['media_batch'].Enable(editable and retained is None and not self.sources)
        self.buttons['remove'].Enable(editable and batch is None and retained is None and self.source_list.GetSelection() >= 0)
        for name in ('manifest', 'profiles', 'engine_settings'):
            self.buttons[name].Enable(idle)
        if 'runtime_setup' in self.buttons:
            self.buttons['runtime_setup'].Enable(editable)
        for name in ('new', 'refresh', 'historical', 'subtitle_open'):
            self.buttons[name].Enable(idle)
        self.jobs_list.Enable(idle)
        self.buttons['load'].Enable(idle and self.jobs_list.GetSelection() >= 0)
        self.buttons['reprepare'].Enable(idle and self.current_job is not None and self.definition is not None)
        self.buttons['prepare'].Enable(editable and bool(self.sources or batch or retained) and bool(self.manifest_path))
        self.buttons['start'].Enable(idle and self.current_job is not None and bool(self.manifest_path))
        self.buttons['verify'].Enable(idle and self.current_job is not None)
        self.buttons['reading'].Enable(idle and reading_copy_eligible(self._selected_output()))
        self.buttons['subtitles'].Enable(idle and timed_output_eligible(self._selected_output()))
        self.buttons['export'].Enable(idle and self.summary is not None and bool(self.summary['outputs']))
        self.buttons['compare'].Enable(idle and self._selected_text_for_comparison() is not None)
        running = self.session.busy and self.session.kind == 'run' and not self.session.cancel.is_set()
        self.buttons['pause'].Enable(running and not self.pause_requested)
        self.buttons['resume'].Enable(running and self.pause_requested)
        self.buttons['stop'].Enable(self.session.busy and not self.session.cancel.is_set())

    def add_paths(self, paths):
        self.session.guard()
        if (self.session.busy or self.current_job is not None or getattr(self, 'media_batch', None) is not None
                or getattr(self, 'retained_job_id', None) is not None):
            raise ValueError(self._t('Choose New job before changing prepared inputs.'))
        chosen = tuple(str(Path(path).absolute()) for path in paths)
        if len(self.sources) + len(chosen) > 1000:
            raise ValueError(self._t('Choose no more than 1,000 file or folder selections.'))
        self.sources += tuple(path for path in chosen if path not in self.sources)
        self.source_list.SetItems(list(self.sources))
        self.controls()

    def add_files(self, event=None):
        picker = self.wx.FileDialog(self.dialog, self._t('Choose local audio or video inputs'),
            wildcard=self._t('Audio/video files|*.wav;*.mp3;*.m4a;*.mp4;*.flac;*.ogg;*.opus;*.aac;*.wma;*.webm;*.mkv;*.3gp;*.amr;*.m4b|All files (*.*)|*.*'),
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST | self.wx.FD_MULTIPLE)
        try:
            if picker.ShowModal() == self.wx.ID_OK:
                self.add_paths(picker.GetPaths())
        except Exception as exc:
            self.report(_error_text(exc, self._t))
        finally:
            picker.Destroy()

    def add_folder(self, event=None):
        picker = self.wx.DirDialog(self.dialog, self._t('Choose an explicit folder of local audio or video'),
                                   style=self.wx.DD_DEFAULT_STYLE | self.wx.DD_DIR_MUST_EXIST)
        try:
            if picker.ShowModal() == self.wx.ID_OK:
                self.add_paths((picker.GetPath(),))
        except Exception as exc:
            self.report(_error_text(exc, self._t))
        finally:
            picker.Destroy()

    def choose_media_batch(self, event=None):
        if (self.session.busy or self.current_job is not None or self.sources
                or getattr(self, 'retained_job_id', None) is not None):
            return
        def listed(rows):
            if not rows:
                self.report(self._t('No completed media conversion batches are available.'))
                return
            choices = [self._t('{title} — {count} converted inputs — {identity}',
                title=row['title'], count=row['inputs'], identity=row['id'][:8]) for row in rows]
            picker = self.wx.SingleChoiceDialog(self.dialog,
                self._t('Select a completed WAV conversion batch; all reviewed tracks will be retained.'),
                self._t('Choose converted audio batch'), choices)
            try:
                picker.SetName(self._t('Choose converted audio batch'))
                if picker.ShowModal() == self.wx.ID_OK:
                    index = picker.GetSelection()
                    if 0 <= index < len(rows):
                        self.wx.CallAfter(self._review_media_selection, rows[index]['id'])
            finally:
                picker.Destroy()
        self.session.submit(self._t('Reading completed media conversion batches'),
            lambda: self.service.media_batches(cancelled=self.session.stopped), listed, kind='media-list')

    def _review_media_selection(self, identity):
        if (not self.session.current() or self.session.busy or self.current_job is not None or self.sources
                or getattr(self, 'retained_job_id', None) is not None):
            return
        def reviewed(batch):
            self.media_batch = batch
            self.source_list.SetItems([self._media_track_label(track.receipt()) for track in batch.tracks])
            self.controls()
            self.report(self._t('Reviewed converted tracks: {count}. Choose a runtime and Prepare; no worker has started.',
                                count=len(batch.tracks)))
        self.session.submit(self._t('Verifying converted audio and selected streams'),
            lambda: self.service.review_media_batch(identity, cancelled=self.session.stopped),
            reviewed, kind='media-review')

    def _media_track_label(self, receipt):
        return self._t('{name} — audio stream {index} — {bytes} WAV bytes',
                       name=receipt['source']['name'], index=receipt['stream_index'],
                       bytes=receipt['output']['bytes'])

    def remove_source(self, event=None):
        if (self.session.busy or self.current_job is not None or getattr(self, 'media_batch', None) is not None
                or getattr(self, 'retained_job_id', None) is not None):
            return
        index = self.source_list.GetSelection()
        if 0 <= index < len(self.sources):
            self.sources = self.sources[:index] + self.sources[index + 1:]
            self.source_list.SetItems(list(self.sources))
            self.controls()

    def choose_manifest(self, event=None):
        if self.session.busy:
            return
        picker = self.wx.FileDialog(self.dialog, self._t('Choose the reviewed local transcription runtime manifest'),
            wildcard=self._t('Runtime manifest (*.json)|*.json'), style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if picker.ShowModal() == self.wx.ID_OK:
                self.session.guard()
                self.manifest_path = picker.GetPath()
                self.runtime_profile = None
                self.manifest.ChangeValue(self.manifest_path)
                self.controls()
                self.report(self._t('Selected a local manifest. Its entire inventory and exact job identity are checked before execution.'))
        except Exception as exc:
            self.report(_error_text(exc, self._t))
        finally:
            picker.Destroy()

    def _runtime_for(self, manifest_path, profile):
        if profile is None:
            return manifest_path
        from ..runtime_settings import EngineProfileStore
        identity, expected = profile
        reviewed = EngineProfileStore(self.root).admit(
            identity, engine='supplied-whisper', cancelled=self.session.stopped)
        if (reviewed.manifest.manifest_sha256 != expected
                or str(reviewed.manifest.path) != manifest_path):
            raise ValueError(self._t('The saved runtime selection changed. Review and select it again.'))
        return str(reviewed.manifest.path)

    def choose_profile(self, event=None):
        if self.session.busy:
            return
        from ..runtime_settings import EngineProfileStore
        try:
            store = EngineProfileStore(self.root)
            profiles = tuple(row for row in store.snapshot().profiles
                             if row.enabled and row.engine == 'supplied-whisper')
            if not profiles:
                self.report(self._t('No enabled transcription runtime is registered. Use Engine settings to review an installed manifest.'))
                return
            picker = self.wx.SingleChoiceDialog(self.dialog, self._t('Choose a saved local transcription runtime'),
                self._t('Saved transcription runtimes'), [row.name for row in profiles])
            try:
                if picker.ShowModal() != self.wx.ID_OK:
                    return
                index = picker.GetSelection()
                if not 0 <= index < len(profiles):
                    raise ValueError(self._t('Choose a saved transcription runtime.'))
                profile = profiles[index]
            finally:
                picker.Destroy()
            self.runtime_profile, self.manifest_path = None, ''
            self.manifest.ChangeValue('')
            def selected(reviewed):
                values = None
                if self.current_job is None:
                    values = settings_from_controls(self.fields, translate=self._t)
                    values['model'] = reviewed.manifest.settings['model']
                    values = validate_settings(values)
                self.runtime_profile = (profile.id, reviewed.manifest.manifest_sha256)
                self.manifest_path = str(reviewed.manifest.path)
                self.manifest.ChangeValue(self.manifest_path)
                if values is not None:
                    apply_settings(self.fields, values)
                    self.runtime_identity.ChangeValue(reviewed.manifest.manifest_sha256)
                self.controls()
                self.report(self._t('Selected {name}. Prepare and Start recheck the local registration and all runtime files.',
                                    name=profile.name))
            self.session.submit(self._t('Verifying saved transcription runtime'),
                lambda: store.admit(profile.id, engine='supplied-whisper', cancelled=self.session.stopped),
                selected, kind='review')
        except Exception as exc:
            self.report(_error_text(exc, self._t))

    def engine_settings(self, event=None):
        if self.session.busy:
            return
        from .engine_settings import show_engine_settings
        try:
            self.session.guard()
            show_engine_settings(self.frame, parent=self.dialog)
            self.controls()
        except Exception as exc:
            self.report(_error_text(exc, self._t))

    def setup_runtime(self, event=None):
        from .transcription_setup import show_setup
        try:
            show_setup(self)
        except Exception as exc:
            self.report(_error_text(exc, self._t))

    def _selected_definition(self, identity, definition):
        self.session.guard()
        self.current_job, self.definition, self.summary = identity, definition, None
        self.retained_job_id = None
        self.outputs.SetItems([])
        self.title.ChangeValue(definition['title'])
        apply_settings(self.fields, definition['settings'])
        self.runtime_identity.ChangeValue(definition['runtime_manifest_sha256'])
        origins = definition.get('source_provenance', ())
        labels = []
        for index, row in enumerate(definition['inputs']):
            receipt = origins[index].get('media_conversion') if index < len(origins) else None
            labels.append(self._media_track_label(receipt) if receipt is not None else
                self._t('{path} — {bytes} bytes', path=row.get('path', row['relative']), bytes=row['bytes']))
        self.source_list.SetItems(labels)
        self.controls()
        self.report(self._t('Prepared job: {count} retained inputs. Settings are read-only. Start verifies the explicitly selected runtime.',
                            count=len(definition['inputs'])))

    def new(self, event=None):
        if self.session.busy:
            return
        self.session.guard()
        self.current_job = self.definition = self.summary = None
        self.sources, self.manifest_path, self.pause_requested = (), '', False
        self.media_batch = None
        self.retained_job_id = None
        self.runtime_profile = None
        self.title.ChangeValue(self._t('Local transcription'))
        self.manifest.ChangeValue('')
        self.runtime_identity.ChangeValue('')
        self.source_list.SetItems([])
        self.outputs.SetItems([])
        apply_settings(self.fields, dict(DEFAULT_SETTINGS))
        self.controls()
        self.report(self._t('Choose inputs, a reviewed local runtime and settings, then Prepare. No worker has started.'))

    def reprepare(self, event=None):
        if self.session.busy:
            return
        try:
            self.session.guard()
            if self.current_job is None or self.definition is None:
                raise ValueError(self._t('Review a saved or prepared job before reusing its inputs.'))
            definition = self.definition
            self.retained_job_id = self.current_job
            self.current_job = self.definition = self.summary = None
            self.sources, self.media_batch, self.pause_requested = (), None, False
            self._run_pause = None
            self.title.ChangeValue(definition['title'])
            apply_settings(self.fields, definition['settings'])
            self.runtime_identity.ChangeValue('')
            self.outputs.SetItems([])
            self.controls()
            self.title.SetFocus()
            self.report(self._t('Ready to create a new job from {count} retained inputs. Change settings or choose a runtime, then Prepare. The existing job stays available.',
                                count=len(definition['inputs'])))
        except Exception as exc:
            self.report(_error_text(exc, self._t))

    def historical(self, event=None):
        from .legacy_transcription import open_recovery
        open_recovery(self)

    def refresh(self, event=None):
        def loaded(rows):
            self.rows = tuple(rows)
            self.jobs_list.SetItems([self._t('{title} — {count} retained inputs — {identity}',
                title=row['title'], count=row['inputs'], identity=row['id'][:8]) for row in self.rows])
            self.controls()
            self.report(self._t('{count} saved local jobs. Select a job and review its frozen settings.', count=len(rows)))
        self.session.submit(self._t('Reading saved transcription jobs'),
            lambda: self.service.jobs(cancelled=self.session.stopped), loaded, kind='list')

    def load(self, event=None):
        index = self.jobs_list.GetSelection()
        if not 0 <= index < len(self.rows):
            self.report(self._t('Select a saved job first.'))
            return
        identity = self.rows[index]['id']
        self.session.submit(self._t('Reviewing prepared transcription'),
            lambda: self.service.definition(identity, verify_inputs=False, cancelled=self.session.stopped),
            lambda definition: self._selected_definition(identity, definition), kind='review')

    def prepare(self, event=None):
        try:
            if self.current_job is not None:
                raise ValueError(self._t('Choose New job before changing a prepared request.'))
            settings = settings_from_controls(self.fields, translate=self._t)
            sources, manifest, title = tuple(self.sources), self.manifest_path, self.title.GetValue()
            batch = getattr(self, 'media_batch', None)
            retained = getattr(self, 'retained_job_id', None)
            profile = self.runtime_profile
            if not title.strip() or len(title) > 200 or any(ord(char) < 32 for char in title):
                raise ValueError(self._t('Enter a nonempty job title of at most 200 characters.'))
            if not (sources or batch or retained) or not manifest:
                raise ValueError(self._t('Choose explicit inputs and a reviewed local runtime first.'))
            def work():
                selected_manifest = self._runtime_for(manifest, profile)
                if retained is not None:
                    identity = self.service.prepare(None, selected_manifest, settings, title=title,
                        retained_job_id=retained, cancelled=self.session.stopped)
                elif batch is None:
                    identity = self.service.prepare(sources, selected_manifest, settings, title=title,
                                                    cancelled=self.session.stopped)
                else:
                    identity = self.service.prepare_media_batch(batch, selected_manifest, settings, title=title,
                                                                cancelled=self.session.stopped)
                return identity, self.service.definition(identity, verify_inputs=False,
                                                          cancelled=self.session.stopped)
            self.session.submit(self._t('Retaining selected transcription inputs'), work,
                lambda result: self._selected_definition(*result), kind='prepare')
        except Exception as exc:
            self.report(_error_text(exc, self._t))

    def _verified(self, summary):
        self.summary = summary
        self.outputs.SetItems([self._t('{path} — {format} — {bytes} bytes',
            path=row['path'], format=row['format'].upper(), bytes=row['bytes']) +
            ('' if reading_copy_eligible(row) else self._t(' — unavailable for reading copy (8 MiB text limit)')) +
            (self._t(' — unavailable for timed editing or comparison (one recording, 16 MiB limit)')
             if row['format'] == 'json' and not timed_output_eligible(row) else '')
            for row in summary['outputs']])
        if summary['outputs']:
            self.outputs.SetSelection(0)
        self.controls()
        notice = (self._t(' Historical results remain available; Start requires a newly checked local runtime.')
                  if summary.get('historical') else '')
        self.report(self._t('Verified {outputs} outputs for {inputs} retained inputs. Reading copies preserve these originals.',
                            outputs=summary['output_count'], inputs=summary['input_count']) + notice)

    def start(self, event=None):
        if self.session.busy:
            return
        try:
            if self.current_job is None or not self.manifest_path:
                raise ValueError(self._t('Review a prepared job and explicitly choose its runtime manifest.'))
            identity, manifest = self.current_job, self.manifest_path
            profile = self.runtime_profile
            self.summary, self.pause_requested = None, False
            pause = self._run_pause = _RunPause(self.service, identity)
            self.outputs.SetItems([])
            def run():
                progress = getattr(self.frame, 'operation_progress', None)
                event = getattr(progress, 'event', None)
                token = getattr(event, 'token', None)
                generation = self.session.generation
                def advanced(done, total, phase):
                    # Deliver both views on the same guarded native event.
                    self.wx.CallAfter(self._progress, generation, done, total, phase, progress, token)
                selected_manifest = self._runtime_for(manifest, profile)
                return self.service.run(identity, selected_manifest, cancelled=self.session.stopped,
                                        progress=advanced, controls_ready=pause.admitted)
            self.session.submit(self._t('Running reviewed local transcription'), run, self._verified,
                kind='run', total=len(self.definition['inputs']))
        except Exception as exc:
            self.report(_error_text(exc, self._t))

    def _progress(self, generation, done, total, phase, progress=None, token=None):
        if (not self.session.busy or self.session.kind != 'run'
                or generation != self.session.generation or self.session.operation_finished
                or self.session.stopped()):
            return
        # A child completion observation is not a verified product result.
        phase = self._t('verifying' if phase in ('completed', 'завершено') else str(phase))
        if progress is not None and token is not None:
            try:
                progress.update(done, total, phase, token=token)
            except Exception:
                # An optional progress observer cannot revoke the operation.
                pass
        self.report(self._t('{done}/{total} files: {phase}', done=done, total=total, phase=phase))

    def _request_stop(self):
        if self.session.kind == 'run' and self.current_job is not None:
            self.service.control(self.current_job, 'stop')
        self.controls()

    def pause(self, event=None):
        if (self.session.busy and self.session.kind == 'run' and not self.session.operation_finished
                and not self.session.stopped() and self._run_pause is not None):
            try:
                self._run_pause.set(True)
                self.pause_requested = True
                self.controls()
                self.report(self._t('Pause requested. Progress will report when the worker reaches its checkpoint.'))
            except Exception as exc:
                self.report(_error_text(exc, self._t))

    def resume(self, event=None):
        if (self.session.busy and self.session.kind == 'run' and not self.session.operation_finished
                and not self.session.stopped() and self._run_pause is not None):
            try:
                self._run_pause.set(False)
                self.pause_requested = False
                self.controls()
                self.report(self._t('Resume requested for this running job.'))
            except Exception as exc:
                self.report(_error_text(exc, self._t))

    def verify(self, event=None):
        if self.current_job is None:
            return
        identity = self.current_job
        self.summary = None
        self.outputs.SetItems([])
        self.session.submit(self._t('Verifying completed transcription outputs'),
            lambda: self.service.completed(identity, cancelled=self.session.stopped), self._verified, kind='verify')

    def _selected_output(self):
        index = self.outputs.GetSelection()
        if self.current_job is None or self.summary is None or not 0 <= index < len(self.summary['outputs']):
            return None
        return self.summary['outputs'][index]

    def reading(self, event=None):
        if self.session.busy:
            return
        row = self._selected_output()
        if row is None:
            self.report(self._t('Verify and select one output first.'))
            return
        if not reading_copy_eligible(row):
            self.report(self._t('Choose a verified text output of at most 8 MiB for the reading editor.'))
            return
        identity, relative = self.current_job, row['path']
        completion_sha = self.summary['completion_sha256']
        def open_copy(project):
            from ..reader.narration import NarrationStore
            from .narration_editor import open_narration_editor
            self.session.guard()
            open_narration_editor(self.dialog, NarrationStore(self.root), project, guard=self.session.guard)
        self.session.submit(self._t('Opening a verified transcript as a reading copy'),
            lambda: self.service.reading_copy(identity, relative, expected_completion_sha256=completion_sha,
                                              cancelled=self.session.stopped),
            open_copy, kind='reading')

    def open_subtitles(self, event=None):
        if self.session.busy:
            return
        from ..transcription_subtitles import load_project
        wx = self.wx
        picker = wx.FileDialog(self.dialog, self._t('Open saved timed subtitle project'),
            wildcard=self._t('JSON files (*.json)|*.json'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            path = Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK else None
        finally:
            picker.Destroy()
        if path is None:
            return
        def opened(result):
            from .transcription_subtitle_editor import SubtitleDialog
            self.session.guard()
            project, digest = result
            editor = SubtitleDialog(self.dialog, project, frame=self.frame,
                private_root=self.root, guard=self.session.guard)
            editor.controller.accept_open(path, (project, digest))
            editor.show()
        self.session.submit(self._t('Opening saved timed subtitles'),
            lambda: load_project(path, cancelled=self.session.stopped), opened, kind='subtitles')

    def subtitles(self, event=None):
        row = self._selected_output()
        if self.session.busy:
            return
        if not timed_output_eligible(row):
            self.report(self._t('Verify and select one per-recording JSON transcript of at most 16 MiB to edit timed subtitles.'))
            return
        from ..transcription_subtitles import from_verified
        identity, relative = self.current_job, row['path']
        completion_sha = self.summary['completion_sha256']
        def opened(project):
            from .transcription_subtitle_editor import open_subtitle_editor
            self.session.guard()
            open_subtitle_editor(self.dialog, project, frame=self.frame,
                private_root=self.root, guard=self.session.guard)
        self.session.submit(self._t('Opening timed transcript segments'),
            lambda: from_verified(self.service, identity, relative, expected_completion_sha256=completion_sha,
                                        cancelled=self.session.stopped),
            opened, kind='subtitles')

    def export(self, event=None):
        session, service, frame, window = self.session, self.service, self.frame, self.dialog
        if (session.busy or not session.current() or session.close_requested
                or getattr(frame, 'working', False) or self.current_job is None or self.summary is None
                or getattr(self, '_export_request', None) is not None):
            return
        from ..audio.paths import filename_component
        from ..transcription_exports import FORMATS, PublishedExportError, export_results
        from .research_actions import NativeDialogs

        identity, root, generation = self.current_job, self.root, session.generation
        summary_object, summary = self.summary, deepcopy(self.summary)
        completion_sha = summary['completion_sha256']
        available = {row['format'] for row in summary['outputs']}
        formats = tuple(name for name in FORMATS if name in available)
        if not formats:
            return
        request = self._export_request = object()
        stop = session.cancel
        # A new explicit export may follow an earlier completed Stop request.
        stop.clear()

        def reviewed_current():
            # This guard is also used by the worker: it reads no native controls.
            return (self.session is session and self.service is service and self.frame is frame
                    and self.dialog is window and self.root == root and session.cancel is stop
                    and session.current() and not session.close_requested
                    and self.current_job == identity and self.summary is summary_object
                    and self.summary == summary)

        def modal_current():
            return (getattr(self, '_export_request', None) is request and reviewed_current()
                    and session.generation == generation and not session.busy
                    and not getattr(frame, 'working', False) and not stop.is_set())

        def worker_current():
            return reviewed_current() and session.generation == generation + 1

        def copy_outputs():
            try:
                return export_results(service, identity, parent / name, formats=chosen,
                    expected_completion_sha256=completion_sha,
                    cancelled=lambda: session.stopped() or not worker_current())
            except PublishedExportError as exc:
                return {'path': str(exc.destination), 'directory_sync_pending': True}

        def published(result):
            if not worker_current():
                return
            if result.get('directory_sync_pending'):
                self.report(self._t('Export moved to {path}. Directory synchronization could not be confirmed. '
                                    'Keep this folder for verification.', path=result['path']))
                return
            message = self._t('Exported {files} verified files to {path}.', files=result['files'], path=result['path'])
            self.report(' '.join(filter(None, (message, result.get('cleanup_warning')))))

        try:
            wx = self.wx
            chooser = wx.MultiChoiceDialog(window, self._t('Select the verified formats to copy'),
                self._t('Export verified transcription'), choices=[name.upper() for name in formats])
            try:
                if not modal_current():
                    return
                chooser.SetSelections(tuple(range(len(formats))))
                if not modal_current():
                    return
                accepted = chooser.ShowModal()
                if not modal_current() or accepted != wx.ID_OK:
                    return
                chosen = tuple(formats[index] for index in chooser.GetSelections())
                if not modal_current():
                    return
            finally:
                chooser.Destroy()
            if not modal_current():
                return
            if not chosen:
                self.report(self._t('Select at least one verified format to export.'))
                return
            folder = wx.DirDialog(window, self._t('Choose the parent folder for the transcription export'),
                style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
            try:
                if not modal_current():
                    return
                accepted = folder.ShowModal()
                if not modal_current() or accepted != wx.ID_OK:
                    return
                parent = Path(folder.GetPath())
                if not modal_current():
                    return
            finally:
                folder.Destroy()
            if not modal_current():
                return
            name = NativeDialogs().text(window, self._t('Export verified transcription'),
                self._t('Name of the new export folder'), value='transcription-' + identity[:12])
            if not modal_current() or name is None:
                return
            filename_component(name)
            session.submit(self._t('Exporting verified transcription outputs'), copy_outputs, published,
                           kind='export', still_current=worker_current)
        except Exception as exc:
            if modal_current():
                self.report(_error_text(exc, self._t))
        finally:
            if getattr(self, '_export_request', None) is request:
                self._export_request = None

    def _selected_text_for_comparison(self):
        index = self.outputs.GetSelection()
        if self.current_job is None or self.summary is None or not 0 <= index < len(self.summary['outputs']):
            return None
        row = self.summary['outputs'][index]
        kind = row.get('format')
        if (kind == 'txt' and reading_copy_eligible(row)
                and not self.summary.get('output_settings', {}).get('include_headers')):
            return row['path'], kind
        if timed_output_eligible(row):
            return row['path'], kind
        return None

    def compare_words(self, event=None):
        session, service, frame = self.session, self.service, self.frame
        selected = self._selected_text_for_comparison()
        if (selected is None or session.busy or not session.current() or session.close_requested
                or getattr(frame, 'working', False) or getattr(self, '_compare_request', None) is not None):
            return
        window = self.dialog
        from .research_actions import NativeDialogs
        from ..transcription_quality import review_recognized_text

        identity, root, generation = self.current_job, self.root, session.generation
        summary_object, summary = self.summary, deepcopy(self.summary)
        completion_sha = summary['completion_sha256']
        relative, kind = selected
        request = self._compare_request = object()
        stop = session.cancel
        stop.clear()

        def reviewed_current():
            # Worker-safe: do not read native controls off the UI thread.
            return (self.session is session and self.service is service and self.frame is frame
                    and self.dialog is window and self.root == root and session.cancel is stop
                    and session.current() and not session.close_requested
                    and self.current_job == identity and self.summary is summary_object
                    and self.summary == summary)

        def modal_current():
            return (getattr(self, '_compare_request', None) is request and reviewed_current()
                    and session.generation == generation and not session.busy
                    and not getattr(frame, 'working', False) and not stop.is_set()
                    and self._selected_text_for_comparison() == selected)

        def worker_current():
            return reviewed_current() and session.generation == generation + 1

        def delivery_current():
            return (worker_current() and not stop.is_set()
                    and self._selected_text_for_comparison() == selected)

        try:
            dialogs = NativeDialogs()
            if not modal_current():
                return
            expected = dialogs.text(window, self._t('Verify the spoken words'),
                                    self._t('Expected verbatim words'), multiline=True)
            if not modal_current() or expected is None:
                return
        except Exception as exc:
            if modal_current():
                self.report(_error_text(exc, self._t))
            return
        finally:
            if getattr(self, '_compare_request', None) is request:
                self._compare_request = None

        def compare():
            if kind == 'json':
                from ..transcription_subtitles import from_verified
                project = from_verified(service, identity, relative, expected_completion_sha256=completion_sha,
                                        cancelled=session.stopped)
                recognized = ' '.join(cue['text'] for cue in project['cues'])
            else:
                transcript = service.reading_copy(identity, relative, expected_completion_sha256=completion_sha,
                                              cancelled=session.stopped)
                recognized = transcript.original_text
            return review_recognized_text(expected, recognized, cancelled=session.stopped)

        def present(report):
            if 'character_error_rate' in report:
                lines = [self._t('Expected characters {reference_characters}. Recognized characters {recognized_characters}.',
                                 **report),
                         self._t('Character error rate {character_error_rate:.2%}. '
                                 'Substitutions {substitutions}, deletions {deletions}, insertions {insertions}.', **report)]
                position_label = 'Difference {index}, near expected character {position}.'
                match_label = 'The normalized characters match in order.'
                empty_label = 'No characters in this interval.'
            else:
                lines = [self._t('Expected words {reference_words}. Recognized words {recognized_words}.', **report),
                         self._t('Word error rate {word_error_rate:.2%}. '
                                 'Substitutions {substitutions}, deletions {deletions}, insertions {insertions}.', **report),
                         self._t('The error rate uses minimum word edits; the differences below are reading aids.')]
                position_label = 'Difference {index}, near expected word {position}.'
                match_label = 'The normalized words match in order.'
                empty_label = 'No words in this interval.'
            if report['matches']:
                lines.append(self._t(match_label))
            for index, row in enumerate(report['differences'], 1):
                lines.extend(('', self._t(position_label, index=index, position=row['expected_position']),
                    self._t('Expected. {text}', text=row['expected'] or self._t(empty_label)),
                    self._t('Recognized. {text}', text=row['recognized'] or self._t(empty_label))))
            lines.extend(('', self._t('Listen to the audio to confirm pronunciation, stress and any apparent missing words.')))
            dialogs.show(window, self._t('Word comparison with the verified transcript'), '\n'.join(lines))

        session.submit(self._t('Comparing expected words with the verified local transcript'), compare, present,
                       kind='compare', still_current=worker_current, delivery_current=delivery_current)

    def close(self, event=None):
        finished = self.session.request_close()
        if not finished and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _finish_close(self):
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self, *, on_ready=None):
        self.report(self._t('Local processing only. Prepare retains selected inputs; Start is a separate reviewed action. '
                           'No runtime, model, provider or language is downloaded automatically.'))
        self.wx.CallAfter(self.refresh)
        if on_ready is not None:
            self.wx.CallAfter(on_ready, self)
        try:
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_transcription(frame, *, service=None, on_ready=None):
    return TranscriptionDialog(frame, service=service).show(on_ready=on_ready)


class TranscriptionActions:
    def __init__(self, frame):
        self.frame = frame

    def open(self, event=None):
        return show_transcription(self.frame)


def install_transcription_actions(frame):
    """Use the shared keyboard registry; installation is idempotent."""
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'transcription_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                 if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() in ('tools', 'інструменти')), None)
    if menu is None:
        raise ValueError('Install the shared Tools menu before local transcription.')
    actions = TranscriptionActions(frame)
    t = transcription_translator(frame)
    item = menu.Append(wx.ID_ANY, t('Local speech &transcription...'))
    frame.Bind(wx.EVT_MENU, actions.open, item)
    register_menu_command(frame, CommandSpec('transcription.local', t('Local speech transcription'), 'main'), item)
    frame.transcription_actions = actions
    return actions
