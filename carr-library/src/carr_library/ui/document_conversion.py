"""Accessible reading-file actions on the existing desktop job lifecycle."""
from pathlib import Path

from ..conversion import ConversionBudget, ConversionService, capabilities
from ..conversion.capabilities import CALIBRE_SUFFIXES, IMAGES, OFFICE_SUFFIXES
from ..extract.document_formats import file_dialog_wildcard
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
    tr = dialog_translator(frame, _HANDOFF_UK)
    actions = NarrationActions(frame)

    def guard():
        actions._guard(library, active)

    def check_cancelled():
        if frame.cancel_event.is_set():
            raise InterruptedError('Opening the reading copy was cancelled.')

    def failed(error):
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

        return frame.run_job(tr('Checking completed reading text'), prepare, done=opened, failed=failed)
    except Exception as error:
        failed(error)


def formats_text():
    lines = [
        'Reading document conversion', '',
        'Create new UTF-8 text plus a source-hash provenance report. Original documents remain unchanged.',
        'Logical positions and physical PDF pages are retained separately from printed pagination.',
        'OCR and converted text require review before quotation; installed dependencies alone do not prove fidelity.',
        'No model, converter or remote content is downloaded.', '',
    ]
    for row in capabilities():
        status = ('Explicit local tool/model selection required'
                  if row['qualification'] == 'explicit_selection_required'
                  else 'Reader dependencies present' if row['available'] else 'Unavailable')
        lines.extend((row['extension'] + ': ' + status, row['limitation']))
        if row['missing']:
            lines.append('Required: ' + ', '.join(row['missing']))
        lines.append('')
    lines.extend((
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
    show_text(frame, 'Reading document formats', formats_text())


def choose_pandoc(frame):
    """Selecting a document never activates an executable from its contents."""
    import wx
    tr = dialog_translator(frame, _CONVERSION_UK)
    dialog = wx.FileDialog(frame, tr('Select installed Pandoc executable for sandboxed RTF reading'),
        wildcard=tr('Local executable|*.exe;*|All files|*'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())
    finally:
        dialog.Destroy()


def choose_office(frame):
    import wx
    tr = dialog_translator(frame, _CONVERSION_UK)
    dialog = wx.FileDialog(frame, tr('Select installed LibreOffice program/soffice executable'),
        wildcard=tr('LibreOffice program executable|soffice.exe;soffice.com;soffice|All files|*'),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())
    finally:
        dialog.Destroy()


def choose_calibre(frame):
    import wx
    tr = dialog_translator(frame, _CONVERSION_UK)
    dialog = wx.FileDialog(frame, tr('Select installed Calibre ebook-convert executable'),
        wildcard=tr('Calibre book converter|ebook-convert.exe;ebook-convert|All files|*'),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())
    finally:
        dialog.Destroy()


def convert_documents(frame):
    import wx
    from .desktop_app import show_text
    from .ocr_options import choose_model_config, choose_ocr_config

    tr = dialog_translator(frame, _CONVERSION_UK)
    if getattr(frame, '_closing', False):
        return
    if getattr(frame, 'working', False):
        frame.report(tr('An operation is already running. Wait or choose Cancel current operation.'))
        return
    dialog = wx.FileDialog(frame, tr('Choose documents for new reading text'),
                           wildcard=(tr('Selected legacy documents and raster images') + '|*.azw;*.azw3;*.chm;*.djvu;*.lit;*.mobi;*.prc;*.tcr;*.doc;*.ppt;*.xls;*.wpd;*.pdb;*.rtf;*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.webp|'
                                     + file_dialog_wildcard().replace('Supported documents', tr('Supported documents'), 1)),
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return
        sources = tuple(Path(value) for value in dialog.GetPaths())
    finally:
        dialog.Destroy()
    if not sources:
        return
    if len(sources) > ConversionBudget().max_files:
        frame.report(tr('Choose at most 1,000 documents in one conversion batch.'))
        return
    output_dialog = wx.DirDialog(frame, tr('Choose the folder for new reading files and provenance reports'))
    try:
        if output_dialog.ShowModal() != wx.ID_OK:
            return
        destination = Path(output_dialog.GetPath())
    finally:
        output_dialog.Destroy()
    try:
        library = getattr(frame, 'library', None)
        active = getattr(frame, 'active', None)
        if library is not None and destination.resolve().is_relative_to(Path(library.root).resolve()):
            raise ValueError('Choose an output folder outside the research library. Import a finished reading copy explicitly if needed.')
        image_ocr = any(path.suffix.casefold() in IMAGES for path in sources)
        config = (choose_model_config(frame, preset_root=getattr(library, 'root', None))
                  if image_ocr else choose_ocr_config(frame, sources))
        if config is None:
            return
        pandoc = None
        if any(path.suffix.casefold() == '.rtf' for path in sources):
            pandoc = choose_pandoc(frame)
            if pandoc is None:
                return
        office = None
        if any(path.suffix.casefold() in OFFICE_SUFFIXES for path in sources):
            office = choose_office(frame)
            if office is None:
                return
        calibre = None
        if any(path.suffix.casefold() in CALIBRE_SUFFIXES for path in sources):
            calibre = choose_calibre(frame)
            if calibre is None:
                return
        converter = ConversionService(destination, input_roots=sources, ocr_config=config,
                                      pandoc=pandoc, image_ocr=image_ocr, office=office, calibre=calibre)
    except Exception as error:
        translate = dialog_translator(frame, _CONVERSION_UK)
        frame.report(translate('Document conversion could not start. {error}', error=translate(str(error))))
        return

    completed = []

    def operation():
        options = {}
        if library is not None:
            from ..operations import ResourceBroker
            options['broker'] = ResourceBroker.for_app(library.root, cancelled=frame.cancel_event.is_set)
        return converter.extract_many(sources, cancelled=frame.cancel_event.is_set,
                                      progress=lambda number, result: completed.append(result), **options)

    def done(results):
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
        translate = dialog_translator(frame, _CONVERSION_UK)
        summary = (translate('Already completed: {count} file/report pair(s) in {destination}',
                             count=len(completed), destination=destination) if completed else
                   translate('No file/report pairs were confirmed complete in this batch.'))
        frame.report(translate('Document conversion stopped: {error}', error=translate(str(error))) + '\n' + summary)

    # DesktopFrame owns the worker, Cancel event and close-safe callback guards.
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
    'Unicode Braille exported to {path}.': 'Шрифт Брайля Unicode експортовано до {path}.',
}


def export_braille(frame):
    import wx
    from ..reader.braille_export import TABLES, export_reading_file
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

    if not current():
        return
    source_dialog = wx.FileDialog(frame, tr('Choose UTF-8 reading text for Braille export'),
        wildcard=tr('UTF-8 text (*.txt)|*.txt'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if source_dialog.ShowModal() != wx.ID_OK:
            return
        source = Path(source_dialog.GetPath())
    finally:
        source_dialog.Destroy()
    if not current():
        return

    try:
        index = NativeDialogs().choose(frame, tr('Choose a Braille translation table'),
            tr('Choose the table for the language and grade of this text.'),
            tuple(tr(label) for _, label in TABLES))
        if index is None or not current():
            return
        if type(index) is not int or not 0 <= index < len(TABLES):
            raise ValueError(tr('Choose an available Braille translation table.'))
        table = TABLES[index][0]
        target_dialog = wx.FileDialog(frame, tr('Export Unicode Braille as UTF-8 text'),
            defaultFile=source.stem + '.braille.txt', wildcard=tr('Braille text (*.txt)|*.txt'), style=wx.FD_SAVE)
        try:
            if target_dialog.ShowModal() != wx.ID_OK:
                return
            target = Path(target_dialog.GetPath())
        finally:
            target_dialog.Destroy()
        if not current():
            return
        protect_original_path(str(source), target)
        approval = approve_export_destination(frame, target, private_root=private_root)
    except (OSError, ValueError) as exc:
        if current():
            frame.report(tr('Braille export could not start: {error}', error=exc))
        return
    if approval is None or not current():
        return

    def stopped():
        return (frame.cancel_event.is_set() or getattr(frame, '_closing', False)
                or frame.library is not library or library.root != private_root)

    def operation():
        return export_reading_file(source, target, table=table, private_root=private_root,
                                   cancelled=stopped, approval=approval)

    def done(result):
        translate = dialog_translator(frame, _BRAILLE_UK)
        frame.report(translate('Unicode Braille exported to {path}.', path=result))

    frame.run_job('Translating reading text to Unicode Braille locally', operation, done=done)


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
