"""Accessible review of immutable complete snapshots, using the frame's worker."""
from datetime import datetime
import json
from pathlib import Path
import re

from .. import snapshot_merge as service
from .. import library_backup
from .studio_dialog_language import dialog_translator

_UK = {
    'Merge verified snapshots…': 'Об’єднати перевірені знімки…',
    'Merge verified snapshots': 'Об’єднати перевірені знімки',
    'Select the first complete backup folder': 'Виберіть папку першої повної резервної копії',
    'Select the second complete backup folder': 'Виберіть папку другої повної резервної копії',
    'First independently saved manifest SHA256': 'Окремо збережена SHA256 маніфесту першої копії',
    'Second independently saved manifest SHA256': 'Окремо збережена SHA256 маніфесту другої копії',
    'Paste the complete manifest checksum retained separately when this backup was created.': 'Вставте повну контрольну суму маніфесту, збережену окремо під час створення цієї копії.',
    'Enter a complete 64-character hexadecimal checksum.': 'Введіть повну шістдесятичотирисимвольну шістнадцяткову контрольну суму.',
    'An operation is already running. Wait or choose Cancel current operation.': 'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».',
    'The open library changed. Start the merge review again.': 'Відкрита бібліотека змінилася. Розпочніть перегляд об’єднання знову.',
    'Verify snapshots and compare conflicts': 'Перевірити знімки й порівняти конфлікти',
    'Review snapshot merge': 'Перегляд об’єднання знімків',
    'Both input backups stay unchanged. Missing records are added; absence is not treated as deletion. Immutable quotations and original identities cannot be rewritten. Every differing editable record needs an explicit choice. Coupled job files and pending import journals are selected as complete components.': 'Обидві вхідні копії залишаються незмінними. Відсутні записи додаються; відсутність не вважається видаленням. Незмінні цитати та ідентифікатори оригіналів не переписуються. Для кожного відмінного редагованого запису потрібен явний вибір. Пов’язані файли завдань і журнали імпорту вибираються як цілі компоненти.',
    'First snapshot': 'Перший знімок',
    'Second snapshot': 'Другий знімок',
    'Records added from first / second': 'Записи, додані з першого / другого знімка',
    'Conflicts': 'Конфлікти',
    'Snapshot merge summary': 'Підсумок об’єднання знімків',
    'Snapshot merge conflicts': 'Конфлікти об’єднання знімків',
    'Conflict details': 'Подробиці конфлікту',
    'Unchanged quotation': 'Незмінна цитата',
    'Note': 'Нотатка',
    'Title': 'Назва',
    'Name': 'Назва',
    'Description': 'Опис',
    'Authors': 'Автори',
    'Language': 'Мова',
    'Edition': 'Видання',
    'Volume': 'Том',
    'Active revision': 'Активна редакція',
    'Parent topic': 'Батьківська тема',
    'Position': 'Позиція',
    'Archived': 'В архіві',
    'Query': 'Запит',
    'Search field': 'Поле пошуку',
    'Result limit': 'Ліміт результатів',
    'Explicit choice for the selected conflict': 'Явний вибір для вибраного конфлікту',
    'Unresolved — choose a value': 'Не вирішено — виберіть значення',
    'Keep the first snapshot value': 'Залишити значення першого знімка',
    'Keep the second snapshot value': 'Залишити значення другого знімка',
    'Incompatible immutable identity — merge refused': 'Несумісний незмінний ідентифікатор — об’єднання відхилено',
    'Continue to a new destination…': 'Перейти до нової папки призначення…',
    'Cancel': 'Скасувати',
    'Choose a parent folder for the merged library': 'Виберіть батьківську папку для об’єднаної бібліотеки',
    'New merged library folder name': 'Назва нової папки об’єднаної бібліотеки',
    'Enter one new folder name. Existing folders are never overwritten.': 'Введіть одну назву нової папки. Наявні папки ніколи не перезаписуються.',
    'Choose one new folder name, not a path.': 'Виберіть одну назву нової папки, а не шлях.',
    'Create the merged library?': 'Створити об’єднану бібліотеку?',
    'Create a new library at:\n{path}\n\nBoth snapshots will be verified again. Your explicit conflict choices apply only to this new library. No provider, import or audio job resumes automatically.': 'Створити нову бібліотеку в:\n{path}\n\nОбидва знімки буде перевірено повторно. Ваш явний вибір для конфліктів стосується лише цієї нової бібліотеки. Жоден постачальник, імпорт чи аудіозавдання не запускається автоматично.',
    'Merge snapshots into a new library': 'Об’єднати знімки в нову бібліотеку',
    'Snapshot merge completed': 'Об’єднання знімків завершено',
    'Merged library: {path}': 'Об’єднана бібліотека: {path}',
    'Open it explicitly through Library, Open existing library folder. The source backups remain unchanged.': 'Відкрийте її явно через меню «Бібліотека», «Відкрити наявну папку бібліотеки». Вхідні резервні копії залишаються незмінними.',
    'Review and decision receipt': 'Квитанція перегляду й вибору',
}


