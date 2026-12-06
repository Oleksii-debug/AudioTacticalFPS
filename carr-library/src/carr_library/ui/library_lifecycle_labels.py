"""Fixed library-lifecycle captions; stored names, descriptions and paths stay literal."""

from .progress_labels import caption
from .studio_dialog_language import dialog_translator


_UK = {
    'New library': 'Нова бібліотека',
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
