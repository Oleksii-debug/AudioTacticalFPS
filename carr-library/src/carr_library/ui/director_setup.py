"""Accessible local Qwen setup using the existing supervised dialog session."""
from pathlib import Path
from uuid import uuid4

from ..assistant.director_setup import DEFAULT_PORT, plan
from ..assistant.director_assets import MODEL_REVISION
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession

UK = {
    'Local director': 'Локальний аудіорежисер',
    'Local director setup and server controls': 'Налаштування та керування локальним аудіорежисером',
    'Saved local &runtime': 'Збережене локальне &середовище',
    'Loopback &port for a new runtime': 'Локальний &порт нового середовища',
    'Local director status': 'Стан локального аудіорежисера',
    '&Download reviewed model...': '&Завантажити перевірену модель…',
    '&Use installed runtime...': '&Вибрати встановлене середовище…',
    '&Start': 'З&апустити', 'S&top server': 'З&упинити сервер',
    '&Check health': 'П&еревірити стан', 'C&lose': 'За&крити',
    'Tasks and res&ources...': 'Завдання та &ресурси…',
    'Choose the parent folder for a NEW local model directory': 'Виберіть батьківську теку для НОВОЇ локальної моделі',
    'Choose a reviewed local director manifest': 'Виберіть маніфест перевіреного локального аудіорежисера',
    'Model manifest (*.json)|*.json': 'Маніфест моделі (*.json)|*.json',
    'Approve local model setup': 'Підтвердьте налаштування локальної моделі',
    'Choose an enabled saved local runtime.': 'Виберіть увімкнене збережене локальне середовище.',
    'No local director is running.': 'Локальний аудіорежисер не запущений.',
    'The local director is running.': 'Локальний аудіорежисер працює.',
    'The local director is stopped. Saved jobs and accepted results are retained.':
        'Локальний аудіорежисер зупинено. Збережені завдання та прийняті результати залишилися.',
    'Download and verification completed. Choose Start to use this local runtime.':
        'Завантаження й перевірку завершено. Виберіть запуск, щоб використовувати це локальне середовище.',
    'Runtime registered. Choose Start to use it.': 'Середовище зареєстровано. Виберіть запуск.',
    'Downloading and verifying the local director': 'Завантаження та перевірка локального аудіорежисера',
    'Reviewing the installed local director': 'Перевірка встановленого локального аудіорежисера',
    'Starting the local director': 'Запуск локального аудіорежисера',
    'Stopping the local director': 'Зупинка локального аудіорежисера',
    'Checking the local director': 'Перевірка стану локального аудіорежисера',
    'Finish or stop the current operation before starting another.': 'Завершіть або зупиніть поточну операцію перед наступною.',
    'Stopping; waiting for the current worker and file checks to finish.': 'Зупинка: очікуємо завершення поточної роботи та перевірки файлів.',
    'The local operation did not start.': 'Локальна операція не почалася.',
    'Stopped. Prepared inputs and completed files remain available for review.': 'Зупинено. Підготовлені дані й завершені файли збережено.',
    'Plan library and Audio Studio tasks locally with Qwen. Setup downloads about 4.7 GB after your approval. '
    'The model needs an explicit 8 GiB memory allowance in Tasks and resources. The assistant stops this model before running a reviewed plan to release resources. '
    'After starting, return to Local assistant and choose Propose with local model. '
    'Review each proposed action before execution. The model stops when the assistant window closes.':
        'Плануйте бібліотечні й аудіозавдання локально за допомогою Qwen. Після вашої згоди буде завантажено близько 4,7 ГБ. '
        'У вікні «Завдання та ресурси» явно дозвольте моделі 8 ГіБ пам’яті. Перед виконанням переглянутого плану помічник зупинить цю модель, щоб звільнити ресурси. '
        'Після запуску поверніться до локального помічника й виберіть пропозицію локальної моделі. '
        'Переглядайте кожну запропоновану дію перед виконанням. Закриття вікна помічника зупиняє модель.',
    'Download {size} MiB from Hugging Face and GitHub into:\n{path}\n\n'
    'Model: Qwen/Qwen2.5-7B-Instruct-GGUF\nRevision: {revision}\n'
    'Qwen model: Apache-2.0; llama.cpp runtime: MIT. '
    'Exact files and their notices stay on this computer. No document or selected text is sent. '
    'The resulting local runtime executes these reviewed components when you choose Start. '
    'Generated plans are proposals and require review before execution.\n\nApprove these downloads, local use and license terms?':
        'Завантажити {size} МіБ із Hugging Face та GitHub до:\n{path}\n\n'
        'Модель: Qwen/Qwen2.5-7B-Instruct-GGUF\nРевізія: {revision}\n'
        'Модель Qwen: Apache-2.0; середовище llama.cpp: MIT. '
        'Точні файли й повідомлення ліцензій залишаються на цьому комп’ютері. Документи та вибраний текст не надсилаються. '
        'Локальне середовище виконуватиме ці перевірені компоненти після натискання «Запустити». '
        'Згенеровані плани є пропозиціями й потребують перегляду перед виконанням.\n\nПогоджуєтеся на завантаження, локальне використання та умови ліцензій?',
    "This reviewed local director runtime requires Windows x64.": "Це перевірене середовище локального аудіорежисера потребує Windows x64.",
    "The managed native director requires Windows.": "Керований локальний аудіорежисер працює у Windows.",
    "Choose a local director port from 1024 to 65535.": "Виберіть локальний порт від 1024 до 65535.",
    "The selected library directory changed.": "Каталог вибраної бібліотеки змінився. Відкрийте помічника знову.",
    "The local director belongs to the selected library.": "Локальний аудіорежисер має належати вибраній бібліотеці.",
    "The director resource coordinator belongs to another library.": "Керування ресурсами належить іншій бібліотеці. Відкрийте помічника знову.",
    "Wait for the owned local director to finish stopping before restarting.": "Дочекайтеся повної зупинки локального аудіорежисера, перш ніж запускати його знову.",
    "Stop the active local director before choosing another runtime.": "Зупиніть поточного локального аудіорежисера, перш ніж вибирати інше середовище.",
    "The local director needs an explicit 8 GiB memory allowance in Operations resource settings.": "У вікні «Завдання та ресурси» явно дозвольте локальному аудіорежисеру 8 ГіБ пам’яті.",
    "Local director startup was cancelled.": "Запуск локального аудіорежисера скасовано.",
    "Local director setup was cancelled.": "Встановлення локального аудіорежисера скасовано.",
    "The reviewed local director could not start. Check the selected port, CPU and runtime files.": "Не вдалося запустити локального аудіорежисера. Перевірте вибраний порт, процесор і файли середовища.",
    "The local director did not become ready within its startup allowance.": "Локальний аудіорежисер не встиг запуститися за відведений час.",
    "The managed local director is stopped.": "Локального аудіорежисера зупинено.",
    "The selected local port does not belong to the owned director process.": "Вибраний локальний порт не належить запущеному програмою аудіорежисеру.",
    "The owned local director is not ready.": "Локальний аудіорежисер ще не готовий.",
    "The owned local director model or process identity changed.": "Модель або процес локального аудіорежисера змінилися. Зупиніть і запустіть його знову.",
    "Choose a new model folder outside the library and application.": "Виберіть нову теку для моделі поза каталогами бібліотеки й програми.",
    "Choose a new model folder; existing files are never replaced.": "Виберіть нову теку для моделі. Наявні файли не перезаписуються.",
    "Review and approve the local director download and license terms first.": "Спочатку перегляньте й підтвердьте завантаження локального аудіорежисера та умови ліцензій.",
    "The local director download plan changed; review it again.": "План завантаження змінився. Перегляньте його знову.",
    "The local director download exceeded its time budget.": "Завантаження локального аудіорежисера перевищило відведений час.",
    "Local director setup stopped to preserve free disk space.": "Встановлення локального аудіорежисера зупинено, щоб зберегти вільне місце на диску.",
    "A local director download failed its exact size or SHA-256 check.": "Завантажений файл не пройшов перевірку розміру або контрольної суми SHA-256.",
    "The managed director connection changed. Review it in AI/API connections.": "Параметри з’єднання локального аудіорежисера змінилися. Перевірте їх у налаштуваннях з’єднань ШІ та API.",
    "The managed director connection is missing. Register the reviewed runtime again.": "З’єднання локального аудіорежисера відсутнє. Повторно зареєструйте перевірене середовище.",
}


