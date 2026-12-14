"""Native local-speaker detection over an existing timed subtitle project."""
from copy import deepcopy
from pathlib import Path

from .. import transcription_diarization as diarization
from .. import transcription_subtitles as subtitles
from ..transcription_state import DIRECTORY
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession, _error_text


_UK = {
    diarization.AUDIO_STREAM_ERROR: 'Запис містить кілька звукових доріжок. Виділіть потрібну доріжку й транскрибуйте її перед розрізненням мовців.',
    'Detect speakers': 'Розрізнення мовців',
    'Stopped. The subtitle project was not changed.': 'Операцію зупинено. Проєкт субтитрів не змінено.',
    'Choose the original recording and the installed local speaker model. For MP3 or video, choose FFmpeg if it is not already available. Review the model, then start. The resulting labels can be corrected in the subtitle editor.': 'Виберіть початковий запис і встановлену локальну модель мовців. Для MP3 або відео виберіть FFmpeg, якщо він ще недоступний. Перевірте модель, потім запустіть обробку. Отримані позначення можна виправити в редакторі субтитрів.',
    'Original recording': 'Початковий запис',
    'Speaker detection mode': 'Режим розрізнення мовців',
    'Streaming (default)': 'Потоковий (типовий)',
    'Full attention (experimental, up to 30 seconds)': 'Повна увага (експериментально, до 30 секунд)',
    'Full attention is available only for recordings up to 30 seconds.': 'Повна увага доступна лише для записів тривалістю до 30 секунд.',
    'Choose a supported speaker detection mode.': 'Виберіть підтримуваний режим розрізнення мовців.',
    'Speaker runtime manifest': 'Маніфест локального рушія мовців',
    'FFmpeg executable (optional)': 'Виконуваний файл FFmpeg (необов’язково)',
    'Choose &FFmpeg...': 'Вибрати FFmpeg... (&F)',
    'Choose the FFmpeg executable': 'Виберіть виконуваний файл FFmpeg',
    'FFmpeg executable|ffmpeg.exe;ffmpeg|All files|*': 'Виконуваний файл FFmpeg|ffmpeg.exe;ffmpeg|Усі файли|*',
    'Choose &recording...': 'Вибрати запис... (&R)',
    'Choose &model...': 'Вибрати модель... (&M)',
    'Re&view model': 'Перевірити модель (&V)',
    '&Start detection': 'Почати розрізнення (&S)',
    'S&top detection': 'Зупинити розрізнення (&T)',
    '&Close': 'Закрити (&C)',
    'Reviewed speaker model': 'Перевірена модель мовців',
    'Speaker detection status': 'Стан розрізнення мовців',
    'Choose the original recording': 'Виберіть початковий запис',
    'Choose the installed speaker runtime manifest': 'Виберіть маніфест установленого рушія мовців',
    'Media files|*.wav;*.mp3;*.flac;*.m4a;*.ogg;*.opus;*.wma;*.mp4;*.mkv;*.webm;*.mov;*.avi|All files|*': 'Медіафайли|*.wav;*.mp3;*.flac;*.m4a;*.ogg;*.opus;*.wma;*.mp4;*.mkv;*.webm;*.mov;*.avi|Усі файли|*',
    'JSON files (*.json)|*.json': 'Файли JSON (*.json)|*.json',
    'Reviewing local speaker model': 'Перевірка локальної моделі мовців',
    'Detecting speakers in the original recording': 'Розрізнення мовців у початковому записі',
    'Verifying original recording and local speaker runtime': 'Перевірка початкового запису та локального рушія мовців',
    'Decoding the recording locally': 'Локальне декодування запису',
    'Validating detected speaker intervals': 'Перевірка виявлених інтервалів мовців',
    'Choose a local speaker runtime manifest first.': 'Спочатку виберіть маніфест локального рушія мовців.',
    'Choose the original recording first.': 'Спочатку виберіть початковий запис.',
    'Review the selected speaker model before starting.': 'Перед запуском перевірте вибрану модель мовців.',
    'Model selection changed. Review the selected model again.': 'Вибір моделі змінився. Перевірте вибрану модель ще раз.',
    'Model: {model}\nRevision: {revision}\nLicense: {license}\nLocal files verified. Detection supports up to eight speaker labels.': 'Модель: {model}\nРевізія: {revision}\nЛіцензія: {license}\nЛокальні файли перевірено. Підтримується до восьми позначень мовців.',
    'Model verified. Start detection when the original recording is selected.': 'Модель перевірено. Виберіть початковий запис і запустіть розрізнення.',
    'The speaker result belongs to a different subtitle project.': 'Результат розрізнення мовців належить іншому проєкту субтитрів.',
}


