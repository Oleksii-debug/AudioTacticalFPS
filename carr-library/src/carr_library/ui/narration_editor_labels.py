"""Reading-editor captions; original text and saved revision labels stay unchanged."""
from .studio_dialog_language import dialog_translator

_UK = {
    "Reading copy — {title}": "Копія для читання — {title}",
    "Original source and reading-copy status": "Початкове джерело й стан копії для читання",
    "Original text (read only)": "Початковий текст (лише читання)",
    "&Editable reading copy (not quotation evidence)": "Редагована копія для читання (не джерело цитат) (&C)",
    "Reading-copy save and operation status": "Стан збереження копії та поточної операції",
    "Edit the reading copy. Ctrl+S saves; Ctrl+Shift+S creates a new copy.": "Редагуйте копію для читання. Ctrl+S зберігає її, Ctrl+Shift+S створює нову копію.",
    "Recovery draft saved. Press Ctrl+S to save the reading project.": "Чернетку для відновлення збережено. Натисніть Ctrl+S, щоб зберегти проєкт читання.",
    "Reading project saved. Original source unchanged.": "Проєкт читання збережено. Початкове джерело не змінено.",
    " The recovery draft was retained: {error}": " Чернетку для відновлення залишено: {error}",
    "A new reading project was saved. The earlier project and recovery draft were kept.": "Новий проєкт читання збережено. Попередній проєкт і чернетку для відновлення залишено.",
    "UTF-8 reading text exported. The project remains separate from its original source.": "Текст для читання експортовано в UTF-8. Проєкт залишається окремим від початкового джерела.",
    "Pronunciation dictionary imported. Preview before applying it.": "Словник вимови імпортовано. Перегляньте зміни перед застосуванням.",
    "Pronunciation dictionary exported without runtime paths or voice resources.": "Словник вимови експортовано без шляхів до рушіїв і голосових ресурсів.",
    "Save or undo the new edit before redoing an earlier revision.": "Збережіть або скасуйте нову правку перед повторним застосуванням попередньої ревізії.",
    "Finish or cancel the active pronunciation preview first.": "Спочатку завершіть або скасуйте поточний перегляд вимови.",
    "Pronunciation preview cancelled. The reading text is unchanged.": "Перегляд вимови скасовано. Текст для читання не змінено.",
    "The library changed. Open the reading copy again.": "Бібліотека змінилася. Відкрийте копію для читання знову.",
    "Opening the reading copy was cancelled.": "Відкриття копії для читання скасовано.",
    "The reading editor is closed.": "Редактор копії для читання закрито.",
    "Cancel or finish the pronunciation preview before saving.": "Перед збереженням скасуйте або завершіть перегляд вимови.",
    "Save All is already waiting for a durable save result.": "Команда «Зберегти все» вже очікує підтвердженого результату збереження.",
    "Save reading project as": "Зберегти проєкт читання як",
    "Name of the new reading project": "Назва нового проєкту читання",
    "Reading project saved. Audio Studio uses a separate literal narration project; its edits do not replace this reading copy or the original source.": "Проєкт читання збережено. Аудіостудія використовує окремий проєкт дослівного озвучення; її правки не замінюють цю копію для читання або початкове джерело.",
    "Audio Studio was not opened or could not finish: {error}": "Аудіостудія не відкрилася або не змогла завершити роботу: {error}",
    "Live reading closed. Your editor and original source are unchanged.": "Читання вголос закрито. Редактор і початкове джерело не змінено.",
    "\nThe source will remain unchanged.": "\nДжерело залишиться незмінним.",
    "Read the proposed text": "Прочитати запропонований текст",
    "Apply the proposed change": "Застосувати запропоновану зміну",
    "Cancel": "Скасувати",
    "{title} — preview": "{title} — попередній перегляд",
    "Apply this reading-only change?": "Застосувати цю зміну лише до копії для читання?",
    "Apply": "Застосувати",
    "{description} Applied to reading copy. Ctrl+S saves the project.": "{description} Застосовано до копії для читання. Ctrl+S зберігає проєкт.",
    "Normalize spacing": "Нормалізація пробілів",
    "Normalize line endings, repeated spaces and extra blank lines. Punctuation, accents and words are not guessed.": "Нормалізація кінців рядків, повторних пробілів і зайвих порожніх рядків. Розділові знаки, наголоси та слова не вгадуються.",
    "The reading copy changed during preview. Run the preview again.": "Копія для читання змінилася під час перегляду. Запустіть перегляд знову.",
    "Apply pronunciation dictionary": "Застосування словника вимови",
    "{count} replacements for the selected context; one non-cascading pass. Original sources and unselected language/voice rules remain unchanged.": "Замін для вибраного контексту: {count}; один прохід без повторної обробки замін. Початкові джерела й невибрані мовні та голосові правила залишаються незмінними.",
    "Cancelling pronunciation preview; waiting for its isolated worker.": "Скасування перегляду вимови; очікування завершення ізольованого виконавця.",
    "Pronunciation context": "Контекст вимови",
    "Exact language identifier (empty uses only unscoped rules)": "Точний ідентифікатор мови (порожнє поле — лише правила без мовного обмеження)",
    "Exact installed voice ID (empty uses only rules without a voice scope)": "Точний ID встановленого голосу (порожнє поле — лише правила без голосового обмеження)",
    "Preparing pronunciation preview. Cancel preview or Close stops it without applying partial edits.": "Підготовка перегляду вимови. «Скасувати перегляд» або «Закрити» зупиняє його без застосування часткових правок.",
    "Pronunciation dictionary": "Словник вимови",
    "Versioned JSON dictionary; explicit language_scope, voice_id, regex and ignore_case. Old language labels remain descriptive unless language_scope is true.": "Словник JSON із версією; явні поля language_scope, voice_id, regex та ignore_case. Старі мовні позначки залишаються описовими, якщо language_scope не дорівнює true.",
    "Pronunciation dictionary updated. Use Preview pronunciation to apply it.": "Словник вимови оновлено. Щоб застосувати його, виберіть «Переглянути вимову».",
    "Pronunciation match mode": "Режим пошуку для вимови",
    "Choose how the written phrase is matched.": "Виберіть спосіб пошуку написаної фрази.",
    "Literal, case sensitive": "Дослівно, з урахуванням регістру",
    "Literal, ignore case": "Дослівно, без урахування регістру",
    "Regular expression, case sensitive": "Регулярний вираз, з урахуванням регістру",
    "Regular expression, ignore case": "Регулярний вираз, без урахування регістру",
    "Choose a pronunciation match mode.": "Виберіть режим пошуку для вимови.",
    "Add pronunciation replacement": "Додати заміну для вимови",
    "Written phrase or regular-expression pattern": "Написана фраза або шаблон регулярного виразу",
    "Replacement (regex mode supports captured groups; empty removes a match)": "Заміна (регулярні вирази підтримують захоплені групи; порожнє поле видаляє збіг)",
    "Only this exact language identifier (empty means any)": "Лише цей точний ідентифікатор мови (порожнє поле — будь-яка мова)",
    "Only this exact voice ID (empty means any)": "Лише цей точний ID голосу (порожнє поле — будь-який голос)",
    "Pronunciation replacement added. Preview before applying.": "Заміну для вимови додано. Перегляньте зміни перед застосуванням.",
    "Import pronunciation dictionary": "Імпорт словника вимови",
    "Export pronunciation dictionary": "Експорт словника вимови",
    "JSON dictionaries (*.json)|*.json": "Словники JSON (*.json)|*.json",
    "Original and reading-copy comparison": "Порівняння оригіналу й копії для читання",
    "Find in the current reading copy": "Пошук у поточній копії для читання",
    "Text to find": "Текст для пошуку",
    "Enter up to 256 characters on one line to find in the current copy.": "Введіть до 256 символів в одному рядку для пошуку в поточній копії.",
    "No match in the current reading copy.": "У поточній копії для читання збігів немає.",
    "Match selected after wrapping to the beginning.": "Збіг виділено після переходу на початок.",
    "Match selected.": "Збіг виділено.",
    "Find and replace literal text": "Пошук і заміна дослівного тексту",
    "Find exact text (case sensitive)": "Знайти точний текст (з урахуванням регістру)",
    "Replace with": "Замінити на",
    "Replace literal text": "Заміна дослівного тексту",
    "{count} literal replacements.": "Дослівних замін: {count}.",
    "Export UTF-8 reading text": "Експорт тексту для читання в UTF-8",
    "Text files (*.txt)|*.txt": "Текстові файли (*.txt)|*.txt",
    "The visible reading copy changed. Preview speech preparation again.": "Видима копія для читання змінилася. Перегляньте підготовку мовлення знову.",
    "The change remains in this open reading copy; recovery saving failed: {error}": "Зміна залишається у відкритій копії для читання; не вдалося зберегти чернетку для відновлення: {error}",
    "The proposed reading text is unchanged.": "Запропонований текст для читання не змінився.",
    "The visible reading copy changed. Reopen paced reading.": "Видима копія для читання змінилася. Відкрийте читання в заданому темпі знову.",
    "The source text changed. Reopen paced reading.": "Початковий текст змінився. Відкрийте читання в заданому темпі знову.",
    "The source text changed. The current selection was kept.": "Початковий текст змінився. Поточне виділення збережено.",
    "Unsaved reading copy": "Незбережена копія для читання",
    "Keep your reading edits before closing.": "Збережіть правки копії для читання перед закриттям.",
    "Save project and close": "Зберегти проєкт і закрити",
    "Keep recovery draft and close": "Зберегти чернетку для відновлення й закрити",
    "Keep editing": "Продовжити редагування",
    "Reading copy remains open because saving did not complete. {error}": "Копія для читання залишається відкритою, оскільки збереження не завершилося. {error}",
    "Recovery draft could not be saved. Your editor remains open: {error}": "Не вдалося зберегти чернетку для відновлення. Редактор залишається відкритим: {error}",
    "&Save project (Ctrl+S)": "Зберегти проєкт (Ctrl+S) (&S)",
    "Save &as (Ctrl+Shift+S)": "Зберегти як (Ctrl+Shift+S) (&A)",
    "&Undo revision (Ctrl+Z)": "Скасувати ревізію (Ctrl+Z) (&U)",
    "&Redo revision (Ctrl+Y)": "Повторити ревізію (Ctrl+Y) (&R)",
    "Earlier revision restored.": "Попередню ревізію відновлено.",
    "Later revision restored.": "Наступну ревізію відновлено.",
    "Normalize s&pacing": "Нормалізувати пробіли (&P)",
    "&Add pronunciation": "Додати вимову (&V)",
    "Pronunciation &dictionary": "Словник вимови (&D)",
    "Preview pro&nunciation": "Переглянути вимову (&N)",
    "&Find and replace": "Пошук і заміна (&F)",
    "Compare &original": "Порівняти з оригіналом (&O)",
    "&Export UTF-8 text": "Експортувати текст UTF-8 (&E)",
    "Save and open Audio S&tudio": "Зберегти й відкрити аудіостудію (&T)",
    "Save all open drafts": "Зберегти всі відкриті чернетки",
    "Import dictionary...": "Імпортувати словник...",
    "Export dictionary...": "Експортувати словник...",
    "Read current copy aloud...": "Читати поточну копію вголос...",
    "Review spelling...": "Перевірити правопис...",
    "Reader appearance...": "Вигляд читалки...",
    "Paced reading...": "Читання в заданому темпі...",
    "Prepare speech text...": "Підготувати текст для озвучення...",
    "Find in current copy (Ctrl+F)": "Знайти в поточній копії (Ctrl+F)",
    "Find next (F3)": "Знайти далі (F3)",
    "Cancel preview": "Скасувати перегляд",
    "C&lose": "Закрити (&L)",
    "Reading copies": "Копії для читання",
    "There are no saved reading copies or recovery drafts.": "Немає збережених копій для читання або чернеток для відновлення.",
    " — recovery draft available": " — доступна чернетка для відновлення",
    "Open reading copy": "Відкрити копію для читання",
    "Choose a reading project.": "Виберіть проєкт читання.",
    "Choose one reading project.": "Виберіть один проєкт читання.",
    "The reading project belongs to a different library. Open it in that library.": "Проєкт читання належить іншій бібліотеці. Відкрийте його в тій бібліотеці.",
    "Recover saved draft": "Відновити збережену чернетку",
    "Open last saved project": "Відкрити останній збережений проєкт",
    "Recover reading draft": "Відновити чернетку читання",
    "A recovery draft exists. Choose explicitly which text to open.": "Є чернетка для відновлення. Явно виберіть, який текст відкрити.",
    "Import UTF-8 text as a reading copy": "Імпорт тексту UTF-8 як копії для читання",
    "UTF-8 text files (*.txt)|*.txt|All files (*.*)|*.*": "Текстові файли UTF-8 (*.txt)|*.txt|Усі файли (*.*)|*.*",
    "Independent archived reading history.": "Незалежна архівована історія читання.",
    "Source edition {edition}, revision {revision}, {count} exact source positions.": "Видання джерела {edition}, ревізія {revision}, точних позицій у джерелі: {count}.",
    "Imported historical reading revision {selected}. {source} Complete compact history: {digest}. Edits remain derivatives; archived positions never grant quotation authority.": "Імпортована історична ревізія читання {selected}. {source} Повна компактна історія: {digest}. Правки залишаються похідними; архівовані позиції не надають права підтверджувати цитати.",
    "Reading copy imported from {path}. The original file stays unchanged. Edited text is not a verified quotation.": "Копію для читання імпортовано з {path}. Початковий файл залишається незмінним. Відредагований текст не є перевіреною цитатою.",
    "Independent reading copy; no authenticated library source is attached.": "Незалежна копія для читання; підтверджене джерело бібліотеки не прив’язане.",
    "Reading copy of source edition {edition}, revision {revision}, {kind} {index}. Edited text is not a verified quotation. The original source stays unchanged.": "Копія для читання з видання джерела {edition}, ревізія {revision}, {kind} {index}. Відредагований текст не є перевіреною цитатою. Початкове джерело залишається незмінним.",
    "physical page": "фізична сторінка",
    "logical segment": "логічний фрагмент",
    "All {count} open drafts saved.": "Усі відкриті чернетки збережено: {count}.",
    "No unsaved drafts. Completed changes are already stored.": "Незбережених чернеток немає. Завершені зміни вже збережено.",
    "{count} drafts saved. ": "Збережено чернеток: {count}. ",
    "Save All cancelled. ": "Команду «Зберегти все» скасовано. ",
    "No unsaved drafts remain.": "Незбережених чернеток не залишилося.",
    "Unsaved changes remain: ": "Залишилися незбережені зміни: ",
    "newer or unsaved edits are retained": "новіші або незбережені правки залишено",
    "open documents changed during final save verification": "відкриті документи змінилися під час завершальної перевірки збереження",
    "save completion was not confirmed": "завершення збереження не підтверджено",
    "save failed; draft retained": "збереження не вдалося; чернетку залишено",
    "the open document changed during saving": "відкритий документ змінився під час збереження",
}