class DirectorSetupDialog:
    def __init__(self, frame, parent, manager):
        import wx
        self.wx, self.frame, self.manager = wx, frame, manager
        self.t = dialog_translator(frame, UK)
        self.profiles, self.selected_profile = (), None
        self.dialog = wx.Dialog(parent, title=self.t('Local director'), size=(780, 660),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        try:
            self.dialog.SetName(self.t('Local director setup and server controls'))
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
            'Plan library and Audio Studio tasks locally with Qwen. Setup downloads about 4.7 GB after your approval. '
            'The model needs an explicit 8 GiB memory allowance in Tasks and resources. The assistant stops this model before running a reviewed plan to release resources. '
            'After starting, return to Local assistant and choose Propose with local model. '
            'Review each proposed action before execution. The model stops when the assistant window closes.'))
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
        layout.Add(wx.StaticText(window, label=tr('Local director status')), 0, wx.ALL, 5)
        self.status = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetName(tr('Local director status'))
        layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 5)
        self.buttons = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label in (('download', '&Download reviewed model...'), ('register', '&Use installed runtime...'),
                            ('start', '&Start'), ('stop', 'S&top server'), ('health', '&Check health'),
                            ('resources', 'Tasks and res&ources...'), ('close', 'C&lose')):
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
        self.buttons['resources'].Enable(idle)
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
        self.report('The local director is running.' if self.manager.running else 'No local director is running.')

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
                destination = Path(chooser.GetPath()) / ('qwen-' + MODEL_REVISION[:12] + '-' + uuid4().hex[:8])
            finally:
                chooser.Destroy()
            decision = wx.MessageBox(tr(
                'Download {size} MiB from Hugging Face and GitHub into:\n{path}\n\n'
                'Model: Qwen/Qwen2.5-7B-Instruct-GGUF\nRevision: {revision}\n'
                'Qwen model: Apache-2.0; llama.cpp runtime: MIT. '
                'Exact files and their notices stay on this computer. No document or selected text is sent. '
                'The resulting local runtime executes these reviewed components when you choose Start. '
                'Generated plans are proposals and require review before execution.\n\nApprove these downloads, local use and license terms?',
                size=round(selected_plan['download_bytes'] / 1024 ** 2), path=destination, revision=MODEL_REVISION),
                tr('Approve local model setup'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self.dialog)
            if decision != wx.YES or not self._idle() or selected_plan != plan(self.port.GetValue()):
                return
            self.session.submit(tr('Downloading and verifying the local director'),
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
        chooser = wx.FileDialog(self.dialog, tr('Choose a reviewed local director manifest'),
            wildcard=tr('Model manifest (*.json)|*.json'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if chooser.ShowModal() != wx.ID_OK or not self._idle():
                return
            path = chooser.GetPath()
        finally:
            chooser.Destroy()
        self.session.submit(tr('Reviewing the installed local director'),
            lambda: self.manager.register(path, cancelled=self.session.stopped), self._registered, kind='register')

    def start(self, event=None):
        try:
            profile = self._chosen()
            def complete(result):
                self.selected_profile = profile.id
                self.report(self.t('The local director is running.') + '\n' + result['endpoint'])
                self.controls()
            self.session.submit(self.t('Starting the local director'),
                lambda: self.manager.start(profile.id, cancelled=self.session.stopped), complete, kind='start')
        except Exception as exc:
            self.report(str(exc))

    def stop(self, event=None):
        if self._idle():
            self.session.submit(self.t('Stopping the local director'), self.manager.stop,
                lambda _: (self.report('The local director is stopped. Saved jobs and accepted results are retained.'),
                           self.controls()), kind='stop')

    def health(self, event=None):
        if self._idle():
            self.session.submit(self.t('Checking the local director'), self.manager.health,
                lambda result: self.report(self.t('The local director is running.') + '\n' + result['endpoint']), kind='health')

    def resources(self, event=None):
        if not self._idle():
            return
        from .operations_dialog import show_operations
        show_operations(self.frame)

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
            return None if self.selected_profile is None else 'qwen-' + self.selected_profile
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_director_setup(frame, parent, manager):
    return DirectorSetupDialog(frame, parent, manager).show()
