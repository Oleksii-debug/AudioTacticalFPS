"""Optional remote STT: retain, review, default-No send, passive export."""
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re

from ..provider_stt import CAPABILITY, RETENTION, SUFFIXES, require_profile
from ..remote_transcription import RemoteTranscriptionService
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession

_UK = {
    'Optional remote speech transcription': 'Додаткове віддалене розпізнавання мовлення',
    'Remote transcription workspace': 'Робоче вікно віддаленого розпізнавання',
    'Saved transcription account': 'Збережений обліковий запис розпізнавання',
    'Network mode for this job': 'Режим мережі для цього завдання',
    'LOCAL ONLY': 'Лише локально', 'APPROVED REMOTE': 'Дозволене віддалене виконання',
    'HYBRID': 'Гібридний режим',
    'Selected recording': 'Вибраний запис', 'Input language code, or auto': 'Код мови запису або auto',
    'Job title': 'Назва завдання', 'Remote transcription': 'Віддалене розпізнавання',
    'Estimated charge, currency units': 'Очікувана вартість у валютних одиницях',
    'Maximum local reservation, currency units': 'Найбільший локальний резерв у валютних одиницях',
    'Currency code': 'Код валюти',
    'Prepared recording and cost review': 'Перевірка підготовленого запису та вартості',
    'Saved remote transcription jobs': 'Збережені завдання віддаленого розпізнавання',
    'Verified transcript text': 'Перевірений розпізнаний текст',
    'Remote transcription status': 'Стан віддаленого розпізнавання',
    '&Choose recording...': 'Вибрати запис... (&C)', '&New job': 'Нове завдання (&N)',
    '&Prepare review': 'Підготувати перевірку (&P)', '&Send reviewed recording...': 'Надіслати перевірений запис... (&S)',
    'Refresh saved &jobs': 'Оновити збережені завдання (&J)',
    'Re&view selected job': 'Переглянути вибране завдання (&V)',
    'E&xport verified result...': 'Експортувати перевірений результат... (&X)',
    'S&top': 'Зупинити (&T)', 'C&lose': 'Закрити (&L)',
    'Choose one local audio or video recording': 'Виберіть один локальний аудіо- або відеозапис',
    'Recording files': 'Файли записів', 'Choose a saved transcription account.': 'Виберіть збережений обліковий запис розпізнавання.',
    'Choose a network mode.': 'Виберіть режим мережі.',
    'Choose a local recording first.': 'Спочатку виберіть локальний запис.',
    'Preparing the selected recording': 'Підготовка вибраного запису',
    'Prepared. Review the recording and cost. Nothing has been sent.': 'Підготовлено. Перевірте запис і вартість. Нічого не надіслано.',
    'Send this recording to ElevenLabs?': 'Надіслати цей запис до ElevenLabs?',
    'Send cancelled. The prepared recording remains available.': 'Надсилання скасовано. Підготовлений запис залишається доступним.',
    'Sending the explicitly approved recording': 'Надсилання запису з явним дозволом',
    'Completed. The exact response, transcript and provenance are retained. The final bill is unknown.': 'Завершено. Точну відповідь, текст і походження збережено. Остаточна вартість невідома.',
    'Reading saved remote jobs': 'Читання збережених віддалених завдань',
    'Saved jobs updated. Reopening never sends a recording.': 'Збережені завдання оновлено. Повторне відкриття ніколи не надсилає запис.',
    'Verifying the retained recording and result': 'Перевірка збереженого запису й результату',
    'Retained result verified. Export is local and makes no provider call.': 'Збережений результат перевірено. Експорт локальний і не звертається до постачальника.',
    'Saved review opened. A fresh explicit confirmation is required to send.': 'Збережену перевірку відкрито. Для надсилання потрібне нове явне підтвердження.',
    'This job already has a send review. Check its operation report and prepare a new job before another send.': 'Це завдання вже має запис перевірки надсилання. Перевірте звіт операції й підготуйте нове завдання перед наступним надсиланням.',
    'This historical or unavailable account is for review and export only. Prepare a new job to send.': 'Цей історичний або недоступний обліковий запис придатний лише для перегляду й експорту. Для надсилання підготуйте нове завдання.',
    'Choose a parent folder for a new transcript export': 'Виберіть батьківську папку для нового експорту тексту',
    'Exporting the verified transcript': 'Експорт перевіреного тексту',
    'Verified result exported to {path}.': 'Перевірений результат експортовано до {path}.',
    'Choose a saved STT account in API connections, then reopen this workspace. Saved results can still be reviewed.': 'Виберіть збережений обліковий запис STT у з’єднаннях API й знову відкрийте це вікно. Збережені результати можна переглядати.',
    'Prepare retains one selected recording up to 24 MiB. Send requires a separate data and cost confirmation.': 'Підготовка зберігає один вибраний запис до 24 МіБ. Надсилання потребує окремого підтвердження даних і вартості.',
    'No recording is sent in LOCAL ONLY. HYBRID uses only this selected account, without automatic fallback.': 'У режимі «Лише локально» запис не надсилається. Гібридний режим використовує лише цей вибраний обліковий запис без автоматичної заміни.',
    'Enter a positive amount with at most six decimal places.': 'Уведіть додатну суму щонайбільше із шістьма десятковими знаками.',
    'Provider: {account}; model: {model}; endpoint: {endpoint}': 'Постачальник: {account}; модель: {model}; адреса: {endpoint}',
    'Recording: {name}; {size} bytes; SHA-256 {checksum}': 'Запис: {name}; {size} байтів; SHA-256 {checksum}',
    'Language: {language}; mode: {mode}; job: {identity}': 'Мова: {language}; режим: {mode}; завдання: {identity}',
    'Estimate: {estimate} {currency}; maximum local reservation: {budget} {currency}; one request.': 'Оцінка: {estimate} {currency}; найбільший локальний резерв: {budget} {currency}; один запит.',
    'Outputs: TXT, timed JSON, exact provider response and provenance. Word timestamps are provider reported.': 'Результати: TXT, JSON із часовими мітками, точна відповідь постачальника та походження. Часові мітки слів надає постачальник.',
    'Only this retained recording and the displayed language settings are sent; no other library content is included.': 'Надсилаються лише цей збережений запис і показані мовні налаштування; інший вміст бібліотеки не включено.',
    RETENTION: 'Вибраний запис надсилається до ElevenLabs під вашим обліковим записом. Діє звичайне журналювання та зберігання постачальника; корпоративний режим без зберігання не ввімкнено. Локальна оцінка є резервом, а не остаточним рахунком чи обмеженням рахунку постачальника.',
}
_MODES = ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')


