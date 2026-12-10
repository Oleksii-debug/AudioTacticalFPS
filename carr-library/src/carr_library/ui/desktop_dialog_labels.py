"""Captured desktop presentation; source text, paths and format identities stay literal."""
from .studio_dialog_language import dialog_translator


_UK = {
    'Open a library first.': 'Спочатку відкрийте бібліотеку.',
    'Choose a research topic first.': 'Спочатку виберіть дослідницьку тему.',
    'Import locally owned books': 'Імпортувати локальні книжки',
    'Supported documents ({patterns})': 'Підтримувані документи ({patterns})',
    'Import not started: {error}': 'Імпорт не розпочато: {error}',
    'Import cancelled.': 'Імпорт скасовано.',
    '{completed} of {total} books imported. ': 'Імпортовано книжок: {completed} із {total}. ',
    ' Choose Library, Review pending imported page to check quarantined OCR text.':
        ' Для перевірки ізольованого тексту OCR виберіть «Бібліотека», «Перевірити імпортовану сторінку».',
    'Import details': 'Подробиці імпорту',
    'Add original text': 'Додати оригінальний текст',
    'Source title': 'Назва джерела',
    'Original source text': 'Оригінальний текст джерела',
    'Enter the original text exactly. Notes belong in Evidence and Notes.':
        'Введіть оригінальний текст без змін. Нотатки додавайте в розділі «Цитати й нотатки».',
    'Export topic': 'Експортувати тему',
    'Markdown (*.md)|*.md|Plain text (*.txt)|*.txt|RIS (*.ris)|*.ris|BibTeX (*.bib)|*.bib|CSV (*.csv)|*.csv|Word document (*.docx)|*.docx|HTML document (*.html)|*.html':
        'Markdown (*.md)|*.md|Звичайний текст (*.txt)|*.txt|RIS (*.ris)|*.ris|BibTeX (*.bib)|*.bib|CSV (*.csv)|*.csv|Документ Word (*.docx)|*.docx|Документ HTML (*.html)|*.html',
    'Choose an export format.': 'Виберіть формат експорту.',
    'The selected format needs a {extension} filename. Export again with the matching filename or file type.':
        'Для вибраного формату потрібне розширення {extension}. Повторіть експорт із відповідним ім’ям або типом файла.',
    'The selected library or topic changed. Export again from the intended topic.':
        'Вибрана бібліотека або тема змінилася. Повторіть експорт із потрібної теми.',
    'Export cancelled; the destination was not changed.': 'Експорт скасовано; файл призначення не змінено.',
    'Choose an export destination outside the private library folder.':
        'Виберіть місце експорту поза приватною папкою бібліотеки.',
    'Bibliography exported. Quotations and research notes are not included.':
        'Бібліографію експортовано. Цитати й дослідницькі нотатки не включено.',
    'Research document exported with navigable headings, source citations, and quotations kept separate from research notes.':
        'Дослідницький документ експортовано із заголовками для навігації, посиланнями на джерела та цитатами окремо від дослідницьких нотаток.',
    'Topic exported with quotations and research notes kept separate.':
        'Тему експортовано з цитатами окремо від дослідницьких нотаток.',
    'Export not completed: {error}': 'Експорт не завершено: {error}',
    'Installation check': 'Перевірка встановлення',
    'Build ID: {build}': 'Номер збірки: {build}',
    'unavailable': 'недоступний',
    'All checks passed.': 'Усі перевірки пройдено.',
    'original import': 'імпорт оригіналу',
    'scoped search': 'пошук у вибраній області',
    'exact quotation': 'точна цитата',
    'workspace isolation': 'ізоляція бібліотек',
    'saved research': 'збережене дослідження',
    'reopen persistence': 'збереження даних після повторного відкриття',
    'academic reading list': 'академічний список читання',
    'bibliography export': 'експорт бібліографії',
    'backup and restore': 'резервне копіювання й відновлення',
    'pending': 'очікує', 'queued': 'у черзі', 'running': 'виконується',
    'complete': 'завершено', 'superseded': 'замінено', 'failed': 'помилка',
    'quarantined': 'потребує незалежної перевірки сторінки',
    'cancelled': 'скасовано', 'interrupted': 'перервано', 'paused': 'призупинено',
    'excluded': 'виключено', 'processing': 'обробляється',
    'File: {file}': 'Файл: {file}', 'Status: {state}': 'Стан: {state}',
    'Details: {details}': 'Подробиці: {details}', 'Result: {result}': 'Результат: {result}',
    'Matches: {match}': 'Збігається з: {match}', 'Size: {size} bytes': 'Розмір: {size} байтів',
    'Ready to import': 'Готовий до імпорту', 'Importing': 'Імпортується', 'Imported': 'Імпортовано',
    'Exact file duplicate; not imported': 'Точний дублікат файла; не імпортовано',
    'Not accepted': 'Не прийнято', 'Import failed': 'Помилка імпорту',
    'Independent page review required': 'Потрібна незалежна перевірка сторінки',
    'Excluded from this batch': 'Виключено з цього пакета', 'Extraction notes:': 'Примітки щодо видобування:',
    'Locations are logical segments, not verified printed pages.':
        'Позиції позначають логічні сегменти, а не перевірені друковані сторінки.',
    'The document visual layout has not been verified.': 'Візуальне оформлення документа не перевірено.',
    'HTML scripts and active or nontext content were omitted.':
        'Сценарії HTML та активний або нетекстовий вміст пропущено.',
    'Hidden HTML content was omitted.': 'Прихований вміст HTML пропущено.',
    'HTML styles were not applied; text hidden only by a stylesheet may appear.':
        'Стилі HTML не застосовано; текст, прихований лише таблицею стилів, може відображатися.',
    'Images and media were not transcribed.': 'Зображення та медіа не транскрибовано.',
    'Email header metadata has not been authenticated.': 'Справжність метаданих заголовка листа не перевірено.',
    'Email attachments were omitted and were not opened.': 'Вкладення листа пропущено й не відкрито.',
    'Attached email messages were omitted.': 'Вкладені листи пропущено.',
    'Related email resources were omitted.': 'Пов’язані ресурси листа пропущено.',
    'Cells containing formulas were omitted.': 'Клітинки з формулами пропущено.',
    'Spreadsheet formulas were not calculated.': 'Формули електронної таблиці не обчислено.',
    'Stored cell values are shown without spreadsheet display formatting.':
        'Збережені значення клітинок показано без форматування електронної таблиці.',
    'Hidden sheets were omitted.': 'Приховані аркуші пропущено.',
    'Hidden rows were omitted.': 'Приховані рядки пропущено.',
    'Hidden columns were omitted.': 'Приховані стовпці пропущено.',
    'Hidden slides were omitted.': 'Приховані слайди пропущено.',
    'External resources were not loaded.': 'Зовнішні ресурси не завантажено.',
    'Speaker notes and master slides were omitted.': 'Нотатки доповідача та зразки слайдів пропущено.',
    'Slide text follows stored shape order, which can differ from visual order.':
        'Текст слайда йде в порядку збережених об’єктів, який може відрізнятися від візуального.',
    'Inline notes and images were omitted.': 'Вбудовані примітки та зображення пропущено.',
    'Markdown notation is preserved as literal source text.':
        'Розмітку Markdown збережено як буквальний текст джерела.',
    'Long text was split into readable segments without changing characters.':
        'Довгий текст поділено на сегменти для читання без зміни символів.',
    'Close Import Center and choose Library, Review pending imported page. After independent comparison, return here and refresh the batch.':
        'Закрийте Центр імпорту й виберіть «Бібліотека», «Перевірити імпортовану сторінку». Після незалежного звірення поверніться сюди й оновіть пакет.',
}


def desktop_dialog_translator(parent):
    return dialog_translator(parent, _UK)


def document_wildcard(original, tr):
    """Change only the visible label of the existing single supported-format filter."""
    _, patterns = original.split('|', 1)
    return tr('Supported documents ({patterns})', patterns=patterns) + '|' + patterns


def import_result_summary(rows, tr):
    completed = sum(row['state'] == 'complete' for row in rows)
    return (tr('{completed} of {total} books imported. ', completed=completed, total=len(rows)) +
        ' '.join(f'{row["file"]}: {tr(row["state"].replace("_", " "))}. ' +
                 (row.get('message') or row.get('error') or '')
                 for row in rows if row['state'] != 'complete') +
        (tr(' Choose Library, Review pending imported page to check quarantined OCR text.')
         if any(row['state'] == 'quarantined' for row in rows) else ''))
