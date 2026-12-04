"""Reading-copy chrome only; user text and persisted revision data stay literal."""
from .studio_dialog_language import dialog_translator


UK = {
    'Reading copy — {title}': 'Копія для читання — {title}',
    'Original source and reading-copy status': 'Походження оригіналу й статус копії для читання',
    'Original text (read only)': 'Оригінальний текст (лише для читання)',
    '&Editable reading copy (not quotation evidence)': 'Копія для редагування й читання (не джерело цитат) (&E)',
    'Reading-copy save and operation status': 'Збереження копії й стан дій',
    'Edit the reading copy. Ctrl+S saves; Ctrl+Shift+S creates a new copy.':
        'Редагуйте копію для читання. Ctrl+S — зберегти; Ctrl+Shift+S — створити нову копію.',
    'The reading editor is closed.': 'Редактор копії для читання закрито.',
    'Cancel or finish the pronunciation preview before saving.':
        'Перед збереженням скасуйте або завершіть попередній перегляд вимови.',
    'Save All is already waiting for a durable save result.':
        'Команда «Зберегти все» вже очікує завершення збереження.',
    'Save reading project as': 'Зберегти копію для читання як',
    'Name of the new reading project': 'Назва нової копії для читання',
    'Reading project saved. Audio Studio uses a separate literal narration project; its edits do not replace this reading copy or the original source.':
        'Копію для читання збережено. Аудіостудія використовує окремий проєкт озвучення дослівного тексту; зміни в ньому не замінюють цю копію чи оригінал.',
    'Audio Studio was not opened or could not finish: {error}':
        'Не вдалося відкрити Аудіостудію або завершити роботу з нею: {error}',
    'Live reading closed. Your editor and original source are unchanged.':
        'Читання вголос закрито. Текст у редакторі й оригінал не змінено.',
    'The source will remain unchanged.': 'Оригінал залишиться без змін.',
    'Read the proposed text': 'Прочитати запропонований текст',
    'Apply the proposed change': 'Застосувати запропоновану зміну',
    'Cancel': 'Скасувати',
    '{title} — preview': '{title} — попередній перегляд',
    'Apply this reading-only change?': 'Застосувати цю зміну лише до копії для читання?',
    'Apply': 'Застосувати',
    ' Applied to reading copy. Ctrl+S saves the project.':
        ' Застосовано до копії для читання. Ctrl+S — зберегти.',
    'Normalize spacing': 'Упорядкувати пробіли',
    'Normalize line endings, repeated spaces and extra blank lines. Punctuation, accents and words are not guessed.':
        'Упорядкувати завершення рядків, повторні пробіли й зайві порожні рядки. Розділові знаки, наголоси та слова не виправляються автоматично.',
    'The reading copy changed during preview. Run the preview again.':
        'Під час попереднього перегляду копія змінилася. Запустіть перегляд ще раз.',
    'Apply pronunciation dictionary': 'Застосувати словник вимови',
    '{count} replacements for the selected context; one non-cascading pass. Original sources and unselected language/voice rules remain unchanged.':
        'Замін для вибраного контексту: {count}. Один прохід без повторної заміни вже зміненого тексту. Оригінали й правила для інших мов та голосів не змінено.',
    'Cancelling pronunciation preview; waiting for its isolated worker.':
        'Скасовуємо попередній перегляд вимови; очікуємо завершення обробки.',
    'Pronunciation context': 'Мова й голос для вимови',
    'Exact language identifier (empty uses only unscoped rules)':
        'Точний код мови (порожнє поле — лише правила без обмеження за мовою)',
    'Exact installed voice ID (empty uses only rules without a voice scope)':
        'Точний ідентифікатор установленого голосу (порожнє поле — лише правила без обмеження за голосом)',
    'Preparing pronunciation preview. Cancel preview or Close stops it without applying partial edits.':
        'Готуємо попередній перегляд вимови. «Скасувати перегляд» або «Закрити» зупинить його без застосування часткових змін.',
    'Pronunciation dictionary': 'Словник вимови',
    'Versioned JSON dictionary; explicit language_scope, voice_id, regex and ignore_case. Old language labels remain descriptive unless language_scope is true.':
        'Словник JSON із версією та явними полями language_scope, voice_id, regex і ignore_case. Старі назви мов залишаються описами, якщо language_scope не має значення true.',
    'Pronunciation dictionary updated. Use Preview pronunciation to apply it.':
        'Словник вимови оновлено. Щоб застосувати його, виберіть «Переглянути вимову».',
    'Pronunciation match mode': 'Як знаходити текст для заміни вимови',
    'Choose how the written phrase is matched.': 'Виберіть спосіб пошуку написаної фрази.',
    'Literal, case sensitive': 'Точний текст з урахуванням регістру',
    'Literal, ignore case': 'Точний текст без урахування регістру',
    'Regular expression, case sensitive': 'Регулярний вираз з урахуванням регістру',
    'Regular expression, ignore case': 'Регулярний вираз без урахування регістру',
    'Choose a pronunciation match mode.': 'Виберіть спосіб пошуку для заміни вимови.',
    'Add pronunciation replacement': 'Додати заміну вимови',
    'Written phrase or regular-expression pattern': 'Написана фраза або шаблон регулярного виразу',
    'Replacement (regex mode supports captured groups; empty removes a match)':
        'Заміна (регулярний вираз підтримує групи; порожня заміна вилучає збіг)',
    'Only this exact language identifier (empty means any)':
        'Лише цей точний код мови (порожнє поле — будь-яка мова)',
    'Only this exact voice ID (empty means any)':
        'Лише цей точний ідентифікатор голосу (порожнє поле — будь-який голос)',
    'Pronunciation replacement added. Preview before applying.':
        'Заміну вимови додано. Перегляньте результат перед застосуванням.',
    'Import pronunciation dictionary': 'Імпортувати словник вимови',
    'Export pronunciation dictionary': 'Експортувати словник вимови',
    'JSON dictionaries (*.json)|*.json': 'Словники JSON (*.json)|*.json',
    'Original and reading-copy comparison': 'Порівняння оригіналу й копії для читання',
    'Find in the current reading copy': 'Знайти в поточній копії для читання',
    'Text to find': 'Текст для пошуку',
    'Enter up to 256 characters on one line to find in the current copy.':
        'Для пошуку в поточній копії введіть до 256 символів в одному рядку.',
    'No match in the current reading copy.': 'У поточній копії для читання збігів не знайдено.',
    'Match selected after wrapping to the beginning.':
        'Пошук продовжено з початку; знайдений текст виділено.',
    'Match selected.': 'Знайдений текст виділено.',
    'Find and replace literal text': 'Знайти й замінити точний текст',
    'Find exact text (case sensitive)': 'Знайти точний текст з урахуванням регістру',
    'Replace with': 'Замінити на',
    'Replace literal text': 'Замінити точний текст',
    '{count} literal replacements.': 'Точних замін: {count}.',
    'Export UTF-8 reading text': 'Експортувати текст для читання у UTF-8',
    'Text files (*.txt)|*.txt': 'Текстові файли (*.txt)|*.txt',
    'The visible reading copy changed. Preview speech preparation again.':
        'Текст у редакторі змінився. Ще раз перегляньте підготовку до озвучення.',
    'The change remains in this open reading copy; recovery saving failed: {error}':
        'Зміна залишається у відкритій копії; не вдалося зберегти чернетку відновлення: {error}',
    'The proposed reading text is unchanged.': 'Запропонований текст для читання не відрізняється від поточного.',
    'The visible reading copy changed. Reopen paced reading.':
        'Текст у редакторі змінився. Відкрийте читання із заданим темпом ще раз.',
    'The source text changed. Reopen paced reading.':
        'Текст змінився. Відкрийте читання із заданим темпом ще раз.',
    'The source text changed. The current selection was kept.':
        'Текст змінився. Поточне виділення збережено.',
    'Unsaved reading copy': 'Незбережена копія для читання',
    'Keep your reading edits before closing.': 'Збережіть зміни копії перед закриттям.',
    'Save project and close': 'Зберегти копію й закрити',
    'Keep recovery draft and close': 'Зберегти чернетку відновлення й закрити',
    'Keep editing': 'Продовжити редагування',
    'Reading copy remains open because saving did not complete. {error}':
        'Копія для читання залишається відкритою, оскільки збереження не завершилося. {error}',
    'Recovery draft could not be saved. Your editor remains open: {error}':
        'Не вдалося зберегти чернетку відновлення. Редактор залишається відкритим: {error}',
    '&Save project (Ctrl+S)': 'Зберегти копію (Ctrl+S) (&S)',
    'Save &as (Ctrl+Shift+S)': 'Зберегти як (Ctrl+Shift+S) (&A)',
    '&Undo revision (Ctrl+Z)': 'Скасувати зміну (Ctrl+Z) (&U)',
    '&Redo revision (Ctrl+Y)': 'Повторити зміну (Ctrl+Y) (&R)',
    'Earlier revision restored.': 'Попередню версію відновлено.',
    'Later revision restored.': 'Наступну версію відновлено.',
    'Normalize s&pacing': 'Упорядкувати пробіли (&P)',
    '&Add pronunciation': 'Додати заміну вимови (&D)',
    'Pronunciation &dictionary': 'Словник вимови (&I)',
    'Preview pro&nunciation': 'Переглянути вимову (&N)',
    '&Find and replace': 'Знайти й замінити (&F)',
    'Compare &original': 'Порівняти з оригіналом (&O)',
    '&Export UTF-8 text': 'Експортувати текст UTF-8 (&E)',
    'Save and open Audio S&tudio': 'Зберегти й відкрити Аудіостудію (&T)',
    'Save all open drafts': 'Зберегти всі відкриті чернетки',
    'Import dictionary...': 'Імпортувати словник...',
    'Export dictionary...': 'Експортувати словник...',
    'Read current copy aloud...': 'Читати поточну копію вголос...',
    'Review spelling...': 'Перевірити правопис...',
    'Reader appearance...': 'Вигляд тексту для читання...',
    'Paced reading...': 'Читання із заданим темпом...',
    'Prepare speech text...': 'Підготувати текст до озвучення...',
    'Find in current copy (Ctrl+F)': 'Знайти в поточній копії (Ctrl+F)',
    'Find next (F3)': 'Знайти далі (F3)',
    'Cancel preview': 'Скасувати перегляд',
    'C&lose': 'Закрити (&L)',
    'Recovery draft saved. Press Ctrl+S to save the reading project.':
        'Чернетку відновлення збережено. Натисніть Ctrl+S, щоб зберегти копію для читання.',
    'Reading project saved. Original source unchanged.':
        'Копію для читання збережено. Оригінал не змінено.',
    ' The recovery draft was retained: {error}':
        ' Чернетку відновлення залишено: {error}',
    'A new reading project was saved. The earlier project and recovery draft were kept.':
        'Нову копію для читання збережено. Попередню копію й чернетку відновлення залишено.',
    'UTF-8 reading text exported. The project remains separate from its original source.':
        'Текст для читання експортовано у UTF-8. Копія залишається окремою від оригіналу.',
    'Pronunciation dictionary imported. Preview before applying it.':
        'Словник вимови імпортовано. Перегляньте результат перед застосуванням.',
    'Pronunciation dictionary exported without runtime paths or voice resources.':
        'Словник вимови експортовано без шляхів до програм і ресурсів голосу.',
    'Reading copies': 'Копії для читання',
    'There are no saved reading copies or recovery drafts.':
        'Немає збережених копій для читання або чернеток відновлення.',
    ' — recovery draft available': ' — доступна чернетка відновлення',
    'Open reading copy': 'Відкрити копію для читання',
    'Choose a reading project.': 'Виберіть копію для читання.',
    'Choose one reading project.': 'Виберіть одну копію для читання.',
    'The reading project belongs to a different library. Open it in that library.':
        'Копія для читання належить іншій бібліотеці. Відкрийте її в тій бібліотеці.',
    'Recover saved draft': 'Відновити збережену чернетку',
    'Open last saved project': 'Відкрити останню збережену копію',
    'Recover reading draft': 'Відновити чернетку для читання',
    'A recovery draft exists. Choose explicitly which text to open.':
        'Знайдено чернетку відновлення. Виберіть, який текст відкрити.',
    'Import UTF-8 text as a reading copy': 'Імпортувати текст UTF-8 як копію для читання',
    'UTF-8 text files (*.txt)|*.txt|All files (*.*)|*.*':
        'Текстові файли UTF-8 (*.txt)|*.txt|Усі файли (*.*)|*.*',
}


def translator(parent):
    # The translation action passes its own wx.Dialog, not the desktop frame.
    # The existing helper walks GetParent to the selected EN/UK interface.
    return dialog_translator(parent, UK)


def controller_status(message, translate):
    """Translate only owned controller result strings, never an exception."""
    saved = 'Reading project saved. Original source unchanged.'
    retained = ' The recovery draft was retained: '
    if message.startswith(saved + retained):
        return (translate(saved) + translate(' The recovery draft was retained: {error}',
            error=message[len(saved + retained):]))
    return translate(message)
