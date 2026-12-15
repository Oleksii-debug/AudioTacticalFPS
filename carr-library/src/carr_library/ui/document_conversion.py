"""Accessible reading-file actions on the existing desktop job lifecycle."""
from pathlib import Path

from ..conversion import ConversionBudget, ConversionService, capabilities
from ..conversion.capabilities import CALIBRE_SUFFIXES, IMAGES, OFFICE_SUFFIXES
from ..extract.document_formats import file_dialog_wildcard, format_help_translations
from .studio_dialog_language import dialog_translator, accessible_caption


_HANDOFF_UK = {
    'Document conversion complete': 'Перетворення документів завершено',
    'Created {count} reading file(s). Originals and provenance reports are preserved.\n\n'
    'Choose a completed file to open an editable reading copy. Converted text is not verified for quotation. '
    'Keeping the files does not open or save a reading project.':
        'Створено файлів для читання: {count}. Оригінали та звіти про походження збережені.\n\n'
        'Виберіть готовий файл, щоб відкрити редаговану копію для читання. Перетворений текст не перевірений для цитування. '
        'Можна залишити файли без відкриття чи збереження проєкту читання.',
    'Completed reading files': 'Готові файли для читання',
    '&Open reading copy': 'Відкрити копію для читання (&O)',
    '&Keep files only': 'Залишити лише файли (&K)',
    'Checking completed reading text': 'Перевірка готового тексту для читання',
    'Converted files were kept. The reading copy could not open: {error}':
        'Перетворені файли збережені. Не вдалося відкрити копію для читання: {error}',
    'The library changed. Open the reading copy again.':
        'Бібліотека змінилася. Відкрийте копію для читання знову.',
    'Opening the reading copy was cancelled.': 'Відкриття копії для читання скасовано.',
    'Choose a completed reading document from this conversion.':
        'Виберіть готовий документ із цього перетворення.',
    'This completed document exceeds the reading-copy budget or has invalid provenance.':
        'Цей документ перевищує розмір копії для читання або має некоректні відомості про походження.',
    'The completed reading document and its report must remain together.':
        'Готовий документ для читання та його звіт мають залишатися разом.',
    'The completed reading document or its provenance report changed.':
        'Готовий документ для читання або його звіт про походження змінився.',
}


_CONVERSION_UK = {
    **_HANDOFF_UK,
    "Select installed Pandoc executable for sandboxed RTF reading": "Виберіть установлений виконуваний файл Pandoc для ізольованого читання RTF",
    "Local executable|*.exe;*|All files|*": "Локальний виконуваний файл|*.exe;*|Усі файли|*",
    "Select installed LibreOffice program/soffice executable": "Виберіть установлений виконуваний файл LibreOffice program/soffice",
    "LibreOffice program executable|soffice.exe;soffice.com;soffice|All files|*": "Виконуваний файл LibreOffice|soffice.exe;soffice.com;soffice|Усі файли|*",
    "Select installed Calibre ebook-convert executable": "Виберіть установлений виконуваний файл Calibre ebook-convert",
    "Calibre book converter|ebook-convert.exe;ebook-convert|All files|*": "Конвертер книжок Calibre|ebook-convert.exe;ebook-convert|Усі файли|*",
    "An operation is already running. Wait or choose Cancel current operation.": "Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».",
    "Document conversion cancelled; no new completed derivative was published.": "Перетворення документів скасовано; нову завершену похідну копію не опубліковано.",
    "Choose documents for new reading text": "Виберіть документи для нового тексту читання",
    "Selected legacy documents and raster images": "Вибрані документи старих форматів і растрові зображення",
    "Supported documents": "Підтримувані документи",
    "Choose at most 1,000 documents in one conversion batch.": "Виберіть не більше 1 000 документів на один пакет перетворення.",
    "Choose the folder for new reading files and provenance reports": "Виберіть папку для нових файлів читання та звітів про походження",
    "Choose an output folder outside the research library. Import a finished reading copy explicitly if needed.": "Виберіть вихідну папку за межами дослідницької бібліотеки. За потреби явно імпортуйте готову копію для читання.",
    "Document conversion could not start. {error}": "Не вдалося розпочати перетворення документів. {error}",
    "Created {count} reading file(s).": "Створено файлів для читання: {count}.",
    "Text is a reading derivative and remains unverified for quotation.": "Текст є похідною копією для читання й залишається неперевіреним для цитування.",
    "Original documents were preserved. Review each source-hash report for limitations.": "Оригінальні документи збережено. Перегляньте обмеження в кожному звіті з хешем джерела.",
    "Document conversion stopped: {error}": "Перетворення документів зупинено: {error}",
    "Already completed: {count} file/report pair(s) in {destination}": "Уже завершено пар файл/звіт: {count}, у папці {destination}",
    "No file/report pairs were confirmed complete in this batch.": "У цьому пакеті не підтверджено завершення жодної пари файл/звіт.",
}

