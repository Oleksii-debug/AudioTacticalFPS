"""Actual Windows EN/UK metadata, reference and catalog report command routes.

Uses the uninstalled production DesktopFrame, native file/choice/edit dialogs,
real SQLite catalog revisions, original files, research evidence and workers.
Owned-window native keyboard events perform modal decisions and edits. The
separate UIA/MSAA observer records complete text, names and focus. This does not
claim physical keyboard, NVDA speech or human language acceptance.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {
    'metadata': 'library.metadata', 'reference': 'bibliography.review_metadata',
    'bibliography': 'bibliography.export', 'outline': 'research.export_outline',
    'overview': 'research.overview', 'checklist': 'research.checklist',
    'comparison': 'research.comparison',
}
CASES = ('metadata_cancel', 'metadata_save', 'metadata_invalid', 'reference_file_cancel',
         'reference_review_cancel', 'reference_save', 'reference_invalid',
         'bibliography_cancel', 'bibliography_save', 'outline_cancel', 'outline_save',
         'overview_cancel', 'overview', 'checklist', 'comparison_cancel', 'comparison_save')
CAPTIONS = {
    'en': {
        'metadata': 'Edit selected book metadata',
        'fields': ('Book title', 'Authors — one author per line', 'Language code (optional)', 'Edition (optional)', 'Volume (optional)'),
        'metadata_cancel': 'Book metadata edit cancelled.',
        'metadata_saved': 'Book metadata saved. Search again to use the updated citation. Saved quotations are unchanged.',
        'metadata_invalid': 'Book metadata edit not completed: Enter a name of 1 to 512 characters.',
        'reference_file': 'Choose reference metadata for the selected book', 'records': 'Reference records',
        'records_prompt': 'Choose a reference to review for the selected book. Nothing is saved yet.',
        'reference': 'Review reference metadata',
        'preview': 'Reference review: current values, suggestions and unsupported fields',
        'reference_fields': ('Title', 'Authors, one per line, in source order', 'Language; leave blank if unknown', 'Edition; leave blank if unknown', 'Volume; leave blank if unknown'),
        'reference_status': 'Metadata save status', 'reference_unchanged': 'No metadata changes selected. Use a reference button, edit a field, or Cancel.',
        'use_title': 'Use reference title', 'save_metadata': '&Save metadata',
        'reference_saved': 'Reviewed reference metadata saved. Search again to use the updated metadata.',
        'reference_error': 'Reference metadata was not imported: ',
        'bibliography': 'Export bibliography', 'bibliography_prompt': 'Choose which books to include.',
        'all_books': 'All books in this library', 'collection': 'Collection 1: Collection {literal} & Україна',
        'bibliography_file': 'Save bibliography', 'bibliography_saved': 'Bibliography exported with known catalog metadata and separate editions.',
        'outline_file': 'Export active topic and its nonarchived subtopics',
        'outline_saved': 'Research outline exported with active subtopics, verified quotations and separate research notes.',
        'scope': 'Report scope', 'all_sources': 'All sources in this library',
        'scope_prompt': 'Choose all sources in the active library or one collection. The report contains metadata and stored research counts; source text and notes are excluded.',
        'overview': 'Library overview', 'checklist': 'Source metadata and indexing checklist',
        'report_cancel': 'Report cancelled. No export file was changed.',
        'source_count': 'Source editions: 2.', 'library_line': 'Library: Library {literal} & Україна',
        'check_item': 'Add author names if known in Books and Collections.',
        'matrix_format': 'Source comparison matrix format',
        'matrix_prompt': 'Choose an export format. The matrix includes bibliographic metadata, stored counts and visible topic labels. Quotations and notes are excluded.',
        'formats': ('CSV table (*.csv)', 'Markdown table (*.md)', 'Plain text (*.txt)'),
        'matrix_file': 'Save source comparison matrix', 'matrix_saved': 'Source comparison matrix saved to ',
        'ok': 'OK', 'cancel': 'Cancel', 'close': '&Close', 'status': 'Library operation status',
        'catalog_status': 'Catalog operation status',
    },
    'uk': {
        'metadata': 'Редагувати метадані вибраної книжки',
        'fields': ('Назва книжки', 'Автори — по одному автору в рядку', 'Код мови (необов’язково)', 'Видання (необов’язково)', 'Том (необов’язково)'),
        'metadata_cancel': 'Редагування метаданих книжки скасовано.',
        'metadata_saved': 'Метадані книжки збережено. Повторіть пошук, щоб використати оновлене бібліографічне посилання. Збережені цитати не змінено.',
        'metadata_invalid': 'Редагування метаданих книжки не завершено: Введіть назву від 1 до 512 символів.',
        'reference_file': 'Виберіть бібліографічні метадані для вибраної книжки', 'records': 'Бібліографічні записи',
        'records_prompt': 'Виберіть бібліографічний запис для перевірки щодо вибраної книжки. Зміни ще не збережено.',
        'reference': 'Перевірити бібліографічні метадані',
        'preview': 'Перевірка бібліографічного запису: поточні значення, пропозиції й непідтримувані поля',
        'reference_fields': ('Назва', 'Автори, по одному в рядку, у порядку джерела', 'Мова; залиште порожнім, якщо невідома', 'Видання; залиште порожнім, якщо невідоме', 'Том; залиште порожнім, якщо невідомий'),
        'reference_status': 'Стан збереження метаданих',
        'reference_unchanged': 'Зміни метаданих не вибрано. Застосуйте поле з бібліографічного запису, відредагуйте поле або скасуйте.',
        'use_title': 'Застосувати поле «назва» з бібліографічного запису', 'save_metadata': 'Зберегти метадані (&S)',
        'reference_saved': 'Перевірені бібліографічні метадані збережено. Повторіть пошук, щоб використати оновлені дані.',
        'reference_error': 'Бібліографічні метадані не імпортовано: ',
        'bibliography': 'Експортувати бібліографію', 'bibliography_prompt': 'Виберіть, які книжки включити.',
        'all_books': 'Усі книжки в цій бібліотеці', 'collection': 'Колекція 1: Collection {literal} & Україна',
        'bibliography_file': 'Зберегти бібліографію', 'bibliography_saved': 'Бібліографію експортовано з відомими метаданими каталогу й окремими виданнями.',
        'outline_file': 'Експортувати активну тему та її неархівовані підтеми',
        'outline_saved': 'План дослідження експортовано з активними підтемами, перевіреними цитатами й окремими дослідницькими нотатками.',
        'scope': 'Область звіту', 'all_sources': 'Усі джерела в цій бібліотеці',
        'scope_prompt': 'Виберіть усі джерела активної бібліотеки або одну колекцію. Звіт містить метадані й кількісні дані збережених досліджень; тексти джерел і нотатки не включено.',
        'overview': 'Огляд бібліотеки', 'checklist': 'Перелік перевірки метаданих та індексування джерел',
        'report_cancel': 'Підготовку звіту скасовано. Жодного файла експорту не змінено.',
        'source_count': 'Видань джерел: 2.', 'library_line': 'Бібліотека: Library {literal} & Україна',
        'check_item': 'Додайте імена авторів, якщо вони відомі, у розділі «Книжки й колекції».',
        'matrix_format': 'Формат порівняльної матриці джерел',
        'matrix_prompt': 'Виберіть формат експорту. Матриця містить бібліографічні метадані, збережені кількісні дані й назви видимих тем. Цитати й нотатки не включено.',
        'formats': ('Таблиця CSV (*.csv)', 'Таблиця Markdown (*.md)', 'Звичайний текст (*.txt)'),
        'matrix_file': 'Зберегти порівняльну матрицю джерел', 'matrix_saved': 'Порівняльну матрицю джерел збережено до ',
        'ok': 'Гаразд', 'cancel': 'Скасувати', 'close': 'Закрити (&C)', 'status': 'Стан операцій бібліотеки',
        'catalog_status': 'Стан операції каталогу',
    },
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_native(report, timeout):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.academic_actions import ReferenceMetadataDialog

    require(wx.Platform == '__WXMSW__', 'This gate requires actual Windows native wx controls.')
    expected = CAPTIONS[report['language']]
    path = ROOT / 'tests/ui/probe_literature_matrix_providers.py'
    spec = importlib.util.spec_from_file_location('catalog_dialog_provider_observer', path)
    observer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(observer)
    report['helper_sha256'] = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in (
        'tests/ui/probe_literature_matrix_providers.py', 'tests/ui/probe_catalog_quality_providers.py',
        'scripts/windows_incremental_backup_smoke.py')}
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.IsWindowEnabled.argtypes = [wintypes.HWND]
    user.IsWindowEnabled.restype = wintypes.BOOL
    errors, timers = [], []
    active = dict(done=False, case='initialization')
    deadline = monotonic() + timeout

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and not isinstance(window, wx.FileDialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    app = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    report.update(wx=wx.version(), native_keyboard='EXECUTED', menu_dispatch='REAL_BOUND_WX_MENU_EVENTS',
                  file_picker_system_chrome='host OS language; application caption localized')

    def check(message, condition):
        require(condition, message)
        report['checks'].append(dict(case=active['case'], check=message))

    def wait(predicate, message, seconds=20):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not errors, '\n'.join(errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(message)

    def foreground(title=None):
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if not handle or pid.value != os.getpid():
            return None
        if title is not None:
            caption = ctypes.create_unicode_buffer(512)
            user.GetWindowTextW(handle, caption, len(caption))
            if caption.value != title:
                return None
        return int(handle)

    def key(window, code, modifiers=wx.MOD_NONE):
        handle = foreground()
        require(handle and (window is None or handle == int(window.GetHandle())),
                'Native input lost its exact owned foreground target.')
        require(simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        report['keyboard_events'].append(dict(case=active['case'], key=code, modifiers=modifiers, hwnd=handle))

    def descendants(window):
        result = []
        for child in window.GetChildren():
            result.append(child)
            result.extend(descendants(child))
        return result

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and not window.IsBeingDeleted()
                     and window.IsShown() and window.IsModal() and window.GetTitle() == title), None)

    def text_controls(window, names):
        controls = [c for c in descendants(window) if isinstance(c, wx.TextCtrl)]
        result = []
        for name in names:
            found = [c for c in controls if c.GetName() == name]
            require(len(found) == 1, 'Expected one native text control: ' + name)
            result.append(found[0])
        return result

    def observe(controls, names, values, focused):
        targets = [dict(control='field-' + str(index), hwnd=int(control.GetHandle()),
                        expected_name=name, expected_value=value, expected_focus=control is focused,
                        value_pattern='multiline')
                   for index, (control, name, value) in enumerate(zip(controls, names, values, strict=True))]
        stage = dict(case=active['case'], status='FAIL', targets=targets, rows=[])
        report['provider_stages'].append(stage)
        stage['rows'] = observer.observe(app, targets, min(15, max(1, deadline - monotonic())))
        require(len(stage['rows']) == len(targets), 'Missing actual provider rows.')
        for target, row in zip(targets, stage['rows'], strict=True):
            require(row['control'] == target['control'] and row['hwnd'] == target['hwnd'], 'Provider target changed.')
            for layer, role in (('uia', 50004), ('msaa', 42)):
                value = row[layer]
                require(value['result'] == 'OBSERVED' and value['role'] == role
                        and value['name'] == target['expected_name'], 'Provider role or exact localized name differs.')
                payload = value['value_observation']
                require(payload['result'] == 'OBSERVED' and payload['complete'] is True
                        and payload['value'].replace('\r\n', '\n') == target['expected_value'],
                        'Provider did not expose the complete exact literal value.')
            require(row['uia']['has_focus'] is target['expected_focus']
                    and bool(row['msaa']['state'] & 4) is target['expected_focus'], 'Provider focus differs.')
        check('exact names complete literal values and focus in both native providers', True)
        stage['status'] = 'PASS'

    def tab_to(dialog, control):
        for _ in range(32):
            if control.HasFocus():
                return
            before = wx.Window.FindFocus()
            key(dialog, wx.WXK_TAB)
            yield from wait(lambda: wx.Window.FindFocus() is not before, 'Native Tab did not move focus.', 3)
        raise AssertionError('The declared control is not reachable in the native Tab cycle.')

    def replace_text(dialog, control, value):
        require(value.isascii(), 'Native fixture text is intentionally ASCII; literal originals remain multilingual.')
        yield from tab_to(dialog, control)
        key(dialog, ord('A'), wx.MOD_CONTROL)
        if value:
            require(foreground() == int(dialog.GetHandle()) and simulator.Text(value.encode('ascii')),
                    'Native fixture text was not submitted.')
            report['keyboard_events'].append(dict(case=active['case'], text=value, hwnd=int(dialog.GetHandle())))
        else:
            key(dialog, wx.WXK_BACK)
        yield from wait(lambda: control.GetValue() == value, 'Native text edit did not settle to the exact value.')

    def activate(dialog, control):
        yield from tab_to(dialog, control)
        key(dialog, wx.WXK_SPACE)
        yield

    with TemporaryDirectory(prefix='res02-catalog-dialog-') as temporary:
        private = Path(temporary).resolve(strict=True)
        source = private / 'original.txt'
        raw = 'Railway exact {source} & Україна.\nSecond source line.\n'.encode('utf-8')
        source.write_bytes(raw)
        references = private / 'reference.ris'
        references.write_text('TY  - BOOK\nTI  - Reviewed {reference} & Україна\nAU  - Suggested Author\nLA  - uk\nDO  - 10.0000/not-opened\nER  -\n', encoding='utf-8')
        invalid = private / 'invalid-reference.json'
        invalid.write_text('{invalid local reference', encoding='utf-8')
        originals = {p.name: sha256(p.read_bytes()).hexdigest() for p in (source, references, invalid)}
        report['original_sha256'] = originals
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('Library {literal} & Україна')
        topic = library.create_topic(workspace, 'Topic {literal} & Україна')
        imported = library.import_file(workspace, source, title='Original {book} & Київ', authors=('Original {author}',),
                                       language='en', edition='First', volume='I')
        require(imported['state'] == 'complete', repr(imported))
        library.add_text(workspace, 'Incomplete {book} & Україна', 'Unquoted other source.')
        quotation = 'Railway exact {source} & Україна.'
        hit, = library.search(workspace, quotation)
        require(hit.verified is True and hit.quote == quotation,
                'The fixture must save the exact complete quotation that the export gate verifies.')
        library.save_hit(workspace, topic, hit.ref, hit.revision, 'PRIVATE SAVED NOTE {literal} & Україна')
        evidence = library.evidence(workspace, topic)
        anchor = evidence[0].anchor
        require(len(evidence) == 1 and anchor.quote == quotation
                and (anchor.start, anchor.end) == (0, len(quotation)),
                'The stored historical quotation does not match the admitted source slice.')
        report['saved_quotation'] = dict(quote=anchor.quote, start=anchor.start, end=anchor.end,
                                         raw_sha256=anchor.raw_sha256)
        collection = library.create_collection(workspace, 'Collection {literal} & Україна')
        with library.catalog_transaction(workspace) as catalog:
            catalog.assign(collection, imported['edition'])
        frame = DesktopFrame(library, ui_language=report['language'])
        app.SetTopWindow(frame)
        frame.SetSize((1200, 1000))
        frame.Show()
        frame.Raise()
        frame._open_workspace(workspace, topic)
        panel = frame.book.GetPage(1)
        panel.books.SetSelection(panel.book_ids.index(imported['edition']))
        note = frame.evidence.note
        draft = 'UNSAVED DRAFT {literal} & Україна'
        origin_book = frame.book
        published = {}
        report['exports'] = published

        def exported(path):
            data = path.read_bytes()
            return dict(sha256=sha256(data).hexdigest(), bytes=len(data),
                        content_base64=b64encode(data).decode('ascii'))

        def settled():
            return frame.IsEnabled() and not frame.working and not frame.busy

        def current():
            return library.edition_metadata(workspace, imported['edition'])

        def invoke(route):
            binding = frame.keyboard_commands.bindings[COMMANDS[route]]
            require(binding.item.IsEnabled(), 'Declared native command is disabled.')
            report['menu_events'].append(dict(case=active['case'], command=COMMANDS[route], native_id=binding.item.GetId()))
            event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
            event.SetEventObject(frame)
            require(frame.GetEventHandler().ProcessEvent(event), 'Native bound command was not handled.')

        def begin(case, route):
            active['case'] = case
            require(settled(), 'A prior worker is still running.')
            panel.books.SetFocus()
            wx.CallAfter(invoke, route)

        def finish(case):
            check('original files and saved evidence remain unchanged', originals == {
                p.name: sha256(p.read_bytes()).hexdigest() for p in (source, references, invalid)}
                and library.assets.resolve(imported['asset']).read_bytes() == raw
                and library.evidence(workspace, topic) == evidence)
            check('active scope notebook and unsaved note remain unchanged',
                  frame.active == (workspace, topic) and frame.book is origin_book
                  and frame.evidence.note is note and note.GetValue() == draft and frame._dirty())
            report['cases'].append(dict(id=case, status='PASS', title=current().title))

        def status(message, *, catalog=False):
            control = panel.status if catalog else frame.status
            yield from wait(lambda: settled() and control.HasFocus() and control.GetValue() == message,
                            'Localized result did not settle with accessible focus: ' + message)
            observe([control], [expected['catalog_status' if catalog else 'status']], [message], control)

        def pick(title, path=None):
            handle = yield from wait(lambda: foreground(title), 'The actual localized Windows file picker did not open: ' + title)
            require(not user.IsWindowEnabled(frame.GetHandle()), 'Native file picker must own its modal parent.')
            if path is None:
                key(None, wx.WXK_ESCAPE)
            else:
                key(None, ord('N'), wx.MOD_ALT)
                yield
                key(None, ord('A'), wx.MOD_CONTROL)
                require(str(path).isascii() and simulator.Text(str(path).encode('ascii')), 'Native filename input failed.')
                report['keyboard_events'].append(dict(case=active['case'], text=str(path), hwnd=handle))
                key(None, wx.WXK_RETURN)
            yield from wait(lambda: foreground(title) is None, 'The actual file picker did not close.')

        def choose(title, prompt, labels, *, cancel=False):
            dialog = yield from wait(lambda: modal(title), 'The localized chooser did not open: ' + title)
            lists = [c for c in descendants(dialog) if isinstance(c, wx.ListBox)]
            check('exact localized chooser prompt buttons and literal items', len(lists) == 1
                  and lists[0].GetStrings() == list(labels)
                  and any(isinstance(c, wx.StaticText) and c.GetLabel() == prompt for c in descendants(dialog))
                  and dialog.FindWindow(wx.ID_OK).GetName() == expected['ok']
                  and dialog.FindWindow(wx.ID_CANCEL).GetName() == expected['cancel'])
            yield from wait(lambda: lists[0].HasFocus(), 'Chooser did not start at its native list.')
            key(dialog, wx.WXK_HOME)
            yield from wait(lambda: lists[0].GetSelection() == 0, 'Native Home did not select the first item.')
            key(dialog, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
            yield from wait(lambda: modal(title) is None, 'Native chooser did not close.')

        def scenario():
            def initialization_state():
                focus = wx.Window.FindFocus()
                return dict(enabled=frame.IsEnabled(), working=frame.working, busy=frame.busy,
                            foreground_hwnd=foreground(), frame_hwnd=int(frame.GetHandle()),
                            selected_page=frame.book.GetSelection(), books_hwnd=int(panel.books.GetHandle()),
                            focus_hwnd=int(focus.GetHandle()) if focus else None,
                            focus_name=focus.GetName() if focus else None, dirty_note=frame._dirty())
            report['native_initialization'] = dict(before=initialization_state())
            yield from wait(lambda: settled() and frame.IsShownOnScreen()
                            and foreground() == int(frame.GetHandle()),
                            'The owned native frame did not finish its initial show.')
            # Wait for the actual asynchronous evidence refresh before editing the fixture.
            # Editing an unattached note before the initial worker loads the saved row is invalid.
            yield from wait(lambda: settled() and frame.evidence.note is note
                            and frame.evidence.displayed is not None
                            and frame.evidence.displayed.note == 'PRIVATE SAVED NOTE {literal} & Україна'
                            and note.GetValue() == frame.evidence.displayed.note,
                            'The original saved evidence did not finish its actual initial load.')
            report['native_initialization']['saved_note_sha256'] = sha256(note.GetValue().encode('utf-8')).hexdigest()
            note.SetValue(draft)
            yield from wait(lambda: frame._dirty() and note.GetValue() == draft,
                            'The actual displayed evidence did not retain the fixture edit.')
            report['native_initialization']['draft_sha256'] = sha256(note.GetValue().encode('utf-8')).hexdigest()
            # No command completion or modal focus is repaired by this fixture setup.
            frame.book.SetSelection(1)
            yield
            panel.books.SetFocus()
            yield from wait(lambda: settled() and panel.books.HasFocus(), 'The real isolated catalog did not settle.')
            report['native_initialization']['after'] = initialization_state()
            require(frame._dirty(), 'The retained draft must be an actual dirty evidence note.')
            for case in ('metadata_cancel', 'metadata_save', 'metadata_invalid'):
                before = current()
                begin(case, 'metadata')
                dialog = yield from wait(lambda: modal(expected['metadata']), 'Metadata editor did not open.')
                controls = text_controls(dialog, expected['fields'])
                values = [before.title, '\n'.join(before.authors), before.language or '', before.edition or '', before.volume or '']
                yield from wait(lambda: controls[0].HasFocus(), 'Metadata title did not receive initial focus.')
                observe(controls, expected['fields'], values, controls[0])
                if case == 'metadata_cancel':
                    key(dialog, wx.WXK_ESCAPE)
                else:
                    changed = 'Edited {title} & literal' if case == 'metadata_save' else ''
                    yield from replace_text(dialog, controls[0], changed)
                    yield from activate(dialog, dialog.FindWindow(wx.ID_OK))
                yield from wait(lambda: modal(expected['metadata']) is None and settled(), 'Metadata edit did not return.')
                if case == 'metadata_invalid':
                    yield from status(expected['metadata_invalid'])
                    check('invalid metadata preserves its prior catalog revision', current() == before)
                else:
                    yield from wait(lambda: panel.books.HasFocus(), 'Metadata completion did not restore its selected book.')
                    check('localized metadata completion preserves selection', frame.status.GetValue() == expected[
                        'metadata_cancel' if case == 'metadata_cancel' else 'metadata_saved']
                        and panel._selection()[2] == imported['edition'])
                    check('only accepted native edit changes the title', current().title == (
                        before.title if case == 'metadata_cancel' else 'Edited {title} & literal'))
                finish(case)

            for case in ('reference_file_cancel', 'reference_review_cancel', 'reference_save', 'reference_invalid'):
                before = current()
                begin(case, 'reference')
                yield from pick(expected['reference_file'], None if case == 'reference_file_cancel'
                                else invalid if case == 'reference_invalid' else references)
                if case == 'reference_file_cancel':
                    yield from wait(lambda: settled() and panel.books.HasFocus(), 'Reference cancel did not return to selected book.')
                elif case == 'reference_invalid':
                    yield from wait(lambda: settled() and frame.status.HasFocus()
                                    and frame.status.GetValue().startswith(expected['reference_error']),
                                    'Invalid reference did not produce the captured localized worker failure.')
                    message = frame.status.GetValue()
                    require(len(message) > len(expected['reference_error']), 'Reference error lacks its original diagnostic.')
                    observe([frame.status], [expected['status']], [message], frame.status)
                else:
                    record = ('Record 1: ' if report['language'] == 'en' else 'Запис 1: ') + 'Reviewed {reference} & Україна'
                    yield from choose(expected['records'], expected['records_prompt'], [record])
                    dialog = yield from wait(lambda: modal(expected['reference']), 'Reference review did not open.')
                    require(isinstance(dialog, ReferenceMetadataDialog), 'The real reference review is required.')
                    preview = text_controls(dialog, [expected['preview']])[0]
                    controls = [dialog.fields[key] for key in ('title', 'authors', 'language', 'edition', 'volume')]
                    yield from wait(lambda: preview.HasFocus(), 'Reference review did not start at its read-only preview.')
                    preview_value = preview.GetValue()
                    check('reference preview preserves current suggested and unsupported literal metadata',
                          before.title in preview_value and 'Reviewed {reference} & Україна' in preview_value
                          and 'DO' in preview_value and not preview.IsEditable())
                    values = [before.title, '\n'.join(before.authors), before.language or '', before.edition or '', before.volume or '']
                    observe([preview, *controls, dialog.status], [expected['preview'], *expected['reference_fields'], expected['reference_status']],
                            [preview_value, *values, ''], preview)
                    if case == 'reference_review_cancel':
                        key(dialog, wx.WXK_ESCAPE)
                        yield from wait(lambda: modal(expected['reference']) is None and settled() and panel.books.HasFocus(),
                                        'Reference review cancellation did not return.')
                    else:
                        yield from activate(dialog, dialog.save_button)
                        yield from wait(lambda: dialog.status.HasFocus() and dialog.status.GetValue() == expected['reference_unchanged'],
                                        'Unchanged Save did not explain that no metadata was selected.')
                        observe([dialog.status], [expected['reference_status']], [expected['reference_unchanged']], dialog.status)
                        check('unchanged Save creates no catalog edit', current() == before)
                        buttons = [c for c in descendants(dialog) if isinstance(c, wx.Button) and c.GetName() == expected['use_title']]
                        require(len(buttons) == 1, 'Expected one localized explicit title application button.')
                        yield from activate(dialog, buttons[0])
                        yield from wait(lambda: controls[0].HasFocus() and controls[0].GetValue() == 'Reviewed {reference} & Україна',
                                        'Native reference button did not apply only its literal field.')
                        yield from activate(dialog, dialog.save_button)
                        yield from wait(lambda: modal(expected['reference']) is None, 'Real guarded reference save did not close.')
                        yield from status(expected['reference_saved'], catalog=True)
                        after = current()
                        check('guarded reference save keeps every unselected field and original author order',
                              after.title == 'Reviewed {reference} & Україна' and after.authors == before.authors
                              and (after.language, after.edition, after.volume) == (before.language, before.edition, before.volume))
                if case != 'reference_save':
                    check('cancelled or invalid reference never changes catalog metadata', current() == before)
                finish(case)

            for case in ('bibliography_cancel', 'bibliography_save'):
                begin(case, 'bibliography')
                yield from choose(expected['bibliography'], expected['bibliography_prompt'],
                                  [expected['all_books'], expected['collection']], cancel=case.endswith('cancel'))
                if case.endswith('cancel'):
                    yield from wait(lambda: settled() and panel.books.HasFocus(), 'Bibliography cancellation lost original focus.')
                else:
                    target = private / 'bibliography.json'
                    yield from pick(expected['bibliography_file'], target)
                    yield from status(expected['bibliography_saved'])
                    payload = json.loads(target.read_text(encoding='utf-8'))
                    check('actual CSL bibliography contains both exact current editions', len(payload) == 2
                          and {row['title'] for row in payload} == {'Reviewed {reference} & Україна', 'Incomplete {book} & Україна'})
                    published['bibliography'] = exported(target)
                finish(case)

            for case in ('outline_cancel', 'outline_save'):
                begin(case, 'outline')
                target = private / 'outline.md'
                yield from pick(expected['outline_file'], None if case.endswith('cancel') else target)
                if case.endswith('cancel'):
                    yield from wait(lambda: settled() and panel.books.HasFocus(), 'Outline cancellation lost original focus.')
                    check('cancelled outline publishes no output', not target.exists())
                else:
                    yield from status(expected['outline_saved'])
                    text = target.read_text(encoding='utf-8')
                    published['outline'] = exported(target)
                    check('real outline retains exact historical quotation and distinct saved research note',
                          'Railway exact {source} & Україна.' in text
                          and 'PRIVATE SAVED NOTE {literal} & Україна' in text and 'Original {book} & Київ' in text)
                finish(case)

            for case, route in (('overview_cancel', 'overview'), ('overview', 'overview'), ('checklist', 'checklist')):
                begin(case, route)
                yield from choose(expected['scope'], expected['scope_prompt'],
                                  [expected['all_sources'], expected['collection']], cancel=case.endswith('cancel'))
                if case.endswith('cancel'):
                    yield from wait(lambda: settled() and panel.books.HasFocus(), 'Report cancel did not restore captured book focus.')
                    check('localized report cancellation is explicit', frame.status.GetValue() == expected['report_cancel'])
                else:
                    dialog = yield from wait(lambda: modal(expected[route]), 'Actual localized report did not open.')
                    control, = text_controls(dialog, [expected[route]])
                    yield from wait(lambda: control.HasFocus(), 'Read-only report did not receive initial focus.')
                    text = control.GetValue()
                    check('actual read-only localized report excludes quotation and private notes', not control.IsEditable()
                          and expected['library_line'] in text and 'PRIVATE SAVED NOTE' not in text
                          and 'Railway exact {source}' not in text
                          and (expected['source_count'] in text if route == 'overview'
                               else expected['check_item'] in text and 'Incomplete {book} & Україна' in text))
                    observe([control], [expected[route]], [text], control)
                    check('read-only report has a localized native close button', dialog.FindWindow(wx.ID_CANCEL).GetLabel() == expected['close'])
                    key(dialog, wx.WXK_ESCAPE)
                    yield from wait(lambda: modal(expected[route]) is None and settled() and panel.books.HasFocus(),
                                    'Report close did not restore the captured book focus.')
                finish(case)

            for case in ('comparison_cancel', 'comparison_save'):
                begin(case, 'comparison')
                yield from choose(expected['scope'], expected['scope_prompt'], [expected['all_sources'], expected['collection']])
                yield from choose(expected['matrix_format'], expected['matrix_prompt'], expected['formats'], cancel=case.endswith('cancel'))
                target = private / 'matrix.csv'
                if case.endswith('cancel'):
                    yield from wait(lambda: settled() and panel.books.HasFocus(), 'Matrix format cancellation lost captured focus.')
                    check('cancelled comparison publishes no file', not target.exists())
                else:
                    yield from pick(expected['matrix_file'], target)
                    yield from wait(lambda: settled() and frame.status.HasFocus() and frame.status.GetValue().startswith(expected['matrix_saved']),
                                    'Actual matrix publication did not confirm the localized outcome.')
                    text = target.read_text(encoding='utf-8-sig')
                    check('actual matrix keeps literal bibliographic data and excludes private text',
                          'Reviewed {reference} & Україна' in text and 'Incomplete {book} & Україна' in text
                          and 'PRIVATE SAVED NOTE' not in text and 'Railway exact {source}' not in text)
                    observe([frame.status], [expected['status']], [frame.status.GetValue()], frame.status)
                    published['comparison'] = exported(target)
                finish(case)
            check('all seven declared real commands and sixteen complete routes executed',
                  {row['command'] for row in report['menu_events']} == set(COMMANDS.values())
                  and tuple(row['id'] for row in report['cases']) == CASES)
            report['exports'] = published
            report['final_metadata'] = dict(title=current().title, authors=list(current().authors), language=current().language,
                                            edition=current().edition, volume=current().volume)
            report['saved_evidence_count'] = len(evidence)
            report['retained_draft_sha256'] = sha256(draft.encode('utf-8')).hexdigest()

        procedure = scenario()
        def drive():
            if active['done']:
                return
            try:
                require(monotonic() < deadline, 'Native catalog workflow exceeded its deadline.')
                next(procedure)
            except StopIteration:
                active['done'] = True
                return
            except BaseException:
                errors.append(traceback.format_exc())
                active['done'] = True
                for window in wx.GetTopLevelWindows():
                    if isinstance(window, wx.Dialog) and not isinstance(window, wx.FileDialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                if any(foreground(expected[name]) for name in ('reference_file', 'bibliography_file', 'outline_file', 'matrix_file')):
                    key(None, wx.WXK_ESCAPE)
                return
            timers.append(wx.CallLater(30, drive))
        try:
            wx.CallAfter(drive)
            while not active['done']:
                app.Yield()
                wx.MilliSleep(15)
            require(not errors, '\n'.join(errors))
            require(tuple(row['id'] for row in report['cases']) == CASES, 'Not every native catalog case completed.')
        finally:
            active['done'] = True
            for timer in timers:
                timer.Stop()
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and not isinstance(window, wx.FileDialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            frame.Destroy()
            app.Yield()
            del activation


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=240)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', language=args.language, source_commit=args.source_commit,
                  checks=[], cases=[], keyboard_events=[], menu_events=[], provider_stages=[],
                  nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_language_acceptance='NOT_RUN',
                  application_build='NOT_RUN', application_install='NOT_RUN', application_installed=False)
    finished = Event()
    def watchdog():
        if not finished.wait(args.timeout + 30):
            report.update(status='FAIL', error='The native catalog workflow exceeded its watchdog.')
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)
    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'This required source probe runs on Windows with -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')),
                'The application must remain uninstalled.')
        require(0 < args.timeout <= 300, 'The native timeout must be between 1 and 300 seconds.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()),
                'The catalog probe differs from its admitted committed bytes.')
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        run_native(report, args.timeout)
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'The admitted source tree changed during native execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [
            name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')])
        report['probe_sha256'] = sha256(script.read_bytes()).hexdigest()
        report['status'] = 'PASS'
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    finally:
        finished.set()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1

if __name__ == '__main__':
    raise SystemExit(main())