_PHASE_MESSAGES = {
    'verifying': 'Verifying original recording and local speaker runtime',
    'decoding': 'Decoding the recording locally',
    'detecting_speakers': 'Detecting speakers in the original recording',
    'validating_speakers': 'Validating detected speaker intervals',
}


def _mode_choices(duration_ms):
    choices = [('streaming', 'Streaming (default)')]
    if type(duration_ms) is int and 1 <= duration_ms <= subtitles.MAX_FULL_ATTENTION_MS:
        choices.append(('full-attention', 'Full attention (experimental, up to 30 seconds)'))
    return tuple(choices)


def _selected_mode(choices, index, translate):
    if type(index) is not int or not 0 <= index < len(choices):
        raise ValueError(translate('Choose a supported speaker detection mode.'))
    return choices[index][0]


def _status_translator(original, translate):
    def message(text, **values):
        if text == 'Stopped. Prepared inputs and completed files remain available for review.':
            return translate('Stopped. The subtitle project was not changed.')
        return original(text, **values)
    return message


def _speaker_error(error, translate):
    if isinstance(error, InterruptedError):
        return translate('Stopped. The subtitle project was not changed.')
    return _error_text(error, translate)


class DiarizationDialog:
    def __init__(self, parent, project, *, frame, private_root, guard=lambda: None):
        import wx
        self.wx, self.frame, self.guard = wx, frame, guard
        self.project = deepcopy(subtitles.validate_project(project))
        self.private_root = Path(private_root)
        self.t = dialog_translator(frame, _UK)
        self.reviewed = self.reviewed_path = self.result = None
        self.dialog = wx.Dialog(parent, title=self.t('Detect speakers'), size=(780, 620),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(self.t('Detect speakers'))
        self.fields, self.buttons = {}, {}
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report,
                close=lambda: self.dialog.EndModal(wx.ID_CLOSE))
            self.session.t = _status_translator(self.session.t, self.t)
            self._bind()
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx, t, dialog = self.wx, self.t, self.dialog
        layout = wx.BoxSizer(wx.VERTICAL)
        help_text = wx.StaticText(dialog, label=t('Choose the original recording and the installed local speaker model. For MP3 or video, choose FFmpeg if it is not already available. Review the model, then start. The resulting labels can be corrected in the subtitle editor.'))
        help_text.Wrap(730)
        layout.Add(help_text, 0, wx.EXPAND | wx.ALL, 7)
        for key, label, action in (
                ('media', 'Original recording', 'Choose &recording...'),
                ('ffmpeg', 'FFmpeg executable (optional)', 'Choose &FFmpeg...'),
                ('manifest', 'Speaker runtime manifest', 'Choose &model...')):
            layout.Add(wx.StaticText(dialog, label=t(label)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 7)
            row = wx.BoxSizer(wx.HORIZONTAL)
            field = wx.TextCtrl(dialog)
            field.SetName(t(label))
            field.SetMaxLength(4096)
            self.fields[key] = field
            row.Add(field, 1, wx.EXPAND | wx.ALL, 4)
            button = wx.Button(dialog, label=t(action))
            button.SetName(accessible_caption(t(action)))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 4)
            layout.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 3)
        source = self.project['source']
        retained = self.private_root / DIRECTORY / source['job_id'] / source['input_path']
        if retained.is_file():
            self.fields['media'].ChangeValue(str(retained))
        self.mode_choices = _mode_choices(self.project['duration_ms'])
        label = t('Speaker detection mode')
        layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 7)
        self.mode = wx.Choice(dialog, choices=[t(caption) for _, caption in self.mode_choices])
        self.mode.SetName(label)
        self.mode.SetSelection(0)
        layout.Add(self.mode, 0, wx.EXPAND | wx.ALL, 7)
        if len(self.mode_choices) == 1:
            layout.Add(wx.StaticText(dialog, label=t('Full attention is available only for recordings up to 30 seconds.')),
                       0, wx.EXPAND | wx.LEFT | wx.RIGHT, 7)
        layout.Add(wx.StaticText(dialog, label=t('Reviewed speaker model')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 7)
        self.details = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 110))
        self.details.SetName(t('Reviewed speaker model'))
        layout.Add(self.details, 1, wx.EXPAND | wx.ALL, 7)
        layout.Add(wx.StaticText(dialog, label=t('Speaker detection status')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 7)
        self.status = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 65))
        self.status.SetName(t('Speaker detection status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 7)
        row = wx.WrapSizer(wx.HORIZONTAL)
        for key, label in (('review', 'Re&view model'), ('start', '&Start detection'),
                           ('stop', 'S&top detection'), ('close', '&Close')):
            button = wx.Button(dialog, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=t(label))
            button.SetName(accessible_caption(t(label)))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 4)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        wx = self.wx
        self.buttons['media'].Bind(wx.EVT_BUTTON, lambda event: self.choose('media'))
        self.buttons['ffmpeg'].Bind(wx.EVT_BUTTON, lambda event: self.choose('ffmpeg'))
        self.buttons['manifest'].Bind(wx.EVT_BUTTON, lambda event: self.choose('manifest'))
        self.buttons['review'].Bind(wx.EVT_BUTTON, self.review)
        self.buttons['start'].Bind(wx.EVT_BUTTON, self.start)
        self.buttons['stop'].Bind(wx.EVT_BUTTON, self.stop)
        self.buttons['close'].Bind(wx.EVT_BUTTON, self.close)
        self.fields['manifest'].Bind(wx.EVT_TEXT, self.model_changed)
        self.fields['media'].Bind(wx.EVT_TEXT, lambda event: self.controls())
        self.fields['ffmpeg'].Bind(wx.EVT_TEXT, lambda event: self.controls())
        self.mode.Bind(wx.EVT_CHOICE, lambda event: self.controls())
        self.dialog.Bind(wx.EVT_CLOSE, self.close)

    def report(self, message):
        if not self.session.closed:
            self.status.ChangeValue(str(message))
            self.status.SetInsertionPoint(0)

    def _progress(self, generation, phase):
        session = self.session
        if (session.closed or not session.busy or session.operation_finished
                or session.kind != 'diarization' or generation != session.generation
                or session.stopped()):
            return
        if type(phase) is str and phase in _PHASE_MESSAGES:
            self.report(self.t(_PHASE_MESSAGES[phase]))

    def controls(self):
        if not hasattr(self, 'session') or self.session.closed:
            return
        idle = not self.session.busy and self.session.current()
        for field in self.fields.values():
            field.Enable(idle)
        self.mode.Enable(idle and len(self.mode_choices) > 1)
        for key in ('media', 'ffmpeg', 'manifest'):
            self.buttons[key].Enable(idle)
        self.buttons['review'].Enable(idle and bool(self.fields['manifest'].GetValue()))
        self.buttons['start'].Enable(idle and self.reviewed is not None
            and self.reviewed_path == self.fields['manifest'].GetValue()
            and bool(self.fields['media'].GetValue())
            and 0 <= self.mode.GetSelection() < len(self.mode_choices))
        self.buttons['stop'].Enable(self.session.busy and not self.session.cancel.is_set())

    def model_changed(self, event=None):
        self.reviewed = self.reviewed_path = None
        self.details.ChangeValue('')
        self.controls()

    def choose(self, key):
        session = self.session
        if session.busy or not session.current():
            return
        generation = session.generation
        field = self.fields[key]
        previous = field.GetValue()

        def selection_current():
            return (session.current() and not session.busy
                    and session.generation == generation
                    and field.GetValue() == previous)

        try:
            self.guard()
            if not selection_current():
                return
            wx = self.wx
            title, wildcard = {
                'media': ('Choose the original recording',
                    'Media files|*.wav;*.mp3;*.flac;*.m4a;*.ogg;*.opus;*.wma;*.mp4;*.mkv;*.webm;*.mov;*.avi|All files|*'),
                'manifest': ('Choose the installed speaker runtime manifest',
                    'JSON files (*.json)|*.json'),
                'ffmpeg': ('Choose the FFmpeg executable',
                    'FFmpeg executable|ffmpeg.exe;ffmpeg|All files|*'),
            }[key]
            picker = wx.FileDialog(self.dialog, self.t(title), wildcard=self.t(wildcard),
                                   style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            try:
                path = picker.GetPath() if picker.ShowModal() == wx.ID_OK else None
            finally:
                picker.Destroy()
            if path is not None and selection_current():
                # A nested native picker can dispatch Close, a library switch,
                # another operation or a newer selection before returning.
                # Never apply the old picker result to that new owner.
                self.guard()
                if not selection_current():
                    return
                field.SetValue(path)
                if key == 'manifest':
                    self.model_changed()
                self.controls()
        except Exception as error:
            if selection_current():
                self.report(_speaker_error(error, self.t))

    def review(self, event=None):
        if self.session.busy:
            return
        try:
            self.guard()
            path = self.fields['manifest'].GetValue()
            if not path:
                raise ValueError(self.t('Choose a local speaker runtime manifest first.'))
            self.reviewed = self.reviewed_path = None
            self.details.ChangeValue('')

            def reviewed(value):
                self.guard()
                if self.session.stopped():
                    self.report(self.t('Stopped. The subtitle project was not changed.'))
                    return
                if self.fields['manifest'].GetValue() != path:
                    raise ValueError(self.t('Model selection changed. Review the selected model again.'))
                self.reviewed, self.reviewed_path = value, path
                manifest = value.manifest
                self.details.ChangeValue(self.t(
                    'Model: {model}\nRevision: {revision}\nLicense: {license}\nLocal files verified. Detection supports up to eight speaker labels.',
                    model=manifest.model_id, revision=manifest.revision, license=manifest.license))
                self.details.SetInsertionPoint(0)
                self.controls()
                self.report(self.t('Model verified. Start detection when the original recording is selected.'))

            self.session.submit(self.t('Reviewing local speaker model'),
                lambda: diarization.inspect_runtime(Path(path), cancelled=self.session.stopped),
                reviewed, kind='diarization_review')
        except Exception as error:
            self.report(_speaker_error(error, self.t))

    def start(self, event=None):
        if self.session.busy:
            return
        try:
            self.guard()
            if self.reviewed is None or self.reviewed_path != self.fields['manifest'].GetValue():
                raise ValueError(self.t('Review the selected speaker model before starting.'))
            media = self.fields['media'].GetValue()
            if not media:
                raise ValueError(self.t('Choose the original recording first.'))
            reviewed = self.reviewed
            ffmpeg_value = self.fields['ffmpeg'].GetValue()
            ffmpeg = Path(ffmpeg_value) if ffmpeg_value else None
            project = deepcopy(self.project)
            inference_mode = _selected_mode(_mode_choices(project['duration_ms']),
                                            self.mode.GetSelection(), self.t)

            def completed(value):
                self.guard()
                if self.session.stopped():
                    self.report(self.t('Stopped. The subtitle project was not changed.'))
                    return
                subtitles.validate_project(value)
                if value['id'] != self.project['id'] or value['source'] != self.project['source']:
                    raise ValueError(self.t('The speaker result belongs to a different subtitle project.'))
                self.result = deepcopy(value)
                self.session.closed = True
                self.dialog.EndModal(self.wx.ID_OK)

            ambiguous_audio_notice = self.t(diarization.AUDIO_STREAM_ERROR)

            def run():
                generation = self.session.generation

                def advanced(phase):
                    self.session.dispatch(self._progress, generation, phase)

                try:
                    return diarization.diarize_project(project, Path(media), reviewed.manifest.path,
                        expected_manifest_sha256=reviewed.manifest.manifest_sha256,
                        private_root=self.private_root, cancelled=self.session.stopped,
                        ffmpeg=ffmpeg, inference_mode=inference_mode, progress=advanced)
                except diarization.AmbiguousDiarizationAudio as error:
                    raise ValueError(ambiguous_audio_notice) from error

            self.session.submit(self.t('Detecting speakers in the original recording'),
                run, completed, kind='diarization')
        except Exception as error:
            self.report(_speaker_error(error, self.t))

    def stop(self, event=None):
        session = self.session
        if session.closed or not session.busy or session.cancel.is_set():
            return
        if session.operation_finished:
            # The child has settled, but its completion may still be queued on
            # the UI thread. Reject that result without signalling a dead child.
            session.cancel.set()
            self.report(self.t('Stopped. The subtitle project was not changed.'))
        else:
            session.stop()
        self.controls()

    def close(self, event=None):
        finished = self.session.request_close()
        if not finished and event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
            event.Veto()

    def show(self, *, on_ready=None):
        try:
            if on_ready is not None:
                self.wx.CallAfter(on_ready, self)
            self.fields['media'].SetFocus()
            self.dialog.ShowModal()
            return self.result
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def detect_speakers(parent, project, *, frame, private_root, guard=lambda: None, on_ready=None):
    return DiarizationDialog(parent, project, frame=frame,
                            private_root=private_root, guard=guard).show(on_ready=on_ready)
