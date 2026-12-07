"""Presentation-only translations for the existing keyboard command registry."""
from .menu_localization import _ACTION_UK, UI_LANGUAGES
from .builtin_keyboard_commands import plain_caption

_TEXT_UK = {
    "A shortcut must be text of at most 64 characters.": "Скорочення має бути текстом завдовжки не більше 64 символів.",
    "A shortcut cannot contain control characters.": "Скорочення не може містити керівних символів.",
    "Use a shortcut such as Ctrl+Shift+K, or leave it empty.": "Введіть скорочення, наприклад Ctrl+Shift+K, або залиште поле порожнім.",
    "Only Ctrl, Alt and Shift modifiers are supported.": "Підтримуються лише модифікатори Ctrl, Alt і Shift.",
    "A shortcut cannot repeat a modifier.": "У скороченні не можна повторювати модифікатор.",
    "Unsupported key. Use a letter, digit, F1–F24 or a named navigation key.": "Непідтримувана клавіша. Використайте літеру, цифру, F1–F24 або названу клавішу навігації.",
    "This key combination is reserved for native editing, navigation, screen-reader or operating-system controls.": "Цю комбінацію зарезервовано для редагування, навігації, програми екранного доступу або системного керування.",
    "The keyboard settings are not valid UTF-8 JSON.": "Налаштування клавіатури не є коректним JSON у кодуванні UTF-8.",
    "The keyboard settings format is unsupported.": "Формат налаштувань клавіатури не підтримується.",
    "The keyboard settings contain a duplicate JSON key.": "Налаштування клавіатури містять повторюваний ключ JSON.",
    'Choose a command context.': 'Виберіть контекст команди.',
    'Keyboard guide': 'Посібник з керування клавіатурою',
    'Keyboard command registry is not ready. Use Alt for the menus and Tab or Shift+Tab to move between controls. Reopen the guide after the registry is available.': 'Реєстр клавіатурних команд ще не готовий. Натисніть Alt для меню, Tab або Shift+Tab для переходу між елементами. Відкрийте посібник повторно, коли реєстр буде доступний.',
    'Alt opens the native menus. Alt+O opens Options. Tab and Shift+Tab move between controls.': 'Alt відкриває системні меню програми. Alt+O відкриває Параметри. Tab і Shift+Tab переміщують між елементами керування.',
    'Use Options, Find a command to search commands by name and run the selected action.': 'У меню Параметри виберіть Знайти команду, щоб шукати команди за назвою та виконати вибрану дію.',
    'Options, Keyboard shortcuts edits separate Main window and Reading Desk bindings.': 'Параметри, Клавіатурні скорочення дають змогу окремо налаштувати Головне вікно та Читальний стіл.',
    'These shortcuts work inside this application. Your usual text-editing and screen-reader keys remain available.': 'Ці скорочення діють у межах програми. Звичні клавіші редагування тексту та програми екранного доступу залишаються доступними.',
    'Current Main window shortcuts:': 'Поточні скорочення головного вікна:',
    'Within the Reading Desk, open Reader keyboard guide for its current contextual bindings.': 'У Читальному столі відкрийте Посібник з клавіатури читача, щоб переглянути його поточні контекстні скорочення.',
    'Choose a library or research topic before running scoped actions. The original handlers still check access and selections.': 'Виберіть бібліотеку або дослідницьку тему перед виконанням дій у цьому контексті. Початкові обробники й надалі перевіряють доступ і вибрані елементи.',
    'Library, Import Center manages files, folders and resumable import queues.': 'Бібліотека, Центр імпорту керує файлами, папками й чергами імпорту з можливістю продовження.',
    'Academic library manages references, reading progress, tags and notes. Bibliography exports references.': 'Академічна бібліотека керує посиланнями, перебігом читання, мітками й нотатками. Бібліографія експортує посилання.',
    'Research Search Center searches only the libraries you explicitly select.': 'Центр дослідницького пошуку шукає лише в явно вибраних бібліотеках.',
    'Original source text stays read-only. Put your commentary in Evidence and Notes.': 'Оригінальний текст джерела доступний лише для читання. Додавайте коментарі в розділі Свідчення й нотатки.',
    'Reading or bookmarks do not approve quotations. Unknown printed pagination remains unknown.': 'Читання або закладки не підтверджують цитат. Невідома друкована нумерація сторінок залишається невідомою.',
    'Keyboard shortcuts': 'Клавіатурні скорочення',
    'Choose a context and command. Type a combination such as Ctrl+Shift+J; leave it empty to remove it. Changes take effect only when you choose Save.': 'Виберіть контекст і команду. Введіть комбінацію, наприклад Ctrl+Shift+J; залиште поле порожнім, щоб вилучити її. Зміни набудуть чинності лише після збереження.',
    'Main window': 'Головне вікно', 'Reading Desk': 'Читальний стіл',
    'Command context': 'Контекст команди', 'Filter commands': 'Фільтр команд',
    'Filter keyboard commands': 'Фільтр клавіатурних команд',
    'Commands and their current shortcuts': 'Команди та їхні поточні скорочення',
    'Shortcut for selected command': 'Скорочення вибраної команди',
    'Shortcut for selected command; leave empty to unassign': 'Скорочення вибраної команди; порожнє поле вилучає скорочення',
    '&Assign shortcut': 'Призначити скорочення (&A)', 'Reset &selected': 'Відновити вибране (&S)',
    'Reset &all defaults': 'Відновити всі типові (&L)', '&Import keymap...': 'Імпортувати скорочення (&I)...',
    '&Export keymap...': 'Експортувати скорочення (&E)...',
    'Keyboard settings status': 'Стан налаштувань клавіатури', '&Save': 'Зберегти (&V)', 'Cancel': 'Скасувати',
    'Not assigned': 'Не призначено', 'Choose a command first.': 'Спочатку виберіть команду.',
    'Shortcut assigned in this draft. Choose Save to apply the changes.': 'Скорочення призначено в чернетці. Збережіть зміни, щоб застосувати їх.',
    'Default restored for this command in the draft. Choose Save to apply.': 'Типове скорочення відновлено в чернетці. Збережіть зміни, щоб застосувати їх.',
    'All default shortcuts are selected in this draft. Choose Save to apply.': 'У чернетці вибрано всі типові скорочення. Збережіть зміни, щоб застосувати їх.',
    'Import keyboard shortcuts': 'Імпорт клавіатурних скорочень', 'Export keyboard shortcuts': 'Експорт клавіатурних скорочень',
    'Keymap JSON (*.json)|*.json': 'Скорочення JSON (*.json)|*.json',
    'Keymap imported into the draft. Review it and choose Save to apply.': 'Скорочення імпортовано в чернетку. Перевірте та збережіть їх.',
    'Keymap not imported; the current draft was kept. ': 'Скорочення не імпортовано; поточну чернетку збережено. ',
    'The draft keymap was exported. Application shortcuts change only after Save.': 'Чернетку скорочень експортовано. Скорочення програми зміняться лише після збереження.',
    'Keymap not exported. ': 'Скорочення не експортовано. ',
    'The active library folder changed. Close and reopen keyboard settings.': 'Папку активної бібліотеки змінено. Закрийте й повторно відкрийте налаштування клавіатури.',
    'Shortcuts were not saved. ': 'Скорочення не збережено. ',
    'Find a command': 'Знайти команду',
    'Search commands. Use Tab to choose a result, then Run command.': 'Шукайте команди. Натисніть Tab, виберіть результат і виконайте команду.',
    'Search commands by name': 'Пошук команд за назвою', 'Matching commands and shortcuts': 'Знайдені команди та скорочення',
    'Command availability': 'Доступність команди', '&Run command': 'Виконати команду (&R)',
    'Ready to run.': 'Готово до виконання.', 'This command is unavailable in the current view.': 'Ця команда недоступна в поточному вікні.',
    'unavailable': 'недоступно',
    'No matching commands.': 'Не знайдено відповідних команд.',
    'Keyboard shortcuts changed while this dialog was open. Close and reopen keyboard settings.': 'Клавіатурні скорочення змінилися, поки це вікно було відкрите. Закрийте й повторно відкрийте налаштування клавіатури.',
    'Keyboard settings error: ': 'Помилка налаштувань клавіатури: ',
}
_READER_UK = {
    'reader.previous': 'Попередня позиція джерела', 'reader.next': 'Наступна позиція джерела',
    'reader.goto': 'Перейти до позиції читання', 'reader.first': 'Почати з першої позиції джерела',
    'reader.back': 'Назад у сеансі читання', 'reader.forward': 'Уперед у сеансі читання',
    'reader.where': 'Де я?', 'reader.bookmark_add': 'Додати іменовану закладку сторінки',
    'reader.bookmarks': 'Керувати закладками сторінок', 'reader.help': 'Посібник з клавіатури читача',
    'reader.commands': 'Знайти команду читача', 'reader.settings': 'Клавіатурні скорочення читача',
    'reader.speak': 'Читати вголос із цього джерела',
}
_MENU_LABELS_UK = {plain_caption(key): value.rstrip('.…') for key, value in _ACTION_UK.items()}


