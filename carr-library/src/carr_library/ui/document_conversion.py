"""Accessible reading-file actions on the existing desktop job lifecycle."""
from pathlib import Path

from ..conversion import ConversionBudget, ConversionService, capabilities
from ..conversion.capabilities import CALIBRE_SUFFIXES, IMAGES, OFFICE_SUFFIXES
from ..extract.document_formats import file_dialog_wildcard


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
    dialog = wx.FileDialog(frame, 'Select installed Pandoc executable for sandboxed RTF reading',
        wildcard='Local executable|*.exe;*|All files|*', style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())
    finally:
        dialog.Destroy()


def choose_office(frame):
    import wx
    dialog = wx.FileDialog(frame, 'Select installed LibreOffice program/soffice executable',
        wildcard='LibreOffice program executable|soffice.exe;soffice.com;soffice|All files|*',
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())
    finally:
        dialog.Destroy()


def choose_calibre(frame):
    import wx
    dialog = wx.FileDialog(frame, 'Select installed Calibre ebook-convert executable',
        wildcard='Calibre book converter|ebook-convert.exe;ebook-convert|All files|*',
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

    if getattr(frame, '_closing', False):
        return
    if getattr(frame, 'working', False):
        frame.report('An operation is already running. Wait or choose Cancel current operation.')
        return
    dialog = wx.FileDialog(frame, 'Choose documents for new reading text',
                           wildcard=('Selected legacy documents and raster images|*.azw;*.azw3;*.chm;*.djvu;*.lit;*.mobi;*.prc;*.tcr;*.doc;*.ppt;*.xls;*.wpd;*.pdb;*.rtf;*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.webp|'
                                     + file_dialog_wildcard()),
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
        frame.report('Choose at most 1,000 documents in one conversion batch.')
        return
    output_dialog = wx.DirDialog(frame, 'Choose the folder for new reading files and provenance reports')
    try:
        if output_dialog.ShowModal() != wx.ID_OK:
            return
        destination = Path(output_dialog.GetPath())
    finally:
        output_dialog.Destroy()
    try:
        library = getattr(frame, 'library', None)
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
        frame.report('Document conversion could not start. ' + str(error))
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
        lines = ['Created ' + str(len(results)) + ' reading file(s).', '',
                 'Text is a reading derivative and remains unverified for quotation.',
                 'Original documents were preserved. Review each source-hash report for limitations.', '']
        for result in results:
            lines.extend((str(result.path), str(result.report_path), ''))
        show_text(frame, 'Document conversion complete', '\n'.join(lines))

    def failed(error):
        frame.report('Document conversion stopped: ' + str(error) +
                     ('\nAlready completed: ' + str(len(completed)) + ' file/report pair(s) in ' + str(destination)
                      if completed else '\nNo file/report pairs were confirmed complete in this batch.'))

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