def translator(frame):
    return dialog_translator(frame, _UK)


def _directory(frame, title):
    import wx
    dialog = wx.DirDialog(frame, translator(frame)(title), style=wx.DD_DIR_MUST_EXIST)
    try:
        return Path(dialog.GetPath()) if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def _text(frame, title, prompt, default=''):
    import wx
    tr = translator(frame)
    dialog = wx.TextEntryDialog(frame, tr(prompt), tr(title), default, style=wx.OK | wx.CANCEL)
    try:
        dialog.SetName(tr(title))
        return dialog.GetValue() if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def _checksum(value):
    value = value.strip()
    if not re.fullmatch('[0-9a-fA-F]{64}', value):
        raise ValueError('Enter a complete 64-character hexadecimal checksum.')
    return value.lower()


def summary(plan, tr=lambda value, **kw: value.format(**kw)):
    lines = [tr('Both input backups stay unchanged. Missing records are added; absence is not treated as deletion. Immutable quotations and original identities cannot be rewritten. Every differing editable record needs an explicit choice. Coupled job files and pending import journals are selected as complete components.'), '',
        tr('First snapshot') + ': ' + plan.first.folder, plan.first.manifest_sha256,
        tr('Second snapshot') + ': ' + plan.second.folder, plan.second.manifest_sha256, '',
        tr('Records added from first / second')]
    lines += [f'{kind}: {first} / {second}' for kind, first, second in plan.additions if first or second]
    lines += ['', tr('Conflicts') + ': ' + str(len(plan.conflicts))]
    if plan.blocked:
        lines += [tr('Incompatible immutable identity — merge refused')]
    return '\n'.join(lines)


def conflict_details(row, tr=lambda value, **kw: value.format(**kw)):
    """Present the differing editable values before unchanged identity data.

    A frozen quotation payload can be much longer than its changed note. It
    remains part of the authenticated plan, while the review presents the exact
    note values and original quotation as readable text. Bounded/truncated or
    non-record summaries retain their explicit original representation.
    """
    first, second, context = row.first, row.second, ''
    if not row.immutable:
        try:
            a, b = json.loads(first), json.loads(second)
        except (ValueError, TypeError):
            pass
        else:
            if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
                names = {'note': 'Note', 'title': 'Title', 'name': 'Name',
                    'description': 'Description', 'authors': 'Authors',
                    'language': 'Language', 'edition': 'Edition', 'volume': 'Volume',
                    'revision': 'Active revision', 'parent': 'Parent topic',
                    'position': 'Position', 'archived': 'Archived', 'query': 'Query',
                    'field': 'Search field', 'result_limit': 'Result limit'}
                changed = [key for key in a if a[key] != b[key]]

                def values(record):
                    return '\n'.join(tr(names.get(key, key)) + ': ' +
                        (record[key] if isinstance(record[key], str) else json.dumps(record[key], ensure_ascii=False))
                        for key in changed)

                if changed:
                    first, second = values(a), values(b)
                if row.kind == 'research_evidence' and a.get('payload') == b.get('payload'):
                    try:
                        payload = json.loads(a['payload'])
                        quotes = [anchor['quote'] for anchor in payload['anchors']]
                        if quotes and all(isinstance(quote, str) for quote in quotes):
                            context = tr('Unchanged quotation') + ':\n' + '\n'.join(quotes) + '\n\n'
                    except (ValueError, KeyError, TypeError):
                        pass
    return ((tr('Incompatible immutable identity — merge refused') + '\n\n' if row.immutable else '')
            + tr('First snapshot') + ':\n' + first + '\n\n'
            + tr('Second snapshot') + ':\n' + second + '\n\n' + context).rstrip()


