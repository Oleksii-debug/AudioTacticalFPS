"""Actual source-only EN/UK reading-copy and EPUB menu-entry qualification.

Real DesktopFrame menu bindings, Windows file pickers, production workers,
EPUB imports, narration stores, native controls and injected owned-window keys.
The busy refusals call production handlers while a real worker is held; this is
explicitly a defensive dispatch check, not an available menu gesture. No dialog,
store, parser or worker replacement. Synthetic local inputs only. No physical
keyboard, NVDA, human language quality or application-installation claim.
"""
from argparse import ArgumentParser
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
    'new_file': 'menu.feeac543b93705faa3396004',
    'new_reading': 'menu.4e270820c507c987ee926df4',
    'reopen_file': 'menu.2f292261ae9e7cdddc9a34af',
    'reopen_reading': 'menu.81713d40d1a8ab5ef1b918e7',
    'import': 'menu.8cd8849f960fa2531830f7b7',
    'epub': 'library.epub_reader',
    'export_positions': 'reading.export_positions',
    'import_positions': 'reading.import_positions',
    'rename': 'library.rename',
}
CASES = ('new_file', 'new_reading', 'reopen_file_cancel', 'reopen_reading_cancel',
         'reopen_file', 'reopen_reading', 'import_cancel', 'import_valid',
         'import_invalid', 'epub_empty', 'epub_cancel', 'epub_open',
         'export_cancel', 'export_save', 'export_keep_existing',
         'positions_cancel', 'positions_merge', 'positions_repeat', 'rename_cancel', 'rename_save',
         'busy_narration', 'busy_epub')