def amount_micros(text):
    try:
        text = str(text).strip()
        if not re.fullmatch(r'[0-9]{1,7}(?:\.[0-9]{1,6})?', text):
            raise ValueError
        value = Decimal(text)
        scaled = value * 1000000
        if (not value.is_finite() or not 1 <= scaled <= 10**12
                or scaled != scaled.to_integral_value()):
            raise ValueError
        return int(scaled)
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError('Enter a positive amount with at most six decimal places.') from None


def review_text(review, translate=lambda message, **values: message.format(**values)):
    return '\n'.join((
        translate('Provider: {account}; model: {model}; endpoint: {endpoint}',
                  account=review.profile_name, model=review.model, endpoint=review.endpoint),
        translate('Recording: {name}; {size} bytes; SHA-256 {checksum}',
                  name=review.source_name, size=review.audio_bytes, checksum=review.audio_sha256),
        translate('Language: {language}; mode: {mode}; job: {identity}',
                  language=review.language, mode=translate(review.mode.replace('_', ' ')), identity=review.job_id),
        translate('Estimate: {estimate} {currency}; maximum local reservation: {budget} {currency}; one request.',
                  estimate=f'{Decimal(review.estimate_micros) / 1000000:f}',
                  budget=f'{Decimal(review.budget_micros) / 1000000:f}', currency=review.currency),
        translate('Only this retained recording and the displayed language settings are sent; no other library content is included.'),
        translate('Outputs: TXT, timed JSON, exact provider response and provenance. Word timestamps are provider reported.'),
        translate(RETENTION)))


