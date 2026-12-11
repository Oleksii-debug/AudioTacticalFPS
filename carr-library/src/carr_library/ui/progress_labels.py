"""Presentation-only labels using the existing desktop interface language."""
from math import ceil

_UK = {
    'Loading saved evidence': 'Завантаження збережених доказів',
    'Saving research note': 'Збереження дослідницької нотатки',
    'Preparing local research evidence': 'Підготовка доказів для локального дослідження',
    'Generating local research draft': 'Створення локальної дослідницької чернетки',
    'Saving generated research note': 'Збереження згенерованої дослідницької нотатки',
    'Preparing a separate narration copy of the selected source': 'Підготовка окремої копії вибраного джерела для озвучення',
    'Narration import cancelled.': 'Імпорт тексту для озвучення скасовано.',
    "Converting reading documents": "Перетворення документів для читання",
    "Checking completed reading text": "Перевірка готового тексту для читання",
    "Registering the local OpenVoice profile": "Реєстрація локального профілю OpenVoice",
    "Finding installed carrier voices": "Пошук установлених голосів-носіїв",
    "Checking and registering the local OmniVoice GGUF profile": "Перевірка й реєстрація локального профілю OmniVoice GGUF",
    "Discovering installed local voices": "Пошук установлених локальних голосів",
    "Translating reading text to Unicode Braille locally": "Локальне перетворення тексту на шрифт Брайля Unicode",
    "Reviewing Ukrainian word stress": "Перевірка наголосів в українських словах",
    "Preparing local KX-47 voice processing": "Підготовка локальної обробки голосу KX-47",
    "Verifying saved audiobook bytes and provenance": "Перевірка байтів і походження збереженої аудіокнижки",
    "Loading saved audiobook receipts": "Завантаження квитанцій збережених аудіокнижок",
    "Rendering locally. Completed chunks can be reused after cancellation or restart.": "Локальний рендеринг. Завершені фрагменти можна повторно використати після скасування або перезапуску.",
    "Backing up the idle audio project, recovery draft, assets, cache and completed output.": "Резервування неактивного аудіопроєкту, чернетки відновлення, ресурсів, кешу та завершених результатів.",
    "Verifying the snapshot before restoring into a new folder.": "Перевірка резервної копії перед відновленням у нову папку.",
    "Applying the scene marker edit": "Застосування змін мітки сцени",
    "Reading current scene markers": "Читання поточних міток сцен",
    "Preparing selected clip preview": "Підготовка прослуховування вибраного кліпу",
    "Retaining and checking the clip edit": "Збереження й перевірка змін кліпу",
    "Reading chapter clip settings": "Читання параметрів кліпів глави",
    "Verifying and publishing the completed audiobook": "Перевірка й публікація завершеної аудіокнижки",
    "Reading earlier transcription projects": "Читання попередніх проєктів транскрипції",
    "Verifying the saved historical transcript": "Перевірка збереженої історичної транскрипції",
    "Preparing selected historical originals as a new job": "Підготовка вибраних історичних оригіналів як нового завдання",
    "Exporting the accepted historical output": "Експорт прийнятого історичного результату",
    'Review spelling': 'Перевірка правопису',
    "Enumerating configured local voices": "Перелік налаштованих локальних голосів",
    "Reading local language execution evidence": "Читання локальних доказів виконання для мов",
    "Reading RIS bibliography": "Читання бібліографії RIS",
    "Applying reviewed RIS metadata": "Застосування переглянутих метаданих RIS",
    "Comparing saved sources": "Порівняння збережених джерел",
    "Exporting research outline": "Експорт плану дослідження",
    "Exporting source comparison": "Експорт порівняння джерел",
    "Loading book metadata": "Завантаження метаданих книжки",
    'A progress pitch needs an actual percentage between 0 and 100.': 'Для звукової висоти потрібне фактичне значення від 0 до 100 відсотків.',
    'Notification audio requires a shared progress event.': 'Для звукового повідомлення потрібна спільна подія перебігу.',
    'Select English, Ukrainian or Slovak for progress speech.': 'Виберіть англійську, українську або словацьку мову мовленнєвих повідомлень.',
    'Progress speech supports English, Ukrainian and Slovak notices.': 'Мовленнєві повідомлення підтримують англійську, українську та словацьку мови.',
    'The selected local voice and notification language are unavailable.': 'Вибраний локальний голос і мова повідомлень недоступні.',
    'The local audio device could not play a progress notification.': 'Локальний аудіопристрій не зміг відтворити повідомлення про перебіг.',
    'Choose a local progress voice in Progress settings. No substitute was used.': 'Виберіть локальний голос у налаштуваннях повідомлень про перебіг. Інший голос не використовувався.',
    'The selected progress voice or runtime changed. Review and select it again.': 'Вибраний голос повідомлень або рушій змінився. Перевірте й виберіть його повторно.',
    'Progress speech stopped.': 'Мовленнєве повідомлення зупинено.',
    'The local voice exceeded the short-notification audio budget.': 'Локальний голос перевищив обмеження тривалості короткого повідомлення.',
    'Enter a valid notification interval.': 'Введіть коректний інтервал повідомлень.',
    'Enter a valid notification volume.': 'Введіть коректну гучність повідомлень.',
    'Choose Off, Beep, Speech, or Beep and Speech.': 'Виберіть «Вимкнено», «Сигнал», «Мовлення» або «Сигнал і мовлення».',
    'Notification interval must be between 0.5 and 120.': 'Інтервал повідомлень має бути від 0,5 до 120 секунд.',
    'Notification volume must be between 0 and 1.': 'Гучність повідомлень має бути від 0 до 1.',
    'Progress voice identity must be bounded, readable single-line text.': 'Ідентифікатор голосу повідомлень має бути обмеженим за довжиною читабельним однорядковим текстом.',
    'Select one verified local voice and its notification language.': 'Виберіть один перевірений локальний голос і мову повідомлень.',
    'Invalid progress voice selection.': 'Некоректний вибір голосу повідомлень.',
    'Choose an explicit local voice before enabling progress speech.': 'Явно виберіть локальний голос перед увімкненням мовленнєвих повідомлень.',
    'Use validated progress preferences.': 'Використовуйте перевірені налаштування повідомлень.',
    'Choose one item from the list.': 'Виберіть один елемент зі списку.',
    'Voice selection cancelled. Previous selection retained.': 'Вибір голосу скасовано. Попередній вибір збережено.',
    'The progress settings are no longer active.': 'Налаштування перебігу більше не активні.',
    'Local progress voice discovery was cancelled.': 'Пошук локального голосу для повідомлень скасовано.',
    'Local progress voice discovery exceeded its time limit.': 'Перевищено час пошуку локального голосу для повідомлень.',
    'Wait for voice verification to finish or cancel these settings.': 'Дочекайтеся завершення перевірки голосу або скасуйте ці налаштування.',

    'Wait for the current operation or cancel it before changing OCR models.': 'Дочекайтеся завершення поточної операції або скасуйте її, перш ніж змінювати моделі OCR.',
    'Open a library or research topic before building a query.': 'Відкрийте бібліотеку або дослідницьку тему, перш ніж створювати запит.',
    'There are no archived libraries.': 'Немає архівованих бібліотек.',
    'Import cancelled.': 'Імпорт скасовано.',
    'There are no interrupted imports in this library.': 'У цій бібліотеці немає перерваних імпортів.',
    'There are no pending imported pages in this library.': 'У цій бібліотеці немає імпортованих сторінок, що очікують перевірки.',
    'This import has no page awaiting review. Choose Resume interrupted import to continue it.': 'У цьому імпорті немає сторінки, що очікує перевірки. Виберіть «Продовжити перерваний імпорт».',
    'Evidence tags saved. Your research note is unchanged.': 'Мітки джерельних свідчень збережено. Вашу дослідницьку нотатку не змінено.',
    'An operation is running. Cancel it or wait before closing.': 'Операція триває. Скасуйте її або дочекайтеся завершення, перш ніж закривати програму.',
    'An operation is already running. Wait or choose Cancel current operation.': 'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».',
    '{title}: could not start: {error}': '{title}: не вдалося розпочати: {error}',
    '{title}: result returned.': '{title}: отримано результат.',
    '{title}: complete.': '{title}: завершено.',
    '{title}: result returned, but its display failed: {error}': '{title}: результат отримано, але не вдалося його показати: {error}',
    'Checking catalog quality': 'Перевірка якості каталогу',
    'Searching the selected library': 'Пошук у вибраній бібліотеці',
    'Loading original source context': 'Завантаження контексту оригінального джерела',
    'Verifying quotation for copy': 'Перевірка цитати для копіювання',
    'Preparing and verifying original source file': 'Підготовка й перевірка оригінального файла джерела',
    'Saving verified quotation': 'Збереження перевіреної цитати',
    'Checking library folder before opening': 'Перевірка папки бібліотеки перед відкриттям',
    'Choose an existing research-library data folder': 'Виберіть наявну папку даних дослідницької бібліотеки',
    'Choose an existing research-library data folder containing library.sqlite.': 'Виберіть наявну папку даних дослідницької бібліотеки, що містить library.sqlite.',
    'The current library folder changed. Choose the folder again.': 'Поточна папка бібліотеки змінилася. Виберіть папку ще раз.',
    'The selected library folder or catalog changed. Choose the folder again.': 'Вибрана папка бібліотеки або каталог змінилися. Виберіть папку ще раз.',
    'Library validation finished; opening was cancelled. Any completed schema upgrade was retained.': 'Перевірку бібліотеки завершено; відкриття скасовано. Виконані оновлення схеми збережено.',
    'Opening the library folder was cancelled before validation.': 'Відкриття папки бібліотеки скасовано до перевірки.',
    'Opened library folder: {path}': 'Відкрито папку бібліотеки: {path}',
    'Library folder was not opened: {error}': 'Папку бібліотеки не відкрито: {error}',
    'Importing books': 'Імпортування книжок',
    'Saving original text': 'Збереження оригінального тексту',
    'Resuming import': 'Продовження імпорту',
    'Saving page review and resuming import': 'Збереження перевірки сторінки та продовження імпорту',
    'Preparing imported page for review': 'Підготовка імпортованої сторінки до перевірки',
    'Saving evidence tags': 'Збереження міток джерельних свідчень',
    'Exporting verified topic': 'Експортування перевіреної теми',
    'Backing up all libraries': 'Створення резервних копій усіх бібліотек',
    'Backing up all libraries': 'Резервне копіювання всіх бібліотек',
    'Restoring backup': 'Відновлення резервної копії',
    'Checking this installation': 'Перевірка встановленої програми',
    'No operation is running.': 'Немає активної операції.',
    'Cancellation requested. Waiting for the operation to stop or save its result.': 'Запит на скасування надіслано. Очікуємо зупинення операції або збереження її результату.',
    'Progress reporting is unavailable.': 'Повідомлення про перебіг недоступні.',
    'Current operation progress; measured work or total unknown': 'Перебіг поточної операції; виміряний або невідомий обсяг',
    'Current operation status and measured work': 'Стан поточної операції та виміряний обсяг',
    'Read current progress': 'Прочитати поточний перебіг',
    'Read current operation progress': 'Прочитати перебіг поточної операції',
    'Quiet now (this session)': 'Тиша зараз (цей сеанс)',
    'Quiet progress feedback for this session': 'Вимкнути звукові повідомлення на цей сеанс',
    'Progress feedback': 'Повідомлення про перебіг',
    'Optional local progress audio': 'Необов’язкові локальні звукові повідомлення',
    'Progress audio mode': 'Режим звукових повідомлень',
    'Off': 'Вимкнено', 'Beep': 'Сигнал', 'Speech': 'Мовлення', 'Beep and speech': 'Сигнал і мовлення',
    'Notification interval in seconds, 0.5 to 120': 'Інтервал повідомлень у секундах, від 0,5 до 120',
    'Notification volume, 0 to 1': 'Гучність повідомлень, від 0 до 1',
    'Mute all progress audio': 'Вимкнути всі звукові повідомлення',
    'Quiet mode': 'Тихий режим',
    'Allow progress audio while this application is in the background': 'Дозволити звукові повідомлення у фоновому режимі',
    'Suppress progress audio during playback or recording': 'Приглушувати повідомлення під час відтворення або запису',
    'Selected voice: ': 'Вибраний голос: ', 'none': 'немає',
    'Explicitly selected local progress voice and language': 'Явно вибраний локальний голос і мова повідомлень',
    'Choose local progress voice': 'Вибрати локальний голос повідомлень',
    'No voice is selected automatically. Settings apply only to progress feedback.': 'Голос не вибирається автоматично. Налаштування стосуються лише повідомлень про перебіг.',
    'Progress settings status': 'Стан налаштувань повідомлень',
    'Discovering existing local voices; no downloads or provider requests.': 'Пошук наявних локальних голосів; без завантажень і запитів до постачальників.',
    'No compatible local English, Ukrainian or Slovak voice is available.': 'Немає сумісного локального англійського, українського або словацького голосу.',
    'Choose the exact local voice to use for short notices.': 'Виберіть конкретний локальний голос для коротких повідомлень.',
    'Local progress voice': 'Локальний голос повідомлень',
    'Explicit local progress voice': 'Явно вибраний локальний голос повідомлень',
    'Choose the language of progress notices.': 'Виберіть мову повідомлень про перебіг.',
    'Progress notice language': 'Мова повідомлень про перебіг',
    'Checking the selected voice and local runtime identity.': 'Перевірка вибраного голосу та ідентичності локального рушія.',
    'Voice checked. Choose OK to save; Cancel keeps the previous settings.': 'Голос перевірено. Натисніть «Гаразд» для збереження або «Скасувати», щоб залишити попередні налаштування.',
    'The library changed while progress settings were open.': 'Бібліотека змінилася, поки налаштування повідомлень були відкриті.',
    'Stopping; waiting for the service result or saved checkpoint.': 'Зупинення; очікування результату служби або збереженої контрольної точки.',
    'The operation acknowledged cancellation.': 'Операція підтвердила скасування.',
    'The operation saved its paused checkpoint.': 'Операція зберегла контрольну точку призупинення.',
    'The service reported a revised measured work total.': 'Служба повідомила про уточнений виміряний обсяг роботи.',
    'OK': 'Гаразд', 'Cancel': 'Скасувати',
}
_STATES = {'running': 'Робота триває', 'paused': 'Призупинено',
           'complete': 'Завершено', 'failed': 'Помилка', 'cancelled': 'Скасовано'}
