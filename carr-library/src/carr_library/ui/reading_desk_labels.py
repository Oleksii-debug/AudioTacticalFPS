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
    # Reading-copy editor and explicit speech preparation: presentation only.
    "Prepare reading copy for speech":
        "Підготовка копії для мовлення",
    "Prepare only this separate reading copy. Verbatim preserves exact text. Choose Ukrainian or English explicitly for finite speech rules; unknown or ambiguous forms stay literal. Read the proposed text before Apply. Foreign names use the existing reviewed pronunciation dictionary. No voice or recording is started.":
        "Підготовка змінює лише цю окрему копію для читання. Дослівний режим зберігає точний текст. Для правил мовлення явно виберіть українську або англійську; невідомі й неоднозначні форми залишаються дослівними. Прочитайте запропонований текст перед застосуванням. Для іншомовних імен використовуйте наявний перевірений словник вимови. Голос і запис не запускаються.",
    "Preparation &mode":
        "Режим підготовки (&M)",
    "Verbatim — exact source":
        "Дослівно — точний текст",
    "Explicit speech rules":
        "Явні правила мовлення",
    "Speech &language":
        "Мова мовлення (&L)",
    "Choose a locale":
        "Виберіть мовний варіант",
    "Ukrainian — uk-UA":
        "Українська — uk-UA",
    "English — en-US":
        "Англійська — en-US",
    "Text &scope":
        "Обсяг тексту (&S)",
    "Whole reading copy":
        "Уся копія для читання",
    "Current selected passage":
        "Поточний виділений уривок",
    "Read numbers as":
        "Читати числа як",
    "Cardinal words":
        "Кількісні числівники",
    "Individual digits":
        "Окремі цифри",
    "Decimal marker":
        "Десятковий роздільник",
    "Selected locale":
        "За вибраною мовою",
    "Explicit dot":
        "Явно задана крапка",
    "Explicit comma":
        "Явно задана кома",
    "Exact date format":
        "Точний формат дати",
    "Locale: DD.MM.YYYY / MM/DD/YYYY":
        "За мовою: DD.MM.YYYY / MM/DD/YYYY",
    "Expand numbers":
        "Розгортати числа словами",
    "Expand dates":
        "Розгортати дати словами",
    "Expand listed units":
        "Розгортати відомі одиниці вимірювання",
    "Expand listed abbreviations":
        "Розгортати відомі скорочення",
    "Read numeric arithmetic operators":
        "Читати арифметичні знаки між числами",
    "Read listed symbols":
        "Читати відомі символи",
    "Markdown headings":
        "Заголовки Markdown",
    "Simple pipe tables":
        "Прості таблиці з роздільниками |",
    "Markdown footnotes":
        "Виноски Markdown",
    "Fenced code blocks":
        "Блоки коду з явними межами",
    "Keep exact source":
        "Зберегти точний текст",
    "Read with explicit labels":
        "Читати з явними позначками",
    "Skip recognized structure":
        "Пропустити розпізнану структуру",
    "Exact selected source":
        "Точний виділений текст джерела",
    "Proposed reading text":
        "Запропонований текст для читання",
    "Speech preparation status":
        "Стан підготовки мовлення",
    "&Preview":
        "Попередній перегляд (&P)",
    "Suggest Ukrainian stress...":
        "Запропонувати українські наголоси...",
    "&Apply reviewed text":
        "Застосувати перевірений текст (&A)",
    "&Undo last preparation":
        "Скасувати останню підготовку (&U)",
    "Cancel preview":
        "Скасувати попередній перегляд",
    "Close":
        "Закрити",
    "Choose the existing local KX-47 installation":
        "Виберіть наявну локальну інсталяцію KX-47",
    "Preview is limited to 200,000 characters and 5,000 edits. Choose a smaller selected passage for a large copy. Every Apply is undoable.":
        "Попередній перегляд обмежено 200 000 символів і 5 000 змін. Для великої копії виділіть менший уривок. Кожне застосування можна скасувати.",
    "Preparing an explicit text proposal. Nothing is applied yet.":
        "Підготовка явної текстової пропозиції. Зміни ще не застосовано.",
    "{count} source-bound changes. Apply changes only the reading copy; the original remains exact. ":
        "Змін із прив’язкою до джерела: {count}. Застосування змінює лише копію для читання; оригінал залишається точним. ",
    "The proposed passage is unchanged. ":
        "Запропонований уривок не змінено. ",
    "The proposed passage is unchanged.":
        "Запропонований уривок не змінено.",
    "Reviewed speech text applied to this reading copy. Undo remains available. ":
        "Перевірений текст для мовлення застосовано до цієї копії. Зміну можна скасувати. ",
    "Earlier reading text restored. ":
        "Попередній текст для читання відновлено. ",
    "Cancelling preview; waiting for the existing worker to settle.":
        "Скасування попереднього перегляду; очікуємо завершення поточного завдання.",
    "Waiting for the current text preview to finish cancellation.":
        "Очікуємо завершення скасування поточного перегляду тексту.",
    "Prepare reading speech":
        "Підготовка тексту для мовлення",
    "Choose the explicit preparation mode, language, scope and formats.":
        "Явно виберіть режим підготовки, мову, обсяг і формати.",
    "Choose Ukrainian or English explicitly; no fallback language is selected.":
        "Явно виберіть українську або англійську; запасну мову не вибрано.",
    "Choose keep, read or skip for each supported structure.":
        "Для кожної підтримуваної структури виберіть збереження, читання або пропуск.",
    "Speech preview cancelled. The reading copy is unchanged.":
        "Попередній перегляд мовлення скасовано. Копію для читання не змінено.",
    "Finish or cancel the current reader operation first.":
        "Спочатку завершіть або скасуйте поточну операцію читача.",
    "The reading copy, selection or choices changed. Preview again.":
        "Копія для читання, виділення або вибрані параметри змінилися. Повторіть попередній перегляд.",
    "Capture the exact current reading copy and selection.":
        "Виберіть точну поточну копію для читання та виділення.",
    "Choose a nonempty current reading-copy passage.":
        "Виберіть непорожній уривок поточної копії для читання.",
    "The reading copy, revision or selection changed. Preview speech preparation again.":
        "Копія для читання, версія або виділення змінилися. Повторіть перегляд підготовки мовлення.",
    "Preview the speech preparation before applying it.":
        "Перед застосуванням перегляньте підготовку мовлення.",
    "The selected passage no longer matches this speech preview.":
        "Виділений уривок більше не відповідає цьому перегляду мовлення.",
    "Open speech preparation from the current library reading window.":
        "Відкрийте підготовку мовлення з вікна читання поточної бібліотеки.",
    "The reading copy belongs to a different selected library.":
        "Копія для читання належить іншій вибраній бібліотеці.",
    "The selected library changed during speech preparation.":
        "Під час підготовки мовлення вибрана бібліотека змінилася.",
    "Unambiguous dictionary stress suggestions. Review before applying.":
        "Однозначні словникові пропозиції наголосів. Перевірте перед застосуванням.",
    "A date-like token was kept because it is invalid or does not match the selected exact date format.":
        "Фрагмент, схожий на дату, збережено: він некоректний або не відповідає вибраному точному формату дати.",
    "An ambiguous, leading-zero or out-of-range quantity was kept literally.":
        "Неоднозначну величину, величину з початковим нулем або поза допустимим діапазоном збережено дослівно.",
    "An ambiguous numeric expression was kept literally.":
        "Неоднозначний числовий вираз збережено дослівно.",
    "An expression with more than 16 operators was kept literally.":
        "Вираз із понад 16 операторами збережено дослівно.",
    "An ambiguous, leading-zero or out-of-range number was kept literally.":
        "Неоднозначне число, число з початковим нулем або поза допустимим діапазоном збережено дослівно.",
    "Choose verbatim or an explicit supported speech locale and format.":
        "Виберіть дослівний режим або явно задайте підтримувану мову й формат мовлення.",
    "Verbatim mode keeps all source text and structure exactly.":
        "Дослівний режим точно зберігає весь текст і структуру джерела.",
    "Use the explicit speech rules mode for expansions and structure changes.":
        "Для розгортання тексту та змін структури використовуйте режим явних правил мовлення.",
    "Choose a bounded Unicode reading passage without NUL or unpaired surrogates.":
        "Виберіть уривок Unicode у межах обмеження, без NUL і непарних сурогатних символів.",
    "The speech proposal no longer matches the selected rules. Preview it again.":
        "Пропозиція мовлення більше не відповідає вибраним правилам. Повторіть попередній перегляд.",
    "Preview the current speech preparation before applying it.":
        "Перед застосуванням перегляньте поточну підготовку мовлення.",
    "The speech proposal exceeds its review limits.":
        "Пропозиція мовлення перевищує обмеження попереднього перегляду.",
    "The reviewed speech spans no longer match their source.":
        "Перевірені фрагменти мовлення більше не відповідають джерелу.",
    "The reviewed speech edit was not enabled in the selected profile.":
        "Перевірену зміну мовлення не було ввімкнено у вибраному профілі.",
    "The reviewed speech exceeds its output allowance.":
        "Перевірений текст мовлення перевищує допустимий обсяг результату.",
    "Review Ukrainian stress over the complete source passage.":
        "Перевірте українські наголоси в усьому вихідному уривку.",
    "The speech proposal is not bound to these exact source and output bytes.":
        "Пропозиція мовлення не відповідає точним байтам цього джерела й результату.",
    "Speech preparation cancelled; no reading text was applied.":
        "Підготовку мовлення скасовано; текст для читання не застосовано.",
    "Choose the existing local KX-47 dictionary for stress suggestions.":
        "Для пропозицій наголосів виберіть наявний локальний словник KX-47.",
    "Speech preparation reached its deadline. Select a smaller passage.":
        "Час підготовки мовлення вичерпано. Виберіть менший уривок.",
    "Speech preparation exceeds 5,000 edits. Select a smaller passage.":
        "Підготовка мовлення перевищує 5 000 змін. Виберіть менший уривок.",
    "The prepared speech edits overlap.":
        "Підготовлені зміни мовлення перекривають одна одну.",
    "The prepared speech exceeds its output allowance.":
        "Підготовлений текст мовлення перевищує допустимий обсяг результату.",
    "The speech token allowance is exhausted. Select a smaller passage.":
        "Вичерпано допустиму кількість одиниць тексту. Виберіть менший уривок.",
    "Escaped pipes or inline code in a table need manual reading-copy review.":
        "Екрановані роздільники | або вбудований код у таблиці потребують ручної перевірки копії для читання.",
    "An unclosed code fence must be reviewed manually before reading or skipping it.":
        "Перед читанням або пропуском перевірте вручну блок коду без закривальної межі.",
    "Only simple consistent pipe tables of at most 32 columns and 2,000 rows can be prepared.":
        "Можна підготувати лише прості узгоджені таблиці з роздільниками |, до 32 стовпців і 2 000 рядків.",
    "Reading copy — {title}":
        "Копія для читання — {title}",
    "Original source and reading-copy status":
        "Джерело та стан копії для читання",
    "Original text (read only)":
        "Оригінальний текст (лише читання)",
    "&Editable reading copy (not quotation evidence)":
        "Редагована копія для читання (не підтвердження цитати) (&E)",
    "Reading-copy save and operation status":
        "Стан збереження й операцій копії для читання",
    "Edit the reading copy. Ctrl+S saves; Ctrl+Shift+S creates a new copy.":
        "Редагуйте копію для читання. Ctrl+S зберігає; Ctrl+Shift+S створює нову копію.",
    "&Save project (Ctrl+S)":
        "Зберегти проєкт (Ctrl+S) (&S)",
    "Save &as (Ctrl+Shift+S)":
        "Зберегти як (Ctrl+Shift+S) (&A)",
    "&Undo revision (Ctrl+Z)":
        "Скасувати зміну (Ctrl+Z) (&U)",
    "&Redo revision (Ctrl+Y)":
        "Повторити зміну (Ctrl+Y) (&R)",
    "Normalize s&pacing":
        "Упорядкувати пробіли (&P)",
    "&Add pronunciation":
        "Додати вимову (&A)",
    "Pronunciation &dictionary":
        "Словник вимови (&D)",
    "Preview pro&nunciation":
        "Переглянути вимову (&N)",
    "&Find and replace":
        "Знайти й замінити (&F)",
    "Compare &original":
        "Порівняти з оригіналом (&O)",
    "&Export UTF-8 text":
        "Експортувати текст UTF-8 (&E)",
    "Save and open Audio S&tudio":
        "Зберегти й відкрити Аудіостудію (&T)",
    "Save all open drafts":
        "Зберегти всі відкриті чернетки",
    "Import dictionary...":
        "Імпортувати словник...",
    "Export dictionary...":
        "Експортувати словник...",
    "Read current copy aloud...":
        "Читати поточну копію вголос...",
    "Review spelling...":
        "Перевірити правопис...",
    "Reader appearance...":
        "Вигляд читача...",
    "Paced reading...":
        "Читання в заданому темпі...",
    "Prepare speech text...":
        "Підготувати текст для мовлення...",
    "Find in current copy (Ctrl+F)":
        "Знайти в поточній копії (Ctrl+F)",
    "Find next (F3)":
        "Знайти далі (F3)",
    "C&lose":
        "Закрити (&L)",
    "Save reading project as":
        "Зберегти проєкт читання як",
    "Name of the new reading project":
        "Назва нового проєкту читання",
    "The reading editor is closed.":
        "Редактор читання закрито.",
    "Cancel or finish the pronunciation preview before saving.":
        "Перед збереженням скасуйте або завершіть попередній перегляд вимови.",
    "Save All is already waiting for a durable save result.":
        "Команда збереження всіх чернеток уже очікує завершення збереження.",
    "Reading project saved. Audio Studio uses a separate literal narration project; its edits do not replace this reading copy or the original source.":
        "Проєкт читання збережено. Аудіостудія використовує окремий проєкт дослівного озвучення; його зміни не замінюють цю копію для читання або оригінальне джерело.",
    "Audio Studio was not opened or could not finish: {error}":
        "Аудіостудію не відкрито або роботу не завершено: {error}",
    "Live reading closed. Your editor and original source are unchanged.":
        "Читання вголос закрито. Редактор і оригінальне джерело не змінено.",
    "\nThe source will remain unchanged.":
        "\nДжерело залишиться незмінним.",
    "Read the proposed text":
        "Прочитати запропонований текст",
    "Apply the proposed change":
        "Застосувати запропоновану зміну",
    "Cancel":
        "Скасувати",
    "{title} — preview":
        "{title} — попередній перегляд",
    "Apply this reading-only change?":
        "Застосувати цю зміну лише до копії для читання?",
    "Apply":
        "Застосувати",
    " Applied to reading copy. Ctrl+S saves the project.":
        " Застосовано до копії для читання. Ctrl+S зберігає проєкт.",
    "Normalize spacing":
        "Упорядкування пробілів",
    "Normalize line endings, repeated spaces and extra blank lines. Punctuation, accents and words are not guessed.":
        "Упорядкування завершень рядків, повторних пробілів і зайвих порожніх рядків. Розділові знаки, наголоси та слова не вгадуються.",
    "The reading copy changed during preview. Run the preview again.":
        "Під час перегляду копія для читання змінилася. Повторіть попередній перегляд.",
    "Apply pronunciation dictionary":
        "Застосування словника вимови",
    "{count} replacements for the selected context; one non-cascading pass. Original sources and unselected language/voice rules remain unchanged.":
        "Замін у вибраному контексті: {count}; один прохід без каскадних замін. Оригінальні джерела й невибрані правила мови та голосу не змінено.",
    "Cancelling pronunciation preview; waiting for its isolated worker.":
        "Скасування перегляду вимови; очікуємо завершення його окремого завдання.",
    "Pronunciation context":
        "Контекст вимови",
    "Exact language identifier (empty uses only unscoped rules)":
        "Точний ідентифікатор мови (порожнє поле — лише правила без мовного обмеження)",
    "Exact installed voice ID (empty uses only rules without a voice scope)":
        "Точний ID установленого голосу (порожнє поле — лише правила без обмеження голосу)",
    "Preparing pronunciation preview. Cancel preview or Close stops it without applying partial edits.":
        "Підготовка перегляду вимови. Команди скасування перегляду або закриття зупиняють його без застосування часткових змін.",
    "Pronunciation dictionary":
        "Словник вимови",
    "Versioned JSON dictionary; explicit language_scope, voice_id, regex and ignore_case. Old language labels remain descriptive unless language_scope is true.":
        "Словник JSON із версією; явні параметри language_scope, voice_id, regex та ignore_case. Старі мовні позначки залишаються описовими, якщо language_scope не має значення true.",
    "Pronunciation dictionary updated. Use Preview pronunciation to apply it.":
        "Словник вимови оновлено. Для застосування виберіть перегляд вимови.",
    "Pronunciation match mode":
        "Режим пошуку для вимови",
    "Choose how the written phrase is matched.":
        "Виберіть спосіб пошуку написаної фрази.",
    "Literal, case sensitive":
        "Дослівно, з урахуванням регістру",
    "Literal, ignore case":
        "Дослівно, без урахування регістру",
    "Regular expression, case sensitive":
        "Регулярний вираз, з урахуванням регістру",
    "Regular expression, ignore case":
        "Регулярний вираз, без урахування регістру",
    "Choose a pronunciation match mode.":
        "Виберіть режим пошуку для вимови.",
    "Add pronunciation replacement":
        "Додавання заміни для вимови",
    "Written phrase or regular-expression pattern":
        "Написана фраза або шаблон регулярного виразу",
    "Replacement (regex mode supports captured groups; empty removes a match)":
        "Заміна (регулярні вирази підтримують захоплені групи; порожнє поле вилучає збіг)",
    "Only this exact language identifier (empty means any)":
        "Лише цей точний ідентифікатор мови (порожнє поле — будь-яка мова)",
    "Only this exact voice ID (empty means any)":
        "Лише цей точний ID голосу (порожнє поле — будь-який голос)",
    "Pronunciation replacement added. Preview before applying.":
        "Заміну для вимови додано. Перегляньте перед застосуванням.",
    "Import pronunciation dictionary":
        "Імпорт словника вимови",
    "Export pronunciation dictionary":
        "Експорт словника вимови",
    "JSON dictionaries (*.json)|*.json":
        "Словники JSON (*.json)|*.json",
    "Original and reading-copy comparison":
        "Порівняння оригіналу й копії для читання",
    "Find in the current reading copy":
        "Пошук у поточній копії для читання",
    "Text to find":
        "Текст для пошуку",
    "Enter up to 256 characters on one line to find in the current copy.":
        "Для пошуку в поточній копії введіть до 256 символів в одному рядку.",
    "No match in the current reading copy.":
        "У поточній копії для читання збігів немає.",
    "Match selected after wrapping to the beginning.":
        "Збіг виділено після переходу до початку.",
    "Match selected.":
        "Збіг виділено.",
    "Find and replace literal text":
        "Пошук і заміна точного тексту",
    "Find exact text (case sensitive)":
        "Знайти точний текст (з урахуванням регістру)",
    "Replace with":
        "Замінити на",
    "Replace literal text":
        "Заміна точного тексту",
    "{count} literal replacements.":
        "Точних замін: {count}.",
    "Export UTF-8 reading text":
        "Експорт тексту для читання у UTF-8",
    "Text files (*.txt)|*.txt":
        "Текстові файли (*.txt)|*.txt",
    "The visible reading copy changed. Preview speech preparation again.":
        "Видима копія для читання змінилася. Повторіть перегляд підготовки мовлення.",
    "The change remains in this open reading copy; recovery saving failed: {error}":
        "Зміна залишається в цій відкритій копії для читання; не вдалося зберегти відновлювальну чернетку: {error}",
    "The proposed reading text is unchanged.":
        "Запропонований текст для читання не змінено.",
    "The visible reading copy changed. Reopen paced reading.":
        "Видима копія для читання змінилася. Відкрийте читання в заданому темпі повторно.",
    "The source text changed. Reopen paced reading.":
        "Текст джерела змінився. Відкрийте читання в заданому темпі повторно.",
    "The source text changed. The current selection was kept.":
        "Текст джерела змінився. Поточне виділення збережено.",
    "Unsaved reading copy":
        "Незбережена копія для читання",
    "Keep your reading edits before closing.":
        "Збережіть зміни копії для читання перед закриттям.",
    "Save project and close":
        "Зберегти проєкт і закрити",
    "Keep recovery draft and close":
        "Зберегти чернетку для відновлення й закрити",
    "Keep editing":
        "Продовжити редагування",
    "Reading copy remains open because saving did not complete. {error}":
        "Копія для читання залишається відкритою, оскільки збереження не завершено. {error}",
    "Recovery draft could not be saved. Your editor remains open: {error}":
        "Не вдалося зберегти чернетку для відновлення. Редактор залишається відкритим: {error}",
    "Earlier revision restored.":
        "Попередню версію відновлено.",
    "Later revision restored.":
        "Наступну версію відновлено.",
    "Reading copies":
        "Копії для читання",
    "There are no saved reading copies or recovery drafts.":
        "Збережених копій для читання або чернеток для відновлення немає.",
    " — recovery draft available":
        " — є чернетка для відновлення",
    "Open reading copy":
        "Відкриття копії для читання",
    "Choose a reading project.":
        "Виберіть проєкт читання.",
    "Choose one reading project.":
        "Виберіть один проєкт читання.",
    "The reading project belongs to a different library. Open it in that library.":
        "Проєкт читання належить іншій бібліотеці. Відкрийте його в тій бібліотеці.",
    "Recover saved draft":
        "Відновити збережену чернетку",
    "Open last saved project":
        "Відкрити останній збережений проєкт",
    "Recover reading draft":
        "Відновлення чернетки читання",
    "A recovery draft exists. Choose explicitly which text to open.":
        "Є чернетка для відновлення. Явно виберіть текст, який потрібно відкрити.",
    "Import UTF-8 text as a reading copy":
        "Імпорт тексту UTF-8 як копії для читання",
    "UTF-8 text files (*.txt)|*.txt|All files (*.*)|*.*":
        "Текстові файли UTF-8 (*.txt)|*.txt|Усі файли (*.*)|*.*",
    "Finish or cancel the active pronunciation preview first.":
        "Спочатку завершіть або скасуйте поточний перегляд вимови.",
    "Pronunciation preview cancelled. The reading text is unchanged.":
        "Перегляд вимови скасовано. Текст для читання не змінено.",
    "Recovery draft saved. Press Ctrl+S to save the reading project.":
        "Чернетку для відновлення збережено. Натисніть Ctrl+S, щоб зберегти проєкт читання.",
    "Reading project saved. Original source unchanged.":
        "Проєкт читання збережено. Оригінальне джерело не змінено.",
    " The recovery draft was retained: {error}":
        " Чернетку для відновлення збережено окремо: {error}",
    "A new reading project was saved. The earlier project and recovery draft were kept.":
        "Новий проєкт читання збережено. Попередній проєкт і чернетку для відновлення залишено.",
    "Save or undo the new edit before redoing an earlier revision.":
        "Перш ніж повторити попередню зміну, збережіть або скасуйте нове редагування.",
    "UTF-8 reading text exported. The project remains separate from its original source.":
        "Текст для читання експортовано у UTF-8. Проєкт залишається окремим від оригінального джерела.",
    "Pronunciation dictionary imported. Preview before applying it.":
        "Словник вимови імпортовано. Перегляньте перед застосуванням.",
    "Pronunciation dictionary exported without runtime paths or voice resources.":
        "Словник вимови експортовано без шляхів середовища виконання або ресурсів голосів.",
    "Independent reading copy; no authenticated library source is attached.":
        "Незалежна копія для читання; підтверджене джерело бібліотеки не приєднано.",
    "Reading copy imported from {path}. The original file stays unchanged. Edited text is not a verified quotation.":
        "Копію для читання імпортовано з {path}. Оригінальний файл не змінено. Відредагований текст не є перевіреною цитатою.",
    "Reading copy of source edition {edition}, revision {revision}, {kind} {index}. Edited text is not a verified quotation. The original source stays unchanged.":
        "Копія для читання видання {edition}, версії {revision}, {kind} {index}. Відредагований текст не є перевіреною цитатою. Оригінальне джерело не змінено.",
    "Independent archived reading history.":
        "Незалежна архівна історія читання.",
    "Source edition {edition}, revision {revision}, {count} exact source positions.":
        "Видання джерела {edition}, версія {revision}, точних місць у джерелі: {count}.",
    "Imported historical reading revision {revision}. {source} Complete compact history: {digest}. Edits remain derivatives; archived positions never grant quotation authority.":
        "Імпортовано історичну версію читання {revision}. {source} Повна компактна історія: {digest}. Зміни залишаються похідними; архівні позиції не надають права підтверджувати цитати.",
    "logical segment":
        "логічний фрагмент",
    "pdf page":
        "сторінка PDF",

    "All {count} open drafts saved.":
        "Усі відкриті чернетки збережено: {count}.",
    "No unsaved drafts. Completed changes are already stored.":
        "Незбережених чернеток немає. Завершені зміни вже збережено.",
    "{count} drafts saved. ":
        "Збережено чернеток: {count}. ",
    "Save All cancelled. ":
        "Збереження всіх чернеток скасовано. ",
    "No unsaved drafts remain.":
        "Незбережених чернеток не залишилося.",
    "Unsaved changes remain: {details}":
        "Залишилися незбережені зміни: {details}",
}


