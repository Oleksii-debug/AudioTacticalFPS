"""EN/UK presentation for book batches; identifiers and stored data stay literal."""

_HELP_EN = (
    'Select a retained source in Books and Collections, then use Add selected book. '
    'Each row freezes its own literal source, split, voice and format. Move up/down sets exact execution order. '
    'Changing the settings below affects only the next captured review. Replace selected review recaptures that book.\n\n'
    'Preview shows all exact output names and starts no speech. Prepare retains ordinary Studio projects. '
    'Run is separate: completed production receipts and files are rechecked before reuse. '
    'Pause or Cancel stops this invocation; existing managed parts remain available for an explicit later Run. '
    'No output permission is retained in a saved batch. Choose and review the destination again after reopening.\n\n'
    'Limits: 32 books, 256 parts, eight million selected characters in total; two million per book. '
    'Character/page/heading boundaries are exact source ranges, not duration estimates. '
    'A source-bound part stays immutable; use a separate reading copy for performance edits. '
    'Complete library backup retains book plans, originals and managed audio together.\n\n'
    'Measured duration splitting uses one already completed selected Book part. Enter the part number, '
    'maximum milliseconds and a new ZIP path, then Preview measured parts and separately Publish. '
    'Its RIFF/RF64 PCM frames are copied exactly without a live voice or decoder. A split inside a speech '
    'line retains approximate whole-line text scope; it never invents word timing. '
    'Verify measured publication uses a saved receipt and the explicitly selected existing ZIP after restore.'
)

_HELP_UK = "Виберіть збережене джерело в розділі «Книжки та колекції», а потім натисніть «Додати вибрану книжку з бібліотеки». Кожен рядок зберігає власне точне джерело, поділ, голос і формат. Кнопки «Перемістити вгору» та «Перемістити вниз» задають точний порядок виконання. Зміна параметрів нижче впливає лише на наступний перегляд. «Оновити перегляд вибраної книжки» повторно зберігає джерело цієї книжки.\n\nПопередній перегляд показує всі точні назви файлів і не запускає озвучення. Підготовка зберігає проєкти в аудіостудії. Запуск — окрема дія: перед повторним використанням готових частин перевіряються їхні квитанції та файли. Призупинення або скасування зупиняє поточний запуск; наявні частини залишаються доступними для явного наступного запуску. Збережена добірка не містить дозволу на експорт. Після відкриття добірки знову виберіть і перегляньте місце призначення.\n\nМежі: 32 книжки, 256 частин, загалом вісім мільйонів вибраних символів; не більше двох мільйонів на книжку. Межі за символами, сторінками й заголовками задають точні діапазони джерела, а не приблизну тривалість. Частина, пов’язана з джерелом, залишається незмінною; для редагування тексту озвучення створіть окрему копію для читання. Повна резервна копія бібліотеки зберігає плани озвучення, оригінали й аудіо разом.\n\nПоділ за виміряною тривалістю використовує одну вже готову вибрану частину книжки. Введіть номер частини, найбільшу тривалість у мілісекундах і новий шлях до ZIP, а потім виберіть «Переглянути виміряні частини PCM» та окремо опублікуйте результат. Кадри RIFF/RF64 PCM копіюються точно, без запуску голосу або декодера. Поділ усередині мовленнєвого рядка зберігає приблизну прив’язку до цілого рядка тексту й не створює часових позначок слів. Для перевірки виміряної публікації після відновлення використовуються збережена квитанція та явно вибраний наявний ZIP."

