"""Translate native desktop captions while preserving command IDs and shortcuts."""

UI_LANGUAGES = ('en', 'uk')

_MENU_UK = {
    'File': 'Файл (&F)',
    'Library': 'Бібліотека (&L)',
    'Research': 'Дослідження (&R)',
    'Bibliography': 'Бібліографія (&B)',
    'Academic': 'Академічна бібліотека (&A)',
    'Help': 'Довідка (&H)',
    'Source': 'Джерело (&S)',
    'Reading': 'Читання (&D)',
    'Audio': 'Аудіо (&U)',
    'Settings': 'Підключення (&E)',
    'Tools': 'Інструменти (&T)',
    'Options': 'Параметри (&O)',
    'Languages': 'Мови (&G)',
    'Documents': 'Документи (&C)',
}

_ACTION_UK = {
    "Set up local research model...": "Налаштувати локальну дослідницьку модель...",
    "Start local research model...": "Запустити локальну дослідницьку модель...",
    "Answer or summarize saved evidence...": "Відповідь або підсумок за збереженими доказами...",
    'Rename or describe library': 'Перейменувати бібліотеку або змінити опис',
    'Resume interrupted import': 'Продовжити перерваний імпорт',
    'Edit selected book metadata': 'Редагувати метадані вибраної книжки',
    'Edit selected evidence tags': 'Редагувати мітки вибраного джерельного свідчення',
    'Save current changes': 'Зберегти поточні зміни',
    'Save all changes': 'Зберегти всі зміни',
    'New reading copy...': 'Нова копія для читання...',
    'Import text as a reading copy...': 'Імпортувати текст як копію для читання...',
    'Read clipboard as a reading copy...': 'Відкрити текст із буфера обміну як копію для читання...',
    'Open saved reading copy...': 'Відкрити збережену копію для читання...',
    'New library': 'Нова бібліотека',
    'Open existing library folder': 'Відкрити папку наявної бібліотеки',
    'Rename or describe library...': 'Перейменувати бібліотеку або змінити опис...',
    'Archive library': 'Архівувати бібліотеку',
    'Restore archived library': 'Відновити архівовану бібліотеку',
    'Import books': 'Імпортувати книжки',
    'Import Center: files, folders and queues': 'Центр імпорту — файли, папки й черги',
    'OCR language models: Fast and Best...': 'Мовні моделі OCR Fast і Best...',
    'Resume interrupted import...': 'Продовжити перерваний імпорт...',
    'Review pending imported page': 'Перевірити імпортовану сторінку',
    'Add original text': 'Додати оригінальний текст',
    'Edit selected book metadata...': 'Редагувати метадані вибраної книжки...',
    'Library tools': 'Інструменти бібліотеки',
    'Back up all libraries': 'Створити резервну копію всіх бібліотек',
    'Restore backup to a new folder': 'Відновити резервну копію в нову папку',
    'Exit': 'Вийти',
    'Read EPUB book': 'Читати книжку EPUB',
    'Read electronic book contents': 'Читати зміст електронної книжки',
    'Read synchronized EPUB or DAISY...': 'Читати синхронізований EPUB або DAISY...',
    'Portable snapshots and transfer…': 'Переносні знімки й перенесення…',
    'Incremental backup repository...': 'Сховище інкрементних резервних копій...',
    'Merge verified backups...': 'Об’єднати перевірені резервні копії...',
    'Export active topic': 'Експортувати активну тему',
    'Search saved research': 'Шукати у збережених дослідженнях',
    'Search selected edition': 'Шукати у вибраному виданні',
    'Build advanced query': 'Створити розширений запит',
    'Edit tags for selected evidence...': 'Редагувати мітки вибраного джерельного свідчення...',
    'Save a topic search': 'Зберегти запит для теми',
    'Run a saved topic search': 'Запустити збережений запит для теми',
    'Refresh libraries and topics': 'Оновити бібліотеки й теми',
    'View tags for selected evidence...': 'Переглянути мітки вибраного джерельного свідчення...',
    'Find evidence by tag...': 'Знайти джерельні свідчення за міткою...',
    'Export topic and subtopics': 'Експортувати тему й підтеми',
    'Library overview...': 'Огляд бібліотеки...',
    'Source metadata and indexing checklist...': 'Перевірити метадані й індексацію джерела...',
    'Export source comparison matrix...': 'Експортувати таблицю порівняння джерел...',
    'Research Search Center...': 'Центр пошуку для досліджень...',
    'Manage saved topic searches…': 'Керувати збереженими запитами для тем…',
    'Review reference metadata for selected book': 'Перевірити бібліографічні дані вибраної книжки',
    'Export library or collection bibliography': 'Експортувати бібліографію бібліотеки або колекції',
    'Academic library...': 'Академічна бібліотека...',
    'DOI or ISBN lookup and open-access sources...': 'Пошук за DOI або ISBN і джерела у відкритому доступі...',
    'Add selected book to academic library': 'Додати вибрану книжку до академічної бібліотеки',
    'Compare sources in active topic': 'Порівняти джерела активної теми',
    'Export research outline with subtopics': 'Експортувати план дослідження з підтемами',
    'Import bibliographic metadata from RIS': 'Імпортувати бібліографічні дані з RIS',
    'Check catalog quality': 'Перевірити якість каталогу',
    'Keyboard guide': 'Посібник з керування клавіатурою',
    'Document formats': 'Формати документів',
    'Check this installation': 'Перевірити встановлену програму',
    'License and signed updates': 'Ліцензія й підписані оновлення',
    'PDF renderer credits': 'Авторство компонентів PDF',
    'Current operation progress': 'Перебіг поточної операції',
    'Progress feedback settings...': 'Налаштування повідомлень про перебіг...',
    'Review selected PDF page...': 'Перевірити вибрану сторінку PDF...',
    'Revoke selected PDF page review...': 'Відкликати перевірку вибраної сторінки PDF...',
    'Read selected book...': 'Читати вибрану книжку...',
    'Export reading positions and bookmarks...': 'Експортувати позиції читання й закладки...',
    'Import reading positions and bookmarks...': 'Імпортувати позиції читання й закладки...',
    'New editable reading copy...': 'Нова редагована копія для читання...',
    'Open Audio Studio...': 'Відкрити аудіостудію...',
    'Prepare selected book for narration...': 'Підготувати вибрану книжку до озвучення...',
    'Review multiple books for audio...': 'Підготувати кілька книжок до озвучення...',
    'Record microphone and manage saved inputs...': 'Записати з мікрофона й керувати збереженими записами...',
    'Languages and capability evidence...': 'Мови й підтверджені можливості...',
    'AI and API connections...': 'Підключення ШІ та API...',
    'Local assistant...': 'Локальний помічник...',
    'Translate selected text...': 'Перекласти вибраний текст...',
    'Convert documents to reading text...': 'Перетворити документи на текст для читання...',
    'Reading conversion formats and limits...': 'Формати й обмеження перетворення для читання...',
    'Export UTF-8 text to Braille...': 'Експортувати текст UTF-8 шрифтом Брайля...',
    'Audio and video conversion...': 'Перетворення аудіо й відео...',
    'Review audio metadata and cover...': 'Теги й обкладинка аудіофайла...',
    'Local speech transcription...': 'Локальна транскрипція мовлення...',
    'Local engine profiles...': 'Профілі локальних рушіїв...',
    'Set up Ukrainian voices...': 'Налаштувати українські голоси...',
    'Set up local audio...': 'Налаштувати локальне аудіо...',
    'Set up local model...': 'Налаштувати локальну модель...',
    'Start local model...': 'Запустити локальну модель...',
    'Set up local translator...': 'Налаштувати локальний перекладач...',
    'Start local translator...': 'Запустити локальний перекладач...',
    'Set up CPU voice cloning...': 'Налаштувати клонування голосу на CPU...',
    'Tasks and resources...': 'Завдання й ресурси...',
    'Import earlier reading-copy history...': 'Імпортувати попередню історію копій для читання...',
    'Open retained reading-copy history...': 'Відкрити збережену історію копій для читання...',
    'Find a command...': 'Знайти команду...',
    'Keyboard shortcuts...': 'Клавіатурні скорочення...',
    'Interface language...': 'Мова інтерфейсу...',
}


