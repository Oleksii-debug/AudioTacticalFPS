"""Native presentation of explicit local schedule choices; no executor or timer."""
from datetime import datetime, timedelta, timezone
import json

from ..assistant.schedule_model import MAX_LATENESS_SECONDS, utc
from .studio_dialog_language import accessible_caption, dialog_translator

MAX_REVIEW_CHARACTERS = 256 * 1024

_UK = {
    'Schedule this exact reviewed plan': 'Запланувати саме цей переглянутий план',
    'Assistant schedule time': 'Час виконання плану асистента',
    'Exact reviewed plan and scope': 'Точний переглянутий план і область дозволів',
    'Approved plan SHA256': 'SHA256 затвердженого плану',
    'Start time in UTC with Z or +00:00': 'Час початку в UTC із Z або +00:00',
    'Start-window allowance in seconds; 1 to 86400': 'Допустиме вікно запуску в секундах; від 1 до 86400',
    'Saving a time does not run or arm the job. Open Local schedules and explicitly arm it for this window. '
    'Closing the assistant disarms it; missed or uncertain attempts need review.':
        'Збереження часу не запускає завдання і не дозволяє його автоматичний запуск. '
        'Відкрийте локальні розклади й явно дозвольте запуск у цьому вікні. '
        'Закриття асистента відкликає дозвіл; пропущені або невизначені спроби потребують перегляду.',
    '&Save time only': 'Зберегти лише час (&S)',
    '&Cancel': 'Скасувати (&C)',
    'Schedule time needs review': 'Перевірте час розкладу',
    'Use a valid UTC start time with Z or +00:00.': 'Введіть коректний час початку в UTC із Z або +00:00.',
    'Choose a start-window allowance from one second to one day.': 'Виберіть допустиме вікно запуску від однієї секунди до однієї доби.',
    'No local schedules have been saved. Preview a plan, then choose Schedule reviewed plan.':
        'Локальних розкладів не збережено. Перегляньте план, а потім виберіть планування переглянутого плану.',
    'Local schedules — foreground arming': 'Локальні розклади — дозвіл запуску у відкритому асистенті',
    'Assistant local schedules': 'Локальні розклади асистента',
    'Saved concrete schedules': 'Збережені конкретні розклади',
    'Exact scheduled plan and permission scope': 'Точний запланований план і область дозволів',
    'armed in this window': 'запуск дозволено в цьому вікні',
    'not armed': 'запуск не дозволено',
    'due': 'початок',
    'Arm permits one attempt in the saved time window while this assistant stays open. '
    'There is no startup service or automatic replay. Restored, expired or uncertain jobs require explicit review.':
        'Дозвіл запуску дає право на одну спробу в збереженому часовому вікні, поки асистент відкритий. '
        'Немає служби автозапуску або автоматичного повтору. Відновлені, прострочені чи невизначені завдання потребують явного перегляду.',
    'Choose a saved concrete schedule.': 'Виберіть збережений конкретний розклад.',
    'This plan exceeds the native review allowance. Review it with the existing assistant CLI.':
        'План перевищує допустимий обсяг перегляду у вікні. Перегляньте його в наявному CLI асистента.',
    'Job': 'Завдання', 'State': 'Стан', 'journal': 'журнал',
    'Due UTC': 'Початок UTC', 'Expires UTC': 'Кінець UTC',
    'Plan SHA256': 'SHA256 плану', 'Schedule SHA256': 'SHA256 розкладу',
    '&Arm selected for this window': 'Дозволити запуск вибраного в цьому вікні (&A)',
    '&Disable saved time': 'Вимкнути збережений розклад (&D)',
    '&Close review': 'Закрити перегляд (&C)',
}


def plan_text(plan):
    value = json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False)
    if len(value) > MAX_REVIEW_CHARACTERS:
        raise ValueError('This plan exceeds the native review allowance. Review it with the existing assistant CLI.')
    return value


