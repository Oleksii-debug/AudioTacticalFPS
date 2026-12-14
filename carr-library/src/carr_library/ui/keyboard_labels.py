"""Presentation-only translations for the existing keyboard command registry."""
from dataclasses import dataclass

from .command_registry import ShortcutConflictError
from .menu_localization import _ACTION_UK, _MENU_UK, UI_LANGUAGES
from .builtin_keyboard_commands import plain_caption

_TEXT_UK = {
    "Native main-window menus require the main context.": "Системні меню головного вікна потребують контексту main.",
    "This command is already waiting for keyboard registration.": "Ця команда вже очікує реєстрації клавіатурного скорочення.",
    "A historical command path has no unique live command.": "Історичному шляху команди не відповідає єдина чинна команда.",
    "An older shortcut refers to a command unavailable in this version.": "Попереднє скорочення посилається на команду, недоступну в цій версії.",
    "Several older shortcuts refer to the same command.": "Кілька попередніх скорочень посилаються на одну команду.",
    "Duplicate canonical preference field.": "Повторюване поле канонічних налаштувань.",
    "Canonical preferences are empty or exceed their size limit.": "Канонічні налаштування порожні або перевищують допустимий розмір.",
    "Non-finite canonical preference value.": "Нескінченне або невизначене значення канонічних налаштувань.",
    "Canonical preferences must be bounded UTF-8 JSON.": "Канонічні налаштування мають бути JSON у кодуванні UTF-8 обмеженого розміру.",
    "Invalid canonical shortcut.": "Некоректне канонічне скорочення.",
    "Invalid canonical shortcut modifiers.": "Некоректні модифікатори канонічного скорочення.",
    "Unsupported canonical shortcut key.": "Непідтримувана клавіша канонічного скорочення.",
    "Canonical letter shortcuts require Ctrl.": "Канонічні скорочення з літерами потребують Ctrl.",
    "Unsupported canonical shortcut schema.": "Непідтримувана схема канонічних скорочень.",
    "Invalid canonical menu action path.": "Некоректний канонічний шлях команди меню.",
    "Canonical shortcut overrides cannot claim a reserved key.": "Канонічні перевизначення скорочень не можуть використовувати зарезервовану клавішу.",
    "Canonical shortcut overrides conflict.": "Канонічні перевизначення скорочень конфліктують.",
    "Canonical preferences exceed their size limit.": "Канонічні налаштування перевищують допустимий розмір.",
    "Canonical preferences changed while opening.": "Канонічні налаштування змінилися під час відкриття.",
    "Canonical preferences changed while reading.": "Канонічні налаштування змінилися під час читання.",
    "Canonical UI preferences are being saved. Retry when idle.": "Канонічні налаштування інтерфейсу зберігаються. Повторіть спробу після завершення.",
    "Canonical UI preferences changed after migration was reviewed.": "Канонічні налаштування інтерфейсу змінилися після перевірки перенесення.",
    "Open the native keyboard settings before importing menu shortcuts.": "Відкрийте системні налаштування клавіатури програми перед імпортом скорочень меню.",
    "The current native menu has an ambiguous command path.": "Поточне системне меню має неоднозначний шлях команди.",
    "The current native menu has duplicate command paths.": "Поточне системне меню має повторювані шляхи команд.",
    "The current native menu has an ambiguous root path.": "Поточне системне меню має неоднозначний кореневий шлях.",
    "Two older shortcut formats are present. Review their assignments before saving a current map.": "Виявлено два попередні формати скорочень. Перевірте їхні призначення перед збереженням поточних скорочень.",
    "Several canonical shortcuts would retarget the same command.": "Кілька канонічних скорочень було б перенесено на одну команду.",
    "Previous native-menu shortcuts imported; the original file was kept.": "Попередні скорочення системного меню імпортовано; оригінальний файл збережено.",
    "Command ID must be a stable lowercase command identifier.": "Ідентифікатор команди має бути сталим і містити малі латинські літери.",
    "Context must be a stable lowercase command identifier.": "Ідентифікатор контексту має бути сталим і містити малі латинські літери.",
    "A command needs a nonempty single-line label.": "Команда потребує непорожньої однорядкової назви.",
    "Register a CommandSpec.": "Зареєструйте опис команди CommandSpec.",
    "The command registry is full.": "Реєстр команд заповнено.",
    "Shortcut bindings must be a bounded command-to-shortcut object.": "Прив’язки клавіш мають бути об’єктом відповідності команд і скорочень обмеженого розміру.",
    "Keyboard settings and their folders must not be symbolic links.": "Налаштування клавіатури та їхні папки не можуть бути символічними посиланнями.",
    "The selected keyboard settings file no longer exists. Choose it again.": "Вибраного файла налаштувань клавіатури більше немає. Виберіть його знову.",
    "The keyboard settings folder is invalid.": "Папка налаштувань клавіатури некоректна.",
    "The keyboard settings path must be a regular file.": "Шлях налаштувань клавіатури має вказувати на звичайний файл.",
    "The keyboard settings file must not have hard links.": "Файл налаштувань клавіатури не може мати жорстких посилань.",
    "The keyboard settings file is invalid or exceeds 64 KiB.": "Файл налаштувань клавіатури некоректний або перевищує 64 КіБ.",
    "Keyboard settings changed while opening them. Try again.": "Налаштування клавіатури змінилися під час відкриття. Спробуйте ще раз.",
    "Keyboard settings changed while reading them. Try again.": "Налаштування клавіатури змінилися під час читання. Спробуйте ще раз.",
    "The keyboard settings file exceeds 64 KiB.": "Файл налаштувань клавіатури перевищує 64 КіБ.",
    "The keyboard settings must contain at most 512 command bindings.": "Налаштування клавіатури можуть містити не більше 512 прив’язок команд.",
    "Keyboard settings validation requires immutable bytes.": "Для перевірки налаштувань клавіатури потрібна незмінна послідовність байтів.",
    "The keyboard settings exceed 64 KiB.": "Налаштування клавіатури перевищують 64 КіБ.",
    "Keyboard settings changed in another window. Reload them before saving your changes.": "Налаштування клавіатури змінено в іншому вікні. Завантажте їх повторно перед збереженням змін.",
    "Keyboard settings changed before saving. Reload them before saving your changes.": "Налаштування клавіатури змінилися перед збереженням. Завантажте їх повторно перед збереженням змін.",
    "Keyboard settings are being saved by another window. Try again.": "Налаштування клавіатури зберігаються в іншому вікні. Спробуйте ще раз.",
    "A main-window menu command must use the main context.": "Команда меню головного вікна має використовувати контекст main.",
    "The command is already registered with different metadata.": "Команду вже зареєстровано з іншими метаданими.",
    "The command is not attached to the current menu bar.": "Команду не приєднано до поточного рядка меню.",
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
    'Shortcuts were saved, but cleanup failed. ': 'Скорочення збережено, але завершення операції не вдалося. ',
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


# Translate only application-owned diagnostic prefixes, keeping their data intact.
_DIAGNOSTIC_PREFIX_UK = {
    "Keyboard settings could not be read: ": "Не вдалося прочитати налаштування клавіатури: ",
    "Keyboard settings could not be saved: ": "Не вдалося зберегти налаштування клавіатури: ",
    "This keyboard combination is unavailable: ": "Ця комбінація клавіш недоступна: ",
    "Unknown command: ": "Невідома команда: ",
    "Command ID is already registered: ": "Ідентифікатор команди вже зареєстровано: ",
    "Duplicate native command: ": "Повторювана системна команда: ",
    "An older shortcut command is unavailable: ": "Попередня команда скорочення недоступна: ",
    "The keymap contains conflicting bindings for ": "Карта клавіш містить суперечливі призначення для ",
}


def diagnostic_argument(error):
    """Keep owned structured errors intact; stringify unknown providers."""
    return error if isinstance(error, ShortcutConflictError) else str(error)


@dataclass(frozen=True)
class _LoadDiagnostic:
    prefix: str
    detail: ShortcutConflictError


def notice_with_detail(prefix, error):
    if isinstance(error, ShortcutConflictError):
        return _LoadDiagnostic(prefix, error)
    return prefix + str(error)


def dialog_text(language, message):
    if isinstance(message, ShortcutConflictError):
        if language != 'uk':
            return str(message)
        if message.second_label is None:
            return (f'{message.shortcut} використовується командою {message.first_label}. '
                    'Виберіть інше скорочення.')
        context = {'main': 'Головне вікно', 'reader': 'Читальний стіл'}.get(
            message.context, message.context)
        return (f'{message.shortcut} призначено двом командам: "{message.first_label}" і '
                f'"{message.second_label}" у контексті {context}. '
                'Вилучіть або змініть одне призначення.')
    if language != 'uk':
        return message
    if message in _TEXT_UK:
        return _TEXT_UK[message]
    prefix = 'The original shortcut changed for '
    suffix = '. Review it before assigning a new key.'
    if message.startswith(prefix) and message.endswith(suffix) and len(message) > len(prefix) + len(suffix):
        return ('Початкове скорочення змінилося для ' + message[len(prefix):-len(suffix)]
                + '. Перевірте його перед призначенням нової клавіші.')
    for prefix, translated in _DIAGNOSTIC_PREFIX_UK.items():
        if message.startswith(prefix) and len(message) > len(prefix):
            return translated + message[len(prefix):]
    return message


def command_label(language, command):
    if language != 'uk':
        return command.label
    translated = _READER_UK.get(command.command_id, _MENU_LABELS_UK.get(plain_caption(command.label)))
    if translated is not None:
        return translated
    # Legacy menu registrations store a canonical path, not merely a leaf
    # caption. Translate its owned components without changing its stable ID
    # or the original English label used by the search and keymap.
    parts = command.label.split(' — ')
    if command.command_id.startswith('menu.') and len(parts) > 1 and parts[0] in _MENU_UK:
        top = _MENU_UK[parts[0]].rsplit(' (&', 1)[0]
        return ' — '.join([top, *(_MENU_LABELS_UK.get(plain_caption(part), part)
                                   for part in parts[1:])])
    return command.label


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
    if isinstance(notice, _LoadDiagnostic):
        prefix = _NOTICE_UK.get(notice.prefix, notice.prefix) if language == 'uk' else notice.prefix
        return prefix + dialog_text(language, notice.detail)
    if language == 'uk':
        for prefix, translated in _NOTICE_UK.items():
            if notice.startswith(prefix):
                return translated + dialog_text(language, notice[len(prefix):])
    return dialog_text(language, notice)