def _menu_entries(menu):
    for item in menu.GetMenuItems():
        if item.IsSeparator():
            continue
        yield item
        submenu = item.GetSubMenu()
        if submenu is not None:
            yield from _menu_entries(submenu)


def _same_native(left, right):
    try:
        return left == right
    except RuntimeError:
        return False


def capture_menu_labels(bar):
    """Capture canonical captions and native identities, not positional indices."""
    snapshots = []
    for index in range(bar.GetMenuCount()):
        menu = bar.GetMenu(index)
        items = tuple((item, item.GetId(), item.GetItemLabel().split('\t', 1)[0])
                      for item in _menu_entries(menu))
        snapshots.append((menu, bar.GetMenuLabel(index), items))
    return tuple(snapshots)


def refresh_menu_labels(bar, previous):
    """Admit new native menus while retaining live canonical captions.

    Call before applying a language. New modules must create canonical English
    captions; unknown captions are preserved verbatim. Existing Ukrainian
    captions and rendered accelerators must never become the English source.
    Removed native wrappers are discarded and reused numeric IDs do not inherit
    the old caption. Conflicting previous captions remain ambiguous instead of being overwritten.
    """
    originals = {}
    for _, _, items in previous:
        for item, identifier, original in items:
            originals.setdefault(identifier, []).append((item, original))
    snapshots = []
    for menu, title, items in capture_menu_labels(bar):
        titles = list(dict.fromkeys(old for captured, old, _ in previous
                                   if _same_native(menu, captured))) or [title]
        refreshed = []
        for item, identifier, caption in items:
            captions = [old for captured, old in originals.get(identifier, ())
                        if _same_native(item, captured)]
            # Preserve conflicting originals so repeated refreshes also fail closed.
            refreshed.extend((item, identifier, old) for old in
                             dict.fromkeys(captions or [caption]))
        # Conflicting titles must stay ambiguous without duplicating item records.
        snapshots.extend((menu, old, tuple(refreshed) if i == 0 else ())
                         for i, old in enumerate(titles))
    return tuple(snapshots)