def choose_time(parent, plan, plan_sha256):
    """Return only a chosen UTC window after the exact plan is displayed."""
    import wx
    _ = dialog_translator(parent, _UK)
    try:
        displayed = plan_text(plan)
    except (ValueError, TypeError) as error:
        raise ValueError(_(str(error))) from error
    dialog = wx.Dialog(parent, title=_('Schedule this exact reviewed plan'),
                       size=(860, 720), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    try:
        dialog.SetName(_('Assistant schedule time'))
        layout = wx.BoxSizer(wx.VERTICAL)
        def field(label, value, style=0, proportion=0):
            layout.Add(wx.StaticText(dialog, label=_(label)), 0, wx.ALL, 4)
            control = wx.TextCtrl(dialog, value=value, style=style)
            control.SetName(_(label))
            layout.Add(control, proportion, wx.ALL | wx.EXPAND, 4)
            return control
        preview = field('Exact reviewed plan and scope', displayed, wx.TE_MULTILINE | wx.TE_READONLY, 1)
        field('Approved plan SHA256', plan_sha256, wx.TE_READONLY)
        due = field('Start time in UTC with Z or +00:00',
                    (datetime.now(timezone.utc) + timedelta(minutes=5)).replace(microsecond=0).isoformat())
        late = field('Start-window allowance in seconds; 1 to 86400', '3600')
        layout.Add(wx.StaticText(dialog, label=_(
            'Saving a time does not run or arm the job. Open Local schedules and explicitly arm it for this window. '
            'Closing the assistant disarms it; missed or uncertain attempts need review.')), 0, wx.ALL | wx.EXPAND, 5)
        row = wx.BoxSizer(wx.HORIZONTAL)
        result, settled = [None], [False]
        def finish(code):
            if not settled[0]:
                settled[0] = True
                dialog.EndModal(code)
        def accept(event):
            if settled[0]:
                return
            try:
                selected = utc(due.GetValue().strip())
            except (ValueError, OverflowError):
                wx.MessageBox(_('Use a valid UTC start time with Z or +00:00.'),
                              _('Schedule time needs review'), wx.OK | wx.ICON_ERROR, dialog)
                return
            try:
                allowance = int(late.GetValue())
                if not 1 <= allowance <= MAX_LATENESS_SECONDS:
                    raise ValueError
            except (ValueError, OverflowError):
                wx.MessageBox(_('Choose a start-window allowance from one second to one day.'),
                              _('Schedule time needs review'), wx.OK | wx.ICON_ERROR, dialog)
                return
            result[0] = selected, allowance
            finish(wx.ID_OK)
        for label, identity, callback in (
                ('&Save time only', wx.ID_OK, accept),
                ('&Cancel', wx.ID_CANCEL, lambda event: finish(wx.ID_CANCEL))):
            button = wx.Button(dialog, id=identity, label=_(label))
            button.SetName(accessible_caption(_(label)))
            button.Bind(wx.EVT_BUTTON, callback)
            row.Add(button, 0, wx.ALL, 4)
        layout.Add(row)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        preview.SetFocus()
        return result[0] if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def choose_schedule(parent, rows, armed=()):
    """Return an exact id/hash action; all state access stays in the caller worker."""
    import wx
    _ = dialog_translator(parent, _UK)
    rows = tuple(rows)
    if not rows:
        raise ValueError(_('No local schedules have been saved. Preview a plan, then choose Schedule reviewed plan.'))
    dialog = wx.Dialog(parent, title=_('Local schedules — foreground arming'),
                       size=(900, 760), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    try:
        dialog.SetName(_('Assistant local schedules'))
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=_('Saved concrete schedules')), 0, wx.ALL, 4)
        choices = wx.ListBox(dialog, choices=[
            f'{view.id}; {view.state}; {_("due")} {view.due}; '
            + (_('armed in this window') if view.id in armed else _('not armed'))
            for view, plan in rows], style=wx.LB_SINGLE)
        choices.SetName(_('Saved concrete schedules'))
        layout.Add(choices, 1, wx.EXPAND | wx.ALL, 5)
        layout.Add(wx.StaticText(dialog, label=_('Exact scheduled plan and permission scope')), 0, wx.ALL, 4)
        detail = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY)
        detail.SetName(_('Exact scheduled plan and permission scope'))
        layout.Add(detail, 2, wx.EXPAND | wx.ALL, 5)
        layout.Add(wx.StaticText(dialog, label=_(
            'Arm permits one attempt in the saved time window while this assistant stays open. '
            'There is no startup service or automatic replay. Restored, expired or uncertain jobs require explicit review.')),
            0, wx.EXPAND | wx.ALL, 5)
        result, buttons, reviewed, settled = [None], {}, [None], [False]
        def finish(code):
            if not settled[0]:
                settled[0] = True
                dialog.EndModal(code)
        def refresh(event=None):
            if settled[0]:
                return
            reviewed[0] = None
            for button in buttons.values():
                button.Disable()
            try:
                index = choices.GetSelection()
                if not 0 <= index < len(rows):
                    raise ValueError('Choose a saved concrete schedule.')
                view, plan = rows[index]
                shown = plan_text(plan)
                detail.ChangeValue(
                    f'{_("Job")}: {view.id}\n{_("State")}: {view.state}; {_("journal")}: {view.job_status}\n'
                    f'{_("Due UTC")}: {view.due}\n{_("Expires UTC")}: {view.expires}\n'
                    f'{_("Plan SHA256")}: {view.plan_sha256}\n{_("Schedule SHA256")}: {view.schedule_sha256}\n'
                    f'{view.message}\n\n{shown}')
                reviewed[0] = index, view
                buttons['arm'].Enable(view.state == 'pending' and view.local_binding_valid)
                buttons['disable'].Enable(True)
            except (ValueError, TypeError) as error:
                detail.ChangeValue(_(str(error)))
        def act(action):
            if settled[0]:
                return
            # A queued button event must never act on a different row than the
            # exact plan currently displayed. Refresh only; require another action.
            if reviewed[0] is None or choices.GetSelection() != reviewed[0][0]:
                refresh()
                return
            reviewed_index, view = reviewed[0]
            if action == 'arm' and (view.state != 'pending' or not view.local_binding_valid):
                return
            result[0] = action, view.id, view.schedule_sha256
            finish(wx.ID_OK)
        row = wx.BoxSizer(wx.HORIZONTAL)
        for key, label in (('arm', '&Arm selected for this window'), ('disable', '&Disable saved time')):
            button = wx.Button(dialog, label=_(label))
            button.SetName(accessible_caption(_(label)))
            button.Bind(wx.EVT_BUTTON, lambda event, key=key: act(key))
            row.Add(button, 0, wx.ALL, 4)
            buttons[key] = button
        close = wx.Button(dialog, id=wx.ID_CANCEL, label=_('&Close review'))
        close.SetName(accessible_caption(_('&Close review')))
        close.Bind(wx.EVT_BUTTON, lambda event: finish(wx.ID_CANCEL))
        row.Add(close, 0, wx.ALL, 4)
        layout.Add(row)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        choices.Bind(wx.EVT_LISTBOX, refresh)
        choices.SetSelection(0)
        refresh()
        choices.SetFocus()
        return result[0] if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()
