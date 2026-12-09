"""Keyboard-accessible provider selection defaults; never sends a request."""
from ..provider_preferences import CAPABILITIES, MODES, ProviderPreferences
from ..providers import ProviderError, _digest
from .studio_dialog_language import accessible_caption, dialog_translator
from .provider_capability_details import UK as CAPABILITY_UK

UK = {
    'Provider defaults and task modes': 'Типові підключення та режими завдань',
    'Default mode for new tasks': 'Типовий режим для нових завдань',
    'Task mode': 'Режим завдання',
    'LOCAL ONLY — selected local services only': 'ЛИШЕ ЛОКАЛЬНО — тільки вибрані локальні служби',
    'APPROVED REMOTE — selected external service only': 'ДОЗВОЛЕНИЙ ЗОВНІШНІЙ — тільки вибрана зовнішня служба',
    'HYBRID — explicitly selected local or external service': 'ЗМІШАНИЙ — явно вибрана локальна або зовнішня служба',
    'No default — choose for each task': 'Без типового підключення — вибирати для кожного завдання',
    'Text reasoning': 'Робота з текстом',
    'Speech synthesis': 'Синтез мовлення',
    'Speech recognition': 'Розпізнавання мовлення',
    'Music': 'Музика',
    'Sound effects': 'Звукові ефекти',
    'Translation': 'Переклад',
    'Voice cloning': 'Клонування голосу',
    'Image text extraction': 'Розпізнавання тексту зображення',
    'Default account: {capability}': 'Типове підключення: {capability}',
    'Selections do not approve a request. Each task still requires its exact data, account and budget review. No automatic fallback.':
        'Вибір підключення не дозволяє запит. Для кожного завдання потрібно підтвердити точні дані, обліковий запис і бюджет. Автоматичного переходу до іншого постачальника немає.',
    'Restored defaults are inactive. New tasks use LOCAL ONLY until you save fresh choices in this library.':
        'Відновлені типові підключення неактивні. Нові завдання працюють ЛИШЕ ЛОКАЛЬНО, доки ви не збережете нові налаштування в цій бібліотеці.',
    'A saved default is no longer available. Review every selection before saving.':
        'Збережене типове підключення більше недоступне. Перевірте всі варіанти перед збереженням.',
    'Provider defaults saved. No task or data transfer was approved.':
        'Типові підключення збережено. Жодного завдання чи передавання даних не дозволено.',
    'Provider defaults': 'Типові підключення',
    'Save defaults': 'Зберегти типові налаштування',
    'Cancel': 'Скасувати',
    'Capability &defaults': 'Типові підключення (&D)',
    'Run a default ta&sk': 'Запустити завдання з типовим підключенням (&S)',
    'Capability de&tails': 'Можливості підключення (&T)',
    'Provider capability details': 'Можливості підключення',
    'Close': 'Закрити',
    'Choose a task with a saved default account.': 'Виберіть завдання зі збереженим типовим підключенням.',
    'Choose an explicit task mode and saved provider profile.': 'Явно виберіть режим завдання та збережене підключення.',
    'LOCAL ONLY blocks remote requests. Explicitly choose APPROVED REMOTE or HYBRID for this task.':
        'Режим ЛИШЕ ЛОКАЛЬНО блокує зовнішні запити. Явно виберіть ДОЗВОЛЕНИЙ ЗОВНІШНІЙ або ЗМІШАНИЙ для цього завдання.',
    'This is a local service. Choose LOCAL ONLY or HYBRID; no provider will be substituted.':
        'Це локальна служба. Виберіть ЛИШЕ ЛОКАЛЬНО або ЗМІШАНИЙ; постачальник не буде підмінений.',
    'The default provider account changed or was removed. Select an account explicitly; no fallback was chosen.':
        'Типове підключення змінено або видалено. Явно виберіть підключення; інший постачальник автоматично не обирався.',
    'The selected provider account changed or was removed. Review it again.':
        'Вибране підключення змінено або видалено. Перевірте його ще раз.',
    'Provider defaults changed while the dialog was open. Reopen them before saving.':
        'Типові налаштування змінилися, поки вікно було відкрите. Відкрийте його знову перед збереженням.',
    'A selected default account changed or was removed. Review the settings again.':
        'Одне з типових підключень змінено або видалено. Перевірте налаштування ще раз.',
    'Provider defaults cannot be read safely. Review the settings before running a task.':
        'Не вдалося безпечно прочитати типові налаштування. Перевірте їх перед запуском завдання.',
    'Task mode: {mode}': 'Режим завдання: {mode}',
    'This task uses the selected account. Saved defaults are unchanged.':
        'Це завдання використовує вибране підключення. Збережені типові налаштування не змінюються.',
}
CAPABILITY_LABELS = {
    'llm': 'Text reasoning', 'tts': 'Speech synthesis', 'transcription': 'Speech recognition',
    'music': 'Music', 'sound_effects': 'Sound effects', 'translation': 'Translation',
    'voice_cloning': 'Voice cloning', 'ocr': 'Image text extraction',
}
MODE_LABELS = (
    'LOCAL ONLY — selected local services only',
    'APPROVED REMOTE — selected external service only',
    'HYBRID — explicitly selected local or external service',
)

def mode_choices(t):
    return [t(label) for label in MODE_LABELS]