_CONVERSION_FORMATS_UK = {
    **format_help_translations(),
    "Reading document formats": "Формати документів для читання",
    "Reading document conversion": "Перетворення документів для читання",
    "Create new UTF-8 text plus a source-hash provenance report. Original documents remain unchanged.": "Створюється новий текст UTF-8 і звіт про походження з хешем джерела. Оригінали залишаються незмінними.",
    "Logical positions and physical PDF pages are retained separately from printed pagination.": "Логічні позиції та фізичні сторінки PDF зберігаються окремо від друкованої нумерації.",
    "OCR and converted text require review before quotation; installed dependencies alone do not prove fidelity.": "OCR і перетворений текст потребують перевірки перед цитуванням; наявність залежностей сама по собі не підтверджує точність.",
    "No model, converter or remote content is downloaded.": "Моделі, конвертери та віддалений вміст не завантажуються.",
    "Explicit local tool/model selection required": "Потрібно явно вибрати локальний засіб або модель",
    "Reader dependencies present": "Залежності засобу читання наявні",
    "Unavailable": "Недоступно",
    "Required: {packages}": "Потрібно: {packages}",
    "Strict UTF-8 reading text; a UTF-8 BOM is omitted. Form-feed boundaries and other characters remain.": "Текст для читання у строгому UTF-8; позначку BOM UTF-8 пропущено. Межі розривів сторінок та інші символи зберігаються.",
    "Physical page order through the existing PDF/OCR reader. OCR is unverified; missing or failed OCR and mixed native/image pages need the existing reviewed import workflow.": "Порядок фізичних сторінок через наявний засіб читання PDF/OCR. OCR не перевірено; відсутній або невдалий OCR та змішані текстові й графічні сторінки потребують наявного процесу імпорту з перевіркою.",
    "Existing ordered body paragraphs and simple tables. Unsupported structures fail; no printed page numbers are invented.": "Абзаци основного тексту та прості таблиці в початковому порядку. Непідтримувані структури відхиляються; номери друкованих сторінок не вигадуються.",
    "Existing static XHTML/spine reader. Logical locations remain separate from printed pagination.": "Наявний засіб читання статичного XHTML у порядку spine. Логічні позиції залишаються окремими від друкованої нумерації.",
    "Select an installed compatible Pandoc executable explicitly. Only fixed RTF-to-plain-text arguments are used; no custom filters, templates, external resources or exact layout.": "Явно виберіть установлений сумісний виконуваний файл Pandoc. Використовуються лише фіксовані аргументи перетворення RTF на простий текст; без власних фільтрів, шаблонів, зовнішніх ресурсів і точного оформлення.",
    "Explicit OCR language/profile or verified model-pack selection is required. Every bounded image/TIFF frame becomes unverified reading text; printed pagination and exact layout are not invented.": "Потрібно явно вибрати мову або профіль OCR чи перевірений пакет моделей. Кожен кадр зображення/TIFF у межах обмежень стає неперевіреним текстом для читання; друкована нумерація й точне оформлення не вигадуються.",
    "Unprotected books only, fixed plain UTF-8 output and a private configuration. DjVu requires an existing text layer; PRC requires Mobipocket or PalmDoc. No recipes, custom plugins, DRM removal, new OCR, exact layout or printed pagination are supplied.": "Лише незахищені книжки, фіксований простий текст UTF-8 і приватна конфігурація. DjVu потребує наявного текстового шару; PRC — Mobipocket або PalmDoc. Рецепти, власні плагіни, зняття DRM, новий OCR, точне оформлення та друкована нумерація не надаються.",
    "Selected binary Word/PowerPoint/Excel, WordPerfect header family or PalmDoc TEXt/REAd PDB only. Fixed verified installed filters create ODF for the existing guarded reader; no macros, external-link updates, exact layout or printed pagination are admitted. Unsupported content remains an explicit error.": "Лише вибрані двійкові Word/PowerPoint/Excel, сімейство заголовків WordPerfect або PalmDoc TEXt/REAd PDB. Фіксовані перевірені встановлені фільтри створюють ODF для наявного захищеного засобу читання; макроси, оновлення зовнішніх посилань, точне оформлення та друкована нумерація не допускаються. Непідтримуваний вміст залишається явною помилкою.",
    "Use a separately reviewed conversion tool and import the resulting supported copy. No converter, model, decryption or DRM bypass is supplied.": "Скористайтеся окремо перевіреним засобом перетворення та імпортуйте отриману підтримувану копію. Конвертер, модель, розшифрування або обхід DRM не надаються.",
    "Budgets: 64 MiB input, 32 MiB reading text, 10,000 logical segments or 1,000 PDF pages/image frames per file; 20 million pixels per frame and 80 million per image file.": "Обмеження: 64 MiB вхідних даних, 32 MiB тексту для читання, 10 000 логічних сегментів або 1 000 сторінок PDF/кадрів зображення на файл; 20 мільйонів пікселів на кадр і 80 мільйонів на файл зображення.",
    "Each isolated worker has a 120-second default deadline. Cancel current operation also stops that worker.": "Кожен ізольований процес має стандартне обмеження часу 120 секунд. Скасування поточної операції також зупиняє цей процес.",
    "PDFs and images use the existing local OCR model chooser. Image OCR requires explicit selection and preserves image-frame boundaries. Unreadable or mixed native/image PDF pages require the reviewed import workflow.": "PDF і зображення використовують наявний локальний вибір моделі OCR. OCR зображень потребує явного вибору та зберігає межі кадрів. Нечитабельні або змішані текстові й графічні сторінки PDF потребують процесу імпорту з перевіркою.",
    "RTF requires explicit selection of an installed Pandoc executable. The worker checks its exact bytes and uses fixed --sandbox RTF-to-plain-text options.": "RTF потребує явного вибору встановленого виконуваного файла Pandoc. Процес перевіряє його точні байти й використовує фіксовані параметри --sandbox для перетворення RTF на простий текст.",
    "DOC/PPT/XLS, supported WordPerfect and PalmDoc PDB require selection of the actual installed LibreOffice program/soffice executable. Each worker uses a new profile with macros, active content and untrusted links disabled; converted ODF passes the existing reader checks.": "DOC/PPT/XLS, підтримувані WordPerfect і PalmDoc PDB потребують вибору фактично встановленого файла LibreOffice program/soffice. Кожен процес використовує новий профіль із вимкненими макросами, активним вмістом і недовіреними посиланнями; перетворений ODF проходить наявні перевірки читання.",
    "AZW/AZW3/CHM/DjVu/LIT/MOBI/PRC/TCR require an explicitly selected self-contained Calibre ebook-convert installation. A fresh private configuration excludes user plugins and recipes. Only unprotected documents are admitted; DjVu needs an existing text layer, with no new OCR.": "AZW/AZW3/CHM/DjVu/LIT/MOBI/PRC/TCR потребують явно вибраної самодостатньої інсталяції Calibre ebook-convert. Нова приватна конфігурація виключає користувацькі плагіни й рецепти. Допускаються лише незахищені документи; DjVu потребує наявного текстового шару, без нового OCR.",
    "A batch keeps already completed file/report pairs if a later input fails or is cancelled.": "Пакет зберігає вже завершені пари файл/звіт, якщо наступний вхідний документ спричиняє помилку або операцію скасовано.",
    "A report is the completion marker. A publication error is reported even if a moved file remains for inspection.": "Звіт є ознакою завершення. Помилка публікації повідомляється, навіть якщо переміщений файл залишився для перевірки.",
}


