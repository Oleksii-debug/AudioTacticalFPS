"""Explicit fixed Hy3 preparation through the desktop's supervised local job.

The setup backend owns downloads, resource admission and both registrations.
This dialog owns only the user's folder/name/consent and the captured library.
"""
from pathlib import Path
import re

from ..audio.jobs import checked_directory
from ..audio.model_manifest import local_path
from ..audio.paths import filename_component
from ..runtime_settings import EngineProfileStore, _label
from .research_actions import localize_dialog_buttons
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession, _error_text

MIN_MEMORY_BYTES = 9 * 1024**3
CPU_SLOTS = 2
QUALITY = 'MACHINE_DRAFT_REQUIRES_REVIEW'
_PLAN_FIELDS = frozenset(('model', 'runtime', 'license', 'download_bytes',
                         'min_memory_bytes', 'cpu_slots', 'notice_directory', 'default_output'))
_RESULT_FIELDS = frozenset(('runtime_profile_id', 'provider_profile_id', 'manifest_path',
                           'manifest_sha256', 'name', 'quality'))

_UK = {
    'Set up Hy3 translation': 'Налаштування перекладу Hy3',
    'Hy3 local translation preparation': 'Підготовка локального перекладача Hy3',
    'Model: {model}\nRuntime: {runtime}\nDownload: {download} bytes\nLicences: {license}\nRequired configured memory pool: {memory} GiB; CPU slots: {cpu}.':
        'Модель: {model}\nРушій: {runtime}\nЗавантаження: {download} байтів\nЛіцензії: {license}\nПотрібний налаштований пул пам’яті: {memory} ГіБ; слотів процесора: {cpu}.',
    'Resource limits must be configured explicitly in Tasks and resources. The memory pool setting does not measure free RAM.':
        'Ліміти ресурсів потрібно явно налаштувати в розділі «Завдання й ресурси». Налаштування пулу пам’яті не вимірює вільну оперативну пам’ять.',
    'Hy3 produces English/Ukrainian machine drafts. Review each result for omissions and changes in meaning.':
        'Hy3 створює машинні чернетки англійською й українською. Перевіряйте кожний результат на пропуски та зміни змісту.',
    'Preparation downloads and checks the fixed files, then registers this translator.':
        'Підготовка завантажує й перевіряє визначені файли, після чого реєструє цей перекладач.',
    'Fixed model, runtime, licences and resource requirements':
        'Визначена модель, рушій, ліцензії та вимоги до ресурсів',
    'Parent folder': 'Батьківська папка',
    'New folder name': 'Назва нової папки',
    'Translation profile name': 'Назва профілю перекладача',
    'Hy3 machine drafts': 'Машинні чернетки Hy3',
    'I have read and accept the licences, and understand that machine drafts need review.':
        'Я прочитав і приймаю умови ліцензій та розумію, що машинні чернетки потребують перевірки.',
    'Choose &parent folder...': 'Вибрати батьківську папку... (&P)',
    'Open &licence notices...': 'Відкрити ліцензії й повідомлення... (&L)',
    'Tasks and &resources...': 'Завдання й ресурси... (&R)',
    '&Prepare and register': 'Підготувати й зареєструвати (&S)',
    'S&top preparation': 'Зупинити підготовку (&T)',
    '&Close': 'Закрити (&C)',
    'Hy3 setup progress and result': 'Перебіг і результат налаштування Hy3',
    'Review the notices, choose a new local folder and confirm before preparation.':
        'Перегляньте ліцензії й повідомлення, виберіть нову локальну папку та підтвердьте підготовку.',
    'Choose a parent folder for Hy3': 'Виберіть батьківську папку для Hy3',
    'The selected library changed. Open Hy3 setup again.':
        'Вибрана бібліотека змінилася. Відкрийте налаштування Hy3 ще раз.',
    'Choose a new Hy3 folder separate from the library.':
        'Виберіть нову папку Hy3 окремо від бібліотеки.',
    'The selected parent folder changed. Choose it again.':
        'Вибрана батьківська папка змінилася. Виберіть її повторно.',
    'The selected Hy3 folder already exists. Choose a new folder name.':
        'Вибрана папка Hy3 вже існує. Виберіть нову назву папки.',
    'Read and accept the licences and the machine-draft review requirement before preparation.':
        'Перед підготовкою прочитайте й прийміть ліцензії та вимогу перевіряти машинні чернетки.',
    'The Hy3 setup plan is invalid. Repair the installed setup files.':
        'План налаштування Hy3 недійсний. Відновіть встановлені файли налаштування.',
    'The licence-notice folder changed. Open Hy3 setup again.':
        'Папка ліцензій і повідомлень змінилася. Відкрийте налаштування Hy3 ще раз.',
    'The licence notices could not be opened.':
        'Не вдалося відкрити ліцензії й повідомлення.',
    'Preparing and registering Hy3 translation': 'Підготовка й реєстрація перекладача Hy3',
    'Hy3 setup progress is invalid.': 'Дані про перебіг налаштування Hy3 недійсні.',
    'The Hy3 preparation result does not match the requested registration.':
        'Результат підготовки Hy3 не відповідає запитаній реєстрації.',
    'Registered {name}.\nOpen Translation and explicitly choose this Hy3 connection. Use Review/edit reading copy to check and edit each result before use.\nFiles: {folder}':
        'Зареєстровано {name}.\nВідкрийте «Переклад» і явно виберіть це підключення Hy3. Скористайтеся переглядом і редагуванням копії, щоб перевірити й відредагувати кожний результат перед використанням.\nФайли: {folder}',
    'Register &prepared folder...': 'Зареєструвати підготовлену папку... (&G)',
    'Choose the prepared Hy3 folder': 'Виберіть підготовлену папку Hy3',
    'Choose a prepared Hy3 folder separate from the library.':
        'Виберіть підготовлену папку Hy3 окремо від бібліотеки.',
    'Checking and registering prepared Hy3 files': 'Перевірка й реєстрація підготовлених файлів Hy3',
    'The selected prepared folder changed. Select it again.':
        'Вибрана підготовлена папка змінилася. Виберіть її повторно.',
    'Already downloaded these files? Register prepared folder checks them and finishes registration without another download.':
        'Ці файли вже завантажено? Реєстрація підготовленої папки перевірить їх і завершить реєстрацію без повторного завантаження.',
    'Files remain in {folder}.\nChoose Register prepared folder to verify them and finish registration without another download.':
        'Файли залишилися в {folder}.\nВиберіть реєстрацію підготовленої папки, щоб перевірити їх і завершити реєстрацію без повторного завантаження.',
    'The local runtime profile was saved; the translation connection still needs verification.':
        'Локальний профіль рушія збережено; підключення перекладача ще потребує перевірки.',
    'Partial files remain in {folder}.\nPreparation did not publish the new folder. These partial files are not a registered translator.':
        'Часткові файли залишилися в {folder}.\nПідготовка не опублікувала нову папку. Ці часткові файли не є зареєстрованим перекладачем.',
    'Downloading and checking fixed Hy3 files': 'Завантаження й перевірка визначених файлів Hy3',
    'Checking prepared Hy3 files and registration': 'Перевірка підготовлених файлів Hy3 і реєстрації',
    'Open Tasks and resources and explicitly configure at least 9 GiB of memory and two CPU slots for Hy3, then try again. The setting does not measure free RAM.':
        'Відкрийте «Завдання й ресурси», явно налаштуйте для Hy3 щонайменше 9 ГіБ пам’яті та два слоти процесора й повторіть спробу. Це налаштування не вимірює вільну оперативну пам’ять.',
}


