"""Native owner-local translator setup using the existing supervised session."""
from pathlib import Path
from uuid import uuid4

from ..assistant.translation_setup import DEFAULT_PORT, MODEL_REVISION, plan
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession

UK = {
    'Local translator': 'Локальний перекладач',
    'Local translation setup and server controls': 'Налаштування та керування локальним перекладачем',
    'Saved local &runtime': 'Збережене локальне &середовище',
    'Loopback &port for a new runtime': 'Локальний &порт нового середовища',
    'Local translator status': 'Стан локального перекладача',
    '&Download reviewed model...': '&Завантажити перевірену модель…',
    '&Use installed runtime...': '&Вибрати встановлене середовище…',
    '&Start': 'З&апустити', 'S&top server': 'З&упинити сервер',
    '&Check health': 'П&еревірити стан', 'C&lose': 'За&крити',
    'Choose the parent folder for a NEW local model directory': 'Виберіть батьківську теку для НОВОЇ локальної моделі',
    'Choose a reviewed local translator manifest': 'Виберіть маніфест перевіреного локального перекладача',
    'Model manifest (*.json)|*.json': 'Маніфест моделі (*.json)|*.json',
    'Approve local model setup': 'Підтвердьте налаштування локальної моделі',
    'Choose an enabled saved local runtime.': 'Виберіть увімкнене збережене локальне середовище.',
    'No local translator is running.': 'Локальний перекладач не запущений.',
    'The local translator is running.': 'Локальний перекладач працює.',
    'The local translator is stopped. Saved jobs and accepted results are retained.':
        'Локальний перекладач зупинено. Збережені завдання та прийняті результати залишилися.',
    'Download and verification completed. Choose Start to use this local runtime.':
        'Завантаження й перевірку завершено. Виберіть запуск, щоб використовувати це локальне середовище.',
    'Runtime registered. Choose Start to use it.': 'Середовище зареєстровано. Виберіть запуск.',
    'Downloading and verifying the local translator': 'Завантаження та перевірка локального перекладача',
    'Reviewing the installed local translator': 'Перевірка встановленого локального перекладача',
    'Starting the local translator': 'Запуск локального перекладача',
    'Stopping the local translator': 'Зупинка локального перекладача',
    'Checking the local translator': 'Перевірка стану локального перекладача',
    'Finish or stop the current operation before starting another.': 'Завершіть або зупиніть поточну операцію перед наступною.',
    'Stopping; waiting for the current worker and file checks to finish.': 'Зупинка: очікуємо завершення поточної роботи та перевірки файлів.',
    'The local operation did not start.': 'Локальна операція не почалася.',
    'Stopped. Prepared inputs and completed files remain available for review.': 'Зупинено. Підготовлені дані й завершені файли збережено.',
    'English ↔ Ukrainian, on this computer. Setup downloads about 3 GB after your approval. '
    'The model needs a declared 6 GiB memory allowance while running. Stop it when finished to release resources. '
    'After starting, return to Translation, fetch languages and choose an explicit English/Ukrainian pair. '
    'Results contain known language errors and need review.':
        'Англійська ↔ українська на цьому комп’ютері. Після вашої згоди налаштування завантажить близько 3 ГБ. '
        'Під час роботи модель резервує заявлений обсяг пам’яті 6 ГіБ. Зупиніть її після завершення, щоб звільнити ресурси. '
        'Після запуску поверніться до перекладу, отримайте список мов і виберіть англійську та українську явно. '
        'Результати містять відомі мовні помилки й потребують перевірки.',
    'Download {size} MiB from Hugging Face and PyPI into:\n{path}\n\n'
    'Model: Nextcloud-AI/madlad400-3b-mt-ct2-int8\nRevision: {revision}\n'
    'Model and SentencePiece: Apache-2.0; CTranslate2 and PyYAML: MIT; NumPy: BSD and included component notices. '
    'Exact files and their notices stay on this computer. No document or selected text is sent. '
    'The resulting local runtime executes these reviewed components when you choose Start. '
    'Its translation quality has material known errors.\n\nApprove these downloads, local use and license terms?':
        'Завантажити {size} МіБ із Hugging Face та PyPI до:\n{path}\n\n'
        'Модель: Nextcloud-AI/madlad400-3b-mt-ct2-int8\nРевізія: {revision}\n'
        'Модель і SentencePiece: Apache-2.0; CTranslate2 та PyYAML: MIT; NumPy: BSD і додані повідомлення компонентів. '
        'Точні файли й повідомлення ліцензій залишаються на цьому комп’ютері. Документи та вибраний текст не надсилаються. '
        'Локальне середовище виконуватиме ці перевірені компоненти після натискання «Запустити». '
        'Якість перекладу має відомі суттєві помилки.\n\nПогоджуєтеся на завантаження, локальне використання та умови ліцензій?',
}


