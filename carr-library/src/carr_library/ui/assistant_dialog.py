"""One native local assistant, delegating audio to the existing Studio service."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading

from .studio_dialog_language import dialog_translator, accessible_caption


_UK = {
    "Local assistant — review and run a bounded plan": "Локальний асистент — перегляд і виконання обмеженого плану",
    "&Library scope": "Область бібліотеки (&L)",
    "Create a new library / list libraries only": "Створити нову бібліотеку / лише перелічити бібліотеки",
    "Allowed &input folder (optional; no other folders are readable)": "Дозволена вхідна папка (необов’язково; інші папки не читаються) (&I)",
    "Chosen &output folder (required for audio, extraction or backup)": "Вибрана вихідна папка (обов’язково для аудіо, вилучення даних або резервування) (&O)",
    "Choose input folder": "Вибрати вхідну папку",
    "Choose output folder": "Вибрати вихідну папку",
    "Choose a local folder": "Виберіть локальну папку",
    "Allow a complete backup of all my libraries for this plan": "Дозволити повну резервну копію всіх моїх бібліотек для цього плану",
    "Allow a complete backup of all libraries for this plan": "Дозволити повну резервну копію всіх бібліотек для цього плану",
    "Per-operation output and audio working-disk budget (MiB)": "Ліміт дискового простору для результатів і робочих аудіофайлів на операцію (МіБ)",
    "Maximum files per operation": "Максимум файлів на операцію",
    "Time budget for each run or resume (seconds)": "Ліміт часу кожного запуску або продовження (секунди)",
    "&Goal — guided English/Ukrainian commands or typed JSON plan": "Мета — команди англійською чи українською або типізований план JSON (&G)",
    "Plan pre&view and actual results": "Перегляд плану та фактичні результати (&V)",
    "LOCAL ONLY. Nothing executes until you review the plan and choose Run.": "ЛИШЕ ЛОКАЛЬНО. Нічого не виконується, доки ви не переглянете план і не виберете «Запустити».",
    "&Preview plan": "Переглянути план (&P)",
    "Propose with local &model": "Запропонувати план локальною моделлю (&M)",
    "Propose exact Studio script...": "Запропонувати точний сценарій студії...",
    "Selected Studio script": "Вибраний сценарій студії",
    "Paste the complete Studio script. The captured text stays local; the model receives only its SHA-256 identifier, the goal and selected non-narration draft settings.": "Вставте повний сценарій студії. Введений текст залишається локально; модель отримує лише його ідентифікатор SHA-256, мету та вибрані параметри чернетки без тексту озвучки.",
    "Send this goal to {endpoint} using {model}?\n\nThe exact Studio script stays local. Only its SHA-256 identifier, the goal, fixed instructions and selected non-narration draft settings are sent. Review and Run remain separate.": "Передати цю мету до {endpoint}, використовуючи модель {model}?\n\nТочний сценарій студії залишається локально. Передаються лише його ідентифікатор SHA-256, мета, фіксовані інструкції та вибрані параметри чернетки без тексту озвучки. Перегляд і запуск залишаються окремими.",
    "Choose either exact Studio script or exact narration text, not both.": "Виберіть точний сценарій студії або точний текст озвучки, але не обидва.",
    "The goal or selected scope changed before the proposal was sent.": "Мета або вибрана область дозволів змінилася до надсилання пропозиції.",
    "&Run / resume": "Запустити / продовжити (&R)",
    "P&ause": "Призупинити (&A)",
    "Saved &jobs": "Збережені завдання (&J)",
    "&Help": "Довідка (&H)",
    "&Close": "Закрити (&C)",
    "Schedule reviewed plan...": "Запланувати переглянутий план...",
    "Local schedules...": "Локальні розклади...",
    "Disarm this window": "Вимкнути автоматичний запуск у цьому вікні",
    "Workflow templates...": "Шаблони робочих процесів...",
    "Open result in Audio Studio...": "Відкрити результат в аудіостудії...",
    "Choose a completed audio plan.": "Виберіть завершений аудіоплан.",
    "Open result in Audio Studio": "Відкрити результат в аудіостудії",
    "Choose the default local voice for this production.": "Виберіть типовий локальний голос для цієї постановки.",
    "Production voice": "Голос постановки",
    "Choose the local service that may receive this goal. Only a proposal is requested.": "Виберіть локальний сервіс, якому дозволено передати цю мету. Запитується лише пропозиція плану.",
    "Local model proposal": "Пропозиція локальної моделі",
    "Request a local proposal": "Запитати локальну пропозицію",
    "Send this goal to {endpoint} using {model}?\n\nOnly the goal, fixed planning instructions and any explicitly selected draft settings are sent. No library or source document is attached. Returned steps remain unapproved until you preview and run them.": "Передати цю мету до {endpoint}, використовуючи модель {model}?\n\nПередаються лише мета, фіксовані інструкції планування та явно вибрані налаштування чернетки. Бібліотека або вихідний документ не додаються. Повернуті кроки залишаються незатвердженими, доки ви не переглянете й не запустите їх.",
    "Choose a saved local plan.": "Виберіть збережений локальний план.",
    "Assistant jobs": "Завдання асистента",
    "Local assistant commands": "Команди локального асистента",
    "Checking the proposed operations and configured local voices. Nothing has run.": "Перевіряються запропоновані операції й налаштовані локальні голоси. Нічого не виконано.",
    "Preview cancelled or discarded because the goal, scope or library changed. Preview again.": "Перегляд скасовано або відкинуто через зміну мети, області дозволів чи бібліотеки. Перегляньте план повторно.",
    "Preview cancelled before choosing a voice. Nothing has run.": "Перегляд скасовано до вибору голосу. Нічого не виконано.",
    "Waiting for the selected local model. No assistant operation has been approved.": "Очікування вибраної локальної моделі. Жодну операцію асистента не затверджено.",
    "Local proposal cancelled or discarded because the goal, scope or library changed. Nothing was submitted.": "Локальну пропозицію скасовано або відкинуто через зміну мети, області дозволів чи бібліотеки. Нічого не подано на виконання.",
    "The library changed. Reopen the assistant to review schedules.": "Бібліотека змінилася. Відкрийте асистента повторно, щоб переглянути розклади.",
    "The library changed. Saved schedules remain unarmed.": "Бібліотека змінилася. Автоматичний запуск збережених розкладів не активовано.",
    "Schedule action stopped. Inspect the retained job before another action.": "Дію розкладу зупинено. Перегляньте збережене завдання перед наступною дією.",
    "Preview the current exact goal and scope before saving a time.": "Перегляньте поточну мету й точну область дозволів перед збереженням часу.",
    "The selected job or plan changed. Review its time again.": "Вибране завдання або план змінилися. Перегляньте час повторно.",
    "The selected job or scope changed during review. Nothing was scheduled.": "Вибране завдання або область дозволів змінилися під час перегляду. Нічого не заплановано.",
    "The library changed. All foreground schedules were disarmed.": "Бібліотека змінилася. Автоматичний запуск усіх розкладів цього вікна вимкнено.",
    "The library location changed. Reopen the assistant.": "Розташування бібліотеки змінилося. Відкрийте асистента повторно.",
    "Restored plan requires review and a new approval; its original paths were preserved.": "Відновлений план потребує перегляду й нового дозволу; його початкові шляхи збережено.",
    "Original approved scope and steps:": "Початкова затверджена область дозволів і кроки:",
    "The goal field contains an unapproved copy of the original steps. Choose the current library and input/output folders, edit path arguments if necessary, then choose Preview and Run to approve a new job. The saved job and its original permissions remain unchanged.": "Поле мети містить незатверджену копію початкових кроків. Виберіть поточну бібліотеку та вхідну й вихідну папки, за потреби змініть шляхи, потім виберіть «Переглянути план» і «Запустити», щоб дозволити нове завдання. Збережене завдання та його початкові дозволи залишаються незмінними.",
    "The current plan changed. Preview it again before opening workflow templates.": "Поточний план змінився. Перегляньте його повторно перед відкриттям шаблонів.",
}



_AUDIO_DRAFT_UK = {
    '&Draft settings...': 'Параметри &чернетки...',
    'Audio draft settings': 'Параметри аудіочернетки',
    'Audio settings for next model proposal': 'Параметри аудіо для наступної пропозиції моделі',
    'No audio settings selected.': 'Параметри аудіо не вибрано.',
    'Not selected': 'Не вибрано',
    'Use my exact narration text': 'Використати мій точний текст озвучки',
    'Exact narration text (narration mode)': 'Точний текст озвучки (режим озвучки)',
    'When checked, this exact text is used in narration mode. Otherwise the model supplies the text.':
        'Якщо вибрано, цей точний текст використовується в режимі озвучки. Інакше текст пропонує модель.',
    'Exact user-authored narration text': 'Точний авторський текст озвучки',
    'characters': 'символів',
    'Narration mode': 'Режим озвучки',
    'Leave title or language blank to leave it unselected. These choices apply only to one audio draft from the next model proposal.':
        'Залиште назву або мову порожньою, якщо її не вибрано. Ці параметри стосуються лише однієї аудіочернетки з наступної пропозиції моделі.',
    'Invalid audio draft settings': 'Некоректні параметри аудіочернетки',
    'Choose a listed format and stems option.': 'Виберіть формат і варіант доріжок зі списків.',
    'Assistant inputs changed while the settings dialog was open. Open Draft settings again.':
        'Дані помічника змінилися, поки було відкрито параметри. Відкрийте параметри чернетки ще раз.',
    'Settings changed for the next model proposal. The existing draft was not changed. Request a new proposal to apply these choices; Preview uses the current editable plan.':
        'Параметри змінено для наступної пропозиції моделі. Наявну чернетку не змінено. Запитайте нову пропозицію, щоб застосувати цей вибір; попередній перегляд використовує поточний редагований план.',
}


def _audio_draft_text(language, message):
    from .studio_labels import studio_text
    return (_AUDIO_DRAFT_UK.get(message, studio_text(language, message))
            if language == 'uk' else message)


def _audio_selection_summary(selection, language):
    values = {} if selection is None else selection.to_dict()
    heading = _audio_draft_text(language, 'Audio settings for next model proposal')
    if not values:
        return heading + ': ' + _audio_draft_text(language, 'No audio settings selected.')
    labels = {'title': 'Project title', 'language': 'Language code, for example uk, sk or en',
              'format': 'Audio output format', 'stems': 'Separate WAV stems'}
    rows = []
    for key, value in values.items():
        if key == 'narration_text':
            rows.append(_audio_draft_text(language, 'Exact user-authored narration text') + ': '
                        + str(len(value)) + ' ' + _audio_draft_text(language, 'characters') + '; '
                        + _audio_draft_text(language, 'Narration mode'))
            continue
        shown = (_audio_draft_text(language, 'Keep separate WAV stems' if value else 'Master only')
                 if key == 'stems' else json.dumps(value, ensure_ascii=False))
        rows.append(_audio_draft_text(language, labels[key]) + ': ' + shown)
    return heading + ': ' + '; '.join(rows)


def _choose_audio_draft_settings(parent, previous, *, language='en'):
    """Return an accepted immutable selection, or the untouched previous value."""
    import wx
    from ..assistant.llm import AudioDraftSelection
    from ..audio.models import FORMATS
    label = lambda message: _audio_draft_text(language, message)
    initial = {} if previous is None else previous.to_dict()
    dialog = wx.Dialog(parent, title=label('Audio draft settings'))
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        hint = wx.StaticText(dialog, label=label(
            'Leave title or language blank to leave it unselected. These choices apply only to one audio draft from the next model proposal.'))
        hint.Wrap(500)
        layout.Add(hint, 0, wx.ALL, 8)
        fields = {}
        for key, title in (('title', 'Project title'),
                           ('language', 'Language code, for example uk, sk or en')):
            name = label(title)
            layout.Add(wx.StaticText(dialog, label=name), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            control = wx.TextCtrl(dialog, value=initial.get(key, ''))
            control.SetName(name)
            layout.Add(control, 0, wx.EXPAND | wx.ALL, 8)
            fields[key] = control
        choices = (
            ('format', 'Audio output format', (None, *FORMATS),
             ('Not selected', *(value.upper() for value in FORMATS))),
            ('stems', 'Separate WAV stems', (None, True, False),
             ('Not selected', 'Keep separate WAV stems', 'Master only')),
        )
        for key, title, values, names in choices:
            name = label(title)
            layout.Add(wx.StaticText(dialog, label=name), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            control = wx.Choice(dialog, choices=[label(item) for item in names])
            control.SetName(name)
            control.SetSelection(values.index(initial.get(key)))
            layout.Add(control, 0, wx.EXPAND | wx.ALL, 8)
            fields[key] = control
        narration_enabled = wx.CheckBox(dialog, label=label('Use my exact narration text'))
        narration_enabled.SetName(label('Use my exact narration text'))
        narration_enabled.SetValue('narration_text' in initial)
        layout.Add(narration_enabled, 0, wx.ALL, 8)
        narration_hint = wx.StaticText(dialog, label=label(
            'When checked, this exact text is used in narration mode. Otherwise the model supplies the text.'))
        narration_hint.Wrap(480)
        layout.Add(narration_hint, 0, wx.LEFT | wx.RIGHT, 8)
        narration_name = label('Exact narration text (narration mode)')
        layout.Add(wx.StaticText(dialog, label=narration_name), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        narration = wx.TextCtrl(dialog, value=initial.get('narration_text', ''),
                                style=wx.TE_MULTILINE, size=(500, 120))
        narration.SetName(narration_name)
        narration.Enable(narration_enabled.GetValue())
        layout.Add(narration, 0, wx.EXPAND | wx.ALL, 8)
        def change_narration(event):
            narration.Enable(narration_enabled.GetValue())
            if narration_enabled.GetValue():
                narration.SetFocus()
        narration_enabled.Bind(wx.EVT_CHECKBOX, change_narration)
        layout.Add(dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 8)
        dialog.SetSizerAndFit(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        fields['title'].SetFocus()
        while dialog.ShowModal() == wx.ID_OK:
            try:
                values = {}
                for key in ('title', 'language'):
                    value = fields[key].GetValue()
                    values[key] = value if value.strip() else None
                for key, _, options, _ in choices:
                    index = fields[key].GetSelection()
                    if not 0 <= index < len(options):
                        raise ValueError(label('Choose a listed format and stems option.'))
                    values[key] = options[index]
                # An enabled passage is exact user authority, including whitespace.
                values['narration_text'] = narration.GetValue() if narration_enabled.GetValue() else None
                selected = AudioDraftSelection(**values)
                return True, selected if selected.to_dict() else None
            except (TypeError, ValueError) as error:
                wx.MessageBox(str(error), label('Invalid audio draft settings'),
                              style=wx.OK | wx.ICON_ERROR, parent=dialog)
                fields['title'].SetFocus()
        return False, previous
    finally:
        dialog.Destroy()


def show_assistant(frame, *, production=None, on_ready=None):
    import wx
    from ..assistant import AssistantService, Scope, HELP, Plan, Step
    from ..assistant.production import LocalProduction
    from ..assistant.studio_handoff import studio_results as studio_result_snapshot, current_studio_result
    _ = dialog_translator(frame, _UK)
    cancel = threading.Event()
    dialog = wx.Dialog(frame, title=_('Local assistant — review and run a bounded plan'), size=(900, 850),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(_('Local assistant — review and run a bounded plan'))
    layout = wx.BoxSizer(wx.VERTICAL)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='local-assistant')
    alive, busy, plan, job_id = True, False, None, None
    busy_kind, revision, approved_inputs = None, 0, None
    studio_results = ()
    model_goal = None  # Session-only source; never added to execution scope or persisted.
    audio_selection = model_selection = None  # Next request choices and captured draft provenance.
    ui_language = getattr(frame, 'ui_language', 'en')
    progress = getattr(frame, 'operation_progress', None)
    progress_token = None
    bound_library = frame.library
    bound_root = Path(bound_library.root).absolute()
    root_info = bound_root.stat()
    root_identity = root_info.st_dev, root_info.st_ino
    workspaces = frame.library.workspaces()

    def field(label, cls=wx.TextCtrl, proportion=0, **kwargs):
        label = _(label)
        layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.TOP, 5)
        control = cls(dialog, **kwargs)
        control.SetName(accessible_caption(label))
        layout.Add(control, proportion, wx.ALL | wx.EXPAND, 5)
        return control

    scope_choice = field('&Library scope', wx.Choice,
        choices=[_('Create a new library / list libraries only')] + [row.name for row in workspaces])
    current = frame.active[0] if frame.active else None
    scope_choice.SetSelection(next((i + 1 for i, row in enumerate(workspaces) if row.id == current), 0))
    input_folder = field('Allowed &input folder (optional; no other folders are readable)')
    output_folder = field('Chosen &output folder (required for audio, extraction or backup)')
    choose_row = wx.BoxSizer(wx.HORIZONTAL)
    folder_buttons = []
    for label, target in [('Choose input folder', input_folder), ('Choose output folder', output_folder)]:
        label = _(label)
        button = wx.Button(dialog, label=label)
        button.SetName(accessible_caption(label))
        def choose(event, target=target):
            picker = wx.DirDialog(dialog, _('Choose a local folder'))
            try:
                if picker.ShowModal() == wx.ID_OK:
                    target.SetValue(picker.GetPath())
            finally:
                picker.Destroy()
        button.Bind(wx.EVT_BUTTON, choose)
        choose_row.Add(button, 0, wx.ALL, 4)
        folder_buttons.append(button)
    layout.Add(choose_row)
    full_backup = wx.CheckBox(dialog, label=_('Allow a complete backup of all my libraries for this plan'))
    full_backup.SetName(_('Allow a complete backup of all libraries for this plan'))
    layout.Add(full_backup, 0, wx.ALL, 5)
    budget = field('Per-operation output and audio working-disk budget (MiB)', value='1024')
    file_budget = field('Maximum files per operation', value='5000')
    deadline = field('Time budget for each run or resume (seconds)', value='3600')
    settings_row = wx.BoxSizer(wx.HORIZONTAL)
    settings_button = wx.Button(dialog, label=_audio_draft_text(ui_language, '&Draft settings...'))
    settings_button.SetName(_audio_draft_text(ui_language, '&Draft settings...').replace('&', ''))
    settings_summary = wx.TextCtrl(dialog, value=_audio_selection_summary(None, ui_language),
                                   style=wx.TE_READONLY)
    settings_summary.SetName(_audio_draft_text(ui_language, 'Audio settings for next model proposal'))
    settings_row.Add(settings_button, 0, wx.ALL, 5)
    settings_row.Add(settings_summary, 1, wx.ALL | wx.EXPAND, 5)
    layout.Add(settings_row, 0, wx.EXPAND)
    instruction = field('&Goal — guided English/Ukrainian commands or typed JSON plan', proportion=1,
                        style=wx.TE_MULTILINE, value='Покажи бібліотеки')
    review = field('Plan pre&view and actual results', proportion=1, style=wx.TE_MULTILINE | wx.TE_READONLY,
                   value=_('LOCAL ONLY. Nothing executes until you review the plan and choose Run.'))
    row = wx.BoxSizer(wx.HORIZONTAL)
    buttons = {}
    for identity, label in [('preview', '&Preview plan'), ('model', 'Propose with local &model'),
                             ('run', '&Run / resume'), ('pause', 'P&ause'),
                             ('jobs', 'Saved &jobs'), ('help', '&Help'), ('close', '&Close')]:
        label = _(label)
        button = wx.Button(dialog, label=label)
        button.SetName(accessible_caption(label))
        buttons[identity] = button
        row.Add(button, 0, wx.ALL, 4)
    layout.Add(row)
    script_label = _('Propose exact Studio script...')
    buttons['model_script'] = wx.Button(dialog, label=script_label)
    buttons['model_script'].SetName(accessible_caption(script_label))
    layout.Add(buttons['model_script'], 0, wx.ALL, 4)
    schedule_row = wx.BoxSizer(wx.HORIZONTAL)
    for identity, label in (('schedule', 'Schedule reviewed plan...'),
                            ('schedules', 'Local schedules...'),
                            ('disarm', 'Disarm this window'),
                            ('templates', 'Workflow templates...'),
                            ('studio', 'Open result in Audio Studio...')):
        label = _(label)
        button = wx.Button(dialog, label=label)
        button.SetName(accessible_caption(label))
        buttons[identity] = button
        schedule_row.Add(button, 0, wx.ALL, 4)
    layout.Add(schedule_row)
    buttons['schedule'].Disable()
    buttons['disarm'].Disable()
    buttons['studio'].Disable()
    dialog.SetSizer(layout)
    buttons['run'].Disable()
    buttons['pause'].Disable()

    def report(value):
        if alive:
            review.ChangeValue(str(value))

    def library_current():
        try:
            info = bound_root.stat()
            return (frame.library is bound_library and Path(bound_library.root).absolute() == bound_root
                    and (info.st_dev, info.st_ino) == root_identity
                    and not getattr(frame, '_closing', False))
        except (OSError, ValueError, RuntimeError, AttributeError):
            return False

    def stopped():
        return cancel.is_set() or not alive or not library_current()

    production = production or LocalProduction(bound_root, cancelled=stopped)
    service = AssistantService(bound_library, production=production, validation_cancelled=stopped)
    from ..assistant.scheduling import ScheduleManager, ScheduleSession
    schedule_manager = ScheduleManager(service)
    schedule_session = ScheduleSession(schedule_manager)
    schedule_timer = None

    def input_identity():
        return (scope_choice.GetSelection(), input_folder.GetValue(), output_folder.GetValue(),
                full_backup.GetValue(), instruction.GetValue(), budget.GetValue(),
                file_budget.GetValue(), deadline.GetValue(),
                tuple(sorted(audio_selection.to_dict().items())) if audio_selection is not None else ())

    def invalidate(event=None):
        nonlocal plan, job_id, approved_inputs, revision, studio_results
        revision += 1
        plan, job_id, approved_inputs = None, None, None
        studio_results = ()
        if busy_kind in ('preview', 'model'):
            cancel.set()
        buttons['run'].Disable()
        buttons['schedule'].Disable()
        buttons['studio'].Disable()
        if event is not None:
            event.Skip()

    def draft_settings(event=None):
        nonlocal audio_selection, proposal_modal_active
        if busy or not alive or not library_current() or proposal_modal_active:
            return
        captured_inputs, captured_revision = input_identity(), revision
        opening_plan, opening_job, opening_results = plan, job_id, studio_results
        proposal_modal_active = True
        restore_focus = False

        def original_state():
            # A native modal pumps events. Its late completion must not
            # replace another review or steal focus from its owner.
            return (alive and not busy and captured_revision == revision
                    and plan is opening_plan and job_id is opening_job
                    and studio_results is opening_results)

        try:
            accepted, selected = _choose_audio_draft_settings(dialog, audio_selection, language=ui_language)
            if not original_state():
                return
            if not library_current() or captured_inputs != input_identity():
                raise ValueError(_audio_draft_text(ui_language,
                    'Assistant inputs changed while the settings dialog was open. Open Draft settings again.'))
            if accepted and selected != audio_selection:
                audio_selection = selected
                invalidate()
                settings_summary.ChangeValue(_audio_selection_summary(audio_selection, ui_language))
                report(_audio_draft_text(ui_language,
                    'Settings changed for the next model proposal. The existing draft was not changed. Request a new proposal to apply these choices; Preview uses the current editable plan.'))
            restore_focus = True
        except (TypeError, ValueError, OSError) as error:
            if original_state():
                # Do not leave an enabled Run button beside an error that
                # replaced the actual approved review.
                invalidate()
                report(error)
                restore_focus = True
        finally:
            proposal_modal_active = False
            if restore_focus and alive and not busy and library_current():
                settings_button.SetFocus()

    def change_busy(kind):
        nonlocal busy, busy_kind
        busy_kind, busy = kind, kind is not None
        for key in ('preview', 'model', 'model_script', 'jobs', 'schedules', 'templates'):
            buttons[key].Enable(not busy)
        buttons['run'].Enable(not busy and (plan is not None or job_id is not None))
        buttons['schedule'].Enable(not busy and (plan is not None or job_id is not None))
        buttons['studio'].Enable(not busy and bool(studio_results))
        buttons['disarm'].Enable(bool(schedule_session.armed) or kind == 'scheduled')
        buttons['pause'].Enable(busy)
        label = ('Cancel &proposal' if kind == 'model' else
                 'Cancel &preview' if kind == 'preview' else '&Pause')
        buttons['pause'].SetLabel(label)
        buttons['pause'].SetName(label.replace('&', ''))
        for control in (scope_choice, instruction, input_folder, output_folder, full_backup,
                        budget, file_budget, deadline, settings_button, *folder_buttons):
            control.Enable(not busy)

    def offer_studio_results(result):
        nonlocal studio_results
        studio_results = studio_result_snapshot(result)
        buttons['studio'].Enable(not busy and bool(studio_results))

    def open_studio_result(event=None):
        if not alive or busy or not library_current() or not studio_results:
            return
        captured = studio_results
        try:
            selected = 0
            if len(captured) > 1:
                picker = wx.SingleChoiceDialog(dialog, _('Choose a completed audio plan.'),
                    _('Open result in Audio Studio'), [f'Plan from result {index}' for index, _, _ in captured])
                try:
                    selected = picker.GetSelection() if picker.ShowModal() == wx.ID_OK else None
                finally:
                    picker.Destroy()
                if selected is None:
                    if alive and not busy and library_current():
                        review.SetFocus()
                    return
            if (not alive or busy or not 0 <= selected < len(captured)
                    or studio_results is not captured or not library_current()):
                raise ValueError('The reviewed result or library changed. Select the current plan again.')
        except Exception as exc:
            report('The plan could not be opened in Audio Studio. ' + str(exc))
            if alive and not busy and library_current():
                review.SetFocus()
            return

        cancel.clear()
        change_busy('studio-review')
        try:
            future = submit_checked(lambda: current_studio_result(
                service, captured, selected, cancelled=stopped))
        except Exception as exc:
            change_busy(None)
            report('The plan could not be opened in Audio Studio. ' + str(exc))
            review.SetFocus()
            return

        def finish(done):
            def apply():
                if not alive or busy_kind != 'studio-review':
                    return
                change_busy(None)
                try:
                    if stopped() or studio_results is not captured:
                        raise ValueError('The reviewed result or library changed. Select the current plan again.')
                    row = done.result()
                    from ..audio.models import ProductionPlan
                    from .audio_studio import AudioStudioActions
                    actions = getattr(frame, 'audio_studio_actions', None) or AudioStudioActions(frame)
                    plan = ProductionPlan.from_dict(row['production_plan'])
                    defaults = row.get('studio_defaults')
                    if defaults is None:
                        actions.open_plan(plan)
                    else:
                        actions.open_plan(plan, studio_defaults=defaults)
                except Exception as exc:
                    report('The plan could not be opened in Audio Studio. ' + str(exc))
                finally:
                    if alive and not busy and library_current():
                        review.SetFocus()
            post(apply)
        future.add_done_callback(finish)

    def post(callback):
        try:
            wx.CallAfter(callback)
        except RuntimeError:
            # The retained job/ledger owns durable completion, not a destroyed UI.
            pass

    def submit_checked(action):
        # ThreadPoolExecutor may enqueue before a native thread-start failure.
        # That retained item must never execute a mutation after the caller has
        # reported failed admission and a later submission starts a worker.
        admission = threading.Event()
        accepted = [False]
        def admitted_action():
            admission.wait()
            if not accepted[0]:
                raise InterruptedError('Assistant worker admission failed; no operation was dispatched.')
            return action()
        try:
            future = executor.submit(admitted_action)
            accepted[0] = True
            return future
        finally:
            admission.set()

    def selected_scope():
        if not library_current():
            raise ValueError('The library location changed. Reopen the assistant before planning.')
        index = scope_choice.GetSelection()
        if not 0 <= index <= len(workspaces):
            raise ValueError('Choose the library scope.')
        return Scope(workspaces[index - 1].id if index > 0 else None,
                     (Path(input_folder.GetValue()),) if input_folder.GetValue().strip() else (),
                     Path(output_folder.GetValue()) if output_folder.GetValue().strip() else None,
                     allow_create=index == 0, allow_full_backup=full_backup.GetValue(),
                     max_bytes=int(budget.GetValue()) * 1024 ** 2,
                     max_files=int(file_budget.GetValue()),
                     max_seconds=float(deadline.GetValue()))

    def preview(event=None):
        nonlocal plan, job_id, approved_inputs, model_goal, model_selection
        if busy:
            return
        invalidate()
        try:
            scope = selected_scope()
            goal = instruction.GetValue()
            if not goal.lstrip().startswith('{'):
                model_goal = model_selection = None  # A new guided/manual command is not a model draft.
            source_goal, source_selection = model_goal, model_selection
            selected_inputs, selected_revision = input_identity(), revision
            cancel.clear()
            change_busy('preview')
            report(_('Checking the proposed operations and configured local voices. Nothing has run.'))
            def work():
                if stopped():
                    raise InterruptedError('Plan preview cancelled.')
                # Audio plan validation may discover a cold local runtime. Keep
                # that existing service and voice path off the event thread.
                candidate = service.preview(goal, scope, cancelled=stopped)
                if stopped():
                    raise InterruptedError('Plan preview cancelled.')
                voices = None
                if any(step.tool == 'audio.produce' and not step.arguments.get('voice_ids')
                       and 'script' not in step.arguments for step in candidate.steps):
                    from ..audio.engines import _invoke
                    voices = tuple(item for item in _invoke(production.voices, cancelled=stopped)
                                   if item.available)
                if stopped():
                    raise InterruptedError('Plan preview cancelled.')
                return candidate, voices
            future = submit_checked(work)
        except Exception as exc:
            change_busy(None)
            invalidate()
            report(str(exc))
            review.SetFocus()
            return

        def finish(done):
            def apply():
                nonlocal plan, job_id, approved_inputs
                if not alive:
                    return
                if (stopped() or selected_revision != revision
                        or selected_inputs != input_identity()):
                    change_busy(None)
                    invalidate()
                    report(_('Preview cancelled or discarded because the goal, scope or library changed. Preview again.'))
                    return
                try:
                    candidate, voices = done.result()
                    if voices is not None:
                        if not voices:
                            raise ValueError('Install and choose a local voice before narration.')
                        choice = wx.SingleChoiceDialog(dialog,
                            _('Choose the default local voice for this production.'), _('Production voice'),
                            [v.name + '; ' + ', '.join(v.languages) for v in voices])
                        try:
                            if choice.ShowModal() != wx.ID_OK:
                                change_busy(None)
                                report(_('Preview cancelled before choosing a voice. Nothing has run.'))
                                return
                            selected = choice.GetSelection()
                        finally:
                            choice.Destroy()
                        if not 0 <= selected < len(voices):
                            raise ValueError('Choose an available local voice before narration.')
                        selected_voice = voices[selected]

                        def bind_selected(step):
                            if (step.tool != 'audio.produce' or step.arguments.get('voice_ids')
                                    or 'script' in step.arguments):
                                return step
                            args = {**step.arguments, 'voice_ids': [selected_voice.id]}
                            if 'language' not in args:
                                # Bind the first language from the catalogue the
                                # user actually saw. A fresh worker review may
                                # reject it, but must never silently select a
                                # different language after the choice dialog.
                                if not selected_voice.languages:
                                    raise ValueError('Select an explicit language for the reviewed voice.')
                                args['language'] = selected_voice.languages[0]
                            return Step(step.tool, args)

                        steps = tuple(bind_selected(step) for step in candidate.steps)
                        candidate = Plan(scope, steps, candidate.summary)
                        def validate_selected():
                            if stopped():
                                raise InterruptedError('Selected-voice preview cancelled.')
                            # Even a custom registry or renewed manifest may
                            # need I/O here. Keep revalidation on this worker.
                            reviewed = service.review(candidate, cancelled=stopped)
                            if stopped():
                                raise InterruptedError('Selected-voice preview cancelled.')
                            return reviewed, None
                        future = submit_checked(validate_selected)
                        future.add_done_callback(finish)
                        return
                    if (stopped() or selected_revision != revision
                            or selected_inputs != input_identity()):
                        raise ValueError('The goal or selected scope changed. Preview the current inputs again.')
                    document = candidate.to_dict()
                    if source_goal is not None:
                        from ..assistant.proposal_review import format_model_proposal_review
                        _review_kind, review_text = format_model_proposal_review(
                            source_goal, document, language=getattr(frame, 'ui_language', 'en'), reviewed=True,
                            audio_selection=source_selection)
                    else:
                        review_text = ('LOCAL ONLY — no remote services or charges.\n\n' +
                                       json.dumps(document, ensure_ascii=False, indent=2) +
                                       '\n\nChoose Run to authorize these operations inside these directories.')
                    # Do not expose Run or Schedule before the exact final review is displayed.
                    report(review_text)
                    if (stopped() or selected_revision != revision
                            or selected_inputs != input_identity()):
                        raise ValueError('The goal or selected scope changed. Preview the current inputs again.')
                    plan, job_id = candidate, None
                    approved_inputs = selected_inputs, selected_revision
                    change_busy(None)
                except Exception as exc:
                    change_busy(None)
                    invalidate()
                    report(str(exc))
                review.SetFocus()
            post(apply)
        future.add_done_callback(finish)

    proposal_modal_active = False

    def propose(event=None, *, select_script=False):
        nonlocal model_goal, model_selection, proposal_modal_active
        if busy or not alive or proposal_modal_active:
            return
        from uuid import uuid4
        from ..assistant.llm import local_plan_request, propose_local_plan
        from ..providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway
        opening_revision = revision
        opening_plan, opening_job, opening_results = plan, job_id, studio_results
        started = False
        proposal_modal_active = True

        def original_state():
            # Native modal dialogs pump events: do not replace a newer review,
            # job or Studio result when an older picker returns.
            return (alive and not busy and revision == opening_revision
                    and plan is opening_plan and job_id == opening_job
                    and studio_results is opening_results)

        try:
            scope = selected_scope()
            goal = instruction.GetValue()
            selected_inputs = input_identity()
            captured_selection = audio_selection
            def require_current():
                if (not original_state() or not library_current()
                        or selected_inputs != input_identity()):
                    raise ValueError(_('The goal or selected scope changed before the proposal was sent.'))
            source_arguments = {}
            if select_script:
                if captured_selection is not None and captured_selection.narration_text is not None:
                    raise ValueError(_('Choose either exact Studio script or exact narration text, not both.'))
                source_picker = wx.TextEntryDialog(dialog,
                    _('Paste the complete Studio script. The captured text stays local; the model receives only its SHA-256 identifier, the goal and selected non-narration draft settings.'),
                    _('Selected Studio script'), style=wx.OK | wx.CANCEL | wx.TE_MULTILINE)
                try:
                    if source_picker.ShowModal() != wx.ID_OK:
                        return
                    source_arguments = {'selected_script': source_picker.GetValue()}
                finally:
                    source_picker.Destroy()
                require_current()
            request = local_plan_request(goal, audio_selection=captured_selection, **source_arguments)
            store = ProfileStore(bound_root / 'api-connections.json')
            profiles = tuple(profile for profile in store.profiles()
                             if profile.local and profile.provider == 'openai-compatible'
                             and profile.capabilities == ('llm',))
            if not profiles:
                raise ValueError('Add an explicit loopback language-model profile in AI and API connections first. '
                                 'No model or service is started automatically.')
            picker = wx.SingleChoiceDialog(dialog,
                _('Choose the local service that may receive this goal. Only a proposal is requested.'),
                _('Local model proposal'), [profile.name + '; ' + profile.endpoint + '; ' + profile.model
                                         for profile in profiles])
            try:
                if picker.ShowModal() != wx.ID_OK:
                    return
                index = picker.GetSelection()
            finally:
                picker.Destroy()
            if not 0 <= index < len(profiles):
                raise ValueError('Choose an available local model profile.')
            require_current()
            profile = profiles[index]
            consent_message = ("Send this goal to {endpoint} using {model}?\n\nThe exact Studio script stays local. Only its SHA-256 identifier, the goal, fixed instructions and selected non-narration draft settings are sent. Review and Run remain separate." if select_script else
                "Send this goal to {endpoint} using {model}?\n\nOnly the goal, fixed planning instructions and any explicitly selected draft settings are sent. No library or source document is attached. Returned steps remain unapproved until you preview and run them.")
            confirmation = wx.MessageDialog(dialog,
                _(consent_message, endpoint=profile.endpoint, model=profile.model)
                + ('\n\n' + _audio_selection_summary(captured_selection, ui_language)
                   if captured_selection is not None else ''),
                _('Request a local proposal'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            try:
                if confirmation.ShowModal() != wx.ID_YES:
                    return
            finally:
                confirmation.Destroy()
            require_current()
            approval = JobApproval(uuid4().hex, profile.fingerprint,
                (request.fingerprint(profile),), allow_loopback=True)
            started = True
            invalidate()
            model_goal = model_selection = None
            selected_revision = revision
            cancel.clear()
            change_busy('model')
            report(_('Waiting for the selected local model. No assistant operation has been approved.'))
            operation_id = uuid4().hex
            def work():
                if stopped():
                    raise InterruptedError('Local proposal cancelled before contacting the selected service.')
                gateway = ProviderGateway(BudgetLedger(bound_root / 'api-operations.sqlite'))
                return propose_local_plan(service, gateway, profile, goal, scope,
                    approval=approval, operation_id=operation_id, cancelled=stopped, profile_store=store,
                    audio_selection=captured_selection, **source_arguments)
            future = submit_checked(work)
        except Exception as exc:
            if started:
                change_busy(None)
                invalidate()
                report(str(exc))
            elif original_state():
                # Clear only the stale review owned by this failed attempt.
                invalidate()
                report(str(exc))
            return
        finally:
            proposal_modal_active = False

        def finish(done):
            def apply():
                nonlocal model_goal, model_selection
                if not alive or busy_kind != 'model':
                    return
                change_busy(None)
                if (stopped() or selected_revision != revision
                        or selected_inputs != input_identity()):
                    invalidate()
                    report(_('Local proposal cancelled or discarded because the goal, scope or library changed. Nothing was submitted.'))
                    return
                invalidate()
                try:
                    candidate = done.result()
                    draft = {key: value for key, value in candidate.to_dict().items() if key != 'scope'}
                    from ..assistant.proposal_review import format_model_proposal_review
                    editable, review_text = format_model_proposal_review(
                        goal, draft, language=getattr(frame, 'ui_language', 'en'),
                        audio_selection=captured_selection)
                    instruction.ChangeValue(editable)
                    report(review_text)
                    model_goal, model_selection = goal, captured_selection
                except Exception as exc:
                    report(str(exc))
                review.SetFocus()
            post(apply)
        future.add_done_callback(finish)

    def run(event=None, *, scheduled=False):
        nonlocal busy, job_id, progress_token, studio_results
        if busy or (not scheduled and plan is None and job_id is None):
            return
        try:
            if not library_current():
                invalidate()
                raise ValueError('The library location changed. Reopen the assistant before running.')
            if not scheduled and plan is not None and approved_inputs != (input_identity(), revision):
                invalidate()
                raise ValueError('The reviewed goal or scope changed. Preview the current inputs again.')
            selected_plan, selected_identity = plan, job_id
            studio_results = ()
            cancel.clear()
            if not scheduled and selected_identity is not None:
                schedule_session.disarm((selected_identity,))
            change_busy('scheduled' if scheduled else 'run')
            label = 'Running one explicitly armed local schedule' if scheduled else 'Running reviewed local plan'
            token = progress.start(label, unit='operations').token if progress is not None else None
            progress_token = token
            def advanced(completed, total, message):
                if progress is not None:
                    progress.update(completed, total, message, token=token)
                def display():
                    if alive and frame.library is bound_library and progress_token == token:
                        report(f'{completed}/{total}: {message}')
                wx.CallAfter(display)
            def work():
                nonlocal job_id
                if stopped():
                    raise InterruptedError('Assistant stopped before submitting its reviewed plan.')
                if scheduled:
                    result = schedule_session.tick(cancelled=stopped,
                        content_cancelled=stopped, progress=advanced)
                    if result is None:
                        raise InterruptedError('No armed schedule is due. Nothing was dispatched.')
                    return result
                identity = selected_identity
                if identity is None:
                    # submit revalidates the captured plan and may touch local
                    # runtimes or durable state; it belongs on the worker too.
                    identity = service.submit(selected_plan)
                    job_id = identity
                return service.resume(identity, cancelled=stopped,
                    content_cancelled=stopped, progress=advanced)
            future = submit_checked(work)
        except Exception as exc:
            change_busy(None)
            if progress is not None and progress_token is not None:
                progress.fail(exc, token=progress_token)
            report(str(exc))
            return
        def finish(done):
            def apply():
                nonlocal busy
                # The shared view still receives the durable checkpoint after
                # the dialog closes. Only dialog widgets require its liveness.
                try:
                    result = done.result()
                except Exception as exc:
                    if progress is not None:
                        if isinstance(exc, InterruptedError):
                            progress.cancel(str(exc), token=token)
                        else:
                            progress.fail(exc, token=token)
                else:
                    if progress is not None:
                        progress.finish_result(result, cancelled=cancel.is_set(), token=token)
                if not alive or not library_current() or progress_token != token:
                    return
                change_busy(None)
                try:
                    result = done.result()
                    offer_studio_results(result)
                    report(f'{result.status}: {result.completed} of {result.total} verified operations.\n' +
                           json.dumps(result.results, ensure_ascii=False, indent=2) + '\n' + result.message)
                except Exception as exc:
                    report(str(exc))
                review.SetFocus()
            wx.CallAfter(apply)
        future.add_done_callback(finish)

    def schedule_work(label, action, complete):
        """Small metadata operations use the already-owned assistant executor."""
        if busy or not alive:
            return False
        if not library_current():
            report(_('The library changed. Reopen the assistant to review schedules.'))
            return False
        cancel.clear()
        change_busy('schedule-review')
        report(label)
        def work():
            if stopped():
                raise InterruptedError('Schedule action cancelled before publication.')
            return action()
        try:
            future = submit_checked(work)
        except Exception as error:
            change_busy(None)
            report(error)
            return False
        def finish(done):
            def apply():
                if not alive:
                    return
                change_busy(None)
                if not library_current():
                    schedule_session.disarm()
                    change_busy(None)
                    report(_('The library changed. Saved schedules remain unarmed.'))
                    return
                try:
                    result = done.result()
                    if stopped():
                        schedule_session.disarm()
                        if schedule_timer is not None:
                            schedule_timer.Stop()
                        change_busy(None)
                        report(_('Schedule action stopped. Inspect the retained job before another action.'))
                        return
                    complete(result)
                except Exception as error:
                    schedule_session.disarm()
                    if schedule_timer is not None:
                        schedule_timer.Stop()
                    change_busy(None)
                    report(error)
                review.SetFocus()
            post(apply)
        future.add_done_callback(finish)
        return True

    def schedule_current(event=None):
        nonlocal job_id
        if busy or (plan is None and job_id is None):
            return
        selected_plan, selected_id = plan, job_id
        selected_inputs, selected_revision = input_identity(), revision
        if selected_plan is not None and approved_inputs != (selected_inputs, selected_revision):
            invalidate()
            report(_('Preview the current exact goal and scope before saving a time.'))
            return
        def read_review():
            if selected_id is None:
                from ..assistant.schedule_model import fingerprint
                value = selected_plan.to_dict()
                return value, fingerprint(value), None
            record = service.store.load(selected_id)
            from ..assistant.schedule_model import fingerprint
            return record['plan'], record['plan_sha256'], (
                None if 'schedule' not in record else fingerprint(record['schedule']))
        def reviewed(captured):
            if (selected_revision != revision or selected_inputs != input_identity()
                    or selected_id != job_id or selected_plan is not plan):
                report(_('The selected job or plan changed. Review its time again.'))
                return
            from .assistant_schedule import choose_time
            value, plan_sha, previous_sha = captured
            selected_time = choose_time(dialog, value, plan_sha)
            if selected_time is None:
                return
            if (not alive or not library_current() or selected_revision != revision
                    or selected_inputs != input_identity()
                    or selected_id != job_id or selected_plan is not plan):
                report(_('The selected job or scope changed during review. Nothing was scheduled.'))
                return
            due, lateness = selected_time
            def save():
                nonlocal job_id
                identity = selected_id
                if identity is None:
                    identity = service.submit(selected_plan)
                    # Preserve a real committed job even if schedule publication
                    # or a later read fails. It remains available in Saved jobs.
                    job_id = identity
                if stopped():
                    raise InterruptedError('The queued job is retained; schedule saving was cancelled.')
                return schedule_manager.create(identity, due, expected_plan_sha256=plan_sha,
                    expected_schedule_sha256=previous_sha, lateness_seconds=lateness)
            def saved(view):
                report(f'Job {view.id}: saved UTC time {view.due}; expires {view.expires}.\n'
                       'Nothing ran or was armed. Open Local schedules, review the exact plan and explicitly arm it '
                       'for this assistant window. Closing this window disarms it.')
            schedule_work('Saving the reviewed concrete UTC window; no execution.', save, saved)
        schedule_work('Reading the exact saved plan for schedule review.', read_review, reviewed)

    def scheduled_due(event=None):
        if (not alive or busy or getattr(frame, 'working', False)
                or getattr(frame, 'busy', False)):
            return
        if not library_current():
            schedule_session.disarm()
            if schedule_timer is not None:
                schedule_timer.Stop()
            change_busy(None)
            report(_('The library changed. All foreground schedules were disarmed.'))
            return
        try:
            if schedule_session.has_due():
                run(scheduled=True)
        except (OSError, ValueError, RuntimeError) as error:
            schedule_session.disarm()
            change_busy(None)
            report(error)

    def schedules(event=None):
        def reviewed(rows):
            from .assistant_schedule import choose_schedule
            chosen = choose_schedule(dialog, rows, schedule_session.armed)
            if chosen is None or not alive or not library_current():
                return
            action, identity, pin = chosen
            def apply_action():
                if action == 'arm':
                    return schedule_session.arm({identity: pin})
                if action == 'disable':
                    schedule_session.disarm((identity,))
                    return schedule_manager.disable(identity, expected_schedule_sha256=pin)
                raise ValueError('Unknown local schedule action.')
            def applied(value):
                nonlocal schedule_timer
                if action == 'arm':
                    if schedule_timer is None:
                        schedule_timer = wx.Timer(dialog)
                        dialog.Bind(wx.EVT_TIMER, scheduled_due, source=schedule_timer)
                    schedule_timer.Start(1000)
                    report('Armed for one attempt in this window: ' + ', '.join(value)
                           + '. Closing or Disarm removes this foreground permission.')
                else:
                    report(f'Job {identity}: saved time disabled. No operation was started.')
                change_busy(None)
            schedule_work('Applying the explicitly selected local schedule action.', apply_action, applied)
        schedule_work('Reading saved local schedules and their exact approved plans.', lambda: schedule_manager.review(cancelled=stopped), reviewed)

    def disarm(event=None):
        schedule_session.disarm()
        if schedule_timer is not None:
            schedule_timer.Stop()
        if busy_kind == 'scheduled':
            cancel.set()
        buttons['disarm'].Disable()
        report('This window is disarmed. Any active scheduled operation is stopping through its existing owner; '
               'inspect its saved checkpoint before ordinary Resume.')

    def jobs(event=None):
        nonlocal job_id, plan, approved_inputs, studio_results, model_goal, model_selection
        if busy or not alive:
            return
        try:
            if not library_current():
                raise ValueError('The library location changed. Reopen the assistant.')
            rows = service.jobs()
        except (ValueError, OSError) as exc:
            if alive and not busy:
                invalidate()
                report(str(exc)[:1000])
                review.SetFocus()
            return
        if not alive or busy:
            return
        choice = wx.SingleChoiceDialog(dialog, _('Choose a saved local plan.'), _('Assistant jobs'),
            [f'{row.id}; {row.status}; {row.completed}/{row.total}' for row in rows])
        try:
            answer = choice.ShowModal()
            if not alive or busy:
                return
            if not library_current():
                invalidate()
                report(_('The library location changed. Reopen the assistant.'))
                review.SetFocus()
                return
            selected = choice.GetSelection() if answer == wx.ID_OK else -1
            if 0 <= selected < len(rows):
                # Selection is not authority: the modal event loop and other
                # local workers may have changed the owner or saved job.
                invalidate()
                model_goal = model_selection = None
                row = rows[selected]
                try:
                    record = service.store.load(row.id)
                    if not alive:
                        return
                    if not library_current():
                        raise ValueError('The library location changed. Reopen the assistant.')
                    if record.get('requires_reapproval') or record.get('data_dir') != str(frame.library.root):
                        draft = service.review_instruction(row.id)
                        if not alive:
                            return
                        if not library_current():
                            raise ValueError('The library location changed. Reopen the assistant.')
                        instruction.ChangeValue(draft)
                        report(_(row.message) + '\n' + _('Original approved scope and steps:') + '\n' +
                               json.dumps(record['plan'], ensure_ascii=False, indent=2) +
                               '\n\n' + _('The goal field contains an unapproved copy of the original steps. '
                               'Choose the current library and input/output folders, edit path arguments '
                               'if necessary, then choose Preview and Run to approve a new job. '
                               'The saved job and its original permissions remain unchanged.'))
                        review.SetFocus()
                        return
                    # Do not expose a completed Studio result from the list
                    # snapshot if the current checkpoint now needs attention.
                    row = service.get(row.id)
                    if not alive:
                        return
                    if not library_current():
                        raise ValueError('The library location changed. Reopen the assistant.')
                except (ValueError, OSError) as exc:
                    if alive:
                        report(row.message + '\n' + str(exc)[:1000])
                        review.SetFocus()
                    return
                job_id, plan, approved_inputs = row.id, None, None
                offer_studio_results(row)
                report(f'{row.status}: {row.completed}/{row.total}. {row.message}\nResume uses the original reviewed scope.')
                change_busy(None)
        finally:
            choice.Destroy()

    def templates(event=None):
        nonlocal model_goal, model_selection
        if busy or not alive:
            return
        selected_plan, selected_job = plan, job_id
        selected_inputs, selected_revision = input_identity(), revision
        if selected_plan is not None and approved_inputs != (selected_inputs, selected_revision):
            invalidate()
            selected_plan, selected_job = None, None
        def current():
            # The borrowed worker reads only immutable captures and ordinary
            # ownership fields. wx control values are checked on this UI thread.
            return (alive and library_current() and selected_revision == revision
                    and selected_plan is plan and selected_job == job_id)
        if not current():
            report(_('The current plan changed. Preview it again before opening workflow templates.'))
            return
        from .assistant_templates import create_templates_dialog
        picker = None
        try:
            change_busy('templates')
            picker = create_templates_dialog(dialog, service, executor=executor,
                is_current=current, current_plan=selected_plan, current_job_id=selected_job)
            picker.ShowModal()
            draft = picker.template_result
            if draft is not None:
                if not current() or selected_inputs != input_identity():
                    raise ValueError('The workflow owner changed before its draft was accepted.')
                invalidate()
                model_goal = model_selection = None
                instruction.ChangeValue(draft)
                report('Workflow draft loaded. Saved scope, schedule and execution permission were not copied. '
                       'Choose current library and folders, edit literal paths if needed, then Preview and Run.')
        except Exception as error:
            report(error)
        finally:
            if picker is not None:
                picker.template_handlers['close']()
                picker.Destroy()
            if alive:
                change_busy(None)

    def pause(event=None):
        cancel.set()
        if busy_kind in ('schedule-review', 'scheduled'):
            schedule_session.disarm()
            if schedule_timer is not None:
                schedule_timer.Stop()

    def close(event=None):
        nonlocal alive
        if not alive:
            return
        alive = False
        cancel.set()
        schedule_session.close()
        if schedule_timer is not None:
            schedule_timer.Stop()
        if progress is not None and progress_token is not None:
            progress.request_cancel()
        # The worker persists its paused checkpoint after releasing snapshot
        # locks. A concurrent control write here can be refused by that same
        # snapshot and must not prevent the native dialog from closing.
        executor.shutdown(wait=False, cancel_futures=True)
        if dialog.IsModal():
            dialog.EndModal(wx.ID_CLOSE)
        else:
            dialog.Hide()

    def help_text(event):
        from .desktop_app import show_text
        show_text(dialog, _('Local assistant commands'), HELP)

    for identity, callback in {'preview': preview, 'model': propose,
                               'model_script': lambda event: propose(event, select_script=True),
                               'run': run, 'pause': pause,
                               'jobs': jobs, 'help': help_text, 'close': close,
                               'schedule': schedule_current, 'schedules': schedules, 'disarm': disarm,
                               'templates': templates, 'studio': open_studio_result}.items():
        buttons[identity].Bind(wx.EVT_BUTTON, callback)
    # The custom Close button has no stock wx ID. Escape must dispatch its
    # existing cancellation/late-callback guard instead of leaving this modal open.
    dialog.SetEscapeId(buttons['close'].GetId())
    settings_button.Bind(wx.EVT_BUTTON, draft_settings)
    for control in (input_folder, output_folder, instruction, budget, file_budget, deadline):
        control.Bind(wx.EVT_TEXT, invalidate)
    scope_choice.Bind(wx.EVT_CHOICE, invalidate)
    full_backup.Bind(wx.EVT_CHECKBOX, invalidate)
    dialog.Bind(wx.EVT_CLOSE, close)
    try:
        if on_ready is not None:
            wx.CallAfter(on_ready, dialog, {'instruction': instruction, 'review': review,
                'budget': budget, 'deadline': deadline, 'preview': buttons['preview'],
                'run': buttons['run'], 'model': buttons['model'], 'model_script': buttons['model_script'], 'close': buttons['close'], 'output': output_folder,
                'scope': scope_choice, 'input': input_folder, 'full_backup': full_backup,
                'file_budget': file_budget, 'pause': buttons['pause'], 'jobs': buttons['jobs'],
                'folder_buttons': tuple(folder_buttons),
                'draft_settings': settings_button, 'draft_settings_summary': settings_summary,
                'schedule': buttons['schedule'], 'schedules': buttons['schedules'],
                'disarm': buttons['disarm'], 'templates': buttons['templates'], 'studio': buttons['studio']})
        dialog.ShowModal()
    finally:
        if alive:
            close()
        dialog.Destroy()


def install_assistant_actions(frame):
    """Add one action; existing API settings remain in their current host."""
    import wx
    menu_bar = frame.GetMenuBar()
    index = menu_bar.FindMenu('Tools')
    if index == wx.NOT_FOUND:
        menu = wx.Menu()
        menu_bar.Append(menu, '&Tools')
    else:
        menu = menu_bar.GetMenu(index)
    item = menu.Append(wx.ID_ANY, 'Local assistant...\tCtrl+Alt+J')
    frame.Bind(wx.EVT_MENU, lambda event: show_assistant(frame), item)