_UNITS = {'items': 'од.', 'steps': 'кроків', 'files': 'файлів', 'pages': 'сторінок', 'bytes': 'байтів',
          'frames': 'кадрів', 'segments': 'сегментів', 'chapters': 'глав'}


# These exact internal messages are shared by playback and recording admission.
# Keep the service exception and unknown external diagnostic text untouched.
_MEDIA_HANDOFF_UK = {
    'The Windows microphone stopped to preserve its disk reserve.': 'Запис із мікрофона зупинено, щоб зберегти резерв вільного місця на диску.',
    'Stop the microphone recording and confirm cleanup before starting playback.': 'Зупиніть запис із мікрофона та підтвердьте звільнення ресурсів перед початком відтворення.',
    'Progress audio has not released its device. Playback was not started.': 'Звукові повідомлення про перебіг не звільнили пристрій. Відтворення не розпочато.',
    'The recording quiet reservation must be explicit.': 'Резервування тиші для запису має бути явним.',
    'The progress host has closed.': 'Вікно керування перебігом закрито.',
    'Another recording or playback handoff is active. Stop it before recording.': 'Триває інша операція запису або передавання керування відтворенням. Зупиніть її перед записом.',
    'Content-start waiting must be bounded.': 'Очікування початку відтворення має бути обмеженим за часом.',
}