class TranslationSetupDialog:
    def __init__(self, frame, parent, manager):
        import wx
        self.wx, self.frame, self.manager = wx, frame, manager
        self.t = dialog_translator(frame, UK)
        self.profiles, self.selected_profile = (), None
        self.dialog = wx.Dialog(parent, title=self.t('Local translator'), size=(780, 660),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        try:
            self.dialog.SetName(self.t('Local translation setup and server controls'))
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=self.controls,
                report=self.report, close=self._closed, request_stop=self._request_stop)
            self._bind()
            self.refresh()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx, window, tr = self.wx, self.dialog, self.t
        layout = wx.BoxSizer(wx.VERTICAL)
        description = wx.StaticText(window, label=tr(
            'English ↔ Ukrainian, on this computer. Setup downloads about 3 GB after your approval. '
            'The model needs a declared 6 GiB memory allowance while running. Stop it when finished to release resources. '
            'After starting, return to Translation, fetch languages and choose an explicit English/Ukrainian pair. '
            'Results contain known language errors and need review.'))
        description.Wrap(730)
        layout.Add(description, 0, wx.EXPAND | wx.ALL, 8)
        for label, attribute, factory, options in (
                ('Saved local &runtime', 'runtime', wx.Choice, {'choices': []}),
                ('Loopback &port for a new runtime', 'port', wx.SpinCtrl,
                 {'min': 1024, 'max': 65535, 'initial': DEFAULT_PORT})):
            layout.Add(wx.StaticText(window, label=tr(label)), 0, wx.ALL, 5)
            # wx4.2 MSAA obtains the label from this preceding native sibling.
            control = factory(window, **options)
            control.SetName(accessible_caption(tr(label)))
            setattr(self, attribute, control)
            layout.Add(control, 0, wx.EXPAND | wx.ALL, 5)
        layout.Add(wx.StaticText(window, label=tr('Local translator status')), 0, wx.ALL, 5)
        self.status = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetName(tr('Local translator status'))
        layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 5)
        self.buttons = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label in (('download', '&Download reviewed model...'), ('register', '&Use installed runtime...'),
                            ('start', '&Start'), ('stop', 'S&top server'), ('health', '&Check health'), ('close', 'C&lose')):
            button = wx.Button(window, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=tr(label))
            button.SetName(accessible_caption(tr(label)))
            row.Add(button, 0, wx.ALL, 5)
            self.buttons[name] = button
        layout.Add(row, 0, wx.EXPAND)
        window.SetSizer(layout)
        window.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        for name in self.buttons:
            self.buttons[name].Bind(self.wx.EVT_BUTTON, getattr(self, name))
        self.runtime.Bind(self.wx.EVT_CHOICE, lambda event: self.controls())
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)

    def _idle(self):
        return self.session.current() and not self.session.busy and not self.session.close_requested

    def report(self, value):
        if self.session.current():
            self.status.ChangeValue(self.t(str(value)))
            self.status.SetInsertionPoint(0)

    def controls(self):
        if self.session.closed:
            return
        idle = self._idle()
        self.runtime.Enable(idle)
        self.port.Enable(idle and not self.manager.running)
        for name in ('download', 'register'):
            self.buttons[name].Enable(idle and not self.manager.running)
        self.buttons['start'].Enable(idle and 0 <= self.runtime.GetSelection() < len(self.profiles))
        for name in ('stop', 'health'):
            self.buttons[name].Enable(idle and self.manager.running)

    def refresh(self, profile=None):
        self.profiles = self.manager.profiles()
        self.runtime.SetItems([row.name for row in self.profiles])
        index = next((i for i, row in enumerate(self.profiles) if profile is not None and row.id == profile.id), 0)
        if self.profiles:
            self.runtime.SetSelection(index)
        self.controls()
        self.report('The local translator is running.' if self.manager.running else 'No local translator is running.')

    def _chosen(self):
        self.session.guard()
        index = self.runtime.GetSelection()
        if not self._idle() or not 0 <= index < len(self.profiles) or not self.profiles[index].enabled:
            raise ValueError(self.t('Choose an enabled saved local runtime.'))
        return self.profiles[index]

    def download(self, event=None):
        if not self._idle():
            return
        wx, tr = self.wx, self.t
        try:
            selected_plan = plan(self.port.GetValue())
            chooser = wx.DirDialog(self.dialog, tr('Choose the parent folder for a NEW local model directory'))
            try:
                if chooser.ShowModal() != wx.ID_OK or not self._idle():
                    return
                destination = Path(chooser.GetPath()) / ('madlad-' + MODEL_REVISION[:12] + '-' + uuid4().hex[:8])
            finally:
                chooser.Destroy()
            decision = wx.MessageBox(tr(
                'Download {size} MiB from Hugging Face and PyPI into:\n{path}\n\n'
                'Model: Nextcloud-AI/madlad400-3b-mt-ct2-int8\nRevision: {revision}\n'
                'Model and SentencePiece: Apache-2.0; CTranslate2 and PyYAML: MIT; NumPy: BSD and included component notices. '
                'Exact files and their notices stay on this computer. No document or selected text is sent. '
                'The resulting local runtime executes these reviewed components when you choose Start. '
                'Its translation quality has material known errors.\n\nApprove these downloads, local use and license terms?',
                size=round(selected_plan['download_bytes'] / 1024 ** 2), path=destination, revision=MODEL_REVISION),
                tr('Approve local model setup'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self.dialog)
            if decision != wx.YES or not self._idle() or selected_plan != plan(self.port.GetValue()):
                return
            self.session.submit(tr('Downloading and verifying the local translator'),
                lambda: self.manager.setup(destination, selected_plan, approved=True,
                    cancelled=self.session.stopped, progress=self._progress),
                lambda profile: self._registered(profile, downloaded=True), kind='download')
        except Exception as exc:
            self.report(str(exc))

    def _progress(self, name, count, total):
        from ..progress import report_progress
        report_progress(phase=f'{name}: {count // 1024 ** 2} / {total // 1024 ** 2} MiB')

    def _registered(self, profile, *, downloaded=False):
        self.selected_profile = profile.id
        self.refresh(profile)
        self.report('Download and verification completed. Choose Start to use this local runtime.'
                    if downloaded else 'Runtime registered. Choose Start to use it.')

    def register(self, event=None):
        if not self._idle():
            return
        wx, tr = self.wx, self.t
        chooser = wx.FileDialog(self.dialog, tr('Choose a reviewed local translator manifest'),
            wildcard=tr('Model manifest (*.json)|*.json'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if chooser.ShowModal() != wx.ID_OK or not self._idle():
                return
            path = chooser.GetPath()
        finally:
            chooser.Destroy()
        self.session.submit(tr('Reviewing the installed local translator'),
            lambda: self.manager.register(path, cancelled=self.session.stopped), self._registered, kind='register')

    def start(self, event=None):
        try:
            profile = self._chosen()
            def complete(result):
                self.selected_profile = profile.id
                self.report(self.t('The local translator is running.') + '\n' + result['endpoint'])
                self.controls()
            self.session.submit(self.t('Starting the local translator'),
                lambda: self.manager.start(profile.id, cancelled=self.session.stopped), complete, kind='start')
        except Exception as exc:
            self.report(str(exc))

    def stop(self, event=None):
        if self._idle():
            self.session.submit(self.t('Stopping the local translator'), self.manager.stop,
                lambda _: (self.report('The local translator is stopped. Saved jobs and accepted results are retained.'),
                           self.controls()), kind='stop')

    def health(self, event=None):
        if self._idle():
            self.session.submit(self.t('Checking the local translator'), self.manager.health,
                lambda result: self.report(self.t('The local translator is running.') + '\n' + result['endpoint']), kind='health')

    def _request_stop(self):
        if self.session.kind == 'start':
            self.manager.close()

    def close(self, event=None):
        if not self.session.request_close() and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _closed(self):
        self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self):
        try:
            self.dialog.ShowModal()
            return None if self.selected_profile is None else 'madlad-' + self.selected_profile
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_translation_setup(frame, parent, manager):
    return TranslationSetupDialog(frame, parent, manager).show()
