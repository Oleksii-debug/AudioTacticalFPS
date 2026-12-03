"""Presentation strings for the existing source reader; originals stay exact."""
import re

from .studio_dialog_language import dialog_translator


READING_UK = {
    'Read book — {title}': 'Читання книжки — {title}',
    'Current source location and verification status': 'Поточне місце в джерелі та стан перевірки',
    'Full source page or text segment': 'Повна сторінка або фрагмент тексту джерела',
    'Previous source location': 'Попереднє місце в джерелі',
    'Next source location': 'Наступне місце в джерелі',
    'Go to reading position...': 'Перейти до місця читання...',
    'Start at first source location': 'Почати з першого місця в джерелі',
    'Back in reading session': 'Назад у сеансі читання',
    'Forward in reading session': 'Уперед у сеансі читання',
    'Where am I?': 'Де я перебуваю?',
    'Add named page bookmark...': 'Додати іменовану закладку сторінки...',
    'Manage page bookmarks...': 'Керувати закладками сторінок...',
    'Reader keyboard guide': 'Посібник з клавіатури читача',
    'Find a reader command...': 'Знайти команду читача...',
    'Reader keyboard shortcuts...': 'Клавіатурні скорочення читача...',
    'Create editable reading copy...': 'Створити редаговану копію для читання...',
    'Read aloud from this source...': 'Читати це джерело вголос...',
    'Reading operation status': 'Стан операції читання',
    'Cancel reader operation': 'Скасувати операцію читання',
    'Close reader': 'Закрити читач',
    'Preparing editable reading copy': 'Підготовка редагованої копії для читання',
    'Wait for the current reader operation or choose Cancel reader operation.':
        'Дочекайтеся завершення поточної операції або виберіть «Скасувати операцію читання».',
    'Source location loaded. Page-level resume saved. ': 'Місце в джерелі відкрито. Позицію сторінки для продовження збережено. ',
    'Use {shortcut} for reader shortcuts.': 'Натисніть {shortcut}, щоб переглянути скорочення читача.',
    'Choose Reader keyboard guide for shortcuts.': 'Скорочення наведені в посібнику з клавіатури читача.',
    'Opening source location': 'Відкриття місця в джерелі',
    'Opening first source location': 'Відкриття першого місця в джерелі',
    'Returning to reading location': 'Повернення до місця читання',
    'Go to reading position': 'Перехід до місця читання',
    'Position from 1 to {total} in source order. This is not an asserted printed page number.':
        'Місце від 1 до {total} за порядком джерела. Це не підтверджений номер друкованої сторінки.',
    'Enter a whole-number reading position.': 'Введіть цілий номер місця читання.',
    'Enter a reading position from 1 to {total}.': 'Введіть місце читання від 1 до {total}.',
    'Opening reading position': 'Відкриття місця читання',
    'Checking current source location': 'Перевірка поточного місця в джерелі',
    'Current source location checked.': 'Поточне місце в джерелі перевірено.',
    'Open a reading position first.': 'Спочатку відкрийте місце читання.',
    'Add page bookmark': 'Додавання закладки сторінки',
    'Bookmark name. The bookmark saves this source page or text segment.':
        'Назва закладки. Закладка зберігає цю сторінку або фрагмент тексту джерела.',
    'Saving page bookmark': 'Збереження закладки сторінки',
    'Page bookmark saved.': 'Закладку сторінки збережено.',
    'This book has no page bookmarks yet. ': 'У цій книжці ще немає закладок сторінок. ',
    'Use {shortcut} to add one.': 'Натисніть {shortcut}, щоб додати закладку.',
    'Choose Add named page bookmark.': 'Виберіть «Додати іменовану закладку сторінки».',
    '{label}; {kind} {index}; source revision {revision}': '{label}; {kind} {index}; версія джерела {revision}',
    'Page bookmarks': 'Закладки сторінок',
    'Choose a bookmark.': 'Виберіть закладку.',
    'Bookmark action': 'Дія із закладкою',
    'Open bookmark': 'Відкрити закладку',
    'Rename bookmark': 'Перейменувати закладку',
    'Delete bookmark': 'Видалити закладку',
    'Opening bookmarked source': 'Відкриття джерела за закладкою',
    'Bookmark name': 'Назва закладки',
    'Renaming bookmark': 'Перейменування закладки',
    'Bookmark renamed.': 'Закладку перейменовано.',
    'Delete the page bookmark "{label}"?': 'Видалити закладку сторінки «{label}»?',
    'Deleting bookmark': 'Видалення закладки',
    'Bookmark deleted. Source text is unchanged.': 'Закладку видалено. Текст джерела не змінено.',
    'Loading page bookmarks': 'Завантаження закладок сторінок',
    'Use the named reader buttons for navigation and bookmarks.': 'Кнопки читача мають назви для навігації та роботи із закладками.',
    'Tab and Shift+Tab move among named native controls.\nThe full source text is read-only; use your usual screen-reader text navigation.\n':
        'Tab і Shift+Tab переміщують між підписаними системними елементами керування.\n'
        'Повний текст джерела доступний лише для читання; користуйтеся звичною навігацією програми екранного доступу.\n',
    'Escape: close this reader and return to the library.\n\n'
    'Resume and bookmarks save the current source page or text segment, not the NVDA cursor. '
    'Unknown printed pagination remains unknown. Unverified extracted text remains unverified. '
    'Reading and bookmarks do not approve quotations.\n\n'
    'Reading, Export reading positions and bookmarks saves a separate JSON backup. '
    'Complete library backups include validated reader bookmarks, positions and live-reading cursors.':
        'Escape: закрити читач і повернутися до бібліотеки.\n\n'
        'Продовження й закладки зберігають поточну сторінку або фрагмент джерела, а не позицію курсора NVDA. '
        'Невідома друкована нумерація залишається невідомою. Неперевірений витягнутий текст залишається неперевіреним. '
        'Читання й закладки не підтверджують цитат.\n\n'
        'Команда «Читання», «Експорт позицій читання та закладок» зберігає окрему копію JSON. '
        'Повні резервні копії бібліотеки містять перевірені закладки, позиції та курсори голосового читання.',
    'Resuming source reading': 'Продовження читання джерела',
    '{title}; author {author}.\nReading position {ordinal} of {total}. {locator}.\n{status}\n'
    'Resume and bookmarks retain this source page or text segment, not the screen reader cursor.':
        '{title}; автор {author}.\nМісце читання {ordinal} із {total}. {locator}.\n{status}\n'
        'Продовження й закладки зберігають цю сторінку або фрагмент джерела, а не курсор програми екранного доступу.',
    'unknown': 'невідомий',
    'Untitled': 'Без назви',
    'unknown author': 'автор невідомий',
    '{title}; {authors}; edition {edition}; ID {identity}': '{title}; {authors}; видання {edition}; ID {identity}',
    'Segment {index} (unpaginated)': 'Фрагмент {index} (без поділу на сторінки)',
    'p. {printed} (PDF page {index})': 'с. {printed} (сторінка PDF {index})',
    'PDF page {index} (printed page unverified)': 'Сторінка PDF {index} (друкований номер не перевірено)',
    'Source text verified. Reading does not create or change a quotation.':
        'Текст джерела перевірено. Читання не створює й не змінює цитату.',
    'Extracted text is unverified and requires independent review before quotation.':
        'Витягнутий текст не перевірено; перед цитуванням потрібна незалежна перевірка.',
    'The page is open, but its resume position could not be saved: {error}':
        'Сторінку відкрито, але позицію для продовження не вдалося зберегти: {error}',
    'Reading operation cancelled.': 'Операцію читання скасовано.',
    'Choose Previous or Next.': 'Виберіть попереднє або наступне місце.',
    'Choose Back or Forward.': 'Виберіть перехід назад або вперед.',
    'There is no further location in this reading session.': 'У цьому сеансі читання більше немає місць у вибраному напрямку.',
    'The reading position changed. Add the bookmark again.': 'Місце читання змінено. Додайте закладку повторно.',
    'The bookmark changed. Open the bookmark list again.': 'Закладку змінено. Відкрийте список закладок повторно.',
    'Read a book': 'Вибір книжки для читання',
    'Choose a book.': 'Виберіть книжку.',
    ' Showing the first 200 books; use Books and Collections for other books.':
        ' Показано перші 200 книжок; інші книжки доступні в розділі «Книжки й колекції».',
    'This library has no books. Import a source first.': 'У цій бібліотеці немає книжок. Спочатку імпортуйте джерело.',
    'Opening source reader': 'Відкриття читача джерела',
    'Loading books for reading': 'Завантаження книжок для читання',
    'Reader not opened: {error}': 'Читач не відкрито: {error}',
    'Live reading closed. Original source text is unchanged.':
        'Читання вголос закрито. Початковий текст джерела не змінено.',
    'logical segment': 'фрагмент тексту',
    'physical page': 'сторінка джерела',
    'Export reading positions and bookmarks': 'Експорт позицій читання та закладок',
    'Import reading positions and bookmarks': 'Імпорт позицій читання та закладок',
    'Reading state JSON (*.json)|*.json': 'Стан читання JSON (*.json)|*.json',
    'Exporting reading state': 'Експорт стану читання',
    'Reading positions and page bookmarks exported.': 'Позиції читання та закладки сторінок експортовано.',
    'Reading state was not exported: {error}': 'Стан читання не експортовано: {error}',
    'Importing and validating reading state': 'Імпорт і перевірка стану читання',
    'Reading state imported: {count} entries. Existing bookmarks were kept.':
        'Стан читання імпортовано: {count} записів. Наявні закладки збережено.',
    'Reading state was not imported: {error}': 'Стан читання не імпортовано: {error}',
    'Choose an ordinary reading-state JSON file no larger than {maximum} MiB.':
        'Виберіть звичайний файл стану читання JSON розміром не більше {maximum} МіБ.',
    'The reading-state file changed while opening it.': 'Файл стану читання змінився під час відкриття.',
    'Reading-state import cancelled.': 'Імпорт стану читання скасовано.',
    'The imported bookmark belongs to another library.': 'Імпортована закладка належить іншій бібліотеці.',
    'Choose one item from the list.': 'Виберіть один елемент зі списку.',
    'Wait for the current operation or choose Cancel current operation.':
        'Дочекайтеся завершення поточної операції або виберіть «Скасувати поточну операцію».',
    'The library is closing.': 'Бібліотека закривається.',
    'Open a library first.': 'Спочатку відкрийте бібліотеку.',
    'The library or research topic changed. Open the reader again.':
        'Бібліотека або тема дослідження змінилася. Відкрийте читалку повторно.',
    'The selected book changed. Refresh Books and Collections.':
        'Вибрана книжка змінилася. Оновіть «Книжки й колекції».',
}