def selected_mode(control):
    index = control.GetSelection()
    if not 0 <= index < len(MODES):
        raise ProviderError('Choose an explicit task mode and saved provider profile.')
    return MODES[index]

def default_mode_index(root):
    return MODES.index(ProviderPreferences(root).effective()['mode'])

def show_provider_preferences(frame, *, parent=None, root=None):
    import wx
    t = dialog_translator(frame, {**UK, **CAPABILITY_UK})
    preferences = ProviderPreferences(frame.library.root if root is None else root)
    snapshot = preferences.read()
    effective = preferences.effective()
    profiles = preferences.profiles.profiles()
    dialog = wx.Dialog(parent or frame, title=t('Provider defaults and task modes'),
                       size=(820, 710), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(t('Provider defaults and task modes'))
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(wx.StaticText(dialog, label=t('Selections do not approve a request. Each task still requires its exact data, account and budget review. No automatic fallback.')), 0, wx.ALL, 8)
    def field(label, choices):
        caption = t(label)
        layout.Add(wx.StaticText(dialog, label=caption), 0, wx.ALL, 4)
        control = wx.Choice(dialog, choices=choices)
        control.SetName(accessible_caption(caption))
        layout.Add(control, 0, wx.EXPAND | wx.ALL, 4)
        return control
    mode = field('Default mode for new tasks', mode_choices(t))
    mode.SetSelection(MODES.index(effective['mode']))
    controls, rows = {}, {}
    stale = False
    for capability in CAPABILITIES:
        rows[capability] = tuple(p for p in profiles if capability in p.capabilities)
        caption = t('Default account: {capability}', capability=t(CAPABILITY_LABELS[capability]))
        control = field(caption, [t('No default — choose for each task')] +
                        [p.name + ' — ' + p.provider + ' — ' + p.model for p in rows[capability]])
        selected = effective['defaults'].get(capability)
        index = 0
        if selected is not None:
            index = next((i + 1 for i, p in enumerate(rows[capability])
                          if p.id == selected['profile_id'] and p.fingerprint == selected['profile_fingerprint']), 0)
            stale = stale or index == 0
        control.SetSelection(index)
        controls[capability] = control
    status = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY)
    status.SetName(t('Provider defaults'))
    status.ChangeValue(t('Restored defaults are inactive. New tasks use LOCAL ONLY until you save fresh choices in this library.')
                       if effective['restored_inactive'] else
                       t('A saved default is no longer available. Review every selection before saving.') if stale else '')
    layout.Add(status, 1, wx.EXPAND | wx.ALL, 8)
    buttons = wx.BoxSizer(wx.HORIZONTAL)
    save = wx.Button(dialog, id=wx.ID_SAVE, label=t('Save defaults'))
    save.SetName(t('Save defaults'))
    cancel = wx.Button(dialog, id=wx.ID_CANCEL, label=t('Cancel'))
    cancel.SetName(t('Cancel'))
    buttons.Add(save, 0, wx.ALL, 4)
    buttons.Add(cancel, 0, wx.ALL, 4)
    layout.Add(buttons, 0, wx.ALL, 4)
    dialog.SetSizer(layout)
    dialog.SetEscapeId(wx.ID_CANCEL)
    outcome = {'saved': False, 'warning': ''}
    def commit(event):
        try:
            defaults = {}
            for capability, control in controls.items():
                index = control.GetSelection()
                if not 0 <= index <= len(rows[capability]):
                    raise ProviderError('Choose an explicit saved account for this task capability.')
                if index:
                    profile = rows[capability][index - 1]
                    defaults[capability] = {'profile_id': profile.id, 'profile_fingerprint': profile.fingerprint}
            preferences.save(mode=selected_mode(mode), defaults=defaults, expected=_digest(snapshot))
            outcome.update(saved=True, warning=preferences.warning)
            dialog.EndModal(wx.ID_SAVE)
        except Exception as exc:
            status.ChangeValue(t(str(exc)))
            status.SetFocus()
    save.Bind(wx.EVT_BUTTON, commit)
    cancel.Bind(wx.EVT_BUTTON, lambda event: dialog.EndModal(wx.ID_CANCEL))
    try:
        mode.SetFocus()
        dialog.ShowModal()
    finally:
        dialog.Destroy()
    return outcome

def show_capability_details(frame, profile, *, parent=None):
    import wx
    from .provider_capability_details import capability_summary
    t = dialog_translator(frame, {**UK, **CAPABILITY_UK})
    dialog = wx.Dialog(parent or frame, title=t('Provider capability details'),
                       size=(850, 670), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(t('Provider capability details'))
    layout = wx.BoxSizer(wx.VERTICAL)
    text = wx.TextCtrl(dialog, value=capability_summary(profile, translate=t, detailed=True), style=wx.TE_MULTILINE | wx.TE_READONLY)
    text.SetName(t('Provider capability details'))
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
    close = wx.Button(dialog, id=wx.ID_CLOSE, label=t('Close'))
    close.SetName(t('Close'))
    close.Bind(wx.EVT_BUTTON, lambda event: dialog.EndModal(wx.ID_CLOSE))
    layout.Add(close, 0, wx.ALL, 8)
    dialog.SetEscapeId(wx.ID_CLOSE)
    dialog.SetSizer(layout)
    try:
        text.SetFocus()
        dialog.ShowModal()
    finally:
        dialog.Destroy()
