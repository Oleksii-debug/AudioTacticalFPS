"""Native readable status and functional signed-file/repository review."""
from __future__ import annotations

import re
import wx

from ..security.controller import TrustController, release_text
from ..security.refresh import IdleRenewalHost
from .command_registry import CommandSpec
from .keyboard_settings import register_menu_command
from .pdfium_credits import CAPTION as PDFIUM_CREDITS_CAPTION, show_pdfium_credits
from .studio_dialog_language import dialog_translator


_TRUST_UK = {
    'Review signed permission': 'Перегляд підписаного дозволу',
    'Signed permission and owner terms': 'Підписаний дозвіл та умови власника',
    'I reviewed the permission and terms above': 'Я переглянув дозвіл та умови вище',
    'Accept reviewed permission and terms': 'Прийняти переглянутий дозвіл та умови',
    'Import this signed permission': 'Імпортувати цей підписаний дозвіл',
    'Cancel': 'Скасувати', 'Close': 'Закрити',
    'License and signed updates': 'Ліцензія та підписані оновлення',
    'Choose Refresh license status to verify the saved permission.':
        'Виберіть «Оновити стан ліцензії», щоб перевірити збережений дозвіл.',
    'License and update status': 'Стан ліцензії та оновлень',
    'Refresh license status': 'Оновити стан ліцензії',
    'Import signed permission file': 'Імпортувати файл підписаного дозволу',
    'Check renewal now': 'Перевірити поновлення зараз',
    'Check offline update repository': 'Перевірити офлайн-сховище оновлень',
    'Choose the signed permission file': 'Виберіть файл підписаного дозволу',
    'JSON documents (*.json)|*.json': 'Документи JSON (*.json)|*.json',
    'Verify signed permission file': 'Перевірка файлу підписаного дозволу',
    'The signed permission could not be verified. Check its publisher, product, device, validity and matching terms.':
        'Не вдалося перевірити підписаний дозвіл. Перевірте видавця, продукт, пристрій, строк дії та відповідні умови.',
    'Check signed renewal': 'Перевірка підписаного поновлення',
    'Renewal was cancelled or unavailable. The last verified permission and access to existing work are retained.':
        'Поновлення скасовано або воно недоступне. Останній перевірений дозвіл і доступ до наявної роботи збережено.',
    'Choose the signed offline repository folder': 'Виберіть папку підписаного офлайн-сховища',
    'Check signed offline update': 'Перевірка підписаного офлайн-оновлення',
    'Import reviewed signed permission': 'Імпорт переглянутого підписаного дозволу',
    'The reviewed signed permission was imported. Use Help, License and signed updates to read its current status.':
        'Переглянутий підписаний дозвіл імпортовано. Відкрийте «Довідка», «Ліцензія та підписані оновлення», щоб прочитати його поточний стан.',
    'The permission could not be imported. The previous verified permission remains available for recovery.':
        'Не вдалося імпортувати дозвіл. Попередній перевірений дозвіл залишається доступним для відновлення.',
    'Review signed update': 'Перегляд підписаного оновлення',
    'Verified update details': 'Відомості про перевірене оновлення',
    'Download verified package': 'Завантажити перевірений пакет',
    'Prepare signed update package': 'Підготовка підписаного пакета оновлення',
    'Verified update package prepared: {path}\nThe running application and open work are unchanged. Use the owner-provided installation procedure for activation.':
        'Перевірений пакет оновлення підготовлено: {path}\nЗапущену програму та відкриту роботу не змінено. Для активації скористайтеся процедурою встановлення від власника.',
    'Read signed client status': 'Читання стану підписаного клієнта',
    'Signed client status is unavailable. Reading, saving, export, backup and recovery remain available.':
        'Стан підписаного клієнта недоступний. Читання, збереження, експорт, резервне копіювання та відновлення залишаються доступними.',
    'Private perpetual installation. Local operation does not require an account or periodic connection. Reading, export, backups, recovery and existing outputs remain available.':
        'Приватне безстрокове встановлення. Локальна робота не потребує облікового запису або періодичного підключення. Читання, експорт, резервні копії, відновлення та наявні результати залишаються доступними.',
    'No managed grant has been approved. Reading, export, backup and recovery remain available.':
        'Керований дозвіл ще не схвалено. Читання, експорт, резервне копіювання та відновлення залишаються доступними.',
    'A signed revocation stops new managed operations. Existing work and data access remain available.':
        'Підписане відкликання зупиняє нові керовані операції. Наявна робота та доступ до даних залишаються доступними.',
    'The signed entitlement is valid.': 'Підписаний дозвіл чинний.',
    'Refresh is unavailable or overdue. The signed offline grace remains valid.':
        'Оновлення недоступне або прострочене. Підписаний пільговий строк автономної роботи залишається чинним.',
    'The managed entitlement needs renewal. Reading, export, backup, recovery and prior outputs remain available.':
        'Керований дозвіл потребує поновлення. Читання, експорт, резервне копіювання, відновлення та попередні результати залишаються доступними.',
    'Signed client state requires review or owner recovery. Reading, export, backup and recovery remain available.':
        'Стан підписаного клієнта потребує перевірки або відновлення власником. Читання, експорт, резервне копіювання та відновлення залишаються доступними.',
    'Grant sequence: {value}': 'Порядковий номер дозволу: {value}',
    'Valid until: {value}': 'Чинний до: {value}', 'No expiry': 'Без строку дії',
    'Signed offline update checks are available.': 'Перевірки підписаних офлайн-оновлень доступні.',
    'No signed update source has been configured for this installation.':
        'Для цього встановлення не налаштовано джерело підписаних оновлень.',
    'Updates and renewal never remove access to reading, export, backups, recovery or prior outputs.':
        'Оновлення та поновлення ніколи не забирають доступу до читання, експорту, резервних копій, відновлення чи попередніх результатів.',
    'The signed permission was imported. Its automatic renewal schedule needs attention.':
        'Підписаний дозвіл імпортовано. Розклад його автоматичного поновлення потребує уваги.',
    'Automatic renewal has not run.': 'Автоматичне поновлення ще не виконувалося.',
    'Renewal requires explicit review. The last verified entitlement is retained.':
        'Поновлення потребує явного перегляду. Останній перевірений дозвіл збережено.',
    'Renewal review acknowledged by another client. The last verified entitlement is retained.':
        'Перегляд поновлення підтверджено іншим клієнтом. Останній перевірений дозвіл збережено.',
    'Checking the configured authority in the background.': 'Фонова перевірка налаштованого уповноваженого джерела.',
    'Automatic renewal could not start. The last verified entitlement is retained.':
        'Не вдалося почати автоматичне поновлення. Останній перевірений дозвіл збережено.',
    'Renewal was not sent because its safety state could not be saved.':
        'Поновлення не надіслано, оскільки не вдалося зберегти стан його захисту.',
    'Renewal review acknowledged. The last verified entitlement is retained.':
        'Перегляд поновлення підтверджено. Останній перевірений дозвіл збережено.',
    'Automatic renewal needs attention. The last verified permission is retained.':
        'Автоматичне поновлення потребує уваги. Останній перевірений дозвіл збережено.',
    'The authority response needs explicit review. The last verified entitlement is retained.':
        'Відповідь уповноваженого джерела потребує явного перегляду. Останній перевірений дозвіл збережено.',
    'Renewal publication requires explicit review. Check the protected entitlement before retrying.':
        'Публікація поновлення потребує явного перегляду. Перед повторною спробою перевірте захищений дозвіл.',
    'Renewal was cancelled. The last verified entitlement is retained.':
        'Поновлення скасовано. Останній перевірений дозвіл збережено.',
    'Renewal is temporarily unavailable. A bounded retry is scheduled; the last verified entitlement is retained.':
        'Поновлення тимчасово недоступне. Заплановано обмежену повторну спробу; останній перевірений дозвіл збережено.',
    'Renewal timing is invalid. Review client settings; the last verified entitlement is retained.':
        'Часові параметри поновлення некоректні. Перевірте налаштування клієнта; останній перевірений дозвіл збережено.',
    'The signed entitlement was refreshed without changing accepted terms.':
        'Підписаний дозвіл поновлено без зміни прийнятих умов.',
    'The signed entitlement was refreshed, but renewal timing is invalid. Review client settings.':
        'Підписаний дозвіл поновлено, але часові параметри поновлення некоректні. Перевірте налаштування клієнта.',
    'Renewal finished, but its outcome could not be saved. Review client settings.':
        'Поновлення завершилося, але його результат не вдалося зберегти. Перевірте налаштування клієнта.',
    'No independently trusted update repository is configured.': 'Незалежно довірене сховище оновлень не налаштовано.',
    'A complete release review is required.': 'Потрібен повний перегляд випуску.',
}


