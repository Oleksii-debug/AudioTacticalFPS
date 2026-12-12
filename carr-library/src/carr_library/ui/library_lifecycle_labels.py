"""Fixed library-lifecycle captions; stored names, descriptions and paths stay literal."""

from .progress_labels import caption
from .studio_dialog_language import dialog_translator


_UK = {
    "Resume import": "Продовжити імпорт",
    "Review imported page": "Перевірити імпортовану сторінку",
    "Choose an import to resume from its retained original.": "Виберіть імпорт, який потрібно продовжити зі збереженого оригіналу.",
    "Choose the import whose current page you want to review.": "Виберіть імпорт, поточну сторінку якого потрібно перевірити.",
    "Choose one import from the list.": "Виберіть один імпорт зі списку.",
    "Import {state}. ": "Імпорт: {state}. ",
    " Choose Library, Review pending imported page to check this page.": " Для перевірки сторінки виберіть «Бібліотека», «Перевірити імпортовану сторінку».",
    "Imported page to compare with the original": "Імпортована сторінка для звірення з оригіналом",
    "Physical PDF page {page}": "Фізична сторінка PDF {page}",
    "Compare the entire extracted text below with the same physical page of the original PDF.": "Звірте весь наведений нижче видобутий текст із тією самою фізичною сторінкою оригінального PDF.",
    "Have you independently compared all the extracted text with this original PDF page? Confirm only after that comparison. Printed page numbers remain unverified.": "Ви незалежно звірили весь видобутий текст із цією сторінкою оригінального PDF? Підтверджуйте лише після такого звірення. Друковані номери сторінок залишаються неперевіреними.",
    "Confirm independent imported-page review": "Підтвердити незалежну перевірку імпортованої сторінки",
    "Independent page review": "Незалежна перевірка сторінки",
    "Reviewer name": "Ім’я особи, яка перевірила сторінку",
    "Page review saved. The imported book is ready to search.": "Перевірку сторінки збережено. В імпортованій книжці можна шукати.",
    "Page review saved. Another page needs independent review. Choose Library, Review pending imported page again.": "Перевірку сторінки збережено. Ще одна сторінка потребує незалежної перевірки. Знову виберіть «Бібліотека», «Перевірити імпортовану сторінку».",
    "Page review saved. Import {state}. ": "Перевірку сторінки збережено. Імпорт: {state}. ",
    " Choose Resume interrupted import when ready.": " Коли будете готові, виберіть «Продовжити перерваний імпорт».",
    "Imported page review was not started: {error}": "Перевірку імпортованої сторінки не розпочато: {error}",
    'New library': 'Нова бібліотека',
    'Rename library': 'Перейменувати бібліотеку',
    'Describe library': 'Описати бібліотеку',
    'Library name': 'Назва бібліотеки',
    'Library description (optional)': 'Опис бібліотеки (необов’язково)',
    'Open library folder': 'Відкрити папку бібліотеки',
    'Choose an existing research-library data folder': 'Виберіть наявну папку даних дослідницької бібліотеки',
    'Choose an existing research-library data folder containing library.sqlite.':
        'Виберіть наявну папку даних дослідницької бібліотеки з файлом library.sqlite.',
    'The current library folder changed. Choose the folder again.':
        'Поточна папка бібліотеки змінилася. Виберіть папку знову.',
    'The selected library folder or catalog changed. Choose the folder again.':
        'Вибрана папка бібліотеки або її каталог змінилися. Виберіть папку знову.',
    'Opened library folder: {path}': 'Відкрито папку бібліотеки: {path}',
    'Library folder was not opened: {error}': 'Папку бібліотеки не відкрито: {error}',
    'Search collections unavailable: {error}': 'Пошукові колекції недоступні: {error}',
    'The library is closing.': 'Бібліотека закривається.',
    'The selected library or topic changed. Open the command again.':
        'Вибрана бібліотека або тема змінилася. Відкрийте команду знову.',
    'Open a library first.': 'Спочатку відкрийте бібліотеку.',
    'Enter a name of 1 to 512 characters.': 'Введіть назву від 1 до 512 символів.',
    'Library was not created: {error}': 'Бібліотеку не створено: {error}',
    'Library "{name}" was created. Select it in Library and research topic when ready.':
        'Бібліотеку «{name}» створено. Коли будете готові, виберіть її у списку «Бібліотека й дослідницька тема».',
    'Library "{name}" was created, but its view could not be opened: {error}':
        'Бібліотеку «{name}» створено, але відкрити її подання не вдалося: {error}',
    'Library was not renamed: {error}': 'Бібліотеку не перейменовано: {error}',
    'Library "{name}" was renamed, but its view could not be refreshed: {error}':
        'Бібліотеку «{name}» перейменовано, але оновити її подання не вдалося: {error}',
    'Archive library': 'Архівувати бібліотеку',
    'Archive library "{name}"? Its sources and notes will be preserved.':
        'Архівувати бібліотеку «{name}»? Її джерела й нотатки буде збережено.',
    'Archive': 'Архівувати',
    'Keep library': 'Залишити бібліотеку',
    'Cancel': 'Скасувати',
    'The library is no longer active.': 'Бібліотека більше не активна.',
    'The library changed while the dialog was open. Review it and try again.':
        'Бібліотека змінилася, поки діалог був відкритий. Перевірте дані й повторіть спробу.',
    'Library "{name}" archived. Its sources and notes are preserved.':
        'Бібліотеку «{name}» архівовано. Її джерела й нотатки збережено.',
    'Library was not archived: {error}': 'Бібліотеку не архівовано: {error}',
    'Library "{name}" was archived, but its view could not be refreshed: {error}':
        'Бібліотеку «{name}» архівовано, але оновити її подання не вдалося: {error}',
    'Archived libraries': 'Архівовані бібліотеки',
    'Choose a library to restore.': 'Виберіть бібліотеку для відновлення.',
    'Choose one archived library.': 'Виберіть одну архівовану бібліотеку.',
    'The archived library changed. Open the archived library list again.':
        'Архівована бібліотека змінилася. Відкрийте список архівованих бібліотек знову.',
    'Library was not restored: {error}': 'Бібліотеку не відновлено: {error}',
    'Library "{name}" was restored. Select it in Library and research topic when ready.':
        'Бібліотеку «{name}» відновлено. Коли будете готові, виберіть її у списку «Бібліотека й дослідницька тема».',
    'Library "{name}" was restored, but its view could not be opened: {error}':
        'Бібліотеку «{name}» відновлено, але відкрити її подання не вдалося: {error}',
    'library only': 'лише бібліотека',
    'topic {topic}': 'тема {topic}',
    '{label} (library {workspace}; {kind})': '{label} (бібліотека {workspace}; {kind})',
    '{original} (choice {number})': '{original} (варіант {number})',
}


def library_text(parent, message, **values):
    # Existing shared operation/cancellation captions keep a single translation.
    translated = dialog_translator(parent, _UK)(message)
    if translated == message:
        translated = caption(getattr(parent, 'ui_language', 'en'), message)
    return translated.format(**values) if values else translated


_IMPORT_STATE_UK = {
    'pending': 'очікує', 'queued': 'у черзі', 'running': 'виконується',
    'complete': 'завершено', 'superseded': 'замінено', 'failed': 'помилка',
    'quarantined': 'потребує незалежної перевірки сторінки',
    'cancelled': 'скасовано', 'interrupted': 'перервано', 'paused': 'призупинено',
    'excluded': 'виключено', 'processing': 'обробляється',
}


def import_state_caption(parent, state):
    """Render a known state without changing the persisted state identity."""
    if getattr(parent, 'ui_language', 'en') == 'uk' and state in _IMPORT_STATE_UK:
        return _IMPORT_STATE_UK[state]
    return state.replace('_', ' ')