_UK.update({
    'Original SHA256: {digest}': 'SHA256 оригіналу: {digest}',
    'Reading revision: {revision}': 'Ревізія копії для читання: {revision}',
    'Offsets are Unicode characters, starting from zero.': 'Зміщення вимірюються символами Unicode, починаючи з нуля.',
    'The reading copy is identical to the original text.': 'Копія для читання ідентична початковому тексту.',
    'Unchanged': 'Без змін',
    'Derived': 'Похідний фрагмент',
    '{kind}: original [{a}, {b}); reading copy [{c}, {d}).': '{kind}: оригінал [{a}, {b}); копія для читання [{c}, {d}).',
    'The derived range has no claim of exact source-word alignment.': 'Похідний діапазон не підтверджує точного послівного зіставлення з джерелом.',
})


def editor_translator(parent):
    return dialog_translator(parent, _UK)



def status_text(tr, message):
    """Translate known UI statuses while retaining an opaque diagnostic suffix."""
    prefix = 'Reading project saved. Original source unchanged.'
    warning = ' The recovery draft was retained: '
    if message.startswith(prefix + warning):
        return tr(prefix) + tr(' The recovery draft was retained: {error}',
                               error=message[len(prefix + warning):])
    return tr(message)


def provenance_text(project, tr):
    """Project identifiers and paths are inserted unchanged into display text."""
    if project.legacy_origin is not None:
        origin = project.legacy_origin
        anchor = origin.source_anchor
        source = (tr('Independent archived reading history.') if anchor is None else
                  tr('Source edition {edition}, revision {revision}, {count} exact source positions.',
                     edition=anchor.edition, revision=anchor.revision, count=len(anchor.positions)))
        return tr('Imported historical reading revision {selected}. {source} '
                  'Complete compact history: {digest}. '
                  'Edits remain derivatives; archived positions never grant quotation authority.',
                  selected=origin.selected_revision, source=source, digest=origin.archive_sha256)
    if project.source_location is None:
        if project.original_path is not None:
            return tr('Reading copy imported from {path}. '
                      'The original file stays unchanged. Edited text is not a verified quotation.',
                      path=project.original_path)
        return tr('Independent reading copy; no authenticated library source is attached.')
    where = project.source_location
    return tr('Reading copy of source edition {edition}, revision {revision}, '
              '{kind} {index}. Edited text is not a verified quotation. '
              'The original source stays unchanged.',
              edition=where.edition, revision=where.revision,
              kind=tr(where.kind.replace('_', ' ')), index=where.index)


