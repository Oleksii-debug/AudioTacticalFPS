"""Native, offline-only installation of pinned OCR language and script data.

wx is imported only when a window is created. The action class also supports
headless routing/cancellation tests; those are not Windows/NVDA evidence.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock

from .studio_dialog_language import accessible_caption, dialog_translator


PROFILES = (('fast', 'Fast — prioritizes speed'),
            ('best', 'Best — prioritizes recognition accuracy'))
INSTRUCTIONS = (
    'This manager installs recognition data from a folder you choose. It never downloads files.\n\n'
    'Choose Fast or Best to match your offline model files. These are separate official '
    'Tesseract model sets; actual speed and accuracy depend on the document and hardware. '
    'The catalogue shows the exact reviewed upstream revision, size and file identity.\n\n'
    'The selected source folder must contain files such as eng.traineddata and '
    'ukr.traineddata directly, and script models such as script/Latin.traineddata in '
    'a script subfolder. Select the model folder, not an archive. Each selected file '
    'must match this catalogue; files from another revision or profile are refused.\n\n'
    'Use Find models to search names or identifiers. Space checks or clears a model. '
    'Selections survive filtering; the selection summary includes hidden selections. '
    'Fast and Best keep separate selections. Select all shown affects the current '
    'search only; Clear selection clears the whole current profile.\n\n'
    'The size estimate is the selected model data, including already installed models. '
    'Temporary verification/copying may need additional free space. Cancel stops the '
    'operation without activating an incomplete selection. Choose OCR languages '
    'separately when importing; installing a script or orientation model is not '
    'automatic language detection.'
)


_UK = {
    'Fast — prioritizes speed': 'Fast — пріоритет швидкості',
    'Best — prioritizes recognition accuracy': 'Best — пріоритет точності розпізнавання',
    'fast': 'Fast',
    'best': 'Best',
    'language': 'мова',
    'script': 'система письма',
    'auxiliary': 'допоміжна модель',
    'status unknown': 'стан невідомий',
    'installed': 'встановлено',
    'not installed': 'не встановлено',
    'Invalid model size.': 'Некоректний розмір моделі.',
    '{amount:.2f} {unit} ({value:,} bytes)': '{amount:.2f} {unit} ({value:,} байтів)',
    'The model catalogue changed. Reopen the manager.': 'Каталог моделей змінився. Відкрийте менеджер повторно.',
    '{count} official {profile} models in the catalogue. Check the models to install from your offline folder.': 'У каталозі {count} офіційних моделей профілю {profile}. Позначте моделі для встановлення з локальної папки.',
    'Model status could not be refreshed: {error}': 'Не вдалося оновити стан моделей: {error}',
    'Choose Fast or Best.': 'Виберіть Fast або Best.',
    'Model search could not be completed: {error}': 'Не вдалося завершити пошук моделей: {error}',
    '{count} models selected; {hidden} outside the current search.\nSelected model data: {size}. Temporary space may also be needed.': 'Вибрано моделей: {count}; поза поточним пошуком: {hidden}.\nОбсяг вибраних моделей: {size}. Може знадобитися додатковий тимчасовий простір.',
    'No model matches this search. Change the search or profile.': 'За цим запитом не знайдено моделей. Змініть запит або профіль.',
    '{label}\nIdentifier: {identifier}\nKind: {kind}; profile: {profile}\nModel data: {size}\nOffline file: {path}\nUpstream revision: {revision}\nGit file identity: {blob}': '{label}\nІдентифікатор: {identifier}\nТип: {kind}; профіль: {profile}\nОбсяг моделі: {size}\nЛокальний файл: {path}\nВерсія першоджерела: {revision}\nІдентифікатор файла Git: {blob}',
    'Choose the offline folder containing traineddata files': 'Виберіть локальну папку з файлами traineddata',
    'Cancellation requested. Waiting for the current copy to stop safely.': 'Запитано скасування. Очікуємо безпечної зупинки поточного копіювання.',
    '{identifier}: {completed:,} of {total:,} bytes processed.': '{identifier}: оброблено {completed:,} з {total:,} байтів.',
    'Select at least one model. Space checks the current model.': 'Виберіть принаймні одну модель. Пробіл позначає поточну модель.',
    'Choose an offline source folder first.': 'Спочатку виберіть локальну папку джерела.',
    'Verifying and installing {count} {profile} models from the selected folder.': 'Перевіряємо й встановлюємо моделі профілю {profile} з вибраної папки. Кількість: {count}.',
    'Installation could not start: {error}': 'Не вдалося розпочати встановлення: {error}',
    'The installation result does not match the selected models.': 'Результат встановлення не відповідає вибраним моделям.',
    'Installed status does not confirm the complete selected set.': 'Стан встановлення не підтверджує повного вибраного набору.',
    '{count} selected models verified and available: {new_count} newly installed, {already} already present. New copied data: {size}.': 'Перевірено й доступно вибраних моделей: {count}; нових встановлено: {new_count}; уже були встановлені: {already}. Обсяг нових скопійованих даних: {size}.',
    'Installation cancelled. The previous active model set is preserved.': 'Встановлення скасовано. Попередній активний набір моделей збережено.',
    'Installation not completed: {error}': 'Встановлення не завершено: {error}',
    ' Installed status could not be refreshed; choose Refresh installed.': ' Не вдалося оновити стан встановлених моделей; виберіть «Оновити встановлені».',
    ' Model list could not be refreshed: {error}': ' Не вдалося оновити список моделей: {error}',
    'Offline OCR model installation': 'Локальне встановлення моделей OCR',
    'Offline OCR model manager': 'Менеджер локальних моделей OCR',
    'Choose official language or script models and install verified files from your offline folder. No downloads are performed.': 'Виберіть офіційні моделі мов або систем письма та встановіть перевірені файли з локальної папки. Завантаження з мережі не виконується.',
    '&Profile': 'Профіль (&P)',
    'OCR model profile': 'Профіль моделей OCR',
    '&Find models': 'Знайти моделі (&F)',
    'Find OCR models by language, script or identifier': 'Пошук моделей OCR за мовою, системою письма або ідентифікатором',
    '&Models to install': 'Моделі для встановлення (&M)',
    'OCR models; Space selects or clears a model': 'Моделі OCR; пробіл встановлює або знімає позначку моделі',
    'Select &all shown': 'Позначити всі показані (&A)',
    'C&lear selection': 'Очистити вибір (&L)',
    '&Refresh installed': 'Оновити встановлені (&R)',
    'Selected models and disk-size estimate': 'Вибрані моделі й оцінка місця на диску',
    'Selected model details and verified catalogue identity': 'Відомості про вибрану модель і перевірена ідентичність у каталозі',
    'Offline source folder': 'Локальна папка джерела',
    'Offline model source folder': 'Локальна папка джерела моделей',
    'Choose &source folder…': 'Вибрати папку джерела… (&S)',
    'Current model copy progress': 'Прогрес копіювання поточної моделі',
    'OCR model installation status and errors': 'Стан встановлення моделей OCR та помилки',
    '&Install selected': 'Встановити вибрані (&I)',
    'Cancel &operation': 'Скасувати операцію (&O)',
    '&Help': 'Довідка (&H)',
    '&Close': 'Закрити (&C)',
    INSTRUCTIONS: 'Цей менеджер встановлює дані розпізнавання з вибраної вами папки. Він не завантажує файли з мережі.\n\nВиберіть Fast або Best відповідно до локальних файлів моделей. Це окремі офіційні набори моделей Tesseract; фактична швидкість і точність залежать від документа та обладнання. Каталог показує точну перевірену версію першоджерела, розмір та ідентичність файла.\n\nВибрана папка має безпосередньо містити файли на кшталт eng.traineddata та ukr.traineddata, а моделі систем письма, наприклад script/Latin.traineddata, — у підпапці script. Виберіть папку моделей, а не архів. Кожен вибраний файл має відповідати каталогу; файли з іншої версії або профілю відхиляються.\n\nСкористайтеся пошуком моделей за назвою чи ідентифікатором. Пробіл встановлює або знімає позначку. Вибір зберігається під час фільтрування; підсумок включає приховані позначені моделі. Fast і Best мають окремі набори позначок. «Позначити всі показані» діє лише на поточний пошук; «Очистити вибір» очищує весь поточний профіль.\n\nОцінка обсягу враховує вибрані дані моделей, зокрема вже встановлені. Для тимчасової перевірки й копіювання може знадобитися додаткове місце. Скасування зупиняє операцію без активації неповного набору. Вибирайте мови OCR окремо під час імпорту; встановлення моделі системи письма чи орієнтації не є автоматичним визначенням мови.',
}


def format_bytes(value, translate=None):
    """Keep an exact count alongside a readable disk-size estimate."""
    tr = translate if translate is not None else dialog_translator(None, _UK)
    if type(value) is not int or value < 0:
        raise ValueError(tr('Invalid model size.'))
    unit, amount = ('GiB', value / (1024 ** 3)) if value >= 1024 ** 3 else ('MiB', value / (1024 ** 2))
    return tr('{amount:.2f} {unit} ({value:,} bytes)', amount=amount, unit=unit, value=value)


class OcrModelManagerActions:
    """Bind stable identifiers to native rows; publish only verified results."""

    def configure(self, store, catalogue, executor, call_after, *, translate=None):
        self._tr = translate if translate is not None else dialog_translator(self, _UK)
        self.store, self.catalogue = store, catalogue
        self.executor, self.call_after = executor, call_after
        self.pending = self.closed = self.close_when_idle = False
        self.result = None
        self.cancelled = Event()
        self._progress_lock = Lock()
        self._progress_scheduled = False
        self._latest_progress = None
        self._job = 0
        self._profile = 'fast'
        self._selected = {name: set() for name, _ in PROFILES}
        self._all = {}
        self._installed = {}
        self._rows = ()
        self.profile.SetSelection(0)
        self._enable(True)
        self.refresh()

    def report(self, message, *, focus=True):
        if not self.closed:
            self.status.SetValue(message)
            if focus:
                self.status.SetFocus()

    def _enable(self, enabled):
        for control in self.mutable:
            control.Enable(enabled)
        self.cancel_button.Enable(not enabled)

    def _remember(self):
        selected = self._selected[self._profile]
        selected.difference_update(row.identifier for row in self._rows)
        selected.update(row.identifier for i, row in enumerate(self._rows)
                        if self.entries.IsChecked(i))

    def _render(self):
        highlighted = self.entries.GetSelection()
        old_identifier = self._rows[highlighted].identifier if type(highlighted) is int and 0 <= highlighted < len(self._rows) else None
        all_rows = self._all[self._profile]
        rows = tuple(self.catalogue(self._profile, query=self.search.GetValue()))
        if (len({row.identifier for row in rows}) != len(rows)
                or any(row.identifier not in all_rows or row != all_rows[row.identifier] for row in rows)):
            raise ValueError(self._tr('The model catalogue changed. Reopen the manager.'))
        self._rows = rows
        installed = self._installed.get(self._profile)
        labels = []
        for row in self._rows:
            state = ('status unknown' if installed is None else
                     'installed' if row.identifier in installed else 'not installed')
            labels.append(f'{row.label} — {row.identifier} — {self._tr(row.kind)} — {self._tr(state)}')
        self.entries.SetItems(labels)
        for i, row in enumerate(self._rows):
            self.entries.Check(i, row.identifier in self._selected[self._profile])
        index = next((i for i, row in enumerate(self._rows) if row.identifier == old_identifier),
                     0 if self._rows else -1)
        self.entries.SetSelection(index)
        self.selection_changed()
        self.highlight_changed()

    def refresh(self, event=None):
        if self.pending or self.closed:
            return
        try:
            self._remember()
            rows = tuple(self.catalogue(self._profile))
            table = {row.identifier: row for row in rows}
            previous = self._all.get(self._profile)
            if (len(table) != len(rows) or any(row.profile != self._profile for row in rows)
                    or (previous is not None and table != previous)):
                raise ValueError(self._tr('The model catalogue changed. Reopen the manager.'))
        except Exception as exc:
            # Keep the last reviewed row identities and their selections intact.
            self.report(self._tr('Model status could not be refreshed: {error}', error=exc))
            return
        self._all[self._profile] = table
        self._selected[self._profile].intersection_update(table)
        try:
            # available() validates a small manifest, not the model contents.
            # Installation itself verifies selected model bytes in the worker.
            self._installed[self._profile] = set(self.store.available(self._profile))
            self._render()
            self.report(self._tr('{count} official {profile} models in the catalogue. '
                                 'Check the models to install from your offline folder.',
                                 count=len(rows), profile=self._tr(self._profile)), focus=False)
        except Exception as exc:
            self._installed[self._profile] = None
            if self._profile in self._all:
                try:
                    self._render()
                except Exception:
                    self._rows = ()
                    self.entries.SetItems([])
            self.report(self._tr('Model status could not be refreshed: {error}', error=exc))

    def profile_changed(self, event=None):
        if self.pending or self.closed:
            return
        index = self.profile.GetSelection()
        if type(index) is not int or not 0 <= index < len(PROFILES):
            self.report(self._tr('Choose Fast or Best.'))
            return
        self._remember()
        self._profile = PROFILES[index][0]
        self._rows = ()
        self.entries.SetItems([])
        self.selection_changed()
        self.highlight_changed()
        self.refresh()

    def filter_changed(self, event=None):
        if self.pending or self.closed:
            return
        try:
            self._remember()
            self._render()
        except Exception as exc:
            self.report(self._tr('Model search could not be completed: {error}', error=exc))

    def selection_changed(self, event=None):
        if self.pending or self.closed:
            return
        self._remember()
        selected = self._selected[self._profile]
        rows = self._all.get(self._profile, {})
        total = sum(rows[identifier].size for identifier in selected)
        visible = {row.identifier for row in self._rows}
        hidden = len(selected - visible)
        self.summary.SetValue(self._tr('{count} models selected; {hidden} outside the current search.\n'
                                      'Selected model data: {size}. Temporary space may also be needed.',
                                      count=len(selected), hidden=hidden, size=format_bytes(total, self._tr)))

    def highlight_changed(self, event=None):
        if self.closed or self.pending:
            return
        index = self.entries.GetSelection()
        if type(index) is not int or not 0 <= index < len(self._rows):
            self.details.SetValue(self._tr('No model matches this search. Change the search or profile.'))
            return
        row = self._rows[index]
        self.details.SetValue(self._tr(
            '{label}\nIdentifier: {identifier}\nKind: {kind}; profile: {profile}\n'
            'Model data: {size}\nOffline file: {path}\n'
            'Upstream revision: {revision}\nGit file identity: {blob}',
            label=row.label, identifier=row.identifier, kind=self._tr(row.kind),
            profile=self._tr(row.profile), size=format_bytes(row.size, self._tr),
            path=row.relative_path, revision=row.revision, blob=row.blob_sha1))

    def select_shown(self, event=None):
        if self.pending or self.closed:
            return
        for index in range(len(self._rows)):
            self.entries.Check(index, True)
        self.selection_changed()
        self.entries.SetFocus()

    def clear_selection(self, event=None):
        if self.pending or self.closed:
            return
        self._selected[self._profile].clear()
        for index in range(len(self._rows)):
            self.entries.Check(index, False)
        self.selection_changed()
        self.entries.SetFocus()

    def choose_folder(self, event=None):
        if self.pending or self.closed:
            return
        import wx
        dialog = wx.DirDialog(self, self._tr('Choose the offline folder containing traineddata files'),
                              defaultPath=self.source.GetValue(),
                              style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.source.SetValue(dialog.GetPath())
        finally:
            dialog.Destroy()

    def _queue_progress(self, job, identifier, completed, total):
        # A large model must not enqueue thousands of native UI callbacks.
        if (self.closed or not self.pending or job != self._job
                or type(completed) is not int or type(total) is not int
                or not 0 <= completed <= total or total <= 0):
            return
        with self._progress_lock:
            if self.closed or not self.pending or job != self._job:
                return
            self._latest_progress = (job, str(identifier), completed, total)
            if self._progress_scheduled:
                return
            self._progress_scheduled = True
        try:
            self.call_after(self._flush_progress)
        except Exception:
            # A failed UI notification is not a failure of verified model copying.
            # Permit the next measured update to schedule another notification.
            with self._progress_lock:
                self._progress_scheduled = False

    def _flush_progress(self):
        with self._progress_lock:
            update = self._latest_progress
            self._progress_scheduled = False
        if self.closed or not self.pending or update is None or update[0] != self._job:
            return
        _, identifier, completed, total = update
        # Copied bytes still need final verification and manifest activation.
        self.progress.SetValue(min(999, completed * 1000 // total))
        if self.cancelled.is_set():
            self.report(self._tr('Cancellation requested. Waiting for the current copy to stop safely.'), focus=False)
        else:
            self.report(self._tr('{identifier}: {completed:,} of {total:,} bytes processed.',
                                 identifier=identifier, completed=completed, total=total), focus=False)

    def install_selected(self, event=None):
        if self.pending or self.closed:
            return
        try:
            self._remember()
            profile = self._profile
            identifiers = tuple(identifier for identifier in self._all[profile]
                                if identifier in self._selected[profile])
            if not identifiers:
                raise ValueError(self._tr('Select at least one model. Space checks the current model.'))
            folder = self.source.GetValue()
            if not folder or '://' in folder or '\x00' in folder:
                raise ValueError(self._tr('Choose an offline source folder first.'))
            source = Path(folder)
            with self._progress_lock:
                self._job += 1
                job = self._job
                self.pending = True
                self._latest_progress = None
            self.cancelled.clear()
            self._enable(False)
            self.progress.SetValue(0)
            self.report(self._tr('Verifying and installing {count} {profile} models from the selected folder.',
                                 count=len(identifiers), profile=self._tr(profile)))

            def operation():
                return self.store.install(profile, source, identifiers,
                    cancelled=self.cancelled.is_set,
                    progress=lambda identifier, completed, total:
                        self._queue_progress(job, identifier, completed, total))

            future = self.executor.submit(operation)
            def completed_callback(completed):
                if not self.closed:
                    self.call_after(lambda: self._finish_install(job, profile, identifiers, completed))
            future.add_done_callback(completed_callback)
        except Exception as exc:
            with self._progress_lock:
                self.pending = False
            self._enable(True)
            self.report(self._tr('Installation could not start: {error}', error=exc))

    def _finish_install(self, job, profile, identifiers, future):
        with self._progress_lock:
            if self.closed or not self.pending or job != self._job:
                return
            self.pending = False
        self._enable(True)
        error = None
        try:
            report = future.result()
            known = self._all[profile]
            revision = {known[identifier].revision for identifier in identifiers}
            if (report.profile != profile or type(report.installed) is not tuple
                    or report.installed != identifiers or type(report.already_present) is not tuple
                    or report.already_present != tuple(i for i in identifiers if i in report.already_present)
                    or type(report.bytes) is not int
                    or not 0 <= report.bytes <= sum(known[i].size for i in identifiers)
                    or revision != {report.revision}):
                raise ValueError(self._tr('The installation result does not match the selected models.'))
            installed = set(self.store.available(profile))
            if not set(identifiers) <= installed:
                raise ValueError(self._tr('Installed status does not confirm the complete selected set.'))
            self._installed[profile] = installed
            self.result = report
            self.progress.SetValue(1000)
            new_count = len(report.installed) - len(report.already_present)
            message = self._tr('{count} selected models verified and available: '
                               '{new_count} newly installed, {already} already present. '
                               'New copied data: {size}.', count=len(report.installed),
                               new_count=new_count, already=len(report.already_present),
                               size=format_bytes(report.bytes, self._tr))
        except Exception as exc:
            error = exc
            message = (self._tr('Installation cancelled. The previous active model set is preserved.')
                       if isinstance(exc, InterruptedError) else
                       self._tr('Installation not completed: {error}', error=exc))
            try:
                self._installed[profile] = set(self.store.available(profile))
            except Exception:
                self._installed[profile] = None
                message += self._tr(' Installed status could not be refreshed; choose Refresh installed.')
        try:
            self._render()
        except Exception as exc:
            message += self._tr(' Model list could not be refreshed: {error}', error=exc)
        self.report(message)
        if error is not None:
            self.progress.SetValue(0)
        if self.close_when_idle:
            self._end()

    def cancel_operation(self, event=None):
        if self.pending and not self.closed:
            self.cancelled.set()
            self.cancel_button.Enable(False)
            self.report(self._tr('Cancellation requested. Waiting for the current copy to stop safely.'))

    def close(self, event=None):
        if self.closed:
            return
        if self.pending:
            self.close_when_idle = True
            self.cancel_operation()
        else:
            self._end()

    def on_close(self, event):
        self.close()
        if self.pending:
            if event.CanVeto():
                event.Veto()
            else:
                self.closed = True
                self.cancelled.set()
                event.Skip()

    def _end(self):
        import wx
        self.closed = True
        self.cancelled.set()
        self.EndModal(wx.ID_CANCEL)

    def show_help(self, event=None):
        import wx
        wx.MessageBox(self._tr(INSTRUCTIONS), self._tr('Offline OCR model installation'),
                      wx.OK | wx.ICON_INFORMATION, self)


def create_ocr_model_manager(parent, store=None, *, catalogue=None, executor=None):
    """Create native controls; dependency injection is for focused UI tests."""
    import wx
    if store is None:
        from ..extract.ocr_model_store import OcrModelStore
        store = OcrModelStore()
    if catalogue is None:
        from ..extract.model_catalog import models
        catalogue = models

    tr = dialog_translator(parent, _UK)

    class ModelDialog(OcrModelManagerActions, wx.Dialog):
        def __init__(self):
            super().__init__(parent, title=tr('Offline OCR model manager'), size=(840, 780),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            layout = wx.BoxSizer(wx.VERTICAL)
            intro = wx.StaticText(self, label=tr('Choose official language or script models and install verified files '
                                    'from your offline folder. No downloads are performed.'))
            intro.Wrap(780)
            layout.Add(intro, 0, wx.EXPAND | wx.ALL, 8)

            def labelled(label, constructor, *, proportion=0, **kwargs):
                layout.Add(wx.StaticText(self, label=tr(label)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
                control = constructor(self, **kwargs)
                layout.Add(control, proportion, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
                return control

            self.profile = labelled('&Profile', wx.Choice, choices=[tr(label) for _, label in PROFILES])
            self.profile.SetName(tr('OCR model profile'))
            self.search = labelled('&Find models', wx.TextCtrl)
            self.search.SetName(tr('Find OCR models by language, script or identifier'))
            self.search.SetMaxLength(200)
            self.entries = labelled('&Models to install', wx.CheckListBox, choices=[], proportion=1)
            self.entries.SetName(tr('OCR models; Space selects or clears a model'))
            self.entries.SetMinSize((-1, 140))

            selection_buttons = wx.BoxSizer(wx.HORIZONTAL)
            self.select_button = wx.Button(self, label=tr('Select &all shown'))
            self.select_button.SetName(accessible_caption(tr('Select &all shown')))
            self.clear_button = wx.Button(self, label=tr('C&lear selection'))
            self.clear_button.SetName(accessible_caption(tr('C&lear selection')))
            self.refresh_button = wx.Button(self, label=tr('&Refresh installed'))
            self.refresh_button.SetName(accessible_caption(tr('&Refresh installed')))
            for button in (self.select_button, self.clear_button, self.refresh_button):
                selection_buttons.Add(button, 0, wx.ALL, 4)
            layout.Add(selection_buttons, 0, wx.LEFT, 4)
            self.summary = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
            self.summary.SetName(tr('Selected models and disk-size estimate'))
            self.summary.SetMinSize((-1, 48))
            layout.Add(self.summary, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.details = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
            self.details.SetName(tr('Selected model details and verified catalogue identity'))
            self.details.SetMinSize((-1, 100))
            layout.Add(self.details, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.source = labelled('Offline source folder', wx.TextCtrl, style=wx.TE_READONLY)
            self.source.SetName(tr('Offline model source folder'))
            self.choose_button = wx.Button(self, label=tr('Choose &source folder…'))
            self.choose_button.SetName(accessible_caption(tr('Choose &source folder…')))
            layout.Add(self.choose_button, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            self.progress = wx.Gauge(self, range=1000)
            self.progress.SetName(tr('Current model copy progress'))
            layout.Add(self.progress, 0, wx.EXPAND | wx.ALL, 8)
            self.status = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
            self.status.SetName(tr('OCR model installation status and errors'))
            self.status.SetMinSize((-1, 64))
            layout.Add(self.status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            buttons = wx.BoxSizer(wx.HORIZONTAL)
            self.install_button = wx.Button(self, label=tr('&Install selected'))
            self.install_button.SetName(accessible_caption(tr('&Install selected')))
            self.cancel_button = wx.Button(self, label=tr('Cancel &operation'))
            self.cancel_button.SetName(accessible_caption(tr('Cancel &operation')))
            self.help_button = wx.Button(self, label=tr('&Help'))
            self.help_button.SetName(accessible_caption(tr('&Help')))
            self.close_button = wx.Button(self, wx.ID_CANCEL, tr('&Close'))
            self.close_button.SetName(accessible_caption(tr('&Close')))
            for button in (self.install_button, self.cancel_button, self.help_button, self.close_button):
                buttons.Add(button, 0, wx.ALL, 8)
            layout.Add(buttons, 0, wx.ALIGN_RIGHT)
            self.SetSizer(layout)
            self.SetMinSize((700, 650))
            self.SetEscapeId(wx.ID_CANCEL)
            self.mutable = (self.profile, self.search, self.entries, self.select_button,
                            self.clear_button, self.refresh_button, self.choose_button,
                            self.install_button)
            self.profile.Bind(wx.EVT_CHOICE, self.profile_changed)
            self.search.Bind(wx.EVT_TEXT, self.filter_changed)
            self.entries.Bind(wx.EVT_CHECKLISTBOX, self.selection_changed)
            self.entries.Bind(wx.EVT_LISTBOX, self.highlight_changed)
            for button, handler in ((self.select_button, self.select_shown),
                                    (self.clear_button, self.clear_selection),
                                    (self.refresh_button, self.refresh),
                                    (self.choose_button, self.choose_folder),
                                    (self.install_button, self.install_selected),
                                    (self.cancel_button, self.cancel_operation),
                                    (self.help_button, self.show_help),
                                    (self.close_button, self.close)):
                button.Bind(wx.EVT_BUTTON, handler)
            self.Bind(wx.EVT_CLOSE, self.on_close)
            self._owned_executor = executor is None
            worker = executor if executor is not None else ThreadPoolExecutor(
                max_workers=1, thread_name_prefix='carr-ocr-models')
            self.configure(store, catalogue, worker, wx.CallAfter, translate=tr)
            self.search.SetFocus()

    return ModelDialog()


def show_ocr_model_manager(parent, store=None):
    """Show one modal manager and return its last verified install report."""
    dialog = create_ocr_model_manager(parent, store)
    try:
        dialog.ShowModal()
        return dialog.result
    finally:
        dialog.closed = True
        dialog.cancelled.set()
        if dialog._owned_executor:
            dialog.executor.shutdown(wait=False, cancel_futures=True)
        dialog.Destroy()
