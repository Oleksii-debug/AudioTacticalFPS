"""Explicit keep-both snapshot collections and ordinary member opening."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from ..sync.collection import (CollectionPublishedError, MergeReview, SnapshotSource,
                              open_collection, selected_member)
from .portable_sync import InputError, NativeSyncDialogs, _Secret, _failure, _path, _text, _token
from .studio_dialog_language import dialog_translator

_UK = {
    'Merge verified snapshots': 'Об’єднати перевірені знімки',
    'First snapshot folder': 'Папка першого знімка',
    'Second snapshot folder': 'Папка другого знімка',
    'First independently obtained transfer code': 'Окремо отриманий код першого знімка',
    'Second independently obtained transfer code': 'Окремо отриманий код другого знімка',
    'New collection folder (must not exist)': 'Нова папка колекції (не повинна існувати)',
    'Choose first snapshot folder…': 'Вибрати папку першого знімка…',
    'Choose second snapshot folder…': 'Вибрати папку другого знімка…',
    'Choose collection parent folder…': 'Вибрати батьківську папку колекції…',
    'Verify both snapshots': 'Перевірити обидва знімки',
    'Keep both separate histories for every shared library identity': 'Зберегти обидві окремі історії для кожного спільного ідентифікатора бібліотеки',
    'Create collection…': 'Створити колекцію…',
    'Open collection…': 'Відкрити колекцію…',
    'Cancel operation': 'Скасувати операцію',
    'Close': 'Закрити',
    'Verified libraries and conflicts': 'Перевірені бібліотеки та конфлікти',
    'Snapshot merge status': 'Стан об’єднання знімків',
    'Verify two independently obtained codes. Originals stay unchanged.': 'Перевірте два окремо отримані коди. Оригінали залишаться незмінними.',
    'This creates one collection of separately usable complete histories. It does not combine individual records or change citation identities.': 'Буде створено одну колекцію окремих робочих бібліотек із повними історіями. Окремі записи не зливаються, ідентифікатори цитат не змінюються.',
    'Verifying both complete snapshots…': 'Перевіряються обидва повні знімки…',
    'Creating the reviewed collection…': 'Створюється переглянута колекція…',
    'The open data folder changed. Open this command again.': 'Відкрита папка даних змінилася. Відкрийте цю команду знову.',
    'Wait for this operation to finish or cancel it.': 'Дочекайтеся завершення цієї операції або скасуйте її.',
    'Inputs changed. Verify both snapshot codes again.': 'Вхідні дані змінилися. Перевірте обидва коди знімків знову.',
    'Operation cancelled. No collection was accepted.': 'Операцію скасовано. Колекцію не прийнято.',
    'Cancellation requested. Waiting for the safe stopping point…': 'Надіслано запит на скасування. Очікується безпечна точка зупинки…',
    'The operation failed. Check both codes, passwords and destination before retrying.': 'Операція не вдалася. Перед повтором перевірте обидва коди, паролі та папку призначення.',
    'Verified. Review both histories and explicitly keep both shared identities.': 'Перевірено. Перегляньте обидві історії та явно збережіть обидві версії спільних ідентифікаторів.',
    'Verify both snapshots before creating a collection.': 'Перед створенням колекції перевірте обидва знімки.',
    'Choose Keep both for shared identities, or cancel.': 'Виберіть збереження обох версій спільних ідентифікаторів або скасуйте.',
    'Confirm the reviewed collection and new destination.': 'Підтвердьте переглянуту колекцію та нову папку призначення.',
    'Collection created. Choose a member to open through the ordinary library window.': 'Колекцію створено. Виберіть її бібліотеку для відкриття у звичайному вікні.',
    'The collection exists, but final storage cleanup needs review. Inspect it before retrying.': 'Колекція існує, але завершення запису потребує перевірки. Огляньте її перед повтором.',
    'The data folder changed. Check the destination before retrying.': 'Папка даних змінилася. Перевірте папку призначення перед повтором.',
    'Create a new keep-both collection?': 'Створити нову колекцію зі збереженням обох історій?',
    'Keep both and create collection': 'Зберегти обидві та створити колекцію',
    'Create collection': 'Створити колекцію',
    'Cancel': 'Скасувати',
    'Open a collection member': 'Відкрити бібліотеку колекції',
    'Complete snapshot histories': 'Повні історії знімків',
    'Selected member and original library identities': 'Вибрана бібліотека та початкові ідентифікатори',
    'Open selected member': 'Відкрити вибрану бібліотеку',
    'Select one member explicitly. Its complete libraries open in the ordinary library window.': 'Явно виберіть одну бібліотеку. Усі її дані відкриються у звичайному вікні.',
    'The collection or selected member changed. Open the selector again.': 'Колекція або вибрана бібліотека змінилася. Відкрийте вибір знову.',
    'Collection destination': 'Папка призначення колекції',
    'Snapshot': 'Знімок',
    'Libraries': 'Бібліотеки',
    'Shared library identities': 'Спільні ідентифікатори бібліотек',
    'Different saved library content — keep both': 'Різний збережений вміст бібліотеки — зберегти обидва',
    'Same library database; complete snapshot state remains separate': 'База бібліотеки однакова; повний стан знімків залишається окремим',
    'No shared library identities.': 'Спільних ідентифікаторів бібліотек немає.',
    'Identical transfer codes are included once.': 'Однакові коди знімків включаються один раз.',
    'archived': 'архівна',
    'editions': 'видань',
    'saved quotations': 'збережених цитат',
    'Backup warnings': 'Застереження резервної копії',
}


def preview_text(review, tr=lambda value: value):
    lines = [tr('This creates one collection of separately usable complete histories. It does not combine individual records or change citation identities.')]
    if len(review.members) == 1:
        lines.append(tr('Identical transfer codes are included once.'))
    for number, member in enumerate(review.members, 1):
        lines.extend(('', f'{tr("Snapshot")} {number}: {_text(member.label)}',
                      member.token, f'SHA256: {member.backup_checksum}', tr('Libraries') + ':'))
        for library in member.libraries:
            archived = ' [' + tr('archived') + ']' if library.archived else ''
            lines.append(f'{_text(library.name)}{archived} | {_text(library.id)} | '
                         f'{library.editions} {tr("editions")}, {library.evidence} {tr("saved quotations")}')
        if member.warnings:
            lines.append(tr('Backup warnings') + ':')
            lines.extend(_text(value) for value in member.warnings)
    lines.extend(('', tr('Shared library identities') + ':'))
    for conflict in review.conflicts:
        description = ('Different saved library content — keep both' if conflict.database_content_differs
                       else 'Same library database; complete snapshot state remains separate')
        lines.append(f'{_text(conflict.workspace)}: {_text(conflict.first_name)} / {_text(conflict.second_name)}\n{tr(description)}')
    if not review.conflicts:
        lines.append(tr('No shared library identities.'))
    return '\n'.join(lines)


class SnapshotMergeController:
    def __init__(self, frame, view, *, service=None, dispatch=None, executor=None):
        from ..sync.service import SyncService
        self.frame, self.view, self.app = frame, view, frame.library
        self.identity = (self.app.root, self.app.database)
        self.service = service or SyncService(self.app)
        if dispatch is None:
            import wx
            dispatch = wx.CallAfter
        self.dispatch = dispatch
        self.executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix='snapshot-collection')
        self.cancel_event = Event()
        self.alive, self.running, self.closing = True, False, False
        self.epoch, self.review, self.result = 0, None, None

    def _same_scope(self):
        return (self.alive and not getattr(self.frame, '_closing', False)
                and self.frame.library is self.app and (self.app.root, self.app.database) == self.identity)

    def _ready(self):
        if not self._same_scope():
            raise InputError('The open data folder changed. Open this command again.')
        if self.running or self.closing:
            raise InputError('Wait for this operation to finish or cancel it.')

    def _stopped(self):
        return self.cancel_event.is_set() or not self._same_scope()

    def inputs_changed(self):
        if not self.alive:
            return
        self.epoch += 1
        self.review, self.result = None, None
        self.view.show_review(None)
        if self.running:
            self.cancel_event.set()
        self.view.report('Inputs changed. Verify both snapshot codes again.')

    def _run(self, kind, operation, passwords):
        self._ready()
        self.running = True
        self.cancel_event.clear()
        self.epoch += 1
        epoch = self.epoch
        secret = _Secret(passwords)
        passwords = None
        self.review, self.result = None, None
        self.view.show_review(None)
        self.view.set_busy(True)
        self.view.report('Verifying both complete snapshots…' if kind == 'preview'
                         else 'Creating the reviewed collection…', focus=True)

        def worker():
            credential = secret.take()
            try:
                if self._stopped() or self.epoch != epoch:
                    raise InterruptedError()
                return operation(credential), None
            except CollectionPublishedError as error:
                return error.receipt, 'published'
            except Exception as error:
                return None, 'cancelled' if self._stopped() or isinstance(error, InterruptedError) else 'failed'
            finally:
                credential = None
                secret.take()

        def done(future):
            try:
                result, error = future.result()
            except Exception:
                result, error = None, 'failed'
            try:
                self.dispatch(self._complete, epoch, kind, result, error)
            except RuntimeError:
                pass
        try:
            self.executor.submit(worker).add_done_callback(done)
        except Exception:
            secret.take()
            self._complete(epoch, kind, None, 'failed')

    def _complete(self, epoch, kind, value, error):
        self.running = False
        if not self.alive:
            return
        self.view.set_busy(False)
        if self.closing:
            self.view.close_window()
            return
        if not self._same_scope() or epoch != self.epoch:
            self.view.report('The data folder changed. Check the destination before retrying.', focus=True)
            return
        if error == 'cancelled' or (kind == 'preview' and self.cancel_event.is_set()):
            self.view.report('Operation cancelled. No collection was accepted.', focus=True)
            return
        if error == 'failed':
            self.view.report('The operation failed. Check both codes, passwords and destination before retrying.', focus=True)
            return
        if kind == 'preview' and type(value) is MergeReview:
            self.review = value
            self.view.show_review(value)
            self.view.report('Verified. Review both histories and explicitly keep both shared identities.', focus=True)
        elif kind == 'merge' and type(value) is dict and value.get('verified') is True:
            self.result = dict(value)
            self.view.show_result(value)
            self.view.report('The collection exists, but final storage cleanup needs review. Inspect it before retrying.'
                             if error == 'published' else
                             'Collection created. Choose a member to open through the ordinary library window.', focus=True)
        else:
            self.view.report('The operation failed. Check both codes, passwords and destination before retrying.', focus=True)

    def verify(self, source_values, *, passwords=None):
        self._run('preview', lambda secret: self.service.preview_merge(source_values,
            passwords=secret, cancelled=self._stopped, content_cancelled=self._stopped), passwords)

    def merge(self, destination, *, passwords=None, keep_both=False, confirmed=False):
        self._ready()
        if self.review is None:
            raise InputError('Verify both snapshots before creating a collection.')
        if self.review.conflicts and keep_both is not True:
            raise InputError('Choose Keep both for shared identities, or cancel.')
        if not confirmed:
            raise InputError('Confirm the reviewed collection and new destination.')
        review = self.review
        self._run('merge', lambda secret: self.service.merge_snapshots(review, destination,
            keep_both=keep_both, passwords=secret, cancelled=self._stopped,
            content_cancelled=self._stopped), passwords)

    def cancel(self):
        if self.alive and self.running:
            self.cancel_event.set()
            self.view.report('Cancellation requested. Waiting for the safe stopping point…', focus=True)

    def request_close(self):
        if self.running:
            self.closing = True
            self.cancel()
            return False
        return True

    def dispose(self):
        self.alive = False
        self.cancel_event.set()
        self.review, self.result = None, None
        self.executor.shutdown(wait=False, cancel_futures=False)


def confirm_collection(parent, message, *, two_members=True):
    import wx
    tr = dialog_translator(parent, _UK)
    dialog = wx.Dialog(parent, title=tr('Create a new keep-both collection?'), size=(720, 550),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    try:
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(wx.StaticText(dialog, label=tr('Verified libraries and conflicts')), 0, wx.ALL, 10)
        preview = wx.TextCtrl(dialog, value=message, style=wx.TE_MULTILINE | wx.TE_READONLY)
        preview.SetName(tr('Verified libraries and conflicts'))
        box.Add(preview, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        caption = 'Keep both and create collection' if two_members else 'Create collection'
        yes = wx.Button(dialog, wx.ID_YES, tr(caption))
        no = wx.Button(dialog, wx.ID_CANCEL, tr('Cancel'))
        buttons.Add(yes, 0, wx.ALL, 6)
        buttons.Add(no, 0, wx.ALL, 6)
        box.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 6)
        dialog.SetSizer(box)
        dialog.SetAffirmativeId(wx.ID_YES)
        dialog.SetEscapeId(wx.ID_CANCEL)
        no.SetDefault()
        no.SetFocus()
        return dialog.ShowModal() == wx.ID_YES
    finally:
        dialog.Destroy()


def select_collection_member(parent, path):
    import wx
    collection = open_collection(path)
    tr = dialog_translator(parent, _UK)
    dialog = wx.Dialog(parent, title=tr('Open a collection member'), size=(760, 580),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        instruction = wx.StaticText(dialog, label=tr('Select one member explicitly. Its complete libraries open in the ordinary library window.'))
        instruction.Wrap(700)
        layout.Add(instruction, 0, wx.EXPAND | wx.ALL, 10)
        layout.Add(wx.StaticText(dialog, label=tr('Complete snapshot histories')), 0, wx.LEFT, 10)
        choice = wx.ListBox(dialog, choices=[f'{index + 1}. {_text(member.label)} | {member.token[:12]}'
                           for index, member in enumerate(collection.members)])
        choice.SetName(tr('Complete snapshot histories'))
        choice.SetSelection(wx.NOT_FOUND)
        layout.Add(choice, 0, wx.EXPAND | wx.ALL, 10)
        layout.Add(wx.StaticText(dialog, label=tr('Selected member and original library identities')), 0, wx.LEFT, 10)
        details = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY)
        details.SetName(tr('Selected member and original library identities'))
        layout.Add(details, 1, wx.EXPAND | wx.ALL, 10)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        opened = wx.Button(dialog, wx.ID_OK, tr('Open selected member'))
        opened.Enable(False)
        close = wx.Button(dialog, wx.ID_CANCEL, tr('Cancel'))
        buttons.Add(opened, 0, wx.ALL, 6)
        buttons.Add(close, 0, wx.ALL, 6)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 6)
        def selected(event):
            index = choice.GetSelection()
            if 0 <= index < len(collection.members):
                member = collection.members[index]
                details.ChangeValue(f'{_text(member.label)}\n{member.token}\n{member.root}\n\n' + '\n'.join(
                    f'{_text(item.name)} | {_text(item.id)}' + (' [' + tr('archived') + ']' if item.archived else '')
                    for item in member.libraries))
                opened.Enable(True)
        choice.Bind(wx.EVT_LISTBOX, selected)
        dialog.SetSizer(layout)
        dialog.SetAffirmativeId(wx.ID_OK)
        dialog.SetEscapeId(wx.ID_CANCEL)
        close.SetDefault()
        choice.SetFocus()
        if dialog.ShowModal() != wx.ID_OK:
            return None
        try:
            return selected_member(collection, choice.GetSelection())
        except ValueError:
            raise ValueError(tr('The collection or selected member changed. Open the selector again.')) from None
    finally:
        dialog.Destroy()


class SnapshotMergeDialog:
    def __init__(self, frame, *, owner=None, service=None, first_folder='', first_token='', dialogs=None):
        import wx
        self.frame, self.dialogs = frame, dialogs or NativeSyncDialogs()
        self.tr = dialog_translator(frame, _UK)
        self.window = wx.Dialog(owner or frame, title=self.tr('Merge verified snapshots'), size=(860, 720),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.window.ui_language = getattr(frame, 'ui_language', 'en')
        self.controller = None
        self.controls = []
        layout = wx.BoxSizer(wx.VERTICAL)
        intro = wx.StaticText(self.window, label=self.tr('This creates one collection of separately usable complete histories. It does not combine individual records or change citation identities.'))
        intro.Wrap(800)
        layout.Add(intro, 0, wx.EXPAND | wx.ALL, 8)
        def field(caption, value=''):
            layout.Add(wx.StaticText(self.window, label=self.tr(caption)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            control = wx.TextCtrl(self.window, value=value)
            control.SetName(self.tr(caption))
            layout.Add(control, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.controls.append(control)
            return control
        self.first_folder = field('First snapshot folder', first_folder)
        self.first_token = field('First independently obtained transfer code', first_token)
        self.second_folder = field('Second snapshot folder')
        self.second_token = field('Second independently obtained transfer code')
        self.destination = field('New collection folder (must not exist)')
        browse = wx.BoxSizer(wx.HORIZONTAL)
        for caption, target in (('Choose first snapshot folder…', self.first_folder),
                                ('Choose second snapshot folder…', self.second_folder),
                                ('Choose collection parent folder…', self.destination)):
            button = wx.Button(self.window, label=self.tr(caption))
            def choose(event, selected=target):
                path = self.dialogs.folder(self.window, 'Choose a local snapshot folder')
                if path is not None:
                    selected.SetValue(str(Path(path) / 'Merged libraries') if selected is self.destination else path)
            button.Bind(wx.EVT_BUTTON, choose)
            browse.Add(button, 1, wx.ALL, 4)
            self.controls.append(button)
        layout.Add(browse, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)
        self.keep = wx.CheckBox(self.window, label=self.tr('Keep both separate histories for every shared library identity'))
        self.keep.SetName(self.tr('Keep both separate histories for every shared library identity'))
        layout.Add(self.keep, 0, wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        def button(caption, handler, identifier=wx.ID_ANY):
            control = wx.Button(self.window, identifier, self.tr(caption))
            control.Bind(wx.EVT_BUTTON, handler)
            buttons.Add(control, 0, wx.ALL, 4)
            return control
        self.verify_button = button('Verify both snapshots', self._verify)
        self.merge_button = button('Create collection…', self._merge)
        self.open_button = button('Open collection…', self._open)
        self.cancel_button = button('Cancel operation', lambda event: self.controller.cancel())
        self.close_button = button('Close', self._close, wx.ID_CLOSE)
        self.controls.append(self.verify_button)
        layout.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)
        layout.Add(wx.StaticText(self.window, label=self.tr('Verified libraries and conflicts')), 0, wx.LEFT | wx.TOP, 8)
        self.preview = wx.TextCtrl(self.window, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.preview.SetName(self.tr('Verified libraries and conflicts'))
        layout.Add(self.preview, 1, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self.window, label=self.tr('Snapshot merge status')), 0, wx.LEFT, 8)
        self.status = wx.TextCtrl(self.window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 50))
        self.status.SetName(self.tr('Snapshot merge status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        self.window.SetSizer(layout)
        self.window.SetEscapeId(wx.ID_CLOSE)
        self.window.Bind(wx.EVT_CLOSE, self._close)
        try:
            self.controller = SnapshotMergeController(frame, self, service=service)
        except Exception:
            self.window.Destroy()
            raise
        for control in (self.first_folder, self.first_token, self.second_folder, self.second_token):
            control.Bind(wx.EVT_TEXT, lambda event: self.controller.inputs_changed())
        self.keep.Bind(wx.EVT_CHECKBOX, lambda event: self.set_busy(self.controller.running))
        self.show_review(None)
        self.set_busy(False)
        self.report('Verify two independently obtained codes. Originals stay unchanged.')

    def show_modal(self):
        try:
            self.first_folder.SetFocus()
            return self.window.ShowModal()
        finally:
            self.controller.dispose()
            self.window.Destroy()

    def _values(self):
        return tuple(control.GetValue() for control in (self.first_folder, self.first_token,
                     self.second_folder, self.second_token, self.destination))

    def _sources(self):
        first, token, second, other, _ = self._values()
        return (SnapshotSource(_path(first, 'first snapshot folder'), _token(token)),
                SnapshotSource(_path(second, 'second snapshot folder'), _token(other)))

    def _same_inputs(self, expected, review=None):
        self.controller._ready()
        if self._values() != expected or (review is not None and self.controller.review is not review):
            raise InputError('Inputs changed. Verify both snapshot codes again.')

    def _passwords(self, *, review=None):
        values = []
        try:
            for source in self._sources():
                encrypted = (next(member.encrypted for member in review.members if member.token == source.token)
                             if review is not None else None)
                accepted, password = ((True, None) if encrypted is False
                                      else self.dialogs.password(self.window, required=encrypted is True))
                if not accepted:
                    return None
                values.append(password)
                password = None
            return tuple(values)
        finally:
            values.clear()

    def _verify(self, event=None):
        passwords = None
        try:
            self.controller._ready()
            expected, values = self._values(), self._sources()
            passwords = self._passwords()
            if passwords is None:
                return
            self._same_inputs(expected)
            self.controller.verify(values, passwords=passwords)
        except Exception as error:
            self.report(str(error) if isinstance(error, InputError) else _failure(error), focus=True)
        finally:
            passwords = None

    def _merge(self, event=None):
        passwords = None
        try:
            self.controller._ready()
            review, expected, keep = self.controller.review, self._values(), self.keep.GetValue()
            if review is None:
                raise InputError('Verify both snapshots before creating a collection.')
            if review.conflicts and not keep:
                raise InputError('Choose Keep both for shared identities, or cancel.')
            destination = _path(self.destination.GetValue(), 'new collection folder')
            if destination.exists() or destination.is_symlink():
                raise FileExistsError()
            message = preview_text(review, self.tr) + '\n\n' + self.tr('Collection destination') + ': ' + str(destination)
            if not confirm_collection(self.window, message, two_members=len(review.members) == 2):
                return
            self._same_inputs(expected, review)
            if self.keep.GetValue() != keep:
                raise InputError('Inputs changed. Verify both snapshot codes again.')
            passwords = self._passwords(review=review)
            if passwords is None:
                return
            self._same_inputs(expected, review)
            if self.keep.GetValue() != keep:
                raise InputError('Inputs changed. Verify both snapshot codes again.')
            self.controller.merge(destination, passwords=passwords, keep_both=keep, confirmed=True)
        except Exception as error:
            self.report(str(error) if isinstance(error, InputError) else _failure(error), focus=True)
        finally:
            passwords = None

    def _open(self, event=None):
        try:
            self.controller._ready()
            if self.controller.result is not None and self.frame._open_data_root(self.controller.result['destination']):
                self.close_window()
        except Exception as error:
            self.report(_failure(error), focus=True)

    def set_busy(self, busy):
        for control in self.controls:
            control.Enable(not busy)
        review = self.controller.review if self.controller else None
        self.keep.Enable(not busy and review is not None and bool(review.conflicts))
        self.merge_button.Enable(not busy and review is not None and (not review.conflicts or self.keep.GetValue()))
        self.open_button.Enable(not busy and self.controller is not None and self.controller.result is not None)
        self.cancel_button.Enable(busy)

    def show_review(self, review):
        self.keep.SetValue(False)
        self.preview.ChangeValue(preview_text(review, self.tr) if review is not None else '')
        self.set_busy(self.controller.running if self.controller else False)

    def show_result(self, value):
        self.preview.ChangeValue(self.tr('Collection destination') + ': ' + value['destination'])
        self.set_busy(False)

    def report(self, text, *, focus=False):
        self.status.ChangeValue(self.tr(text))
        if focus:
            self.status.SetFocus()

    def _close(self, event=None):
        if self.controller.request_close():
            self.close_window()
        elif event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
            event.Veto()

    def close_window(self):
        import wx
        if self.window.IsModal():
            self.window.EndModal(wx.ID_CLOSE)