def _directory_identity(path):
    directory = checked_directory(path)
    info = directory.stat()
    return directory, (info.st_dev, info.st_ino)


def _plan(value):
    if type(value) is not dict or set(value) != _PLAN_FIELDS:
        raise ValueError('The Hy3 setup plan is invalid. Repair the installed setup files.')
    for key in ('model', 'runtime', 'license'):
        text = value[key]
        if type(text) is not str or not text.strip() or len(text) > 4096 or '\x00' in text:
            raise ValueError('The Hy3 setup plan is invalid. Repair the installed setup files.')
        text.encode('utf-8')
    if (any(type(value[key]) is not int or not 0 < value[key] < 2**63
            for key in ('download_bytes', 'min_memory_bytes', 'cpu_slots'))
            or value['min_memory_bytes'] < MIN_MEMORY_BYTES
            or value['cpu_slots'] != CPU_SLOTS):
        raise ValueError('The Hy3 setup plan is invalid. Repair the installed setup files.')
    for key in ('notice_directory', 'default_output'):
        if (type(value[key]) is not str or not Path(value[key]).is_absolute()
                or len(value[key]) > 4096):
            raise ValueError('The Hy3 setup plan is invalid. Repair the installed setup files.')
    notice, notice_identity = _directory_identity(value['notice_directory'])
    output = local_path(value['default_output'], must_exist=False)
    _directory_identity(output.parent)
    filename_component(output.name)
    return dict(value, notice_directory=notice, default_output=output), notice_identity


