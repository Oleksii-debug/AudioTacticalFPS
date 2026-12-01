"""Explicit legacy-queue review on the current Studio worker and native controls."""
from pathlib import Path

from ..audio import legacy_playlist as service
from .studio_dialog_language import accessible_caption, dialog_translator


_LABELS = {
    'Review previous playback queue': 'Перевірка попередньої черги відтворення',
    'Previous playback queue review': 'Опис попередньої черги відтворення',
    '&Import as new project': 'Імпортувати як новий проєкт (&I)',
    '&Cancel queue import': 'Скасувати імпорт черги (&C)',
    'Import previous playback queue': 'Імпортувати попередню чергу відтворення',
    'Listing preserved playback queues': 'Пошук збережених черг відтворення',
    'Choose a canonical library folder…': 'Вибрати папку канонічної бібліотеки…',
    'Choose preserved queue data. This does not select an output device or start playback.':
        'Виберіть збережені дані черги. Це не вибирає пристрій виведення і не запускає відтворення.',
    'Saved canonical queue in this library': 'Збережена канонічна черга в цій бібліотеці',
    'Restored queue — archive {identity}': 'Відновлена черга — архів {identity}',
    'Choose one listed queue or a canonical library folder.': 'Виберіть чергу зі списку або папку канонічної бібліотеки.',
    'Choose the canonical library containing the saved queue': 'Виберіть канонічну бібліотеку зі збереженою чергою',
    'Unsupported historical queue source.': 'Непідтримуване джерело попередньої черги.',
    'Verifying original queue recordings': 'Перевірка оригінальних записів черги',
    'Importing the reviewed queue as a new project': 'Імпорт перевіреної черги як нового проєкту',
    'The current library or project changed during queue review.': 'Поточна бібліотека або проєкт змінилися під час перевірки черги.',
    'Historical queue import cancelled.': 'Імпорт попередньої черги скасовано.',
    'none': 'немає',
    'Import {count} recordings in their saved order ({amount:,} bytes) as a new library audio project.\n'
    'Saved selection: {selected}; historical PCM frame: {frame}.\n'
    'The exact old queue, labels, controls and device declaration are retained as provenance. '
    'Current controls use their defaults. Select a current output and choose Play or Resume '
    'separately; this action starts no playback.':
        'Імпортувати записи ({count}) у збереженому порядку ({amount:,} байтів) як новий аудіопроєкт бібліотеки.\n'
        'Збережений вибір: {selected}; попередній кадр PCM: {frame}.\n'
        'Точна попередня черга, підписи, параметри керування й опис пристрою зберігаються як дані походження. '
        'Поточні параметри мають типові значення. Окремо виберіть поточний пристрій виведення та команду '
        '«Відтворити» або «Продовжити»; ця дія не запускає відтворення.',
    'Playback queue saved as library project {project_id}. Its original metadata remains preserved; the import did not start playback. ':
        'Чергу відтворення збережено як проєкт бібліотеки {project_id}. Початкові метадані збережено; імпорт не запускав відтворення. ',
    'Final durability was not acknowledged. Reopen and verify this existing project before continuing. ':
        'Остаточну надійність запису не підтверджено. Повторно відкрийте й перевірте цей наявний проєкт, перш ніж продовжувати. ',
    'The current library changed, so the project was not opened here.':
        'Поточний контекст змінився, тому проєкт тут не відкрито.',
    'Choose Restore saved queue, a current output, and explicit Play or Resume.':
        'Виберіть «Відновити збережену чергу», поточний пристрій виведення та явно «Відтворити» або «Продовжити».',
    'The saved project was not opened. Open and verify this existing project; do not import it again.':
        'Збережений проєкт не відкрито. Відкрийте й перевірте наявний проєкт; не імпортуйте його повторно.',
    'Opening or refreshing the saved project failed: {error}. ':
        'Не вдалося відкрити або оновити представлення збереженого проєкту: {error}. ',
    'The saved project is not ready in this window. Open and verify this existing project; do not import it again.':
        'Збережений проєкт не готовий у цьому вікні. Відкрийте й перевірте наявний проєкт; не імпортуйте його повторно.',
    'The imported queue was published; a later cleanup or durability step failed. '
    'Reopen the existing project instead of importing it again.':
        'Імпортовану чергу опубліковано; пізніший етап очищення або підтвердження надійності не вдався. '
        'Повторно відкрийте наявний проєкт замість повторного імпорту.',
}