def completed_reading_project(result, *, cancelled=lambda: False):
    """Reuse the reading-copy owner without importing a derivative as evidence."""
    from ..conversion.service import read_completed_text
    from ..reader.narration import MAX_TEXT_BYTES, new_project
    text = read_completed_text(result, max_bytes=MAX_TEXT_BYTES, cancelled=cancelled)
    return new_project(text, title=result.report['source_name'][:200],
                       original_path=str(Path(result.path).absolute()))


def choose_completed_document(frame, results, *, on_ready=None):
    """A native explicit choice, including the option to keep files and finish."""
    import wx
    tr = dialog_translator(frame, _HANDOFF_UK)
    dialog = wx.SingleChoiceDialog(frame, tr(
        'Created {count} reading file(s). Originals and provenance reports are preserved.\n\n'
        'Choose a completed file to open an editable reading copy. Converted text is not verified for quotation. '
        'Keeping the files does not open or save a reading project.', count=len(results)),
        tr('Document conversion complete'), [str(result.path) for result in results])
    try:
        dialog.SetName(tr('Document conversion complete'))
        for control in dialog.GetChildren():
            if isinstance(control, wx.ListBox):
                control.SetName(tr('Completed reading files'))
            elif isinstance(control, wx.Button) and control.GetId() in (wx.ID_OK, wx.ID_CANCEL):
                label = tr('&Open reading copy' if control.GetId() == wx.ID_OK else '&Keep files only')
                control.SetLabel(label)
                control.SetName(accessible_caption(label))
        dialog.SetSelection(0)
        if on_ready is not None:
            wx.CallAfter(on_ready, dialog)
        return dialog.GetSelection() if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def open_completed_documents(frame, results, *, library, active,
                             on_ready=None, on_reader_ready=None):
    """Continue the same desktop job lifecycle into the existing reading editor."""
    from .narration_editor import open_narration_editor
    from ..reader.narration import NarrationStore
    from .productivity import NarrationActions
    actions = NarrationActions(frame)

    def guard():
        # A worker's diagnostic is translated only when the UI delivers it.
        actions._guard(library, active, lambda message: message)

    def check_cancelled():
        if frame.cancel_event.is_set():
            raise InterruptedError('Opening the reading copy was cancelled.')

    def failed(error):
        tr = dialog_translator(frame, _HANDOFF_UK)
        frame.report(tr('Converted files were kept. The reading copy could not open: {error}',
                        error=tr(str(error))))

    try:
        guard()
        selected = choose_completed_document(frame, results, on_ready=on_ready)
        if selected is None:
            return
        guard()
        if type(selected) is not int or not 0 <= selected < len(results):
            raise ValueError('Choose a completed reading document from this conversion.')
        result = results[selected]

        def prepare():
            guard()
            check_cancelled()
            project = completed_reading_project(result, cancelled=frame.cancel_event.is_set)
            guard()
            check_cancelled()
            return project

        def opened(project):
            guard()
            check_cancelled()
            open_narration_editor(frame, NarrationStore(library.root), project,
                guard=guard, on_ready=on_reader_ready)

        return frame.run_job('Checking completed reading text', prepare, done=opened, failed=failed)
    except Exception as error:
        failed(error)