class HyMT3SetupDialog:
    def __init__(self, frame, *, parent=None, service=None):
        import wx
        if service is None:
            from ..assistant import translation_hymt3_setup as service
        self.wx, self.frame, self.service = wx, frame, service
        self._retained_error = None
        self.library = frame.library
        self.scope = EngineProfileStore(self.library.root)
        self.root = self.scope.library_root
        self._translate = dialog_translator(frame, _UK)
        self._guard()
        self.plan, self.notice_identity = _plan(service.plan(self.root))
        self._guard()
        self.dialog = wx.Dialog(parent or frame, title=self._text('Set up Hy3 translation'),
                                size=(850, 760), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        try:
            self.dialog.SetName(self._text('Hy3 local translation preparation'))
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report, close=self._finish_close)
            self._bind()
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _text(self, message, **values):
        return self._translate(message, **values)

    def _guard(self):
        try:
            if (getattr(self.frame, 'library', None) is not self.library
                    or Path(self.library.root).absolute() != self.root
                    or getattr(self.frame, '_closing', False)):
                raise ValueError('The selected library changed.')
            self.scope._root()
        except (TypeError, OSError, ValueError) as error:
            raise InterruptedError('The selected library changed. Open Hy3 setup again.') from error

    def _current(self):
        try:
            self._guard()
            return self.session.current() and not self.session.close_requested
        except (OSError, ValueError, InterruptedError):
            return False

    def _idle(self):
        return self._current() and not self.session.busy

    def _build(self):
        wx, window = self.wx, self.dialog
        layout = wx.BoxSizer(wx.VERTICAL)
        facts = self._text(
            'Model: {model}\nRuntime: {runtime}\nDownload: {download} bytes\nLicences: {license}\nRequired configured memory pool: {memory} GiB; CPU slots: {cpu}.',
            model=self.plan['model'], runtime=self.plan['runtime'], download=self.plan['download_bytes'],
            license=self.plan['license'], memory=f"{self.plan['min_memory_bytes'] / 1024**3:g}",
            cpu=self.plan['cpu_slots'])
        facts += '\n\n' + self._text('Resource limits must be configured explicitly in Tasks and resources. The memory pool setting does not measure free RAM.')
        facts += '\n\n' + self._text('Hy3 produces English/Ukrainian machine drafts. Review each result for omissions and changes in meaning.')
        facts += '\n\n' + self._text('Preparation downloads and checks the fixed files, then registers this translator.')
        facts += '\n\n' + self._text('Already downloaded these files? Register prepared folder checks them and finishes registration without another download.')
        details = wx.TextCtrl(window, value=facts, style=wx.TE_MULTILINE | wx.TE_READONLY)
        details.SetName(self._text('Fixed model, runtime, licences and resource requirements'))
        layout.Add(details, 1, wx.EXPAND | wx.ALL, 6)
        self.details = details

        def field(label, value, *, readonly=False):
            caption = self._text(label)
            layout.Add(wx.StaticText(window, label=caption), 0, wx.ALL, 4)
            control = wx.TextCtrl(window, value=value, style=wx.TE_READONLY if readonly else 0)
            control.SetName(caption)
            layout.Add(control, 0, wx.EXPAND | wx.ALL, 4)
            return control

        self.parent = field('Parent folder', str(self.plan['default_output'].parent), readonly=True)
        self.folder = field('New folder name', self.plan['default_output'].name)
        self.folder.SetMaxLength(128)
        self.name = field('Translation profile name', self._text('Hy3 machine drafts'))
        self.name.SetMaxLength(128)
        caption = self._text('I have read and accept the licences, and understand that machine drafts need review.')
        self.consent = wx.CheckBox(window, label=caption)
        self.consent.SetName(caption)
        self.consent.SetValue(False)
        layout.Add(self.consent, 0, wx.EXPAND | wx.ALL, 6)
        self.buttons = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for key, label in (
                ('folder', 'Choose &parent folder...'), ('notices', 'Open &licence notices...'),
                ('resources', 'Tasks and &resources...'), ('prepare', '&Prepare and register'),
                ('recover', 'Register &prepared folder...'),
                ('stop', 'S&top preparation'), ('close', '&Close')):
            caption = self._text(label)
            button = wx.Button(window, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=caption)
            button.SetName(accessible_caption(caption))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 4)
        self.status = wx.TextCtrl(window, value=self._text(
            'Review the notices, choose a new local folder and confirm before preparation.'),
            style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetName(self._text('Hy3 setup progress and result'))
        layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 6)
        window.SetSizer(layout)
        window.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        for key, handler in dict(folder=self.choose_parent, notices=self.notices,
                resources=self.resources, prepare=self.prepare, recover=self.register_prepared,
                stop=self.stop, close=self.close).items():
            self.buttons[key].Bind(self.wx.EVT_BUTTON, handler)
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)

    def report(self, message):
        if self.session.current():
            text = self._text(str(message))
            if not self.session.busy:
                retained = self._retained_text()
                if retained:
                    text += '\n\n' + retained
            self.status.ChangeValue(text)
            self.status.SetInsertionPoint(0)

    def controls(self):
        if self.session.closed:
            return
        idle = self._idle()
        for control in (self.parent, self.folder, self.name, self.consent):
            control.Enable(idle)
        for key in ('folder', 'notices', 'resources', 'prepare', 'recover'):
            self.buttons[key].Enable(idle)
        self.buttons['stop'].Enable(self.session.busy and not self.session.operation_finished
                                    and not self.session.cancel.is_set())

    def choose_parent(self, event=None):
        if not self._idle():
            return
        generation = self.session.generation
        picker = self.wx.DirDialog(self.dialog, self._text('Choose a parent folder for Hy3'),
            defaultPath=self.parent.GetValue(), style=self.wx.DD_DIR_MUST_EXIST)
        try:
            localize_dialog_buttons(picker, self.frame, self.wx)
            if picker.ShowModal() != self.wx.ID_OK or not self._idle() or self.session.generation != generation:
                return
            parent, _ = _directory_identity(picker.GetPath())
            self._guard()
            self.parent.ChangeValue(str(parent))
        except Exception as error:
            self.report(_error_text(error))
        finally:
            picker.Destroy()

    def _notice_guard(self):
        directory, identity = _directory_identity(self.plan['notice_directory'])
        if identity != self.notice_identity:
            raise ValueError('The licence-notice folder changed. Open Hy3 setup again.')
        return directory

    def notices(self, event=None):
        if not self._idle():
            return
        try:
            directory = self._notice_guard()
            self._guard()
            if self.wx.LaunchDefaultApplication(str(directory)) is not True:
                raise ValueError('The licence notices could not be opened.')
        except Exception as error:
            self.report(_error_text(error))

    def resources(self, event=None):
        if not self._idle():
            return
        try:
            from .operations_dialog import show_operations
            show_operations(self.frame)
            self._guard()
        except Exception as error:
            self.report(_error_text(error))
        finally:
            self.controls()

    def _destination(self):
        parent, identity = _directory_identity(self.parent.GetValue())
        folder = self.folder.GetValue()
        if type(folder) is not str or len(folder) > 128:
            raise ValueError('Choose a new Hy3 folder separate from the library.')
        target = local_path(parent / filename_component(folder), must_exist=False)
        if target.is_relative_to(self.root) or self.root.is_relative_to(target):
            raise ValueError('Choose a new Hy3 folder separate from the library.')
        try:
            target.lstat()
        except FileNotFoundError:
            pass
        else:
            raise ValueError('The selected Hy3 folder already exists. Choose a new folder name.')
        return parent, identity, target

    def _parent_guard(self, parent, identity):
        current, found = _directory_identity(parent)
        if current != parent or found != identity:
            raise InterruptedError('The selected parent folder changed. Choose it again.')

    def _progress(self, generation, done, total, message):
        if (type(done) is not int or type(total) is not int or not 0 <= done < 2**63
                or not 0 <= total < 2**63 or total and done > total
                or type(message) is not str or not message.strip() or len(message) > 1024
                or '\x00' in message):
            raise ValueError('Hy3 setup progress is invalid.')
        self._guard()
        self.wx.CallAfter(self._display_progress, generation, done, total, message)

    def _display_progress(self, generation, done, total, message):
        if not self._current() or not self.session.busy or self.session.generation != generation:
            return
        text = self._text(message)
        self.report(text if total == 0 else f'{text}\n{done} / {total}')

    def _retained_text(self):
        value = self._retained_error
        if value is None or value[0] != self.session.generation:
            return ''
        _, kind, folder, profile_id, parent, identity = value
        try:
            self._guard()
            self._parent_guard(parent, identity)
        except (OSError, ValueError, InterruptedError):
            return ''
        if kind == 'partial':
            return self._text(
                'Partial files remain in {folder}.\nPreparation did not publish the new folder. These partial files are not a registered translator.',
                folder=folder)
        text = self._text(
            'Files remain in {folder}.\nChoose Register prepared folder to verify them and finish registration without another download.',
            folder=folder)
        if profile_id is not None:
            text = self._text(
                'The local runtime profile was saved; the translation connection still needs verification.') + '\n' + text
        return text

    def _capture_retained_error(self, error, generation, target, parent, parent_identity):
        # The worker captures only bounded, expected path text. It never changes
        # widgets, deletes files or mistakes an error attribute for verification.
        try:
            complete = getattr(error, 'hymt3_prepared_output', None)
            profile_id = getattr(error, 'hymt3_runtime_profile_id', None)
            if profile_id is not None and (type(profile_id) is not str
                    or re.fullmatch('[0-9a-f]{32}', profile_id) is None):
                profile_id = None
            if type(complete) is str and complete == str(target) and len(complete) <= 4096:
                self._retained_error = (generation, 'selected', complete, profile_id, parent, parent_identity)
                return
            partial = getattr(error, 'hymt3_retained_stage', None)
            if (type(partial) is str and len(partial) <= 4096 and '\x00' not in partial
                    and Path(partial).is_absolute() and '..' not in Path(partial).parts
                    and Path(partial).parent == parent
                    and Path(partial).name.startswith('.hymt3-prepare-')):
                self._retained_error = (generation, 'partial', partial, None, parent, parent_identity)
        except BaseException:
            # Failure-path display must not replace the actual setup error.
            pass

    def _submit_registration(self, target, parent, identity, name, *, prepared_identity=None):
        generation = self.session.generation + 1
        self._retained_error = None
        operation = self.service.prepare if prepared_identity is None else self.service.register_prepared

        def target_guard():
            self._guard()
            self._notice_guard()
            self._parent_guard(parent, identity)
            if prepared_identity is not None:
                current, found = _directory_identity(target)
                if current != target or found != prepared_identity:
                    raise InterruptedError('The selected prepared folder changed. Select it again.')

        def cancelled():
            target_guard()
            return self.session.stopped()

        def progress(done, total, message):
            if cancelled():
                raise InterruptedError('Hy3 preparation stopped.')
            self._progress(generation, done, total, message)

        def work():
            try:
                if cancelled():
                    raise InterruptedError('Hy3 preparation stopped.')
                result = operation(target, library_root=self.root, name=name,
                    accept_licenses=True, cancelled=cancelled, progress=progress)
                target_guard()
                return result
            except BaseException as error:
                self._capture_retained_error(error, generation, target, parent, identity)
                raise

        def finished(result):
            target_guard()
            if self.session.cancel.is_set() or self.frame.cancel_event.is_set():
                raise InterruptedError('Hy3 preparation stopped.')
            if (type(result) is not dict or set(result) != _RESULT_FIELDS
                    or type(result['runtime_profile_id']) is not str
                    or not re.fullmatch('[0-9a-f]{32}', result['runtime_profile_id'])
                    or type(result['provider_profile_id']) is not str
                    or result['provider_profile_id'] != result['runtime_profile_id']
                    or type(result['manifest_sha256']) is not str
                    or not re.fullmatch('[0-9a-f]{64}', result['manifest_sha256'])
                    or result['name'] != name or result['quality'] != QUALITY
                    or type(result['manifest_path']) is not str
                    or len(result['manifest_path']) > 4096
                    or not Path(result['manifest_path']).is_absolute()):
                raise ValueError('The Hy3 preparation result does not match the requested registration.')
            manifest = local_path(result['manifest_path'])
            if not manifest.is_file() or not manifest.is_relative_to(target):
                raise ValueError('The Hy3 preparation result does not match the requested registration.')
            self.report(self._text(
                'Registered {name}.\nOpen Translation and explicitly choose this Hy3 connection. Use Review/edit reading copy to check and edit each result before use.\nFiles: {folder}',
                name=result['name'], folder=str(target)))

        title = ('Preparing and registering Hy3 translation' if prepared_identity is None
                 else 'Checking and registering prepared Hy3 files')
        return self.session.submit(self._text(title), work, finished, kind='setup')

    def prepare(self, event=None):
        if not self._idle():
            return
        try:
            self._guard()
            if self.consent.GetValue() is not True:
                raise ValueError('Read and accept the licences and the machine-draft review requirement before preparation.')
            self._notice_guard()
            parent, identity, target = self._destination()
            name = _label(self.name.GetValue())
            return self._submit_registration(target, parent, identity, name)
        except Exception as error:
            self.report(_error_text(error))
            return False

    def register_prepared(self, event=None):
        if not self._idle():
            return
        picker = None
        try:
            self._guard()
            if self.consent.GetValue() is not True:
                raise ValueError('Read and accept the licences and the machine-draft review requirement before preparation.')
            self._notice_guard()
            name = _label(self.name.GetValue())
            generation = self.session.generation
            picker = self.wx.DirDialog(self.dialog, self._text('Choose the prepared Hy3 folder'),
                defaultPath=self.parent.GetValue(), style=self.wx.DD_DIR_MUST_EXIST)
            localize_dialog_buttons(picker, self.frame, self.wx)
            if (picker.ShowModal() != self.wx.ID_OK or not self._idle()
                    or generation != self.session.generation):
                return False
            target, target_identity = _directory_identity(picker.GetPath())
            self._guard()
            self._notice_guard()
            if target.is_relative_to(self.root) or self.root.is_relative_to(target):
                raise ValueError('Choose a prepared Hy3 folder separate from the library.')
            parent, identity = _directory_identity(target.parent)
            return self._submit_registration(target, parent, identity, name,
                                             prepared_identity=target_identity)
        except Exception as error:
            self.report(_error_text(error))
            return False
        finally:
            if picker is not None:
                picker.Destroy()

    def stop(self, event=None):
        self.session.stop()
        self.controls()

    def close(self, event=None):
        finished = self.session.request_close()
        if not finished and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _finish_close(self):
        try:
            self._guard()
            retained = self._retained_text()
            parent_report = getattr(self.frame, 'report', None)
            if retained and callable(parent_report):
                parent_report(retained)
        except Exception:
            pass
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self):
        try:
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_hymt3_setup(frame, *, parent=None, service=None):
    return HyMT3SetupDialog(frame, parent=parent, service=service).show()