class RemoteTranscriptionDialog:
    def __init__(self, frame, *, profile=None, task_policy=None, preference_store=None,
                 project='library', service=None):
        import wx
        from ..provider_preferences import ProviderPreferenceStore
        self.wx, self.frame, self.project = wx, frame, project
        self.t = dialog_translator(frame, _UK)
        self.root = Path(frame.library.root).absolute()
        self.service = service or RemoteTranscriptionService(self.root)
        self.preferences = preference_store or ProviderPreferenceStore(self.root, self.service.profiles)
        if Path(self.service.library_root).absolute() != self.root or Path(self.preferences.root).absolute() != self.root:
            raise ValueError('Remote transcription must belong to the selected library.')
        self.profiles = tuple(p for p in self.service.profiles.profiles() if p.capabilities == ('stt',))
        if profile is None:
            choice = dict(self.preferences.load(self.project).preferences.defaults).get(CAPABILITY)
            if choice is not None:
                profile = choice.current(self.profiles)
        self.initial_profile, self.initial_policy = profile, task_policy
        self.review, self.result, self.policy, self.profile = None, None, None, None
        self.rows, self.source, self.recorded_job = (), '', None
        self.dialog = wx.Dialog(frame, title=self.t('Optional remote speech transcription'),
            size=(930, 830), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(self.t('Remote transcription workspace'))
        self.buttons, self.fields = {}, {}
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=self.controls,
                report=self.report, close=self._finish_close)
            self._bind()
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx, dialog = self.wx, self.dialog
        layout = wx.BoxSizer(wx.VERTICAL)
        body = wx.ScrolledWindow(dialog, style=wx.VSCROLL)
        body.SetScrollRate(0, 12)
        content = wx.BoxSizer(wx.VERTICAL)
        def field(name, label, value='', choices=None, readonly=False, multiline=False):
            label = self.t(label)
            content.Add(wx.StaticText(body, label=label), 0, wx.ALL, 3)
            control = (wx.Choice(body, choices=choices) if choices is not None else
                       wx.TextCtrl(body, value=value,
                           style=(wx.TE_READONLY if readonly else 0) | (wx.TE_MULTILINE if multiline else 0),
                           size=(-1, 120 if multiline else -1)))
            control.SetName(accessible_caption(label))
            content.Add(control, 0, wx.EXPAND | wx.ALL, 3)
            self.fields[name] = control
            return control
        choice = field('profile', 'Saved transcription account', choices=[p.name for p in self.profiles])
        if self.profiles:
            selected = next((i for i, p in enumerate(self.profiles) if p == self.initial_profile), -1)
            choice.SetSelection(selected)
        mode = field('mode', 'Network mode for this job', choices=[self.t(m.replace('_', ' ')) for m in _MODES])
        initial_mode = (self.initial_policy.mode if self.initial_policy is not None else
                        self.preferences.load(self.project).preferences.mode)
        mode.SetSelection(_MODES.index(initial_mode))
        field('source', 'Selected recording', readonly=True)
        field('language', 'Input language code, or auto', 'auto')
        field('title', 'Job title', self.t('Remote transcription'))
        field('estimate', 'Estimated charge, currency units')
        field('budget', 'Maximum local reservation, currency units')
        field('currency', 'Currency code', 'USD')
        self.review_output = field('review', 'Prepared recording and cost review', readonly=True, multiline=True)
        self.transcript = field('transcript', 'Verified transcript text', readonly=True, multiline=True)
        body.SetSizer(content)
        layout.Add(body, 1, wx.EXPAND | wx.ALL, 3)
        label = self.t('Saved remote transcription jobs')
        layout.Add(wx.StaticText(dialog, label=label), 0, wx.ALL, 3)
        self.saved = wx.ListBox(dialog, size=(-1, 85))
        self.saved.SetName(label)
        layout.Add(self.saved, 0, wx.EXPAND | wx.ALL, 3)
        self.status = wx.TextCtrl(dialog, style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 65))
        self.status.SetName(self.t('Remote transcription status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 3)
        buttons = wx.WrapSizer(wx.HORIZONTAL)
        for name, label in (('file', '&Choose recording...'), ('new', '&New job'),
                ('prepare', '&Prepare review'), ('send', '&Send reviewed recording...'),
                ('refresh', 'Refresh saved &jobs'), ('load', 'Re&view selected job'),
                ('export', 'E&xport verified result...'), ('stop', 'S&top'), ('close', 'C&lose')):
            button = wx.Button(dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=self.t(label))
            button.SetName(accessible_caption(self.t(label)))
            buttons.Add(button, 0, wx.ALL, 3)
            self.buttons[name] = button
        layout.Add(buttons, 0, wx.EXPAND | wx.ALL, 3)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        for name, handler in dict(file=self.choose_file, new=self.new, prepare=self.prepare,
                send=self.send, refresh=self.refresh, load=self.load, export=self.export,
                stop=lambda event: self.session.stop(), close=self.close).items():
            self.buttons[name].Bind(self.wx.EVT_BUTTON, handler)
        self.saved.Bind(self.wx.EVT_LISTBOX, lambda event: self.controls())
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)
        dialog_id = self.dialog.GetId()
        def destroyed(event):
            if event.GetId() == dialog_id:
                self.session.closed = True
                self.session.cancel.set()
            event.Skip()
        self.dialog.Bind(self.wx.EVT_WINDOW_DESTROY, destroyed)

    def report(self, message):
        if not self.session.closed:
            self.status.ChangeValue(str(message))
            self.status.SetInsertionPoint(0)
            self.status.SetFocus()

    def controls(self):
        if self.session.closed:
            return
        idle = not self.session.busy and self.session.current()
        editable = idle and self.review is None
        for name in ('profile', 'mode', 'language', 'title', 'estimate', 'budget', 'currency'):
            self.fields[name].Enable(editable)
        self.buttons['file'].Enable(editable)
        self.buttons['prepare'].Enable(editable and bool(self.source) and bool(self.profiles))
        self.buttons['send'].Enable(idle and self.review is not None and self.result is None and self.policy is not None)
        self.buttons['export'].Enable(idle and self.result is not None)
        self.buttons['load'].Enable(idle and self.saved.GetSelection() >= 0)
        for name in ('new', 'refresh'):
            self.buttons[name].Enable(idle)
        self.saved.Enable(idle)
        self.buttons['stop'].Enable(self.session.busy and not self.session.cancel.is_set())

    def new(self, event=None):
        if self.session.busy:
            return
        self.review = self.result = self.policy = self.profile = self.recorded_job = None
        self.review_output.ChangeValue('')
        self.transcript.ChangeValue('')
        self.controls()
        self.buttons['file'].SetFocus()

    def choose_file(self, event=None):
        if self.session.busy or self.review is not None:
            return
        picker = self.wx.FileDialog(self.dialog, self.t('Choose one local audio or video recording'),
            wildcard=self.t('Recording files') + '|' + ';'.join('*' + suffix for suffix in sorted(SUFFIXES)),
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if picker.ShowModal() == self.wx.ID_OK:
                self.source = picker.GetPath()
                self.fields['source'].ChangeValue(self.source)
        finally:
            picker.Destroy()
        self.controls()
        self.fields['language'].SetFocus()

    def prepare(self, event=None):
        if self.session.busy or self.review is not None:
            return
        try:
            index, mode = self.fields['profile'].GetSelection(), self.fields['mode'].GetSelection()
            if not 0 <= index < len(self.profiles):
                raise ValueError(self.t('Choose a saved transcription account.'))
            if not 0 <= mode < len(_MODES):
                raise ValueError(self.t('Choose a network mode.'))
            if not self.source:
                raise ValueError(self.t('Choose a local recording first.'))
            profile, policy = self.preferences.task(CAPABILITY, project=self.project,
                override=self.profiles[index], mode=_MODES[mode])
            require_profile(profile)
            arguments = dict(profile=profile, language=self.fields['language'].GetValue().strip(),
                title=self.fields['title'].GetValue(), mode=policy.mode,
                estimate_micros=amount_micros(self.fields['estimate'].GetValue()),
                budget_micros=amount_micros(self.fields['budget'].GetValue()),
                currency=self.fields['currency'].GetValue().strip())
            source = self.source
        except Exception as error:
            self.report(self.t(str(error)))
            return
        def done(review):
            self.review, self.policy, self.profile = review, policy, profile
            self.review_output.ChangeValue(review_text(review, self.t))
            self.controls()
            self.report(self.t('Prepared. Review the recording and cost. Nothing has been sent.'))
            self.review_output.SetFocus()
        self.session.submit(self.t('Preparing the selected recording'),
            lambda: self.service.prepare(source, **arguments, cancelled=self.session.stopped), done, kind='prepare')

    def send(self, event=None):
        if self.session.busy or self.review is None or self.result is not None or self.policy is None:
            return
        review, profile, policy = self.review, self.profile, self.policy
        try:
            self.session.guard()
            dialog = self.wx.MessageDialog(self.dialog, review_text(review, self.t),
                self.t('Send this recording to ElevenLabs?'),
                self.wx.YES_NO | self.wx.NO_DEFAULT | self.wx.ICON_QUESTION)
            try:
                confirmed = dialog.ShowModal() == self.wx.ID_YES
            finally:
                dialog.Destroy()
            self.session.guard()
            if not confirmed:
                self.report(self.t('Send cancelled. The prepared recording remains available.'))
                return
            approval = review.approval(confirmed=True)
        except Exception as error:
            self.report(str(error))
            if not self.session.current():
                self.session.request_close()
            return
        def operation():
            self.session.guard()
            if self.recorded_job != review.job_id:
                self.preferences.record_job_review(policy, profile, CAPABILITY, approval, operation=review.job_id)
                self.recorded_job = review.job_id
            return self.service.run(review, approval=approval, task_policy=policy,
                preference_store=self.preferences, cancelled=self.session.stopped)
        def done(result):
            self.result = result
            self.transcript.ChangeValue(result['transcript']['text'])
            self.controls()
            self.report(self.t('Completed. The exact response, transcript and provenance are retained. The final bill is unknown.'))
            self.transcript.SetFocus()
        self.session.submit(self.t('Sending the explicitly approved recording'), operation, done, kind='run')

    def refresh(self, event=None):
        def done(rows):
            self.rows = rows
            self.saved.SetItems([f"{row['title']} — {row['state']} — {row['id'][:8]}" for row in rows])
            if rows:
                self.saved.SetSelection(0)
            self.controls()
            self.report(self.t('Saved jobs updated. Reopening never sends a recording.'))
        self.session.submit(self.t('Reading saved remote jobs'),
            lambda: self.service.jobs(cancelled=self.session.stopped), done, kind='list')

    def load(self, event=None):
        if self.session.busy or not 0 <= self.saved.GetSelection() < len(self.rows):
            return
        row = self.rows[self.saved.GetSelection()]
        def operation():
            review = self.service.review(row['id'], cancelled=self.session.stopped)
            result = None
            if (self.root / 'remote-transcription-jobs' / row['id'] / 'result').exists():
                result = self.service.completed(row['id'], cancelled=self.session.stopped)
            return review, result
        def done(value):
            self.review, self.result = value
            self.policy = self.profile = self.recorded_job = None
            self.review_output.ChangeValue(review_text(self.review, self.t))
            self.transcript.ChangeValue(self.result['transcript']['text'] if self.result else '')
            recorded = (self.root / 'api-task-reviews' / (self.review.job_id + '.json')).exists()
            warning = None
            if not row['historical'] and row['state'] == 'prepared' and self.result is None and not recorded:
                selected = next((p for p in self.profiles if p.fingerprint == self.review.profile_fingerprint), None)
                if selected is not None:
                    try:
                        self.profile, self.policy = self.preferences.task(CAPABILITY, project=self.project,
                            override=selected, mode=self.review.mode)
                    except Exception as error:
                        warning = str(error)
            self.controls()
            message = ('Retained result verified. Export is local and makes no provider call.' if self.result else
                'This job already has a send review. Check its operation report and prepare a new job before another send.' if recorded else
                'Saved review opened. A fresh explicit confirmation is required to send.' if self.policy else
                'This historical or unavailable account is for review and export only. Prepare a new job to send.')
            self.report(warning or self.t(message))
            (self.transcript if self.result else self.review_output).SetFocus()
        self.session.submit(self.t('Verifying the retained recording and result'), operation, done, kind='review')

    def export(self, event=None):
        if self.session.busy or self.result is None:
            return
        picker = self.wx.DirDialog(self.dialog, self.t('Choose a parent folder for a new transcript export'),
            style=self.wx.DD_DEFAULT_STYLE | self.wx.DD_DIR_MUST_EXIST)
        destination = None
        try:
            if picker.ShowModal() == self.wx.ID_OK:
                destination = Path(picker.GetPath()) / ('remote-transcript-' + self.review.job_id)
        finally:
            picker.Destroy()
        if destination is not None:
            identity = self.review.job_id
            self.session.submit(self.t('Exporting the verified transcript'),
                lambda: self.service.export(identity, destination, cancelled=self.session.stopped),
                lambda result: self.report(self.t('Verified result exported to {path}.', path=result['destination'])), kind='export')

    def close(self, event=None):
        finished = self.session.request_close()
        if not finished and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _finish_close(self):
        if self.dialog and self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self, *, on_ready=None):
        self.report(self.t('Prepare retains one selected recording up to 24 MiB. Send requires a separate data and cost confirmation.')
            + '\n' + self.t('No recording is sent in LOCAL ONLY. HYBRID uses only this selected account, without automatic fallback.'))
        self.wx.CallAfter(self.refresh)
        if on_ready is not None:
            self.wx.CallAfter(on_ready, self)
        try:
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            if self.dialog:
                self.dialog.Destroy()


def show_remote_transcription(frame, *, profile=None, task_policy=None, preference_store=None,
                              project='library', service=None, on_ready=None):
    return RemoteTranscriptionDialog(frame, profile=profile, task_policy=task_policy,
        preference_store=preference_store, project=project, service=service).show(on_ready=on_ready)