def media_handoff_caption(language, value):
    """Translate only exact owned admission diagnostics at UI boundaries."""
    return _MEDIA_HANDOFF_UK.get(value, value) if language == 'uk' else value


def caption(language, value):
    return _UK.get(value, media_handoff_caption(language, value)) if language == 'uk' else value


def notification_error(language, error):
    """Translate only the owned notification wrapper and known exact diagnostics."""
    prefix = 'Progress audio unavailable: '
    if language == 'uk' and error.startswith(prefix):
        return 'Звукові повідомлення про перебіг недоступні: ' + caption(language, error[len(prefix):])
    return error


def progress_text(event, language, error=''):
    """Keep raw service diagnostics and measured values; never translate IDs."""
    if event is None:
        text = caption(language, 'No operation is running.')
    elif language != 'uk':
        text = event.text
    else:
        parts = [caption(language, event.title), _STATES.get(event.state, event.state)]
        parts.append('Загальний обсяг невідомий' if event.percent is None else f'{event.percent}%')
        unit = _UNITS.get(event.unit, event.unit)
        if event.total is not None:
            parts.append(f'{event.completed} з {event.total} {unit}')
        elif event.completed:
            parts.append(f'Виконано: {event.completed} {unit}')
        if event.phase:
            parts.append(caption(language, event.phase))
        if event.message and event.message != event.phase:
            parts.append(caption(language, event.message))
        if event.total_changed_reason:
            parts.append('Обсяг змінено: ' + caption(language, event.total_changed_reason))
        if event.eta_seconds is not None:
            parts.append(f'Орієнтовно залишилося {ceil(event.eta_seconds)} с за виміряним обсягом')
        text = '; '.join(parts) + '.'
    return text + (' ' + notification_error(language, error) if error else '')


def elapsed_text(language, seconds):
    return f' Минуло секунд: {seconds}.' if language == 'uk' else f' Elapsed {seconds} seconds.'