def reading_text(parent, message, **values):
    return dialog_translator(parent, READING_UK)(message, **values)


def reading_error(parent, error):
    """Translate only known UI/domain messages; never rewrite source content."""
    message = str(error)
    match = re.fullmatch(r'Enter a reading position from 1 to ([0-9]+)\.', message)
    if match:
        return reading_text(parent, 'Enter a reading position from 1 to {total}.', total=match[1])
    prefix = 'The page is open, but its resume position could not be saved: '
    if message.startswith(prefix):
        return reading_text(parent, prefix + '{error}', error=message[len(prefix):])
    prefixes = (
        'Audio Studio was not opened or could not finish: ',
        'The change remains in this open reading copy; recovery saving failed: ',
        'Reading copy remains open because saving did not complete. ',
        'Recovery draft could not be saved. Your editor remains open: ',
        ' The recovery draft was retained: ',
    )
    for prefix in prefixes:
        if message.startswith(prefix):
            return reading_text(parent, prefix + '{error}', error=message[len(prefix):])
    saved = 'Reading project saved. Original source unchanged.'
    retained = ' The recovery draft was retained: '
    if message.startswith(saved + retained):
        return (reading_text(parent, saved) +
                reading_text(parent, retained + '{error}', error=message[len(saved + retained):]))
    match = re.fullmatch(
        r'([0-9]+) replacements for the selected context; one non-cascading pass\. '
        r'Original sources and unselected language/voice rules remain unchanged\.', message)
    if match:
        return reading_text(parent,
            '{count} replacements for the selected context; one non-cascading pass. '
            'Original sources and unselected language/voice rules remain unchanged.', count=match[1])
    match = re.fullmatch(r'([0-9]+) literal replacements\.', message)
    if match:
        return reading_text(parent, '{count} literal replacements.', count=match[1])
    match = re.fullmatch(r'All ([0-9]+) open drafts saved\.', message)
    if match:
        return reading_text(parent, 'All {count} open drafts saved.', count=match[1])
    match = re.fullmatch(r'([0-9]+) drafts saved\. (.*)', message, flags=re.DOTALL)
    if match:
        tail = match[2]
        prefix = reading_text(parent, '{count} drafts saved. ', count=match[1])
        cancelled = 'Save All cancelled. '
        if tail.startswith(cancelled):
            prefix += reading_text(parent, cancelled)
            tail = tail[len(cancelled):]
        if tail == 'No unsaved drafts remain.':
            return prefix + reading_text(parent, tail)
        remaining = 'Unsaved changes remain: '
        if tail.startswith(remaining):
            return prefix + reading_text(parent, remaining + '{details}', details=tail[len(remaining):])
    return reading_text(parent, message)