def formats_text(frame=None):
    tr = dialog_translator(frame, _CONVERSION_FORMATS_UK)
    lines = [
        'Reading document conversion', '',
        'Create new UTF-8 text plus a source-hash provenance report. Original documents remain unchanged.',
        'Logical positions and physical PDF pages are retained separately from printed pagination.',
        'OCR and converted text require review before quotation; installed dependencies alone do not prove fidelity.',
        'No model, converter or remote content is downloaded.', '',
    ]
    lines = [tr(line) for line in lines]
    for row in capabilities():
        status = ('Explicit local tool/model selection required'
                  if row['qualification'] == 'explicit_selection_required'
                  else 'Reader dependencies present' if row['available'] else 'Unavailable')
        lines.extend((row['extension'] + ': ' + tr(status), tr(row['limitation'])))
        if row['missing']:
            lines.append(tr('Required: {packages}', packages=', '.join(row['missing'])))
        lines.append('')
    lines.extend(tr(line) for line in (
        'Budgets: 64 MiB input, 32 MiB reading text, 10,000 logical segments or 1,000 PDF pages/image frames per file; 20 million pixels per frame and 80 million per image file.',
        'Each isolated worker has a 120-second default deadline. Cancel current operation also stops that worker.',
        'PDFs and images use the existing local OCR model chooser. Image OCR requires explicit selection and preserves image-frame boundaries. Unreadable or mixed native/image PDF pages require the reviewed import workflow.',
        'RTF requires explicit selection of an installed Pandoc executable. The worker checks its exact bytes and uses fixed --sandbox RTF-to-plain-text options.',
        'DOC/PPT/XLS, supported WordPerfect and PalmDoc PDB require selection of the actual installed LibreOffice program/soffice executable. Each worker uses a new profile with macros, active content and untrusted links disabled; converted ODF passes the existing reader checks.',
        'AZW/AZW3/CHM/DjVu/LIT/MOBI/PRC/TCR require an explicitly selected self-contained Calibre ebook-convert installation. A fresh private configuration excludes user plugins and recipes. Only unprotected documents are admitted; DjVu needs an existing text layer, with no new OCR.',
        'A batch keeps already completed file/report pairs if a later input fails or is cancelled.',
        'A report is the completion marker. A publication error is reported even if a moved file remains for inspection.',
    ))
    return '\n'.join(lines)


def show_formats(frame):
    from .desktop_app import show_text
    tr = dialog_translator(frame, _CONVERSION_FORMATS_UK)
    show_text(frame, tr('Reading document formats'), formats_text(frame))


def _conversion_scope(frame):
    library = getattr(frame, 'library', None)
    return (library, getattr(library, 'root', None), getattr(frame, 'active', None),
            getattr(frame, 'cancel_event', None))


def _owns_conversion_scope(frame, scope):
    library, private_root, active, cancel_event = scope
    return (not getattr(frame, '_closing', False)
            and getattr(frame, 'library', None) is library
            and getattr(library, 'root', None) == private_root
            and getattr(frame, 'active', None) == active
            and getattr(frame, 'cancel_event', None) is cancel_event)


def _conversion_ready(frame, scope, tr, *, explain_busy=False):
    # A successor library or operation owns its own status messages. Only the
    # initial user action may explain an already-busy frame.
    if not _owns_conversion_scope(frame, scope):
        return False
    if getattr(frame, 'working', False) or getattr(frame, 'busy', False):
        if explain_busy:
            frame.report(tr('An operation is already running. Wait or choose Cancel current operation.'))
        return False
    return True


