"""English/Ukrainian presentation for explicit clipboard and reader controls."""
from .keyboard_labels import _TEXT_UK as _KEYBOARD_UK
from .narration_editor_labels import _UK as _NARRATION_UK
from .studio_dialog_language import dialog_translator


SESSION_UK = {
    **_KEYBOARD_UK,
    **_NARRATION_UK,
    'Tray and session hotkeys...': 'Трей і глобальні клавіші сеансу...',
    'Tray and session hotkeys': 'Трей і глобальні клавіші сеансу',
    'Show this reader': 'Показати це вікно читання',
    'Pause or resume voice reading': 'Призупинити або продовжити озвучення',
    'Stop voice reading': 'Зупинити озвучення',
    'Use Ctrl with Alt or Shift and a letter, digit or F1-F11. Native editing, Windows keys and F12 remain unavailable.':
        'Використайте Ctrl разом з Alt або Shift та літерою, цифрою чи F1–F11. Клавіші редагування, Windows і F12 недоступні.',
    'Choose explicitly whether to show the tray icon.': 'Явно виберіть, чи показувати піктограму в треї.',
    'Choose a different session hotkey for each action.': 'Виберіть окрему глобальну комбінацію для кожної дії.',
    'This reading window has closed or changed. Select its controls again.':
        'Це вікно читання закрилося або змінилося. Відкрийте його керування знову.',
    'A selected global hotkey belongs to the active application keymap. Choose an unassigned combination; your keymap was not changed.':
        'Вибрана глобальна комбінація вже належить чинній розкладці команд програми. Виберіть вільну комбінацію; ваші налаштування не змінено.',
    'Review a complete session-controls selection.': 'Перевірте всі налаштування керування сеансом.',
    'Another reader owns the session controls. Disable its controls or retry their pending cleanup before choosing this reader.':
        'Керування сеансом належить іншому вікну читання. Вимкніть його керування або повторіть незавершене звільнення, перш ніж вибрати це вікно.',
    'Previous session controls could not confirm cleanup. Retry cleanup first.':
        'Не підтверджено звільнення попереднього керування сеансом. Спочатку повторіть звільнення.',
    'The selected reader changed while enabling session controls.':
        'Під час увімкнення керування вибране вікно читання змінилося.',
    'Controls are inactive, but native cleanup could not be confirmed. Use Disable / retry cleanup. If the native receiver is gone, close the application before enabling a new session.':
        'Керування неактивне, але системне звільнення не підтверджено. Натисніть Вимкнути / повторити звільнення. Якщо системний одержувач уже закритий, закрийте програму перед увімкненням нового сеансу.',
    'Enabled for this reader until disabled or this reader closes. ':
        'Увімкнено для цього вікна до вимкнення або його закриття. ',
    'The tray icon is visible. ': 'Піктограма в треї видима. ',
    'Tray and global hotkeys are off. No selection is saved after application exit.':
        'Трей і глобальні клавіші вимкнені. Після виходу з програми ці налаштування не зберігаються.',
    ' Session controls were disabled.': ' Керування сеансом вимкнено.',
    'Global hotkeys require Windows.': 'Глобальні клавіші потребують Windows.',
    'A live native receiver is required; thread-wide registration is unavailable.':
        'Потрібний чинний системний одержувач; реєстрація на весь потік недоступна.',
    'Session tray controls and global hotkeys require Windows.':
        'Керування треєм і глобальними клавішами сеансу потребує Windows.',
    'The desktop owner has closed.': 'Головне вікно програми закрито.',
    'The native session receiver changed.': 'Системний одержувач сеансу змінився.',
    'This session exhausted its native hotkey IDs. Restart the application.':
        'У цьому сеансі вичерпано системні ідентифікатори гарячих клавіш. Перезапустіть програму.',
    '{shortcut} is unavailable. Choose another session hotkey.':
        'Комбінація {shortcut} недоступна. Виберіть іншу глобальну комбінацію для сеансу.',
    'The Windows tray is unavailable.': 'Трей Windows недоступний.',
    'The session tray icon could not be shown.': 'Не вдалося показати піктограму сеансу в треї.',
    'Disable these session controls': 'Вимкнути це керування сеансом',
    'Resonance: current voice reader': 'Резонанс: поточне озвучення',
    'Open the desktop application before choosing session controls.':
        'Відкрийте головне вікно програми перед вибором керування сеансом.',
    'The application session-controls owner is unavailable.': 'Власник керування сеансом програми недоступний.',
    'Tray controls and session global hotkeys are available in Windows builds.':
        'Керування треєм і глобальними клавішами сеансу доступне у Windows.',
    'Controls apply only to this reader. Show brings it forward without starting speech. Nothing is enabled automatically or saved for the next application launch.':
        'Керування діє лише для цього вікна читання. Команда Показати виводить його на передній план без запуску мовлення. Нічого не вмикається автоматично й не зберігається для наступного запуску програми.',
    'Show a tray icon for this reader': 'Показати піктограму цього вікна читання в треї',
    'Enable tray icon for this reader': 'Увімкнути піктограму цього вікна читання в треї',
    'Enable the following global hotkeys for this session': 'Увімкнути наведені глобальні клавіші для цього сеансу',
    'Explicitly enable session global hotkeys': 'Явно ввімкнути глобальні клавіші сеансу',
    '{action} (blank means unassigned)': '{action} (порожнє поле — без комбінації)',
    '{action} session hotkey': 'Глобальна комбінація сеансу: {action}',
    'Session controls status': 'Стан керування сеансом',
    'Apply for this reader': 'Застосувати до цього вікна читання',
    'Disable / retry cleanup': 'Вимкнути / повторити звільнення',
    'Close': 'Закрити',
    'Enter at least one explicit session hotkey, or turn global hotkeys off.':
        'Введіть принаймні одну комбінацію сеансу або вимкніть глобальні клавіші.',
    'Session controls are inactive but their native cleanup is pending. Close the reader again to retry.':
        'Керування сеансом неактивне, але його системне звільнення ще триває. Повторно закрийте вікно читання, щоб спробувати знову.',
    'The clipboard is busy. Close the other clipboard operation and try again.':
        'Буфер обміну зайнятий. Завершіть іншу операцію з ним і спробуйте знову.',
    'The clipboard does not contain Unicode text.': 'Буфер обміну не містить тексту Unicode.',
    'Clipboard text could not be captured. Copy it again and retry.':
        'Не вдалося прочитати текст із буфера обміну. Скопіюйте його знову й повторіть спробу.',
    'Copy some text before opening a clipboard reading copy.':
        'Скопіюйте текст перед відкриттям копії для читання з буфера обміну.',
    'Reading text must be Unicode text without NUL characters.':
        'Текст для читання має бути Unicode без нульових символів.',
    'Reading text contains invalid Unicode.': 'Текст для читання містить некоректний Unicode.',
    'This reading section exceeds the 8 MiB editing budget. Open a smaller section.':
        'Цей розділ для читання перевищує ліміт редагування 8 МіБ. Відкрийте менший розділ.',
}


def session_translator(parent):
    return dialog_translator(parent, SESSION_UK)