def localized_action_caption(original):
    """Translate a known caption while retaining its native access key.

    wx uses a single ampersand for an access key and a doubled ampersand
    for a literal one. Keep unknown captions unchanged; their original
    mnemonic and spelling are still the authority.
    """
    plain = []
    mnemonic = None
    index = 0
    while index < len(original):
        char = original[index]
        if char == '&' and index + 1 < len(original):
            following = original[index + 1]
            if following == '&':
                plain.append('&')
                index += 2
                continue
            if mnemonic is None:
                mnemonic = following
            index += 1
            continue
        plain.append(char)
        index += 1
    key = ''.join(plain)
    translated = _ACTION_UK.get(key)
    if translated is None:
        return original
    if mnemonic is not None:
        translated += f' (&{mnemonic.upper()})'
    return translated


def apply_menu_language(bar, keyboard, labels, language):
    if language not in UI_LANGUAGES:
        raise ValueError('Choose English or Ukrainian for the desktop interface.')
    # IDs accelerate lookup only. Native identity is required before mutation;
    # old wrappers can be destroyed and numeric IDs can be reused.
    originals = {}
    for _, _, items in labels:
        for item, identifier, original in items:
            originals.setdefault(identifier, []).append((item, original))
    bindings = {}
    for binding in keyboard.bindings.values():
        try:
            identifier = binding.item.GetId()
        except RuntimeError:
            continue
        bindings.setdefault(identifier, []).append(binding)
    for index in range(bar.GetMenuCount()):
        menu = bar.GetMenu(index)
        titles = [title for captured, title, _ in labels if _same_native(menu, captured)]
        if len(titles) == 1:
            title = titles[0]
            caption = _MENU_UK.get(title.replace('&', ''), title) if language == 'uk' else title
            if bar.GetMenuLabel(index) != caption:
                bar.SetMenuLabel(index, caption)
        for item in _menu_entries(menu):
            identifier = item.GetId()
            captions = [original for captured, original in originals.get(identifier, ())
                        if _same_native(item, captured)]
            if len(captions) != 1:
                continue
            original = captions[0]
            caption = localized_action_caption(original) if language == 'uk' else original
            old_caption, marker, shortcut = item.GetItemLabel().partition('\t')
            if old_caption != caption:
                item.SetItemLabel(caption + marker + shortcut)
            for binding in bindings.get(identifier, ()):
                if _same_native(item, binding.item):
                    binding.caption = caption
