"""Labels for the existing local audio tag and cover workflow."""

UK = {
    'Title': 'Назва', 'Artist or narrator': 'Виконавець або оповідач',
    'Album or book': 'Альбом або книжка', 'Album artist or author': 'Виконавець альбому або автор',
    'Composer': 'Композитор', 'Genre': 'Жанр', 'Date': 'Дата',
    'Track number / total': 'Номер доріжки / загальна кількість',
    'Disc number / total': 'Номер диска / загальна кількість',
    'Comment': 'Коментар', 'Copyright notice': 'Відомості про авторські права',
    'Review audio metadata and cover': 'Теги й обкладинка аудіофайла',
    'Review metadata and cover': 'Переглянути теги й обкладинку',
    'Audio metadata review workspace': 'Перегляд тегів і обкладинки аудіофайла',
    'Audio metadata scrollable fields': 'Поля тегів аудіофайла',
    'Original audio stays unchanged. MP3, FLAC and M4A/M4B only. Choose only the fields you intend to change; a selected blank field removes that tag. Export creates a new folder containing the audio and its verification receipt.':
        'Оригінальний аудіофайл залишається незмінним. Підтримуються MP3, FLAC і M4A/M4B. Позначте поля, які хочете змінити; позначене порожнє поле видаляє тег. Експорт створює нову папку з аудіофайлом і звітом перевірки.',
    'Original audio file': 'Оригінальний аудіофайл',
    'Choose original audio...': 'Вибрати оригінальний аудіофайл...',
    'Existing export parent folder': 'Наявна папка для експорту',
    'Choose export parent...': 'Вибрати папку для експорту...',
    'New export folder name': 'Назва нової папки з результатом',
    'Reviewed audio': 'Аудіофайл зі зміненими тегами',
    'Change {field}': 'Змінити: {field}', 'Metadata {field}': 'Тег: {field}',
    'Cover action': 'Дія з обкладинкою', 'Metadata cover action': 'Дія з обкладинкою аудіофайла',
    'Keep the original cover': 'Залишити початкову обкладинку',
    'Replace with one local PNG or JPEG': 'Замінити локальним файлом PNG або JPEG',
    'Remove the original cover': 'Видалити обкладинку з копії',
    'Replacement cover file': 'Файл нової обкладинки',
    'Choose replacement cover...': 'Вибрати нову обкладинку...',
    'Metadata work allowance, MiB': 'Ліміт робочого простору, МіБ',
    'Metadata timeout, seconds': 'Ліміт часу, секунд',
    'Read-only metadata review and export receipt': 'Перегляд змін і результат експорту',
    'I reviewed these changes and have permission to export this audio and cover.':
        'Я перевірив ці зміни й маю право експортувати аудіофайл та обкладинку.',
    'Metadata changes reviewed': 'Зміни тегів перевірено',
    'Export reviewed metadata': 'Експортувати перевірені зміни',
    'Cancel current metadata work': 'Скасувати поточну операцію з тегами',
    'Close metadata': 'Закрити редактор тегів', 'Metadata status': 'Стан операції з тегами',
    'Choose an existing export parent folder': 'Виберіть наявну папку для експорту',
    'Choose original audio': 'Виберіть оригінальний аудіофайл',
    'Choose replacement cover': 'Виберіть нову обкладинку',
    'The metadata file picker did not confirm closure.':
        'Закриття діалогу вибору файла для тегів не підтверджено.',
    'Metadata file picker cleanup also failed: {error}':
        'Також не вдалося закрити діалог вибору файла для тегів: {error}',
    'Review cancelled; no export was authorized.': 'Перегляд скасовано. Експорт не запускався.',
    'Inputs changed while the worker was reviewing them. Review again.':
        'Параметри змінилися під час перевірки. Перегляньте зміни повторно.',
    'Review complete. Read the changes, acknowledge them, then choose Export.':
        'Перевірку завершено. Прочитайте зміни, підтвердьте їх і виберіть експорт.',
    'Reviewing local audio metadata and cover': 'Перевірка тегів та обкладинки локального аудіофайла',
    'Review and acknowledge these exact metadata choices before exporting.':
        'Перед експортом перегляньте й підтвердьте поточні зміни тегів.',
    'Exporting the reviewed audio metadata and cover': 'Експорт перевірених тегів та обкладинки',
    'Verified audio and receipt saved in {folder}.': 'Перевірений аудіофайл і звіт збережено в папці {folder}.',
    'Choose an original and new export folder, then review explicit tag and cover changes.':
        'Виберіть оригінальний файл і нову папку, потім перегляньте зміни тегів та обкладинки.',
    'Metadata review could not open: {details}': 'Не вдалося відкрити редактор тегів: {details}',
    'Choose keep, replace or remove for the cover.': 'Виберіть збереження, заміну або видалення обкладинки.',
    'Choose the original audio and an existing export parent folder.':
        'Виберіть оригінальний аудіофайл і наявну папку для експорту.',
    'Enter an integer work allowance and a finite timeout.':
        'Введіть цілий ліміт робочого простору й скінченний ліміт часу.',
    'Original: {path}': 'Оригінал: {path}', 'New folder: {path}': 'Нова папка: {path}',
    'Audio: {codec}, {rate} Hz, {channels} channel(s). Encoded audio is copied without re-encoding.':
        'Аудіо: {codec}, {rate} Гц, каналів: {channels}. Закодовані звукові дані копіюються без повторного кодування.',
    'Cover: {action}': 'Обкладинка: {action}', 'keep': 'залишити', 'replace': 'замінити', 'remove': 'видалити з копії',
    'No cover in the resulting copy.': 'Копія буде без обкладинки.',
    'Cover image: {width} by {height} pixels, {codec}.': 'Обкладинка: {width} на {height} пікселів, {codec}.',
    'Tag changes:': 'Зміни тегів:', 'No tag changes.': 'Теги не змінюються.',
    '(absent)': '(немає)', 'Measured chapters retained: {count}': 'Збережено розділів з часовими межами: {count}',
    'Use only audio and cover art you have permission to export.':
        'Використовуйте аудіофайл і обкладинку, які маєте право експортувати.',
    'Exported audio: {path}': 'Експортований аудіофайл: {path}',
    'Verification report: {path}': 'Звіт перевірки: {path}',
    'Original audio and cover are unchanged.': 'Оригінальний аудіофайл та обкладинка не змінені.',
}