def _status_text(value, tr):
    """Translate owned status paragraphs; signed review documents never enter here."""
    result = []
    for paragraph in value.split('\n\n'):
        if re.fullmatch(r'Grant sequence: [0-9]+', paragraph):
            result.append(tr('Grant sequence: {value}', value=paragraph.split(': ', 1)[1]))
        elif re.fullmatch(r'Valid until: (?:No expiry|[0-9T:+.\-]+)', paragraph):
            result.append(tr('Valid until: {value}', value=tr(paragraph.split(': ', 1)[1])))
        else:
            result.append(tr(paragraph))
    return '\n\n'.join(result)


class GrantReviewDialog(wx.Dialog):
    def __init__(self, parent, review):
        tr = dialog_translator(parent, _TRUST_UK)
        super().__init__(parent, title=tr('Review signed permission'), size=(750, 600),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.review = review
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(self, label=tr('Signed permission and owner terms')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.text = wx.TextCtrl(self, value=review.description, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetName(tr('Signed permission and owner terms'))
        layout.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)
        self.accepted = wx.CheckBox(self, label=tr('I reviewed the permission and terms above'))
        self.accepted.SetName(tr('Accept reviewed permission and terms'))
        layout.Add(self.accepted, 0, wx.ALL, 8)
        self.import_button = wx.Button(self, wx.ID_OK, label=tr('Import this signed permission'))
        self.import_button.SetName(tr('Import this signed permission'))
        self.import_button.Disable()
        self.accepted.Bind(wx.EVT_CHECKBOX, lambda event: self.import_button.Enable(self.accepted.GetValue()))
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.import_button, 0, wx.ALL, 6)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, label=tr('Cancel')), 0, wx.ALL, 6)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.SetEscapeId(wx.ID_CANCEL)
        self.text.SetFocus()


