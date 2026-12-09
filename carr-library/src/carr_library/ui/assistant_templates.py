"""Native workflow settings using the assistant's existing worker and executor."""
import json
from pathlib import Path
import threading

from ..assistant.templates import combine_instructions
from ..research.export_file import write_export, export_completion
from .export_destination import approve_export_destination
from .studio_dialog_language import dialog_translator, accessible_caption


_UK = {
    "Invalid workflow name.": "Некоректна назва робочого процесу.",
    "Invalid workflow summary.": "Некоректний опис робочого процесу.",
    "A workflow name cannot contain control characters.": "Назва робочого процесу не може містити керівних символів.",
    "A workflow draft needs its schema, summary and 1 to 128 typed steps.": "Чернетка робочого процесу має містити схему, опис і від 1 до 128 типізованих кроків.",
    "A workflow step needs only its allowed tool and arguments.": "Крок робочого процесу має містити лише дозволений інструмент та його аргументи.",
    "The workflow draft exceeds its 8 MiB record budget.": "Розмір чернетки робочого процесу перевищує 8 МіБ.",
    "The workflow template exceeds its 8 MiB record budget.": "Розмір шаблону робочого процесу перевищує 8 МіБ.",
    "Choose a supported saved assistant plan.": "Виберіть підтримуваний збережений план асистента.",
    "Unsupported workflow template fields or schema.": "Непідтримувані поля або схема шаблону робочого процесу.",
    "The selected workflow batch exceeds 128 steps.": "Вибраний пакет робочих процесів перевищує 128 кроків.",
    "Workflow templates exceed 256 records or 64 MiB.": "Шаблони робочих процесів перевищують обмеження у 256 записів або 64 МіБ.",
    "The workflow library changed. Open its current templates again.": "Бібліотека робочих процесів змінилася. Відкрийте її поточні шаблони повторно.",
    "This workflow changed after review. Reload it before saving.": "Робочий процес змінився після перегляду. Завантажте його повторно перед збереженням.",
    "Choose a distinct name for this workflow template.": "Виберіть унікальну назву для цього шаблону робочого процесу.",
    "This workflow changed after review. Reload it before removal.": "Робочий процес змінився після перегляду. Завантажте його повторно перед видаленням.",
    "This workflow changed after review. Reload it before export.": "Робочий процес змінився після перегляду. Завантажте його повторно перед експортом.",
    "Workflow settings operation cancelled.": "Операцію з налаштуваннями робочого процесу скасовано.",
    "Workflow save is present, but durability is unconfirmed. Reload the saved templates before another change.": "Збережений робочий процес наявний, але надійність запису не підтверджено. Завантажте збережені шаблони повторно перед наступною зміною.",
    "Workflow removal is present, but durability is unconfirmed. Reload the saved templates before another change.": "Видалення робочого процесу відбулося, але надійність запису не підтверджено. Завантажте збережені шаблони повторно перед наступною зміною.",
    "Saved workflow templates": "Збережені шаблони робочих процесів",
    "Select templates in the order shown to load one finite batch. Loading opens an unapproved draft. Choose current permissions, Preview, then Run. Templates can contain your literal paths and text; review an export before sharing it.": "Виберіть шаблони в порядку списку, щоб завантажити один скінченний пакет. Завантаження відкриває незатверджену чернетку. Виберіть поточні дозволи, перегляньте план, а потім запустіть його. Шаблони можуть містити ваші дослівні шляхи й текст; перегляньте експорт перед поширенням.",
    "Saved workflow templates; selected rows form a batch in list order": "Збережені шаблони; вибрані рядки утворюють пакет у порядку списку",
    "Reading saved workflow settings.": "Читання збережених налаштувань робочих процесів.",
    "Workflow template status and review": "Стан і перегляд шаблонів робочих процесів",
    "&Load selected as draft": "Завантажити вибране як чернетку (&L)",
    "&Save plan as new": "Зберегти план як новий (&S)",
    "&Update selected from plan": "Оновити вибране з плану (&U)",
    "&Rename selected": "Перейменувати вибране (&R)",
    "Remove selected": "Видалити вибране",
    "&Import template": "Імпортувати шаблон (&I)",
    "E&xport selected": "Експортувати вибране (&X)",
    "Re&fresh": "Оновити список (&F)",
    "&Close": "Закрити (&C)",
    "Assistant workflow templates": "Шаблони робочих процесів асистента",
    "The assistant or its library changed. Reopen the workflow templates.": "Асистент або його бібліотека змінилися. Відкрийте шаблони повторно.",
    "Select exactly one saved workflow.": "Виберіть рівно один збережений робочий процес.",
    "Select one or more saved workflows.": "Виберіть один або кілька збережених робочих процесів.",
    "Workflow worker admission failed.": "Не вдалося запустити робочий процес.",
    "Reading saved workflows.": "Читання збережених робочих процесів.",
    "A selected workflow changed. Refresh and review it again.": "Вибраний робочий процес змінився. Оновіть список і перегляньте його повторно.",
    "Preparing an unapproved batch from the selected workflow settings.": "Підготовка незатвердженого пакета з вибраних налаштувань.",
    "Workflow name (1 to 120 characters)": "Назва робочого процесу (від 1 до 120 символів)",
    "Preview or select a saved plan before saving it as a workflow.": "Перегляньте або виберіть збережений план, перш ніж зберігати його як робочий процес.",
    "Save workflow template": "Зберегти шаблон робочого процесу",
    "Saving the reviewed steps without their scope or execution approval.": "Збереження переглянутих кроків без області дозволів та дозволу на виконання.",
    "Rename workflow template": "Перейменувати шаблон робочого процесу",
    "Saving the workflow name.": "Збереження назви робочого процесу.",
    "Remove workflow template": "Видалити шаблон робочого процесу",
    "Removing the selected saved workflow.": "Видалення вибраного збереженого робочого процесу.",
    "Import a workflow as a new template": "Імпортувати робочий процес як новий шаблон",
    "Export workflow template": "Експортувати шаблон робочого процесу",
    "Name imported workflow template": "Назвати імпортований шаблон",
    "Saving the selected template under its new local identity.": "Збереження вибраного шаблону з новим локальним ідентифікатором.",
    "Validating the selected template; no saved plan is executed.": "Перевірка вибраного шаблону; жоден збережений план не виконується.",
    "Replace workflow template export": "Замінити експорт шаблону робочого процесу",
    "Writing the reviewed template export.": "Запис переглянутого експорту шаблону.",
    "{name}; revision {revision}; {count} steps": "{name}; ревізія {revision}; кроків: {count}",
    "{count} saved workflows. Loading does not execute or approve a plan.": "Збережених робочих процесів: {count}. Завантаження не виконує й не затверджує план.",
    "Saved {name}, revision {revision}.": "Збережено {name}, ревізія {revision}.",
    "Renamed workflow to {name}.": "Робочий процес перейменовано на {name}.",
    "Remove the saved workflow \"{name}\"? Existing jobs and their outputs remain.": "Видалити збережений робочий процес «{name}»? Наявні завдання та їхні результати залишаться.",
    "Removed saved workflow {name}.": "Видалено збережений робочий процес {name}.",
    "Imported {name} as a new, unapproved template.": "Імпортовано {name} як новий незатверджений шаблон.",
    "Replace the existing workflow export?\n{target}": "Замінити наявний експорт робочого процесу?\n{target}",
    "Exported {name}. Literal text and paths are included; scope and approval are excluded.": "Експортовано {name}. Дослівний текст і шляхи включено; область дозволів і затвердження не включено."
}