def reading_text(parent, message, **values):
    return dialog_translator(parent, READING_UK)(message, **values)


def reading_error(parent, error):
    """Translate only known UI/domain messages; never rewrite source content."""
    message = str(error)
    match = re.fullmatch(r'Enter a reading position from 1 to ([0-9]+)\.', message)
    if match:
        return reading_text(parent, 'Enter a reading position from 1 to {total}.', total=match[1])
    match = re.fullmatch(r'Choose an ordinary reading-state JSON file no larger than ([0-9]+) MiB\.', message)
    if match:
        return reading_text(parent, 'Choose an ordinary reading-state JSON file no larger than {maximum} MiB.',
                            maximum=match[1])
    prefix = 'The page is open, but its resume position could not be saved: '
    if message.startswith(prefix):
        return reading_text(parent, prefix + '{error}', error=message[len(prefix):])
    return reading_text(parent, message)


def reading_locator(parent, locator):
    """Present the existing locator without promoting unverified printed labels."""
    if locator.kind == 'logical_segment':
        return reading_text(parent, 'Segment {index} (unpaginated)', index=locator.index)
    if locator.verified:
        return reading_text(parent, 'p. {printed} (PDF page {index})',
                            printed=locator.printed, index=locator.index)
    return reading_text(parent, 'PDF page {index} (printed page unverified)', index=locator.index)