def review_dialog(wx, parent, description):
    """Named native controls keep a long review readable and keyboard reachable."""
    tr = dialog_translator(parent, _LABELS)
    dialog = wx.Dialog(parent, title=tr('Review previous playback queue'),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    text = wx.TextCtrl(dialog, value=description,
                       style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP)
    text.SetName(tr('Previous playback queue review'))
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 12)
    buttons = wx.StdDialogButtonSizer()
    accept_label = tr('&Import as new project')
    accept = wx.Button(dialog, wx.ID_OK, accept_label)
    accept.SetName(accessible_caption(accept_label))
    cancel_label = tr('&Cancel queue import')
    cancel = wx.Button(dialog, wx.ID_CANCEL, cancel_label)
    cancel.SetName(accessible_caption(cancel_label))
    buttons.AddButton(accept)
    buttons.AddButton(cancel)
    buttons.Realize()
    layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 12)
    dialog.SetSizer(layout)
    dialog.SetSize(dialog.FromDIP((640, 380)))
    dialog.SetMinSize(dialog.FromDIP((400, 260)))
    dialog.CentreOnParent()
    cancel.SetDefault()
    text.SetFocus()
    return dialog


class LegacyQueueAction:
    def __init__(self, owner):
        self.owner = owner
        self.last_result = None
        self.trigger = None
        self._translate = dialog_translator(getattr(owner, 'parent', None), _LABELS)

    def _translator(self):
        return self._translate

    def _return_focus(self, token):
        if self._current(token) and not self.owner.busy and self.trigger is not None:
            self.trigger.SetFocus()

    def _token(self):
        owner = self.owner
        return (owner.controller, owner.controller.project_id, owner.controller.project_path,
                getattr(getattr(owner, 'parent', None), 'library', None),
                Path(owner.controller.private_root))

    def _current(self, token):
        return not self.owner.closed and self._token() == token

    def _ready(self, token):
        return self._current(token) and not self.owner.cancelled.is_set()

    def _cancelled(self, token):
        if not self._current(token):
            raise InterruptedError(self._translator()('The current library or project changed during queue review.'))
        return self.owner.cancelled.is_set()

    def _admit(self, token, action):
        if self._cancelled(token):
            raise InterruptedError(self._translator()('Historical queue import cancelled.'))
        return action()

    def start(self, event=None):
        owner = self.owner
        if owner.closed or owner.busy:
            return False
        token = self._token()
        return owner._run(self._translator()('Listing preserved playback queues'),
            lambda: self._admit(token, lambda: service.sources(token[4], cancelled=lambda: self._cancelled(token))),
            lambda choices: self._choose(token, choices), stop_playback=False)

    def _choose(self, token, choices):
        if not self._ready(token):
            self._return_focus(token)
            return
        wx, owner = self.owner.wx, self.owner
        tr = self._translator()
        labels = [tr('Restored queue — archive {identity}', identity=row.identity[:12])
                  if row.kind == 'archive' else tr(row.label) for row in choices]
        labels.append(tr('Choose a canonical library folder…'))
        chooser = wx.SingleChoiceDialog(owner.dialog,
            tr('Choose preserved queue data. This does not select an output device or start playback.'),
            tr('Import previous playback queue'), labels)
        try:
            accepted = chooser.ShowModal() == wx.ID_OK
            selected = chooser.GetSelection() if accepted else None
        finally:
            chooser.Destroy()
        if not accepted:
            self._return_focus(token)
            return
        if not self._ready(token):
            self._return_focus(token)
            return
        if type(selected) is not int or not 0 <= selected <= len(choices):
            raise ValueError(tr('Choose one listed queue or a canonical library folder.'))
        options = dict(voice=owner.controller.voice, language=owner.controller.language,
                       cancelled=lambda: self._cancelled(token))
        if selected == len(choices):
            dialog = wx.DirDialog(owner.dialog, tr('Choose the canonical library containing the saved queue'),
                                  style=wx.DD_DIR_MUST_EXIST)
            try:
                accepted = dialog.ShowModal() == wx.ID_OK
                root = Path(dialog.GetPath()) if accepted else None
            finally:
                dialog.Destroy()
            if not accepted:
                self._return_focus(token)
                return
            if not self._ready(token):
                self._return_focus(token)
                return
            action = lambda: service.review_root(token[4], root, **options)
        else:
            choice = choices[selected]
            if choice.kind == 'archive':
                action = lambda: service.review_archive(token[4], choice.identity, **options)
            elif choice.kind == 'current-root':
                action = lambda: service.review_root(token[4], token[4], **options)
            else:
                raise ValueError(tr('Unsupported historical queue source.'))
        owner._run(tr('Verifying original queue recordings'), lambda: self._admit(token, action),
                   lambda review: self._confirm(token, review), stop_playback=False)

    def _confirm(self, token, review):
        if not self._ready(token):
            self._return_focus(token)
            return
        wx, owner = self.owner.wx, self.owner
        tr = self._translator()
        description = review.description(translate=tr)
        dialog = review_dialog(wx, owner.dialog, description)
        try:
            accepted = dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()
        if not accepted:
            self._return_focus(token)
            return
        if not self._ready(token):
            self._return_focus(token)
            return
        receipt = []

        def importing():
            try:
                result = self._admit(token, lambda: service.import_reviewed(
                    review, cancelled=lambda: self._cancelled(token)))
            except service.QueueImportCommittedError as error:
                self.last_result = error.result
                receipt.append(error.result)
                raise
            # Keep the committed ID even when the owning window suppresses its
            # stale result callback after a close or library change.
            self.last_result = result
            receipt.append(result)
            return result
        owner._run(tr('Importing the reviewed queue as a new project'), importing,
            lambda result: self._complete(token, result),
            failed=lambda error: self._failed(token, error, receipt[0] if receipt else None))

    def _failed(self, token, error, receipt=None):
        if isinstance(error, service.QueueImportCommittedError):
            receipt = error.result
        if receipt is not None:
            self._complete(token, receipt, open_project=False, notice=self._translator()(str(error)))

    def _report_stale(self, message):
        report = getattr(getattr(self.owner, 'parent', None), 'report', None)
        if callable(report):
            report(message + self._translator()('The current library changed, so the project was not opened here.'))

    def _complete(self, token, result, *, open_project=True, notice=''):
        # A committed identity survives a stale UI/library or a later reopen
        # failure. It is never converted into an instruction to import again.
        self.last_result = result
        tr = self._translator()
        message = tr('Playback queue saved as library project {project_id}. Its original metadata remains preserved; the import did not start playback. ',
                     project_id=result.project_id)
        if not result.durability_confirmed:
            message += tr('Final durability was not acknowledged. Reopen and verify this existing project before continuing. ')
        if result.warning:
            message += result.warning + ' '
        if notice:
            message += notice + ' '
        if not self._current(token):
            self._report_stale(message)
            return
        owner = self.owner
        opened = False
        reopen_failed = False
        try:
            if open_project and result.durability_confirmed and self._ready(token) and owner._unsaved():
                if not self._current(token):
                    self._report_stale(message)
                    return
                if self._ready(token) and owner._stop_for_project_change():
                    if not self._current(token):
                        self._report_stale(message)
                        return
                    if self._ready(token):
                        owner.controller.open(result.project_path)
                        owner._refresh_text()
                        owner.plan_text.ChangeValue('')
                        opened = True
        except Exception as error:
            reopen_failed = True
            message += tr('Opening or refreshing the saved project failed: {error}. ', error=str(error))
        if owner.closed or self._token()[3:] != token[3:]:
            self._report_stale(message)
            return
        if opened:
            instruction = 'Choose Restore saved queue, a current output, and explicit Play or Resume.'
        elif reopen_failed:
            instruction = 'The saved project is not ready in this window. Open and verify this existing project; do not import it again.'
        else:
            instruction = 'The saved project was not opened. Open and verify this existing project; do not import it again.'
        owner._message(message + tr(instruction), focus=True)


def install_legacy_queue_controls(owner, page, layout):
    action = LegacyQueueAction(owner)
    row = owner.wx.WrapSizer(owner.wx.HORIZONTAL)
    action.trigger = owner._button(page, row, action._translator()('Import previous playback queue'), action.start)
    layout.Add(row, 0, owner.wx.ALL, 5)
    owner.legacy_queue_action = action
    return action