UK = {
    _HELP_EN: _HELP_UK,
    "Reviewed books — ordered audio batch":
        "Книжки для озвучення — упорядкована добірка",
    "Reviewed multi-book audio workspace":
        "Робочий простір озвучення добірки книжок",
    "Batch title":
        "Назва добірки",
    "Reviewed books in execution order":
        "Переглянуті книжки в порядку озвучення",
    "Explicit local voice for the next review":
        "Локальний голос для наступного перегляду",
    "Language for the next review":
        "Мова для наступного перегляду",
    "Speech rate from -10 to 10":
        "Темп мовлення від -10 до 10",
    "Speech pitch from -10 to 10":
        "Висота голосу від -10 до 10",
    "Speech volume from 0 to 1":
        "Гучність мовлення від 0 до 1",
    "Stereo position from -1 left to 1 right":
        "Положення стерео: від -1 ліворуч до 1 праворуч",
    "Split mode for the next review":
        "Спосіб поділу для наступного перегляду",
    "Characters per part when using characters mode":
        "Символів у частині для поділу за кількістю символів",
    "Isolated regular expression when using regex mode":
        "Регулярний вираз для поділу за шаблоном",
    "Ignore case for regex":
        "Не враховувати регістр у регулярному виразі",
    "Explicit case-insensitive matching":
        "Зіставляти без урахування регістру",
    "Part filename template":
        "Шаблон назви файлу частини",
    "Output format for the next review":
        "Формат файлу для наступного перегляду",
    "Sample rate for the next review":
        "Частота дискретизації для наступного перегляду",
    "First source position; blank means first":
        "Перша позиція джерела; порожнє поле — від початку",
    "Last source position; blank means last":
        "Остання позиція джерела; порожнє поле — до кінця",
    "Completed part number for measured splitting":
        "Номер готової частини для поділу за виміряною тривалістю",
    "Maximum measured part duration in milliseconds":
        "Найбільша тривалість частини в мілісекундах",
    "Measured PCM part filename template":
        "Шаблон назви файлу виміряної частини PCM",
    "Explicit measured publication ZIP path":
        "Шлях до ZIP для публікації виміряних частин",
    "Exact review, progress and retained result":
        "Точний перегляд, перебіг і збережений результат",
    "Refresh local voices":
        "Оновити локальні голоси",
    "Add selected library book":
        "Додати вибрану книжку з бібліотеки",
    "Replace selected review":
        "Оновити перегляд вибраної книжки",
    "Move up":
        "Перемістити вгору",
    "Move down":
        "Перемістити вниз",
    "Remove reviewed book":
        "Вилучити книжку з добірки",
    "Choose output for selected book":
        "Вибрати теку для вибраної книжки",
    "Choose output for all books":
        "Вибрати теку для всіх книжок",
    "Preview exact batch":
        "Переглянути точну добірку",
    "Prepare managed parts":
        "Підготувати частини в аудіостудії",
    "Run or resume":
        "Запустити або продовжити",
    "Pause":
        "Призупинити",
    "Cancel invocation":
        "Скасувати поточний запуск",
    "Choose new measured ZIP":
        "Вибрати новий ZIP для виміряних частин",
    "Preview measured PCM parts":
        "Переглянути виміряні частини PCM",
    "Publish reviewed measured parts":
        "Опублікувати переглянуті виміряні частини",
    "Verify measured publication":
        "Перевірити публікацію виміряних частин",
    "Open saved batch":
        "Відкрити збережену добірку",
    "New batch":
        "Нова добірка",
    "Open selected part in Audio Studio":
        "Відкрити вибрану частину в аудіостудії",
    "Help":
        "Довідка",
    "Close":
        "Закрити",
    "document":
        "Увесь документ",
    "chapters":
        "Розділи",
    "pages":
        "Сторінки",
    "paragraphs":
        "Абзаци",
    "sentences":
        "Речення",
    "characters":
        "Кількість символів",
    "blank-lines":
        "Порожні рядки",
    "regex":
        "Регулярний вираз",
    "headings":
        "Заголовки",
    "bookmarks":
        "Закладки",
    "PREPARED — Run is a separate action.":
        "ПІДГОТОВЛЕНО — запуск виконується окремою дією.",
    "PREVIEW — no audio has started.":
        "ПОПЕРЕДНІЙ ПЕРЕГЛЯД — озвучення ще не починалося.",
    "Review SHA-256: ":
        "SHA-256 перегляду: ",
    "Voice: %s; language: %s; format: %s; rate: %s":
        "Голос: %s; мова: %s; формат: %s; частота: %s",
    "Speech rate: %s; pitch: %s; volume: %s; pan: %s; effects: %s":
        "Темп мовлення: %s; висота: %s; гучність: %s; стереопозиція: %s; ефекти: %s",
    "Split: %s; exact parts: %d":
        "Поділ: %s; точних частин: %d",
    "%d. Characters %d..%d; %s":
        "%d. Символи %d..%d; %s",
    "MEASURED PREVIEW — no output has been published.":
        "ПЕРЕГЛЯД ЗА ВИМІРЮВАННЯМИ — жодного файлу ще не опубліковано.",
    "Approval SHA-256: ":
        "SHA-256 підтвердження: ",
    "%d exact frames; %d Hz; stereo PCM16.":
        "Точних кадрів: %d; %d Гц; стерео PCM16.",
    "%d. Frames %d..%d; %.6f seconds; %s":
        "%d. Кадри %d..%d; %.6f с; %s",
    "%d. %s; %s; %s; %d parts%s":
        "%d. %s; %s; %s; частин: %d%s",
    "; output not reviewed":
        "; теку для експорту ще не переглянуто",
    "The invocation failed after {count} confirmed part exports.":
        "Операція завершилася помилкою. Підтверджених експортів частин: {count}.",
    "Completed files remain available. Review the batch before retrying.":
        "Готові файли залишаються доступними. Перед повторною спробою перевірте добірку книг.",
    "The operation stopped. Existing managed parts and accepted exports are retained.":
        "Операцію зупинено. Наявні частини в аудіостудії та підтверджені експортовані файли збережено.",
    "Book operation could not start. Wait for the current desktop operation.":
        "Операцію з книжками не вдалося розпочати. Зачекайте завершення поточної операції.",
    "Choose an existing reviewed item.":
        "Виберіть наявний переглянутий елемент.",
    "Choose a split mode for the next review.":
        "Виберіть спосіб поділу для наступного перегляду.",
    "Retained source preview: %d exact parts. Choose an output parent and Preview entire batch.":
        "Перегляд збереженого джерела: точних частин — %d. Виберіть теку для експорту й перегляньте всю добірку.",
    "Capturing exact retained book source and split":
        "Збереження точного джерела книжки та його поділу",
    "Choose exact current source bookmarks.":
        "Виберіть точні поточні закладки джерела.",
    "Book split bookmarks":
        "Закладки для поділу книжки",
    "Reading current bookmark choices":
        "Читання поточних закладок",
    "Invocation %s. Completed parts keep their verified receipts.\n":
        "Стан запуску: %s. Готові частини зберігають перевірені квитанції.\n",
    "Retained completions reused: %d; these are not new synthesis or engine qualification.\n":
        "Повторно використано збережених готових частин: %d; нове озвучення або перевірка рушія для них не виконувалися.\n",
    "Running reviewed book batch":
        "Озвучення переглянутої добірки книжок",
    "Preparing managed book parts":
        "Підготовка частин книжок в аудіостудії",
    "Reviewing exact ordered book destinations":
        "Перегляд точних шляхів експорту книжок у заданому порядку",
    "Measured PCM publication %s. Receipt: %s":
        "Публікація виміряних частин PCM: %s. Квитанція: %s",
    "Publishing exact retained PCM frames":
        "Публікація точних збережених кадрів PCM",
    "Reviewing exact completed PCM frames":
        "Перегляд точних кадрів готового PCM",
    "Saved measured publication receipts":
        "Збережені квитанції публікацій виміряних частин",
    "Verifying existing measured archive and receipt":
        "Перевірка наявного архіву виміряних частин і квитанції",
    "Exact measured publication verified: %s\n%s\nNo new synthesis or runtime qualification.":
        "Точну публікацію виміряних частин перевірено: %s\n%s\nНове озвучення та перевірка рушія не виконувалися.",
    "Reading saved measured publication metadata":
        "Читання збережених відомостей про публікації виміряних частин",
    "Stop requested; waiting for the owned worker and current publication to settle.":
        "Надіслано запит на зупинку. Очікуємо завершення поточної операції та запису файлів.",
    "Explicitly choose a local voice and language. No first voice is selected automatically.":
        "Виберіть локальний голос і мову. Перший голос не вибирається автоматично.",
    "Discovering current local voice profiles":
        "Пошук поточних локальних голосів",
    "Choose an existing external export parent":
        "Виберіть наявну зовнішню теку для експорту",
    "Choose a new measured PCM archive":
        "Виберіть новий архів виміряних частин PCM",
    "Measured PCM ZIP (*.zip)|*.zip":
        "ZIP виміряних частин PCM (*.zip)|*.zip",
    "Saved ordered book batches":
        "Збережені впорядковані добірки книжок",
    "Opening retained book plans":
        "Відкриття збережених планів озвучення книжок",
    "Listing retained book batch reviews":
        "Читання збережених переглядів добірок книжок",
    "Managed book part":
        "Частина книжки в аудіостудії",
    "Opening the source-bound managed part":
        "Відкриття частини аудіостудії, пов’язаної з джерелом",
    "Saved reviews opened. Explicitly choose new output parents and Preview before Run.":
        "Збережені перегляди відкрито. Виберіть нові теки для експорту й виконайте попередній перегляд перед запуском.",
    "Closing after the owned book operation settles; existing receipts are retained.":
        "Вікно закриється після завершення поточної операції з книжкою. Наявні квитанції буде збережено.",
    "Book batch could not open: {error}":
        "Не вдалося відкрити добірку книжок: {error}",
    "complete":
        "завершено",
    "paused":
        "призупинено",
    "cancelled":
        "скасовано",
    "failed":
        "помилка",
    "incomplete":
        "не завершено",
    "The selected reviewed book changed. Select it again.":
        "Вибрана переглянута книжка змінилася. Виберіть її ще раз.",
    "Move one reviewed book up or down.":
        "Перемістіть одну переглянуту книжку вгору або вниз.",
    "Add reviewed books and explicitly choose every output parent first.":
        "Спочатку додайте переглянуті книжки й виберіть теку для експорту кожної з них.",
    "The selection changed while reviewing. Preview the current order again.":
        "Вибір змінився під час перегляду. Перегляньте поточний порядок ще раз.",
    "The returned review belongs to another ordered selection.":
        "Отриманий перегляд належить іншій впорядкованій добірці.",
    "The returned book review differs from the exact selected plan or output.":
        "Отриманий перегляд книжки не відповідає вибраному плану або шляху експорту.",
    "The returned book review has inconsistent output destinations.":
        "Шляхи експорту в отриманому перегляді книжки не узгоджуються між собою.",
    "Opening retained book plans was stopped.":
        "Відкриття збережених планів озвучення зупинено.",
    "Select an existing library first.":
        "Спочатку виберіть наявну бібліотеку.",
    "The active library changed. Reopen the book review in its original scope.":
        "Активна бібліотека змінилася. Відкрийте перегляд книжок знову в початковій бібліотеці.",
    "Choose a reviewed book.":
        "Виберіть переглянуту книжку.",
    "Wait for or stop the current operation first.":
        "Спочатку дочекайтеся завершення поточної операції або зупиніть її.",
    "The book operation was not accepted or is no longer current.":
        "Операцію з книжкою не було прийнято або вона вже не є поточною.",
    "Book operation stopped before starting.":
        "Операцію з книжкою зупинено до початку виконання.",
    "Refresh local voices and explicitly select one before capture.":
        "Оновіть локальні голоси й виберіть один перед збереженням джерела.",
    "Select a retained source in Books and Collections first.":
        "Спочатку виберіть збережене джерело в розділі «Книжки та колекції».",
    "Select a retained source first.":
        "Спочатку виберіть збережене джерело.",
    "The reviewed order changed during source capture.":
        "Переглянутий порядок змінився під час збереження джерела.",
    "The selected book changed during capture. Select and review it again.":
        "Вибрана книжка змінилася під час збереження джерела. Виберіть і перегляньте її знову.",
    "This source has no current reading bookmarks.":
        "Це джерело не має поточних закладок читання.",
    "Preview the exact current batch first.":
        "Спочатку перегляньте точну поточну добірку.",
    "Prepare the exact reviewed managed parts before Run.":
        "Перед запуском підготуйте точні переглянуті частини в аудіостудії.",
    "Enter or choose an explicit ZIP path before measured review or verification.":
        "Перед переглядом або перевіркою виміряних частин введіть чи виберіть шлях до ZIP.",
    "The selected Book, measured settings or destination changed. Preview again.":
        "Вибрана книжка, параметри виміряних частин або шлях експорту змінилися. Виконайте перегляд знову.",
    "Preview these exact measured frames and destination before Publish.":
        "Перед публікацією перегляньте саме ці виміряні кадри та шлях експорту.",
    "Choose a new measured ZIP filename; completed output is never overwritten.":
        "Виберіть нове ім’я ZIP для виміряних частин. Готовий файл не перезаписується.",
    "Wait for or stop the current book operation.":
        "Дочекайтеся завершення поточної операції з книжкою або зупиніть її.",
    "Finish the current desktop operation first.":
        "Спочатку завершіть поточну операцію у програмі.",
    "Install the shared Audio menu before book batch actions.":
        "Меню «Аудіо» має бути доступне перед відкриттям добірки книжок.",
    "Audio boundaries are exact frames in the verified completed PCM master. Text mappings retain whole measured speech lines only. A partial line has approximate whole-line source scope; no character or word alignment is inferred. The original source, accepted production and its output are unchanged. Retained completion is reused; this is not new synthesis or engine qualification. The archive retains the entire selected Book review text and metadata, including other parts of that review. This archive creates no quotation or extraction approval.":
        "Межі аудіо — точні кадри перевіреного готового оригіналу PCM. Прив’язка до тексту зберігає лише цілі виміряні рядки мовлення. Частина рядка має приблизну прив’язку до цілого рядка джерела; відповідність окремим символам або словам не встановлюється. Початкове джерело, підтверджене озвучення та його результат не змінюються. Повторно використовується збережений готовий результат; нове озвучення або перевірка рушія не виконуються. Архів зберігає весь текст і метадані вибраного перегляду книжки, зокрема інші частини цього перегляду. Цей архів не підтверджує точність цитат або видобування тексту.",
}


def caption(language, message, **values):
    text = UK.get(message, message) if language == 'uk' else message
    return text.format(**values) if values else text