def _choose_conversion_executable(frame, title, wildcard):
    import wx
    tr = dialog_translator(frame, _CONVERSION_UK)
    scope = _conversion_scope(frame)
    if not _conversion_ready(frame, scope, tr, explain_busy=True):
        return None
    dialog = wx.FileDialog(frame, tr(title), wildcard=tr(wildcard),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if not _conversion_ready(frame, scope, tr):
            return None
        if dialog.ShowModal() != wx.ID_OK or not _conversion_ready(frame, scope, tr):
            return None
        selected = Path(dialog.GetPath())
    finally:
        dialog.Destroy()
    return selected if _conversion_ready(frame, scope, tr) else None


def choose_pandoc(frame):
    """Selecting a document never activates an executable from its contents."""
    return _choose_conversion_executable(frame,
        'Select installed Pandoc executable for sandboxed RTF reading',
        'Local executable|*.exe;*|All files|*')


def choose_office(frame):
    return _choose_conversion_executable(frame,
        'Select installed LibreOffice program/soffice executable',
        'LibreOffice program executable|soffice.exe;soffice.com;soffice|All files|*')


def choose_calibre(frame):
    return _choose_conversion_executable(frame,
        'Select installed Calibre ebook-convert executable',
        'Calibre book converter|ebook-convert.exe;ebook-convert|All files|*')


def convert_documents(frame):
    # A native modal loop can deliver another queued menu or keyboard event.
    if getattr(frame, '_document_conversion_modal_active', False):
        return
    frame._document_conversion_modal_active = True
    try:
        return _convert_documents(frame)
    finally:
        frame._document_conversion_modal_active = False


def _convert_documents(frame):
    import wx
    from .desktop_app import show_text
    from .ocr_options import choose_model_config, choose_ocr_config

    tr = dialog_translator(frame, _CONVERSION_UK)
    scope = _conversion_scope(frame)
    library, private_root, active, cancel_event = scope

    def current(*, explain_busy=False):
        return _conversion_ready(frame, scope, tr, explain_busy=explain_busy)

    if not current(explain_busy=True):
        return
    try:
        dialog = wx.FileDialog(frame, tr('Choose documents for new reading text'),
                               wildcard=(tr('Selected legacy documents and raster images') + '|*.azw;*.azw3;*.chm;*.djvu;*.lit;*.mobi;*.prc;*.tcr;*.doc;*.ppt;*.xls;*.wpd;*.pdb;*.rtf;*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.webp|'
                                         + file_dialog_wildcard().replace('Supported documents', tr('Supported documents'), 1)),
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE)
        try:
            if not current():
                return
            if dialog.ShowModal() != wx.ID_OK or not current():
                return
            sources = tuple(Path(value) for value in dialog.GetPaths())
        finally:
            dialog.Destroy()
        if not current() or not sources:
            return
        if len(sources) > ConversionBudget().max_files:
            frame.report(tr('Choose at most 1,000 documents in one conversion batch.'))
            return
        output_dialog = wx.DirDialog(frame, tr('Choose the folder for new reading files and provenance reports'))
        try:
            if not current():
                return
            if output_dialog.ShowModal() != wx.ID_OK or not current():
                return
            destination = Path(output_dialog.GetPath())
        finally:
            output_dialog.Destroy()
        if not current():
            return
        if library is not None and destination.resolve().is_relative_to(Path(private_root).resolve()):
            raise ValueError('Choose an output folder outside the research library. Import a finished reading copy explicitly if needed.')
        image_ocr = any(path.suffix.casefold() in IMAGES for path in sources)
        config = (choose_model_config(frame, preset_root=private_root)
                  if image_ocr else choose_ocr_config(frame, sources))
        if config is None or not current():
            return
        pandoc = None
        if any(path.suffix.casefold() == '.rtf' for path in sources):
            pandoc = choose_pandoc(frame)
            if pandoc is None or not current():
                return
        office = None
        if any(path.suffix.casefold() in OFFICE_SUFFIXES for path in sources):
            office = choose_office(frame)
            if office is None or not current():
                return
        calibre = None
        if any(path.suffix.casefold() in CALIBRE_SUFFIXES for path in sources):
            calibre = choose_calibre(frame)
            if calibre is None or not current():
                return
        converter = ConversionService(destination, input_roots=sources, ocr_config=config,
                                      pandoc=pandoc, image_ocr=image_ocr, office=office, calibre=calibre)
    except Exception as error:
        if current():
            translate = dialog_translator(frame, _CONVERSION_UK)
            frame.report(translate('Document conversion could not start. {error}', error=translate(str(error))))
        return

    completed = []

    def stopped():
        return cancel_event.is_set() or not _owns_conversion_scope(frame, scope)

    def operation():
        if not _owns_conversion_scope(frame, scope):
            raise InterruptedError('Document conversion cancelled; no new completed derivative was published.')
        options = {}
        if library is not None:
            from ..operations import ResourceBroker
            options['broker'] = ResourceBroker.for_app(private_root, cancelled=stopped)
        return converter.extract_many(sources, cancelled=stopped,
                                      progress=lambda number, result: completed.append(result), **options)

    def done(results):
        if not _owns_conversion_scope(frame, scope):
            return
        if results and library is not None:
            open_completed_documents(frame, results, library=library, active=active)
            return
        translate = dialog_translator(frame, _CONVERSION_UK)
        lines = [translate('Created {count} reading file(s).', count=len(results)), '',
                 translate('Text is a reading derivative and remains unverified for quotation.'),
                 translate('Original documents were preserved. Review each source-hash report for limitations.'), '']
        for result in results:
            lines.extend((str(result.path), str(result.report_path), ''))
        show_text(frame, translate('Document conversion complete'), '\n'.join(lines))

    def failed(error):
        if not _owns_conversion_scope(frame, scope):
            return
        translate = dialog_translator(frame, _CONVERSION_UK)
        summary = (translate('Already completed: {count} file/report pair(s) in {destination}',
                             count=len(completed), destination=destination) if completed else
                   translate('No file/report pairs were confirmed complete in this batch.'))
        frame.report(translate('Document conversion stopped: {error}', error=translate(str(error))) + '\n' + summary)

    # DesktopFrame owns the worker, Cancel event and close-safe callback guards.
    if current():
        frame.run_job('Converting reading documents', operation, done=done, failed=failed)


_BRAILLE_UK = {
    'An operation is already running. Wait or choose Cancel current operation.':
        'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».',
    'Open a library first.': 'Спочатку відкрийте бібліотеку.',
    'The library changed. Open Braille export again.':
        'Бібліотека змінилася. Відкрийте експорт шрифтом Брайля знову.',
    'Choose UTF-8 reading text for Braille export': 'Виберіть текст UTF-8 для експорту шрифтом Брайля',
    'UTF-8 text (*.txt)|*.txt': 'Текст UTF-8 (*.txt)|*.txt',
    'Choose an available Braille translation table.': 'Виберіть доступну таблицю перетворення шрифту Брайля.',
    'Choose a Braille translation table': 'Виберіть таблицю перетворення шрифту Брайля',
    'Choose the table for the language and grade of this text.':
        'Виберіть таблицю відповідно до мови тексту та ступеня скорочення.',
    'English, Unified English Braille, uncontracted': 'Англійська, UEB, без скорочень',
    'English, Unified English Braille, contracted': 'Англійська, UEB, зі скороченнями',
    'Slovenčina': 'Словацька',
    'Export Unicode Braille as UTF-8 text': 'Експорт шрифту Брайля Unicode як тексту UTF-8',
    'Braille text (*.txt)|*.txt': 'Текст шрифтом Брайля (*.txt)|*.txt',
    'Braille export could not start: {error}': 'Не вдалося розпочати експорт шрифтом Брайля: {error}',
    'Braille file picker cleanup also failed: {error}':
        'Також не вдалося закрити діалог вибору файла шрифту Брайля: {error}',
    'The original source file is immutable. Choose a separate reading-copy or project filename.':
        'Початковий файл джерела незмінний. Виберіть окреме ім’я файла копії для читання або проєкту.',
    'Choose an export destination outside the private library folder.':
        'Виберіть місце експорту поза приватною папкою бібліотеки.',
    'Unicode Braille exported to {path}.': 'Шрифт Брайля Unicode експортовано до {path}.',
    'Choose a Braille output format': 'Виберіть формат експорту шрифтом Брайля',
    'Choose Unicode text or six-dot BRF. BRF keeps line breaks and refuses lines wider than the selected page.':
        'Виберіть текст Unicode або шестикрапковий BRF. BRF зберігає переноси рядків і відхиляє рядки, ширші за вибрану сторінку.',
    'Unicode Braille (UTF-8 text)': 'Шрифт Брайля Unicode (текст UTF-8)',
    'Six-dot BRF (North American Braille ASCII)': 'Шестикрапковий BRF (північноамериканський Braille ASCII)',
    'Choose Unicode Braille or six-dot BRF output.': 'Виберіть шрифт Брайля Unicode або шестикрапковий BRF.',
    'BRF page layout': 'Розміри сторінки BRF',
    'Cells per line (1–255; lines are not wrapped)': 'Клітинок у рядку (1–255; рядки не переносяться автоматично)',
    'Lines per page (1–100)': 'Рядків на сторінці (1–100)',
    'Enter whole numbers for the BRF page dimensions.': 'Введіть цілі числа для розмірів сторінки BRF.',
    'BRF cells per line must be an integer from 1 to 255.': 'Кількість клітинок у рядку BRF має бути цілим числом від 1 до 255.',
    'BRF lines per page must be an integer from 1 to 100.': 'Кількість рядків на сторінці BRF має бути цілим числом від 1 до 100.',
    'BRF layout settings require BRF output.': 'Параметри сторінки BRF потребують експорту у форматі BRF.',
    'BRF requires bounded nonempty translated Braille cells.': 'BRF потребує непорожнього перекладеного тексту шрифтом Брайля в межах обмеження розміру.',
    'BRF accepts only translated Braille cells and LF line breaks.': 'BRF приймає лише перекладені клітинки шрифту Брайля та переноси рядків LF.',
    'BRF line {line} contains a cell outside six-dot Braille. Choose Unicode Braille.':
        'Рядок BRF {line} містить клітинку поза шестикрапковим шрифтом Брайля. Виберіть шрифт Брайля Unicode.',
    'BRF line {line} has {cells} cells; the selected width is {width}. Reflow the source or choose Unicode Braille.':
        'Рядок BRF {line} містить {cells} клітинок; вибрана ширина — {width}. Змініть переноси в джерелі або виберіть шрифт Брайля Unicode.',
    'BRF export exceeded its output size limit.': 'Експорт BRF перевищив обмеження розміру результату.',
    'Export six-dot BRF': 'Експорт шестикрапкового BRF',
    'BRF files (*.brf)|*.brf': 'Файли BRF (*.brf)|*.brf',
    'Six-dot BRF exported to {path}: {cells} cells per line, {lines} lines per page.':
        'Шестикрапковий BRF експортовано до {path}: {cells} клітинок у рядку, {lines} рядків на сторінці.',
    'Translating reading text to Unicode Braille locally': 'Локальне перетворення тексту читання на шрифт Брайля Unicode',
    'Translating reading text to six-dot BRF locally': 'Локальне перетворення тексту читання на шестикрапковий BRF',
    'Braille export failed: {error}': 'Не вдалося експортувати шрифт Брайля: {error}',
}


def export_braille(frame):
    # Native modal loops can dispatch an already queued menu/shortcut event.
    if getattr(frame, '_braille_export_modal_active', False):
        return
    frame._braille_export_modal_active = True
    try:
        return _export_braille(frame)
    finally:
        frame._braille_export_modal_active = False


def _export_braille(frame):
    import wx
    from ..reader.braille_export import (
        TABLES, BRF_CELLS_PER_LINE, BRF_LINES_PER_PAGE, BrailleFormatError,
        export_reading_file, validate_brf_layout,
    )
    from ..reader.narration import protect_original_path
    from .export_destination import approve_export_destination
    from .research_actions import NativeDialogs
    from .studio_dialog_language import dialog_translator

    tr = dialog_translator(frame, _BRAILLE_UK)
    library = getattr(frame, 'library', None)
    private_root = getattr(library, 'root', None)

    def current():
        if getattr(frame, '_closing', False):
            return False
        if getattr(frame, 'working', False) or getattr(frame, 'busy', False):
            frame.report(tr('An operation is already running. Wait or choose Cancel current operation.'))
            return False
        if library is None or private_root is None:
            frame.report(tr('Open a library first.'))
            return False
        if frame.library is not library or library.root != private_root:
            frame.report(tr('The library changed. Open Braille export again.'))
            return False
        return True

    picker_cleanup_detail = None

    def picker_path(dialog):
        nonlocal picker_cleanup_detail
        primary = None
        try:
            # Construction and the nested modal loop may dispatch a close or
            # library switch. Do not show or read a revoked native picker.
            if not current():
                return None
            if dialog.ShowModal() != wx.ID_OK or not current():
                return None
            return Path(dialog.GetPath())
        except BaseException as exc:
            primary = exc
            raise
        finally:
            try:
                dialog.Destroy()
            except Exception as cleanup:
                if primary is None:
                    raise
                picker_cleanup_detail = str(cleanup)
                primary.add_note('Braille file picker cleanup also failed: ' + picker_cleanup_detail)

    if not current():
        return
    try:
        source_dialog = wx.FileDialog(frame, tr('Choose UTF-8 reading text for Braille export'),
            wildcard=tr('UTF-8 text (*.txt)|*.txt'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        source = picker_path(source_dialog)
        if source is None or not current():
            return

        index = NativeDialogs().choose(frame, tr('Choose a Braille translation table'),
            tr('Choose the table for the language and grade of this text.'),
            tuple(tr(label) for _, label in TABLES))
        if index is None or not current():
            return
        if type(index) is not int or not 0 <= index < len(TABLES):
            raise ValueError(tr('Choose an available Braille translation table.'))
        table = TABLES[index][0]
        output_index = NativeDialogs().choose(frame, tr('Choose a Braille output format'),
            tr('Choose Unicode text or six-dot BRF. BRF keeps line breaks and refuses lines wider than the selected page.'),
            (tr('Unicode Braille (UTF-8 text)'), tr('Six-dot BRF (North American Braille ASCII)')))
        if output_index is None or not current():
            return
        if type(output_index) is not int or output_index not in (0, 1):
            raise ValueError(tr('Choose Unicode Braille or six-dot BRF output.'))
        output_format = ('unicode', 'brf')[output_index]
        cells, lines = BRF_CELLS_PER_LINE, BRF_LINES_PER_PAGE
        if output_format == 'brf':
            dimensions = NativeDialogs().fields(frame, tr('BRF page layout'), (
                ('cells', tr('Cells per line (1–255; lines are not wrapped)'), str(cells), False),
                ('lines', tr('Lines per page (1–100)'), str(lines), False),
            ))
            if dimensions is None or not current():
                return
            try:
                cells, lines = int(dimensions['cells']), int(dimensions['lines'])
            except (TypeError, ValueError):
                raise ValueError(tr('Enter whole numbers for the BRF page dimensions.')) from None
            validate_brf_layout(cells, lines)
        title, suffix, wildcard = (
            ('Export Unicode Braille as UTF-8 text', '.braille.txt', 'Braille text (*.txt)|*.txt')
            if output_format == 'unicode' else ('Export six-dot BRF', '.brf', 'BRF files (*.brf)|*.brf')
        )
        target_dialog = wx.FileDialog(frame, tr(title),
            defaultFile=source.stem + suffix, wildcard=tr(wildcard), style=wx.FD_SAVE)
        target = picker_path(target_dialog)
        if target is None or not current():
            return
        protect_original_path(str(source), target)
        approval = approve_export_destination(frame, target, private_root=private_root)
    except (OSError, ValueError, RuntimeError) as exc:
        if current():
            detail = tr(exc.message, **exc.values) if isinstance(exc, BrailleFormatError) else tr(str(exc))
            if picker_cleanup_detail is not None:
                detail += ' ' + tr('Braille file picker cleanup also failed: {error}', error=picker_cleanup_detail)
            frame.report(tr('Braille export could not start: {error}', error=detail))
        return
    if approval is None or not current():
        return

    def stopped():
        return (frame.cancel_event.is_set() or getattr(frame, '_closing', False)
                or frame.library is not library or library.root != private_root)

    def operation():
        return export_reading_file(source, target, table=table, private_root=private_root,
            cancelled=stopped, approval=approval, output_format=output_format,
            cells_per_line=cells, lines_per_page=lines)

    def done(result):
        from ..research.export_file import export_completion
        message = (tr('Unicode Braille exported to {path}.', path=result.path) if output_format == 'unicode' else
            tr('Six-dot BRF exported to {path}: {cells} cells per line, {lines} lines per page.',
               path=result.path, cells=cells, lines=lines))
        frame.report(export_completion(message, result))

    def failed(error):
        detail = tr(error.message, **error.values) if isinstance(error, BrailleFormatError) else str(error)
        frame.report(tr('Braille export failed: {error}', error=detail))

    title = ('Translating reading text to Unicode Braille locally' if output_format == 'unicode'
             else 'Translating reading text to six-dot BRF locally')
    frame.run_job(tr(title), operation, done=done, failed=failed)


def install_conversion_actions(frame):
    if getattr(frame, '_carr_conversion_actions_installed', False):
        return
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command

    bar = frame.GetMenuBar()
    if bar is None:
        raise ValueError('Install the native menu bar before document actions.')
    menu = None
    for index in range(bar.GetMenuCount()):
        if bar.GetMenuLabel(index).replace('&', '') in ('Documents', 'Tools'):
            menu = bar.GetMenu(index)
            if bar.GetMenuLabel(index) == 'Documents':
                bar.SetMenuLabel(index, 'Do&cuments')
            break
    if menu is None:
        menu = wx.Menu()
        bar.Append(menu, 'Do&cuments')
    elif menu.GetMenuItems():
        menu.AppendSeparator()
    for command, label, handler in (
        ('conversion.documents', 'Convert documents to reading text...', convert_documents),
        ('conversion.formats', 'Reading conversion formats and limits...', show_formats),
        ('conversion.braille', 'Export UTF-8 text to Braille...', export_braille),
    ):
        item = menu.Append(wx.ID_ANY, label)
        frame.Bind(wx.EVT_MENU, lambda event, operation=handler: operation(frame), item)
        register_menu_command(frame, CommandSpec(command, label.rstrip('.'), 'main'), item)
    frame._carr_conversion_actions_installed = True