def _review(frame, plan):
    import wx
    tr = translator(frame)
    dialog = wx.Dialog(frame, title=tr('Review snapshot merge'), size=(900, 760),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    choices = {}
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        overview = wx.TextCtrl(dialog, value=summary(plan, tr), style=wx.TE_MULTILINE | wx.TE_READONLY)
        overview.SetName(tr('Snapshot merge summary'))
        layout.Add(overview, 1, wx.EXPAND | wx.ALL, 8)
        conflicts = wx.ListBox(dialog, choices=[row.kind + ' — ' + ' / '.join(map(str, row.key)) for row in plan.conflicts])
        conflicts.SetName(tr('Snapshot merge conflicts'))
        layout.Add(conflicts, 1, wx.EXPAND | wx.ALL, 8)
        details = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY)
        details.SetName(tr('Conflict details'))
        layout.Add(details, 2, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(dialog, label=tr('Explicit choice for the selected conflict')), 0, wx.LEFT, 8)
        decision = wx.Choice(dialog, choices=[tr('Unresolved — choose a value'),
            tr('Keep the first snapshot value'), tr('Keep the second snapshot value')])
        decision.SetName(tr('Explicit choice for the selected conflict'))
        decision.SetSelection(0)
        layout.Add(decision, 0, wx.EXPAND | wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        proceed = wx.Button(dialog, wx.ID_OK, tr('Continue to a new destination…'))
        cancel = wx.Button(dialog, wx.ID_CANCEL, tr('Cancel'))
        buttons.Add(proceed, 0, wx.ALL, 8)
        buttons.Add(cancel, 0, wx.ALL, 8)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        dialog.SetMinSize((660, 580))

        def display(event=None):
            index = conflicts.GetSelection()
            if not 0 <= index < len(plan.conflicts):
                decision.Enable(False)
                return
            row = plan.conflicts[index]
            details.SetValue(conflict_details(row, tr))
            decision.Enable(not row.immutable)
            decision.SetSelection({None: 0, 'first': 1, 'second': 2}[choices.get(row.identity)])

        def choose(event=None):
            index = conflicts.GetSelection()
            if 0 <= index < len(plan.conflicts):
                row = plan.conflicts[index]
                selected = decision.GetSelection()
                choices.pop(row.identity, None)
                if not row.immutable and selected in (1, 2):
                    choices[row.identity] = ('first', 'second')[selected - 1]
                proceed.Enable(not plan.blocked and len(choices) == len(plan.conflicts))

        conflicts.Bind(wx.EVT_LISTBOX, display)
        decision.Bind(wx.EVT_CHOICE, choose)
        proceed.Enable(not plan.blocked and not plan.conflicts)
        if plan.conflicts:
            conflicts.SetSelection(0)
            display()
            conflicts.SetFocus()
        else:
            decision.Enable(False)
            overview.SetFocus()
        accepted = dialog.ShowModal() == wx.ID_OK
        return choices if accepted and not plan.blocked and len(choices) == len(plan.conflicts) else None
    finally:
        dialog.Destroy()


def _destination(frame, admitted):
    parent = _directory(frame, 'Choose a parent folder for the merged library')
    if parent is None or not admitted():
        return None
    name = _text(frame, 'New merged library folder name',
        'Enter one new folder name. Existing folders are never overwritten.',
        'Resonance-merged-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
    if name is None or not admitted():
        return None
    from ..incremental_backup import _name
    parsed = _name(name.strip())
    if len(parsed.parts) != 1:
        raise ValueError('Choose one new folder name, not a path.')
    return parent / name.strip()


def _confirm(frame, destination):
    import wx
    tr = translator(frame)
    dialog = wx.MessageDialog(frame, tr('Create a new library at:\n{path}\n\nBoth snapshots will be verified again. Your explicit conflict choices apply only to this new library. No provider, import or audio job resumes automatically.', path=destination),
        tr('Create the merged library?'), style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        return dialog.ShowModal() == wx.ID_YES
    finally:
        dialog.Destroy()


def show_snapshot_merge(frame, event=None, *, return_focus=None):
    """Ordinary action; no filesystem work on the native thread or implicit open."""
    if getattr(frame, '_closing', False) or getattr(frame, '_snapshot_merge_prompt_active', False):
        return
    tr = translator(frame)
    if getattr(frame, 'working', False):
        frame.report(tr('An operation is already running. Wait or choose Cancel current operation.'))
        return
    library, root = frame.library, Path(frame.library.root)

    def current():
        return not getattr(frame, '_closing', False) and frame.library is library and Path(library.root) == root

    def admitted():
        return current() and not getattr(frame, 'working', False)

    def stopped():
        return not current() or frame.cancel_event.is_set()

    def restore_focus():
        # A modeless Portable snapshots window owns the invoking button. Native
        # modal dialogs belong to the desktop, so explicitly return keyboard
        # focus after cancellation or completion without changing data scope.
        if return_focus is not None and admitted():
            try:
                import wx
                if return_focus:
                    window = wx.GetTopLevelParent(return_focus)
                    if window and window.IsShown():
                        window.Raise()
                        return_focus.SetFocus()
            except RuntimeError:
                pass  # The invoking modeless window may already be destroyed.

    def report(error):
        if current():
            frame.report(tr(str(error)))

    def completed(receipt):
        if current():
            from .desktop_app import show_text
            show_text(frame, tr('Snapshot merge completed'),
                tr('Merged library: {path}', path=receipt['path']) + '\n\n' +
                tr('Open it explicitly through Library, Open existing library folder. The source backups remain unchanged.') +
                '\n\n' + tr('Review and decision receipt') + '\n' + json.dumps(receipt, ensure_ascii=False, indent=2))
            restore_focus()

    def reviewed(plan):
        if not current() or stopped():
            return
        frame._snapshot_merge_prompt_active = True
        try:
            choices = _review(frame, plan)
            if choices is None or not admitted():
                return
            target = _destination(frame, admitted)
            if target is None or not admitted():
                return
            library_backup._destination(target, root)
            library_backup._destination(target, plan.first.folder)
            library_backup._destination(target, plan.second.folder)
            if not _confirm(frame, target) or not admitted():
                return

            def work():
                if stopped():
                    raise InterruptedError(tr('The open library changed. Start the merge review again.'))
                return service.merge_snapshots(plan, choices, target, confirmed=True, cancelled=stopped)

            frame.run_job(tr('Merge snapshots into a new library'), work, completed)
        except (OSError, ValueError, RuntimeError) as error:
            report(error)
        finally:
            frame._snapshot_merge_prompt_active = False
            restore_focus()

    frame._snapshot_merge_prompt_active = True
    try:
        snapshots = []
        for folder_title, hash_title in (
            ('Select the first complete backup folder', 'First independently saved manifest SHA256'),
            ('Select the second complete backup folder', 'Second independently saved manifest SHA256')):
            folder = _directory(frame, folder_title)
            if folder is None or not admitted():
                return
            checksum = _text(frame, hash_title, 'Paste the complete manifest checksum retained separately when this backup was created.')
            if checksum is None or not admitted():
                return
            snapshots.append(service.Snapshot(str(folder), _checksum(checksum)))

        def work():
            if stopped():
                raise InterruptedError(tr('The open library changed. Start the merge review again.'))
            return service.preview_merge(*snapshots, cancelled=stopped)

        return frame.run_job(tr('Verify snapshots and compare conflicts'), work, reviewed)
    except (OSError, ValueError, RuntimeError) as error:
        report(error)
    finally:
        frame._snapshot_merge_prompt_active = False
        restore_focus()