def save_summary_text(summary, tr):
    """Project labels and unknown failure details remain opaque user data."""
    if summary.complete:
        return (tr('All {count} open drafts saved.', count=len(summary.saved)) if summary.saved else
                tr('No unsaved drafts. Completed changes are already stored.'))
    prefix = tr('{count} drafts saved. ', count=len(summary.saved))
    if summary.cancelled:
        prefix += tr('Save All cancelled. ')
    if not summary.remaining:
        return prefix + tr('No unsaved drafts remain.')
    return prefix + tr('Unsaved changes remain: ') + '; '.join(
        f'{label}: {status_text(tr, reason)}' for label, reason in summary.remaining)


def comparison_report(project, tr):
    """Format the canonical source spans; do not infer a second alignment."""
    from ..reader.narration import source_spans

    lines = [provenance_text(project, tr), tr('Original SHA256: {digest}', digest=project.original_sha256),
             tr('Reading revision: {revision}', revision=project.revisions[project.cursor].number),
             tr('Offsets are Unicode characters, starting from zero.')]
    if project.current_text == project.original_text and project.legacy_origin is None:
        lines.append(tr('The reading copy is identical to the original text.'))
    else:
        for kind, a, b, c, d in source_spans(project):
            lines.append(tr('{kind}: original [{a}, {b}); reading copy [{c}, {d}).',
                            kind=tr(kind.capitalize()), a=a, b=b, c=c, d=d))
        lines.append(tr('The derived range has no claim of exact source-word alignment.'))
    return '\n'.join(lines)
