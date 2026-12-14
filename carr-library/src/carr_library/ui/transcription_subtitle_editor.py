"""Keyboard-operated timed subtitle editing over an independent project copy."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from .. import transcription_subtitles as subtitles
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession, _error_text

_UK = {
    'Timed subtitle editor': 'Редактор субтитрів із часовими мітками',
    'Timed subtitle cues': 'Сегменти субтитрів із часовими мітками',
    'Start time, hours:minutes:seconds.milliseconds': 'Початок, години:хвилини:секунди.мілісекунди',
    'End time, hours:minutes:seconds.milliseconds': 'Кінець, години:хвилини:секунди.мілісекунди',
    'Speaker labels, separated by semicolons; optional': 'Позначення мовців через крапку з комою; необов’язково',
    'Subtitle text': 'Текст сегмента субтитрів',
    'Find text or speaker': 'Пошук тексту або мовця',
    'Subtitle editor status': 'Стан редактора субтитрів',
    'Edit a separate timed copy. Add speaker labels manually or with the local model. Save the project to continue later.': 'Редагуйте окрему копію з часовими мітками. Додайте позначення мовців вручну або за допомогою локальної моделі. Збережіть проєкт, щоб продовжити пізніше.',
    '&Apply cue': 'Застосувати зміни сегмента (&A)',
    'Split cue &here...': 'Поділити сегмент у позиції курсора... (&H)',
    'Mer&ge next cue': 'Об’єднати з наступним сегментом (&G)',
    'Split subtitle cue': 'Поділ сегмента субтитрів',
    'Time of the split, hours:minutes:seconds.milliseconds': 'Час поділу, години:хвилини:секунди.мілісекунди',
    'Cue split. The second part is selected.': 'Сегмент поділено. Вибрано другу частину.',
    'Merged with the next cue.': 'Об’єднано з наступним сегментом.',
    '&Undo': 'Скасувати зміну (&U)',
    '&Redo': 'Повторити зміну (&R)',
    '&Find next': 'Знайти далі (&F)',
    'Find &backward': 'Знайти попередній збіг (&B)',
    '&Previous cues': 'Попередні сегменти (&P)',
    '&Next cues': 'Наступні сегменти (&N)',
    '&Save project...': 'Зберегти проєкт... (&S)',
    'Save a &copy...': 'Зберегти копію... (&C)',
    '&Open project...': 'Відкрити проєкт... (&O)',
    '&Import speaker intervals...': 'Імпортувати інтервали мовців... (&I)',
    '&Detect speakers...': 'Розрізнити мовців... (&D)',
    'The subtitle project changed while speaker detection was open. Keep the current edits and run detection again.': 'Проєкт субтитрів змінився під час розрізнення мовців. Збережіть поточні зміни й запустіть розрізнення ще раз.',
    'The speaker result belongs to a different subtitle project.': 'Результат розрізнення мовців належить іншому проєкту субтитрів.',
    '&Export edited formats...': 'Експортувати виправлені формати... (&E)',
    'S&top operation': 'Зупинити операцію (&T)',
    'C&lose': 'Закрити (&L)',
    'Saved subtitle project': 'Збережений проєкт субтитрів',
    'Save subtitle project': 'Зберегти проєкт субтитрів',
    'Open subtitle project': 'Відкрити проєкт субтитрів',
    'Open media-bound speaker observation': 'Відкрити інтервали мовців, прив’язані до запису',
    'Export edited subtitles': 'Експортувати виправлені субтитри',
    'WebVTT cue {cue_id} has zero duration. Correct its timing before export.': 'Сегмент WebVTT {cue_id} має нульову тривалість. Виправте його час перед експортом.',
    'Choose a parent folder for a new edited export': 'Виберіть батьківську папку для нового експорту',
    'Name of the new export folder': 'Назва нової папки експорту',
    'Unsaved subtitle edits': 'Незбережені зміни субтитрів',
    'Discard unsaved edits?': 'Відкинути незбережені зміни?',
    'No matching cue.': 'Відповідного сегмента не знайдено.',
    'Choose a subtitle cue first.': 'Спочатку виберіть сегмент субтитрів.',
    'Cue {number} of {total}.': 'Сегмент {number} із {total}.',
    'Cue updated.': 'Сегмент оновлено.',
    'Previous edit restored.': 'Попередню зміну відновлено.',
    'Unapplied cue edits discarded.': 'Незастосовані зміни сегмента відкинуто.',
    'Edit reapplied.': 'Зміну повторено.',
    'Saving subtitle project': 'Збереження проєкту субтитрів',
    'Opening subtitle project': 'Відкриття проєкту субтитрів',
    'Importing speaker intervals': 'Імпорт інтервалів мовців',
    'Exporting edited subtitles': 'Експорт виправлених субтитрів',
    'Saved: {path}': 'Збережено: {path}',
    'Opened saved project. Source identities are retained; no engine was started.': 'Збережений проєкт відкрито. Ідентичність джерела збережено; рушій не запускався.',
    'Imported speaker intervals. Review cues containing multiple labels against the recording.': 'Інтервали мовців імпортовано. Звірте із записом сегменти, що мають кілька позначень.',
    'Speaker labels added. Review them against the recording; Undo restores the previous labels.': 'Позначення мовців додано. Звірте їх із записом; скасування зміни відновлює попередні позначення.',
    'Exported {files} files to {path}.': 'Експортовано {files} файлів до {path}.',
    'Published to {path}; directory synchronization could not be confirmed. Keep the folder.': 'Файли опубліковано в {path}; синхронізацію папки підтвердити не вдалося. Збережіть цю папку.',
}

PAGE_SIZE = 500


class SubtitleController:
    """Testable state, bounded undo, and saves pinned to the opened file bytes."""
    def __init__(self, project, *, private_root, guard=lambda: None):
        self.project = deepcopy(subtitles.validate_project(project))
        self.private_root, self.guard = Path(private_root), guard
        self.path = self.saved_sha256 = None
        self.saved_project_sha256 = None
        self.undo_stack, self.redo_stack = [], []

    @property
    def dirty(self):
        return self.saved_project_sha256 != sha256(subtitles._bytes(self.project)).hexdigest()

    def _remember(self, stack, project):
        raw = subtitles._bytes(project)
        stack.append(raw)
        while len(stack) > 30 or sum(map(len, stack)) > 32 * 1024**2:
            stack.pop(0)

    def replace(self, project):
        self.guard()
        subtitles.validate_project(project)
        if project != self.project:
            self._remember(self.undo_stack, self.project)
            self.project = deepcopy(project)
            self.redo_stack.clear()

    def revise(self, index, *, text, start, end, speakers):
        self.guard()
        labels = [label.strip() for label in speakers.split(';') if label.strip()]
        self.replace(subtitles.revise_cue(self.project, index, text=text.replace('\r\n', '\n').replace('\r', '\n'),
            start_ms=subtitles.parse_timestamp(start), end_ms=subtitles.parse_timestamp(end), speakers=labels))

    def _draft(self, index, fields):
        if fields is None:
            return self.project
        return subtitles.revise_cue(self.project, index,
            text=fields['text'].replace('\r\n', '\n').replace('\r', '\n'),
            start_ms=subtitles.parse_timestamp(fields['start']),
            end_ms=subtitles.parse_timestamp(fields['end']),
            speakers=[label.strip() for label in fields['speakers'].split(';') if label.strip()])

    def split(self, index, *, at, text_index, fields=None):
        self.guard()
        prior_ids = {row['id'] for row in self.project['cues']}
        result = subtitles.split_cue(self._draft(index, fields), index,
                                    at_ms=subtitles.parse_timestamp(at), text_index=text_index)
        selected = next(i for i, row in enumerate(result['cues']) if row['id'] not in prior_ids)
        self.replace(result)
        return selected

    def merge(self, index, *, fields=None):
        self.guard()
        self.replace(subtitles.merge_cues(self._draft(index, fields), index))

    def undo(self):
        self.guard()
        if self.undo_stack:
            self._remember(self.redo_stack, self.project)
            self.project = subtitles._decode(self.undo_stack.pop())

    def redo(self):
        self.guard()
        if self.redo_stack:
            self._remember(self.undo_stack, self.project)
            self.project = subtitles._decode(self.redo_stack.pop())

    def accept_save(self, result, *, project=None):
        self.guard()
        self.path, self.saved_sha256 = Path(result['path']), result['sha256']
        self.saved_project_sha256 = sha256(subtitles._bytes(
            self.project if project is None else project)).hexdigest()

    def accept_open(self, path, result):
        self.guard()
        project, digest = result
        subtitles.validate_project(project)
        self.project, self.path, self.saved_sha256 = deepcopy(project), Path(path), digest
        # Disk bytes bind overwrite permission; semantic project bytes track
        # edits. BOM, key order and indentation must not create phantom edits.
        self.saved_project_sha256 = sha256(subtitles._bytes(project)).hexdigest()
        self.undo_stack.clear()
        self.redo_stack.clear()


class SubtitleDialog:
    def __init__(self, parent, project, *, frame, private_root, guard=lambda: None):
        import wx
        self.wx, self.frame, self.guard = wx, frame, guard
        self.t = dialog_translator(frame, _UK)
        self.controller = SubtitleController(project, private_root=private_root, guard=guard)
        self.index, self.page_start = -1, 0
        self.dialog = wx.Dialog(parent, title=self.t('Timed subtitle editor'), size=(900, 750),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(self.t('Timed subtitle editor'))
        self.fields, self.buttons = {}, {}
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=self.controls,
                report=self.report, close=lambda: self.dialog.EndModal(wx.ID_CLOSE))
            self._bind()
            self.refresh()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx, dialog, t = self.wx, self.dialog, self.t
        layout = wx.BoxSizer(wx.VERTICAL)
        help_text = wx.StaticText(dialog, label=t('Edit a separate timed copy. Add speaker labels manually or with the local model. Save the project to continue later.'))
        help_text.Wrap(850)
        layout.Add(help_text, 0, wx.EXPAND | wx.ALL, 6)
        self.cues = wx.ListBox(dialog, style=wx.LB_SINGLE, size=(-1, 150))
        self.cues.SetName(t('Timed subtitle cues'))
        layout.Add(self.cues, 1, wx.EXPAND | wx.ALL, 5)
        for key, label in (
                ('start', 'Start time, hours:minutes:seconds.milliseconds'),
                ('end', 'End time, hours:minutes:seconds.milliseconds'),
                ('speakers', 'Speaker labels, separated by semicolons; optional'),
                ('text', 'Subtitle text'), ('find', 'Find text or speaker')):
            layout.Add(wx.StaticText(dialog, label=t(label)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
            field = wx.TextCtrl(dialog, style=wx.TE_MULTILINE if key == 'text' else 0,
                                size=(-1, 100 if key == 'text' else -1))
            field.SetName(t(label))
            field.SetMaxLength(65536 if key == 'text' else 2048 if key == 'speakers' else 1024 if key == 'find' else 16)
            self.fields[key] = field
            layout.Add(field, 1 if key == 'text' else 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        self.status = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 60))
        self.status.SetName(t('Subtitle editor status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 5)
        row = wx.WrapSizer(wx.HORIZONTAL)
        for key, label in (('apply', '&Apply cue'), ('split', 'Split cue &here...'),
                ('merge', 'Mer&ge next cue'), ('undo', '&Undo'), ('redo', '&Redo'),
                ('find', '&Find next'), ('find_previous', 'Find &backward'),
                ('previous', '&Previous cues'), ('next', '&Next cues'),
                ('save', '&Save project...'), ('copy', 'Save a &copy...'),
                ('open', '&Open project...'), ('import', '&Import speaker intervals...'),
                ('detect', '&Detect speakers...'),
                ('export', '&Export edited formats...'), ('stop', 'S&top operation'), ('close', 'C&lose')):
            button = wx.Button(dialog, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=t(label))
            button.SetName(accessible_caption(t(label)))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        wx = self.wx
        handlers = dict(apply=self.apply, split=self.split, merge=self.merge,
            undo=self.undo, redo=self.redo, find=self.find,
            find_previous=lambda event: self.find(backwards=True),
            previous=lambda event: self.page(-1), next=lambda event: self.page(1),
            save=self.save, copy=lambda event: self.save(copy=True), open=self.open,
            import_=self.import_speakers, detect=self.detect_speakers, export=self.export,
            stop=lambda event: self.session.stop(), close=self.close)
        handlers['import'] = handlers.pop('import_')
        for key, handler in handlers.items():
            self.buttons[key].Bind(wx.EVT_BUTTON, handler)
        self.cues.Bind(wx.EVT_LISTBOX, self.select)
        self.dialog.Bind(wx.EVT_CLOSE, self.close)
        self.dialog.Bind(wx.EVT_CHAR_HOOK, self.keyboard)
        for key in ('start', 'end', 'speakers', 'text'):
            self.fields[key].Bind(wx.EVT_TEXT, lambda event: self.controls())

    def report(self, message):
        if not self.session.closed:
            self.status.ChangeValue(str(message))
            self.status.SetInsertionPoint(0)

    def controls(self):
        if not hasattr(self, 'session') or self.session.closed:
            return
        idle = not self.session.busy and self.session.current()
        self.cues.Enable(idle)
        for key, field in self.fields.items():
            field.Enable(idle and (key == 'find' or self.index >= 0))
        for key, button in self.buttons.items():
            if key not in ('close', 'stop'):
                button.Enable(idle)
        self.buttons['apply'].Enable(idle and self.index >= 0)
        self.buttons['split'].Enable(idle and self.index >= 0)
        self.buttons['merge'].Enable(idle and 0 <= self.index < len(self.controller.project['cues']) - 1)
        self.buttons['undo'].Enable(idle and (bool(self.controller.undo_stack) or self._pending_fields()))
        self.buttons['redo'].Enable(idle and bool(self.controller.redo_stack))
        self.buttons['previous'].Enable(idle and self.page_start > 0)
        self.buttons['next'].Enable(idle and self.page_start + PAGE_SIZE < len(self.controller.project['cues']))
        self.buttons['stop'].Enable(self.session.busy and not self.session.cancel.is_set())

    def _caption(self, index):
        cue = self.controller.project['cues'][index]
        labels = '; '.join(cue['speakers'])
        return (f'{index + 1}. {subtitles.timestamp(cue["start_ms"])} — '
                f'{subtitles.timestamp(cue["end_ms"])} — ' + (labels + ' — ' if labels else '')
                + ' '.join(cue['text'].split())[:160])

    def refresh(self):
        count = len(self.controller.project['cues'])
        self.index = max(0, min(self.index, count - 1)) if count else -1
        self.page_start = max(0, self.index) // PAGE_SIZE * PAGE_SIZE
        self.cues.SetItems([self._caption(i) for i in range(self.page_start, min(count, self.page_start + PAGE_SIZE))])
        if count:
            self.cues.SetSelection(self.index - self.page_start)
            self._load_fields()
        else:
            self.index = -1
            for key in ('start', 'end', 'speakers', 'text'):
                self.fields[key].ChangeValue('')
        self.controls()

    def _pending_fields(self):
        if not 0 <= self.index < len(self.controller.project['cues']):
            return False
        cue = self.controller.project['cues'][self.index]
        expected = dict(start=subtitles.timestamp(cue['start_ms']), end=subtitles.timestamp(cue['end_ms']),
                        speakers='; '.join(cue['speakers']), text=cue['text'])
        return any(self.fields[key].GetValue().replace('\r\n', '\n').replace('\r', '\n') != value
                   for key, value in expected.items())

    def _load_fields(self):
        cue = self.controller.project['cues'][self.index]
        for key, value in (('start', subtitles.timestamp(cue['start_ms'])),
                           ('end', subtitles.timestamp(cue['end_ms'])),
                           ('speakers', '; '.join(cue['speakers'])), ('text', cue['text'])):
            self.fields[key].ChangeValue(value)
        self.report(self.t('Cue {number} of {total}.', number=self.index + 1,
                           total=len(self.controller.project['cues'])))

    def _apply(self):
        self.guard()
        if self.index >= 0 and self._pending_fields():
            self.controller.revise(self.index, **{key: self.fields[key].GetValue()
                for key in ('start', 'end', 'speakers', 'text')})
            self.cues.SetString(self.index - self.page_start, self._caption(self.index))
            self._load_fields()
        self.controls()

    def apply(self, event=None):
        if self.session.busy:
            return
        try:
            self._apply()
            self.report(self.t('Cue updated.'))
        except Exception as exc:
            self.report(_error_text(exc))

    def split(self, event=None):
        if self.session.busy:
            return
        try:
            self.guard()
            if self.index < 0:
                raise ValueError(self.t('Choose a subtitle cue first.'))
            fields = {key: self.fields[key].GetValue() for key in ('start', 'end', 'speakers', 'text')}
            # wx positions on Windows are not Python Unicode indexes. Reading
            # the native prefix keeps non-BMP characters and CRLF offsets exact.
            field = self.fields['text']
            prefix = field.GetRange(0, field.GetInsertionPoint()).replace('\r\n', '\n').replace('\r', '\n')
            draft = self.controller._draft(self.index, fields)
            cue = draft['cues'][self.index]
            from .research_actions import NativeDialogs
            at = NativeDialogs().text(self.dialog, self.t('Split subtitle cue'),
                self.t('Time of the split, hours:minutes:seconds.milliseconds'),
                value=subtitles.timestamp((cue['start_ms'] + cue['end_ms']) // 2))
            if at is None:
                return
            self.index = self.controller.split(self.index, at=at, text_index=len(prefix), fields=fields)
            self.refresh()
            self.fields['text'].SetFocus()
            self.report(self.t('Cue split. The second part is selected.'))
        except Exception as exc:
            self.report(_error_text(exc))

    def merge(self, event=None):
        if self.session.busy:
            return
        try:
            self.controller.merge(self.index, fields={key: self.fields[key].GetValue()
                for key in ('start', 'end', 'speakers', 'text')})
            self.refresh()
            self.fields['text'].SetFocus()
            self.report(self.t('Merged with the next cue.'))
        except Exception as exc:
            self.report(_error_text(exc))

    def select(self, event=None):
        # A queued native selection must not apply a draft while an operation
        # owns the current snapshot. Restore the authoritative selection.
        if self.session.busy:
            self.cues.SetSelection(self.index - self.page_start if self.index >= 0 else -1)
            return
        selected = self.cues.GetSelection()
        if selected >= 0:
            selected += self.page_start
        try:
            self._apply()
            self.index = selected
            if selected >= 0:
                self._load_fields()
            # ChangeValue does not dispatch EVT_TEXT; refresh availability
            # using the new selection, not the previously applied cue.
            self.controls()
        except Exception as exc:
            self.cues.SetSelection(self.index - self.page_start)
            self.report(_error_text(exc))

    def page(self, direction):
        if self.session.busy:
            return
        try:
            self._apply()
            count = len(self.controller.project['cues'])
            if count:
                self.index = max(0, min(self.page_start + direction * PAGE_SIZE, count - 1))
                self.refresh()
                self.cues.SetFocus()
        except Exception as exc:
            self.report(_error_text(exc))

    def undo(self, event=None):
        if self.session.busy:
            return
        try:
            if self._pending_fields():
                try:
                    self._apply()
                except ValueError:
                    # Explicit Undo must also escape an invalid draft. The
                    # last valid project and its history remain untouched.
                    self._load_fields()
                    self.controls()
                    self.report(self.t('Unapplied cue edits discarded.'))
                    return
            self.controller.undo()
            self.refresh()
            self.report(self.t('Previous edit restored.'))
        except Exception as exc:
            self.report(_error_text(exc))

    def redo(self, event=None):
        if self.session.busy:
            return
        try:
            self._apply()
            self.controller.redo()
            self.refresh()
            self.report(self.t('Edit reapplied.'))
        except Exception as exc:
            self.report(_error_text(exc))

    def find(self, event=None, *, backwards=False):
        if self.session.busy:
            return
        try:
            self._apply()
            index = subtitles.find_cue(self.controller.project, self.fields['find'].GetValue(),
                                       after=self.index, backwards=backwards)
            if index is None:
                self.report(self.t('No matching cue.'))
            else:
                self.index = index
                self.refresh()
                self.cues.SetFocus()
        except Exception as exc:
            self.report(_error_text(exc))

    def keyboard(self, event):
        wx = self.wx
        if not self.session.busy and event.ControlDown():
            key = event.GetKeyCode()
            if key == ord('S'):
                self.save()
                return
            if key == ord('F'):
                self.fields['find'].SetFocus()
                return
        if not self.session.busy and event.GetKeyCode() == wx.WXK_F3:
            self.find(backwards=event.ShiftDown())
            return
        event.Skip()

    def _file(self, title, *, saving=False):
        wx = self.wx
        picker = wx.FileDialog(self.dialog, self.t(title), wildcard='JSON files (*.json)|*.json',
            defaultFile='subtitle-project.json' if saving else '',
            style=wx.FD_SAVE if saving else wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            return Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK else None
        finally:
            picker.Destroy()

    def save(self, event=None, *, copy=False):
        if self.session.busy:
            return
        try:
            self._apply()
            controller = self.controller
            path = None if copy else controller.path
            digest = None if copy else controller.saved_sha256
            if path is None:
                path = self._file('Save subtitle project', saving=True)
            if path is None:
                return
            project = deepcopy(controller.project)
            def saved(result):
                controller.accept_save(result, project=project)
                self.report(self.t('Saved: {path}', path=result['path']) + (' ' + result['cleanup_warning'] if result['cleanup_warning'] else ''))
            self.session.submit(self.t('Saving subtitle project'), lambda: subtitles.save_project(project, path,
                private_root=controller.private_root, expected_sha256=digest, cancelled=self.session.stopped), saved, kind='save')
        except Exception as exc:
            self.report(_error_text(exc))

    def _discard(self):
        if not self._pending_fields() and not self.controller.dirty:
            return True
        wx = self.wx
        return wx.MessageBox(self.t('Discard unsaved edits?'), self.t('Unsaved subtitle edits'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self.dialog) == wx.YES

    def open(self, event=None):
        session, controller, frame, window = self.session, self.controller, self.frame, self.dialog
        if (session.busy or not session.current() or session.close_requested
                or getattr(frame, 'working', False) or getattr(self, '_open_request', None) is not None):
            return
        request = self._open_request = object()
        generation, stop, guard = session.generation, session.cancel, self.guard
        private_root, project_object = controller.private_root, controller.project
        saved = (controller.path, controller.saved_sha256, controller.saved_project_sha256)
        selection = (self.index, self.page_start)
        project = draft = None
        stop.clear()  # A new explicit Open may follow an acknowledged Stop.

        def same_review(*, reviewed=True):
            return (self.session is session and self.controller is controller and self.frame is frame
                    and self.dialog is window and self.guard is guard and session.cancel is stop
                    and controller.private_root == private_root and session.current()
                    and not session.close_requested and controller.project is project_object
                    and (not reviewed or project is None or controller.project == project)
                    and (controller.path, controller.saved_sha256, controller.saved_project_sha256) == saved)

        def reviewed_current(*, reviewed=True):
            if not same_review(reviewed=reviewed):
                return False
            try:
                guard()
            except Exception:
                return False
            return same_review(reviewed=reviewed)

        def visible_current():
            if not reviewed_current():
                return False
            try:
                deleted = getattr(window, 'IsBeingDeleted', None)
                if not window or (callable(deleted) and deleted()):
                    return False
                fields = tuple(self.fields[key].GetValue() for key in ('start', 'end', 'speakers', 'text'))
                return ((self.index, self.page_start) == selection and (draft is None or fields == draft)
                        and reviewed_current())
            except (RuntimeError, ReferenceError):
                return False

        def modal_current():
            return (getattr(self, '_open_request', None) is request and visible_current()
                    and not session.busy and not getattr(frame, 'working', False)
                    and not stop.is_set() and session.generation == generation)

        # The worker polls frequently while parsing/validating a large project.
        # Full snapshot comparison belongs at admission and GUI delivery, not
        # on every decoded chunk or cue. No native controls are read by the worker.
        def worker_current(*, reviewed=True):
            return session.generation == generation + 1 and reviewed_current(reviewed=reviewed)

        def delivery_current():
            return (worker_current() and visible_current() and not getattr(frame, 'working', False)
                    and worker_current())

        try:
            project = deepcopy(project_object)
            draft = tuple(self.fields[key].GetValue() for key in ('start', 'end', 'speakers', 'text'))
            if not modal_current() or not self._discard() or not modal_current():
                return
            path = self._file('Open subtitle project')
            if path is None or not modal_current():
                return

            def opened(result):
                if not delivery_current():
                    return
                if session.stopped():
                    self.report(_error_text(InterruptedError(), session.t))
                    return
                controller.accept_open(path, result)
                self.refresh()
                self.report(self.t('Opened saved project. Source identities are retained; no engine was started.'))

            session.submit(self.t('Opening subtitle project'),
                lambda: subtitles.load_project(path, cancelled=lambda: session.stopped()
                                               or not worker_current(reviewed=False)),
                opened, kind='open', still_current=worker_current, delivery_current=delivery_current)
        except Exception as exc:
            if modal_current():
                self.report(_error_text(exc))
        finally:
            if getattr(self, '_open_request', None) is request:
                self._open_request = None

    def import_speakers(self, event=None):
        if self.session.busy:
            return
        try:
            self._apply()
            path = self._file('Open media-bound speaker observation')
            if path is None:
                return
            project = deepcopy(self.controller.project)
            def applied(result):
                self.controller.replace(result)
                self.refresh()
                self.report(self.t('Imported speaker intervals. Review cues containing multiple labels against the recording.'))
            self.session.submit(self.t('Importing speaker intervals'),
                lambda: subtitles.import_speakers(project, path, cancelled=self.session.stopped), applied, kind='import')
        except Exception as exc:
            self.report(_error_text(exc))

    def detect_speakers(self, event=None):
        if self.session.busy:
            return
        try:
            self._apply()
            self.guard()
            from .transcription_diarization import detect_speakers
            captured = deepcopy(self.controller.project)
            result = detect_speakers(self.dialog, deepcopy(captured),
                frame=self.frame, private_root=self.controller.private_root, guard=self.guard)
            self.guard()
            if result is not None:
                if self.controller.project != captured or self._pending_fields():
                    raise ValueError(self.t('The subtitle project changed while speaker detection was open. Keep the current edits and run detection again.'))
                subtitles.validate_project(result)
                if result['id'] != captured['id'] or result['source'] != captured['source']:
                    raise ValueError(self.t('The speaker result belongs to a different subtitle project.'))
                self.controller.replace(result)
                self.refresh()
                self.report(self.t('Speaker labels added. Review them against the recording; Undo restores the previous labels.'))
                self.cues.SetFocus()
        except Exception as exc:
            self.report(_error_text(exc))

    def export(self, event=None):
        session, controller, frame, window = self.session, self.controller, self.frame, self.dialog
        if (session.busy or not session.current() or session.close_requested
                or getattr(self, '_export_request', None) is not None):
            return
        request = self._export_request = object()
        generation, private_root, guard, stop = session.generation, controller.private_root, self.guard, session.cancel
        project_object = project = None
        # A new explicit export may follow a previously cancelled operation.
        stop.clear()

        def current(*, reviewed=True):
            if (self.session is not session or self.controller is not controller or self.frame is not frame
                    or self.dialog is not window or self.guard is not guard or session.cancel is not stop
                    or controller.private_root != private_root or not session.current()):
                return False
            if project is not None and (controller.project is not project_object
                                        or reviewed and controller.project != project):
                return False
            try:
                guard()
                return True
            except Exception:
                return False

        def visible_current():
            if session.close_requested or not current():
                return False
            try:
                deleted = getattr(window, 'IsBeingDeleted', None)
                return bool(window) and (not callable(deleted) or not deleted())
            except (RuntimeError, ReferenceError):
                return False

        def modal_current():
            return (getattr(self, '_export_request', None) is request and visible_current()
                    and not session.busy and not getattr(frame, 'working', False) and not stop.is_set()
                    and session.generation == generation
                    and (project is None or not self._pending_fields()) and current())

        def worker_current():
            return current() and session.generation == generation + 1

        def delivery_current():
            return (worker_current() and visible_current() and not getattr(frame, 'working', False)
                    and not self._pending_fields() and worker_current() and visible_current())

        try:
            self._apply()
            if not modal_current():
                return
            project_object = controller.project
            project = deepcopy(project_object)
            # The native command always exports all four formats.
            subtitles.require_webvtt_timing(project)
            wx = self.wx
            picker = wx.DirDialog(window, self.t('Choose a parent folder for a new edited export'),
                                  style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
            try:
                if not modal_current():
                    return
                accepted = picker.ShowModal()
                if not modal_current() or accepted != wx.ID_OK:
                    return
                parent = Path(picker.GetPath())
                if not modal_current():
                    return
            finally:
                picker.Destroy()
            if not modal_current():
                return
            from .research_actions import NativeDialogs
            dialogs = NativeDialogs()
            if not modal_current():
                return
            name = dialogs.text(window, self.t('Export edited subtitles'),
                self.t('Name of the new export folder'), value='edited-transcript-' + project['id'][:8])
            if not modal_current() or name is None:
                return
            subtitles.filename_component(name)
            def run():
                from ..transcription_exports import PublishedExportError
                try:
                    return subtitles.export_project(project, parent / name,
                        private_root=private_root,
                        # The immutable copy is exported. Public controller edits
                        # replace its project object, so per-cue cancellation can
                        # stay cheap; full bytes are checked at admission/delivery.
                        cancelled=lambda: session.stopped() or not current(reviewed=False))
                except PublishedExportError as exc:
                    return dict(path=str(exc.destination), directory_sync_pending=True)
            def exported(result):
                if not delivery_current():
                    return
                text = ('Published to {path}; directory synchronization could not be confirmed. Keep the folder.'
                        if result.get('directory_sync_pending') else 'Exported {files} files to {path}.')
                self.report(self.t(text, **result))
            session.submit(self.t('Exporting edited subtitles'), run, exported, kind='export',
                           still_current=worker_current, delivery_current=delivery_current)
        except subtitles.WebVttTimingError as exc:
            if modal_current():
                self.report(self.t('WebVTT cue {cue_id} has zero duration. Correct its timing before export.',
                                   cue_id=exc.cue_id))
        except Exception as exc:
            if modal_current():
                self.report(_error_text(exc))
        finally:
            if getattr(self, '_export_request', None) is request:
                self._export_request = None

    def close(self, event=None):
        if self.session.busy:
            # Stop first and keep the editor alive so completed saves are not lost.
            self.session.stop()
            if event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
                event.Veto()
            return
        try:
            if not self._discard():
                if event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
                    event.Veto()
                return
        except Exception as exc:
            self.report(_error_text(exc))
            if event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
                event.Veto()
            return
        self.session.request_close()

    def show(self, *, on_ready=None):
        try:
            if on_ready is not None:
                self.wx.CallAfter(on_ready, self)
            self.cues.SetFocus()
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def open_subtitle_editor(parent, project, *, frame, private_root, guard=lambda: None, on_ready=None):
    return SubtitleDialog(parent, project, frame=frame, private_root=private_root, guard=guard).show(on_ready=on_ready)
