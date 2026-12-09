"""Actual source-only EN/UK historical import routes on disposable Windows CI.

Real DesktopFrame menu bindings, file picker, native keyboard, revision chooser,
preview, independent UIA/MSAA, worker/store and existing editor handoff.
No dialog or storage mocks.
Windows file-picker system buttons retain the host OS language. This is not
NVDA, physical keyboard, installed application or human language acceptance.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    'en': (
        'Import an earlier reading history or recovery session',
        'Open retained reading history', 'Choose historical reading revision',
        'Review historical reading revision', 'Historical reading choices',
        'New reading-copy title', 'Retained source positions and historical revision',
        'Historical reading text preview', 'Create new editable reading copy', 'Cancel',
        '0 — Original snapshot', 'Historical revision: ',
        'Historical reading copy saved; complete original history retained.',
    ),
    'uk': (
        'Імпортувати попередню історію читання або сеанс відновлення',
        'Відкрити збережену історію читання', 'Вибрати історичну редакцію тексту для читання',
        'Переглянути історичну редакцію тексту для читання', 'Історичні варіанти читання',
        'Назва нової копії для читання', 'Збережені позиції в джерелі й історична редакція',
        'Попередній перегляд історичного тексту для читання',
        'Створити нову редаговану копію для читання', 'Скасувати',
        '0 — Початковий знімок', 'Історична редакція: ',
        'Історичну копію для читання збережено; повна початкова історія залишилася незмінною.',
    ),
}

EDITOR_EXPECTED = {
    'en': ('Reading copy — ', 'Original text (read only)',
           'Editable reading copy (not quotation evidence)'),
    'uk': ('Копія для читання — ', 'Початковий текст (лише читання)',
           'Редагована копія для читання (не джерело цитат)'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run(report, timeout):
    require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
            'This required source probe runs on Windows with -I -B.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'The application must remain uninstalled.')
    actual = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                     cwd=ROOT, text=True, timeout=10).strip()
    require(actual == report['source_commit'], 'The source checkout differs from the admitted commit.')
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.legacy_reading import DIRECTORY, LegacyReadingStore
    from carr_library.reader.narration import NarrationStore
    from carr_library.ui.desktop_app import DesktopFrame

    require(wx.Platform == '__WXMSW__', 'Real native wxMSW controls are required.')
    helper = ROOT / 'tests/ui/probe_literature_matrix_providers.py'
    spec = importlib.util.spec_from_file_location('reading_import_native_observer', helper)
    observer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(observer)
    report['provider_helpers_sha256'] = {
        name: sha256((helper.parent / name).read_bytes()).hexdigest()
        for name in ('probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py')}
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.IsWindowEnabled.argtypes = [wintypes.HWND]
    user.IsWindowEnabled.restype = wintypes.BOOL
    app = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline, errors, timers = monotonic() + timeout, [], []
    expected = EXPECTED[report['language']]
    report.update(wx=wx.version(), application_installed=False, native_keyboard='EXECUTED',
                  file_picker_system_chrome='host OS language; application caption and filter localized')

    def check(message, condition):
        require(condition, message)
        report['checks'].append(message)

    def foreground():
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        require(handle and pid.value == os.getpid(), 'Input requires an owned foreground window.')
        return handle

    def key(code, modifiers=wx.MOD_NONE):
        handle = foreground()
        require(simulator.Char(code, modifiers), 'Windows refused the actual native key.')
        report['keyboard_events'].append(dict(key=code, modifiers=modifiers, window=int(handle)))

    def wait(predicate, description, seconds=12):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(description)

    def children(window):
        rows = list(window.GetChildren())
        for row in rows:
            rows.extend(row.GetChildren())
        return rows

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and not window.IsBeingDeleted()
                     and window.IsShown() and window.IsModal() and window.GetTitle() == title), None)

    def file_picker():
        handle = user.GetForegroundWindow()
        pid, caption = wintypes.DWORD(), ctypes.create_unicode_buffer(512)
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        user.GetWindowTextW(handle, caption, len(caption))
        return handle if pid.value == os.getpid() and caption.value == expected[0] else None

    with TemporaryDirectory(prefix='res02-reading-import-') as temporary:
        private = Path(temporary).resolve(strict=True)
        source = private / 'history.json'
        original_text = 'Cancel {original} & Київ — čítanie.\nSecond line.'
        selected_text = 'History {literal} & Україна — édition.\nUnchanged user text.'
        title = 'Cancel {title} & Київ'
        value = dict(schema='carr.reading-copy.v1', title=title, source_text=original_text,
            source_sha256=sha256(original_text.encode()).hexdigest(), revision=0,
            edits=[dict(start=0, end=len(original_text), replacement=selected_text,
                        label='0 — Original snapshot')])
        raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()
        source.write_bytes(raw)
        original_digest = sha256(raw).hexdigest()
        report['original_sha256'] = original_digest
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('Synthetic history import')
        frame = DesktopFrame(library, ui_language=report['language'])
        app.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame._open_workspace(workspace)
        store = NarrationStore(library.root)
        active = {'done': False, 'case': None}

        def invoke(command):
            binding = frame.keyboard_commands.bindings[command]
            event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
            event.SetEventObject(frame)
            require(frame.GetEventHandler().ProcessEvent(event), 'Native menu binding rejected the command.')

        def chooser(caption, strings, selected, cancel=False):
            window = yield from wait(lambda: modal(caption), 'The actual historical chooser did not open.')
            check('localized native chooser identity', window.GetName() == caption)
            lists = [item for item in children(window) if isinstance(item, wx.ListBox)]
            check('exact original history choices stay literal', len(lists) == 1 and lists[0].GetStrings() == strings)
            control = lists[0]
            check('localized choice accessible name', control.GetName() == expected[4])
            yield from wait(lambda: wx.Window.FindFocus() == control, 'The historical list did not retain initial native focus.')
            check('native choice standard buttons localized',
                  window.FindWindow(wx.ID_OK).GetName() == ('Гаразд' if report['language'] == 'uk' else 'OK')
                  and window.FindWindow(wx.ID_CANCEL).GetName() == expected[9])
            key(wx.WXK_HOME)
            for _ in range(selected):
                key(wx.WXK_DOWN)
            yield from wait(lambda: control.GetSelection() == selected, 'Native arrows did not select the historical revision.')
            key(wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
            yield from wait(lambda: modal(caption) is None, 'The native historical chooser did not close.')

        def settled():
            return frame.IsEnabled() and not frame.working and not frame.busy

        def scenario():
            yield from wait(lambda: settled() and frame.active == (workspace, None), 'The real desktop did not open its isolated library.')
            cases = [('import', 'file'), ('import', 'revision'), ('import', 'preview'), ('import', 'create'),
                     ('retained', 'history'), ('retained', 'revision'), ('retained', 'preview'), ('retained', 'create')]
            for route, stage in cases:
                active['case'] = route + ':' + stage
                before = {row['project'].id for row in store.list_projects()}
                frame.choice.SetFocus()
                wx.CallAfter(invoke, 'reading.import_legacy_copy' if route == 'import' else 'reading.open_legacy_history')
                if route == 'import':
                    handle = yield from wait(file_picker, 'The actual localized Windows file picker did not open.')
                    check('actual system file picker owns disabled parent',
                          not user.IsWindowEnabled(frame.GetHandle()) and handle == foreground())
                    if stage == 'file':
                        key(wx.WXK_ESCAPE)
                    else:
                        # The hosted Windows image uses English OS picker chrome.
                        # Only its filename field accelerator is OS-dependent.
                        key(ord('N'), wx.MOD_ALT)
                        yield
                        key(ord('A'), wx.MOD_CONTROL)
                        require(str(source).isascii(), 'This native picker fixture requires an ASCII temporary pathname.')
                        require(simulator.Text(str(source).encode('ascii')), 'Windows refused the native filename input.')
                        report['keyboard_events'].append(dict(text=str(source), window=int(foreground())))
                        yield
                        key(wx.WXK_RETURN)
                    yield from wait(lambda: file_picker() is None, 'The Windows file picker did not close.')
                else:
                    yield from chooser(expected[1], [title + ' — ' + original_digest[:12]], 0, stage == 'history')
                selected = 1 if route == 'import' else 0
                if stage not in ('file', 'history'):
                    yield from chooser(expected[2], [expected[10], '1 — 0 — Original snapshot'], selected, stage == 'revision')
                if stage in ('preview', 'create'):
                    window = yield from wait(lambda: modal(expected[3]), 'The actual historical preview did not open.')
                    check('localized preview native dialog name', window.GetName() == expected[3])
                    fields = {item.GetName(): item for item in children(window) if isinstance(item, wx.TextCtrl)}
                    check('preview exposes all three localized native fields', set(fields) == set(expected[5:8]))
                    text = fields[expected[7]]
                    check('preview preserves literal title and selected user text',
                          fields[expected[5]].GetValue() == title and text.GetValue() == (selected_text if selected else original_text))
                    check('preview and history stay read only', not text.IsEditable() and not fields[expected[6]].IsEditable())
                    check('history localizes presentation without changing digest or title',
                          fields[expected[6]].GetValue().startswith(title + '\n' + expected[11] + str(selected))
                          and original_digest in fields[expected[6]].GetValue())
                    yield from wait(lambda: wx.Window.FindFocus() == text, 'The historical text preview did not receive initial native focus.')
                    targets = [dict(control=key, hwnd=int(fields[name].GetHandle()),
                                    expected_name=name, expected_value=fields[name].GetValue(),
                                    expected_focus=(key == 'preview'), value_pattern='multiline')
                               for key, name in (('history', expected[6]), ('preview', expected[7]))]
                    record = dict(phase=active['case'], status='FAIL', targets=targets, rows=[])
                    report['provider_stages'].append(record)
                    remaining = min(15.0, deadline - monotonic())
                    require(remaining > 0, 'No time remains for independent preview provider observation.')
                    record['rows'] = observer.observe(app, targets, remaining)
                    for target, row in zip(targets, record['rows'], strict=True):
                        check('provider response identifies the exact native preview field',
                              row.get('control') == target['control'] and row.get('hwnd') == target['hwnd'])
                        uia, msaa = row['uia'], row['msaa']
                        check('UIA exposes exact localized preview name role and focus',
                              uia.get('result') == 'OBSERVED' and uia.get('name') == target['expected_name']
                              and uia.get('role') == 50004 and uia.get('enabled') is True
                              and uia.get('focusable') is True and uia.get('has_focus') is target['expected_focus'])
                        state = msaa.get('state')
                        check('MSAA exposes exact localized readonly preview name role and focus',
                              msaa.get('result') == 'OBSERVED' and msaa.get('name') == target['expected_name']
                              and msaa.get('role') == 42 and type(state) is int
                              and not state & 1 and bool(state & 0x100000) and bool(state & 0x40)
                              and bool(state & 4) is target['expected_focus'])
                        for observed in (uia, msaa):
                            value = observed.get('value_observation', {})
                            check('independent provider preserves the complete literal preview value',
                                  value.get('result') == 'OBSERVED' and value.get('complete') is True
                                  and type(value.get('value')) is str
                                  and value['value'].replace('\r\n', '\n') == target['expected_value'])
                    record['status'] = 'PASS'
                    create, cancel = window.FindWindow(wx.ID_OK), window.FindWindow(wx.ID_CANCEL)
                    check('preview explicit create and cancel names localized',
                          create.GetLabel() == create.GetName() == expected[8]
                          and cancel.GetLabel() == cancel.GetName() == expected[9])
                    key(wx.WXK_TAB)
                    yield from wait(lambda: wx.Window.FindFocus() == create, 'Native Tab did not leave readonly preview for Create.')
                    key(wx.WXK_TAB, wx.MOD_SHIFT)
                    yield from wait(lambda: wx.Window.FindFocus() == text, 'Native Shift Tab did not restore preview focus.')
                    if stage == 'preview':
                        key(wx.WXK_ESCAPE)
                    else:
                        key(wx.WXK_TAB)
                        yield from wait(lambda: wx.Window.FindFocus() == create, 'Create must have actual keyboard focus.')
                        key(wx.WXK_SPACE)
                    yield from wait(lambda: modal(expected[3]) is None, 'The native preview did not close.')
                if stage == 'create':
                    editor_expected = EDITOR_EXPECTED[report['language']]
                    editor_title = editor_expected[0] + title
                    editor = yield from wait(lambda: modal(editor_title), 'The localized real reading-copy editor did not open.', 20)
                    values = {item.GetName(): item.GetValue() for item in children(editor) if isinstance(item, wx.TextCtrl)}
                    check('actual localized editor receives exact source and historical text',
                          editor.ui_language == report['language']
                          and values[editor_expected[1]] == original_text
                          and values[editor_expected[2]] == (selected_text if selected else original_text))
                    key(wx.WXK_ESCAPE)
                    yield from wait(lambda: modal(editor_title) is None, 'The real localized editor did not close.')
                yield from wait(settled, 'The owned desktop did not resume after the historical route.')
                after = store.list_projects()
                created = [row['project'] for row in after if row['project'].id not in before]
                check('only explicit Create publishes one project', len(created) == (1 if stage == 'create' else 0))
                check('all route outcomes preserve exact original file', source.read_bytes() == raw)
                if stage == 'create':
                    project = created[0]
                    check('stored project and retained origin match selected native history',
                          project.title == title and project.current_text == (selected_text if selected else original_text)
                          and project.legacy_origin.selected_revision == selected
                          and project.legacy_origin.archive_sha256 == original_digest)
                    check('localized completion is actually visible', frame.status.GetValue() == expected[12])
                if after:
                    check('retained archive remains byte-identical across reopen and Cancel',
                          LegacyReadingStore(library.root).load(original_digest).raw == raw)
                else:
                    check('Cancel publishes no retained archive', not (library.root / DIRECTORY).exists())
                report['cases'].append(dict(route=route, outcome=stage, status='PASS', projects=len(after),
                                             source_sha256=sha256(source.read_bytes()).hexdigest()))
            check('both real routes produce independent copies', len(store.list_projects()) == 2)

        procedure = scenario()

        def drive():
            if active['done']:
                return
            try:
                require(monotonic() < deadline, 'The native historical workflow exceeded its deadline.')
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
                if file_picker():
                    key(wx.WXK_ESCAPE)
                return
            timers.append(wx.CallLater(30, drive))

        try:
            wx.CallAfter(drive)
            while not active['done']:
                app.Yield()
                wx.MilliSleep(15)
            require(not errors, '\n'.join(errors))
            check('all eight native cases completed', len(report['cases']) == 8)
            report['module_sha256'] = {}
            for name in ('carr_library.ui.reading_import', 'carr_library.ui.reading_history_labels',
                         'carr_library.reader.legacy_reading', 'carr_library.ui.narration_editor'):
                module = sys.modules[name]
                path = Path(module.__file__).resolve(strict=True)
                require(path.is_relative_to(ROOT / 'src'), 'Product module belongs to another installation.')
                report['module_sha256'][name] = sha256(path.read_bytes()).hexdigest()
            report['status'] = 'PASS'
        finally:
            active['done'] = True
            for timer in timers:
                timer.Stop()
            frame.Close()
            app.Yield()
            del activation


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=120)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', language=args.language, source_commit=args.source_commit,
        checks=[], cases=[], keyboard_events=[], provider_stages=[], nvda='NOT_RUN', physical_keyboard='NOT_RUN',
        language_quality='NOT_RUN', application_build='NOT_RUN', application_install='NOT_RUN',
        editor_localization='NATIVE_NAMES_AND_LITERAL_VALUES')
    try:
        run(report, args.timeout)
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