EXPECTED = {
    'en': {
        'file': 'Import UTF-8 text as a reading copy',
        'reopen': 'Open reading copy', 'reopen_prompt': 'Choose a reading project.',
        'epub': 'Read EPUB book', 'epub_prompt': 'Choose a book to read by section.',
        'listing': 'Listing EPUB books', 'opening': 'Opening EPUB book',
        'empty': 'This library has no imported EPUB books. Choose Library, Import books first.',
        'busy': 'An operation is already running. Wait or choose Cancel current operation.',
        'narration_busy': 'Wait for the current operation before opening a reading copy.',
        'prefixes': ('Reading copy was not opened: ', 'Reading copies were not opened: ', 'Text was not imported: '),
        'invalid': 'Text was not imported: Choose a UTF-8 text file.',
        'epub_text': 'Extracted section text — unverified', 'epub_status': 'Section information',
        'next': '&Next section', 'cancel': 'Cancel', 'ok': 'OK',
        'export': 'Export reading positions and bookmarks',
        'positions': 'Import reading positions and bookmarks', 'replace': 'Replace export file',
        'exported': 'Reading positions and page bookmarks exported.',
        'imported': 'Reading state imported: {count} entries. Existing bookmarks were kept.',
        'rename': 'Rename or describe library', 'name': 'Library name',
        'description': 'Library description (optional)',
        'status': 'Library operation status',
        'rename_cancel': 'Library edit cancelled.', 'renamed': 'Library name and description saved.',
    },
    'uk': {
        'file': 'Імпорт тексту UTF-8 як копії для читання',
        'reopen': 'Відкрити копію для читання', 'reopen_prompt': 'Виберіть проєкт читання.',
        'epub': 'Читати книжку EPUB', 'epub_prompt': 'Виберіть книжку для читання за розділами.',
        'listing': 'Список книжок EPUB', 'opening': 'Відкриття книжки EPUB',
        'empty': 'У цій бібліотеці немає імпортованих книжок EPUB. Спочатку виберіть «Бібліотека», «Імпортувати книжки».',
        'busy': 'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».',
        'narration_busy': 'Дочекайтеся завершення поточної операції, перш ніж відкривати копію для читання.',
        'prefixes': ('Не вдалося відкрити копію для читання: ', 'Не вдалося відкрити копії для читання: ', 'Не вдалося імпортувати текст: '),
        'invalid': 'Не вдалося імпортувати текст: Виберіть текстовий файл у кодуванні UTF-8.',
        'epub_text': 'Вилучений текст розділу — не перевірено', 'epub_status': 'Відомості про розділ',
        'next': 'Наступний розділ (&N)', 'cancel': 'Скасувати', 'ok': 'Гаразд',
        'export': 'Експортувати позиції читання та закладки',
        'positions': 'Імпортувати позиції читання та закладки', 'replace': 'Заміна файла експорту',
        'exported': 'Позиції читання та закладки сторінок експортовано.',
        'imported': 'Стан читання імпортовано: {count} записів. Наявні закладки збережено.',
        'rename': 'Перейменувати бібліотеку або змінити опис', 'name': 'Назва бібліотеки',
        'description': 'Опис бібліотеки (необов’язково)',
        'status': 'Стан операцій бібліотеки',
        'rename_cancel': 'Редагування бібліотеки скасовано.', 'renamed': 'Назву й опис бібліотеки збережено.',
    },
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_helper(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_native(report, timeout):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.ebook import read_ebook_section
    from carr_library.reader.narration import NarrationStore
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.desktop_app import DesktopFrame

    require(wx.Platform == '__WXMSW__', 'Actual Windows native wx controls are required.')
    language = report['language']
    expected = EXPECTED[language]
    editor_helper = load_helper(ROOT / 'scripts/windows_narration_editor_locale_smoke.py', 'entry_editor_oracle')
    epub_helper = load_helper(ROOT / 'tests/reader/test_ebook_reader.py', 'entry_epub_fixture')
    observer = load_helper(ROOT / 'tests/ui/probe_literature_matrix_providers.py', 'entry_provider_observer')
    report['helper_sha256'] = {
        name: sha256((ROOT / name).read_bytes()).hexdigest() for name in (
            'scripts/windows_narration_editor_locale_smoke.py', 'tests/reader/test_ebook_reader.py',
            'tests/ui/probe_literature_matrix_providers.py', 'tests/ui/probe_catalog_quality_providers.py')}
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.IsWindowEnabled.argtypes = [wintypes.HWND]
    user.IsWindowEnabled.restype = wintypes.BOOL
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetWindow.restype = wintypes.HWND
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClassNameW.restype = ctypes.c_int
    errors, timers = [], []
    deadline = monotonic() + timeout
    active = dict(done=False, case='initialization')
    release = Event()

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            release.set()
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and not isinstance(window, wx.FileDialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    app = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    report.update(wx=wx.version(), native_keyboard='EXECUTED', menu_dispatch='REAL_BOUND_WX_MENU_EVENTS',
                  busy_dispatch='DIRECT_PRODUCTION_HANDLERS_DURING_REAL_HELD_WORKER',
                  file_picker_system_chrome='host OS language; application caption localized')

    def check(message, condition):
        require(condition, message)
        report['checks'].append(dict(case=active['case'], check=message))

    def wait(predicate, message, seconds=15):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not errors, '\n'.join(errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(message)

    def foreground():
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        require(handle and pid.value == os.getpid(), 'Native input requires an owned foreground window.')
        return handle

    def key(window, code, modifiers=wx.MOD_NONE):
        handle = foreground()
        require(window is None or handle == int(window.GetHandle()), 'Native input target lost foreground ownership.')
        require(simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        report['keyboard_events'].append(dict(case=active['case'], key=code, modifiers=modifiers, hwnd=int(handle)))

    def children(window):
        rows = []
        for child in window.GetChildren():
            rows.append(child)
            rows.extend(children(child))
        return rows

    def modal(title):
        return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                     and not w.IsBeingDeleted() and w.IsShown() and w.IsModal() and w.GetTitle() == title), None)

    def native_caption(title):
        handle, pid, caption = user.GetForegroundWindow(), wintypes.DWORD(), ctypes.create_unicode_buffer(512)
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        user.GetWindowTextW(handle, caption, len(caption))
        return handle if pid.value == os.getpid() and caption.value == title else None

    def file_picker(title=None):
        return native_caption(title or expected['file'])

    def observe_text(control, value, *, name=None):
        if name is None:
            require(control is frame.status, 'Only the actual desktop status uses the shared status name.')
            name = expected['status']
        target = dict(control='text', hwnd=int(control.GetHandle()), expected_value=value,
                      expected_focus=True, value_pattern='multiline', expected_name=name)
        stage = dict(case=active['case'], status='FAIL', targets=[target], rows=[])
        report['provider_stages'].append(stage)
        stage['rows'] = observer.observe(app, [target], min(15, max(1, deadline - monotonic())))
        row, = stage['rows']
        check('independent provider identifies exact focused native field',
              row['control'] == 'text' and row['hwnd'] == target['hwnd'])
        for layer, role in (('uia', 50004), ('msaa', 42)):
            data = row[layer]
            check(layer + ' text role and exact native name', data['result'] == 'OBSERVED'
                  and data['role'] == role and data['name'] == name)
            observed = data['value_observation']
            check(layer + ' complete literal value', observed['result'] == 'OBSERVED'
                  and observed['complete'] is True and observed['value'].replace('\r\n', '\n') == value)
        check('provider confirms actual focus in both layers', row['uia']['has_focus'] is True
              and bool(row['msaa']['state'] & 4))
        stage['status'] = 'PASS'

    with TemporaryDirectory(prefix='res02-reading-entry-') as temporary:
        private = Path(temporary).resolve(strict=True)
        source = private / 'text-source.txt'
        raw = 'Original {text} & Україна — édition.\nSecond literal line.\n'.encode('utf-8')
        source.write_bytes(raw)
        invalid = private / 'invalid-utf8.txt'
        invalid.write_bytes(b'\xffInvalid UTF-8')
        epub = private / 'chapter-source.epub'
        epub_helper.book(epub)
        original_files = {path.name: sha256(path.read_bytes()).hexdigest() for path in (source, invalid, epub)}
        report['original_sha256'] = original_files
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('Synthetic reading entries')
        description = 'Original {description} & Україна.'
        library.rename_workspace(workspace, 'Synthetic reading entries', description)
        empty_workspace = library.create_workspace('Synthetic empty EPUB workspace')
        book_title, author, edition = 'Original {book} & Київ', 'Автор {name}', 'First & {edition}'
        imported = library.import_file(workspace, epub, title=book_title, authors=(author,), edition=edition,
                                       work_id='entry-book', edition_id='entry-edition')
        require(imported['state'] == 'complete', repr(imported))
        sections = [read_ebook_section(library, workspace, 'entry-edition', imported['id'], i) for i in (1, 2)]
        report['epub_section_sha256'] = [sha256(row.raw_text.encode()).hexdigest() for row in sections]
        desk = ReadingDesk(library, workspace, 'entry-edition')
        first_location, second_location = desk.page(1).location, desk.page(2).location
        state = ReadingState(library.root)
        state.remember(first_location)
        existing_bookmark = state.add_bookmark(first_location, 'Original {bookmark} & Київ')
        incoming_root = private / 'incoming-state'
        incoming_root.mkdir()
        incoming = ReadingState(incoming_root)
        incoming.remember(second_location)
        added_bookmark = incoming.add_bookmark(second_location, 'Imported {bookmark} & Україна')
        incoming_path = private / 'incoming-bookmarks.json'
        incoming_raw = incoming.export_state(workspace).encode('utf-8')
        incoming_path.write_bytes(incoming_raw)
        report['incoming_state_sha256'] = sha256(incoming_raw).hexdigest()
        export_path = private / 'exported-bookmarks.json'
        occupied_path = private / 'keep-existing.json'
        occupied_raw = b'Existing {literal} file must remain unchanged.'
        occupied_path.write_bytes(occupied_raw)
        frame = DesktopFrame(library, ui_language=language)
        app.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame._open_workspace(workspace)
        store = NarrationStore(library.root)
        created = []

        def settled():
            return frame.IsEnabled() and not frame.working and not frame.busy

        def invoke(route):
            binding = frame.keyboard_commands.bindings[COMMANDS[route]]
            require(binding.item.IsEnabled(), 'The real menu command must be available.')
            report['menu_events'].append(dict(case=active['case'], command=COMMANDS[route],
                                             native_id=binding.item.GetId()))
            event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
            event.SetEventObject(frame)
            require(frame.GetEventHandler().ProcessEvent(event), 'The native bound menu command was not handled.')

        def begin(case, route):
            active['case'] = case
            frame.choice.SetFocus()
            wx.CallAfter(invoke, route)

        def finish(case, **values):
            check('all original inputs remain byte-identical',
                  {p.name: sha256(p.read_bytes()).hexdigest() for p in (source, invalid, epub)} == original_files)
            report['cases'].append(dict(id=case, status='PASS', projects=len(store.list_projects()), **values))

        def choose(title, prompt, labels, index=0, cancel=False):
            dialog = yield from wait(lambda: modal(title), 'The real localized chooser did not open: ' + title)
            check('chooser exact native title and name', dialog.GetTitle() == dialog.GetName() == title)
            check('chooser has exact localized visible prompt', any(isinstance(c, wx.StaticText)
                  and c.GetLabel() == prompt for c in children(dialog)))
            lists = [c for c in children(dialog) if isinstance(c, wx.ListBox)]
            check('chooser preserves complete literal item identities', len(lists) == 1 and lists[0].GetStrings() == labels)
            check('chooser standard buttons follow application locale',
                  dialog.FindWindow(wx.ID_OK).GetName() == expected['ok']
                  and dialog.FindWindow(wx.ID_CANCEL).GetName() == expected['cancel'])
            control = lists[0]
            yield from wait(lambda: control.HasFocus(), 'Native chooser list did not receive focus.')
            key(dialog, wx.WXK_HOME)
            for _ in range(index):
                key(dialog, wx.WXK_DOWN)
            yield from wait(lambda: control.GetSelection() == index, 'Native arrows did not select the exact item.')
            key(dialog, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
            yield from wait(lambda: modal(title) is not dialog, 'The native chooser did not close.')

        def editor(title, text, *, new=False):
            caption = editor_helper.CAPTIONS[language][0] + title
            dialog = yield from wait(lambda: modal(caption), 'The actual localized reading-copy editor did not open.', 25)
            labels = [editor_helper.accessible_name(x) for x in editor_helper.FIELDS[language]]
            fields = {c.GetName(): c for c in children(dialog) if isinstance(c, wx.TextCtrl)}
            check('actual editor receives literal source and reading copy', fields[labels[1]].GetValue() == text
                  and fields[labels[2]].GetValue() == text)
            control = fields[labels[2]]
            yield from wait(lambda: control.HasFocus(), 'Entry handoff did not focus the editable reading copy.')
            observe_text(control, text, name=editor_helper.FIELDS[language][2].replace('&', ''))
            before = {row['project'].id for row in store.list_projects()}
            key(dialog, ord('S'), wx.MOD_CONTROL)
            yield from wait(lambda: fields[labels[3]].GetValue() == editor_helper.CAPTIONS[language][9],
                            'Native Ctrl+S did not confirm the real durable save.')
            after = store.list_projects()
            added = [row['project'] for row in after if row['project'].id not in before]
            check('only a new entry creates one saved project', len(added) == (1 if new else 0))
            if new:
                created.append(added[0].id)
                check('durable saved project retains its exact original and editable text',
                      added[0].original_text == text and added[0].current_text == text)
            key(dialog, wx.WXK_ESCAPE)
            yield from wait(lambda: modal(caption) is None and settled(), 'Editor did not return to the desktop.')
            yield from wait(lambda: frame.choice.HasFocus(), 'Closing the entry editor did not restore opener focus.')

        def pick(path=None, title=None):
            caption = title or expected['file']
            handle = yield from wait(lambda: file_picker(caption), 'The actual localized Windows file picker did not open.')
            check('owned system picker disables only its parent', handle == foreground()
                  and not user.IsWindowEnabled(frame.GetHandle()))
            if path is None:
                key(None, wx.WXK_ESCAPE)
            else:
                key(None, ord('N'), wx.MOD_ALT)
                yield
                key(None, ord('A'), wx.MOD_CONTROL)
                require(str(path).isascii(), 'Native OS filename input requires an ASCII temporary pathname.')
                require(simulator.Text(str(path).encode('ascii')), 'Windows refused native filename input.')
                report['keyboard_events'].append(dict(case=active['case'], text=str(path), hwnd=int(foreground())))
                yield
                key(None, wx.WXK_RETURN)
            yield from wait(lambda: file_picker(caption) is None, 'The actual Windows file picker did not close.')

        def decline_replacement():
            handle = native_caption(expected['replace'])
            require(handle and handle == foreground(), 'Replacement refusal requires the exact owned foreground confirmation.')
            kind = ctypes.create_unicode_buffer(256)
            user.GetClassNameW(handle, kind, len(kind))
            require(kind.value == '#32770', 'The replacement confirmation is not a native message dialog.')
            chain, owner = [], user.GetWindow(handle, 4)  # GW_OWNER
            while owner and owner not in chain and len(chain) < 32:
                chain.append(owner)
                if owner == frame.GetHandle():
                    break
                owner = user.GetWindow(owner, 4)
            require(frame.GetHandle() in chain, 'The replacement confirmation belongs to another window.')
            # The actual export action uses wx.YES_NO | wx.NO_DEFAULT. In
            # wxMSW 3.2.8 its TaskDialog has IDNO as the default and no Cancel
            # button, so Escape cannot decline it. Enter activates that real
            # default No; closure and unchanged file/state are checked below.
            key(None, wx.WXK_RETURN)
            report.setdefault('replacement_refusals', []).append(dict(
                case=active['case'], hwnd=int(handle), owner=int(frame.GetHandle()),
                owner_chain=[int(value) for value in chain], caption=expected['replace'],
                pid=os.getpid(), window_class=kind.value,
                method='OWNED_DEFAULT_NO_NATIVE_ENTER'))

        def scenario():
            yield from wait(lambda: settled() and frame.active == (workspace, None), 'Desktop did not open its isolated library.')
            for case in ('new_file', 'new_reading'):
                begin(case, case)
                yield from editor('Untitled reading copy', '', new=True)
                finish(case)
            for case in ('reopen_file_cancel', 'reopen_reading_cancel', 'reopen_file', 'reopen_reading'):
                route = case.removesuffix('_cancel')
                cancel = case.endswith('_cancel')
                rows = store.list_projects(workspace)
                wanted = created[0 if route == 'reopen_file' else 1]
                index = next(i for i, row in enumerate(rows) if row['project'].id == wanted)
                labels = [row['project'].title + ' — ' + row['project'].id for row in rows]
                begin(case, route)
                yield from choose(expected['reopen'], expected['reopen_prompt'], labels, index, cancel)
                if not cancel:
                    yield from editor('Untitled reading copy', '')
                yield from wait(lambda: settled() and frame.choice.HasFocus(), 'Reopen/cancel did not restore native opener focus.')
                check('saved project identities survive reopen or cancel', {r['project'].id for r in store.list_projects()} == set(created))
                finish(case)
            for case, path in (('import_cancel', None), ('import_valid', source), ('import_invalid', invalid)):
                begin(case, 'import')
                yield from pick(path)
                if path == source:
                    yield from editor(source.stem, raw.decode(), new=True)
                    loaded, _ = store.load(created[-1])
                    check('import retains literal source pathname provenance', loaded.original_path == str(source))
                elif path == invalid:
                    yield from wait(lambda: frame.status.GetValue() == expected['invalid'] and frame.status.HasFocus(),
                                    'Invalid UTF-8 did not produce the localized focused refusal.')
                    observe_text(frame.status, expected['invalid'])
                else:
                    yield from wait(lambda: settled() and frame.choice.HasFocus(), 'File-picker cancel did not restore opener focus.')
                check('cancel and invalid input publish no project', len(store.list_projects()) == (2 if path is None else 3))
                finish(case)

            active['case'] = 'epub_empty'
            frame._open_workspace(empty_workspace)
            yield from wait(lambda: settled() and frame.active == (empty_workspace, None), 'Empty fixture workspace did not open.')
            begin('epub_empty', 'epub')
            yield from wait(lambda: settled() and frame.status.GetValue() == expected['empty'] and frame.status.HasFocus(),
                            'Empty EPUB library did not produce the localized focused status.')
            observe_text(frame.status, expected['empty'])
            finish('epub_empty')
            frame._open_workspace(workspace)
            yield from wait(lambda: settled() and frame.active == (workspace, None), 'Original fixture workspace did not reopen.')
            for case in ('epub_cancel', 'epub_open'):
                start = len(frame.operation_progress.hub.snapshot())
                begin(case, 'epub')
                yield from choose(expected['epub'], expected['epub_prompt'],
                                  [f'1. {book_title} — {author} — {edition}'], cancel=case == 'epub_cancel')
                if case == 'epub_open':
                    dialog = yield from wait(lambda: modal(expected['epub']), 'Selected actual EPUB did not open in the native reader.')
                    fields = {c.GetName(): c for c in children(dialog) if isinstance(c, wx.TextCtrl)}
                    text, status = fields[expected['epub_text']], fields[expected['epub_status']]
                    yield from wait(lambda: text.GetValue() == sections[0].raw_text and status.HasFocus(),
                                    'First real retained EPUB section did not arrive.')
                    text.SetFocus()
                    yield from wait(text.HasFocus, 'Actual EPUB source text did not receive focus.')
                    observe_text(text, sections[0].raw_text, name=expected['epub_text'])
                    button = next(c for c in children(dialog) if isinstance(c, wx.Button) and c.GetLabel() == expected['next'])
                    button.SetFocus()
                    yield from wait(button.HasFocus, 'Native next-section button did not receive focus.')
                    key(dialog, wx.WXK_SPACE)
                    yield from wait(lambda: text.GetValue() == sections[1].raw_text and status.HasFocus(),
                                    'Next-section key did not load the exact second retained section.')
                    check('second section preserves source order and literal contents', 'Українські джерела.' in text.GetValue()
                          and 'Railway research.' not in text.GetValue())
                    key(dialog, wx.WXK_ESCAPE)
                    yield from wait(lambda: modal(expected['epub']) is None, 'Native EPUB reader did not close.')
                yield from wait(settled, 'EPUB route left the real worker active.')
                if case == 'epub_open':
                    yield from wait(frame.choice.HasFocus, 'EPUB reader did not return native focus to the opener.')
                else:
                    yield from wait(frame.status.HasFocus, 'EPUB selection cancellation did not return to its readable job status.')
                events = frame.operation_progress.hub.snapshot()[start:]
                titles = [row.title for row in events]
                check('real worker progress uses captured interface language', expected['listing'] in titles
                      and (case == 'epub_cancel' or expected['opening'] in titles))
                finish(case, progress_titles=titles)

            baseline_state = state.snapshot_bytes()
            for case, path in (('export_cancel', None), ('export_save', export_path),
                               ('export_keep_existing', occupied_path)):
                begin(case, 'export_positions')
                yield from pick(path, expected['export'])
                if path == occupied_path:
                    yield from wait(lambda: native_caption(expected['replace']), 'Explicit export replacement consent did not open.')
                    decline_replacement()
                    yield from wait(lambda: native_caption(expected['replace']) is None, 'Declined export consent did not close.')
                    yield from wait(lambda: settled() and frame.choice.HasFocus(), 'Declined overwrite did not restore opener focus.')
                    check('declining replacement preserves the existing literal file', occupied_path.read_bytes() == occupied_raw)
                    report['replacement_refusals'][-1].update(closed=True,
                        preserved_sha256=sha256(occupied_path.read_bytes()).hexdigest())
                elif path == export_path:
                    yield from wait(lambda: settled() and export_path.exists()
                                    and frame.status.GetValue().startswith(expected['exported']) and frame.status.HasFocus(),
                                    'The real state-export worker did not publish its localized completion.')
                    exported = export_path.read_bytes()
                    check('actual export equals complete validated state with literal bookmark', exported == state.export_state(workspace).encode('utf-8'))
                    report['exported_state_sha256'] = sha256(exported).hexdigest()
                    observe_text(frame.status, frame.status.GetValue())
                else:
                    yield from wait(lambda: settled() and frame.choice.HasFocus(), 'Export-picker cancel did not return opener focus.')
                    check('export cancel creates no destination', not export_path.exists())
                check('export and consent never mutate reader state', state.snapshot_bytes() == baseline_state)
                finish(case)

            for case, count in (('positions_cancel', None), ('positions_merge', 1), ('positions_repeat', 0)):
                before = state.snapshot_bytes()
                begin(case, 'import_positions')
                yield from pick(None if count is None else incoming_path, expected['positions'])
                if count is None:
                    yield from wait(lambda: settled() and frame.choice.HasFocus(), 'Import-picker cancel did not return opener focus.')
                    check('import cancel leaves all saved state byte-identical', state.snapshot_bytes() == before)
                else:
                    message = expected['imported'].format(count=count)
                    yield from wait(lambda: settled() and frame.status.GetValue() == message and frame.status.HasFocus(),
                                    'The real state-import worker did not publish its exact localized result.')
                    observe_text(frame.status, message)
                    check('import preserves current resume rather than replacing it', state.resume(workspace, 'entry-edition') == first_location)
                    bookmarks = state.bookmarks(workspace, 'entry-edition')
                    check('merge keeps existing and imported named source bookmarks exactly',
                          {row.id: row for row in bookmarks} == {existing_bookmark.id: existing_bookmark, added_bookmark.id: added_bookmark})
                    if count == 0:
                        check('reimport is byte-identical and idempotent', state.snapshot_bytes() == before)
                check('native import never edits its original interchange file', incoming_path.read_bytes() == incoming_raw)
                check('native reading transfer preserves active library and scope', frame.library is library and frame.active == (workspace, None))
                finish(case)

            for case in ('rename_cancel', 'rename_save'):
                current = next(row for row in library.workspaces() if row.id == workspace)
                state_before = state.snapshot_bytes()
                begin(case, 'rename')
                dialog = yield from wait(lambda: modal(expected['rename']), 'Actual installed rename handler did not open its localized fields.')
                fields = {c.GetName(): c for c in children(dialog) if isinstance(c, wx.TextCtrl)}
                check('rename has exact localized labels and literal existing values', set(fields) == {expected['name'], expected['description']}
                      and fields[expected['name']].GetValue() == current.name and fields[expected['description']].GetValue() == description)
                name = fields[expected['name']]
                yield from wait(name.HasFocus, 'Native rename did not initially focus its name field.')
                observe_text(name, current.name, name=expected['name'])
                key(dialog, ord('A'), wx.MOD_CONTROL)
                changed_name = 'Renamed {library} & sample'
                require(simulator.Text(changed_name.encode('ascii')), 'Windows refused the injected native library name.')
                report['keyboard_events'].append(dict(case=case, text=changed_name, hwnd=int(foreground())))
                yield from wait(lambda: name.GetValue() == changed_name, 'Native editing did not set the exact literal library name.')
                key(dialog, wx.WXK_ESCAPE if case == 'rename_cancel' else wx.WXK_RETURN)
                yield from wait(lambda: modal(expected['rename']) is None and settled() and frame.choice.HasFocus(),
                                'Rename result did not restore the active library choice.')
                updated = next(row for row in library.workspaces() if row.id == workspace)
                check('rename cancellation or confirmed save has exact durable identity',
                      updated.id == current.id and updated.name == (current.name if case == 'rename_cancel' else changed_name)
                      and updated.description == description)
                check('rename status is localized without changing current source/state',
                      frame.status.GetValue() == expected['rename_cancel' if case == 'rename_cancel' else 'renamed']
                      and frame.active == (workspace, None) and state.snapshot_bytes() == state_before)
                finish(case)

            active['case'] = 'busy_narration'
            future = frame.run_job('Synthetic held entry guard', lambda: release.wait(timeout))
            require(future is not None and frame.working, 'The busy guard requires a real active worker.')
            for method, prefix in zip(('new', 'reopen', 'import_text'), expected['prefixes'], strict=True):
                getattr(frame.narration_actions, method)()
                message = prefix + expected['narration_busy']
                yield from wait(lambda: frame.status.HasFocus() and frame.status.GetValue() == message,
                                'Busy reading entry did not retain its localized focused refusal.')
                observe_text(frame.status, message)
                check('busy reading handler leaves its real active worker intact', not future.done() and frame.working)
            finish('busy_narration')
            active['case'] = 'busy_epub'
            # Use the actual installed outer action object, without replacing
            # any dialogs, source readers or frame operation implementation.
            frame.ebook_reader_actions.read()
            yield from wait(lambda: frame.status.HasFocus() and frame.status.GetValue() == expected['busy'],
                            'Busy EPUB entry did not retain its localized focused refusal.')
            observe_text(frame.status, expected['busy'])
            check('busy EPUB handler leaves its real active worker intact', not future.done() and frame.working)
            release.set()
            yield from wait(settled, 'The real held worker did not settle.')
            finish('busy_epub')
            check('all nine registered menu routes executed', set(r['command'] for r in report['menu_events']) == set(COMMANDS.values()))
            check('exact twenty-two complete entry cases', tuple(r['id'] for r in report['cases']) == CASES)
            check('three distinct saved source-preserving projects', len(store.list_projects()) == 3 and len(set(created)) == 3)

        procedure = scenario()

        def drive():
            if active['done']:
                return
            try:
                require(monotonic() < deadline, 'Native entry workflow exceeded its deadline.')
                next(procedure)
            except StopIteration:
                active['done'] = True
                return
            except BaseException:
                errors.append(traceback.format_exc())
                active['done'] = True
                release.set()
                for window in wx.GetTopLevelWindows():
                    if isinstance(window, wx.Dialog) and not isinstance(window, wx.FileDialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                if native_caption(expected['replace']):
                    decline_replacement()
                elif any(native_caption(expected[name]) for name in ('file', 'export', 'positions')):
                    key(None, wx.WXK_ESCAPE)
                return
            timers.append(wx.CallLater(30, drive))

        try:
            wx.CallAfter(drive)
            while not active['done']:
                app.Yield()
                wx.MilliSleep(15)
            require(not errors, '\n'.join(errors))
            require(tuple(r['id'] for r in report['cases']) == CASES, 'Not every native entry case completed.')
        finally:
            release.set()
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
    settled = Event()

    def watchdog():
        if not settled.wait(args.timeout + 30):
            report.update(status='FAIL', error='The actual native modal workflow exceeded its watchdog.')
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
                'The entry probe differs from its admitted committed bytes.')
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
        settled.set()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