def interface_language(manager):
    language = getattr(getattr(manager, 'frame', None), 'ui_language', 'en')
    return language if language in UI_LANGUAGES else 'en'


def dialog_text(language, message):
    return _TEXT_UK.get(message, message) if language == 'uk' else message


def command_label(language, command):
    if language != 'uk':
        return command.label
    return _READER_UK.get(command.command_id, _MENU_LABELS_UK.get(plain_caption(command.label), command.label))


def matches_command(language, command, shortcut, query):
    needle = query.strip().casefold()
    # The query is bilingual even when the displayed interface is English.
    return any(needle in value.casefold() for value in
               (command.label, command_label(language, command),
                command_label('uk', command), shortcut))


# Translate only application-owned prefixes; keep exception diagnostics verbatim.
_NOTICE_UK = {
    "Keyboard settings could not be loaded. Default shortcuts are active. The existing file was kept. Open Options, Keyboard shortcuts to repair it. ": "Не вдалося завантажити налаштування клавіатури. Діють типові скорочення. Наявний файл збережено. Для виправлення відкрийте Параметри, Клавіатурні скорочення. ",
    "Some keyboard settings conflict with newly installed commands. Safe defaults are active; conflicting defaults are unassigned. The saved file was kept. Review Options, Keyboard shortcuts. ": "Деякі налаштування клавіатури конфліктують із новими командами. Діють безпечні типові скорочення; конфліктні типові скорочення не призначено. Збережений файл не змінено. Перевірте Параметри, Клавіатурні скорочення. ",
    "The canonical keyboard preferences were kept unchanged. Review Options, Keyboard shortcuts before using them. ": "Канонічні налаштування клавіатури залишено без змін. Перед використанням перевірте Параметри, Клавіатурні скорочення. ",
    "The older keyboard preferences were kept unchanged. Review Options, Keyboard shortcuts before using them. ": "Попередні налаштування клавіатури залишено без змін. Перед використанням перевірте Параметри, Клавіатурні скорочення. ",
}


def localize_load_notice(language, notice):
    if language == 'uk':
        for prefix, translated in _NOTICE_UK.items():
            if notice.startswith(prefix):
                return translated + notice[len(prefix):]
    return notice