def create_templates_dialog(parent, service, *, executor, is_current,
                            current_plan=None, current_job_id=None, wx_module=None):
    if wx_module is None:
        import wx as wx_module
    wx = wx_module
    _ = dialog_translator(parent, _UK)
    store = service.workflow_templates()
    library, root = service.app, service.app.root
    dialog = wx.Dialog(parent, title=_('Saved workflow templates'), size=(850, 680),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    notice = wx.StaticText(dialog, label=_("Select templates in the order shown to load one finite batch. Loading opens an unapproved draft. Choose current permissions, Preview, then Run. Templates can contain your literal paths and text; review an export before sharing it."))
    notice.Wrap(800)
    layout.Add(notice, 0, wx.ALL | wx.EXPAND, 6)
    rows_control = wx.ListBox(dialog, style=wx.LB_EXTENDED)
    rows_control.SetName(_('Saved workflow templates; selected rows form a batch in list order'))
    layout.Add(rows_control, 1, wx.ALL | wx.EXPAND, 6)
    status = wx.TextCtrl(dialog, value=_('Reading saved workflow settings.'),
                        style=wx.TE_MULTILINE | wx.TE_READONLY)
    status.SetName(_('Workflow template status and review'))
    layout.Add(status, 1, wx.ALL | wx.EXPAND, 6)
    buttons, rows = {}, ()
    alive, busy = True, False
    stop = threading.Event()
    dialog.template_result = None
    labels = [('load', '&Load selected as draft'), ('save', '&Save plan as new'),
              ('update', '&Update selected from plan'), ('rename', '&Rename selected'),
              ('remove', 'Remove selected'), ('import', '&Import template'),
              ('export', 'E&xport selected'), ('refresh', 'Re&fresh'), ('close', '&Close')]
    for start in (0, 3, 6):
        line = wx.BoxSizer(wx.HORIZONTAL)
        for identity, label in labels[start:start + 3]:
            label = _(label)
            button = wx.Button(dialog, label=label)
            button.SetName(accessible_caption(label))
            buttons[identity] = button
            line.Add(button, 0, wx.ALL, 4)
        layout.Add(line)
    dialog.SetName(_('Assistant workflow templates'))
    dialog.SetSizer(layout)

    def current():
        return (alive and not stop.is_set() and service.app is library
                and service.app.root == root and is_current())

    def guard():
        if not current():
            raise InterruptedError('The assistant or its library changed. Reopen the workflow templates.')

    def cancelled():
        return not current()

    def report(message):
        if current():
            status.ChangeValue(_(str(message)) if isinstance(message, Exception) else str(message))

    def enabled():
        if not current():
            return
        rows_control.Enable(not busy)
        for identity, button in buttons.items():
            button.Enable(identity == 'close' or not busy)
        if current_plan is None and current_job_id is None:
            buttons['save'].Disable()
            buttons['update'].Disable()

    def selected(*, single=False):
        guard()
        indexes = tuple(sorted(rows_control.GetSelections()))
        if (not indexes or any(not 0 <= index < len(rows) for index in indexes)
                or single and len(indexes) != 1):
            raise ValueError('Select exactly one saved workflow.' if single else
                             'Select one or more saved workflows.')
        return tuple(rows[index] for index in indexes)

    def start(work, apply, message):
        nonlocal busy
        guard()
        if busy:
            return
        busy = True
        enabled()
        report(message)
        admission = threading.Event()
        admitted = [False]
        def owned_work():
            # ThreadPoolExecutor can enqueue before Thread.start raises.
            # A later worker must never run a mutation whose submission failed.
            admission.wait()
            if not admitted[0]:
                raise InterruptedError('Workflow worker admission failed.')
            guard()
            return work()
        try:
            future = executor.submit(owned_work)
            admitted[0] = True
        except Exception:
            busy = False
            enabled()
            raise
        finally:
            admission.set()
        def finish(done):
            try:
                value, error = done.result(), None
            except Exception as exc:
                value, error = None, exc
            def deliver():
                nonlocal busy
                busy = False
                if not current():
                    return
                enabled()
                if error is not None:
                    report(error)
                    return
                try:
                    apply(value)
                except Exception as exc:
                    report(exc)
            wx.CallAfter(deliver)
        future.add_done_callback(finish)

    def refresh(event=None, *, message=''):
        def apply(values):
            nonlocal rows
            rows = tuple(values)
            rows_control.Set([_('{name}; revision {revision}; {count} steps',
                                name=value.name, revision=value.revision, count=len(value.steps))
                              for value in rows])
            report((message + '\n' if message else '') +
                   _('{count} saved workflows. Loading does not execute or approve a plan.', count=len(rows)))
        start(lambda: store.list(cancelled=cancelled), apply,
              (message + '\n' if message else '') + _('Reading saved workflows.'))

    def close(event=None, *, result=None):
        nonlocal alive
        if not alive:
            return
        dialog.template_result = result
        alive = False
        stop.set()
        if dialog.IsModal():
            dialog.EndModal(wx.ID_OK if result is not None else wx.ID_CLOSE)
        else:
            dialog.Hide()
        # This dialog borrows the parent's executor. It never shuts it down.

    def load(event=None):
        chosen = selected()
        def work():
            values = []
            for previous in chosen:
                guard()
                value = store.get(previous.id)
                if value.fingerprint != previous.fingerprint:
                    raise ValueError('A selected workflow changed. Refresh and review it again.')
                values.append(value)
            return combine_instructions(values)
        start(work, lambda draft: close(result=draft),
              _('Preparing an unapproved batch from the selected workflow settings.'))

    def name_dialog(value, title):
        picker = wx.TextEntryDialog(dialog, _('Workflow name (1 to 120 characters)'), title, value)
        try:
            result = picker.ShowModal()
            name = picker.GetValue() if result == wx.ID_OK else None
        finally:
            picker.Destroy()
        guard()
        return name

    def save(event=None, *, updating=False):
        guard()
        if current_plan is None and current_job_id is None:
            raise ValueError('Preview or select a saved plan before saving it as a workflow.')
        previous = selected(single=True)[0] if updating else None
        name = name_dialog(previous.name if previous else '', _('Save workflow template'))
        if name is None:
            return
        def work():
            draft = current_plan if current_plan is not None else json.loads(
                service.review_instruction(current_job_id))
            guard()
            return store.save(name, draft, previous=previous, cancelled=cancelled)
        start(work,
              lambda value: refresh(message=_('Saved {name}, revision {revision}.', name=value.name, revision=value.revision)),
              _('Saving the reviewed steps without their scope or execution approval.'))

    def rename(event=None):
        previous = selected(single=True)[0]
        name = name_dialog(previous.name, _('Rename workflow template'))
        if name is None:
            return
        start(lambda: store.save(name, previous.draft, previous=previous, cancelled=cancelled),
              lambda value: refresh(message=_('Renamed workflow to {name}.', name=value.name)),
              _('Saving the workflow name.'))

    def remove(event=None):
        previous = selected(single=True)[0]
        accepted = wx.MessageBox(
            _('Remove the saved workflow "{name}"? Existing jobs and their outputs remain.', name=previous.name),
            _('Remove workflow template'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, dialog)
        guard()
        if accepted != wx.YES:
            return
        start(lambda: store.remove(previous, cancelled=cancelled),
              lambda value: refresh(message=_('Removed saved workflow {name}.', name=previous.name)),
              _('Removing the selected saved workflow.'))

    def exchange(event=None, *, importing=False):
        guard()
        previous = None if importing else selected(single=True)[0]
        picker = wx.FileDialog(dialog,
            _('Import a workflow as a new template') if importing else _('Export workflow template'),
            defaultFile='workflow-template.json', wildcard='JSON (*.json)|*.json',
            style=(wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) if importing else wx.FD_SAVE)
        try:
            accepted = picker.ShowModal()
            path = Path(picker.GetPath()) if accepted == wx.ID_OK else None
        finally:
            picker.Destroy()
        guard()
        if path is None:
            return
        if importing:
            def choose_import_name(value):
                name = name_dialog(value.name, _('Name imported workflow template'))
                if name is None:
                    return
                start(lambda: store.save(name, value.draft, cancelled=cancelled),
                      lambda saved: refresh(message=_('Imported {name} as a new, unapproved template.', name=saved.name)),
                      _('Saving the selected template under its new local identity.'))
            start(lambda: store.read_import(path), choose_import_name,
                  _('Validating the selected template; no saved plan is executed.'))
            return
        def confirm(parent, target):
            return wx.MessageBox(_('Replace the existing workflow export?\n{target}', target=target),
                _('Replace workflow template export'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                parent) == wx.YES
        approval = approve_export_destination(dialog, path, private_root=root, confirm=confirm)
        guard()
        if approval is None:
            return
        def work():
            payload = store.export_json(previous)
            guard()
            return write_export(path, payload, private_root=root, approval=approval,
                                cancelled=cancelled)
        start(work, lambda receipt: report(export_completion(
            _('Exported {name}. Literal text and paths are included; scope and approval are excluded.', name=previous.name),
            receipt)), _('Writing the reviewed template export.'))

    def action(callback):
        def invoke(event=None):
            if busy:
                return
            try:
                guard()
                callback(event)
            except Exception as exc:
                report(exc)
        return invoke

    handlers = {'load': load, 'save': save, 'update': lambda event: save(event, updating=True),
        'rename': rename, 'remove': remove, 'import': lambda event: exchange(event, importing=True),
        'export': exchange, 'refresh': refresh, 'close': close}
    for identity, handler in handlers.items():
        buttons[identity].Bind(wx.EVT_BUTTON, close if identity == 'close' else action(handler))
    dialog.Bind(wx.EVT_CLOSE, close)
    dialog.template_controls = {'rows': rows_control, 'status': status, 'buttons': buttons}
    dialog.template_handlers = {identity: action(handler) for identity, handler in handlers.items()
                                if identity != 'close'}
    dialog.template_handlers['close'] = close
    enabled()
    try:
        refresh()
    except Exception as exc:
        report(exc)
    return dialog
