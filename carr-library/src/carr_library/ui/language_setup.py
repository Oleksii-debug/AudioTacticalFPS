"""Explicit native download choice reused by the current reading dialogs."""
import os
from pathlib import Path
from uuid import uuid4

from ..reader.language_setup import plan
from .studio_dialog_language import dialog_translator

LANGUAGE_UK = {
    'Choose another local KX-47 folder...': 'Вибрати іншу локальну теку KX-47…',
    'Selected local KX-47 folder: {path}. Choose Suggest Ukrainian stress to review the current passage.': 'Вибрана локальна тека KX-47: {path}. Натисніть «Запропонувати українські наголоси», щоб переглянути поточний уривок.',
    'The saved language component choice could not be read. Choose a local component or install it again.': 'Не вдалося прочитати збережений вибір мовного компонента. Виберіть локальний компонент або встановіть його знову.',
    'Saved Ukrainian stress folder: {path}. It will be checked when you choose Suggest Ukrainian stress.': 'Збережена папка українських наголосів: {path}. Програма перевірить її після натискання «Запропонувати українські наголоси».',
    'Install Ukrainian stress...': 'Встановити українські наголоси…',
    'Install dictionary...': 'Встановити словник…',
    'Install a reading language component': 'Встановлення мовного компонента для читання',
    'Choose the spelling dictionary language': 'Виберіть мову словника правопису',
    'Ukrainian spelling dictionary': 'Український словник правопису',
    'English spelling dictionary': 'Англійський словник правопису',
    'Ukrainian dictionary stress': 'Українські словникові наголоси',
    'Choose a folder for the new local language component': 'Виберіть теку нового локального мовного компонента',
    'Approve the local language component': 'Підтвердьте встановлення мовного компонента',
    'Download up to {size} MiB for {label} into:\n{path}\n\n'
    'Only the fixed component files are requested from Python/PyPI or the upstream dictionary repository. '
    'Your books and reading text are not sent. Original licenses and notices remain with the component. '
    'Setup does not execute downloaded programs or change the reading copy. '
    'After setup, the existing local review still requires an explicit preview and Apply.\n\n'
    'Approve these downloads and local installation?':
        'Завантажити до {size} МіБ для компонента «{label}» до:\n{path}\n\n'
        'Завантажуються лише визначені файли Python/PyPI або словника з його вихідного репозиторію. '
        'Книжки й текст для читання не надсилаються. Оригінальні ліцензії та повідомлення зберігаються поруч. '
        'Встановлення не запускає завантажені програми й не змінює копію для читання. '
        'Після нього звичайна локальна перевірка також потребує окремого перегляду й застосування.\n\n'
        'Погоджуєтеся на ці завантаження та локальне встановлення?',
    'Downloading and verifying the selected language component. Cancel remains available.':
        'Завантаження й перевірка вибраного мовного компонента. Доступне скасування.',
    'Ukrainian stress is installed at {path}. Choose Suggest Ukrainian stress to review the current passage.':
        'Українські наголоси встановлено до {path}. Виберіть пропозицію наголосів, щоб переглянути поточний уривок.',
    'The dictionary is installed and selected. Choose Review spelling to check the current passage.':
        'Словник встановлено й вибрано. Натисніть перевірку правопису для поточного уривка.',
    'Language component setup was cancelled.': 'Встановлення мовного компонента скасовано.',
    'The reviewed Ukrainian stress runtime requires Windows x64.':
        'Перевірене середовище українських наголосів потребує Windows x64.',
    'The selected language component plan changed.': 'План встановлення мовного компонента змінився.',
    'Choose a new component folder outside the library and application.':
        'Виберіть нову теку компонента поза бібліотекою та програмою.',
    'Choose a new component folder; existing files are never replaced.':
        'Виберіть нову теку компонента; наявні файли не замінюються.',
    'The selected library changed during language component setup.':
        'Під час встановлення мовного компонента вибрана бібліотека змінилася.',
    'The language component download exceeded its time budget.':
        'Перевищено час завантаження мовного компонента.',
    'Language setup stopped to preserve free disk space.':
        'Встановлення мовного компонента зупинено, щоб зберегти вільне місце на диску.',
    'A component file differs from its fixed upstream identity.':
        'Файл компонента не відповідає перевіреному оригіналу.',
}


def choose_language_component(parent, wx, *, kind=None, current=lambda: True):
    """Return one reviewed plan and new destination only after explicit Yes."""
    tr = dialog_translator(parent, LANGUAGE_UK)
    if not current():
        return None
    if kind is None:
        chooser = wx.SingleChoiceDialog(parent, tr('Choose the spelling dictionary language'),
            tr('Install a reading language component'),
            [tr('Ukrainian spelling dictionary'), tr('English spelling dictionary')])
        try:
            if chooser.ShowModal() != wx.ID_OK or not current():
                return None
            selected = chooser.GetSelection()
            if selected not in (0, 1):
                raise ValueError('Choose the spelling dictionary language')
            kind = ('uk-dictionary', 'en-dictionary')[selected]
        finally:
            chooser.Destroy()
    approved_plan = plan(kind)
    chooser = wx.DirDialog(parent, tr('Choose a folder for the new local language component'),
        defaultPath=os.environ.get('LOCALAPPDATA', str(Path.home())), style=wx.DD_DIR_MUST_EXIST)
    try:
        if chooser.ShowModal() != wx.ID_OK or not current():
            return None
        destination = Path(chooser.GetPath()) / ('Resonance-' + kind + '-' + uuid4().hex[:8])
    finally:
        chooser.Destroy()
    choice = wx.MessageBox(tr(
        'Download up to {size} MiB for {label} into:\n{path}\n\n'
        'Only the fixed component files are requested from Python/PyPI or the upstream dictionary repository. '
        'Your books and reading text are not sent. Original licenses and notices remain with the component. '
        'Setup does not execute downloaded programs or change the reading copy. '
        'After setup, the existing local review still requires an explicit preview and Apply.\n\n'
        'Approve these downloads and local installation?',
        size=(approved_plan['download_budget_bytes'] + 1024 ** 2 - 1) // 1024 ** 2,
        label=tr(approved_plan['label']), path=destination),
        tr('Approve the local language component'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent)
    if choice != wx.YES or not current() or approved_plan != plan(kind):
        return None
    return approved_plan, destination