def reading_locator(parent, locator):
    """Present the existing locator without promoting unverified printed labels."""
    if locator.kind == 'logical_segment':
        return reading_text(parent, 'Segment {index} (unpaginated)', index=locator.index)
    if locator.verified:
        return reading_text(parent, 'p. {printed} (PDF page {index})',
                            printed=locator.printed, index=locator.index)
    return reading_text(parent, 'PDF page {index} (printed page unverified)', index=locator.index)


def reading_copy_provenance(parent, project):
    """Translate provenance labels without altering stored or source content."""
    t = dialog_translator(parent, READING_UK)
    if project.legacy_origin is not None:
        origin, anchor = project.legacy_origin, project.legacy_origin.source_anchor
        source = (t('Independent archived reading history.') if anchor is None else
                  t('Source edition {edition}, revision {revision}, {count} exact source positions.',
                    edition=anchor.edition, revision=anchor.revision, count=len(anchor.positions)))
        return t('Imported historical reading revision {revision}. {source} '
                 'Complete compact history: {digest}. '
                 'Edits remain derivatives; archived positions never grant quotation authority.',
                 revision=origin.selected_revision, source=source, digest=origin.archive_sha256)
    if project.source_location is None:
        if project.original_path is not None:
            return t('Reading copy imported from {path}. '
                     'The original file stays unchanged. Edited text is not a verified quotation.',
                     path=project.original_path)
        return t('Independent reading copy; no authenticated library source is attached.')
    where = project.source_location
    return t('Reading copy of source edition {edition}, revision {revision}, '
             '{kind} {index}. Edited text is not a verified quotation. '
             'The original source stays unchanged.', edition=where.edition, revision=where.revision,
             kind=t(where.kind.replace('_', ' ')), index=where.index)