class TrustStatusDialog(wx.Dialog):
    def __init__(self, frame, controller, *, status_text=None):
        tr = self.tr = dialog_translator(frame, _TRUST_UK)
        super().__init__(frame, title=tr('License and signed updates'), size=(700, 450),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.frame, self.controller = frame, controller
        layout = wx.BoxSizer(wx.VERTICAL)
        # A configured store may call the OS vault. Its snapshot is prepared
        # by the existing job executor before this native dialog is shown.
        if status_text is None:
            status_text = (controller.status_text() if controller.entitlement is None
                           else 'Choose Refresh license status to verify the saved permission.')
        layout.Add(wx.StaticText(self, label=tr('License and update status')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.text = wx.TextCtrl(self, value=_status_text(status_text, tr), style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetName(tr('License and update status'))
        layout.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)
        self.buttons = []
        actions = wx.BoxSizer(wx.HORIZONTAL)
        def add(label, callback):
            label = tr(label)
            button = wx.Button(self, label=label)
            button.SetName(label)
            button.Bind(wx.EVT_BUTTON, callback)
            actions.Add(button, 0, wx.ALL, 5)
            self.buttons.append(button)
        if controller.entitlement is not None:
            add('Refresh license status', self.on_status)
            add('Import signed permission file', self.on_import)
        if controller.refresh is not None:
            add('Check renewal now', self.on_refresh)
        if controller.updates is not None:
            add('Check offline update repository', self.on_update)
        actions.Add(wx.Button(self, wx.ID_CANCEL, label=tr('Close')), 0, wx.ALL, 5)
        layout.Add(actions, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.SetEscapeId(wx.ID_CANCEL)
        self.text.SetFocus()

    def on_status(self, event=None):
        self.EndModal(wx.ID_OK)
        _read_status(self.frame, self.controller)

    def on_import(self, event=None):
        tr = self.tr
        with wx.FileDialog(self, tr('Choose the signed permission file'), wildcard=tr('JSON documents (*.json)|*.json'),
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as chooser:
            if chooser.ShowModal() != wx.ID_OK:
                return
            path = chooser.GetPath()
        self.EndModal(wx.ID_OK)
        self.frame.run_job(tr('Verify signed permission file'),
            lambda: self.controller.preview_file(path),
            done=lambda review: show_permission_review(self.frame, self.controller, review),
            failed=lambda error: self.frame.report(tr('The signed permission could not be verified. Check its publisher, product, device, validity and matching terms.')))

    def on_refresh(self, event=None):
        tr = self.tr
        self.EndModal(wx.ID_OK)
        self.frame.run_job(tr('Check signed renewal'),
            lambda: self.controller.check_renewal(cancelled=self.frame.cancel_event.is_set),
            done=lambda value: self.frame.report(_status_text(value, tr)),
            failed=lambda error: self.frame.report(tr('Renewal was cancelled or unavailable. The last verified permission and access to existing work are retained.')))

    def on_update(self, event=None):
        tr = self.tr
        with wx.DirDialog(self, tr('Choose the signed offline repository folder')) as chooser:
            if chooser.ShowModal() != wx.ID_OK:
                return
            repository = chooser.GetPath()
        self.EndModal(wx.ID_OK)
        self.frame.run_job(tr('Check signed offline update'),
            lambda: self.controller.check_repository(repository, cancelled=self.frame.cancel_event.is_set),
            done=lambda release: show_update_review(self.frame, self.controller, repository, release),
            failed=lambda error: self.frame.report(tr(str(error))))


def show_permission_review(frame, controller, review):
    tr = dialog_translator(frame, _TRUST_UK)
    with GrantReviewDialog(frame, review) as dialog:
        if dialog.ShowModal() != wx.ID_OK or not dialog.accepted.GetValue():
            return
    frame.run_job(tr('Import reviewed signed permission'),
        lambda: controller.import_review(review, accepted=True, cancelled=frame.cancel_event.is_set),
        done=lambda grant: frame.report(tr('The reviewed signed permission was imported. Use Help, License and signed updates to read its current status.')),
        failed=lambda error: frame.report(tr('The permission could not be imported. The previous verified permission remains available for recovery.')))


def show_update_review(frame, controller, repository, release):
    tr = dialog_translator(frame, _TRUST_UK)
    dialog = wx.Dialog(frame, title=tr('Review signed update'), size=(740, 540),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(wx.StaticText(dialog, label=tr('Verified update details')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
    text = wx.TextCtrl(dialog, value=release_text(release), style=wx.TE_MULTILINE | wx.TE_READONLY)
    text.SetName(tr('Verified update details'))
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
    buttons = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
    dialog.FindWindow(wx.ID_OK).SetLabel(tr('Download verified package'))
    dialog.FindWindow(wx.ID_OK).SetName(tr('Download verified package'))
    dialog.FindWindow(wx.ID_CANCEL).SetLabel(tr('Cancel'))
    dialog.FindWindow(wx.ID_CANCEL).SetName(tr('Cancel'))
    layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
    dialog.SetSizer(layout)
    dialog.SetEscapeId(wx.ID_CANCEL)
    text.SetFocus()
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return
    finally:
        dialog.Destroy()
    frame.run_job(tr('Prepare signed update package'),
        lambda: controller.download_review(repository, release, cancelled=frame.cancel_event.is_set),
        done=lambda package: frame.report(tr('Verified update package prepared: {path}'
            '\nThe running application and open work are unchanged. Use the owner-provided installation procedure for activation.',
            path=str(package.path))),
        failed=lambda error: frame.report(tr(str(error))))


def _display_status(frame, controller, value=None):
    previous = wx.Window.FindFocus()
    try:
        with TrustStatusDialog(frame, controller, status_text=value) as dialog:
            dialog.ShowModal()
    finally:
        if previous is not None:
            try:
                if previous.IsShown() and previous.IsEnabled():
                    previous.SetFocus()
            except RuntimeError:
                pass


def _read_status(frame, controller):
    tr = dialog_translator(frame, _TRUST_UK)
    frame.run_job(tr('Read signed client status'), controller.status_text,
        done=lambda value: _display_status(frame, controller, value),
        failed=lambda error: frame.report(tr('Signed client status is unavailable. Reading, saving, export, backup and recovery remain available.')))


def show_trust_status(frame):
    controller = getattr(frame, 'trust_controller', None) or TrustController()
    if controller.entitlement is None:
        _display_status(frame, controller)
    else:
        _read_status(frame, controller)


def install_trust_actions(frame):
    if getattr(frame, '_trust_actions_installed', False):
        return
    menu_bar = frame.GetMenuBar()
    help_index = next((index for index in range(menu_bar.GetMenuCount())
                       if menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'help'), None)
    if help_index is None:
        raise ValueError('The host Help menu is unavailable.')
    item = menu_bar.GetMenu(help_index).Append(wx.ID_ANY, 'License and signed updates')
    frame.Bind(wx.EVT_MENU, lambda event: show_trust_status(frame), item)
    register_menu_command(frame, CommandSpec('delivery.trust_status',
                          'License and signed updates', 'main', ''), item)
    # Third-party credits are available independently of any entitlement,
    # credential lookup, renewal or network connection.
    credits = menu_bar.GetMenu(help_index).Append(wx.ID_ANY, PDFIUM_CREDITS_CAPTION)
    def open_credits(event):
        from .desktop_app import show_text
        show_pdfium_credits(frame, show_text)
    frame.Bind(wx.EVT_MENU, open_credits, credits)
    register_menu_command(frame, CommandSpec('delivery.pdfium_credits',
                          PDFIUM_CREDITS_CAPTION, 'main', ''), credits)
    frame._trust_actions_installed = True
    controller = getattr(frame, 'trust_controller', None)
    if controller is None or controller.refresh is None:
        return
    host = IdleRenewalHost(controller.refresh, enabled=controller.automatic_refresh)
    frame.trust_renewal_host = host
    window_id = frame.GetId()
    timer = wx.Timer(frame)
    frame.trust_renewal_timer = timer
    def idle(event=None):
        host.set_idle(not getattr(frame, 'working', False) and not getattr(frame, '_closing', False))
    def close(event):
        if event.GetId() == window_id:
            timer.Stop()
            host.close()
        event.Skip()
    frame.Bind(wx.EVT_TIMER, idle, timer)
    frame.Bind(wx.EVT_WINDOW_DESTROY, close)
    if controller.automatic_refresh:
        idle()
        host.start()
        timer.Start(1000)
